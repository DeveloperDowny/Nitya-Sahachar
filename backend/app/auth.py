"""Email + password login with server-side sessions stored in MongoDB.

Passwords are stored as bcrypt hashes. A session is a random token kept in an http-only cookie.
Roles: "family" (sees their own elder) and "admin" (sees every elder, setup, and can trigger calls).
"""

import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Cookie, HTTPException

from app import db

COOKIE = "sahachar_session"
SESSION_DAYS = 7


def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password, password_hash):
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def login(email, password):
    """Return a new session token, or None if the email or password is wrong."""
    user = db.get().users.find_one({"email": email.strip().lower()})
    if not user or not check_password(password, user["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    db.get().sessions.insert_one({
        "token": token,
        "user_id": user["_id"],
        "expires_at": datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS),
    })
    return token


def logout(token):
    if token:
        db.get().sessions.delete_one({"token": token})


def current_user(sahachar_session: str | None = Cookie(default=None)):
    """FastAPI dependency: the logged-in user, or 401."""
    if not sahachar_session:
        raise HTTPException(401, "Please log in")
    session = db.get().sessions.find_one({"token": sahachar_session})
    if not session:
        raise HTTPException(401, "Your session has ended. Please log in again")
    expires = session["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(401, "Your session has ended. Please log in again")
    user = db.get().users.find_one({"_id": session["user_id"]})
    if not user:
        raise HTTPException(401, "Please log in")
    return user


def require_admin(user):
    if user.get("role") != "admin":
        raise HTTPException(403, "Only the admin can do this")


def can_see(user, elder_id):
    from app import care

    return care.can_see(user, elder_id)
