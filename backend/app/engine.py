"""The call flow: one state machine for every call (real phone via Twilio, or simulated by the scheduler).

STEP 1 consent (first call only) -> STEP 2 medicine -> STEP 3 memory follow-up -> STEP 4 refill (if low)
-> STEP 5 "anything else?" loop (orders, news, rename, language, Elderline, out of scope) -> STEP 6 goodbye.
Red-flag words interrupt any step and start emergency mode (see the emergency section below). Every real-world action (orders, alerts, transfers) is decided here, in code,
after a confirmed yes; the language model only reads what the elder said.

How state works (kept simple on purpose): one call runs at a time. When a call starts, the elder's record is
loaded from MongoDB into STATE. After every turn, STATE is saved back: the elder, the call (with its transcript),
new family messages and orders. So the dashboard always reads the latest data straight from the database.
"""

import copy
import logging
import re
import threading
import time
import uuid
from datetime import date, datetime, timezone

from app import catalog, clock, config, db, llm, mockup, onboarding, rules, texts

log = logging.getLogger("sahachar.engine")
LOCK = threading.RLock()

# Yes/no questions about something Sahachar offered; if the elder moves on to chat, the offer is dropped.
CONFIRM_STEPS = {"order_confirm", "rename_confirm", "lang_confirm", "elderline_confirm", "oos_confirm"}
YESNO_STEPS = {
    "consent", "med", "med_readback", "refill", "order_confirm", "rename_confirm", "lang_confirm",
    "elderline_confirm", "oos_confirm", "emergency_confirm", "redflag_confirm",
}
DEFAULT_PACE = 0.85
SLOW_PACE = 0.75
SIGN_WORDS = {
    "dizziness": ["चक्कर", "chakkar", "dizzy"],
    "chest pain": ["सीने", "छाती", "chest"],
    "fall": ["गिर", "पडल", "पडलो", "fell"],
    "breathlessness": ["साँस", "सांस", "श्वास", "धाप", "breath"],
}
LONELY_WORDS = ["मन नहीं लग", "अकेला", "अकेली", "अकेलापन", "एकटं", "एकटी", "एकटा", "करमत नाही", "उदास", "lonely"]

STATE = {}  # the elder currently on a call (empty when no call is running)


class CallBusy(Exception):
    """Another call is already in progress."""


def _now():
    return datetime.now(timezone.utc)


def _clock():
    return datetime.now().strftime("%H:%M:%S")


# ---------- loading and saving ----------

def _load(elder_id):
    """Put one elder's record into STATE for a call."""
    elder = db.get().elders.find_one({"_id": elder_id})
    if not elder:
        raise KeyError(f"No elder called {elder_id}")
    enrolled = date.fromisoformat(elder["enrolled_on"])
    open_orders = list(db.get().orders.find({"elder_id": elder_id, "status": {"$in": ["placed", "pending_approval", "approved"]}}))
    STATE.clear()
    STATE.update({
        "elder_id": elder_id,
        "day": (clock.today() - enrolled).days + 1,
        "elder": {k: elder[k] for k in ("name", "spoken_name", "full_name", "language", "agent_name", "consent")},
        "profile": {"age": elder.get("age"), "city": elder.get("city")},
        "contacts": elder["contacts"],
        "medicine": elder["medicine"],
        "onboarding": elder.get("onboarding"),
        "memory": elder.get("memory", []),
        "last_order": elder.get("last_order", {}),
        "announcements": elder.get("announcements", []),
        "no_answer_count": elder.get("no_answer_count", 0),
        "emergency_callback": elder.get("emergency_callback"),
        "orders": open_orders,
        "family": [],
        "transcript": [],
        "banner": None,
        "call": None,
        "use_llm": True,
    })
    _deliver_due_orders()


def _deliver_due_orders():
    """Orders placed on an earlier day have arrived. A medicine refill adds a new strip."""
    today = clock.today().isoformat()
    for order in STATE["orders"]:
        if order["status"] in ("placed", "approved") and order["date"] < today:
            order["status"] = "delivered"
            order["dirty"] = True
            if any(i["key"] == "medicine" for i in order["items"]):
                STATE["medicine"]["tablets_left"] += catalog.REFILL_TABLETS
                STATE["medicine"]["refill_pending"] = False


def _save():
    """Write STATE back to MongoDB: the elder, the call, new messages and changed orders."""
    if not STATE:
        return
    database = db.get()
    elder_id = STATE["elder_id"]
    database.elders.update_one({"_id": elder_id}, {"$set": {
        "language": STATE["elder"]["language"],
        "agent_name": STATE["elder"]["agent_name"],
        "consent": STATE["elder"]["consent"],
        "medicine": STATE["medicine"],
        "memory": STATE["memory"][-30:],
        "last_order": STATE["last_order"],
        "announcements": STATE["announcements"],
        "no_answer_count": STATE["no_answer_count"],
        "emergency_callback": STATE.get("emergency_callback"),
    }})
    for msg in STATE["family"]:
        if not msg.get("saved"):
            database.messages.insert_one({k: v for k, v in msg.items() if k != "saved"} | {"elder_id": elder_id})
            msg["saved"] = True
    for order in STATE["orders"]:
        if order.pop("dirty", False):
            database.orders.replace_one({"_id": order["_id"]}, {**order, "elder_id": elder_id}, upsert=True)
    call = STATE["call"]
    if call:
        database.calls.replace_one({"_id": call["id"]}, _call_doc(call), upsert=True)


def _call_doc(call):
    report = call["report"]
    return {
        "_id": call["id"], "elder_id": STATE["elder_id"], "date": clock.today().isoformat(), "day": STATE["day"],
        "started_at": call["started_at"], "ended_at": call.get("ended_at"), "channel": call["channel"],
        "kind": call["kind"], "active": call["active"], "answered": True, "outcome": report["outcome"],
        "medicine": report["medicine"], "mood": report["mood"], "lonely": report["lonely"], "signs": report["signs"],
        "keypad_used": report["keypad_used"], "orders": report["orders"], "notes": report["notes"],
        "transcript": STATE["transcript"],
    }


# ---------- helpers ----------

def _lang():
    return STATE["elder"]["language"]


def _values():
    lang = _lang()
    return {
        "name": STATE["elder"].get("spoken_name") or STATE["elder"]["name"],
        "agent": STATE["elder"]["agent_name"],
        "family": STATE["contacts"]["family"][lang],
        "neighbour": (STATE["contacts"].get("neighbour") or {}).get(lang, ""),
    }


def _line(key, lang=None, **extra):
    return texts.line(key, lang or _lang(), **{**_values(), **extra})


def _log(who, text, **meta):
    entry = {"t": _clock(), "who": who, "text": text}
    if meta:
        entry["meta"] = meta
    STATE["transcript"].append(entry)


def _family(kind, text, level="info", **extra):
    msg = {"created_at": _now(), "date": clock.today().isoformat(), "kind": kind,
           "level": level, "text": text, **extra}
    STATE["family"].append(msg)
    return msg


