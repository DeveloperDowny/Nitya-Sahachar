from fastapi.testclient import TestClient

from app import db, engine
from app.main import app

GOOD = {
    "full_name": "Lakshmi Kale", "relation": "son", "language": "mr", "phone": "+91 98765 43210",
    "abha_id": "12-3456-7890-1234", "address": "12 Station Road, Beed",
    "hospitalization_reason": "Knee replacement", "discharge_reason": "Recovering well", "discharge_date": "2026-12-10",
    "medicines": [{"name": "Telma 40", "condition": "BP", "dose_per_day": 1, "quantity": 30},
                  {"name": "Calcium", "condition": "", "dose_per_day": 1, "quantity": 20}],
    "care_person": {"name": "Ravi", "phone": "9876500001", "relation": "son"},
    "neighbours": [{"name": "Meena", "phone": "9876500002"}, {"name": "Suresh", "phone": "9876500003"}],
    "doctor": {"name": "Dr Patil", "phone": "9876500004"},
    "extra_care": [{"name": "Sunita", "relation": "daughter", "phone": "9876500005"}],
}


def logged_in():
    client = TestClient(app)
    client.post("/api/signup", json={"name": "Ravi Kale", "email": "ravi9@example.com", "password": "longenough"})
    return client


def test_full_onboarding_saves_everything():
    client = logged_in()
    r = client.post("/api/onboard", json=GOOD)
    assert r.status_code == 200, r.text
    elder = client.get(f"/api/elders/{r.json()['id']}").json()["elder"]
    o = elder["onboarding"]
    assert o["abha_id"] == "12345678901234" 
    assert [m["name"] for m in o["medicines"]] == ["Telma 40", "Calcium"]
    assert elder["phone"] == "9876543210"
    assert elder["medicine"]["tablets_left"] == 30                     # first medicine drives the call
    assert elder["contacts"]["neighbour"]["name"] == "Meena"
    assert len(o["neighbours"]) == 2 and o["doctor"]["name"] == "Dr Patil"


def test_only_name_abha_and_care_person_are_compulsory():
    client = logged_in()
    for field in ("full_name", "abha_id", "care_person"):
        body = {k: v for k, v in GOOD.items() if k != field}
        assert client.post("/api/onboard", json=body).status_code == 400, field
    # everything else can be left out
    bare = {"full_name": "Shantabai Pawar", "abha_id": "1234", "care_person": {"name": "Kavita Pawar"}}
    r = client.post("/api/onboard", json=bare)
    assert r.status_code == 200, r.text
    elder = client.get(f"/api/elders/{r.json()['id']}").json()["elder"]
    assert elder["onboarding"]["abha_id"] == "1234" and elder["medicine"] is None
    # a phone number that is typed must still be real
    bad = {**bare, "neighbours": [{"name": "Meena", "phone": "123"}]}
    assert client.post("/api/onboard", json=bad).status_code == 400


def test_emergency_alert_carries_the_patient_card():
    client = logged_in()
    elder_id = client.post("/api/onboard", json=GOOD).json()["id"]
    engine.start_call(elder_id)
    engine.handle(text="हाँ")
    engine.handle(text="चक्कर आ रहा है")
    alert = db.get().messages.find_one({"elder_id": elder_id, "kind": "alert"})
    assert "12-3456-7890-1234" in alert["text"] and "12 Station Road" in alert["text"]
    assert "Meena" in alert["text"] and "Suresh" in alert["text"] and "Dr Patil" in alert["text"]
