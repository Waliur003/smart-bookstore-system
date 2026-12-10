from app.catalog_expansion import expand_catalog
from app.image_search import bundled_cover_url, cover_file, search_by_image


def test_all_demo_books_have_displayable_and_searchable_covers(app, client):
    repo = app.extensions['sbs_repo']
    expand_catalog(repo)
    db = repo.read()
    assert len(db['books']) == 36
    with app.test_request_context():
        for book in db['books']:
            url = bundled_cover_url(book)
            assert url
            assert client.get(url).status_code == 200
            assert url.encode() in client.get('/book/' + book['id']).data
            matches = search_by_image(db, cover_file(book).read_bytes())
            assert matches[0][0]['id'] == book['id']
