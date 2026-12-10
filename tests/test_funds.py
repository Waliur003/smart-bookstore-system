from io import BytesIO

import pytest
from app import create_app
from app.services import BusinessError, admin_action, purchase
from .conftest import csrf, face, login


def account(repo, account_id='rc1'):
    return next(a for a in repo.read('accounts') if a['id'] == account_id)


def set_account(repo, account_id='rc1', **fields):
    def change(db):
        next(a for a in db['accounts'] if a['id'] == account_id).update(fields)
    repo.commit(change)


# Add funds.

def test_staff_add_funds_and_audit_records_amount(app):
    repo = app.extensions['sbs_repo']
    admin_action(repo, 'su1', 'add_funds', {'account_id': 'rc1', 'amount_cents': '2500'})
    admin_action(repo, 'su1', 'add_funds', {'account_id': 'rc1', 'amount_cents': 1})
    assert account(repo)['balance_cents'] == 25000 + 2501
    entries = repo.read('audit')[-2:]
    assert [(e['action'], e['staff_id'], e['target'], e['amount_cents']) for e in entries] == [
        ('add_funds', 'su1', 'rc1', 2500), ('add_funds', 'su1', 'rc1', 1)]


def test_add_funds_accepts_the_maximum(app):
    repo = app.extensions['sbs_repo']
    admin_action(repo, 'su1', 'add_funds', {'account_id': 'vip1', 'amount_cents': '1000000'})
    assert account(repo, 'vip1')['balance_cents'] == 40000 + 1000000


@pytest.mark.parametrize('amount', [None, '', 0, '0', -1, '-1', 1000001, True, 1.5, '1.5', '1e3',
                                    ' 5', '٣', 'abc'])
def test_invalid_amounts_change_nothing(app, amount):
    repo = app.extensions['sbs_repo']
    before = repo.read()
    with pytest.raises(BusinessError, match='whole cents'):
        admin_action(repo, 'su1', 'add_funds', {'account_id': 'rc1', 'amount_cents': amount})
    assert repo.read() == before


def test_add_funds_keeps_suspension_from_warnings(app):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', offense_count=3)
    admin_action(repo, 'su1', 'add_funds', {'account_id': 'rc1', 'amount_cents': 500})
    assert (account(repo)['balance_cents'], account(repo)['status']) == (25500, 'suspended')


def test_add_funds_refuses_negative_balance(app):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', balance_cents=-100)
    before = repo.read()
    with pytest.raises(BusinessError, match='Use Reinstate'):
        admin_action(repo, 'su1', 'add_funds', {'account_id': 'rc1', 'amount_cents': 500})
    assert repo.read() == before


@pytest.mark.parametrize('target', ['su1', 'nobody', None])
def test_add_funds_only_for_customers(app, target):
    with pytest.raises(BusinessError, match='Customer not found'):
        admin_action(app.extensions['sbs_repo'], 'su1', 'add_funds', {'account_id': target, 'amount_cents': 5})


@pytest.mark.parametrize('actor', ['rc1', 'vip1', 'nobody'])
def test_only_staff_can_add_funds(app, actor):
    repo = app.extensions['sbs_repo']
    with pytest.raises(BusinessError, match='Not authorized'):
        admin_action(repo, actor, 'add_funds', {'account_id': 'rc1', 'amount_cents': 5})
    assert account(repo)['balance_cents'] == 25000


def test_customer_cannot_post_add_funds(client, app):
    login(client, 'rc1')
    response = client.post('/admin', data={'_csrf': csrf(client), 'action': 'add_funds',
                                           'account_id': 'rc1', 'amount_cents': '5000'})
    assert response.status_code == 403
    assert account(app.extensions['sbs_repo'])['balance_cents'] == 25000


def test_dashboard_add_funds_and_activity_log(client, app):
    login(client, 'su1')
    response = client.post('/admin', data={'_csrf': csrf(client), 'action': 'add_funds',
                                           'account_id': 'rc1', 'amount_cents': '2500'})
    assert response.location == '/admin'
    assert account(app.extensions['sbs_repo'])['balance_cents'] == 27500
    page = client.get('/admin').data.decode()
    assert 'Added funds: rc1 ($25.00)' in page


def test_dashboard_lists_every_customer(client, app):
    repo = app.extensions['sbs_repo']
    set_account(repo, 'vip1', status='suspended', balance_cents=-100)
    login(client, 'su1')
    page = client.get('/admin').data.decode()
    balances = page[page.index('Customer balances'):page.index('Staff accounts</h2>')]
    assert 'Alex Customer' in balances and 'Taylor VIP' in balances and 'Jordan Staff' not in balances
    assert balances.count('value="add_funds"') == 1  # the negative-balance account uses Reinstate
    assert 'Negative balance. Record the deposit with Reinstate above.' in balances


# Reinstatement deposits are audited with their amount.

