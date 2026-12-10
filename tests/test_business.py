from io import BytesIO

import pytest
from app import create_app
from app.services import purchase,submit_review,discount,BusinessError,recommendations,admin_action,weighted_rating
from .conftest import login,csrf

BLOCKED_COMMENT = 'badword badword badword badword'

def test_catalog_and_permissions(client):
    assert b'Frankenstein' in client.get('/').data
    assert client.get('/api/books?q=Frankenstein').json[0]['title']=='Frankenstein'
    assert client.get('/admin').status_code==302
    login(client)
    assert client.get('/admin').status_code==403

def test_vip_discount(app):
    repo=app.extensions['sbs_repo']
    order=purchase(repo,'vip1',{'b1':2})
    assert order['subtotal_cents']==3198
    assert order['total_cents']==2878
    assert discount('RC',1001)==1001

def test_overspend_and_suspension(app):
    repo=app.extensions['sbs_repo']
    def lower(db):db['accounts'][0]['balance_cents']=100
    repo.commit(lower)
    stock_before = repo.read('books')[0]['stock']
    order=purchase(repo,'rc1',{'b1':1})
    assert order['fine_cents']==100
    assert order['status'] == 'completed'
    assert repo.read('books')[0]['stock'] == stock_before - 1
    a=repo.read('accounts')[0]
    assert a['balance_cents']==100-1599-100
    assert a['status']=='suspended'
    with pytest.raises(BusinessError):purchase(repo,'rc1',{'b2':1})
    assert repo.read('orders') == [order]


@pytest.mark.parametrize(('account_id', 'total'), [('rc1', 1599), ('vip1', 1439)])
def test_exact_balance_has_no_fine_or_suspension(client, app, account_id, total):
    repo = app.extensions['sbs_repo']

    def set_balance(db):
        account = next(a for a in db['accounts'] if a['id'] == account_id)
        account['balance_cents'] = total

    repo.commit(set_balance)
    order = purchase(repo, account_id, {'b1': 1})
    assert order['total_cents'] == total
    assert order['fine_cents'] == 0
    account = next(a for a in repo.read('accounts') if a['id'] == account_id)
    assert (account['balance_cents'], account['status']) == (0, 'active')
    assert login(client, account_id).location == '/'


def test_overspending_checkout_blocks_existing_sessions_and_login(client, app):
    repo = app.extensions['sbs_repo']

    def lower(db):
        db['accounts'][0]['balance_cents'] = 100

    repo.commit(lower)
    other_session = app.test_client()
    login(other_session)
    login(client)
    client.post('/cart/add/b1', data={'_csrf': csrf(client)})
    response = client.post('/checkout', data={'_csrf': csrf(client)}, follow_redirects=True)
    assert b'Purchase completed' in response.data
    assert b'A $1.00 fine was charged and your account was suspended.' in response.data
    for browser in (client, other_session):
        assert browser.get('/account').location == '/login'
        with browser.session_transaction() as session:
            assert 'account_id' not in session

    assert login(client).location == '/login'
    assert b'Sign-in denied because your balance is negative.' in client.get('/login').data


def test_biometric_login_denies_negative_balance(client, app, monkeypatch):
    repo = app.extensions['sbs_repo']

    def suspend(db):
        db['accounts'][0].update(balance_cents=-1, status='suspended')

    repo.commit(suspend)
    monkeypatch.setattr('app.recognize', lambda method, sample, accounts: 'rc1')
    client.get('/login')
    response = client.post('/login', data={
        '_csrf': csrf(client), 'method': 'voice', 'sample': (BytesIO(b'sample'), 'voice.wav'),
    }, follow_redirects=True)
    assert b'Sign-in denied because your balance is negative.' in response.data
    with client.session_transaction() as session:
        assert 'account_id' not in session

def test_vip_threshold_is_strict(app):
    repo=app.extensions['sbs_repo']
    for i in range(3):purchase(repo,'rc1',{'b3':1})
    assert repo.read('accounts')[0]['role']=='RC'
    purchase(repo,'rc1',{'b3':1})
    assert repo.read('accounts')[0]['role']=='VC'

@pytest.mark.parametrize(('ratings', 'expected'), [
    ([], (0, 'normal')),
    ([1], (1, 'normal')),
    ([5], (5, 'normal')),
    ([1, 1, 1], (1, 'normal')),
    ([5, 5, 5], (5, 'normal')),
    ([1, 1, 1, 1], (1, 'no-order')),
    ([5, 5, 5, 5], (5, 'to-order')),
    ([2, 2, 2, 2], (2, 'normal')),
    ([4, 4, 4, 4], (4, 'normal')),
])
def test_rating_thresholds(app, ratings, expected):
    repo=app.extensions['sbs_repo']
    submit_review(repo, 'vip1', 'b1', None, 'Comment only')
    for stars in ratings:
        submit_review(repo, 'rc1', 'b1', stars, '')
    book = repo.read('books')[0]
    assert (book['rating'], book['order_flag']) == expected