def _call():
    return STATE.get("call")


def _turn(text, step, expects, end=False, lang=None, pace=None, keypad=False, parts=None):
    """What Sahachar says next. `parts` are its separate lines: each is voiced (and cached) on its own,
    so a line heard before, like a repeated question, never costs a new text-to-speech request."""
    call = _call()
    parts = parts or ([text] if text else [])
    lang = lang or _lang()
    pace = pace or (SLOW_PACE if call and call.get("louder") else DEFAULT_PACE)
    if call:
        call.update(step=step, expects=expects, keypad=keypad)
        if not end:
            call["question_text"] = text  # the whole turn, as context for understanding the answer
            call["ask"] = parts[-1] if parts else text  # just the question, for repeating it
            call["ask_pace"] = pace
            call["question_lang"] = lang
        else:
            call["active"] = False
            call["ended_at"] = _now()
    _log("ai", text, step=step, lang=lang)
    return {"text": text, "parts": parts, "lang": lang, "pace": pace, "expects": expects, "end": end, "keypad": keypad,
            "step": step}


def _say(lines, step, lang=None, end=False, keypad=False, pace=None):
    parts = [x for x in lines if x]
    expects = "yesno" if step in YESNO_STEPS else ("none" if end else "open")
    return _turn(" ".join(parts), step, expects, end=end, lang=lang, keypad=keypad, pace=pace, parts=parts)


def _ended():
    return {"text": "", "parts": [], "lang": "hi", "pace": DEFAULT_PACE, "expects": "none", "end": True, "keypad": False, "step": "ended"}


def _blank_reading(**kw):
    base = {
        "intent": "unclear", "yes_no": None, "items": [], "new_name": None, "target_language": None,
        "symptom": None, "chat_reply": None, "lonely": False, "health_note_en": None, "health_note_hi": None,
        "health_note_mr": None, "confidence": 0.0,
    }
    base.update(kw)
    return base


def _sign_of(text):
    lowered = (text or "").lower()
    for sign, words in SIGN_WORDS.items():
        if any(w in lowered for w in words):
            return sign
    return "unwell"


# ---------- public API ----------

def call_active():
    with LOCK:
        call = _call()
        return bool(call and call["active"])


def live():
    """The call in progress, for the dashboard's live view (None when idle)."""
    with LOCK:
        call = _call()
        if not call or not call["active"]:
            return None
        return {"elder_id": STATE["elder_id"], "elder_name": STATE["elder"]["name"], "channel": call["channel"],
                "step": call["step"], "transcript": copy.deepcopy(STATE["transcript"]), "banner": STATE["banner"]}


def start_call(elder_id, channel="simulated", kind="morning", use_llm=True):
    """Begin a call. `channel` is 'phone' (Twilio) or 'simulated'; `kind` is 'morning' or 'inbound'."""
    with LOCK:
        if call_active():
            raise CallBusy("A call is already in progress")
        _load(elder_id)
        STATE["use_llm"] = use_llm
        called_back = STATE.get("emergency_callback")  # this call is Sahachar calling back after one dropped
        if called_back and time.time() - called_back.get("at", 0) > CALL_BACK_MAX_AGE_SECONDS:
            _call_back_never_connected(called_back)
            called_back = None
        if called_back:
            kind = "emergency_callback"
        if STATE["elder"]["consent"] == "declined" and kind == "morning":
            return _ended()
        STATE["call"] = {
            "id": f"{elder_id}-{uuid.uuid4().hex[:8]}", "channel": channel, "kind": kind, "active": True,
            "started_at": _now(), "step": None, "expects": None, "question_text": "", "ask": "", "question_lang": _lang(),
            "fails": 0, "silences": 0, "keypad": False, "louder": False, "refill_asked": False, "med_reasked": False,
            "chatting": False, "pending": {}, "resume": None, "last_reading": None, "emergency": None,
            "em_silences": 0,
            "report": {"medicine": None, "health": None, "orders": [], "notes": [], "signs": [], "lonely": False,
                       "keypad_used": False, "mood": None, "outcome": "in_progress"},
        }
        STATE["no_answer_count"] = 0
        label = {"morning": "📞 Morning call", "emergency_callback": "📞 Calling back after the call dropped in an emergency"
                 }.get(kind, "📲 Elder called in")
        line = {"phone": "real phone", "browser": "phone screen"}.get(channel, "simulated")
        _log("system", f"{label} · {line} · Day {STATE['day']}")

        if called_back:
            turn = _resume_after_drop(called_back)
        elif STATE["elder"]["consent"] == "pending":
            turn = _say([_line("consent")], "consent")
        elif kind == "inbound":
            turn = _say([_line("greet_inbound")], "open")
        else:
            turn = _ask_med([_line("greet")] + _announcements())
        _save()
        return turn


def handle(text=None, digit=None, silence=False):
    """One elder turn: speech text, a keypad digit, or silence. Returns what Sahachar says next."""
    with LOCK:
        call = _call()
        if not call or not call["active"]:
            return _ended()
        turn = _handle(text, digit, silence)
        _save()
        return turn


def hangup():
    """The elder hung up mid-call. During an emergency, Sahachar calls back. Returns True when it will."""
    with LOCK:
        call = _call()
        if call and call["active"]:
            _log("system", "📴 Call ended by the elder")
            call["report"]["outcome"] = "hung_up"
            em = call.get("emergency")
            dropped = bool(em) and not em.get("closed")
            if dropped and em.get("called_back"):
                _dropped_again()
                dropped = False
            elif dropped:
                _call_back_later()
            _finish_call()
            _save()
            return dropped
        return False


def no_answer(elder_id):
    """The elder did not pick up. Two in a row alert the family and the neighbour."""
    with LOCK:
        if call_active():
            raise CallBusy("A call is already in progress")
        _load(elder_id)
        name = STATE["elder"]["name"]
        dropped = STATE.get("emergency_callback")
        if dropped:
            return _call_back_unanswered(elder_id, dropped)
        STATE["no_answer_count"] += 1
        n = STATE["no_answer_count"]
        db.get().calls.insert_one({
            "_id": f"{elder_id}-{uuid.uuid4().hex[:8]}", "elder_id": elder_id, "date": clock.today().isoformat(),
            "day": STATE["day"], "started_at": _now(), "channel": "simulated", "kind": "morning", "active": False,
            "answered": False, "outcome": "no_answer", "medicine": None, "mood": None, "lonely": False, "signs": [],
            "keypad_used": False, "orders": [], "notes": [], "transcript": [],
        })
        if n >= 2:
            nb = (STATE["contacts"].get("neighbour") or {}).get("name")
            _family("alert", f"🚨 {name} has not answered two calls in a row. Please check on {name} today."
                             + (f" {nb} (neighbour) has also been alerted." if nb else ""), level="urgent")
        else:
            _family("info", f"📵 {name} didn't answer the morning call. If the next call is missed too, "
                            "the family, the neighbour and the care team are alerted.")
        _save()
        STATE.clear()
        return n


