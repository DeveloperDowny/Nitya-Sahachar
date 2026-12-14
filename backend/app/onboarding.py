"""Hospital-style onboarding: everything Sahachar needs about a patient, collected in one go at discharge.

POST /api/onboard takes the whole record. Only three things are compulsory: the patient's name, the ABHA ID and the
primary care person's name. Everything else is optional, but a phone number that IS given must be a real 10-digit
number. The older POST /api/elders (name, relation, language only) still works for quick sign-ups.

Stored on the elder as `onboarding`:
  abha_id, address, hospitalization_reason, discharge_reason, discharge_date,
  medicines[{name, condition, dose_per_day, quantity}]
  care_person{name, phone}                                    (c: name)  the primary care person
  neighbours[{name, phone}]
  doctor{name, phone}
  extra_care[{name, relation, phone}]
The first medicine and first neighbour are also copied to the places the call engine already reads
(`medicine`, `contacts.neighbour`), so calls and alerts work without any other change.
"""

import re
from typing import Optional

from pydantic import BaseModel, Field

from app import accounts, care, clock, db


class Medicine(BaseModel):
    name: str = ""
    condition: str = ""
    dose_per_day: Optional[int] = Field(default=None, ge=1, le=4)
    quantity: Optional[int] = Field(default=None, ge=0, le=300)  # tablets in hand


class Person(BaseModel):
    name: str = ""
    phone: str = ""
    relation: str = ""


class OnboardIn(BaseModel):
    # patient
    full_name: str = ""
    phone: str = ""
    relation: str = ""          # how the person registering is related (or "care volunteer")
    language: str = Field(default="hi", pattern="^(hi|mr)$")
    abha_id: str = ""  # compulsory
    address: str = ""
    hospitalization_reason: str = ""
    discharge_reason: str = ""
    discharge_date: str = ""
    name_local: str = ""
    age: Optional[int] = Field(default=None, ge=50, le=110)
    city: str = ""
    medicines: list[Medicine] = []
    # people
    care_person: Person = Person()
    neighbours: list[Person] = []
    doctor: Person = Person()
    extra_care: list[Person] = []


def clean_phone(value: str) -> str:
    """Digits only, without the +91 / 0 prefix. '' if it isn't a plausible Indian number."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else ""


def clean_abha(value: str) -> str:
    """The ABHA ID as typed, without spaces or dashes (a full one is 14 digits, like 12-3456-7890-1234)."""
    return re.sub(r"[\s-]", "", value or "")


def validate(body: OnboardIn) -> list[str]:
    """Every problem at once, in plain words. Empty list = good to go."""
    problems = []
    if len(body.full_name.strip()) < 2:
        problems.append("Patient name is required")
    if not clean_abha(body.abha_id):
        problems.append("ABHA ID is required")
    if len(body.care_person.name.strip()) < 2:
        problems.append("Primary care person's name is required")
    # everything else is optional, but a number that is typed must be a real one
    numbers = [("Patient", body.phone), ("Primary care person", body.care_person.phone), ("Doctor", body.doctor.phone)]
    numbers += [(f"Neighbour {n.name.strip()}".strip(), n.phone) for n in body.neighbours]
    numbers += [(f"Care person {p.name.strip()}".strip(), p.phone) for p in body.extra_care]
    for who, phone in numbers:
        if phone.strip() and not clean_phone(phone):
            problems.append(f"{who}'s phone number must be 10 digits")
    return problems


def onboard(user, body: OnboardIn) -> str:
    problems = validate(body)
    if problems:
        raise accounts.SignupError("; ".join(dict.fromkeys(problems)))
    meds = [m for m in body.medicines if m.name.strip()]
    nbs = [n for n in body.neighbours if n.name.strip()]
    first = meds[0] if meds else Medicine()
    elder_id = accounts.add_elder(user, accounts.ElderIn(
        full_name=body.full_name, relation=body.relation if body.relation in care.RELATIONS else "relative",
        language=body.language, name_local=body.name_local, age=body.age, city=body.city,
        phone=clean_phone(body.phone), medicine_name=first.name.strip(), condition=first.condition.strip(),
        dose_per_day=first.dose_per_day or 1 if meds else None, tablets_left=first.quantity,
        neighbour_name=nbs[0].name.strip() if nbs else ""))

    def person(p, with_relation=False):
        out = {"name": p.name.strip(), "phone": clean_phone(p.phone)}
        if with_relation:
            out["relation"] = p.relation.strip()
        return out

    record = {
        "abha_id": clean_abha(body.abha_id), "address": body.address.strip(),
        "hospitalization_reason": body.hospitalization_reason.strip(), "discharge_reason": body.discharge_reason.strip(),
        "discharge_date": body.discharge_date.strip(),
        "medicines": [{"name": m.name.strip(), "condition": m.condition.strip(), "dose_per_day": m.dose_per_day or 1,
                       "quantity": m.quantity} for m in meds],
        "care_person": person(body.care_person),
        "neighbours": [person(n) for n in nbs],
        "doctor": person(body.doctor) if body.doctor.name.strip() else None,
        "extra_care": [person(p, True) for p in body.extra_care if p.name.strip()],
        "onboarded_on": clock.today().isoformat(),
    }
    elders = db.get().elders
    elder = elders.find_one({"_id": elder_id})
    if nbs:
        nb_first = record["neighbours"][0]
        elder["contacts"]["neighbour"] = {**(elder["contacts"].get("neighbour") or {}), "name": nb_first["name"],
                                          "hi": nb_first["name"], "mr": nb_first["name"], "relation": "neighbour",
                                          "phone": nb_first["phone"]}
    elder["onboarding"] = record
    elder["address"] = record["address"]
    elders.replace_one({"_id": elder_id}, elder)
    return elder_id


def emergency_card(elder_or_state_onboarding, elder_name="") -> str:
    """One line for an urgent alert: where she is, who she is, what she takes, who to call."""
    o = elder_or_state_onboarding
    if not o:
        return ""
    parts = []
    if o.get("address"):
        parts.append(f"📍 {o['address']}")
    if o.get("abha_id"):
        a = o["abha_id"]
        parts.append(f"ABHA {a[:2]}-{a[2:6]}-{a[6:10]}-{a[10:]}" if len(a) == 14 else f"ABHA {a}")
    meds = ", ".join(m["name"] for m in o.get("medicines", []))
    if meds:
        parts.append(f"💊 {meds}")
    if o.get("hospitalization_reason"):
        parts.append(f"Hospitalised for: {o['hospitalization_reason']}")
    cp = o.get("care_person") or {}
    if cp.get("name"):
        parts.append(f"Care person: {cp['name']} {cp.get('phone', '')}".strip())
    doc = o.get("doctor") or {}
    if doc.get("name"):
        parts.append(f"Doctor: {doc['name']} {doc.get('phone', '')}".strip())
    return " · ".join(parts)
