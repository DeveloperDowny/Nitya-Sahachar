"""The care coordinator's worklist: of everyone the programme calls, who needs a person today.

Sahachar calls every elder; the coordinator works only this list. An elder is on it when, today:
- an urgent alert was raised: a warning sign on a call ("चक्कर"), or two missed calls in a row,
- they did not answer today's call,
- or their history shows a sign to act on or keep an eye on (insights.signs: rising dizziness, missed doses...).
"Act soon" (urgent) comes first, then "Keep an eye on" (watch). "Going well" never puts anyone on the list.

When someone follows up (a call, a visit, a word with the doctor), they mark it here. That clears the elder's
signs and alerts for the day; anything raised after the follow-up puts them back on the list.
Follow-ups are kept in the `followups` collection: {elder_id, date, at, by, by_role, note}.
"""

from datetime import timezone

from app import clock, db, insights

LEVEL_ORDER = {"urgent": 0, "watch": 1}


def _utc(dt):
    """Datetimes come back from MongoDB without a time zone (they are UTC); make every one comparable."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _followed_up(elder_id, today):
    latest = db.get().followups.find_one({"elder_id": elder_id, "date": today}, sort=[("at", -1)])
    if not latest:
        return None
    return {"by": latest["by"], "by_role": latest.get("by_role", ""), "at": _utc(latest["at"]).isoformat(),
            "note": latest.get("note", ""), "_at": _utc(latest["at"])}


def _reasons(elder, today, since):
    """Why this elder needs a person today, most urgent first. `since`: the last follow-up today, if any."""
    database = db.get()
    reasons = []
    for msg in database.messages.find({"elder_id": elder["_id"], "date": today, "level": "urgent"}).sort("created_at", 1):
        if since and _utc(msg["created_at"]) < since:  # same instant counts as new: never hide an alert
            continue
        reasons.append({"level": "urgent", "kind": "alert", "title": msg["text"]})

    todays = list(database.calls.find({"elder_id": elder["_id"], "date": today}, {"transcript": 0}).sort("started_at", 1))
    answered = any(c.get("answered") for c in todays)
    last = todays[-1] if todays else None
    if last and not answered and not last.get("active") and not (since and _utc(last["started_at"]) < since) \
            and not any(r["kind"] == "alert" for r in reasons):
        reasons.append({"level": "watch", "kind": "missed", "title": "Didn't answer today's call"})

    # Unclear answers go to a person: a call that went quiet, or a question with no clear answer even after the
    # keypad fallback, is never taken to mean the elder is fine.
    for c in todays:
        if not c.get("answered") or c.get("active") or (since and _utc(c["started_at"]) < since):
            continue
        if c.get("outcome") == "went_quiet":
            reasons.append({"level": "watch", "kind": "unclear", "title": "Went quiet during today's call",
                            "detail": "Sahachar couldn't finish the check-in. A person should call back."})
        elif any("no clear answer" in n for n in c.get("notes") or []):
            reasons.append({"level": "watch", "kind": "unclear", "title": "Some answers on today's call were unclear",
                            "detail": "Sahachar couldn't understand one question, even with the keypad. Please check."})

    if not since:  # the trends in an elder's history are cleared for the day by a follow-up
        rows = insights.daily_rows(elder["_id"])
        for sign in insights.signs(rows, elder):
            if sign["level"] in LEVEL_ORDER:
                reasons.append({"level": sign["level"], "kind": "sign", "title": sign["title"], "detail": sign["detail"]})
    return sorted(reasons, key=lambda r: LEVEL_ORDER[r["level"]])


def build():
    """Today's worklist for the whole programme, plus who was already followed up, and today's call counts."""
    database = db.get()
    today = clock.today().isoformat()
    open_items, done = [], []
    for elder in database.elders.find({}):
        follow = _followed_up(elder["_id"], today)
        reasons = _reasons(elder, today, follow["_at"] if follow else None)
        if follow:
            follow.pop("_at")
        who = {"elder_id": elder["_id"], "name": elder["name"], "full_name": elder["full_name"],
               "city": elder.get("city", ""), "followed_up": follow}
        if reasons:
            open_items.append({**who, "level": reasons[0]["level"], "reasons": reasons})
        elif follow:
            done.append(who)
    open_items.sort(key=lambda i: (LEVEL_ORDER[i["level"]], i["reasons"][0]["kind"] != "alert", i["name"]))
    done.sort(key=lambda d: d["followed_up"]["at"], reverse=True)

    called = set(database.calls.distinct("elder_id", {"date": today}))
    answered = set(database.calls.distinct("elder_id", {"date": today, "answered": True}))
    return {
        "date": today,
        "open": open_items,
        "done": done,
        "counts": {"elders": database.elders.count_documents({}), "called": len(called), "answered": len(answered),
                   "act_soon": sum(i["level"] == "urgent" for i in open_items),
                   "keep_an_eye": sum(i["level"] == "watch" for i in open_items)},
    }


def follow_up(elder, user, note=""):
    """A person followed up with this elder today. The family sees it in their messages too."""
    database = db.get()
    now = clock.now()
    by_role = "Care coordinator" if user.get("role") == "admin" else "family"
    note = (note or "").strip()[:280]
    database.followups.insert_one({"elder_id": elder["_id"], "date": clock.today().isoformat(), "at": now,
                                   "by": user["name"], "by_role": by_role, "note": note})
    who = f"{user['name']} from the care team" if user.get("role") == "admin" else user["name"]
    database.messages.insert_one({
        "elder_id": elder["_id"], "created_at": now, "date": clock.today().isoformat(), "kind": "info", "level": "info",
        "text": f"✅ {who} followed up with {elder['name']} today." + (f" Note: {note}" if note else ""),
    })
