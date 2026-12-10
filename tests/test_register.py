from io import BytesIO
from pathlib import Path

import pytest
from app import services
from app.biometrics import BiometricUnavailable, save_enrollment
from app.services import BusinessError, register_visitor
from .conftest import csrf, face, login, voice


def sign_up(client, name='Sam Reader', method='face', sample=None, filename='face.jpg'):
    client.get('/register')
    data = {'_csrf': csrf(client), 'name': name, 'method': method}
    if sample is not None:
        data['sample'] = (BytesIO(sample), filename)
    return client.post('/register', data=data)


def biometric_files(app):
    path = Path(app.config['BIOMETRIC_PATH'])
    return sorted(p.name for p in path.iterdir()) if path.exists() else []


def new_accounts(app):
    return [a for a in app.extensions['sbs_repo'].read('accounts') if a['id'] not in ('rc1', 'vip1', 'su1')]


def test_sign_in_page_always_links_to_sign_up(app, client):
    assert b'href="/register">Create an account</a>' in client.get('/login').data
    app.config['DEMO_MODE'] = False
    assert b'href="/register">Create an account</a>' in client.get('/login').data


def test_sign_up_page_renders(client):
    page = client.get('/register')
    assert page.status_code == 200
    assert b'name="name"' in page.data and b'name="sample"' in page.data and b'$0.00' in page.data


def test_signed_in_user_is_sent_home(client):
    login(client)
    assert client.get('/register').location == '/'


def test_sign_up_creates_enrolled_customer_at_zero(app, client, fake_models):
    response = sign_up(client, name='  Sam \n  Reader ', sample=face(0.2))
    assert response.status_code == 302 and response.location == '/login'
    assert b'Account created. Sign in with your face.' in client.get('/login').data

    [account] = new_accounts(app)
    assert {k: v for k, v in account.items() if k != 'id'} == {
        'name': 'Sam Reader', 'role': 'RC', 'status': 'active', 'balance_cents': 0,
        'offense_count': 0, 'enrolled': {'face': True, 'voice': False}}
    assert biometric_files(app) == [account['id'] + '.face.json', account['id'] + '.jpg']

    entry = app.extensions['sbs_repo'].read('audit')[-1]
    assert (entry['action'], entry['staff_id'], entry['target']) == ('register', None, account['id'])


def test_new_customer_signs_in_with_enrolled_face(app, client, fake_models):
    sign_up(client, sample=face(0.2))
    [account] = new_accounts(app)
    client.post('/login', data={'_csrf': csrf(client), 'method': 'face',
                                'sample': (BytesIO(face(0.21)), 'face.jpg')})
    with client.session_transaction() as session:
        assert session['account_id'] == account['id']


def test_voice_sign_up(app, client, fake_models):
    response = sign_up(client, method='voice', sample=voice(1, 0), filename='voice.webm')
    assert response.location == '/login'
    assert b'Sign in with your voice.' in client.get('/login').data
    [account] = new_accounts(app)
    assert account['enrolled'] == {'face': False, 'voice': True}
    assert biometric_files(app) == [account['id'] + '.voice.json', account['id'] + '.wav']


@pytest.mark.parametrize('status, balance', [('active', 100), ('suspended', 100), ('suspended', -100)])
def test_sign_up_rejects_already_enrolled_face(app, client, fake_models, status, balance):
    repo = app.extensions['sbs_repo']

    def hold(db):
        db['accounts'][0].update(status=status, balance_cents=balance)

    repo.commit(hold)
    with app.app_context():
        save_enrollment('rc1', 'face', face(0.2))
    response = sign_up(client, sample=face(0.21))
    assert response.status_code == 400
    assert b'This face or voice is already registered.' in response.data
    assert b'value="Sam Reader"' in response.data
    assert new_accounts(app) == []
    assert biometric_files(app) == ['rc1.face.json', 'rc1.jpg']


def test_same_person_can_enroll_other_method(app, client, fake_models):
    """A face cannot be compared with a voice, so this is a known gap, not a duplicate."""
    with app.app_context():
        save_enrollment('rc1', 'face', face(0.2))
    assert sign_up(client, method='voice', sample=voice(1, 0)).location == '/login'


