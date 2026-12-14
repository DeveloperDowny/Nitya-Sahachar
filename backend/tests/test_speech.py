"""Sarvam speech-to-text gets a file type it accepts. No real request is made."""

import httpx

from app import config, speech


def test_browser_recording_type_is_sent_without_codec(monkeypatch):
    # Chrome records "audio/webm;codecs=opus", but Sarvam only accepts the plain "audio/webm".
    sent = {}

    def fake_post(url, files=None, **kwargs):
        sent["type"] = files["file"][2]
        return httpx.Response(200, json={"transcript": " हाँ, दवाई ले ली "})

    monkeypatch.setattr(config, "SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(speech.httpx, "post", fake_post)
    text, _ = speech.speech_to_text(b"audio", "turn.webm", "audio/webm;codecs=opus")
    assert sent["type"] == "audio/webm"
    assert text == "हाँ, दवाई ले ली"
