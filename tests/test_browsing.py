from app.services import recommendations, record_view, purchase
from .conftest import login


def test_book_views_are_counted_once_per_visit(app, client):
    client.get('/book/b2')
    client.get('/book/b2')
    repo = app.extensions['sbs_repo']
    book = next(b for b in repo.read('books') if b['id'] == 'b2')
    assert book['views'] == 1
    assert repo.read('views') == []  # visitors are counted but have no personal history


def test_customer_views_are_saved_to_history(app, client):
    login(client, 'rc1')
    client.get('/book/b4')
    views = app.extensions['sbs_repo'].read('views')
    assert [(v['account_id'], v['book_id'], v['count']) for v in views] == [('rc1', 'b4', 1)]
    assert b'Recently viewed' in client.get('/account').data


def test_visitor_top_three_uses_views_and_purchases(app):
    repo = app.extensions['sbs_repo']
    for _ in range(5):
        record_view(repo, None, 'b6')
    purchase(repo, 'vip1', {'b3': 3})
    top = [b['id'] for b in recommendations(repo.read())]
    assert top[:2] == ['b6', 'b3']
    staff_top = [b['id'] for b in recommendations(repo.read(), 'su1')]
    assert staff_top == top


def test_customer_top_three_follows_browsing(app):
    repo = app.extensions['sbs_repo']
    for _ in range(3):
        record_view(repo, 'rc1', 'b4')  # a mystery book
    top = recommendations(repo.read(), 'rc1')
    assert top[0]['genre'] == 'Mystery'


def test_purchases_outweigh_views(app):
    repo = app.extensions['sbs_repo']
    record_view(repo, 'rc1', 'b4')           # Mystery, viewed once
    purchase(repo, 'rc1', {'b2': 1})         # Science Fiction, bought
    top = recommendations(repo.read(), 'rc1')
    assert top[0]['id'] == 'b3'              # the other science fiction book
    assert 'b2' not in [b['id'] for b in top]
