import re
from io import BytesIO
from pathlib import Path

import pytest
from app import services
from app.biometrics import BiometricUnavailable, save_enrollment
from app.services import BusinessError, create_staff
from .conftest import csrf, face, login, voice


def new_staff(app):
    return [a for a in app.extensions['sbs_repo'].read('accounts') if a['role'] == 'SU' and a['id'] != 'su1']


def files(app):
    path = Path(app.config['BIOMETRIC_PATH'])
    return sorted(p.name for p in path.iterdir()) if path.exists() else []


def post_staff(client, name='Riley Clerk', method='face', sample=None, token=True):
    data = {'name': name, 'method': method}
    if token:
        data['_csrf'] = csrf(client)
    if sample is not None:
        data['sample'] = (BytesIO(sample), 'sample')
    return client.post('/admin/staff', data=data)


def staff_login(client, account_id='su1'):
    """Sign in and load a page, so the "Signed in" message is shown and cleared."""
    login(client, account_id)
    client.get('/')


def flashes(client):
    with client.session_transaction() as session:
        return [message for _, message in session.get('_flashes', [])]


def test_staff_creates_enrolled_staff_account(client, app, fake_models):
    staff_login(client)
    response = post_staff(client, name='  Riley   Clerk ', sample=face(0.2))
    assert response.status_code == 302 and response.location == '/admin'
    assert flashes(client) == ['Staff account created for Riley Clerk. They sign in with their face.']
    [riley] = new_staff(app)
    assert {k: v for k, v in riley.items() if k != 'id'} == {
        'name': 'Riley Clerk', 'role': 'SU', 'status': 'active', 'balance_cents': 0,
        'offense_count': 0, 'enrolled': {'face': True, 'voice': False}}
    assert files(app) == [riley['id'] + '.face.json', riley['id'] + '.jpg']
    entry = app.extensions['sbs_repo'].read('audit')[-1]
    assert (entry['action'], entry['staff_id'], entry['target']) == ('create_staff', 'su1', riley['id'])


def test_new_staff_signs_in_with_own_face_and_reaches_dashboard(client, app, fake_models):
    staff_login(client)
    post_staff(client, sample=face(0.2))
    [riley] = new_staff(app)
    other = app.test_client()
    other.get('/login')
    other.post('/login', data={'_csrf': csrf(other), 'method': 'face', 'sample': (BytesIO(face(0.21)), 'face.jpg')})
    with other.session_transaction() as session:
        assert session['account_id'] == riley['id']
    assert other.get('/admin').status_code == 200


def test_voice_staff_account(client, app, fake_models):
    staff_login(client)
    post_staff(client, method='voice', sample=voice(1, 0))
    [riley] = new_staff(app)
    assert riley['enrolled'] == {'face': False, 'voice': True}
    assert flashes(client) == ['Staff account created for Riley Clerk. They sign in with their voice.']


@pytest.mark.parametrize('account_id', ['rc1', 'vip1'])
def test_customers_cannot_create_staff(client, app, fake_models, account_id):
    staff_login(client, account_id)
    assert post_staff(client, sample=face(0.2)).status_code == 403
    assert new_staff(app) == [] and files(app) == []


def test_visitor_is_sent_to_sign_in(client, app, fake_models):
    client.get('/login')
    assert post_staff(client, sample=face(0.2)).location == '/login'
    assert new_staff(app) == [] and files(app) == []


def test_csrf_token_required(client, app, fake_models):
    staff_login(client)
    assert post_staff(client, sample=face(0.2), token=False).status_code == 400
    assert new_staff(app) == []


def test_staff_cannot_enroll_own_face_again(client, app, fake_models):
    with app.app_context():
        save_enrollment('su1', 'face', face(0.2))
    staff_login(client)
    post_staff(client, name='Jordan Again', sample=face(0.21))
    assert flashes(client) == ['This face or voice is already registered.']
    assert new_staff(app) == [] and files(app) == ['su1.face.json', 'su1.jpg']


