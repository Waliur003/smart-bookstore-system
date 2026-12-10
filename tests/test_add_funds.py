import pytest

from .conftest import csrf, login


@pytest.mark.parametrize('account_id,initial', [('rc1', 25000), ('vip1', 40000)])
def test_customer_adds_funds(client, app, account_id, initial):
    login(client, account_id)
    response = client.post('/account/add-funds', data={'_csrf': csrf(client), 'amount': '12.34'}, follow_redirects=True)
    assert b'Added $12.34' in response.data
    accounts = app.extensions['sbs_repo'].read('accounts')
    assert next(a['balance_cents'] for a in accounts if a['id'] == account_id) == initial + 1234


@pytest.mark.parametrize('amount', ['-1', '0', '1.001', 'nan', '10000.01', '1e3'])
def test_invalid_amounts_do_not_change_balance(client, app, amount):
    login(client, 'rc1')
    response = client.post('/account/add-funds', data={'_csrf': csrf(client), 'amount': amount}, follow_redirects=True)
    assert response.status_code == 200
    assert app.extensions['sbs_repo'].read('accounts')[0]['balance_cents'] == 25000


def test_staff_cannot_deposit_and_visitor_must_login(client, app):
    client.get('/login')
    assert client.post('/account/add-funds', data={'_csrf': csrf(client), 'amount': '10'}).status_code == 302
    login(client, 'su1')
    assert client.post('/account/add-funds', data={'_csrf': csrf(client), 'amount': '10'}).status_code == 403
    assert app.extensions['sbs_repo'].read('accounts')[2]['balance_cents'] == 0
