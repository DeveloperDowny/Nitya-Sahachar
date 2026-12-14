"""The care coordinator's console: today's worklist, follow-ups, enrolling by the programme, and call lines."""

from fastapi.testclient import TestClient

from app import db, engine, seed, texts
from app.main import app


def client_as(email, password):
    client = TestClient(app)
    assert client.post("/api/login", json={"email": email, "password": password}).status_code == 200
    return client


def coordinator():
    return client_as(seed.ADMIN_EMAIL, seed.ADMIN_PASSWORD)


def open_ids(worklist):
    return [i["elder_id"] for i in worklist["open"]]


def item_for(client, elder_id):
    return [i for i in client.get("/api/worklist").json()["open"] if i["elder_id"] == elder_id][0]


def test_the_admin_is_the_programmes_care_coordinator():
    me = coordinator().get("/api/me").json()
    assert me["role"] == "admin" and me["name"] == "Meera"
    assert me["role_label"] == "Care coordinator" and me["org"]
    family = client_as("amit@example.com", seed.DEMO_PASSWORD).get("/api/me").json()
    assert "org" not in family


def test_worklist_puts_act_soon_first_and_is_for_the_coordinator_only():
    w = coordinator().get("/api/worklist").json()
    assert {"kaushalya", "ramesh"} <= set(open_ids(w))  # both have dizziness in their history
    levels = [i["level"] for i in w["open"]]
    assert levels == sorted(levels, key=lambda lvl: {"urgent": 0, "watch": 1}[lvl])
    assert all(r["level"] in ("urgent", "watch") for i in w["open"] for r in i["reasons"])
    assert w["counts"]["elders"] == 8 and w["counts"]["act_soon"] >= 2
    assert client_as("amit@example.com", seed.DEMO_PASSWORD).get("/api/worklist").status_code == 403


def test_follow_up_clears_the_day_and_a_new_alert_brings_them_back():
    client = coordinator()
    assert client.post("/api/elders/ramesh/follow-up", json={"note": "Called his son"}).status_code == 200
    w = client.get("/api/worklist").json()
    assert "ramesh" not in open_ids(w)
    done = [d for d in w["done"] if d["elder_id"] == "ramesh"][0]
    assert done["followed_up"]["by"] == "Meera" and done["followed_up"]["note"] == "Called his son"
    texts_ = [m["text"] for m in db.get().messages.find({"elder_id": "ramesh"})]
    assert any("followed up" in t and "Called his son" in t for t in texts_)  # the family sees it too

    engine.start_call("ramesh")
    t = engine.handle(text="थोड़ा चक्कर आ रहा है")
    assert t["step"] == "emergency"
    engine.hangup()
    item = item_for(client, "ramesh")
    assert item["level"] == "urgent" and item["reasons"][0]["kind"] == "alert"
    assert item["followed_up"]["by"] == "Meera"  # the earlier follow-up is still shown


def test_family_can_follow_up_only_their_own_elder():
    family = client_as("amit@example.com", seed.DEMO_PASSWORD)
    assert family.post("/api/elders/kaushalya/follow-up", json={}).status_code == 200
    assert family.post("/api/elders/ramesh/follow-up", json={}).status_code == 403


def test_a_missed_call_is_on_the_list_and_two_raise_an_alert():
    client = coordinator()
    client.post("/api/elders/sushila/follow-up", json={})  # start from a clear day for Sushila
    engine.no_answer("sushila")
    item = item_for(client, "sushila")
    assert item["level"] == "watch" and item["reasons"][0]["kind"] == "missed"
    engine.no_answer("sushila")
    item = item_for(client, "sushila")
    assert item["level"] == "urgent" and [r["kind"] for r in item["reasons"]] == ["alert"]


def test_a_missed_call_promises_no_retry_that_does_not_happen():
    engine.no_answer("vasant")
    latest = list(db.get().messages.find({"elder_id": "vasant"}).sort("created_at", -1).limit(1))[0]
    assert "try again" not in latest["text"] and "care team" in latest["text"]


def test_the_coordinator_enrols_someone_new():
    client = coordinator()
    r = client.post("/api/elders", json={"full_name": "Shakuntala Jadhav", "relation": "care volunteer", "language": "mr",
                                         "age": 76, "city": "Jalna", "medicine_name": "Telma 40", "condition": "BP",
                                         "neighbour_name": "Sunanda"})
    assert r.status_code == 200, r.text
    new_id = r.json()["id"]
    assert new_id in [e["id"] for e in client.get("/api/elders").json()]
    assert new_id not in open_ids(client.get("/api/worklist").json())  # day 1: nothing to act on yet
    turn = engine.start_call(new_id)
    assert turn["step"] == "consent"  # the first call introduces Sahachar and asks permission
    engine.hangup()


def test_the_medicine_question_names_what_the_tablet_is_for():
    assert texts.med_question_key("BP") == "med_question"
    assert texts.med_question_key("blood pressure") == "med_question"
    assert texts.med_question_key("diabetes") == "med_question_sugar"
    assert texts.med_question_key("शुगर") == "med_question_sugar"
    assert texts.med_question_key("heart") == "med_question_heart"
    assert texts.med_question_key("thyroid") == "med_question_any"
    assert texts.med_question_key(None) == "med_question_any"
    assert texts.line("med_question", "hi") == "सुबह की BP की गोली ली?"  # the demo line is unchanged

    asked = 0
    for elder in db.get().elders.find({"consent": "given"}):
        turn = engine.start_call(elder["_id"])
        if turn["step"] == "med":
            asked += 1
            expected = texts.line(texts.med_question_key(elder["medicine"]["condition"]), elder["language"])
            assert turn["text"].endswith(expected), (elder["_id"], turn["text"])
        engine.hangup()
    assert asked >= 5
