"""Each line is voiced by Sarvam once (repeats and restarts use the saved copy), repeats re-ask only the question,
and an elder's own login opens only their phone. Sarvam is faked here: no keys, no tokens."""

import base64

import httpx
from fastapi.testclient import TestClient

from app import config, engine, speech
from app.main import app


def fake_sarvam(monkeypatch):
    """Pretend Sarvam is set up; count how many lines it is asked to voice."""
    asked = []
    monkeypatch.setattr(config, "SARVAM_API_KEY", "test-key")

    def post(url, headers=None, json=None, timeout=None, **kw):
        asked.append(json["text"])
        return httpx.Response(200, json={"audios": [base64.b64encode(f"mp3:{json['text']}".encode()).decode()]})

    monkeypatch.setattr(speech.httpx, "post", post)
    speech._audio_cache.clear()
    return asked


def test_each_line_is_voiced_once_even_after_a_restart(monkeypatch, fresh_db):
    asked = fake_sarvam(monkeypatch)
    first = speech.speak_lines(["नमस्ते कौशल्या जी", "दवाई ली?"], "hi", 0.85)
    again = speech.speak_lines(["दवाई ली?", "नमस्ते कौशल्या जी"], "hi", 0.85)
    assert sorted(asked) == ["दवाई ली?", "नमस्ते कौशल्या जी"]
    assert again == first[::-1]
    speech._audio_cache.clear()  # a restart (Cloud Run scaling to zero) empties memory...
    assert speech.cached_audio(first[0]) == "mp3:नमस्ते कौशल्या जी".encode()  # ...but MongoDB still has it
    speech.speak_lines(["नमस्ते कौशल्या जी"], "hi", 0.85)
    assert len(asked) == 2


def test_a_different_voice_never_reuses_an_old_recording(monkeypatch, fresh_db):
    fake_sarvam(monkeypatch)
    before = speech.text_to_speech("नमस्ते", "hi")[0]
    monkeypatch.setattr(config, "SARVAM_SPEAKER", "ritu")
    assert speech.text_to_speech("नमस्ते", "hi")[0] != before


def test_a_repeat_re_asks_only_the_question_and_costs_nothing_new(monkeypatch, fresh_db):
    asked = fake_sarvam(monkeypatch)
    client = TestClient(app)
    client.post("/api/login", json={"email": "admin@example.com", "password": "admin1234"})
    client.post("/api/admin/elders/kaushalya/ring")
    first = client.post("/api/phone/kaushalya/answer").json()
    assert len(first["parts"]) >= 2 and len(first["audio_urls"]) == len(first["parts"])  # greeting + question
    question = first["parts"][-1]

    voiced_before = len(asked)
    repeat = client.post("/api/phone/kaushalya/turn", data={"silence": "true"}).json()["reply"]  # no answer: ask again
    assert repeat["parts"] == [question]  # the question alone, not the greeting again
    assert repeat["audio_urls"] == first["audio_urls"][-1:]  # the very same recording
    assert len(asked) == voiced_before  # so Sarvam was not asked again
    client.post("/api/phone/kaushalya/hangup")


def test_an_elder_logs_in_to_their_own_phone_only():
    client = TestClient(app)
    assert client.post("/api/login", json={"email": "kaushalya@example.com", "password": "demo1234"}).status_code == 200
    me = client.get("/api/me").json()
    assert me["role"] == "elder" and me["elder_ids"] == ["kaushalya"]
    assert client.get("/api/phone/kaushalya").status_code == 200
    assert client.get("/api/phone/ramesh").status_code == 403
    assert client.post("/api/admin/elders/kaushalya/ring").status_code == 403  # calls start from the admin side only
    logins = {d["who"]: d["email"] for d in client.get("/api/demo-logins").json()}
    assert logins == {"Care coordinator": "admin@example.com", "Amit": "amit@example.com", "Anjali": "anjali@example.com",
                      "Kavita": "kavita@example.com", "Kaushalya (elder)": "kaushalya@example.com"}