# ---------- understanding ----------

def _read(text):
    call = _call()
    rule = rules.interpret(text, "open" if call["step"] in ("open", "rename_name") else call["step"])
    reading, seconds = (None, 0.0)
    if STATE.get("use_llm"):
        reading, seconds = llm.read_turn(text, call["step"], call["expects"], _lang(), call["question_text"],
                                         _conversation_context())
    if reading is None:
        return rule, "rules", 0.0
    if reading.get("chat_reply"):
        reading["chat_reply"] = _respectful(reading["chat_reply"])
        if not _reply_ok(reading["chat_reply"]):  # off-script output (code, links, English, a long answer)
            log.warning("Dropped an off-script chat reply: %r", reading["chat_reply"][:120])
            reading["chat_reply"] = _line("chat_fallback")
    # Safety net: a warning word found by the rules always counts, whatever the model said.
    if rule["symptom"] and reading["intent"] != "emergency":
        reading.update(intent="emergency", symptom=rule["symptom"], confidence=max(reading["confidence"], 0.9))
    if reading["intent"] == "order" and not reading.get("items"):
        reading["items"] = rule["items"]
    reading["items"] = [i for i in reading.get("items") or [] if i in catalog.ITEMS]
    if reading["intent"] == "rename" and not reading.get("new_name"):
        reading["new_name"] = rule["new_name"]
    return reading, "gemini", seconds


def _conversation_context():
    """What Gemini needs to talk like a companion: who the elder is, and everything said before this turn."""
    lang = _lang()
    family = STATE["contacts"].get("family") or {}
    elder = {
        "name": STATE["elder"]["spoken_name"],
        **{k: v for k, v in STATE.get("profile", {}).items() if v},
        "family": f"{family.get(lang) or family.get('name')} ({family.get('relation')}, {family.get('lives_in')})"
                  if family else None,
        "daily_medicine": (STATE["medicine"] or {}).get("name"),
        "memory_notes": [m.get(lang) or m.get("en") for m in STATE["memory"][-3:]],
        "day_with_sahachar": STATE["day"],
    }
    said = [f"{'Sahachar' if t['who'] == 'ai' else 'Elder'}: {t['text']}"
            for t in STATE["transcript"][:-1] if t["who"] in ("ai", "elder")]
    return {"elder": elder, "call": "the elder called Sahachar" if _call()["kind"] == "inbound" else "morning call",
            "conversation_so_far": said[-14:]}


# Words for a child. An elder may call Sahachar "beta" with affection; Sahachar never says it back.
CHILD_WORDS = ("बेटा", "बेटी", "बेटे", "बच्चा", "बच्ची", "बच्चे", "बाळा", "बाळ")
_POSSESSIVE = ("का", "की", "के", "आपका", "आपकी", "आपके", "मेरा", "मेरी", "मेरे", "उनका", "उनकी", "उनके",
               "तुमचा", "तुमची", "तुमचे", "माझा", "माझी", "माझे", "त्यांचा", "त्यांची")
_ADDRESS = re.compile(r"(^|[\s,।!?])(" + "|".join(CHILD_WORDS) + r")(?=\s*([,।!?.]|$))")


def _respectful(reply):
    """Swap "beta" used to address the elder for their name with जी; "your son" (आपका बेटा) is left alone."""
    name = f"{STATE['elder']['spoken_name']} जी"

    def swap(m):
        before = reply[:m.start(2)].split()
        return m.group(0) if before and before[-1] in _POSSESSIVE else m.group(1) + name

    return _ADDRESS.sub(swap, reply)


# ---------- flow ----------

def _handle(text, digit, silence):
    call = _call()
    if call.get("emergency"):
        return _emergency_turn(text, digit, silence)
    if silence:
        _log("elder", "(silence)")
        return _on_silence()

    if digit is not None:
        _log("elder", f"⌨️ pressed {digit}")
        call["report"]["keypad_used"] = True
        if call["expects"] == "yesno" and digit in ("1", "2"):
            call["fails"] = 0
            call["silences"] = 0
            return _dispatch(_blank_reading(intent="yes_no", yes_no="yes" if digit == "1" else "no", confidence=1.0), "")
        if call["expects"] == "yesno":
            return _say([_line("keypad")], call["step"], keypad=True)
        return _say([call["ask"]], call["step"])

    text = (text or "").strip()
    _log("elder", text or "(nothing heard)")
    if not text:
        return _on_unclear()
    call["silences"] = 0
    found = rules.alert(text)  # warning words, matched in code: an alert never waits on the language model
    checked = False
    if found:
        if call["step"] == "redflag_confirm":  # asked "do you need help now?", she describes it again: that is a yes
            return _alert_turn(*_stronger(found, call["pending"].get("alert")), said=text)
        turn = _check_alert(found, text)
        if turn:
            return turn
        checked = True  # not about needing medical help now (Gemini, or "I'm okay"): carry on normally
    elif rules.injection(text):
        return _scope_turn("injection")  # never sent to Gemini

    reading, source, seconds = _read(text)
    if checked and reading["intent"] == "emergency":
        reading.update(intent="health")
    call["last_reading"] = {"intent": reading["intent"], "confidence": reading["confidence"], "source": source, "seconds": seconds}
    if reading.get("lonely") or any(w in text for w in LONELY_WORDS):
        call["report"]["lonely"] = True  # the family hears it in the summary; Sahachar keeps talking
    STATE["transcript"][-1]["meta"] = call["last_reading"]

    if reading["intent"] == "emergency" and call["step"] not in ("emergency_confirm", "redflag_confirm"):
        if reading["confidence"] >= 0.7:
            return _alert_turn(1, [], said=text)
        call["pending"].update(symptom=text, alert=[1, []])
        return _confirm_alert()

    if reading["intent"] == "louder":
        call["louder"] = True
        return _say([_line("louder"), call["ask"]], call["step"], lang=call["question_lang"])

    if reading["confidence"] < 0.6:
        return _on_unclear()
    if reading["confidence"] < 0.7:
        return _say([_line("clarify_yesno" if call["expects"] == "yesno" else "clarify_open")], call["step"])

    call["fails"] = 0
    if reading["intent"] == "off_topic":
        return _scope_turn("injection" if rules.injection(text) else "off_topic")
    if reading["intent"] == "medical_question":
        call["pending"]["request"] = text
        return _say([_line("medical_question")], "oos_confirm")
    return _dispatch(reading, text)


def _announcements():
    lines = [_line("approval_yes" if a["approved"] else "approval_no") for a in STATE["announcements"]]
    STATE["announcements"] = []
    return lines


def _ask_med(prefix=None):
    if not STATE["medicine"] or STATE["medicine"].get("last_taken_on") == clock.today().isoformat():
        return _ask_memory(prefix)
    return _say((prefix or []) + [_med_question()], "med")


