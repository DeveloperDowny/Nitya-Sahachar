"""MongoDB access. One database, a few plain collections:

users      family members and the admin who can log in
sessions   login sessions (token -> user)
elders     the people Sahachar calls, with their current state (medicine, memory, language...)
calls      one document per call: transcript, medicine, mood, warning signs, outcome
messages   what the family sees on WhatsApp: summaries, alerts, approvals
orders     groceries and medicine ordered during calls
care_links who helps whom: elders and helpers, many-to-many (see care.py)
"""

from functools import cache

from pymongo import MongoClient

from app import config

_override = None


def use(database):
    """Tests swap in an in-memory database (mongomock)."""
    global _override
    _override = database


@cache
def _client():
    return MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=5000)


def get():
    if _override is not None:
        return _override
    return _client()[config.MONGODB_DB]


def ensure_indexes():
    d = get()
    d.users.create_index("email", unique=True)
    d.sessions.create_index("token", unique=True)
    d.calls.create_index([("elder_id", 1), ("date", 1)])
    d.messages.create_index([("elder_id", 1), ("created_at", 1)])
    d.orders.create_index("elder_id")
    d.care_links.create_index([("elder_id", 1), ("email", 1)], unique=True)
    d.care_links.create_index("user_id")


def clean(doc):
    """A document ready to send as JSON (Mongo's _id becomes id)."""
    if doc is None:
        return None
    doc = dict(doc)
    if "_id" in doc:
        doc["id"] = str(doc.pop("_id"))
    doc.pop("password_hash", None)
    return doc
