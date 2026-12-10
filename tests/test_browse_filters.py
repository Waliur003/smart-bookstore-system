import pytest

from app.services import BusinessError, admin_action, catalog
from .conftest import login, csrf


def titles(books):
    return [b['title'] for b in books]


def test_seeded_books_have_real_publication_years(app):
    years = {b['title']: b['published_year'] for b in app.extensions['sbs_repo'].read('books')}
    assert years['Frankenstein'] == 1818
    assert years['Jane Eyre'] == 1847
    assert years['The Adventures of Sherlock Holmes'] == 1892


def test_browse_by_author(app, client):
    db = app.extensions['sbs_repo'].read()
    assert titles(catalog(db, author='mary shelley')) == ['Frankenstein']
    page = client.get('/?author=H.+G.+Wells').get_data(as_text=True)
    assert 'By H. G. Wells' in page and '>1 book</p>' in page
    assert client.get('/api/books?author=Jane+Austen').json[0]['title'] == 'Pride and Prejudice'


def test_browse_by_decade(app, client):
    db = app.extensions['sbs_repo'].read()
    assert titles(catalog(db, decade=1890)) == ['The Adventures of Sherlock Holmes', 'The Time Machine']
    page = client.get('/?decade=1810').get_data(as_text=True)
    assert 'From the 1810s' in page and '>2 books</p>' in page
    assert [b['title'] for b in client.get('/api/books?decade=1900').json] == ['The Wonderful Wizard of Oz']
    assert len(client.get('/api/books?decade=soon').json) == 6  # a bad value is ignored


def test_filters_combine(client):
    books = client.get('/api/books?genre=Science+Fiction&decade=1890').json
    assert [b['title'] for b in books] == ['The Time Machine']
    page = client.get('/?genre=Classic').get_data(as_text=True)
    assert 'href="/?genre=Classic&amp;author=Jane+Austen#shop"' in page


def test_staff_can_set_year_when_adding_and_editing(app, client):
    repo = app.extensions['sbs_repo']
    book_id = admin_action(repo, 'su1', 'add_book', {'title': 'Dracula', 'author': 'Bram Stoker', 'genre': 'Horror',
                                                      'price_cents': '1199', 'stock': '4', 'published_year': '1897'})
    assert next(b for b in repo.read('books') if b['id'] == book_id)['published_year'] == 1897
    login(client, 'su1')
    client.post('/admin', data={'_csrf': csrf(client), 'action': 'edit_book', 'book_id': 'b5', 'published_year': '1848',
                                'price_cents': '1799', 'stock': '7'})
    assert next(b for b in repo.read('books') if b['id'] == 'b5')['published_year'] == 1848
    with pytest.raises(BusinessError):
        admin_action(repo, 'su1', 'edit_book', {'book_id': 'b5', 'published_year': '3000'})


def test_old_placeholder_years_are_corrected(tmp_path):
    from app import create_app
    from app.repository import Repository
    path = tmp_path / 'store.json'
    create_app({'TESTING': True, 'DATA_PATH': str(path), 'SECRET_KEY': 'x'})
    repo = Repository(str(path))
    def old(db):
        for b in db['books']:
            b['published_year'] = 1813 if b['id'] == 'b1' else 1900 if b['id'] == 'b6' else 1895
    repo.commit(old)
    create_app({'TESTING': True, 'DATA_PATH': str(path), 'SECRET_KEY': 'x'})
    assert next(b for b in repo.read('books') if b['id'] == 'b2')['published_year'] == 1818
