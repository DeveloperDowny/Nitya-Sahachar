"""Test data: 8 elders at different stages of their time with Sahachar, and the logins to see them.

Seeding adds any elder (and login) that is missing, so it is safe to run on every request.
To start over, delete the data in MongoDB and refresh the page: everything is seeded again.

The cast, one per stage, so the dashboard tells a story:
- Sushila (day 1)   just joined. No calls yet; the first call asks her permission.
- Ganesh  (day 4)   first days: still getting used to it, presses the keypad a lot.
- Fatima  (day 14)  two weeks: lonely at first, warming up to the daily chat.
- Prakash (day 30)  first month: new diabetes medicine, the habit is forming (55% -> 85%).
- Vasant  (day 45)  hard of hearing: misses calls, uses the keypad.
- Shanta  (day 60)  two months: loneliness easing, mood rising.
- Kaushalya   (day 90)  three months: BP medicine taken more regularly (57% -> 93%); dizziness 3 times lately. The real-phone demo elder.
- Ramesh  (day 90)  three months: dizziness mentions rising in the last three weeks: "Act soon".
Each elder's history ends yesterday; today's call is made live (admin button, API, or a real phone call).
"""

import random
from datetime import date, datetime, time, timedelta, timezone

from app import auth, care, clock, db, texts

DEMO_PASSWORD = "demo1234"
ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "admin1234"
# The admin account is the programme's care coordinator: she sees every elder and works the day's worklist.
ADMIN_NAME = "Meera"
ADMIN_LABEL = "Care coordinator"
# The logins listed on the login screen (besides admin): the live-call family, a helper of two elders, and day 1.
SHOWN_LOGINS = ["amit@example.com", "anjali@example.com", "kavita@example.com", "kaushalya@example.com"]


def elder_email(elder_id):
    """Each elder's own login. It opens only their phone screen, where Sahachar's call rings."""
    return f"{elder_id}@example.com"


def _person(name, hi, mr=None):
    return {"name": name, "hi": hi, "mr": mr or hi}


