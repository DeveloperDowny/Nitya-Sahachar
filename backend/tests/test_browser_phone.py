"""The phone screen: ring, answer, talk, hang up; and a declined ring counts as a missed call. No keys used."""

from fastapi.testclient import TestClient

from app import engine, simulate
from app.main import app


def login(email="admin@example.com", password="admin1234"):
    client = TestClient(app)
    assert client.post("/api/login", json={"email": email, "password": password}).status_code == 200
    return client


def test_ring_answer_talk_and_hang_up(fresh_db):
    client = login()
    assert client.post("/api/admin/elders/kaushalya/call").json()["result"].startswith("ringing the phone screen")
    status = client.get("/api/phone/kaushalya").json()
    assert status["ringing"] and not status["in_call"] and status["caller"]

    first = client.post("/api/phone/kaushalya/answer").json()
    assert first["text"] and first["audio_urls"] == []  # no Sarvam key: the browser reads the text aloud
    assert client.get("/api/phone/kaushalya").json() == {**status, "ringing": False, "in_call": True}

    turn = client.post("/api/phone/kaushalya/turn", data={"text": "हाँ, दवाई ले ली"}).json()
    assert turn["heard"] == "हाँ, दवाई ले ली" and turn["reply"]["text"]
    assert client.post("/api/phone/kaushalya/turn", data={"digit": "1"}).json()["reply"]["text"]
    assert client.get("/api/live").json()["channel"] == "browser"

    client.post("/api/phone/kaushalya/hangup")
    assert not engine.call_active()
    assert fresh_db.calls.find_one({"elder_id": "kaushalya", "channel": "browser"})["outcome"] == "hung_up"


def test_declined_ring_is_a_missed_call(fresh_db):
    client = login()
    client.post("/api/admin/elders/ramesh/ring")
    assert client.get("/api/phone/ramesh").json()["ringing"]
    before = fresh_db.calls.count_documents({"elder_id": "ramesh", "outcome": "no_answer"})
    client.post("/api/phone/ramesh/decline")
    assert fresh_db.calls.count_documents({"elder_id": "ramesh", "outcome": "no_answer"}) == before + 1
    assert not client.get("/api/phone/ramesh").json()["ringing"]


def test_family_cannot_use_someone_elses_phone():
    client = login("kavita@example.com", "demo1234")
    assert client.get("/api/phone/kaushalya").status_code == 403
    assert client.post("/api/admin/elders/sushila/ring").status_code == 403
    assert client.get("/api/phone/sushila").status_code == 200  # her own family member can open her phone screen


def test_morning_calls_ring_the_demo_phone_and_simulate_the_rest():
    results = {r["elder"]: r["result"] for r in simulate.run_morning_calls()}
    assert results["Kaushalya"].startswith("ringing the phone screen")
    assert all(not r.startswith("ringing") for name, r in results.items() if name != "Kaushalya")


def test_elder_calls_sahachar_to_chat(fresh_db):
    client = login()
    first = client.post("/api/phone/kaushalya/call-sahachar").json()
    assert first["text"].startswith("नमस्ते") and "बोलिए" in first["text"]  # an open chat, not the medicine check
    assert "Elder called in" in client.get("/api/live").json()["transcript"][0]["text"]
    assert client.post("/api/phone/kaushalya/call-sahachar").status_code == 409  # one call at a time
    assert client.post("/api/phone/kaushalya/turn", data={"text": "बस ऐसे ही बात करनी थी"}).json()["reply"]["text"]
    client.post("/api/phone/kaushalya/hangup")
    assert fresh_db.calls.find_one({"elder_id": "kaushalya", "channel": "browser"})["kind"] == "inbound"