@pytest.mark.parametrize('form, message', [
    ({'sample': b'null'}, b'Use a clear photo with exactly one face in it.'),
    ({'sample': b'bad'}, b'Use a clear photo with exactly one face in it.'),
    ({'sample': b'null', 'method': 'voice'}, b'Record at least two seconds of speech.'),
    ({}, b'Provide a face photo or voice clip.'),
    ({'sample': b'', 'filename': ''}, b'Provide a face photo or voice clip.'),
    ({'sample': face(0.2), 'name': '   '}, b'Enter a name of 1 to 80 characters.'),
    ({'sample': face(0.2), 'name': 'x' * 81}, b'Enter a name of 1 to 80 characters.'),
    ({'sample': face(0.2), 'method': 'iris'}, b'Choose face or voice.'),
    ({'sample': face(0.2), 'method': ''}, b'Choose face or voice.'),
])
def test_sign_up_rejects_invalid_input(app, client, fake_models, form, message):
    response = sign_up(client, **form)
    assert response.status_code == 400
    assert message in response.data
    assert new_accounts(app) == [] and biometric_files(app) == []


def test_sign_up_fails_closed_without_libraries(app, client, monkeypatch):
    def missing(kind, sample):
        raise BiometricUnavailable('Install optional face-recognition dependencies.')

    monkeypatch.setattr(services, 'embed', missing)
    response = sign_up(client, sample=b'photo')
    assert response.status_code == 400
    assert b'Biometric model unavailable' in response.data
    assert new_accounts(app) == [] and biometric_files(app) == []


def test_failed_commit_removes_saved_sample(app, client, fake_models, monkeypatch):
    repo = app.extensions['sbs_repo']
    audit_before = repo.read('audit')

    def disk_full(change):
        raise OSError('disk full')

    monkeypatch.setattr(repo, 'commit', disk_full)
    response = sign_up(client, sample=face(0.2))
    assert response.status_code == 400
    assert b'We could not save your sample. Try again.' in response.data
    assert biometric_files(app) == []
    monkeypatch.undo()
    assert new_accounts(app) == [] and repo.read('audit') == audit_before


def test_failed_validation_removes_saved_sample(app, fake_models, monkeypatch):
    repo = app.extensions['sbs_repo']
    monkeypatch.setattr(repo, '_validate', lambda db: (_ for _ in ()).throw(ValueError('Invalid store')))
    with app.test_request_context(), pytest.raises(ValueError):
        register_visitor(repo, 'Sam', 'face', face(0.2))
    assert biometric_files(app) == []


def test_simultaneous_sign_ups_with_same_face(app, fake_models, monkeypatch):
    """Another sign-up with the same face commits between this one's check and its commit."""
    repo = app.extensions['sbs_repo']
    real_save = services.save_enrollment
    raced = []

    def save_then_race(*args):
        paths = real_save(*args)
        if not raced:
            raced.append(None)
            raced[0] = register_visitor(repo, 'Twin', 'face', face(0.2))
        return paths

    monkeypatch.setattr(services, 'save_enrollment', save_then_race)
    with app.test_request_context(), pytest.raises(BusinessError, match='already registered'):
        register_visitor(repo, 'Sam', 'face', face(0.2))
    assert [a['name'] for a in new_accounts(app)] == ['Twin']
    assert biometric_files(app) == [raced[0]['id'] + '.face.json', raced[0]['id'] + '.jpg']


def test_activity_log_labels_self_sign_up(app, client, fake_models):
    sign_up(client, sample=face(0.2))
    [account] = new_accounts(app)
    login(client, 'su1')
    page = client.get('/admin').data.decode()
    assert 'New customer signed up: ' + account['id'] in page
    assert 'None,' not in page


@pytest.mark.parametrize('role', ['VC', 'su', '', None])
def test_only_customers_and_staff_can_be_created(app, fake_models, role):
    with app.test_request_context(), pytest.raises(BusinessError, match='customers or store staff'):
        services.create_enrolled_account(app.extensions['sbs_repo'], 'Sam', role, 'face', face(0.2))
    assert new_accounts(app) == [] and biometric_files(app) == [] and fake_models == []


def test_sample_unusable_at_save_time(app, fake_models, monkeypatch):
    def unusable(*args):
        raise ValueError('Unusable biometric sample.')
    monkeypatch.setattr(services, 'save_enrollment', unusable)
    with app.test_request_context(), pytest.raises(BusinessError, match='exactly one face'):
        register_visitor(app.extensions['sbs_repo'], 'Sam', 'face', face(0.2))
    assert new_accounts(app) == []
