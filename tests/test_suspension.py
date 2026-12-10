from io import BytesIO

import pytest
from app.services import BusinessError, admin_action, submit_review
from .conftest import csrf, login

BLOCKED = 'badword badword badword badword'


def account(repo, account_id='rc1'):
    return next(a for a in repo.read('accounts') if a['id'] == account_id)


def set_account(repo, account_id='rc1', **fields):
    def change(db):
        next(a for a in db['accounts'] if a['id'] == account_id).update(fields)
    repo.commit(change)


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


def signed_in(client):
    with client.session_transaction() as session:
        return session.get('account_id')


# Suspended accounts cannot sign in or stay signed in.

def test_demo_login_denied_for_warning_suspension(client, app):
    set_account(app.extensions['sbs_repo'], status='suspended', offense_count=3)
    assert login(client).location == '/login'
    assert signed_in(client) is None
    assert flashes(client) == ['Sign-in denied because your account is suspended. Contact store staff to reinstate it.']


@pytest.mark.parametrize('method', ['face', 'voice'])
def test_biometric_login_denied_for_warning_suspension(client, app, monkeypatch, method):
    set_account(app.extensions['sbs_repo'], status='suspended', offense_count=3)
    monkeypatch.setattr('app.recognize', lambda kind, sample, accounts: 'rc1')
    client.get('/login')
    client.post('/login', data={'_csrf': csrf(client), 'method': method, 'sample': (BytesIO(b'x'), 'sample')})
    assert signed_in(client) is None
    assert flashes(client) == ['Sign-in denied because your account is suspended. Contact store staff to reinstate it.']


def test_negative_balance_message_wins_at_login(client, app):
    set_account(app.extensions['sbs_repo'], status='suspended', balance_cents=-5, offense_count=3)
    login(client)
    assert flashes(client)[0].startswith('Sign-in denied because your balance is negative.')


def test_open_session_signed_out_when_suspended(client, app):
    login(client)
    client.get('/')
    set_account(app.extensions['sbs_repo'], status='suspended')
    page = client.get('/account', follow_redirects=True)
    assert signed_in(client) is None
    assert b'Your account is suspended. Contact store staff to reinstate it.' in page.data


def test_open_session_negative_balance_message_wins(client, app):
    login(client)
    client.get('/')
    set_account(app.extensions['sbs_repo'], status='suspended', balance_cents=-5)
    page = client.get('/').data
    assert b'Your account has a negative balance.' in page and b'Your account is suspended.' not in page


def test_suspending_review_signs_out_with_one_message(client, app):
    repo = app.extensions['sbs_repo']
    set_account(repo, offense_count=2)
    login(client)
    client.get('/')
    response = client.post('/book/b1/review', data={'_csrf': csrf(client), 'comment': BLOCKED})
    assert response.status_code == 302 and response.location == '/book/b1'
    assert signed_in(client) is None
    page = client.get('/book/b1')
    assert page.status_code == 200
    assert page.data.count(b'Your account was suspended.') == 1
    assert b'Contact store staff to reinstate it.' not in page.data


def test_suspended_banner_is_gone(client):
    login(client)
    assert b'You can browse, but a staff member' not in client.get('/').data


# Reinstatement removes 1 or 2 warnings, never below 0.

@pytest.mark.parametrize('warnings', [1, 2, 3, 4])
@pytest.mark.parametrize('choice', ['1', '2', 1, 2])
def test_reinstatement_removes_chosen_warnings(app, warnings, choice):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', offense_count=warnings)
    admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'warnings_removed': choice})
    after = account(repo)
    assert (after['offense_count'], after['status']) == (max(warnings - int(choice), 0), 'active')
    assert repo.read('audit')[-1]['warnings_removed'] == min(int(choice), warnings)


@pytest.mark.parametrize('choice', [None, '', '0', '3', 0, 3, True, False, '1.0', ' 1', 1.0, '١'])
def test_reinstatement_requires_valid_choice(app, choice):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', offense_count=3)
    before = repo.read()
    with pytest.raises(BusinessError, match='remove 1 or 2 warnings'):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'warnings_removed': choice})
    assert repo.read() == before


