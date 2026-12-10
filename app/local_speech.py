"""Optional local speech: faster-whisper STT and espeak-ng TTS.

No microphone recording is persisted. A temporary media file is deleted after
transcription. Model downloads happen on first use unless a local model path is
configured. Browser mic permission is still required.
"""
from functools import lru_cache
import os
from pathlib import Path
import subprocess
import tempfile

from flask import current_app


class SpeechUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=2)
def _load_model(model_name):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise SpeechUnavailable('Install optional dependencies: pip install -r requirements-speech.txt') from exc
    try:
        return WhisperModel(model_name, device='cpu', compute_type='int8')
    except Exception as exc:
        raise SpeechUnavailable('Could not load local Whisper model. Download it once or set LOCAL_SPEECH_MODEL to a local model directory.') from exc


def transcribe(raw, content_type='audio/webm'):
    if not raw or len(raw) > 5_000_000:
        raise ValueError('Record a short audio clip (up to 5 MB).')
    suffix = {
        'audio/webm': '.webm', 'audio/mp4': '.mp4', 'audio/ogg': '.ogg',
        'audio/wav': '.wav', 'audio/x-wav': '.wav',
    }.get(content_type.split(';', 1)[0].lower(), '.webm')
    filename = None
    try:
        with tempfile.NamedTemporaryFile(prefix='sbs-voice-', suffix=suffix, delete=False) as file:
            filename = file.name
            file.write(raw)
        model = _load_model(current_app.config.get('LOCAL_SPEECH_MODEL', 'tiny.en'))
        segments, _ = model.transcribe(filename, language='en', beam_size=1, vad_filter=True)
        return ' '.join(s.text.strip() for s in segments).strip()[:120]
    except SpeechUnavailable:
        raise
    except Exception as exc:
        raise ValueError('Could not transcribe the recording. Try a clearer, shorter clip.') from exc
    finally:
        if filename:
            Path(filename).unlink(missing_ok=True)


def synthesize(text):
    text = str(text).strip()
    if not text or len(text) > 700:
        raise ValueError('Text to speak must be between 1 and 700 characters.')
    try:
        completed = subprocess.run(
            ['espeak-ng', '--stdout', '-s', '160', ' ' + text],
            capture_output=True, timeout=15, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise SpeechUnavailable('Install espeak-ng for local spoken responses: sudo apt install espeak-ng') from exc
    if completed.returncode != 0 or not completed.stdout.startswith(b'RIFF'):
        raise SpeechUnavailable('Local text-to-speech is unavailable.')
    return completed.stdout
