import io
import json
import subprocess
import wave
from pathlib import Path

import pytest
from app import biometrics, create_app
from app.biometrics import (BiometricUnavailable, best_match, delete_enrollment, embed, recognize,
                            save_enrollment)
from .conftest import FACE, VOICE, csrf, face, voice

@pytest.fixture
def ctx(app):
    with app.app_context():
        yield Path(app.config['BIOMETRIC_PATH'])


def accounts(*ids):
    return [{'id': i} for i in ids]


def test_embed_returns_vector_or_none(ctx, fake_models):
    assert embed('face', face(0.1)) == [0.1] * FACE
    assert embed('face', b'bad') is None
    assert embed('face', b'null') is None
    assert embed('voice', b'') is None
    with pytest.raises(BiometricUnavailable):
        embed('iris', face(0.1))


def test_embed_rejects_wrong_vector_size(ctx, fake_models):
    with pytest.raises(ValueError):
        embed('face', json.dumps([0.1] * 3).encode())


def test_save_enrollment_writes_sample_and_embedding(ctx, fake_models):
    paths = save_enrollment('acct1', 'face', face(0.2))
    assert paths == [ctx / 'acct1.jpg', ctx / 'acct1.face.json']
    assert (ctx / 'acct1.jpg').read_bytes() == face(0.2)
    record = json.loads((ctx / 'acct1.face.json').read_text())
    assert (record['account_id'], record['kind'], record['model']) == ('acct1', 'face', 'dlib-resnet-v1')
    assert record['vector'] == [0.2] * FACE
    assert sorted(p.name for p in ctx.iterdir()) == ['acct1.face.json', 'acct1.jpg']


def test_save_enrollment_reuses_supplied_vector(ctx, fake_models):
    save_enrollment('acct1', 'voice', voice(1, 0), vector=[0.5] * VOICE)
    assert fake_models == []
    assert json.loads((ctx / 'acct1.voice.json').read_text())['vector'] == [0.5] * VOICE
    assert (ctx / 'acct1.wav').is_file()


def test_save_enrollment_never_overwrites(ctx, fake_models):
    save_enrollment('acct1', 'face', face(0.2))
    with pytest.raises(FileExistsError):
        save_enrollment('acct1', 'face', face(0.9))
    assert (ctx / 'acct1.jpg').read_bytes() == face(0.2)


@pytest.mark.parametrize('account_id', ['../escape', 'a/b', '', 'x' * 65, None, 'rc1.jpg'])
def test_save_enrollment_rejects_unsafe_ids(ctx, fake_models, account_id):
    with pytest.raises(ValueError):
        save_enrollment(account_id, 'face', face(0.2))
    assert not ctx.exists()


@pytest.mark.parametrize('sample', [b'bad', b'null', b''])
def test_save_enrollment_rejects_unusable_samples(ctx, fake_models, sample):
    with pytest.raises(ValueError):
        save_enrollment('acct1', 'face', sample)
    assert not ctx.exists()


def test_save_enrollment_removes_partial_files(ctx, fake_models, monkeypatch):
    real_write = biometrics.write_atomic

    def fail_on_json(path, data):
        if Path(path).suffix == '.json':
            raise OSError('disk full')
        real_write(path, data)

    monkeypatch.setattr(biometrics, 'write_atomic', fail_on_json)
    with pytest.raises(OSError):
        save_enrollment('acct1', 'face', face(0.2))
    assert list(ctx.iterdir()) == []


def test_delete_enrollment(ctx, fake_models):
    save_enrollment('acct1', 'face', face(0.2))
    delete_enrollment('acct1', 'face')
    delete_enrollment('acct1', 'face')
    assert list(ctx.iterdir()) == []


def test_best_match_picks_closest_face_within_threshold(ctx, fake_models):
    save_enrollment('near', 'face', face(0.03))   # distance 0.34
    save_enrollment('nearer', 'face', face(0.01))  # distance 0.11
    save_enrollment('far', 'face', face(0.05))     # distance 0.57, over 0.47
    assert best_match('face', [0.0] * FACE, accounts('far', 'near', 'nearer')) == 'nearer'
    assert best_match('face', [0.0] * FACE, accounts('far', 'near')) == 'near'
    assert best_match('face', [0.0] * FACE, accounts('far')) is None


