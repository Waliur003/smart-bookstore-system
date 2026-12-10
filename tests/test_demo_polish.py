from .conftest import csrf, login
from app.services import purchase, submit_review


def test_vip_promotion_is_announced_once(client, app):
    repo = app.extensions['sbs_repo']
    for _ in range(3):
        purchase(repo, 'rc1', {'b1': 1})
    login(client, 'rc1')
    for expected in (True, False):
        client.post('/cart/add/b1', data={'_csrf': csrf(client)})
        page = client.post('/checkout', data={'_csrf': csrf(client)}, follow_redirects=True).data
        assert (b'Congratulations! You are now a VIP customer' in page) == expected


def test_staff_forms_accept_dollars(client, app):
    login(client, 'su1')
    repo = app.extensions['sbs_repo']
    page = client.get('/admin').data
    assert b'name="price_dollars"' in page
    assert b'name="amount_dollars"' in page
    def post(action, **fields):
        return client.post('/admin', data={'_csrf': csrf(client), 'action': action, **fields}, follow_redirects=True)
    post('edit_book', book_id='b1', price_dollars='20.50')
    assert repo.read('books')[0]['price_cents'] == 2050
    post('add_book', title='Demo', author='Author', genre='Classic', price_dollars='12.34', stock='1')
    assert repo.read('books')[-1]['price_cents'] == 1234
    initial = repo.read('accounts')[0]['balance_cents']
    post('add_funds', account_id='rc1', amount_dollars='20')
    assert repo.read('accounts')[0]['balance_cents'] == initial + 2000
    post('add_funds', account_id='rc1', amount_dollars='1.001')
    assert repo.read('accounts')[0]['balance_cents'] == initial + 2000
    def suspend(db):
        db['accounts'][0]['balance_cents'] = -100
        db['accounts'][0]['status'] = 'suspended'
    repo.commit(suspend)
    assert b'name="deposit_dollars"' in client.get('/admin').data
    post('reinstate', account_id='rc1', deposit_dollars='1.01')
    assert repo.read('accounts')[0]['balance_cents'] == 1


def test_moderation_tab_shows_blocked_count(client, app):
    repo = app.extensions['sbs_repo']
    submit_review(repo, 'rc1', 'b1', '4', 'badword badword badword badword')
    login(client, 'su1')
    page = client.get('/admin').data
    assert b'Moderation (1)' in page
    assert b'Blocked reviews (1)' in page
    assert b'******* ******* ******* *******' in page
