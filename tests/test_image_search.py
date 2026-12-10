import io

from PIL import Image, ImageEnhance

from app.image_search import cover_file
from .conftest import login, csrf


def picture(app, book_id, change=None):
    with app.app_context():
        book = next(b for b in app.extensions['sbs_repo'].read('books') if b['id'] == book_id)
        image = Image.open(cover_file(book)).convert('RGB')
    if change:
        image = change(image)
    buf = io.BytesIO()
    image.save(buf, 'JPEG', quality=60)
    return buf.getvalue()


def search(client, data, name='cover.jpg'):
    client.get('/search/image')
    return client.post('/search/image', data={'_csrf': csrf(client), 'picture': (io.BytesIO(data), name)},
                       content_type='multipart/form-data')


def test_every_seeded_cover_finds_its_book(app, client):
    for book_id, title in [('b1', b'Pride and Prejudice'), ('b2', b'Frankenstein'), ('b3', b'The Time Machine'),
                           ('b4', b'Sherlock Holmes'), ('b5', b'Jane Eyre'), ('b6', b'Wizard of Oz')]:
        page = search(client, picture(app, book_id)).data
        assert b'Best match' in page
        assert title in page.split(b'Best match', 1)[1].split(b'similar', 1)[0]


def test_photo_like_changes_still_match(app, client):
    def photo(image):
        w, h = image.size
        image = ImageEnhance.Brightness(image).enhance(0.8).resize((w // 3, h // 3))
        table = Image.new('RGB', (int(image.width * 1.5), int(image.height * 1.3)), (190, 170, 140))
        table.paste(image, (image.width // 5, image.height // 8))
        return table
    page = search(client, picture(app, 'b2', photo)).data
    assert b'Frankenstein' in page.split(b'Best match', 1)[1].split(b'similar', 1)[0]


def test_unrelated_picture_has_no_match(client):
    buf = io.BytesIO()
    Image.new('RGB', (300, 450), (128, 128, 128)).save(buf, 'PNG')
    assert b'No match found' in search(client, buf.getvalue(), 'gray.png').data


def test_non_image_is_rejected(client):
    response = search(client, b'not an image', 'notes.txt')
    assert response.status_code == 302


def test_staff_cover_upload_makes_new_book_searchable(app, client, tmp_path):
    app.config['COVER_PATH'] = str(tmp_path / 'covers')
    login(client, 'su1')
    art = Image.new('RGB', (400, 600), (20, 60, 160))
    for y in range(0, 600, 60):
        for x in range(0, 400, 4):
            art.putpixel((x, y), (250, 220, 40))
    buf = io.BytesIO(); art.save(buf, 'PNG')
    response = client.post('/admin/book/b1/cover', data={'_csrf': csrf(client), 'cover': (io.BytesIO(buf.getvalue()), 'c.png')},
                           content_type='multipart/form-data')
    assert response.status_code == 302
    book = next(b for b in app.extensions['sbs_repo'].read('books') if b['id'] == 'b1')
    assert book['cover_url'].startswith('/covers/b1-')
    assert client.get(book['cover_url']).status_code == 200
    page = search(client, buf.getvalue()).data
    assert b'Pride and Prejudice' in page.split(b'Best match', 1)[1].split(b'similar', 1)[0]
    assert app.extensions['sbs_repo'].read('audit')[-1]['action'] == 'set_cover'


def test_only_staff_can_upload_covers(client):
    login(client, 'rc1')
    response = client.post('/admin/book/b1/cover', data={'_csrf': csrf(client)}, content_type='multipart/form-data')
    assert response.status_code == 403