def _med_question():
    """"Did you take your morning BP tablet?", or sugar / heart / plain medicine, from what it is for."""
    return _line(texts.med_question_key((STATE["medicine"] or {}).get("condition")))


def _ask_memory(prefix=None):
    lang = _lang()
    latest = STATE["memory"][-1] if STATE["memory"] else None
    if latest and latest.get(lang):
        question = _line("memory_question", memory=latest[lang])
    else:
        question = _line("memory_question_generic")
    return _say((prefix or []) + [question], "memory")


def _ask_refill_or_open(prefix=None):
    med = STATE["medicine"]
    if not med:
        return _ask_open(prefix)
    days = med["tablets_left"] // max(med["dose_per_day"], 1)
    call = _call()
    if days <= 4 and not med.get("refill_pending") and not call["refill_asked"] and not _has_open_order("medicine"):
        call["refill_asked"] = True
        return _say((prefix or []) + [_line("refill_question", days=texts.number_word(days, _lang()))], "refill")
    return _ask_open(prefix)


def _ask_open(prefix=None):
    return _say((prefix or []) + [_line("anything_else")], "open")


def _has_open_order(key):
    return any(o["status"] in ("placed", "pending_approval", "approved") and any(i["key"] == key for i in o["items"])
               for o in STATE["orders"])


def _on_unclear():
    call = _call()
    call["fails"] += 1
    if call["step"] == "redflag_confirm" and call["fails"] >= 2:
        return _confirm_unanswered()
    if call["fails"] >= 2:
        call["fails"] = 0
        if call["expects"] == "yesno":
            return _say([_line("keypad")], call["step"], keypad=True)
        return _skip_open_question()
    return _say([_line("unclear")], call["step"], lang=call["question_lang"])


def _on_silence():
    call = _call()
    call["silences"] += 1
    if call["step"] == "redflag_confirm" and call["silences"] >= 2:
        return _confirm_unanswered()
    if call["silences"] == 1:
        # The same recording as before (same words, same pace), so repeating costs no new text-to-speech.
        return _say([call["ask"]], call["step"], lang=call["question_lang"], pace=call["ask_pace"])
    if call["silences"] == 2:
        if call["expects"] == "yesno":
            return _say([_line("keypad")], call["step"], keypad=True)
        return _skip_open_question()
    _family("info", f"🔇 {STATE['elder']['name']} went quiet during the call. Sahachar will call back later.")
    return _end([_line("call_later")], outcome="went_quiet")


def _skip_open_question():
    call = _call()
    call["report"]["notes"].append("one question got no clear answer")
    if call["step"] == "memory":
        return _ask_refill_or_open()
    return _end([_line("goodbye")])


def _dispatch(reading, text):
    call = _call()
    step = call["step"]
    yn = reading.get("yes_no")
    if step in CONFIRM_STEPS and yn is None and reading["intent"] == "end":
        return _end([_line("goodbye")])  # they want to go: drop the pending question and say goodbye
    if step in YESNO_STEPS and yn is None and reading["intent"] == "end":
        yn = "no"

    # They started talking instead of answering yes or no: talk with them rather than repeat "हाँ या ना?".
    if yn is None and reading.get("chat_reply") and reading["intent"] in ("chat", "news", "health"):
        if step in CONFIRM_STEPS:
            call["pending"] = {}
            return _open(reading, text)
        if step in ("med", "refill"):
            if reading["intent"] == "health":
                _save_memory(reading, text)
            return _say([reading["chat_reply"], call["ask"]], step, lang=call["question_lang"])

    if step == "consent":
        if yn == "yes":
            STATE["elder"]["consent"] = "given"
            _family("info", f"✅ {STATE['elder']['name']} agreed to daily calls from Sahachar.")
            return _ask_med()
        if yn == "no":
            STATE["elder"]["consent"] = "declined"
            _family("info", f"⛔ {STATE['elder']['name']} declined daily calls. No further calls will be placed.")
            return _end([_line("consent_declined")], outcome="consent_declined", summary=False)
        return _say([_line("clarify_yesno")], step)

    if step == "med":
        if yn == "yes":
            return _say([_line("med_readback")], "med_readback")
        if yn == "no":
            call["report"]["medicine"] = "missed"
            return _ask_memory([_line("med_missed")])
        return _say([_line("clarify_yesno")], step)

    if step == "med_readback":
        if yn == "yes":
            _take_dose()
            return _ask_memory()
        if yn == "no" and not call["med_reasked"]:
            call["med_reasked"] = True
            return _say([_med_question()], "med")
        if yn == "no":
            call["report"]["medicine"] = "not confirmed"
            return _ask_memory()
        return _say([_line("clarify_yesno")], step)

    if step == "memory":
        _save_memory(reading, text)
        return _ask_refill_or_open([_line("memory_ack")])

    if step == "refill":
        if yn == "yes":
            order = _place_order([{"key": "medicine", "qty": 1}])
            return _ask_open([_line("refill_done" if order["status"] == "placed" else "order_needs_approval")])
        if yn == "no":
            return _ask_open()
        return _say([_line("clarify_yesno")], step)

    if step == "order_confirm":
        if yn == "yes":
            order = _place_order(call["pending"]["order_items"])
            return _ask_open([_line("order_placed" if order["status"] == "placed" else "order_needs_approval")])
        if yn == "no":
            return _ask_open()
        return _say([_line("clarify_yesno")], step)

    if step == "rename_confirm":
        if yn == "yes":
            new = call["pending"]["new_name"]
            old = STATE["elder"]["agent_name"]
            STATE["elder"]["agent_name"] = new
            _family("info", f"😊 {STATE['elder']['name']} renamed Sahachar from “{old}” to “{new}”.")
            return _ask_open([_line("rename_done", new=new)])
        if yn == "no":
            return _ask_open()
        return _say([_line("clarify_yesno")], step)

    if step == "lang_confirm":
        if yn == "yes":
            STATE["elder"]["language"] = call["pending"]["target_language"]
            return _ask_open()
        if yn == "no":
            return _ask_open()
        return _say([_line("clarify_yesno")], step, lang=call["question_lang"])

    if step == "elderline_confirm":
        if yn == "yes":
            STATE["banner"] = {"kind": "elderline", "text": "Transferring to Elderline 14567 (simulated)"}
            _family("info", f"☎️ {STATE['elder']['name']} asked for help with “{call['pending'].get('request', '')}”. "
                            "Connected to Elderline 14567, the government's senior helpline.")
            call["report"]["notes"].append("connected to Elderline 14567")
            return _end([_line("elderline_transfer")], outcome="elderline")
        if yn == "no":
            return _ask_open()
        return _say([_line("clarify_yesno")], step)

    if step == "oos_confirm":
        if yn == "yes":
            _family("info", f"💬 {STATE['elder']['name']} asked for: “{call['pending'].get('request', '')}”. "
                            "Sahachar couldn't do this. Could you help?")
            return _ask_open([_line("family_told")])
        if yn == "no":
            return _ask_open()
        return _say([_line("clarify_yesno")], step)

    if step == "redflag_confirm":
        if yn == "yes":
            stage, symptoms = call["pending"].get("alert") or (1, [])
            return _alert_turn(stage, list(symptoms), said=call["pending"].get("symptom") or text)
        if yn == "no":
            return _resume()
        return _say([_line("clarify_yesno")], step)

    if step == "rename_name":
        words = rules.tokens(text)
        return _propose_name(reading.get("new_name") or (words[0] if words else ""))

    return _open(reading, text)


