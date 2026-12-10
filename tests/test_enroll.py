import re
from io import BytesIO
from pathlib import Path

import pytest
from app import services
from app.biometrics import BiometricUnavailable
from app.services import BusinessError, enroll_account, register_visitor
from .conftest import csrf, face, login, voice

ALREADY_ENROLLED = 'Your account already has a face or voice for signing in. It cannot be changed.'


def signed_in(client, account_id='rc1'):
    """Sign in with demo login and load a page, so the "Signed in" message is shown and cleared."""
    login(client, account_id)
    client.get('/')


def enroll(client, method='face', sample=None, token=True):
    data = {'method': method}
    if token:
        data['_csrf'] = csrf(client)
    if sample is not None:
        data['sample'] = (BytesIO(sample), 'sample')
    return client.post('/account/enroll', data=data)


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


def account(app, account_id='rc1'):
    return next(a for a in app.extensions['sbs_repo'].read('accounts') if a['id'] == account_id)


def files(app):
    path = Path(app.config['BIOMETRIC_PATH'])
    return sorted(p.name for p in path.iterdir()) if path.exists() else []


def face_login(app, sample):
    other = app.test_client()
    other.get('/login')
    other.post('/login', data={'_csrf': csrf(other), 'method': 'face', 'sample': (BytesIO(sample), 'face.jpg')})
    with other.session_transaction() as session:
        return session.get('account_id')


@pytest.mark.parametrize('account_id, role', [('rc1', 'RC'), ('vip1', 'VC'), ('su1', 'SU')])
def test_built_in_account_enrolls_face_and_signs_in_with_it(client, app, fake_models, account_id, role):
    signed_in(client, account_id)
    response = enroll(client, sample=face(0.2))
    assert response.status_code == 302 and response.location == '/account'
    assert flashes(client) == ['Your face is saved. Use it to sign in from now on.']
    after = account(app, account_id)
    assert after['enrolled'] == {'face': True, 'voice': False} and after['role'] == role
    assert files(app) == [account_id + '.face.json', account_id + '.jpg']
    entry = app.extensions['sbs_repo'].read('audit')[-1]
    assert (entry['action'], entry['target'], entry['staff_id']) == ('enroll', account_id, None)
    assert face_login(app, face(0.21)) == account_id


def test_voice_enrollment_shows_on_staff_dashboard(client, app, fake_models):
    signed_in(client, 'su1')
    enroll(client, method='voice', sample=voice(1, 0))
    assert account(app, 'su1')['enrolled'] == {'face': False, 'voice': True}
    page = client.get('/admin').data.decode()
    staff = page[page.index('Staff accounts</h2>'):page.index('id="p-mod"')]
    assert 'Jordan Staff</strong> (you)<br><span class="muted">Signs in with their voice' in staff
    assert 'Set up face or voice sign-in: su1' in page


def test_enrolled_account_cannot_enroll_again(client, app, fake_models):
    signed_in(client)
    enroll(client, sample=face(0.2))
    flashes(client)
    client.get('/account')
    audit = app.extensions['sbs_repo'].read('audit')
    for method, sample in (('voice', voice(1, 0)), ('face', face(0.6))):
        enroll(client, method=method, sample=sample)
        assert flashes(client) == [ALREADY_ENROLLED]
        client.get('/account')
    assert account(app)['enrolled'] == {'face': True, 'voice': False}
    assert files(app) == ['rc1.face.json', 'rc1.jpg']
    assert app.extensions['sbs_repo'].read('audit') == audit


def test_signed_up_account_is_already_enrolled(client, app, fake_models):
    with app.test_request_context():
        sam = register_visitor(app.extensions['sbs_repo'], 'Sam', 'face', face(0.2))
    with app.test_request_context(), pytest.raises(BusinessError, match='already has a face or voice'):
        enroll_account(app.extensions['sbs_repo'], sam['id'], 'voice', voice(1, 0))
    assert files(app) == [sam['id'] + '.face.json', sam['id'] + '.jpg']


def test_face_registered_to_another_account_is_refused(client, app, fake_models):
    with app.test_request_context():
        register_visitor(app.extensions['sbs_repo'], 'Sam', 'face', face(0.2))
    signed_in(client)
    enroll(client, sample=face(0.21))
    assert flashes(client) == ['This face or voice is already registered.']
    assert account(app)['enrolled'] == {'face': False, 'voice': False}
    assert not any(name.startswith('rc1.') for name in files(app))


@pytest.mark.parametrize('form, message', [
    ({'sample': b'null'}, 'We could not use that photo. Use a clear photo with exactly one face in it.'),
    ({'sample': b'bad'}, 'We could not use that photo. Use a clear photo with exactly one face in it.'),
    ({'sample': b'null', 'method': 'voice'}, 'We could not use that clip. Record at least two seconds of speech.'),
    ({}, 'Provide a face photo or voice clip.'),
    ({'sample': face(0.2), 'method': 'iris'}, 'Choose face or voice.'),
])
def test_invalid_input_changes_nothing(client, app, fake_models, form, message):
    signed_in(client)
    response = enroll(client, **form)
    assert response.location == '/account'
    assert flashes(client) == [message]
    assert account(app)['enrolled'] == {'face': False, 'voice': False} and files(app) == []


