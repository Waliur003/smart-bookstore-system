"""Manual-merge feature tests. Run: pytest -q tests/test_pending_fixes.py"""
from io import BytesIO
import importlib
from app.ai import answer
from app.catalog_expansion import EXTRA_BOOKS, expand_catalog
from app.services import submit_review
from .conftest import csrf, login


def test_expand_catalog_is_idempotent(app):
    repo = app.extensions['sbs_repo']
    before = len(repo.read('books'))
    assert expand_catalog(repo) == len(EXTRA_BOOKS)
    assert len(repo.read('books')) == before + len(EXTRA_BOOKS)
    assert expand_catalog(repo) == 0
    assert len(repo.read('books')) == before + len(EXTRA_BOOKS)


def test_staff_sees_blocked_censored_reviews(client, app):
    repo = app.extensions['sbs_repo']
    submit_review(repo, 'rc1', 'b1', '4', 'badword badword badword badword')
    review = repo.read('reviews')[-1]
    assert review['blocked'] is True
    assert review['comment'] == ''
    assert 'badword' not in review['staff_preview']
    assert review['staff_preview'].count('*******') == 4

    login(client, 'rc1')
    assert client.get('/admin').status_code == 403
    client.post('/logout', data={'_csrf': csrf(client)})
    login(client, 'su1')
    page = client.get('/admin').data.decode()
    assert 'Blocked reviews (1)' in page
    assert 'Pride and Prejudice' in page
    assert 'Alex Customer' in page
    assert '*******' in page


def test_customer_and_vip_chat_answers_are_different(app):
    db = app.extensions['sbs_repo'].read()
    rc = next(a for a in db['accounts'] if a['id'] == 'rc1')
    vip = next(a for a in db['accounts'] if a['id'] == 'vip1')
    with app.app_context():
        standard = answer(db, rc, 'What are my membership benefits?')
        premium = answer(db, vip, 'What are my membership benefits?')
        visitor = answer(db, None, 'What is my membership status?')
    assert 'registered customer' in standard['text'].lower()
    assert '4 completed' in standard['text'].lower()
    assert '10%' in premium['text']
    assert 'VIP' in premium['text']
    assert standard['text'] != premium['text']
    assert standard['source'] == premium['source'] == 'from your account records'
    assert visitor['source'] == 'login required'


def test_local_speech_endpoints_are_optional(client, app, monkeypatch):
    client.get('/voice')
    token = csrf(client)
    assert client.post('/api/voice/transcribe', data={'_csrf': token}).status_code == 404
    assert client.post('/api/voice/speak', data={'_csrf': token, 'text': 'Hello'}).status_code == 404
    app.config['LOCAL_SPEECH'] = True
    app_module = importlib.import_module('app')
    monkeypatch.setattr(app_module, 'transcribe', lambda raw, content_type: 'search Frankenstein')
    monkeypatch.setattr(app_module, 'synthesize', lambda text: b'RIFFmock-wav')
    transcribed = client.post('/api/voice/transcribe', data={
        '_csrf': token, 'audio': (BytesIO(b'test-audio'), 'voice.webm')
    }, content_type='multipart/form-data')
    assert transcribed.status_code == 200
    assert transcribed.json['text'] == 'search Frankenstein'
    tts = client.post('/api/voice/speak', data={'_csrf': token, 'text': 'Hello'})
    assert tts.status_code == 200 and tts.data.startswith(b'RIFF')
    assert tts.mimetype == 'audio/wav'
