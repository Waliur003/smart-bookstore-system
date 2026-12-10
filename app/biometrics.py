"""Prototype face and voice biometrics. Not suitable for production identity verification.

Optional packages come from requirements-biometric.txt. Voice also needs ffmpeg on PATH.

Storage in BIOMETRIC_PATH (default data/biometrics/, excluded by .gitignore):
  <account_id>.jpg or <account_id>.wav  enrolled sample (EXIF-free JPEG, or 16 kHz mono WAV)
  <account_id>.<kind>.json              cached embedding of that sample
Samples are saved only at enrollment. Live sign-in samples are compared in memory and
discarded. A sample file with no JSON (for example one copied in by hand) is embedded on
each sign-in instead.

Sign-in picks the closest enrolled embedding within the threshold; there is no training
step. docs/biometric-matching.md explains why a trained classifier was not added.
"""
import io
import json
import math
import re
import subprocess
import wave
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from flask import current_app
from .repository import BIOMETRIC_KINDS, write_atomic

class BiometricUnavailable(Exception): pass

MEDIA_SUFFIX = {'face': '.jpg', 'voice': '.wav'}
MODELS = {'face': ('dlib-resnet-v1', 128), 'voice': ('resemblyzer-ge2e', 256)}
FACE_MAX_DISTANCE = 0.47     # Euclidean distance; lower is closer.
VOICE_MIN_SIMILARITY = 0.78  # Cosine similarity; demo threshold, calibrate before real use.
SECOND_FACE_RATIO = 0.25     # Faces under this share of the largest face's area are ignored.
SAMPLE_RATE = 16000
MIN_VOICE_SECONDS = 1.5      # Measured after silence is trimmed.
_ACCOUNT_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')

def _check_kind(kind):
    if kind not in BIOMETRIC_KINDS:
        raise BiometricUnavailable('Unsupported biometric type.')

def _paths(account_id, kind):
    if not isinstance(account_id, str) or not _ACCOUNT_ID.fullmatch(account_id):
        raise ValueError('Invalid account ID for biometric storage.')
    directory = Path(current_app.config['BIOMETRIC_PATH'])
    return directory / (account_id + MEDIA_SUFFIX[kind]), directory / f'{account_id}.{kind}.json'

def _clean_vector(kind, vector):
    size = MODELS[kind][1]
    if not isinstance(vector, (list, tuple)) or len(vector) != size:
        raise ValueError(f'A {kind} embedding must have {size} values.')
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in vector):
        raise ValueError('Embedding values must be finite numbers.')
    return [float(x) for x in vector]

# Model adapters. Each returns None for an unusable sample and raises
# BiometricUnavailable when an optional dependency is missing.

