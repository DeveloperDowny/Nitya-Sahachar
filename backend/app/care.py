"""Who helps whom: elders and helpers, many-to-many.

One elder can have several helpers (a son, a daughter, a neighbour who checks in), and one helper can look after
several elders (a care volunteer, or a child caring for both parents). Each link is a document in `care_links`:

  elder_id    the elder
  user_id     the helper's account (None while the invite hasn't been accepted)
  email       the helper's email (used to connect invites when they sign up)
  name        the helper's first name
  relation    son, daughter, care volunteer...
  role        "primary" (enrolled the elder; named on calls) or "helper"
  status      "active" or "invited"
"""

from app import clock, db

RELATIONS = ["son", "daughter", "grandson", "granddaughter", "daughter-in-law", "son-in-law", "niece", "nephew",
             "relative", "neighbour", "friend", "care volunteer"]


def link(elder_id, user, relation, role="helper"):
    """Connect an existing helper account to an elder (or update the link if it exists)."""
    db.get().care_links.update_one(
        {"elder_id": elder_id, "email": user["email"]},
        {"$set": {"user_id": user["_id"], "name": user["name"], "relation": relation, "role": role, "status": "active"},
         "$setOnInsert": {"created_at": clock.now()}},
        upsert=True,
    )


def invite(elder_id, email, name, relation, invited_by):
    """Add a helper by email. If they already have an account, they are linked straight away."""
    email = email.strip().lower()
    user = db.get().users.find_one({"email": email})
    if user:
        link(elder_id, user, relation)
        return "linked"
    db.get().care_links.update_one(
        {"elder_id": elder_id, "email": email},
        {"$set": {"user_id": None, "name": name.strip().split()[0].title(), "relation": relation, "role": "helper",
                  "status": "invited", "invited_by": invited_by},
         "$setOnInsert": {"created_at": clock.now()}},
        upsert=True,
    )
    return "invited"


def claim_invites(user):
    """When someone signs up, connect any invites that were waiting for their email."""
    db.get().care_links.update_many(
        {"email": user["email"], "status": "invited"},
        {"$set": {"user_id": user["_id"], "name": user["name"], "status": "active"}},
    )


def elder_ids_of(user):
    if user.get("role") == "elder":
        return [user["elder_id"]]
    return [l["elder_id"] for l in db.get().care_links.find({"user_id": user["_id"], "status": "active"}, {"elder_id": 1})]


def helpers_of(elder_id):
    """Everyone linked to an elder, primary first."""
    links = list(db.get().care_links.find({"elder_id": elder_id}))
    return sorted(links, key=lambda l: (l["role"] != "primary", l["status"] != "active", l["name"]))


def primary_helper(elder_id):
    links = helpers_of(elder_id)
    return links[0] if links else None


def can_see(user, elder_id):
    if user.get("role") == "admin":
        return True
    if user.get("role") == "elder":
        return user.get("elder_id") == elder_id
    return bool(db.get().care_links.count_documents(
        {"user_id": user["_id"], "elder_id": elder_id, "status": "active"}, limit=1))