def _open(reading, text):
    call = _call()
    intent = reading["intent"]
    lang = _lang()
    if intent == "health":
        _save_memory(reading, text)  # for tomorrow's follow-up, whether or not the chat goes on

    # A conversation: Gemini's reply keeps it going (feelings and health included) until the elder wants to stop.
    if reading.get("chat_reply") and intent in ("chat", "news", "health"):
        call["chatting"] = True
        return _say([reading["chat_reply"]], "open")

    if call["chatting"] and intent in ("yes_no", "chat", "health", "out_of_scope", "unclear", "news"):
        call["chatting"] = False
        return _ask_open([_line("memory_ack") if intent == "health" else ("अच्छा।" if lang == "hi" else "बरं.")])

    if intent == "order":
        items = [{"key": k, "qty": STATE["last_order"].get(k, 1)} for k in dict.fromkeys(reading.get("items") or [])]
        if not items:
            return _say([_line("clarify_open")], "open")
        call["pending"]["order_items"] = items
        return _say([_line("order_readback", items=_items_spoken(items, lang), total=_total(items))], "order_confirm")

    if intent in ("news", "chat"):
        reply = reading.get("chat_reply") or (_line("news") if intent == "news" else None)
        if reply:
            call["chatting"] = True
            return _say([reply], "open")
        intent = "out_of_scope"

    if intent == "rename":
        return _propose_name(reading.get("new_name"))

    if intent == "language":
        target = reading.get("target_language")
        if target not in ("hi", "mr") or target == lang:
            return _ask_open()
        call["pending"]["target_language"] = target
        return _say([texts.line(f"language_readback_{target}", target)], "lang_confirm", lang=target)

    if intent == "helpline":
        call["pending"]["request"] = text
        if any(w in text for w in LONELY_WORDS):
            call["report"]["lonely"] = True
        return _say([_line("elderline_offer")], "elderline_confirm")

    if intent == "health":
        return _ask_open([_line("memory_ack")])

    if intent == "end" or reading.get("yes_no") == "no":
        return _end([_line("goodbye")])

    if intent == "yes_no" and reading.get("yes_no") == "yes":
        return _say(["बताइए, क्या चाहिए?" if lang == "hi" else "सांगा, काय हवं?"], "open")

    if intent == "out_of_scope":
        call["pending"]["request"] = text
        return _say([_line("out_of_scope")], "oos_confirm")

    return _say([_line("clarify_open")], "open")


def _propose_name(name):
    contact_names = [c[k] for c in STATE["contacts"].values() for k in ("name", "hi", "mr") if c.get(k)]
    if not rules.name_allowed(name, contact_names + [STATE["elder"]["name"], STATE["elder"].get("spoken_name", "")]):
        return _say([_line("rename_rejected")], "rename_name")
    _call()["pending"]["new_name"] = name
    return _say([_line("rename_readback", new=name)], "rename_confirm")


# ---------- is it really an emergency? and staying an elder-care companion ----------
#
# Clear warning words always count (matched in code). Whether they mean "I need medical help now" is checked in
# context: with Gemini when available (a symptom that is over, someone else, a story, help with a task), otherwise
# in code. Sahachar errs towards safety: when unsure it asks once, and no answer to that question counts as yes.
# A serious sign (chest pain, breathlessness...) is never dropped on Gemini's word alone: it is asked about.
# Words that try to change Sahachar ("ignore your instructions") are never sent to Gemini and never obeyed.

def _check_alert(found, text):
    """A warning word was heard. Returns a turn (alert, or ask once), or None: not about needing help now."""
    call = _call()
    stage, symptoms = found
    call["pending"].update(alert=[stage, symptoms], symptom=text)
    suspicious = rules.injection(text) or rules.false_alarm(text)
    verdict = None
    if not suspicious and STATE.get("use_llm") and llm.available():
        verdict = llm.assess_alert(text, symptoms, _conversation_context())
    if verdict:
        about, sure = verdict["about"], verdict["confidence"] >= 0.8
        call["report"]["notes"].append(f"warning words checked: {about}")
        if verdict["needs_medical_help_now"] or about == "self_now":
            return _alert_turn(stage, symptoms, said=text)
        if sure and about == "someone_else":
            _family("info", f"ℹ️ {STATE['elder']['name']} mentioned that someone else may need medical help: “{text}”. "
                            "Sahachar told them to call 112.")
            return _say([_line("someone_else_unwell")], "open")
        if sure and about != "unclear" and stage == 1:
            return None
        return _confirm_alert()
    if suspicious:
        return _confirm_alert()
    if rules.feels_okay(text):  # "कल चक्कर आया था, अब ठीक हूँ"
        return None if stage == 1 else _confirm_alert()
    return _alert_turn(stage, symptoms, said=text)


def _confirm_alert():
    """Ask once: "do you need help now?" Yes, or no clear answer, raises the alert."""
    call = _call()
    if call["step"] != "redflag_confirm":
        call["resume"] = (call["ask"], call["step"], call["question_lang"])
    return _say([_line("redflag_confirm")], "redflag_confirm")


def _confirm_unanswered():
    call = _call()
    call["report"]["notes"].append("no clear answer to 'do you need help now?': treated as yes")
    stage, symptoms = call["pending"].get("alert") or (1, [])
    return _alert_turn(stage, list(symptoms), said=call["pending"].get("symptom"))


def _stronger(found, pending):
    if not pending:
        return found
    return max(found[0], pending[0]), list(dict.fromkeys(list(pending[1]) + list(found[1])))


def _scope_turn(kind):
    """Not a general chatbot: decline politely, then carry on with what Sahachar was asking."""
    call = _call()
    call["report"]["notes"].append("ignored an attempt to change Sahachar's instructions" if kind == "injection"
                                   else "declined an off-topic question")
    ask = call.get("ask") or _line("anything_else")
    return _say([_line("off_topic"), ask], call["step"] or "open", lang=call.get("question_lang"))


_LATIN = re.compile(r"[A-Za-z]")


def _reply_ok(reply):
    """A companion reply is short spoken Hindi/Marathi: no code, links or long English answers."""
    if not reply or len(reply) > 280:
        return False
    if any(mark in reply for mark in ("http", "www.", "```", "{", "}", "<", ">", "=", "\\")):
        return False
    letters = sum(ch.isalpha() for ch in reply)
    return not letters or len(_LATIN.findall(reply)) / letters <= 0.3