def test_reinstatement_audit_records_deposit(client, app):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', balance_cents=-100)
    login(client, 'su1')
    client.post('/admin', data={'_csrf': csrf(client), 'action': 'reinstate',
                                'account_id': 'rc1', 'deposit_cents': '101'})
    entry = repo.read('audit')[-1]
    assert (entry['action'], entry['target'], entry['amount_cents']) == ('reinstate', 'rc1', 101)
    assert 'Reinstated an account: rc1 ($1.01 deposited)' in client.get('/admin').data.decode()


def test_reinstatement_without_deposit_records_no_amount(app):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended')
    admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1'})
    assert 'amount_cents' not in repo.read('audit')[-1]


@pytest.mark.parametrize('deposit', ['1000001', ' 101'])
def test_reinstatement_deposit_uses_same_limits(app, deposit):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', balance_cents=-100)
    with pytest.raises(BusinessError, match='deposit'):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'deposit_cents': deposit})


# A new customer starts at $0 and can buy once staff add funds.

def test_new_customer_is_funded_by_staff_then_buys(client, app, fake_models):
    repo = app.extensions['sbs_repo']
    client.get('/register')
    client.post('/register', data={'_csrf': csrf(client), 'name': 'Sam Reader', 'method': 'face',
                                   'sample': (BytesIO(face(0.2)), 'face.jpg')})
    sam = next(a for a in repo.read('accounts') if a['name'] == 'Sam Reader')
    assert sam['balance_cents'] == 0
    admin_action(repo, 'su1', 'add_funds', {'account_id': sam['id'], 'amount_cents': 2000})
    order = purchase(repo, sam['id'], {'b2': 1})
    assert (order['fine_cents'], account(repo, sam['id'])['balance_cents']) == (0, 2000 - 1399)


# Cart warning.

def cart_page(client, balance, app, account_id='rc1', book='b1'):
    set_account(app.extensions['sbs_repo'], account_id, balance_cents=balance)
    login(client, account_id)
    client.post('/cart/add/' + book, data={'_csrf': csrf(client), 'quantity': '1'})
    return client.get('/cart').data.decode()


def test_cart_warns_when_order_exceeds_balance(client, app):
    page = cart_page(client, 0, app)
    assert 'This order costs more than your balance of $0.00.' in page
    assert 'a $1.00 fine is added and your balance drops to −$16.99' in page
    assert 'cannot sign in until store staff add funds' in page
    assert 'Place order anyway' in page


def test_cart_has_no_warning_when_balance_covers_exactly(client, app):
    page = cart_page(client, 1599, app)
    assert 'data-overspend' not in page
    assert 'You will have $0.00 left.' in page and 'Place order anyway' not in page


def test_cart_warning_uses_vip_discounted_total(client, app):
    # $15.99 less 10% is $14.39, so a $14.39 balance covers it.
    assert 'data-overspend' not in cart_page(client, 1439, app, 'vip1')


def test_cart_warning_one_cent_short(client, app):
    page = cart_page(client, 1598, app)
    assert 'your balance drops to −$1.01' in page


# Policy the assistant reads.

def test_funds_policy_for_new_and_existing_stores(app):
    repo = app.extensions['sbs_repo']
    policies = [p for p in repo.read('policies') if p['id'] == 'funds']
    assert len(policies) == 1 and 'start with a $0.00 balance' in policies[0]['text']

    def drop(db):
        db['policies'] = [p for p in db['policies'] if p['id'] != 'funds']
    repo.commit(drop)
    create_app(app.config)
    create_app(app.config)
    assert [p['id'] for p in repo.read('policies')].count('funds') == 1


def test_new_customer_self_deposit_staff_funds_browsing_and_purchase(client, app, fake_models):
    """UC-1 sign-up working with main's customer deposits (PR #8) and browsing history (PR #11)."""
    repo = app.extensions['sbs_repo']
    client.get('/register')
    client.post('/register', data={'_csrf': csrf(client), 'name': 'Sam Reader', 'method': 'face',
                                   'sample': (BytesIO(face(0.2)), 'face.jpg')})
    sam = next(a for a in repo.read('accounts') if a['name'] == 'Sam Reader')
    client.post('/login', data={'_csrf': csrf(client), 'method': 'face',
                                'sample': (BytesIO(face(0.2)), 'face.jpg')})
    response = client.post('/account/add-funds', data={'_csrf': csrf(client), 'amount': '10.00'},
                           follow_redirects=True)
    assert b'Added $10.00' in response.data
    admin_action(repo, 'su1', 'add_funds', {'account_id': sam['id'], 'amount_cents': '500'})
    assert account(repo, sam['id'])['balance_cents'] == 1500
    assert client.get('/book/b2').status_code == 200
    assert [(v['account_id'], v['book_id']) for v in repo.read('views')] == [(sam['id'], 'b2')]
    client.post('/cart/add/b2', data={'_csrf': csrf(client), 'quantity': '1'})
    assert 'data-overspend' not in client.get('/cart').data.decode()
    client.post('/checkout', data={'_csrf': csrf(client)})
    assert account(repo, sam['id'])['balance_cents'] == 1500 - 1399


def test_cart_warning_points_to_account_page(client, app):
    page = cart_page(client, 0, app)
    assert 'add funds on <a href="/account">your account page</a> first' in page