def test_best_match_uses_voice_similarity(ctx, fake_models):
    save_enrollment('same', 'voice', voice(1, 0))
    save_enrollment('close', 'voice', voice(1, 0.4))   # cosine 0.93
    save_enrollment('other', 'voice', voice(0, 1))     # cosine 0
    assert best_match('voice', [1.0, 0.0] * (VOICE // 2), accounts('other', 'close', 'same')) == 'same'
    assert best_match('voice', [1.0, 0.0] * (VOICE // 2), accounts('other', 'close')) == 'close'
    assert best_match('voice', [1.0, 0.0] * (VOICE // 2), accounts('other')) is None


def test_best_match_keeps_face_and_voice_separate(ctx, fake_models):
    save_enrollment('acct1', 'face', face(0.0))
    assert best_match('voice', [1.0] * VOICE, accounts('acct1')) is None


def test_best_match_includes_suspended_and_skips_unenrolled(ctx, fake_models):
    save_enrollment('held', 'face', face(0.0))
    people = [{'id': 'fresh', 'status': 'active'}, {'id': 'held', 'status': 'suspended'}, {'id': '../x'}]
    assert best_match('face', [0.0] * FACE, people) == 'held'


def test_best_match_reads_cached_embedding(ctx, fake_models):
    save_enrollment('acct1', 'face', face(0.0))
    (ctx / 'acct1.jpg').write_bytes(b'bad')
    fake_models.clear()
    assert best_match('face', [0.0] * FACE, accounts('acct1')) == 'acct1'
    assert fake_models == []


def test_best_match_falls_back_to_sample_file(ctx, fake_models):
    ctx.mkdir()
    (ctx / 'rc1.jpg').write_bytes(face(0.0))
    assert best_match('face', [0.0] * FACE, accounts('rc1')) == 'rc1'


@pytest.mark.parametrize('cache', ['not json', '[]', '{"kind": "face", "model": "old", "vector": []}',
                                   json.dumps({'kind': 'face', 'model': 'dlib-resnet-v1', 'vector': [0] * 3})])
def test_best_match_ignores_unusable_cache(ctx, fake_models, cache):
    ctx.mkdir()
    (ctx / 'rc1.face.json').write_text(cache)
    assert best_match('face', [0.0] * FACE, accounts('rc1')) is None
    (ctx / 'rc1.jpg').write_bytes(face(0.0))
    assert best_match('face', [0.0] * FACE, accounts('rc1')) == 'rc1'


def test_recognize_matches_or_rejects(ctx, fake_models):
    save_enrollment('rc1', 'face', face(0.0))
    assert recognize('face', face(0.01), accounts('rc1', 'vip1')) == 'rc1'
    assert recognize('face', face(0.5), accounts('rc1', 'vip1')) is None
    assert recognize('face', b'null', accounts('rc1')) is None
    assert sorted(p.name for p in ctx.iterdir()) == ['rc1.face.json', 'rc1.jpg']


def test_face_login_route_uses_saved_embedding(client, app, fake_models):
    with app.app_context():
        save_enrollment('vip1', 'face', face(0.0))
    client.get('/login')
    response = client.post('/login', data={
        '_csrf': csrf(client), 'method': 'face', 'sample': (io.BytesIO(face(0.01)), 'face.jpg'),
    })
    assert response.location == '/'
    with client.session_transaction() as session:
        assert session['account_id'] == 'vip1'


def test_face_login_route_denies_no_match(client, app, fake_models):
    with app.app_context():
        save_enrollment('vip1', 'face', face(0.0))
    client.get('/login')
    response = client.post('/login', data={
        '_csrf': csrf(client), 'method': 'face', 'sample': (io.BytesIO(face(0.4)), 'face.jpg'),
    }, follow_redirects=True)
    assert b'Login denied. No matching enrolled account.' in response.data
    with client.session_transaction() as session:
        assert 'account_id' not in session


def test_login_route_fails_closed_without_libraries(client, monkeypatch):
    def missing(raw):
        raise BiometricUnavailable('Install optional face-recognition dependencies.')

    monkeypatch.setattr(biometrics, '_face_media', missing)
    client.get('/login')
    response = client.post('/login', data={
        '_csrf': csrf(client), 'method': 'face', 'sample': (io.BytesIO(b'x'), 'face.jpg'),
    }, follow_redirects=True)
    assert b'Biometric model unavailable' in response.data
    with client.session_transaction() as session:
        assert 'account_id' not in session


# Media normalisation, without the model libraries.

def test_voice_media_wraps_ffmpeg_pcm_as_wav(monkeypatch):
    pcm = b'\x01\x00' * 16000 + b'\x07'  # one second, plus a stray odd byte
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, pcm, b''))
    with wave.open(io.BytesIO(biometrics._voice_media(b'webm')), 'rb') as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, 16000, 16000)


def test_voice_media_handles_ffmpeg_failures(monkeypatch):
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 1, b'', b'bad input'))
    assert biometrics._voice_media(b'junk') is None

    def timeout(*a, **k):
        raise subprocess.TimeoutExpired('ffmpeg', 15)

    monkeypatch.setattr(subprocess, 'run', timeout)
    assert biometrics._voice_media(b'junk') is None

    def missing(*a, **k):
        raise FileNotFoundError('ffmpeg')

    monkeypatch.setattr(subprocess, 'run', missing)
    with pytest.raises(BiometricUnavailable):
        biometrics._voice_media(b'junk')


def test_face_media_normalises_to_metadata_free_jpeg():
    Image = pytest.importorskip('PIL.Image')
    exif = Image.Exif()
    exif[0x0112] = 6       # Orientation: rotate 90 degrees
    exif[0x010F] = 'Cam'   # Make
    source = io.BytesIO()
    Image.new('RGBA', (4000, 2000), (10, 20, 30, 255)).save(source, 'PNG', exif=exif)
    jpeg = biometrics._face_media(source.getvalue())
    with Image.open(io.BytesIO(jpeg)) as image:
        assert (image.format, image.mode, image.size) == ('JPEG', 'RGB', (640, 1280))
        assert not image.getexif()
    assert biometrics._face_media(b'not an image') is None


@pytest.mark.parametrize('boxes, expected', [
    ([], None),
    ([(0, 100, 100, 0)], 'main'),
    ([(0, 40, 40, 0), (0, 400, 200, 200)], 'main'),       # small false face is ignored
    ([(0, 100, 100, 0), (0, 160, 49, 111)], 'main'),     # 49 x 49 is under 25% of 100 x 100
    ([(0, 100, 100, 0), (0, 150, 50, 100)], None),       # 50 x 50 is exactly 25%: ambiguous
    ([(0, 100, 100, 0), (0, 200, 90, 110)], None),       # two people of similar size
])
def test_face_vector_uses_the_one_main_face(monkeypatch, boxes, expected):
    """The real detector reported a 43 x 41 px false face in a JPEG-compressed portrait."""
    import sys
    import types
    used = []
    fake = types.SimpleNamespace(
        load_image_file=lambda f: 'image',
        face_locations=lambda image: list(boxes),
        face_encodings=lambda image, known_face_locations: used.extend(known_face_locations) or [[0.5] * FACE])
    monkeypatch.setitem(sys.modules, 'face_recognition', fake)
    vector = biometrics._face_vector(b'jpeg')
    if expected is None:
        assert vector is None
    else:
        largest = max(boxes, key=lambda b: (b[2] - b[0]) * (b[1] - b[3]))
        assert (vector, used) == ([0.5] * FACE, [largest])


# Account schema.

def test_seed_accounts_have_enrolled_flags(app):
    for account in app.extensions['sbs_repo'].read('accounts'):
        assert account['enrolled'] == {'face': False, 'voice': False}


@pytest.mark.parametrize('enrolled', [None, {}, {'face': False}, {'face': 1, 'voice': False},
                                      {'face': False, 'voice': False, 'iris': False}, [False, False]])
def test_repository_rejects_bad_enrolled_flags(app, enrolled):
    repo = app.extensions['sbs_repo']
    before = repo.read()

    def corrupt(db):
        db['accounts'][0]['enrolled'] = enrolled

    with pytest.raises(ValueError):
        repo.commit(corrupt)
    assert repo.read() == before


def test_legacy_store_gains_enrolled_flags(tmp_path):
    store = tmp_path / 'legacy.json'
    store.write_text(json.dumps({
        'accounts': [
            {'id': 'rc1', 'name': 'A', 'role': 'RC', 'status': 'active', 'balance_cents': 5, 'offense_count': 0},
            {'id': 'su1', 'name': 'S', 'role': 'SU', 'status': 'active', 'balance_cents': 0, 'offense_count': 0,
             'enrolled': {'face': True}},
        ],
        'books': [], 'orders': [], 'reviews': [], 'audit': [], 'taboo_words': [], 'policies': [],
        'review_warning_counts_migrated': True,
    }))
    app = create_app({'TESTING': True, 'DATA_PATH': str(store), 'BIOMETRIC_PATH': str(tmp_path / 'bio'),
                      'SECRET_KEY': 'test-secret'})
    flags = {a['id']: a['enrolled'] for a in app.extensions['sbs_repo'].read('accounts')}
    assert flags == {'rc1': {'face': False, 'voice': False}, 'su1': {'face': True, 'voice': False}}


# Voice embedding step, with a stand-in for the resemblyzer model.

def wav(seconds, rate=16000, channels=1):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b'\x10\x00' * int(seconds * rate) * channels)
    return out.getvalue()


