"""Turning call history into what a family wants to know.

- daily rows:   one row per day (the day's call, or a missed call)
- compare:      the first week vs around day 30 vs the latest week
- weekly:       the same numbers week by week, for charts
- signs:        plain-language things to watch (or good news), from simple rules over the last two weeks
Sahachar never diagnoses: signs describe what was said and done on calls, and suggest a person follows up.
"""

from datetime import date

from app import clock, db

SIGN_LABELS = {"dizziness": "Dizziness", "chest pain": "Chest pain", "fall": "A fall", "breathlessness": "Breathlessness",
               "knee pain": "Knee pain", "unwell": "Feeling unwell"}


def daily_rows(elder_id):
    """One row per day. If there were several calls in a day, the last answered one wins."""
    by_day = {}
    for call in db.get().calls.find({"elder_id": elder_id}).sort([("date", 1), ("started_at", 1)]):
        row = {
            "day": call["day"], "date": call["date"], "answered": call.get("answered", False),
            "medicine": call.get("medicine"), "mood": call.get("mood"), "lonely": call.get("lonely", False),
            "signs": call.get("signs", []), "keypad_used": call.get("keypad_used", False),
        }
        current = by_day.get(call["date"])
        if current is None or row["answered"] or not current["answered"]:
            by_day[call["date"]] = row
    return [by_day[d] for d in sorted(by_day)]


def summarise(rows):
    """Headline numbers for a set of days."""
    if not rows:
        return {"days": 0, "answered_pct": None, "medicine_pct": None, "mood_avg": None, "signs": 0, "lonely_days": 0}
    answered = [r for r in rows if r["answered"]]
    asked = [r for r in answered if r["medicine"] in ("taken", "missed", "not confirmed")]
    moods = [r["mood"] for r in answered if r["mood"]]
    return {
        "days": len(rows),
        "answered_pct": round(100 * len(answered) / len(rows)),
        "medicine_pct": round(100 * sum(r["medicine"] == "taken" for r in asked) / len(asked)) if asked else None,
        "mood_avg": round(sum(moods) / len(moods), 1) if moods else None,
        "signs": sum(len([s for s in r["signs"] if s != "knee pain"]) for r in rows),
        "lonely_days": sum(r["lonely"] for r in rows),
    }


def compare(rows, today_day):
    """Then and now. Which columns appear depends on how long the elder has had Sahachar."""
    def between(a, b):
        return [r for r in rows if a <= r["day"] <= b]
    latest = max(today_day, 1)
    if latest <= 7:
        return [{"label": "So far", "range": "Day 1" if latest == 1 else f"Days 1–{latest}", **summarise(between(1, latest))}]
    columns = [{"label": "First week", "range": "Days 1–7", **summarise(between(1, 7))}]
    if latest > 37:  # far enough on that "around day 30" doesn't overlap the latest week
        columns.append({"label": "Around day 30", "range": "Days 24–30", **summarise(between(24, 30))})
    columns.append({"label": "Latest week", "range": f"Days {latest - 6}–{latest}", **summarise(between(latest - 6, latest))})
    return columns


def stage(elder, day, calls_so_far):
    """Where the elder is in their time with Sahachar, in a sentence the family understands."""
    name = elder["name"]
    if elder.get("consent") == "pending":
        return {"name": "Just joined",
                "text": f"Sahachar's first call will introduce itself and ask {name}'s permission before calling every morning."}
    if day <= 7:
        return {"name": "First week",
                "text": f"Sahachar is learning {name}'s routine. Trends appear once there are two weeks of calls."}
    if day <= 30:
        return {"name": "First month",
                "text": f"Habits are forming. Compare {name}'s first week with the latest one."}
    if day <= 60:
        return {"name": "Second month",
                "text": f"{calls_so_far} calls so far. The routine is settling; watch for changes week to week."}
    return {"name": "Settled routine",
            "text": f"{calls_so_far} calls so far. Slow changes over weeks matter most now."}


