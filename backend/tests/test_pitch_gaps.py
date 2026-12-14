"""Pitch claims added on the pitch-gap-fixes branch: unclear answers reach a person, and the 24/7 hotline number."""

from fastapi.testclient import TestClient

from app import config, engine, worklist
from app.main import app


def reasons_for(elder_id):
    items = [i for i in worklist.build()["open"] if i["elder_id"] == elder_id]
    return [r for i in items for r in i["reasons"]]


def test_a_call_that_goes_quiet_goes_to_a_person():
    engine.start_call("sushila", "simulated", "morning", use_llm=False)
    for _ in range(3):
        turn = engine.handle(silence=True)
    assert turn["end"]
    assert any(r["kind"] == "unclear" and "quiet" in r["title"] for r in reasons_for("sushila"))


def test_a_question_with_no_clear_answer_goes_to_a_person():
    engine.start_call("sushila", "simulated", "morning", use_llm=False)
    engine.handle(text="हाँ")  # consent
    engine.handle(text="हाँ, ले ली")  # medicine
    engine.handle(text="हाँ")  # read-back
    engine.handle(text="")  # memory question: nothing heard, twice
    turn = engine.handle(text="")
    while not turn["end"]:
        turn = engine.handle(text="बस")
    assert any(r["kind"] == "unclear" and "unclear" in r["title"] for r in reasons_for("sushila"))


def test_the_hotline_answers_a_registered_elder(monkeypatch):
    monkeypatch.setattr(config, "DEMO_ELDER_PHONE", "+919800000000")
    xml = TestClient(app).post("/twilio/incoming", data={"From": "+91 98000 00000"}).text
    assert "<Response>" in xml and "Hangup" not in xml
    assert engine.STATE["elder_id"] == "kaushalya" and engine.STATE["call"]["kind"] == "inbound"
    # A warning word on the hotline raises the same alert as on a morning call.
    engine.handle(text="मुझे सीने में दर्द हो रहा है")
    assert engine.STATE["call"]["step"] == "emergency"


def test_the_hotline_refuses_an_unknown_number_and_points_to_112(monkeypatch):
    monkeypatch.setattr(config, "DEMO_ELDER_PHONE", "+919800000000")
    xml = TestClient(app).post("/twilio/incoming", data={"From": "+911111111111"}).text
    assert "112" in xml and "Hangup" in xml
    assert not engine.call_active()