@pytest.fixture
def fake_resemblyzer(monkeypatch):
    """preprocess_wav keeps `trim['keep']` samples (all by default); the encoder counts its creations."""
    np = pytest.importorskip('numpy')
    import sys
    import types
    trim, made = {'keep': None}, []

    class Encoder:
        def __init__(self, device, verbose):
            made.append(device)

        def embed_utterance(self, audio):
            return np.full(VOICE, 0.5, dtype=np.float32)

    def preprocess_wav(audio, source_sr):
        assert source_sr == 16000 and audio.dtype == np.float32
        return audio if trim['keep'] is None else audio[:trim['keep']]

    monkeypatch.setitem(sys.modules, 'resemblyzer', types.SimpleNamespace(VoiceEncoder=Encoder, preprocess_wav=preprocess_wav))
    biometrics._voice_encoder.cache_clear()
    yield trim, made
    biometrics._voice_encoder.cache_clear()


def test_voice_vector_embeds_canonical_wav(fake_resemblyzer):
    _, made = fake_resemblyzer
    assert biometrics._voice_vector(wav(2)) == [0.5] * VOICE
    biometrics._voice_vector(wav(2))
    assert made == ['cpu']  # the model loads once, not per sign-in


@pytest.mark.parametrize('kept, usable', [(int(1.4 * 16000), False), (int(1.5 * 16000), True)])
def test_voice_vector_needs_enough_speech_after_trimming(fake_resemblyzer, kept, usable):
    trim, _ = fake_resemblyzer
    trim['keep'] = kept
    assert (biometrics._voice_vector(wav(3)) is not None) is usable