def test_visitor_is_sent_to_sign_in(client, app, fake_models):
    client.get('/login')
    assert enroll(client, sample=face(0.2)).location == '/login'
    assert files(app) == [] and fake_models == []


def test_csrf_token_required(client, app, fake_models):
    signed_in(client)
    assert enroll(client, sample=face(0.2), token=False).status_code == 400
    assert account(app)['enrolled'] == {'face': False, 'voice': False}


@pytest.mark.parametrize('account_id, fields', [
    ('nobody', {}),
    ('rc1', {'status': 'suspended'}),
    ('rc1', {'balance_cents': -100}),
])
def test_service_checks_account_before_processing_sample(app, fake_models, account_id, fields):
    repo = app.extensions['sbs_repo']
    def change(db):
        next(a for a in db['accounts'] if a['id'] == 'rc1').update(fields)
    repo.commit(change)
    with app.test_request_context(), pytest.raises(BusinessError):
        enroll_account(repo, account_id, 'face', face(0.2))
    assert fake_models == [] and files(app) == []


def test_missing_libraries_fail_closed(client, app, monkeypatch):
    def missing(kind, sample):
        raise BiometricUnavailable('Install optional face-recognition dependencies.')
    monkeypatch.setattr(services, 'embed', missing)
    signed_in(client)
    enroll(client, sample=b'photo')
    assert flashes(client)[0].startswith('Biometric model unavailable')
    assert account(app)['enrolled'] == {'face': False, 'voice': False}


def test_failed_save_removes_sample(client, app, fake_models, monkeypatch):
    signed_in(client)
    repo = app.extensions['sbs_repo']
    monkeypatch.setattr(repo, 'commit', lambda change: (_ for _ in ()).throw(OSError('disk full')))
    enroll(client, sample=face(0.2))
    assert flashes(client) == ['We could not save your sample. Try again.']
    assert files(app) == []
    monkeypatch.undo()
    assert account(app)['enrolled'] == {'face': False, 'voice': False}


def test_sample_file_already_on_disk_is_kept(app, fake_models):
    """A sample copied in by hand is never overwritten."""
    folder = Path(app.config['BIOMETRIC_PATH'])
    folder.mkdir(parents=True)
    (folder / 'rc1.jpg').write_bytes(face(0.7))
    with app.test_request_context(), pytest.raises(BusinessError, match='already has a face or voice'):
        enroll_account(app.extensions['sbs_repo'], 'rc1', 'face', face(0.2))
    assert files(app) == ['rc1.jpg'] and (folder / 'rc1.jpg').read_bytes() == face(0.7)


def test_same_face_registered_during_enrollment(app, fake_models, monkeypatch):
    """Someone signs up with the same face between the enrollment's check and its commit."""
    repo = app.extensions['sbs_repo']
    real_save = services.save_enrollment
    raced = []

    def race_then_save(*args):
        if not raced:
            raced.append(None)  # set first: the nested call saves through this function too
            raced[0] = register_visitor(repo, 'Twin', 'face', face(0.2))
        return real_save(*args)

    monkeypatch.setattr(services, 'save_enrollment', race_then_save)
    with app.test_request_context(), pytest.raises(BusinessError, match='already registered'):
        enroll_account(repo, 'rc1', 'face', face(0.2))
    assert account(app)['enrolled'] == {'face': False, 'voice': False}
    assert files(app) == [raced[0]['id'] + '.face.json', raced[0]['id'] + '.jpg']


def test_two_enrollments_at_once_keep_only_the_first(app, fake_models, monkeypatch):
    """A face and a voice enrollment for the same account race; one method per account remains."""
    repo = app.extensions['sbs_repo']
    real_save = services.save_enrollment
    raced = []

    def save_then_race(*args):
        paths = real_save(*args)
        if not raced:
            raced.append(None)  # set first: the nested call saves through this function too
            raced[0] = enroll_account(repo, 'rc1', 'voice', voice(1, 0))
        return paths

    monkeypatch.setattr(services, 'save_enrollment', save_then_race)
    with app.test_request_context(), pytest.raises(BusinessError, match='already has a face or voice'):
        enroll_account(repo, 'rc1', 'face', face(0.2))
    assert account(app)['enrolled'] == {'face': False, 'voice': True}
    assert files(app) == ['rc1.voice.json', 'rc1.wav']


def test_account_page_offers_setup_only_until_enrolled(client, app, fake_models):
    signed_in(client, 'su1')
    app.config['DEMO_MODE'] = False
    page = client.get('/account').data.decode()
    form = page[page.index('action="/account/enroll"'):]
    form = form[:form.index('</form>')]
    assert 'enctype="multipart/form-data"' in form and 'data-capture' in form
    assert 'id="enroll-face"' in form and 'id="enroll-voice"' in form
    [sample] = re.findall(r'<input type="file" name="sample"[^>]*>', form)
    assert ' hidden' in sample  # no hand-picked files outside demo mode
    assert 'Open the staff dashboard' in page
    app.config['DEMO_MODE'] = True
    enroll(client, sample=face(0.2))
    page = client.get('/account').data.decode()
    assert '/account/enroll' not in page and 'You sign in with your face.' in page


def test_customer_account_page_keeps_wallet_and_funds(client, app):
    signed_in(client)
    page = client.get('/account').data.decode()
    assert page.index('Set up face or voice sign-in') < page.index('Add funds')
    assert 'action="/account/add-funds"' in page