ELDERS = [
    {
        "_id": "sushila", "history": 0, "consent": "pending",
        "name": "Sushila", "spoken_name": "सुशीला", "full_name": "Sushila Pawar", "age": 74, "city": "Beed", "language": "mr",
        "family": {**_person("Kavita", "कविता"), "relation": "daughter", "lives_in": "Nagpur", "email": "kavita@example.com"},
        "neighbour": _person("Asha", "आशा"),
        "medicine": {"name": "Telma 40", "condition": "BP", "dose_per_day": 1, "tablets_left": 28},
        "memory": None,
    },
    {
        "_id": "ganesh", "history": 3, "consent": "given",
        "name": "Ganesh", "spoken_name": "गणेश", "full_name": "Ganesh Shinde", "age": 80, "city": "Latur", "language": "mr",
        "family": {**_person("Vikram", "विक्रम"), "relation": "son", "lives_in": "Pune", "email": "vikram@example.com"},
        "neighbour": _person("Suresh", "सुरेश"),
        "medicine": {"name": "Ecosprin 75", "condition": "heart", "dose_per_day": 1, "tablets_left": 27},
        "memory": {"en": "asked who was calling", "hi": "पूछा था कि कौन बोल रहा है", "mr": "कोण बोलतंय ते विचारलं होतं"},
    },
    {
        "_id": "fatima", "history": 13, "consent": "given",
        "name": "Fatima", "spoken_name": "फ़ातिमा", "full_name": "Fatima Shaikh", "age": 68, "city": "Malegaon", "language": "hi",
        "family": {**_person("Ayesha", "आयशा"), "relation": "daughter", "lives_in": "Mumbai", "email": "ayesha@example.com"},
        "neighbour": _person("Rukhsana", "रुख़साना"),
        "medicine": {"name": "Amlodipine 5", "condition": "BP", "dose_per_day": 1, "tablets_left": 17},
        "memory": {"en": "missed her grandchildren", "hi": "पोते-पोतियों की याद आ रही थी", "mr": "नातवंडांची आठवण येत होती"},
    },
    {
        "_id": "prakash", "history": 29, "consent": "given",
        "name": "Prakash", "spoken_name": "प्रकाश", "full_name": "Prakash Rao", "age": 70, "city": "Nanded", "language": "hi",
        "family": {**_person("Sanjay", "संजय"), "relation": "son", "lives_in": "Hyderabad", "email": "sanjay@example.com"},
        "neighbour": _person("Deepak", "दीपक"),
        "medicine": {"name": "Metformin 500", "condition": "diabetes", "dose_per_day": 2, "tablets_left": 9},
        "memory": {"en": "went for a morning walk", "hi": "सुबह टहलने गए थे", "mr": "सकाळी फिरायला गेले होते"},
    },
    {
        "_id": "vasant", "history": 44, "consent": "given",
        "name": "Vasant", "spoken_name": "वसंत", "full_name": "Vasant Joshi", "age": 81, "city": "Jalna", "language": "hi",
        "family": {**_person("Neha", "नेहा"), "relation": "daughter", "lives_in": "Dubai", "email": "neha@example.com"},
        "neighbour": _person("Iqbal", "इक़बाल"),
        "medicine": {"name": "Ecosprin 75", "condition": "heart", "dose_per_day": 1, "tablets_left": 18},
        "memory": {"en": "trouble hearing on the phone", "hi": "फ़ोन पर सुनने में दिक्कत थी", "mr": "फोनवर ऐकायला त्रास होता"},
    },
    {
        "_id": "shanta", "history": 59, "consent": "given",
        "name": "Shanta", "spoken_name": "शांता", "full_name": "Shanta Deshmukh", "age": 69, "city": "Nashik", "language": "mr",
        "family": {**_person("Rohan", "रोहन"), "relation": "grandson", "lives_in": "Mumbai", "email": "rohan@example.com"},
        "neighbour": _person("Lata", "लता"),
        "medicine": {"name": "Amlodipine 5", "condition": "BP", "dose_per_day": 1, "tablets_left": 20},
        "memory": {"en": "talked about her old school", "hi": "पुराने स्कूल की बात हुई थी", "mr": "जुन्या शाळेबद्दल बोललो होतो"},
    },
    {
        "_id": "kaushalya", "history": 89, "consent": "given", "phone_mode": "real",
        "rng_seed": "sahachar-kaushalya-19",  # a history whose medicine goes from 57% to 93%
        "name": "Kaushalya", "spoken_name": "कौशल्या", "full_name": "Kaushalya Patil", "age": 74, "city": "Jalna", "language": "hi",
        "family": {**_person("Amit", "अमित"), "relation": "son", "lives_in": "Pune", "email": "amit@example.com"},
        "neighbour": _person("Sunita", "सुनीता"),
        "medicine": {"name": "Telma 40", "condition": "BP", "dose_per_day": 1, "tablets_left": 4},
        "memory": {"en": "knee pain", "hi": "घुटने में दर्द था", "mr": "गुडघा दुखत होता"},
    },
    {
        "_id": "ramesh", "history": 89, "consent": "given",
        "name": "Ramesh", "spoken_name": "रमेश", "full_name": "Ramesh Kulkarni", "age": 78, "city": "Chhatrapati Sambhajinagar",
        "language": "mr",
        "family": {**_person("Priya", "प्रिया"), "relation": "daughter", "lives_in": "Bengaluru", "email": "priya@example.com"},
        "neighbour": _person("Mohan", "मोहन"),
        "medicine": {"name": "Metformin 500", "condition": "diabetes", "dose_per_day": 2, "tablets_left": 40},
        "memory": {"en": "felt a little dizzy", "hi": "थोड़ा चक्कर आया था", "mr": "थोडी चक्कर आली होती"},
    },
]