def weekly(rows):
    weeks = {}
    for r in rows:
        weeks.setdefault((r["day"] - 1) // 7 + 1, []).append(r)
    return [{"week": w, **summarise(weeks[w])} for w in sorted(weeks)]


def signs(rows, elder):
    """Things to watch over the last 14 days, compared with the 14 days before."""
    if not rows:
        return []
    last_day = rows[-1]["day"]
    recent = [r for r in rows if r["day"] > last_day - 14]
    before = [r for r in rows if last_day - 28 < r["day"] <= last_day - 14]
    now, then = summarise(recent), summarise(before)
    name = elder["name"]
    found = []

    def count(rows_, sign):
        return sum(sign in r["signs"] for r in rows_)

    for sign in ("dizziness", "chest pain", "fall", "breathlessness"):
        n, m = count(recent, sign), count(before, sign)
        if n >= 2:
            found.append({"level": "urgent", "title": f"{SIGN_LABELS[sign]} mentioned {n} times in the last two weeks",
                          "detail": f"Up from {m} in the two weeks before. Worth mentioning to {name}'s doctor soon."
                          if n > m else f"Worth mentioning to {name}'s doctor."})
    if then["answered_pct"] is not None and now["answered_pct"] is not None:
        if now["answered_pct"] <= then["answered_pct"] - 10:
            found.append({"level": "watch", "title": f"Answering fewer calls ({now['answered_pct']}% of days)",
                          "detail": f"Down from {then['answered_pct']}%. A family call or a neighbour's visit can check all is well."})
    if then["medicine_pct"] is not None and now["medicine_pct"] is not None:
        if now["medicine_pct"] <= then["medicine_pct"] - 10:
            found.append({"level": "watch", "title": f"Missing more doses ({now['medicine_pct']}% taken)",
                          "detail": f"Down from {then['medicine_pct']}% in the two weeks before."})
        elif now["medicine_pct"] >= then["medicine_pct"] + 8:
            found.append({"level": "good", "title": f"Taking medicine more regularly ({now['medicine_pct']}%)",
                          "detail": f"Up from {then['medicine_pct']}% in the two weeks before."})
    if now["lonely_days"] >= 4:
        found.append({"level": "watch", "title": f"Felt lonely on {now['lonely_days']} of the last 14 days",
                      "detail": "A call or visit from family helps. Sahachar offers Elderline 14567 when this comes up."})
    if then["mood_avg"] and now["mood_avg"] and now["mood_avg"] >= then["mood_avg"] + 0.4:
        found.append({"level": "good", "title": "Mood is better than two weeks ago",
                      "detail": f"Average {now['mood_avg']} out of 5, up from {then['mood_avg']}."})
    if then["mood_avg"] and now["mood_avg"] and now["mood_avg"] <= then["mood_avg"] - 0.4:
        found.append({"level": "watch", "title": "Mood is lower than two weeks ago",
                      "detail": f"Average {now['mood_avg']} out of 5, down from {then['mood_avg']}."})
    keypad_days = sum(r["keypad_used"] for r in recent)
    if keypad_days >= 4:
        found.append({"level": "watch", "title": f"Used the keypad instead of speaking on {keypad_days} days",
                      "detail": f"{name} may be finding it hard to hear on calls. A hearing check could help."})
    med = elder.get("medicine")
    days_left = med["tablets_left"] // max(med["dose_per_day"], 1) if med else 99
    if med and days_left <= 4 and not med.get("refill_pending"):
        found.append({"level": "watch", "title": f"{med['name']} runs out in {days_left} days",
                      "detail": "Sahachar will offer to reorder on the next call."})
    if last_day <= 14 and now["answered_pct"] is not None and now["answered_pct"] >= 80 and not any(f["level"] == "urgent" for f in found):
        found.append({"level": "good", "title": f"Settling in: answered {sum(r['answered'] for r in recent)} of {len(recent)} calls",
                      "detail": f"{name} is picking up Sahachar's morning call. Trends appear after two weeks."})
    order = {"urgent": 0, "watch": 1, "good": 2}
    return sorted(found, key=lambda s: order[s["level"]])


def day_number(elder):
    return (clock.today() - date.fromisoformat(elder["enrolled_on"])).days + 1