@pytest.mark.parametrize('sample', [wav(2, rate=44100), wav(2, channels=2), b'not a wav', b''])
def test_voice_vector_rejects_other_formats(fake_resemblyzer, sample):
    assert biometrics._voice_vector(sample) is None


def test_voice_embed_runs_ffmpeg_then_model(ctx, fake_resemblyzer, monkeypatch):
    pcm = b'\x10\x00' * 16000 * 2
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, pcm, b''))
    assert embed('voice', b'webm from the browser') == [0.5] * VOICE


def test_voice_vector_without_resemblyzer(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, 'resemblyzer', None)
    biometrics._voice_encoder.cache_clear()
    with pytest.raises(BiometricUnavailable, match='voice'):
        biometrics._voice_vector(wav(2))
    biometrics._voice_encoder.cache_clear()


# Face model failure paths.

def test_face_steps_without_libraries(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, 'PIL', None)
    with pytest.raises(BiometricUnavailable):
        biometrics._face_media(b'jpeg')
    monkeypatch.setitem(sys.modules, 'face_recognition', None)
    with pytest.raises(BiometricUnavailable):
        biometrics._face_vector(b'jpeg')


@pytest.mark.parametrize('error', [OSError, ValueError, TypeError])
def test_face_vector_unreadable_image(monkeypatch, error):
    import sys
    import types

    def broken(f):
        raise error('cannot read')

    monkeypatch.setitem(sys.modules, 'face_recognition', types.SimpleNamespace(load_image_file=broken))
    assert biometrics._face_vector(b'jpeg') is None


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), True, '0.1', None])
def test_vectors_must_be_finite_numbers(bad):
    with pytest.raises(ValueError):
        biometrics._clean_vector('face', [0.1] * (FACE - 1) + [bad])


def test_cache_with_nan_falls_back_to_sample(ctx, fake_models):
    save_enrollment('rc1', 'face', face(0.0))
    record = json.loads((ctx / 'rc1.face.json').read_text())
    record['vector'][0] = float('nan')
    (ctx / 'rc1.face.json').write_text(json.dumps(record))
    assert best_match('face', [0.0] * FACE, accounts('rc1')) == 'rc1'
    assert len(fake_models) == 2  # once at enrollment, once from the sample file


# Sign-in form edge cases.

def test_login_without_sample(client):
    client.get('/login')
    response = client.post('/login', data={'_csrf': csrf(client), 'method': 'face'}, follow_redirects=True)
    assert b'Provide biometric sample.' in response.data


@pytest.mark.parametrize('method', ['retina', '', None])
def test_login_with_unknown_method(client, method):
    client.get('/login')
    data = {'_csrf': csrf(client)}
    if method is not None:
        data['method'] = method
    response = client.post('/login', data=data, follow_redirects=True)
    assert b'Login denied. No matching enrolled account.' in response.data
    with client.session_transaction() as session:
        assert 'account_id' not in session
