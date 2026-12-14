"""What the call sends to the phone mockup."""

import time

from app import config, engine, mockup


def say(text=None, **kw):
    return engine.handle(text=text, **kw)


def test_off_without_url(monkeypatch):
    monkeypatch.setattr(config, "MOCKUP_WEBHOOK_URL", "")
    assert mockup.post(2, ["Seene mein dard"]) is None
    assert mockup.status() == {"responded": False, "resolved": False}


def test_each_turn_is_shown_on_the_mockup(monkeypatch):
    sent = []
    monkeypatch.setattr(config, "MOCKUP_WEBHOOK_URL", "https://mockup.test/api/alert")
    monkeypatch.setattr(mockup, "_post", lambda url, payload: sent.append(payload))
    engine.start_call("kaushalya", kind="inbound")
    say("मुझे मदद की जरूरत है")
    say("सीने में दर्द हो रहा है")
    for _ in range(50):
        if len(sent) >= 2:
            break
        time.sleep(0.02)
    first, second = sent[0], sent[-1]
    assert first["stage"] == 1 and first["said"] == "मुझे मदद की जरूरत है"
    assert first["replies"][-1] == "और कुछ हो रहा है आपको?"
    assert second["stage"] == 2 and second["symptoms"] == ["Seene mein dard"]
    assert second["replies"][0] == "डॉक्टर की ज़रूरत है। मैं सबको कॉल कर रहा हूँ। हिलिए मत।"


def test_ordinary_calls_send_nothing_to_the_mockup(monkeypatch):
    sent = []
    monkeypatch.setattr(config, "MOCKUP_WEBHOOK_URL", "https://mockup.test/api/alert")
    monkeypatch.setattr(mockup, "_post", lambda url, payload: sent.append(payload))
    engine.start_call("kaushalya")
    say("हाँ ले ली")
    time.sleep(0.1)
    assert sent == []
