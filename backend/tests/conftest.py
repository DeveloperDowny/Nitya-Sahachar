"""Every test gets a fresh in-memory MongoDB with the seeded test data, and no keys: tests never reach Gemini,
Sarvam or Twilio, even when .env has real keys in it."""

import mongomock
import pytest

from app import browser_phone, config, db, engine, llm, seed


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    for key in ("SARVAM_API_KEY", "GEMINI_API_KEY", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
                "TWILIO_FROM_NUMBER", "DEMO_ELDER_PHONE", "PUBLIC_BASE_URL", "MOCKUP_WEBHOOK_URL"):
        monkeypatch.setattr(config, key, "")
    monkeypatch.setattr(engine, "CALL_BACK", None)  # no real call backs from tests
    db.use(mongomock.MongoClient()["test"])
    seed.ensure_seeded()
    engine.STATE.clear()
    browser_phone._rings.clear()
    yield db.get()
    engine.STATE.clear()
    db.use(None)
