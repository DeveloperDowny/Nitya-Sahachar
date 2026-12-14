"""Registration in small steps.

1. Sign up: just name, email and password (POST /api/signup). Any invites waiting for that email are connected.
2. Add someone to care for: only name, relation and language are required (POST /api/elders).
   The details can be spoken: /api/voice/profile turns a recording or a sentence into these fields.
3. Everything else is asked for when it's needed (PATCH /api/elders/{id}), see `profile_gaps`:
   a neighbour before emergencies can reach someone nearby, the medicine before the daily check and refills.
New elders start on day 1 with consent "pending": the first call introduces Sahachar and asks permission.
"""

import re
import uuid
from typing import Optional

from pydantic import BaseModel, Field

from app import auth, care, clock, db


class SignupError(Exception):
    pass


# ---------- step 1: the helper's account ----------

class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=8, max_length=128)


def sign_up(body: SignupIn):
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SignupError("Please enter a valid email address")
    database = db.get()
    if database.users.count_documents({"email": email}, limit=1):
        raise SignupError("An account with this email already exists. Log in instead")
    user = {"email": email, "name": body.name.strip().split()[0].title(), "full_name": body.name.strip(),
            "role": "family", "password_hash": auth.hash_password(body.password)}
    user["_id"] = database.users.insert_one(user).inserted_id
    care.claim_invites(user)
    return user


# ---------- step 2: someone to care for (only what's needed to start) ----------

class ElderIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=60)
    relation: str
    language: str = Field(pattern="^(hi|mr)$")
    # Optional now, asked for later when needed:
    name_local: str = Field(default="", max_length=40)
    age: Optional[int] = Field(default=None, ge=50, le=110)
    city: str = Field(default="", max_length=60)
    phone: str = Field(default="", max_length=20)
    medicine_name: str = Field(default="", max_length=60)
    condition: str = Field(default="", max_length=40)
    dose_per_day: Optional[int] = Field(default=None, ge=1, le=4)
    tablets_left: Optional[int] = Field(default=None, ge=0, le=300)
    neighbour_name: str = Field(default="", max_length=40)


def add_elder(user, body: ElderIn):
    if body.relation not in care.RELATIONS:
        raise SignupError("Please choose how you are related")
    first = body.full_name.strip().split()[0].title()
    elder_id = f"{re.sub(r'[^a-z]', '', first.lower()) or 'elder'}-{uuid.uuid4().hex[:4]}"
    elder = {
        "_id": elder_id, "name": first, "spoken_name": body.name_local.strip() or first,
        "full_name": body.full_name.strip(), "age": body.age, "city": body.city.strip(), "phone": body.phone.strip(),
        "language": body.language, "agent_name": "सहचर", "consent": "pending", "phone_mode": "simulated",
        "enrolled_on": clock.today().isoformat(),
        "contacts": {"family": {"name": user["name"], "hi": user["name"], "mr": user["name"], "relation": body.relation},
                     "neighbour": None},
        "medicine": None,
        "memory": [], "last_order": {"milk": 1, "bread": 1}, "no_answer_count": 0, "announcements": [],
    }
    _apply_details(elder, body.model_dump())
    db.get().elders.insert_one(elder)
    care.link(elder_id, user, body.relation, role="primary")
    db.get().messages.insert_one({
        "elder_id": elder_id, "created_at": clock.now(), "date": clock.today().isoformat(), "kind": "info", "level": "info",
        "text": f"👋 {first} is enrolled. Sahachar's first call will introduce itself and ask {first}'s permission "
                "before calling every morning.",
    })
    return elder_id


# ---------- step 3: details, when they're needed ----------

class ElderUpdate(BaseModel):
    name_local: Optional[str] = Field(default=None, max_length=40)
    age: Optional[int] = Field(default=None, ge=50, le=110)
    city: Optional[str] = Field(default=None, max_length=60)
    phone: Optional[str] = Field(default=None, max_length=20)
    language: Optional[str] = Field(default=None, pattern="^(hi|mr)$")
    medicine_name: Optional[str] = Field(default=None, max_length=60)
    condition: Optional[str] = Field(default=None, max_length=40)
    dose_per_day: Optional[int] = Field(default=None, ge=1, le=4)
    tablets_left: Optional[int] = Field(default=None, ge=0, le=300)
    neighbour_name: Optional[str] = Field(default=None, max_length=40)


def update_elder(elder_id, body: ElderUpdate):
    elder = db.get().elders.find_one({"_id": elder_id})
    _apply_details(elder, {k: v for k, v in body.model_dump().items() if v not in (None, "")})
    db.get().elders.replace_one({"_id": elder_id}, elder)


def _apply_details(elder, d):
    """Copy the optional details onto the elder record (only those that were given)."""
    if d.get("name_local"):
        elder["spoken_name"] = d["name_local"].strip()
    for key in ("age", "city", "phone", "language"):
        if d.get(key) not in (None, ""):
            elder[key] = d[key].strip() if isinstance(d[key], str) else d[key]
    if d.get("medicine_name"):
        med = elder.get("medicine") or {"dose_per_day": 1, "tablets_left": 30, "condition": "",
                                        "last_taken_on": None, "refill_pending": False}
        med["name"] = d["medicine_name"].strip()
        elder["medicine"] = med
    if elder.get("medicine"):
        for key in ("condition", "dose_per_day", "tablets_left"):
            if d.get(key) not in (None, ""):
                elder["medicine"][key] = d[key].strip() if isinstance(d[key], str) else d[key]
    if d.get("neighbour_name"):
        n = d["neighbour_name"].strip()
        elder["contacts"]["neighbour"] = {"name": n, "hi": n, "mr": n, "relation": "neighbour"}


def profile_gaps(elder):
    """What's still missing, and why it matters. Shown on the elder's page as small 'complete their profile' cards."""
    name = elder["name"]
    gaps = []
    if not (elder.get("contacts") or {}).get("neighbour"):
        gaps.append({"key": "neighbour", "title": "A neighbour Sahachar can alert",
                     "why": f"Needed before an emergency: if {name} feels unwell or misses calls, someone nearby is told."})
    if not elder.get("medicine"):
        gaps.append({"key": "medicine", "title": f"{name}'s daily medicine",
                     "why": "Needed for the morning medicine check and to reorder before it runs out."})
    if not elder.get("phone"):
        gaps.append({"key": "phone", "title": f"{name}'s phone number",
                     "why": "Needed before Sahachar can make real calls. Any phone works, even a keypad phone."})
    if elder.get("spoken_name") == elder["name"]:
        gaps.append({"key": "name_local", "title": f"{name}'s name in Hindi or Marathi",
                     "why": f"So Sahachar says {name}'s name the way the family does."})
    if not elder.get("age") or not elder.get("city"):
        gaps.append({"key": "about", "title": "Age and town",
                     "why": "Helps Sahachar talk about local news and weather, and helps you compare with others."})
    return gaps