def test_customer_face_cannot_become_staff(client, app, fake_models):
    with app.app_context():
        save_enrollment('rc1', 'face', face(0.2))
    staff_login(client)
    post_staff(client, sample=face(0.2))
    assert flashes(client) == ['This face or voice is already registered.']
    assert new_staff(app) == []


@pytest.mark.parametrize('form, message', [
    ({'sample': b'null'}, 'We could not use that photo. Use a clear photo with exactly one face in it.'),
    ({}, 'Provide a face photo or voice clip.'),
    ({'sample': face(0.2), 'name': ' '}, 'Enter a name of 1 to 80 characters.'),
    ({'sample': face(0.2), 'method': 'iris'}, 'Choose face or voice.'),
])
def test_invalid_staff_input(client, app, fake_models, form, message):
    staff_login(client)
    response = post_staff(client, **form)
    assert response.location == '/admin'
    assert flashes(client) == [message]
    assert new_staff(app) == [] and files(app) == []


def test_missing_libraries_fail_closed(client, app, monkeypatch):
    def missing(kind, sample):
        raise BiometricUnavailable('Install optional face-recognition dependencies.')
    monkeypatch.setattr(services, 'embed', missing)
    staff_login(client)
    post_staff(client, sample=b'photo')
    assert flashes(client)[0].startswith('Biometric model unavailable')
    assert new_staff(app) == []


@pytest.mark.parametrize('actor', ['rc1', 'nobody', None])
def test_service_checks_staff_before_processing_sample(app, fake_models, actor):
    with app.test_request_context(), pytest.raises(BusinessError, match='Not authorized'):
        create_staff(app.extensions['sbs_repo'], actor, 'Riley', 'face', face(0.2))
    assert fake_models == [] and files(app) == []


def test_new_staff_is_not_a_demo_account_or_customer(client, app, fake_models):
    staff_login(client)
    post_staff(client, sample=face(0.2))
    [riley] = new_staff(app)
    page = client.get('/login').data.decode()
    assert riley['id'] not in page
    dashboard = client.get('/admin').data.decode()
    customers = dashboard[dashboard.index('Customer balances'):dashboard.index('Staff accounts</h2>')]
    assert 'Riley Clerk' not in customers


def test_dashboard_has_add_staff_dialog(client, app):
    staff_login(client)  # demo login needs DEMO_MODE; then render the page with it off
    app.config['DEMO_MODE'] = False
    page = client.get('/admin').data.decode()
    assert 'data-open="add-staff"' in page
    dialog = page[page.index('<dialog class="modal" id="add-staff"'):]
    dialog = dialog[:dialog.index('</dialog>')]
    assert 'action="/admin/staff"' in dialog and 'enctype="multipart/form-data"' in dialog
    assert 'data-capture' in dialog and 'id="staff-face"' in dialog and 'id="staff-voice"' in dialog
    assert 'Capture <strong>their</strong> face or voice, not yours' in dialog
    [sample] = re.findall(r'<input type="file" name="sample"[^>]*>', dialog)
    assert ' hidden' in sample  # no hand-picked files outside demo mode


def test_staff_list_and_activity_log(client, app, fake_models):
    staff_login(client)
    post_staff(client, sample=face(0.2))
    [riley] = new_staff(app)
    page = client.get('/admin').data.decode()
    staff = page[page.index('Staff accounts</h2>'):page.index('id="p-mod"')]
    assert 'Jordan Staff</strong> (you)' in staff and 'Built-in demo account' in staff
    assert 'Riley Clerk</strong><br><span class="muted">Signs in with their face' in staff
    assert 'Added a staff account: ' + riley['id'] in page
    assert 'su1, ' in page[page.index('Added a staff account'):]


def test_failed_save_removes_staff_sample(client, app, fake_models, monkeypatch):
    staff_login(client)
    repo = app.extensions['sbs_repo']
    monkeypatch.setattr(repo, 'commit', lambda change: (_ for _ in ()).throw(OSError('disk full')))
    post_staff(client, sample=face(0.2))
    assert flashes(client) == ['We could not save the sample. Try again.']
    assert files(app) == []
    monkeypatch.undo()
    assert new_staff(app) == []