def test_purchaser_weight_and_recalculation(app):
    repo = app.extensions['sbs_repo']
    purchase(repo, 'rc1', {'b2': 1})
    submit_review(repo, 'rc1', 'b1', 5, '')
    submit_review(repo, 'vip1', 'b1', 1, '')
    assert repo.read('books')[0]['rating'] == 3

    purchase(repo, 'rc1', {'b1': 1})
    assert repo.read('books')[0]['rating'] == 3.67
    assert repo.read('books')[0]['order_flag'] == 'normal'


def test_order_flag_uses_weighted_average(app):
    repo = app.extensions['sbs_repo']
    purchase(repo, 'rc1', {'b1': 1})
    submit_review(repo, 'rc1', 'b1', 5, '')
    for stars in (3, 4, 4):
        submit_review(repo, 'vip1', 'b1', stars, '')
    assert weighted_rating(repo.read(), 'b1') == (4.2, 'to-order')


def test_staff_order_lists_and_no_order_enforcement(client, app):
    repo = app.extensions['sbs_repo']
    for _ in range(4):
        submit_review(repo, 'rc1', 'b1', 1, '')
        submit_review(repo, 'vip1', 'b2', 5, '')

    login(client, 'su1')
    inventory = client.get('/admin').data.split(b'<section class="panel" id="p-inv"', 1)[1]
    lists = inventory.split(b'</details>')
    assert b'No-order list (1)' in lists[0]
    assert b'Pride and Prejudice' in lists[0]
    assert b'To-order list (1)' in lists[1]
    assert b'Frankenstein' in lists[1]
    assert client.post('/cart/add/b1', data={'_csrf': csrf(client)}).status_code == 404
    with pytest.raises(BusinessError, match='Book unavailable'):
        purchase(repo, 'rc1', {'b1': 1})


@pytest.mark.parametrize('stars', [0, 6, True, 4.9, '4.9', 'invalid'])
def test_invalid_ratings_are_rejected(app, stars):
    repo = app.extensions['sbs_repo']
    with pytest.raises(BusinessError, match='Stars must be'):
        submit_review(repo, 'rc1', 'b1', stars, 'badword')
    assert repo.read('reviews') == []
    assert repo.read('accounts')[0]['offense_count'] == 0


def test_legacy_order_flags_are_recalculated(app):
    repo = app.extensions['sbs_repo']
    submit_review(repo, 'rc1', 'b1', 1, '')

    def set_old_flag(db):
        db['books'][0]['order_flag'] = 'no-order'

    repo.commit(set_old_flag)
    restarted = create_app(app.config)
    book = restarted.extensions['sbs_repo'].read('books')[0]
    assert (book['rating'], book['order_flag']) == (1, 'normal')


def test_taboo_matching_censors_three_matches_without_warning(client, app):
    login(client)
    response = client.post('/book/b1/review', follow_redirects=True, data={
        '_csrf': csrf(client), 'comment': 'BadWord! badword, BADWORD badwording',
    })
    assert b'moderation warning' not in response.data
    assert b'*******! *******, ******* badwording' in response.data
    repo = app.extensions['sbs_repo']
    review = repo.read('reviews')[0]
    assert review['taboo_count'] == 3
    assert review['blocked'] is False
    account = repo.read('accounts')[0]
    assert account['offense_count'] == 0
    assert account['status'] == 'active'


def test_overlapping_taboo_entries_count_once_per_match(app):
    repo = app.extensions['sbs_repo']
    for word in ('bad word', 'word'):
        admin_action(repo, 'su1', 'add_taboo', {'word': word})
    result = submit_review(repo, 'rc1', 'b1', None, 'Bad word, bad word.')
    assert result['review']['comment'] == '********, ********.'
    assert result['review']['taboo_count'] == 2
    assert result['review']['blocked'] is False
    assert result['offense_count'] == 0


@pytest.mark.parametrize('stars', ['', '5'])
def test_blocked_comment_keeps_only_valid_rating(client, app, stars):
    login(client)
    response = client.post('/book/b1/review', follow_redirects=True, data={
        '_csrf': csrf(client), 'stars': stars, 'comment': BLOCKED_COMMENT,
    })
    assert b'Your comment was blocked.' in response.data
    assert b'You received one moderation warning.' in response.data
    assert b'badword' not in response.data
    repo = app.extensions['sbs_repo']
    review = repo.read('reviews')[0]
    assert review['blocked'] is True
    assert review['comment'] == ''
    assert review['taboo_count'] == 4
    assert repo.read('accounts')[0]['offense_count'] == 1
    if stars:
        assert review['stars'] == 5
        assert b'Your rating was recorded.' in response.data
        assert b'Nobody has rated this book yet.' not in response.data
        for _ in range(3):
            submit_review(repo, 'vip1', 'b1', 5, '')
        assert weighted_rating(repo.read(), 'b1') == (5, 'to-order')
    else:
        assert review['stars'] is None
        assert b'Nobody has rated this book yet.' in response.data
        assert weighted_rating(repo.read(), 'b1') == (0, 'normal')