# How each story changes over its history. `t` goes from 0 (first day) to 1 (yesterday); `day` is the day number.
def _story(elder_id, day, t):
    base = {"answer": 0.93, "taken": 0.85, "mood": 3.8, "lonely": 0.1, "dizzy": 0.01, "knee": 0.0, "keypad": 0.05}
    stories = {
        "ganesh": {"answer": 1.0, "taken": 0.9, "mood": 3.5, "keypad": 0.7, "lonely": 0.2},
        "fatima": {"answer": 0.95, "taken": 0.82, "mood": 2.9 + 0.9 * t, "lonely": 0.55 - 0.3 * t},
        "prakash": {"answer": 0.92, "taken": 0.55 + 0.30 * t, "mood": 3.7, "lonely": 0.05},
        "vasant": {"answer": 0.68, "taken": 0.75, "mood": 3.5, "lonely": 0.2, "dizzy": 0.03, "keypad": 0.45},
        "shanta": {"answer": 0.94, "taken": 0.85, "mood": 2.6 + 1.6 * t, "lonely": 0.6 - 0.45 * t, "keypad": 0.03},
        "kaushalya": {"answer": 0.93, "taken": 0.60 + 0.33 * t, "mood": 3.8 + 0.4 * t, "lonely": 0.12 - 0.08 * t,
                  "dizzy": 0.0, "knee": 0.35 * (1 - t),
                  "dizzy_days": (79, 84, 88)},  # told Sahachar, not Amit: "Act soon" on the family page
        "ramesh": {"answer": 0.74 if day > 75 else 0.95, "taken": 0.90, "mood": 3.2 if day > 68 else 4.0,
                   "dizzy": 0.32 if day > 68 else 0.02},
    }
    return {**base, **stories.get(elder_id, {})}


# Helpers beyond each elder's primary family member, to show the many-to-many links:
# Sushila has two children helping; Anjali, a care volunteer in Jalna, looks after two elders.
EXTRA_HELPERS = [
    {"email": "rahul@example.com", "name": "Rahul", "links": [("sushila", "son")]},
    {"email": "anjali@example.com", "name": "Anjali", "links": [("kaushalya", "care volunteer"), ("vasant", "care volunteer")]},
]


def ensure_seeded():
    """Add any test elder, login or helper link that is missing. Returns True if anything was added.
    Safe to call on every request: when everything is there, it only runs a few quick counts."""
    database = db.get()
    existing = {e["_id"] for e in database.elders.find({}, {"_id": 1})}
    missing = [spec for spec in ELDERS if spec["_id"] not in existing]
    has_admin = database.users.count_documents({"email": ADMIN_EMAIL}, limit=1)
    links_ready = database.care_links.count_documents({"email": EXTRA_HELPERS[-1]["email"]}, limit=1)
    elders_can_log_in = database.users.count_documents({"email": elder_email(ELDERS[-1]["_id"])}, limit=1)
    # Databases made before the care-coordinator console named the admin "Sahachar admin".
    database.users.update_one({"email": ADMIN_EMAIL, "name": "Sahachar admin"}, {"$set": {"name": ADMIN_NAME}})
    if not missing and has_admin and links_ready and elders_can_log_in:
        return False
    db.ensure_indexes()
    if not has_admin:
        database.users.insert_one({
            "email": ADMIN_EMAIL, "name": ADMIN_NAME, "role": "admin",
            "password_hash": auth.hash_password(ADMIN_PASSWORD),
        })
    for spec in missing:
        enrolled = clock.today() - timedelta(days=spec["history"])
        database.elders.insert_one(_elder_doc(spec, enrolled))
        calls, messages, orders = _history(spec, enrolled)
        if calls:
            database.calls.insert_many(calls)
        if messages:
            database.messages.insert_many(messages)
        if orders:
            database.orders.insert_many(orders)

    # Helper accounts and who they help (primary family member first, then the extra helpers).
    for spec in ELDERS:
        user = _ensure_user(spec["family"]["email"], spec["family"]["name"])
        care.link(spec["_id"], user, spec["family"]["relation"], role="primary")
    for helper in EXTRA_HELPERS:
        user = _ensure_user(helper["email"], helper["name"])
        for elder_id, relation in helper["links"]:
            care.link(elder_id, user, relation)
    for spec in ELDERS:
        _ensure_user(elder_email(spec["_id"]), spec["name"], role="elder", elder_id=spec["_id"])
    return True