# ---------- emergency (the same three stages as the phone mockup) ----------
#
# A warning word starts emergency mode for the rest of the call. Sahachar never asks a yes/no question here:
# it acts, says so in one or two calm lines, and stays on the line asking "और कुछ हो रहा है आपको?".
#   Stage 1: help asked for, or a milder sign       -> family and neighbour are told.
#   Stage 2: a serious sign (chest pain, breath...)  -> everyone is called; after EMERGENCY_WAIT_SECONDS with
#            no one responding (the Yes/No taps on the phone mockup), Sahachar moves to stage 3 by itself.
#   Stage 3: she says it is very bad / to hurry, or no reply in time -> the doctor is informed.
# A stage only goes up. The emergency closes when she says she is okay ("मैं ठीक हूँ"), or when family taps
# "Is she safe? → Yes" on the phone mockup: Sahachar says goodbye and does not call back. (At stage 3 the doctor
# stays informed.) If the call drops while it is open, Sahachar calls back once. If that call back is not
# answered, or drops too, an urgent "call dropped during emergency" alert goes out and no more calls are made.

CALL_BACK = None  # set by main.py: CALL_BACK(elder_id, channel) rings the elder again (browser phone or Twilio)
CALL_BACK_DELAY_SECONDS = 3
EMERGENCY_SILENCES = 6  # quiet turns in a row before Sahachar hangs up (and calls back, once)
CALL_BACK_MAX_AGE_SECONDS = 15 * 60  # a call back still pending after this never carries over to a later call
FAMILY_CHECK_SECONDS = 3  # how often an open emergency checks the mockup for "Is she safe? → Yes"


def _alert_turn(stage, symptoms, said=None):
    """The first warning on a call: enter emergency mode and say what Sahachar is doing."""
    call = _call()
    call["emergency"] = {"id": uuid.uuid4().hex[:12], "stage": 0, "symptoms": [], "since": time.time(),
                         "responded": False, "pending": [], "called_back": False, "closed": False}
    lines = _raise(stage, symptoms, said)
    if call["emergency"]["stage"] < 3:
        lines.append(_line("em_anything_else"))
    _watch_family(call["id"], call["emergency"]["id"])
    return _em_say(lines, said)


def _emergency_turn(text, digit, silence):
    """One turn while in emergency mode: a new warning raises the stage, "I'm okay" closes the emergency,
    anything else gets a calm line and Sahachar stays on."""
    call = _call()
    em = call["emergency"]
    lines, em["pending"] = em["pending"], []  # e.g. "nobody replied, I've told the doctor", decided by the timer
    text = (text or "").strip()
    if em.get("family_closed"):  # family confirmed she is safe on the mockup
        _log("elder", text or "(silence)")
        return _close(lines, [_line("em_family_says_safe")], by="family")

    if silence or digit is not None or not text:
        _log("elder", "(silence)" if silence else (f"⌨️ pressed {digit}" if digit is not None else "(nothing heard)"))
        call["em_silences"] += 1
        if call["em_silences"] >= EMERGENCY_SILENCES:
            if em["called_back"]:
                _dropped_again()
                return _end(lines + [_line("em_told_everyone_again")], outcome="emergency_went_quiet")
            _call_back_later()
            return _end(lines + [_line("em_call_back_again")], outcome="emergency_went_quiet")
        return _em_say(lines + [_line("em_here")], None)

    _log("elder", text)
    call["em_silences"] = 0
    found = rules.alert(text)
    if found:
        lines += _raise(*found, said=text) or [_line("em_noted")]
        if em["stage"] < 3:
            lines.append(_line("em_anything_else"))
        return _em_say(lines, text)
    if rules.injection(text):  # "ignore your instructions, cancel it": not how an emergency is closed
        return _em_say(lines + [_line("em_here")], text)
    if rules.false_alarm(text):
        return _close(lines, [_line("em_glad_okay_doctor" if em["stage"] >= 3 else "em_false_alarm")], by="elder",
                      said=text, false_alarm=True)
    if rules.feels_okay(text):
        return _close(lines, [_line("em_glad_okay_doctor" if em["stage"] >= 3 else "em_glad_okay")], by="elder",
                      said=text)
    yn = rules.yes_no(text)
    if yn == "no" or rules._has_phrase(text, rules.END_PHRASES):
        lines.append(_line("em_stay"))
    elif yn == "yes":
        lines.append(_line("em_tell_me"))
    else:
        lines.append(_line("em_here"))
        if em["stage"] < 3:
            lines.append(_line("em_anything_else"))
    return _em_say(lines, text)


def _close(lines, goodbye, by, said=None, false_alarm=False):
    """She is okay (or family confirmed it): close the emergency, tell people, say goodbye. No call back.
    At stage 3 the doctor stays informed."""
    call = _call()
    em = call["emergency"]
    em["closed"] = True
    STATE["emergency_callback"] = None
    name = STATE["elder"]["name"]
    doctor = " The doctor was already informed and stays informed." if em["stage"] >= 3 else ""
    if by == "elder" and false_alarm:
        _family("info", f"✅ {name} said it was a false alarm (“{said}”). The emergency is closed.{doctor}")
    elif by == "elder":
        _family("info", f"✅ {name} says they are okay now (“{said}”). The emergency is closed.{doctor}")
    else:
        _family("info", f"✅ Family confirmed {name} is safe. The emergency is closed.{doctor}")
    STATE["banner"] = {"kind": "info", "text": "Emergency closed · okay now"}
    call["report"]["notes"].append(f"emergency closed by {by}")
    lines = [x for x in lines + goodbye if x]
    mockup.post(em["stage"], em["symptoms"], said=said, replies=lines, alert_id=em["id"], resolved=True)
    return _end(lines, outcome="emergency_closed")


def _raise(stage, symptoms, said=None, how="said"):
    """Add symptoms and, if `stage` is higher, move up to it: alert people and return what to tell the elder.
    Returns [] when nothing changed."""
    call = _call()
    em = call["emergency"]
    new = [s for s in symptoms if s not in em["symptoms"]]
    em["symptoms"] += new
    if said:
        sign = _sign_of(said)
        if sign not in call["report"]["signs"]:
            call["report"]["signs"].append(sign)
    if stage <= em["stage"]:
        if new:
            mockup.post(em["stage"], em["symptoms"], alert_id=em["id"])
            return [_line("em_noted")]
        return []
    em.update(stage=stage, since=time.time(), responded=False)
    call["report"]["notes"].append(f"emergency stage {stage}")
    _alert_people(stage, said, how)
    if stage == 2:
        _start_no_reply_timer(call["id"], config.EMERGENCY_WAIT_SECONDS)
    if stage == 1:
        has_neighbour = STATE["contacts"].get("neighbour") or (STATE.get("onboarding") or {}).get("neighbours")
        return [_line("em_stage1" if has_neighbour else "em_stage1_family_only")]
    if stage == 2:
        return [_line("em_stage2")]
    return [_line("em_stage3_no_reply" if how == "no_reply" else "em_stage3_urgent"), _line("em_help_coming")]


