import json

import pytest
from app import biometrics, create_app

@pytest.fixture
def app(tmp_path):
    application=create_app({'TESTING':True,'DATA_PATH':str(tmp_path/'store.json'),'BIOMETRIC_PATH':str(tmp_path/'biometrics'),'SECRET_KEY':'test-secret','DEMO_MODE':True})
    return application

@pytest.fixture
def client(app):return app.test_client()

def csrf(client):
    with client.session_transaction() as sess:return sess['csrf']

def login(client,account_id='rc1'):
    client.get('/login')
    return client.post('/login',data={'_csrf':csrf(client),'method':'demo','account_id':account_id},
                       environ_overrides={'REMOTE_ADDR':'127.0.0.1'})


FACE = 128
VOICE = 256


def face(value):
    """A fake face sample whose embedding is `value` repeated across all dimensions."""
    return json.dumps([value] * FACE).encode()


def voice(*values):
    """A fake voice sample; the embedding repeats `values` to fill 256 dimensions."""
    return json.dumps((list(values) * VOICE)[:VOICE]).encode()


@pytest.fixture
def fake_models(monkeypatch):
    """Replace the optional model libraries: a sample's bytes are its embedding as JSON.

    b'bad' fails decoding, and b'null' decodes but has no usable face or speech.
    """
    calls = []

    def media(raw):
        return None if raw == b'bad' else raw

    def vector(data):
        calls.append(data)
        return json.loads(data)

    for kind in ('face', 'voice'):
        monkeypatch.setattr(biometrics, f'_{kind}_media', media)
        monkeypatch.setattr(biometrics, f'_{kind}_vector', vector)
    return calls
