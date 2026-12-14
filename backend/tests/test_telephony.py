"""Placing a real call builds a request Twilio accepts (checked offline: nothing is sent)."""

import httpx

from app import config, telephony


def test_place_call_builds_a_valid_twilio_request(monkeypatch):
    monkeypatch.setattr(config, "TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setattr(config, "TWILIO_AUTH_TOKEN", "token")
    monkeypatch.setattr(config, "TWILIO_FROM_NUMBER", "+15550001111")
    monkeypatch.setattr(config, "DEMO_ELDER_PHONE", "+919800000000")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://sahachar.example")
    sent = {}

    def fake_post(url, data, auth, timeout):
        sent["body"] = httpx.Request("POST", url, data=data).read().decode()  # fails if httpx can't encode it
        return httpx.Response(201, json={"sid": "CA1"})

    monkeypatch.setattr(telephony.httpx, "post", fake_post)
    assert telephony.place_call("kaushalya") == "CA1"
    assert "To=%2B919800000000" in sent["body"]
    assert "StatusCallbackEvent=answered&StatusCallbackEvent=completed" in sent["body"]
    assert "elder%3Dkaushalya" in sent["body"]
