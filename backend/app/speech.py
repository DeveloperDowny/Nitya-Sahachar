"""Listening and speaking with Sarvam AI (Indian languages, code-mixed speech).

speech_to_text: Sarvam saaras (REST, short clips).
text_to_speech: Sarvam bulbul, MP3, one line at a time. Every voiced line is kept (in memory and in MongoDB), so
each line is paid for once: the fixed lines, a repeated question and a slow repeat are served from the cache.
"""

import base64
import hashlib
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from app import clock, config, db

log = logging.getLogger("sahachar.speech")

STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_URL = "https://api.sarvam.ai/text-to-speech"
STT_MODEL = config.SARVAM_STT_MODEL
TTS_MODEL = config.SARVAM_TTS_MODEL
LANG_CODES = {"hi": "hi-IN", "mr": "mr-IN", "en": "en-IN"}

_audio_cache = {}  # id -> mp3 bytes (MongoDB keeps them across restarts)


class SpeechError(Exception):
    pass


def available():
    return bool(config.SARVAM_API_KEY)


def _headers():
    return {"api-subscription-key": config.SARVAM_API_KEY}


def speech_to_text(audio_bytes, filename="turn.wav", mime="audio/wav"):
    """Transcript of one short clip, in the language it was spoken (auto-detected). Returns (text, seconds)."""
    if not available():
        raise SpeechError("SARVAM_API_KEY is not set")
    started = time.monotonic()
    try:
        response = httpx.post(
            STT_URL,
            headers=_headers(),
            data={"model": STT_MODEL, "language_code": "unknown"},
            # Sarvam rejects a codec suffix: browsers record "audio/webm;codecs=opus", Sarvam wants "audio/webm".
            files={"file": (filename, audio_bytes, mime.split(";")[0].strip())},
            timeout=60,
        )
    except httpx.HTTPError as err:
        raise SpeechError(f"Could not reach Sarvam: {err}") from err
    if response.status_code != 200:
        raise SpeechError(f"Sarvam STT error {response.status_code}: {response.text[:600]}")
    return response.json().get("transcript", "").strip(), round(time.monotonic() - started, 2)


def _voice_settings():
    """How Sahachar sounds. Part of every cached line's id, so changing the voice never plays an old recording."""
    voice = {"model": TTS_MODEL, "speech_sample_rate": 24000}
    if config.SARVAM_SPEAKER:
        voice["speaker"] = config.SARVAM_SPEAKER
    return voice


def _tts_request(text, lang, pace):
    body = {"text": text, "language_code": LANG_CODES.get(lang, "hi-IN"), "output_audio_codec": "mp3", **_voice_settings()}
    if pace:
        body["pace"] = pace
    response = httpx.post(TTS_URL, headers=_headers(), json=body, timeout=30)
    if response.status_code == 400 and pace:
        # If this model version rejects `pace`, speak at the default pace rather than fail.
        log.info("Sarvam TTS rejected pace=%s, retrying without it", pace)
        body.pop("pace")
        response = httpx.post(TTS_URL, headers=_headers(), json=body, timeout=30)
    return response


def _audio_id(text, lang, pace):
    voice = "|".join(f"{k}={v}" for k, v in sorted(_voice_settings().items()))
    return hashlib.sha1(f"{voice}|{lang}|{pace}|{text}".encode()).hexdigest()[:20]


def text_to_speech(text, lang="hi", pace=None):
    """Return (audio id, mp3 bytes) for one line. Each line is voiced by Sarvam only once, ever:
    it is kept in memory and in MongoDB (collection voice_cache), so repeats and restarts cost nothing."""
    audio_id = _audio_id(text, lang, pace)
    audio = cached_audio(audio_id)
    if audio is not None:
        return audio_id, audio
    if not available():
        raise SpeechError("SARVAM_API_KEY is not set")
    try:
        response = _tts_request(text, lang, pace)
    except httpx.HTTPError as err:
        raise SpeechError(f"Could not reach Sarvam: {err}") from err
    if response.status_code != 200:
        raise SpeechError(f"Sarvam TTS error {response.status_code}: {response.text[:200]}")
    audio = b"".join(base64.b64decode(a) for a in response.json().get("audios", []))
    _audio_cache[audio_id] = audio
    try:
        db.get().voice_cache.update_one(
            {"_id": audio_id},
            {"$set": {"audio": audio, "text": text, "lang": lang, "pace": pace, "created_at": clock.now()}},
            upsert=True)
    except Exception as err:  # the call still works; the line is just voiced again next time
        log.warning("Could not save the voiced line: %s", err)
    log.info("Sarvam TTS: voiced %d characters", len(text))
    return audio_id, audio


def speak_lines(lines, lang="hi", pace=None):
    """Audio ids for several lines, in order. Lines not heard before are voiced at the same time, not one by one."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(lambda line: text_to_speech(line, lang, pace)[0], lines))


def cached_audio(audio_id):
    audio = _audio_cache.get(audio_id)
    if audio is None:
        try:
            saved = db.get().voice_cache.find_one({"_id": audio_id}, {"audio": 1})
        except Exception:
            saved = None
        if saved:
            audio = bytes(saved["audio"])
            _audio_cache[audio_id] = audio
    return audio