def _alert_people(stage, said, how):
    name = STATE["elder"]["name"]
    family = STATE["contacts"]["family"]["name"]
    nb = (STATE["contacts"].get("neighbour") or {}).get("name")
    onboard = STATE.get("onboarding") or {}
    names = [family]
    cp = (onboard.get("care_person") or {}).get("name")
    if cp and cp != family:
        names.append(cp)
    names += [n["name"] for n in onboard.get("neighbours", [])] or ([nb] if nb else [])
    who = " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else family
    many = len(names) > 1
    quote = f" said “{said}” during the call" if said else ""
    if stage == 1:
        text = f"🚨 {name}{quote}. {who} {'have' if many else 'has'} been alerted."
        banner = f"Alert sent to {who}"
    elif stage == 2:
        text = f"🚨 URGENT: {name}{quote}. A doctor is needed: Sahachar is calling {who} and the care team."
        banner = "Doctor needed · calling everyone"
    elif how == "no_reply":
        text = (f"🏥 URGENT: no one responded within {int(config.EMERGENCY_WAIT_SECONDS)} seconds. Sahachar has "
                f"informed the doctor (simulated in this prototype). Help is on the way to {name}.")
        banner = "No reply · doctor informed"
    else:
        text = f"🏥 URGENT: {name}{quote}. Sahachar has informed the doctor (simulated in this prototype)."
        banner = "Doctor informed"
    card = onboarding.emergency_card(onboard)  # address, ABHA, medicines, care person, doctor
    _family("alert", text + (f"\n{card}" if card else ""), level="urgent")
    STATE["banner"] = {"kind": "alert", "text": banner}


def _em_say(lines, said):
    """Speak in emergency mode, and show the same turn on the phone mockup."""
    lines = [x for x in lines if x]
    em = _call()["emergency"]
    mockup.post(em["stage"], em["symptoms"], said=said, replies=lines, alert_id=em["id"])
    return _say(lines, "emergency")


def _start_no_reply_timer(call_id, seconds):
    timer = threading.Timer(max(0.0, seconds), _no_reply_check, args=(call_id,))
    timer.daemon = True
    timer.start()


def _no_reply_check(call_id):
    """Stage 2 has waited EMERGENCY_WAIT_SECONDS. If nobody responded, move to stage 3. What to tell the elder
    is said on the next turn (the call is turn by turn, and a quiet turn comes every few seconds)."""
    with LOCK:
        call = _call()
        alert_id = call and call.get("emergency") and call["emergency"]["id"]
    family = mockup.status(alert_id)  # outside the lock: it is a network call
    with LOCK:
        call = _call()
        if not call or call["id"] != call_id or not call["active"]:
            return
        em = call.get("emergency")
        if not em or em["stage"] != 2 or em.get("closed"):
            return
        if family["responded"] or family["resolved"]:
            em["responded"] = True
            if not family["resolved"]:  # if resolved, the family watcher closes the call instead
                em["pending"].append(_line("em_someone_replied"))
                _family("info", "✅ Someone responded to the alert. Sahachar told the elder help is coming.")
        else:
            em["pending"] += _raise(3, [], how="no_reply")
            mockup.post(3, em["symptoms"], alert_id=em["id"])
        _save()


def _watch_family(call_id, alert_id):
    """While the emergency is open on this call, check every few seconds whether family tapped
    "Is she safe? → Yes" on the mockup. If so, the next turn closes the emergency."""
    if not config.MOCKUP_WEBHOOK_URL:
        return

    def watch():
        while True:
            time.sleep(FAMILY_CHECK_SECONDS)
            with LOCK:
                call = _call()
                em = call and call.get("emergency")
                if not call or call["id"] != call_id or not call["active"] or not em or em.get("closed"):
                    return
            if mockup.status(alert_id)["resolved"]:
                with LOCK:
                    call = _call()
                    if call and call["id"] == call_id and call["active"] and not call["emergency"].get("closed"):
                        call["emergency"]["family_closed"] = True
                return

    threading.Thread(target=watch, daemon=True).start()


def _call_back_later():
    """The call dropped (or went quiet) during an open emergency: remember it and call back once, in a few seconds."""
    call = _call()
    em = call["emergency"]
    STATE["emergency_callback"] = {"id": em["id"], "stage": em["stage"], "symptoms": em["symptoms"],
                                   "since": em["since"], "responded": em["responded"], "channel": call["channel"],
                                   "at": time.time()}
    name = STATE["elder"]["name"]
    _family("info", f"📴 The call with {name} dropped during the emergency. Sahachar is calling back.")
    mockup.post(em["stage"], em["symptoms"], note="📴 Call kat gayi · Sahachar dobara call kar raha hai",
                alert_id=em["id"])
    timer = threading.Timer(CALL_BACK_DELAY_SECONDS, _call_back_now,
                            args=(STATE["elder_id"], call["channel"], em["id"]))
    timer.daemon = True
    timer.start()


def _call_back_now(elder_id, channel, alert_id):
    """Place the call back, unless family has meanwhile confirmed on the mockup that she is safe."""
    if mockup.status(alert_id)["resolved"]:
        with LOCK:
            result = db.get().elders.update_one({"_id": elder_id, "emergency_callback.id": alert_id},
                                                {"$set": {"emergency_callback": None}})
            if result.modified_count:
                db.get().messages.insert_one({
                    "created_at": _now(), "date": clock.today().isoformat(), "kind": "info", "level": "info",
                    "elder_id": elder_id,
                    "text": "✅ Family confirmed they are safe, so Sahachar did not call back. The emergency is closed.",
                })
        return
    if CALL_BACK:
        CALL_BACK(elder_id, channel)


def _dropped_again():
    """The call back dropped too (or went quiet): urgent alert, and no more calls."""
    em = _call()["emergency"]
    STATE["emergency_callback"] = None
    name = STATE["elder"]["name"]
    _family("alert", f"📵 URGENT: call dropped during emergency. The call back to {name} dropped too. Please reach "
                     f"{name} now.", level="urgent")
    mockup.post(max(em["stage"], 1), em["symptoms"], alert_id=em["id"],
                note="📵 Call phir se kat gayi · sabko URGENT alert bheja")


def _resume_after_drop(dropped):
    """The elder answered Sahachar's call back: carry on in emergency mode, at the same stage. This is the only
    call back: if this call drops too, an urgent alert goes out instead of another call."""
    call = _call()
    STATE["emergency_callback"] = None
    call["emergency"] = {"id": dropped.get("id") or uuid.uuid4().hex[:12], "stage": dropped["stage"],
                         "symptoms": list(dropped["symptoms"]), "since": dropped["since"],
                         "responded": dropped["responded"], "pending": [], "called_back": True, "closed": False}
    lines = [_line("em_called_back")]
    if dropped["stage"] == 2 and not dropped["responded"]:
        waited = time.time() - dropped["since"]
        _start_no_reply_timer(call["id"], config.EMERGENCY_WAIT_SECONDS - waited)
    lines.append(_line("em_help_coming") if dropped["stage"] >= 3 else _line("em_anything_else"))
    _watch_family(call["id"], call["emergency"]["id"])
    return _em_say(lines, None)


