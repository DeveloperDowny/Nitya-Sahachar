"""The call flow end to end, using the rule-based understanding (no keys needed)."""

from app import db, engine, simulate


def say(text=None, **kw):
    return engine.handle(text=text, **kw)


def latest_messages(elder_id, n=10):
    return list(db.get().messages.find({"elder_id": elder_id}).sort("created_at", -1).limit(n))


def test_full_morning_call_is_saved():
    t = engine.start_call("kaushalya")
    assert t["step"] == "med" and "कौशल्या जी" in t["text"]
    t = say("हाँ ले ली")
    assert t["step"] == "med_readback"
    t = say("हाँ")
    assert t["step"] == "memory" and "घुटने" in t["text"]
    t = say("थोड़ा ठीक है")
    assert t["step"] == "refill" and "तीन" in t["text"]
    t = say("हाँ")
    assert t["step"] == "open"
    t = say("दूध और ब्रेड खत्म हो गए")
    assert t["step"] == "order_confirm" and "₹112" in t["text"] and "दो पैकेट" in t["text"]
    say("हाँ")
    t = say("बस")
    assert t["end"] is True

    elder = db.get().elders.find_one({"_id": "kaushalya"})
    assert elder["medicine"]["tablets_left"] == 3
    call = db.get().calls.find_one({"_id": engine.STATE["call"]["id"]})
    assert call["medicine"] == "taken" and call["outcome"] == "completed" and len(call["transcript"]) > 5
    assert db.get().orders.count_documents({"elder_id": "kaushalya", "status": "placed"}) == 2
    assert any(m["kind"] == "summary" for m in latest_messages("kaushalya", 3))


def test_emergency_alerts_family_and_stays_on_the_line():
    engine.start_call("kaushalya")
    t = say("मला चक्कर येतंय")
    assert t["step"] == "emergency" and "112" not in t["text"]
    assert any(m["level"] == "urgent" for m in latest_messages("kaushalya", 3))
    t = say("नाही")
    assert t["step"] == "emergency" and not t["end"]


def test_keypad_after_two_unclear_answers():
    engine.start_call("kaushalya")
    say("ब्लब्ल")
    t = say("क्ष")
    assert t["keypad"] is True
    t = engine.handle(digit="1")
    assert t["step"] == "med_readback"


def test_rename_and_language_switch_persist():
    engine.start_call("kaushalya")
    say("नहीं ली")
    t = say("ठीक है")  # a missed dose leaves 4 tablets: the refill question comes first
    assert t["step"] == "refill"
    say("नहीं")
    t = say("क्या मैं तुम्हें राजू बुलाऊँ?")
    assert t["step"] == "rename_confirm"
    say("हाँ")
    t = say("मराठीत बोल")
    assert t["step"] == "lang_confirm" and t["lang"] == "mr"
    say("हो")
    elder = db.get().elders.find_one({"_id": "kaushalya"})
    assert elder["agent_name"] == "राजू" and elder["language"] == "mr"


def test_family_name_is_rejected():
    engine.start_call("kaushalya")
    say("नहीं ली")
    say("ठीक है")
    say("नहीं")  # no refill today
    t = say("क्या मैं तुम्हें अमित बुलाऊँ?")
    assert t["step"] == "rename_name"


def test_two_unanswered_calls_alert_family():
    engine.no_answer("vasant")
    engine.no_answer("vasant")
    assert any(m["level"] == "urgent" for m in latest_messages("vasant", 2))


def test_silence_repeats_then_keypad_then_ends():
    first = engine.start_call("kaushalya")
    repeat = engine.handle(silence=True)  # the question again, same words and pace: the same recording, no new TTS
    assert repeat["parts"] == first["parts"][-1:] and repeat["pace"] == first["pace"]
    assert engine.handle(silence=True)["keypad"] is True
    assert engine.handle(silence=True)["end"] is True


def test_simulated_morning_calls_cover_every_elder():
    results = simulate.run_morning_calls()
    assert len(results) == 8
    assert not engine.call_active()