def _ensure_user(email, name, role="family", elder_id=None):
    user = db.get().users.find_one({"email": email})
    if user:
        return user
    user = {"email": email, "name": name, "role": role, "password_hash": auth.hash_password(DEMO_PASSWORD)}
    if elder_id:
        user["elder_id"] = elder_id
    user["_id"] = db.get().users.insert_one(user).inserted_id
    return user


def _elder_doc(spec, enrolled):
    return {
        "_id": spec["_id"],
        "name": spec["name"], "spoken_name": spec["spoken_name"], "full_name": spec["full_name"],
        "age": spec["age"], "city": spec["city"], "language": spec["language"],
        "agent_name": "सहचर", "consent": spec["consent"], "phone_mode": spec.get("phone_mode", "simulated"),
        "enrolled_on": enrolled.isoformat(),
        "contacts": {
            "family": spec["family"],
            "neighbour": {**spec["neighbour"], "relation": "neighbour"},
        },
        "medicine": {**spec["medicine"], "last_taken_on": None, "refill_pending": False},
        "memory": [{"day": spec["history"], **spec["memory"]}] if spec["memory"] else [],
        "last_order": {"milk": 2, "bread": 1},
        "no_answer_count": 0,
        "announcements": [],
    }


def _at(day_date, hour, minute):
    return datetime.combine(day_date, time(hour, minute), tzinfo=timezone.utc)