def test_bad_choice_with_valid_deposit_changes_nothing(app):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', balance_cents=-100, offense_count=1)
    before = repo.read()
    with pytest.raises(BusinessError):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'deposit_cents': '500'})
    assert repo.read() == before


def test_no_warnings_needs_no_choice(app):
    repo = app.extensions['sbs_repo']
    set_account(repo, status='suspended', balance_cents=-100)
    admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'deposit_cents': '101', 'warnings_removed': '2'})
    assert (account(repo)['offense_count'], account(repo)['status']) == (0, 'active')
    assert 'warnings_removed' not in repo.read('audit')[-1]


def test_reinstate_refuses_accounts_that_are_not_held(app):
    repo = app.extensions['sbs_repo']
    before = repo.read()
    with pytest.raises(BusinessError, match='not suspended'):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'warnings_removed': '2'})
    assert repo.read() == before


def test_demoted_vip_keeps_warnings_and_is_not_reinstatable(client, app):
    repo = app.extensions['sbs_repo']
    for _ in range(3):
        result = submit_review(repo, 'vip1', 'b1', None, BLOCKED)
    assert result['demoted'] and (account(repo, 'vip1')['role'], account(repo, 'vip1')['offense_count']) == ('RC', 3)
    with pytest.raises(BusinessError, match='not suspended'):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'vip1', 'warnings_removed': '2'})
    login(client, 'su1')
    page = client.get('/admin').data.decode()
    held = page[page.index('id="p-acc"'):page.index('Customer balances')]
    assert 'Taylor VIP' not in held
    assert submit_review(repo, 'vip1', 'b1', None, BLOCKED)['status'] == 'suspended'
    assert account(repo, 'vip1')['offense_count'] == 4


# Dashboard form and activity log.

def held_form(client, app, **fields):
    set_account(app.extensions['sbs_repo'], status='suspended', **fields)
    login(client, 'su1')
    page = client.get('/admin').data.decode()
    return page[page.index('value="reinstate"'):page.index('Reinstate account')]


def test_form_shows_counts_and_consequences(client, app):
    form = ' '.join(held_form(client, app, offense_count=3).split())
    assert form.count('name="warnings_removed"') == 2 and 'checked' not in form
    assert 'value="1" required' in form
    assert 'Remove 1 warning: 3 → 2' in form and 'One more blocked comment would suspend them again.' in form
    assert 'Remove 2 warnings: 3 → 1' in form and 'Two more blocked comments would suspend them again.' in form


@pytest.mark.parametrize('warnings, expected', [
    (1, ['Remove 1 warning: 1 → 0', 'Remove 2 warnings: 1 → 0', 'Three more blocked comments']),
    (4, ['Remove 1 warning: 4 → 3', 'Remove 2 warnings: 4 → 2', 'One more blocked comment would']),
])
def test_form_floors_counts_at_zero(client, app, warnings, expected):
    form = ' '.join(held_form(client, app, offense_count=warnings).split())
    assert all(text in form for text in expected)


def test_form_hides_choice_without_warnings(client, app):
    assert 'warnings_removed' not in held_form(client, app, balance_cents=-100)


def test_missing_choice_from_dashboard_is_refused(client, app):
    held_form(client, app, offense_count=3)
    response = client.post('/admin', data={'_csrf': csrf(client), 'action': 'reinstate', 'account_id': 'rc1'},
                           headers={'Referer': '/admin'}, follow_redirects=True)
    assert b'Choose whether to remove 1 or 2 warnings.' in response.data
    assert account(app.extensions['sbs_repo'])['status'] == 'suspended'


def test_activity_log_shows_warnings_removed(client, app):
    held_form(client, app, offense_count=1, balance_cents=-100)
    client.post('/admin', data={'_csrf': csrf(client), 'action': 'reinstate', 'account_id': 'rc1',
                                'deposit_cents': '101', 'warnings_removed': '2'})
    set_account(app.extensions['sbs_repo'], 'vip1', status='suspended', offense_count=3)
    client.post('/admin', data={'_csrf': csrf(client), 'action': 'reinstate', 'account_id': 'vip1',
                                'warnings_removed': '2'})
    page = client.get('/admin').data.decode()
    assert 'Reinstated an account: rc1 ($1.01 deposited, 1 warning removed)' in page
    assert 'Reinstated an account: vip1 (2 warnings removed)' in page