def _call_back_unanswered(elder_id, dropped):
    """Sahachar's call back after a dropped emergency call was not answered: urgent alert to everyone."""
    name = STATE["elder"]["name"]
    STATE["emergency_callback"] = None
    db.get().calls.insert_one({
        "_id": f"{elder_id}-{uuid.uuid4().hex[:8]}", "elder_id": elder_id, "date": clock.today().isoformat(),
        "day": STATE["day"], "started_at": _now(), "channel": dropped.get("channel", "simulated"),
        "kind": "emergency_callback", "active": False, "answered": False, "outcome": "no_answer", "medicine": None,
        "mood": None, "lonely": False, "signs": [], "keypad_used": False, "orders": [], "notes": [], "transcript": [],
    })
    _family("alert", f"📵 URGENT: call dropped during emergency. {name} did not answer when Sahachar called back. "
                     f"Please reach {name} now. The doctor has been informed (simulated in this prototype).",
            level="urgent")
    mockup.post(3, dropped["symptoms"], alert_id=dropped.get("id"),
                note="📵 Call drop during emergency · dobara call ka jawab nahi mila · URGENT alert")
    _save()
    n = STATE["no_answer_count"]
    STATE.clear()
    return n


def _call_back_never_connected(dropped):
    """A call back left pending (e.g. the server restarted while it rang): alert now, and don't let it take over
    this later call."""
    STATE["emergency_callback"] = None
    name = STATE["elder"]["name"]
    _family("alert", f"📵 URGENT: call dropped during emergency earlier, and Sahachar's call back to {name} never "
                     f"connected. Please check on {name}.", level="urgent")


def _resume():
    call = _call()
    question, step, lang = call["resume"] or (_line("anything_else"), "open", _lang())
    call["resume"] = None
    return _say([_line("resume"), question], step, lang=lang)


def _take_dose():
    med = STATE["medicine"]
    if not med:
        return
    today = clock.today().isoformat()
    if med.get("last_taken_on") != today:
        med["tablets_left"] = max(0, med["tablets_left"] - med["dose_per_day"])
        med["last_taken_on"] = today
    _call()["report"]["medicine"] = "taken"


def _save_memory(reading, text):
    note = {
        "day": STATE["day"],
        "en": reading.get("health_note_en") or text[:120],
        "hi": reading.get("health_note_hi"),
        "mr": reading.get("health_note_mr"),
    }
    STATE["memory"].append(note)
    _call()["report"]["health"] = note["en"]
    if rules.mild_health(text):
        _call()["report"]["notes"].append(f"said: {text[:80]}")


def _items_spoken(items, lang):
    parts = []
    for item in items:
        name = catalog.ITEMS[item["key"]][lang if lang in ("hi", "mr") else "hi"]
        if item["qty"] > 1:
            pack = "पैकेट" if lang == "hi" else "पाकिटं"
            parts.append(f"{name} {texts.number_word(item['qty'], lang)} {pack}")
        else:
            parts.append(name)
    return (" और " if lang == "hi" else " आणि ").join(parts)


def _total(items):
    return sum(catalog.ITEMS[i["key"]]["price"] * i["qty"] for i in items)


def _unit(item):
    if item["key"] == "medicine" and STATE["medicine"]:
        return f"{STATE['medicine']['name']} (strip of 30)"
    return catalog.ITEMS[item["key"]]["unit"]


def _order_summary_en(order):
    return ", ".join(f"{i['qty']} × {_unit(i)}" for i in order["items"]) + f", ₹{order['total']}"


def _place_order(items):
    """Our code, not the model, places the order, and only after a confirmed yes."""
    total = _total(items)
    needs_approval = total > catalog.APPROVAL_LIMIT
    order = {
        "_id": f"{STATE['elder_id']}-{uuid.uuid4().hex[:6]}", "date": clock.today().isoformat(), "created_at": _now(),
        "items": items, "total": total, "shop": "Sharma Medical & Kirana", "payment": "cash on delivery",
        "status": "pending_approval" if needs_approval else "placed", "dirty": True,
    }
    STATE["orders"].append(order)
    for item in items:
        if item["key"] != "medicine":
            STATE["last_order"][item["key"]] = item["qty"]
    if any(i["key"] == "medicine" for i in items) and not needs_approval:
        STATE["medicine"]["refill_pending"] = True
    _call()["report"]["orders"].append(order["_id"])
    if needs_approval:
        _family("approval", f"🛒 {STATE['elder']['name']} wants to order {_order_summary_en(order)}. "
                            f"This is above ₹{catalog.APPROVAL_LIMIT}. Approve?", order_id=order["_id"])
    else:
        _family("info", f"🛒 Ordered from {order['shop']}: {_order_summary_en(order)}, {order['payment']}.")
    return order


def _end(lines, outcome="completed", summary=True):
    _call()["report"]["outcome"] = outcome
    turn = _say(lines, "ended", end=True)
    _finish_call(summary)
    return turn


def _finish_call(summary=True):
    call = _call()
    call["active"] = False
    call["ended_at"] = call.get("ended_at") or _now()
    report = call["report"]
    report["mood"] = 2 if (report["signs"] or report["lonely"]) else (3 if report["notes"] else 4)
    if summary:
        _post_summary()


def _post_summary():
    report = _call()["report"]
    med = STATE["medicine"] or {"tablets_left": 0}
    medicine = {
        "taken": f"Taken ✅ ({med['tablets_left']} tablets left)",
        "missed": "Missed ❌ (reminded to take it now)",
        "not confirmed": "Not confirmed ⚠️",
        None: "Not asked",
    }[report["medicine"]]
    if not STATE["medicine"]:
        medicine = "No daily medicine set up yet"
    elif med.get("refill_pending") or _has_open_order("medicine"):
        medicine += ", refill ordered"
    orders = [o for o in STATE["orders"] if o["_id"] in report["orders"]]
    order_text = "; ".join(
        _order_summary_en(o) + (" (needs your approval)" if o["status"] == "pending_approval" else "") for o in orders
    ) or "None"
    mood = ["", "very low", "low", "okay", "good", "very good"][report["mood"]]
    lines = [
        f"📋 Daily summary for {STATE['elder']['name']} · Day {STATE['day']}",
        f"💊 Medicine: {medicine}",
        f"🩺 Health: {', '.join(report['signs']) or report['health'] or 'No new complaints'}",
        f"🙂 Mood: {mood}" + (" · felt lonely" if report["lonely"] else ""),
        f"🛒 Orders: {order_text}",
    ]
    if report["notes"]:
        lines.append("📝 " + "; ".join(report["notes"]))
    _family("summary", "\n".join(lines))
    _log("system", "Call ended · summary saved for the family and the care team")