def _history(spec, enrolled):
    """One call per day for the elder's history, following their story."""
    days = spec["history"]
    if days == 0:
        return [], [], []
    rng = random.Random(spec.get("rng_seed") or f"sahachar-{spec['_id']}")
    lang = spec["language"]
    hi = lang == "hi"
    values = {"name": spec["spoken_name"], "agent": "सहचर", "family": spec["family"][lang],
              "neighbour": spec["neighbour"][lang]}
    med_question = texts.line(texts.med_question_key(spec["medicine"].get("condition")), lang)
    calls, messages, orders = [], [], []
    missed_in_a_row = 0

    for day in range(1, days + 1):
        when = enrolled + timedelta(days=day - 1)
        t = (day - 1) / max(days - 1, 1)
        s = _story(spec["_id"], day, t)
        started = _at(when, 3, 30 + rng.randint(0, 20))  # about 9 am IST
        call = {
            "_id": f"{spec['_id']}-{day}", "elder_id": spec["_id"], "date": when.isoformat(), "day": day,
            "started_at": started, "channel": "simulated", "kind": "morning", "active": False,
        }

        if day > 1 and rng.random() > s["answer"]:
            missed_in_a_row += 1
            call.update(answered=False, outcome="no_answer", medicine=None, mood=None, lonely=False, signs=[],
                        keypad_used=False, transcript=[], orders=[], notes=[])
            calls.append(call)
            if missed_in_a_row == 2:
                messages.append(_msg(spec, when, started, "alert", "urgent",
                                     f"🚨 {spec['name']} has not answered two calls in a row. Please check on {spec['name']} today. "
                                     f"{spec['neighbour']['name']} (neighbour) has also been alerted."))
            continue
        missed_in_a_row = 0

        lines = []

        def say(who, text):
            lines.append({"who": who, "text": text})

        if day == 1:
            say("ai", texts.line("consent", lang, **values))
            say("elder", "हाँ" if hi else "हो")
            messages.append(_msg(spec, when, started, "info", "info",
                                 f"✅ {spec['name']} agreed to daily calls from Sahachar."))
            say("ai", med_question)
        else:
            say("ai", texts.line("greet", lang, **values) + " " + med_question)
        taken = rng.random() < s["taken"]
        keypad = rng.random() < s["keypad"]
        if keypad:
            say("elder", "…")
            say("ai", texts.line("keypad", lang))
            say("elder", "⌨️ pressed 1" if taken else "⌨️ pressed 2")
        else:
            say("elder", ("हाँ, ले ली" if taken else "नहीं ली") if hi else ("हो, घेतली" if taken else "नाही घेतली"))
        if taken:
            say("ai", texts.line("med_readback", lang))
            say("elder", "हाँ" if hi else "हो")

        signs, lonely = [], rng.random() < s["lonely"]
        mood = max(1, min(5, round(rng.gauss(s["mood"], 0.6))))
        say("ai", texts.line("memory_question_generic", lang))
        dizzy_roll = rng.random()
        forced_dizzy = day in s.get("dizzy_days", ()) and dizzy_roll >= s["dizzy"]
        if forced_dizzy:
            rng.random()  # the knee-pain draw this day would have used, so every later day stays the same
        if dizzy_roll < s["dizzy"] or forced_dizzy:
            signs.append("dizziness")
            mood = min(mood, 3)
            say("elder", "थोड़ा चक्कर आ रहा है" if hi else "थोडी चक्कर येतेय")
            say("ai", texts.line("emergency", lang, **values))
            say("elder", "नहीं, अब ठीक है" if hi else "नको, आता बरं आहे")
        elif rng.random() < s["knee"]:
            signs.append("knee pain")
            say("elder", "घुटने में थोड़ा दर्द है" if hi else "गुडघा थोडा दुखतोय")
        else:
            say("elder", "ठीक है" if hi else "बरं आहे")
        if lonely:
            mood = min(mood, 2)
            say("elder", "मन नहीं लग रहा" if hi else "करमत नाही")
            say("ai", texts.line("elderline_offer", lang))
            say("elder", "नहीं, बस बात कर ली" if hi else "नको, बोलून बरं वाटलं")

        call_orders = []
        if spec["_id"] == "kaushalya" and day % 7 == 3:
            order = _order(spec, when, started, [{"key": "milk", "qty": 2}, {"key": "bread", "qty": 1}], 112)
            orders.append(order)
            call_orders.append(order["_id"])
            say("elder", "दूध और ब्रेड खत्म हो गए")
            say("ai", texts.line("order_readback", lang, items="अमूल दूध दो पैकेट और ब्रेड", total=112))
            say("elder", "हाँ")
        if day % 30 == 25:
            order = _order(spec, when, started, [{"key": "medicine", "qty": 1}], 250)
            orders.append(order)
            call_orders.append(order["_id"])

        say("ai", texts.line("goodbye", lang))
        call.update(answered=True, outcome="completed", medicine="taken" if taken else "missed", mood=mood,
                    lonely=lonely, signs=signs, keypad_used=keypad, transcript=lines, orders=call_orders, notes=[],
                    ended_at=started + timedelta(minutes=3))
        calls.append(call)

        if "dizziness" in signs:
            messages.append(_msg(spec, when, started, "alert", "urgent",
                                 f"🚨 {spec['name']} mentioned dizziness on the morning call. {spec['family']['name']} and "
                                 f"{spec['neighbour']['name']} were alerted; {spec['name']} said they were sitting down and fine."))
        summary = "\n".join([
            f"📋 Daily summary for {spec['name']}, day {day}",
            f"💊 Medicine: {'Taken ✅' if taken else 'Missed ❌ (reminded to take it)'}",
            f"🩺 Health: {', '.join(signs) if signs else 'No new complaints'}",
            f"🙂 Mood: {['', 'very low', 'low', 'okay', 'good', 'very good'][mood]}" + (", felt lonely" if lonely else ""),
        ])
        messages.append(_msg(spec, when, started + timedelta(minutes=4), "summary", "info", summary))

    return calls, messages, orders


def _msg(spec, day_date, created_at, kind, level, text):
    return {"elder_id": spec["_id"], "date": day_date.isoformat(), "created_at": created_at, "kind": kind,
            "level": level, "text": text}


def _order(spec, day_date, created_at, items, total):
    return {"_id": f"{spec['_id']}-{day_date.isoformat()}-{items[0]['key']}", "elder_id": spec["_id"],
            "date": day_date.isoformat(), "created_at": created_at, "items": items, "total": total,
            "shop": "Sharma Medical & Kirana", "payment": "cash on delivery", "status": "delivered"}