@pytest.mark.parametrize('account_id', [None, 'su1'])
def test_visitors_and_staff_can_review_and_receive_warnings(client, app, account_id):
    repo = app.extensions['sbs_repo']
    accounts_before = repo.read('accounts')
    if account_id:
        login(client, account_id)
    page = client.get('/book/b1')
    assert b'Post review' in page.data
    data = {'_csrf': csrf(client), 'stars': '4', 'comment': 'Excellent book, badword'}
    response = client.post('/book/b1/review', data=data, follow_redirects=True)
    assert b'Excellent book, *******' in response.data
    assert b'moderation warning' not in response.data

    data['comment'] = BLOCKED_COMMENT
    for _ in range(3):
        response = client.post('/book/b1/review', data=data, follow_redirects=True)
        assert b'You received one moderation warning.' in response.data
        assert b'Your account was suspended.' not in response.data
        assert b'Your VIP status was removed.' not in response.data
    reviews = repo.read('reviews')
    assert len(reviews) == 4
    assert all(review['account_id'] == account_id and review['stars'] == 4 for review in reviews)
    assert reviews[0]['comment'] == 'Excellent book, *******'
    assert all(review['blocked'] and review['comment'] == '' for review in reviews[1:])
    assert weighted_rating(repo.read(), 'b1') == (4, 'normal')
    if account_id:
        staff = repo.read('accounts')[2]
        assert (staff['offense_count'], staff['status'], staff['role']) == (3, 'active', 'SU')
    else:
        restarted = create_app(app.config)
        public_page = restarted.test_client().get('/book/b1').data
        assert b'Excellent book, *******' in public_page
        assert b'<p class="reviews__big">4.0' in public_page
        assert b'badword' not in public_page
        assert b'moderation warning' not in public_page
        assert b'moderation warning' not in client.get('/book/b1').data
        assert repo.read('accounts') == accounts_before
        assert repo.read('reviews') == reviews


def test_vip_demotion_on_third_warning(client, app):
    repo = app.extensions['sbs_repo']
    login(client, 'vip1')
    first = submit_review(repo, 'vip1', 'b1', None, BLOCKED_COMMENT)
    assert first['offense_count'] == 1
    assert first['status'] == 'active'
    clean = submit_review(repo, 'vip1', 'b2', None, 'Fine book')
    assert clean['offense_count'] == 1

    data = {'_csrf': csrf(client), 'comment': BLOCKED_COMMENT}
    second = client.post('/book/b2/review', data=data, follow_redirects=True)
    assert b'Your account was suspended.' not in second.data
    assert b'Your VIP status was removed.' not in second.data
    vip = repo.read('accounts')[1]
    assert (vip['offense_count'], vip['status'], vip['role']) == (2, 'active', 'VC')

    third = client.post('/book/b1/review', data=data, follow_redirects=True)
    assert b'Your account was suspended.' not in third.data
    assert b'Your VIP status was removed.' in third.data
    customer = repo.read('accounts')[1]
    assert (customer['offense_count'], customer['status'], customer['role']) == (3, 'active', 'RC')
    order = purchase(repo, 'vip1', {'b1': 1})
    assert order['total_cents'] == order['subtotal_cents']
    fourth = client.post('/book/b1/review', data=data, follow_redirects=True)
    assert b'Your account was suspended.' in fourth.data


def test_registered_customer_suspension_on_third_warning(client, app):
    repo = app.extensions['sbs_repo']
    for count in (1, 2):
        result = submit_review(repo, 'rc1', 'b1', None, BLOCKED_COMMENT)
        assert (result['offense_count'], result['status']) == (count, 'active')
    login(client)
    data = {'_csrf': csrf(client), 'comment': BLOCKED_COMMENT}
    response = client.post('/book/b1/review', data=data, follow_redirects=True)
    assert b'Your account was suspended. You have been signed out' in response.data
    with client.session_transaction() as session:
        assert 'account_id' not in session
    third = repo.read('accounts')[0]
    assert third['offense_count'] == 3
    assert third['status'] == 'suspended'
    assert third['role'] == 'RC'
    # Signed out, the browser can only post as a visitor, which leaves rc1 alone.
    client.post('/book/b1/review', data={**data, '_csrf': csrf(client)})
    assert repo.read('reviews')[-1]['account_id'] is None
    assert repo.read('accounts')[0] == third
    with pytest.raises(BusinessError, match='Account suspended'):
        submit_review(repo, 'rc1', 'b1', None, BLOCKED_COMMENT)
    assert len(repo.read('reviews')) == 4
    assert login(client).location == '/login'
    assert b'Sign-in denied because your account is suspended.' in client.get('/login').data

    with pytest.raises(BusinessError, match='remove 1 or 2 warnings'):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1'})
    admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'warnings_removed': '1'})
    assert (repo.read('accounts')[0]['offense_count'], repo.read('accounts')[0]['status']) == (2, 'active')
    assert login(client).location == '/'
    again = submit_review(repo, 'rc1', 'b1', None, BLOCKED_COMMENT)
    assert (again['offense_count'], again['status']) == (3, 'suspended')


