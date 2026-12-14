"""The morning-call agent, simulated.

Real calls go through Twilio. For every other elder (and when Twilio is not set up), this module plays the elder's
side of the call with scripted answers that fit each elder's story, running the exact same call flow (engine.py).
The results land in MongoDB like any other call, so the dashboard updates.
"""

import random

from app import browser_phone, db, engine, telephony

# What each elder tends to say. Probabilities match their story in seed.py.
PERSONAS = {
    "sushila": {"answer": 1.0, "taken": 0.9, "dizzy": 0.0, "lonely": 0.1, "keypad": 0.0, "request": None},
    "ganesh": {"answer": 1.0, "taken": 0.9, "dizzy": 0.0, "lonely": 0.2, "keypad": 0.7, "request": None},
    "fatima": {"answer": 0.95, "taken": 0.85, "dizzy": 0.0, "lonely": 0.3, "keypad": 0.0,
               "request": ("आज मैच में क्या हुआ?", 0.3)},
    "prakash": {"answer": 0.92, "taken": 0.85, "dizzy": 0.0, "lonely": 0.05, "keypad": 0.0,
                "request": ("दूध और ब्रेड खत्म हो गए", 0.3)},
    "kaushalya": {"answer": 0.95, "taken": 0.93, "dizzy": 0.0, "lonely": 0.05, "keypad": 0.0,
              "request": ("दूध और ब्रेड खत्म हो गए", 0.5)},
    "ramesh": {"answer": 0.75, "taken": 0.9, "dizzy": 0.35, "lonely": 0.1, "keypad": 0.0, "request": None},
    "shanta": {"answer": 0.95, "taken": 0.85, "dizzy": 0.0, "lonely": 0.15, "keypad": 0.0,
               "request": ("आज मॅच मध्ये काय झालं?", 0.4)},
    "vasant": {"answer": 0.7, "taken": 0.75, "dizzy": 0.03, "lonely": 0.2, "keypad": 0.6, "request": None},
}


def run_morning_calls():
    """The scheduler's job: call every elder once. Returns what happened to each."""
    results = []
    for elder in db.get().elders.find({}, {"_id": 1, "name": 1, "phone_mode": 1, "consent": 1}):
        results.append(call_elder(elder["_id"]))
    return results


def call_elder(elder_id):
    """Ring the demo elder's phone, otherwise simulate the call.
    The demo elder's phone is a real phone (PHONE_LINE=twilio) or the phone screen in the app (#phone/<elder>)."""
    elder = db.get().elders.find_one({"_id": elder_id})
    if elder.get("phone_mode") == "real":
        if telephony.configured():
            sid = telephony.place_call(elder_id)
            return {"elder": elder["name"], "result": "ringing the real phone", "sid": sid}
        browser_phone.ring(elder_id)
        return {"elder": elder["name"], "result": f"ringing the phone screen (open #phone/{elder_id})"}
    return {"elder": elder["name"], "result": simulate_call(elder_id, elder["language"])}


def simulate_call(elder_id, lang, rng=None):
    rng = rng or random.Random()
    p = PERSONAS.get(elder_id, PERSONAS["kaushalya"])
    if rng.random() > p["answer"]:
        engine.no_answer(elder_id)
        return "no answer"

    hi = lang == "hi"
    yes, no = ("हाँ", "नहीं") if hi else ("हो", "नको")
    taken = rng.random() < p["taken"]
    dizzy = rng.random() < p["dizzy"]
    lonely = rng.random() < p["lonely"]
    use_keypad = rng.random() < p["keypad"]
    request = p["request"][0] if p["request"] and rng.random() < p["request"][1] else None
    unclear_left = 2 if use_keypad else 0

    turn = engine.start_call(elder_id, "simulated", "morning", use_llm=False)
    for _ in range(25):
        if turn["end"]:
            break
        step = turn["step"]
        if turn.get("keypad"):
            turn = engine.handle(digit="1" if (step != "med" or taken) else "2")
            continue
        if step == "med" and unclear_left:
            unclear_left -= 1
            turn = engine.handle(text="क्या?")
            continue
        answer = _answer(step, hi, yes, no, taken, dizzy, lonely, request)
        if step == "memory":
            dizzy = False
        if step == "open":
            lonely = False if lonely else lonely
            request = None
        turn = engine.handle(text=answer)
    return "completed"


def _answer(step, hi, yes, no, taken, dizzy, lonely, request):
    if step in ("consent", "med_readback", "refill", "order_confirm", "rename_confirm", "lang_confirm", "oos_confirm"):
        return yes
    if step == "med":
        return ("हाँ, ले ली" if taken else "नहीं ली") if hi else ("हो, घेतली" if taken else "नाही घेतली")
    if step == "memory":
        if dizzy:
            return "थोड़ा चक्कर आ रहा है" if hi else "थोडी चक्कर येतेय"
        return "ठीक है" if hi else "बरं आहे"
    if step in ("emergency_confirm", "redflag_confirm", "elderline_confirm"):
        return no
    if step == "emergency":  # after the alert, the simulated elder feels better: this closes the emergency
        return "अब ठीक हूँ" if hi else "आता बरं वाटतंय"
    if step == "open":
        if lonely:
            return "मन नहीं लग रहा" if hi else "करमत नाही"
        if request:
            return request
        return "बस"
    return "बस"
