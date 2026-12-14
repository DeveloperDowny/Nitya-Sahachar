"""Login, permissions and the family dashboard data."""

from fastapi.testclient import TestClient

from app import seed
from app.main import app


def client_as(email, password):
    client = TestClient(app)
    r = client.post("/api/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return client


def test_wrong_password_is_refused():
    r = TestClient(app).post("/api/login", json={"email": "amit@example.com", "password": "nope"})
    assert r.status_code == 401


def test_family_sees_only_their_elder():
    client = client_as("amit@example.com", seed.DEMO_PASSWORD)
    elders = client.get("/api/elders").json()
    assert [e["id"] for e in elders] == ["kaushalya"]
    assert client.get("/api/elders/ramesh").status_code == 403


def test_history_compares_day_1_30_and_latest():
    client = client_as("amit@example.com", seed.DEMO_PASSWORD)
    data = client.get("/api/elders/kaushalya").json()
    first, _, latest = data["compare"]
    assert data["day"] == 90 and len(data["weekly"]) == 13
    assert latest["medicine_pct"] > first["medicine_pct"]  # Kaushalya's story: adherence improves


def test_ramesh_shows_dizziness_as_a_sign_to_watch():
    client = client_as("priya@example.com", seed.DEMO_PASSWORD)
    signs = client.get("/api/elders/ramesh").json()["signs"]
    assert signs and signs[0]["level"] == "urgent" and "Dizziness" in signs[0]["title"]


def test_admin_runs_morning_calls_and_family_cannot():
    family = client_as("amit@example.com", seed.DEMO_PASSWORD)
    assert family.post("/api/admin/morning-calls").status_code == 403
    admin = client_as(seed.ADMIN_EMAIL, seed.ADMIN_PASSWORD)
    results = admin.post("/api/admin/morning-calls").json()
    assert len(results) == len(seed.ELDERS)


def test_elders_are_at_different_stages():
    admin = client_as(seed.ADMIN_EMAIL, seed.ADMIN_PASSWORD)
    elders = {e["id"]: e for e in admin.get("/api/elders").json()}
    assert elders["sushila"]["day"] == 1 and elders["sushila"]["stage"]["name"] == "Just joined"
    assert elders["ganesh"]["stage"]["name"] == "First week"
    assert elders["prakash"]["day"] == 30 and elders["kaushalya"]["day"] == 90
    short = admin.get("/api/elders/ganesh").json()
    assert [c["label"] for c in short["compare"]] == ["So far"]
    assert [c["label"] for c in admin.get("/api/elders/kaushalya").json()["compare"]] == ["First week", "Around day 30", "Latest week"]


def test_first_call_for_a_new_elder_asks_permission():
    from app import engine
    turn = engine.start_call("sushila")
    assert turn["step"] == "consent"


def test_registration_in_steps_with_only_what_is_needed():
    client = TestClient(app)
    account = {"name": "Ravi Kale", "email": "ravi@example.com", "password": "longenough"}
    assert client.post("/api/signup", json=account).status_code == 200
    assert client.get("/api/me").json()["elder_ids"] == []          # nobody to care for yet
    assert TestClient(app).post("/api/signup", json=account).status_code == 400  # same email twice

    # Step 2: only name, relation and language
    r = client.post("/api/elders", json={"full_name": "Lakshmi Kale", "relation": "son", "language": "mr"})
    elder_id = r.json()["id"]
    page = client.get(f"/api/elders/{elder_id}").json()
    assert page["day"] == 1 and page["stage"]["name"] == "Just joined"
    assert {g["key"] for g in page["gaps"]} >= {"neighbour", "medicine", "phone"}

    # Step 3: details when needed
    client.patch(f"/api/elders/{elder_id}", json={"neighbour_name": "Meena", "medicine_name": "Telma 40", "dose_per_day": 1})
    gaps = {g["key"] for g in client.get(f"/api/elders/{elder_id}").json()["gaps"]}
    assert "neighbour" not in gaps and "medicine" not in gaps


def test_a_call_works_before_medicine_and_neighbour_are_known():
    from app import engine
    client = TestClient(app)
    client.post("/api/signup", json={"name": "Ravi", "email": "ravi2@example.com", "password": "longenough"})
    elder_id = client.post("/api/elders", json={"full_name": "Lakshmi", "relation": "son", "language": "hi"}).json()["id"]
    assert engine.start_call(elder_id)["step"] == "consent"
    t = engine.handle(text="हाँ")
    assert t["step"] == "memory"  # no medicine yet, so the medicine question is skipped
    t = engine.handle(text="चक्कर आ रहा है")
    assert t["step"] == "emergency" and "रवि" not in t["text"]


def test_helpers_and_elders_are_many_to_many():
    anjali = client_as("anjali@example.com", seed.DEMO_PASSWORD)
    assert sorted(e["id"] for e in anjali.get("/api/elders").json()) == ["kaushalya", "vasant"]
    helpers = {h["name"] for h in anjali.get("/api/elders/kaushalya").json()["helpers"]}
    assert helpers == {"Amit", "Anjali"}
    kavita = client_as("kavita@example.com", seed.DEMO_PASSWORD)
    assert {h["name"] for h in kavita.get("/api/elders/sushila").json()["helpers"]} == {"Kavita", "Rahul"}


def test_invited_helper_is_connected_on_sign_up():
    amit = client_as("amit@example.com", seed.DEMO_PASSWORD)
    r = amit.post("/api/elders/kaushalya/helpers", json={"name": "Pooja", "email": "pooja@example.com", "relation": "daughter-in-law"})
    assert r.json()["result"] == "invited"
    pooja = TestClient(app)
    pooja.post("/api/signup", json={"name": "Pooja", "email": "pooja@example.com", "password": "longenough"})
    assert pooja.get("/api/me").json()["elder_ids"] == ["kaushalya"]