def test_startup_migrates_legacy_warning_counts_once(app):
    repo = app.extensions['sbs_repo']
    submit_review(repo, 'rc1', 'b1', None, BLOCKED_COMMENT)
    submit_review(repo, 'rc1', 'b1', None, 'badword')
    submit_review(repo, None, 'b1', None, BLOCKED_COMMENT)

    def set_old_count(db):
        del db['review_warning_counts_migrated']
        db['accounts'][0].update(offense_count=2, status='suspended')

    repo.commit(set_old_count)
    expected = repo.read()
    expected['accounts'][0]['offense_count'] = 1
    expected['review_warning_counts_migrated'] = True
    create_app(app.config)
    assert repo.read() == expected

    admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'warnings_removed': '2'})
    assert repo.read('accounts')[0]['offense_count'] == 0
    result = submit_review(repo, 'rc1', 'b1', None, BLOCKED_COMMENT)
    assert (result['offense_count'], result['status']) == (1, 'active')

    def simulate_archived_review(db):
        db['reviews'].pop(0)

    repo.commit(simulate_archived_review)
    create_app(app.config)
    assert repo.read('accounts')[0]['offense_count'] == 1

@pytest.mark.parametrize('deposit', [None, -1, 0, 99, 100, True, 101.5, '101.5'])
def test_invalid_reinstatement_deposits_leave_account_unchanged(app, deposit):
    repo = app.extensions['sbs_repo']

    def suspend(db):
        db['accounts'][0].update(status='suspended', balance_cents=-100)

    repo.commit(suspend)
    before = repo.read()
    with pytest.raises(BusinessError, match='deposit'):
        admin_action(repo, 'su1', 'reinstate', {'account_id': 'rc1', 'deposit_cents': deposit})
    assert repo.read() == before


def test_staff_can_record_deposit_and_reinstate_customer(client, app):
    repo = app.extensions['sbs_repo']

    def suspend(db):
        db['accounts'][0].update(status='suspended', balance_cents=-100, offense_count=1)

    repo.commit(suspend)
    login(client, 'vip1')
    data = {'action': 'reinstate', 'account_id': 'rc1', 'deposit_cents': '101', 'warnings_removed': '1'}
    assert client.post('/admin', data={**data, '_csrf': csrf(client)}).status_code == 403

    login(client, 'su1')
    assert b'Deposit at least $1.01' in client.get('/admin').data
    response = client.post('/admin', data={**data, '_csrf': csrf(client)}, follow_redirects=True)
    assert b'Administrative change saved and audited.' in response.data
    account = repo.read('accounts')[0]
    assert (account['balance_cents'], account['status'], account['offense_count']) == (1, 'active', 0)
    audit = repo.read('audit')[-1]
    assert (audit['action'], audit['staff_id'], audit['target']) == ('reinstate', 'su1', 'rc1')

    customer = app.test_client()
    assert login(customer).location == '/'
    assert customer.get('/account').status_code == 200


@pytest.mark.parametrize(('saved_text', 'should_refresh'), [
    ('An overspending order completes with a $1 fine, then a negative balance suspends purchasing.', True),
    ('Local balance policy for this store.', False),
])
def test_startup_refreshes_only_the_old_builtin_balance_policy(app, saved_text, should_refresh):
    repo = app.extensions['sbs_repo']

    def set_policy(db):
        policy = next(p for p in db['policies'] if p['id'] == 'balance')
        policy['text'] = saved_text

    repo.commit(set_policy)
    create_app(app.config)
    policy = next(p for p in repo.read('policies') if p['id'] == 'balance')
    if should_refresh:
        assert 'negative balance blocks sign-in' in policy['text']
    else:
        assert policy['text'] == saved_text

def test_csrf_rejection(client):
    assert client.post('/login',data={'method':'demo','account_id':'rc1'}).status_code==400

def test_customer_purchase_route(client):
    login(client)
    client.post('/cart/add/b1',data={'_csrf':csrf(client),'quantity':1})
    response=client.post('/checkout',data={'_csrf':csrf(client)},follow_redirects=True)
    assert b'Purchase completed' in response.data
