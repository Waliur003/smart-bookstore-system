import re
from io import BytesIO

import pytest
from app.seed import SEED_IDS
from .conftest import csrf, face, login


def demo_post(client, account_id, remote='127.0.0.1'):
    client.get('/login')
    data = {'_csrf': csrf(client), 'method': 'demo'}
    if account_id is not None:
        data['account_id'] = account_id
    return client.post('/login', data=data, environ_overrides={'REMOTE_ADDR': remote})


def signed_in(client):
    with client.session_transaction() as session:
        return session.get('account_id')


def picker_ids(client):
    return re.findall(r'name="account_id" id="a-[^"]*" value="([^"]*)"', client.get('/login').data.decode())


def add_account(app, account_id, role='RC'):
    def change(db):
        db['accounts'].append({'id': account_id, 'name': 'Extra ' + role, 'role': role, 'status': 'active',
                               'balance_cents': 0, 'offense_count': 0, 'enrolled': {'face': True, 'voice': False}})
    app.extensions['sbs_repo'].commit(change)


def register(client, app):
    client.get('/register')
    client.post('/register', data={'_csrf': csrf(client), 'name': 'Sam Reader', 'method': 'face',
                                   'sample': (BytesIO(face(0.2)), 'face.jpg')})
    return next(a for a in app.extensions['sbs_repo'].read('accounts') if a['name'] == 'Sam Reader')


def test_seed_ids_match_seeded_accounts(app):
    assert [a['id'] for a in app.extensions['sbs_repo'].read('accounts')] == list(SEED_IDS)


@pytest.mark.parametrize('account_id', SEED_IDS)
def test_seed_accounts_can_still_demo_login(client, account_id):
    assert login(client, account_id).location == '/'
    assert signed_in(client) == account_id


def test_picker_lists_only_seed_accounts(client, app, fake_models):
    sam = register(client, app)
    add_account(app, 'staff2', role='SU')
    assert picker_ids(client) == ['rc1', 'vip1', 'su1']
    page = client.get('/login').data.decode()
    assert sam['name'] not in page and 'Extra SU' not in page


def test_registered_account_cannot_use_demo_login(client, app, fake_models):
    sam = register(client, app)
    assert demo_post(client, sam['id']).status_code == 403
    assert signed_in(client) is None


@pytest.mark.parametrize('account_id', ['staff2', 'nobody', '', None, 'RC1', ' rc1'])
def test_demo_login_refuses_anything_but_seed_ids(client, app, account_id):
    add_account(app, 'staff2', role='SU')
    assert demo_post(client, account_id).status_code == 403
    assert signed_in(client) is None


def test_registered_account_still_signs_in_with_its_face(client, app, fake_models):
    sam = register(client, app)
    client.post('/login', data={'_csrf': csrf(client), 'method': 'face',
                                'sample': (BytesIO(face(0.21)), 'face.jpg')})
    assert signed_in(client) == sam['id']


def test_demo_login_stays_localhost_only(client):
    assert demo_post(client, 'rc1', remote='192.168.1.20').status_code == 403
    assert signed_in(client) is None


def test_demo_mode_off_hides_picker_and_refuses_seed_accounts(client, app):
    app.config['DEMO_MODE'] = False
    page = client.get('/login').data.decode()
    assert 'With a demo account' not in page and picker_ids(client) == []
    assert demo_post(client, 'rc1').status_code == 403
    assert signed_in(client) is None


def test_picker_skips_missing_seed_accounts(client, app):
    def remove_vip(db):
        db['accounts'] = [a for a in db['accounts'] if a['id'] != 'vip1']
    app.extensions['sbs_repo'].commit(remove_vip)
    assert picker_ids(client) == ['rc1', 'su1']