def _face_media(raw):
    """Decode any image, apply its EXIF rotation, and re-encode it as a metadata-free JPEG."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise BiometricUnavailable('Install optional face-recognition dependencies.')
    try:
        with Image.open(io.BytesIO(raw)) as original:
            image = ImageOps.exif_transpose(original).convert('RGB')
        image.thumbnail((1280, 1280))
        out = io.BytesIO()
        image.save(out, 'JPEG', quality=95)
        return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None

def _face_vector(jpeg):
    """Embed the photo's one main face.

    The detector sometimes reports small false faces in JPEG artifacts, and a distant
    passer-by may appear in the background, so faces under SECOND_FACE_RATIO of the largest
    face's area are ignored. Two faces of similar size are ambiguous and rejected.
    """
    try:
        import face_recognition
    except ImportError:
        raise BiometricUnavailable('Install optional face-recognition dependencies.')
    try:
        image = face_recognition.load_image_file(io.BytesIO(jpeg))
        boxes = face_recognition.face_locations(image)
        if not boxes:
            return None
        area = lambda box: (box[2] - box[0]) * (box[1] - box[3])  # (top, right, bottom, left)
        boxes.sort(key=area, reverse=True)
        if len(boxes) > 1 and area(boxes[1]) >= SECOND_FACE_RATIO * area(boxes[0]):
            return None
        encodings = face_recognition.face_encodings(image, known_face_locations=boxes[:1])
    except (OSError, ValueError, TypeError):
        return None
    return [float(x) for x in encodings[0]] if len(encodings) == 1 else None

def _voice_media(raw):
    """Convert browser audio (webm, mp4, wav...) to a 16 kHz mono 16-bit WAV."""
    try:
        conversion = subprocess.run(
            ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-i', 'pipe:0',
             '-f', 's16le', '-acodec', 'pcm_s16le', '-ac', '1', '-ar', str(SAMPLE_RATE), 'pipe:1'],
            input=raw, capture_output=True, timeout=15, check=False)
    except FileNotFoundError:
        raise BiometricUnavailable('Voice sign-in needs ffmpeg installed and on PATH.')
    except subprocess.TimeoutExpired:
        return None
    if conversion.returncode != 0 or len(conversion.stdout) < 2:
        return None
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(conversion.stdout[:len(conversion.stdout) // 2 * 2])
    return out.getvalue()

@lru_cache(maxsize=1)
def _voice_encoder():
    from resemblyzer import VoiceEncoder
    return VoiceEncoder(device='cpu', verbose=False)

def _voice_vector(wav_bytes):
    try:
        import numpy as np
        from resemblyzer import preprocess_wav
        encoder = _voice_encoder()
    except ImportError:
        raise BiometricUnavailable('Install optional voice biometric dependencies.')
    try:
        with wave.open(io.BytesIO(wav_bytes), 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE):
                return None
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError):
        return None
    audio = preprocess_wav(np.frombuffer(frames, dtype='<i2').astype(np.float32) / 32768, source_sr=SAMPLE_RATE)
    if len(audio) < MIN_VOICE_SECONDS * SAMPLE_RATE:
        return None
    return [float(x) for x in encoder.embed_utterance(audio)]

def _process(kind, raw_bytes):
    """Return (normalised media bytes, embedding) or None when the sample is unusable."""
    _check_kind(kind)
    if not raw_bytes:
        return None
    media = (_face_media if kind == 'face' else _voice_media)(raw_bytes)
    if media is None:
        return None
    vector = (_face_vector if kind == 'face' else _voice_vector)(media)
    return None if vector is None else (media, _clean_vector(kind, vector))

# Public API.

def embed(kind, raw_bytes):
    """Return the sample's embedding as a list of floats.

    Returns None when a photo does not contain exactly one face, a voice clip has less
    than MIN_VOICE_SECONDS of speech, or the file cannot be decoded.
    """
    sample = _process(kind, raw_bytes)
    return None if sample is None else sample[1]

def save_enrollment(account_id, kind, raw_bytes, vector=None):
    """Save an enrolled sample and its embedding; return the paths written.

    Pass the vector already computed from these same bytes to skip a second embedding.
    Never overwrites an existing enrollment. On any failure, nothing is left behind.
    """
    _check_kind(kind)
    media_path, vector_path = _paths(account_id, kind)
    if media_path.exists() or vector_path.exists():
        raise FileExistsError('A biometric sample is already saved for this account.')
    media = (_face_media if kind == 'face' else _voice_media)(raw_bytes) if raw_bytes else None
    if media is None:
        raise ValueError('Unusable biometric sample.')
    if vector is None:
        vector = (_face_vector if kind == 'face' else _voice_vector)(media)
        if vector is None:
            raise ValueError('Unusable biometric sample.')
    record = {'account_id': account_id, 'kind': kind, 'model': MODELS[kind][0],
              'vector': _clean_vector(kind, vector), 'created_at': datetime.now(timezone.utc).isoformat()}
    media_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        write_atomic(media_path, media)
        write_atomic(vector_path, json.dumps(record).encode('utf-8'))
    except BaseException:
        delete_enrollment(account_id, kind)
        raise
    return [media_path, vector_path]

def delete_enrollment(account_id, kind):
    """Remove an enrollment's sample and embedding, if present."""
    _check_kind(kind)
    for path in _paths(account_id, kind):
        path.unlink(missing_ok=True)

def _enrolled_vector(account_id, kind):
    media_path, vector_path = _paths(account_id, kind)
    if vector_path.is_file():
        try:
            record = json.loads(vector_path.read_text(encoding='utf-8'))
            if record['kind'] == kind and record['model'] == MODELS[kind][0]:
                return _clean_vector(kind, record['vector'])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        current_app.logger.warning('Ignoring unusable biometric cache %s', vector_path.name)
    if media_path.is_file():
        return embed(kind, media_path.read_bytes())
    return None

def _score(kind, a, b):
    if kind == 'face':
        return math.dist(a, b)
    norms = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norms if norms else -1.0

def best_match(kind, vector, accounts):
    """Return the ID of the closest enrolled account within the threshold, or None.

    Every account passed in is considered, suspended ones included.
    """
    _check_kind(kind)
    vector = _clean_vector(kind, vector)
    best_id = best_score = None
    for account in accounts:
        if not _ACCOUNT_ID.fullmatch(str(account.get('id', ''))):
            continue
        known = _enrolled_vector(account['id'], kind)
        if known is None:
            continue
        score = _score(kind, vector, known)
        if kind == 'face':
            if score < FACE_MAX_DISTANCE and (best_score is None or score < best_score):
                best_id, best_score = account['id'], score
        elif score > VOICE_MIN_SIMILARITY and (best_score is None or score > best_score):
            best_id, best_score = account['id'], score
    return best_id

def recognize(kind, live_bytes, accounts):
    """Match a live sample against enrolled accounts; the sample is never saved."""
    vector = embed(kind, live_bytes)
    return None if vector is None else best_match(kind, vector, accounts)
