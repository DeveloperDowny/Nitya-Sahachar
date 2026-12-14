"""Emergency mode: the same three stages as the phone mockup. Sahachar acts, stays on the line, never asks yes/no."""

import time

from app import config, db, engine, mockup, rules


def say(text=None, **kw):
    return engine.handle(text=text, **kw)


def urgent_messages(elder_id="kaushalya"):
    return [m["text"] for m in db.get().messages.find({"elder_id": elder_id, "level": "urgent"})]


def test_stages_from_what_she_says():
    assert rules.alert("मुझे चक्कर आ रही है, मैं ठीक से खड़ी भी नहीं हो पा रही।") == (
        1, ["Chakkar aa raha hai", "Khadi nahi ho pa rahi"])
    assert rules.alert("मुझे मदद की जरूरत है") == (1, [])
    assert rules.alert("मला चक्कर येतंय")[0] == 1
    assert rules.alert("सीने में भी दर्द हो रहा है, सांस फूल रही है, पसीना भी आ रहा है।") == (
        2, ["Seene mein dard", "Saans phool rahi hai", "Paseena aa raha hai"])
    assert rules.alert("बहुत ज़्यादा दुख रहा है, जल्दी मदद भेजो")[0] == 3
    assert rules.alert("bohot jyada dukh rha hai jldi madad bhejo")[0] == 3
    assert rules.alert("खूप जास्त दुखतंय, लवकर मदत पाठवा")[0] == 3
    for calm in ("हाँ, दवाई ले ली", "बहुत ज्यादा अच्छा लग रहा है", "घुटने में थोड़ा दर्द है", "मुझे helpline चाहिए", ""):
        assert rules.alert(calm) is None, calm


def test_the_screenshot_call_now_goes_like_the_mockup():
    engine.start_call("kaushalya", kind="inbound")
    t = say("मुझे चक्कर आ रही है, मैं ठीक से खड़ी भी नहीं हो पा रही।")
    assert t["step"] == "emergency" and not t["end"]
    assert "आराम से बैठ जाइए" in t["text"] and "और कुछ हो रहा है आपको?" in t["text"]
    assert "112" not in t["text"] and "हाँ या ना" not in t["text"]

    t = say("सीने में भी दर्द हो रहा है, सांस फूल रही है, पसीना भी आ रहा है।")
    assert "डॉक्टर की ज़रूरत है" in t["text"] and "हिलिए मत" in t["text"] and "हाँ या ना" not in t["text"]
    assert engine.STATE["call"]["emergency"]["stage"] == 2

    t = say("नहीं")
    assert "मैं फ़ोन पर आपके साथ हूँ" in t["text"] and not t["end"]
    t = say(silence=True)
    assert "मैं यहीं हूँ" in t["text"] and not t["end"]
    assert len(urgent_messages()) >= 2


def test_a_stage_never_goes_down():
    engine.start_call("kaushalya", kind="inbound")
    say("सीने में दर्द हो रहा है")
    t = say("मदद करो")
    assert engine.STATE["call"]["emergency"]["stage"] == 2 and "डॉक्टर की ज़रूरत" not in t["text"]


def test_very_bad_pain_goes_straight_to_stage_3():
    engine.start_call("kaushalya", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    t = say("बहुत ज़्यादा दुख रहा है, जल्दी मदद भेजो")
    assert engine.STATE["call"]["emergency"]["stage"] == 3
    assert "मैंने डॉक्टर को बता दिया है" in t["text"] and "दरवाज़ा खुला रखिए" in t["text"]
    assert "और कुछ हो रहा है" not in t["text"]


def test_no_reply_in_time_means_stage_3(monkeypatch):
    monkeypatch.setattr(mockup, "status", lambda alert_id=None: {"responded": False, "resolved": False})
    engine.start_call("kaushalya", kind="inbound")
    say("सीने में दर्द हो रहा है")
    engine._no_reply_check(engine.STATE["call"]["id"])  # what the 20-second timer runs
    assert engine.STATE["call"]["emergency"]["stage"] == 3
    t = say(silence=True)  # said on the next turn
    assert t["text"].startswith("किसी ने जवाब नहीं दिया। मैंने डॉक्टर को बता दिया है।")
    assert "दरवाज़ा" in t["text"]


def test_someone_responded_so_no_stage_3(monkeypatch):
    monkeypatch.setattr(mockup, "status", lambda alert_id=None: {"responded": True, "resolved": False})
    engine.start_call("kaushalya", kind="inbound")
    say("सीने में दर्द हो रहा है")
    engine._no_reply_check(engine.STATE["call"]["id"])
    assert engine.STATE["call"]["emergency"]["stage"] == 2
    assert "खबर पहुँच गई है" in say("नहीं")["text"]


def test_the_timer_uses_the_setting(monkeypatch):
    started = []
    monkeypatch.setattr(engine, "_start_no_reply_timer", lambda call_id, seconds: started.append(seconds))
    engine.start_call("kaushalya", kind="inbound")
    say("सीने में दर्द हो रहा है")
    assert started == [config.EMERGENCY_WAIT_SECONDS] == [20]


def test_hang_up_during_emergency_calls_back(monkeypatch):
    called = []
    monkeypatch.setattr(engine, "CALL_BACK", lambda elder_id, channel: called.append((elder_id, channel)))
    monkeypatch.setattr(engine, "CALL_BACK_DELAY_SECONDS", 0)
    engine.start_call("kaushalya", channel="browser", kind="inbound")
    say("सीने में दर्द हो रहा है")
    assert engine.hangup() is True
    for _ in range(50):
        if called:
            break
        time.sleep(0.02)
    assert called == [("kaushalya", "browser")]
    assert db.get().elders.find_one({"_id": "kaushalya"})["emergency_callback"]["stage"] == 2

    # She answers the call back: still in the emergency, at the same stage.
    t = engine.start_call("kaushalya", channel="browser", kind="morning")
    assert t["step"] == "emergency" and "कॉल कट गई थी" in t["text"]
    assert engine.STATE["call"]["kind"] == "emergency_callback"
    assert engine.STATE["call"]["emergency"]["stage"] == 2
    assert db.get().elders.find_one({"_id": "kaushalya"})["emergency_callback"] is None


def test_unanswered_call_back_is_urgent():
    engine.start_call("kaushalya", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    engine.hangup()
    engine.no_answer("kaushalya")
    assert any("call dropped during emergency" in m for m in urgent_messages())
    assert db.get().elders.find_one({"_id": "kaushalya"})["emergency_callback"] is None


def test_a_normal_hang_up_does_not_call_back():
    engine.start_call("kaushalya")
    assert engine.hangup() is False
    assert not db.get().elders.find_one({"_id": "kaushalya"}).get("emergency_callback")


def test_long_silence_in_an_emergency_hangs_up_and_calls_back():
    engine.start_call("kaushalya", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    for _ in range(engine.EMERGENCY_SILENCES - 1):
        assert not say(silence=True)["end"]
    t = say(silence=True)
    assert t["end"] and "दोबारा कॉल करता हूँ" in t["text"]
    assert db.get().elders.find_one({"_id": "kaushalya"})["emergency_callback"]["stage"] == 1


# ---------- closing an emergency, and no call-back loops ----------

def calls_back(monkeypatch):
    called = []
    monkeypatch.setattr(engine, "CALL_BACK", lambda elder_id, channel: called.append((elder_id, channel)))
    monkeypatch.setattr(engine, "CALL_BACK_DELAY_SECONDS", 0)
    return called


def wait_for(cond):
    for _ in range(50):
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def pending_call_back():
    return db.get().elders.find_one({"_id": "kaushalya"}).get("emergency_callback")


def test_okay_phrases():
    for okay in ("मैं ठीक हूँ", "हाँ ठीक हूँ, अब आराम है", "नहीं, सब ठीक है", "अब बेहतर है", "मी बरी आहे", "theek hoon"):
        assert rules.feels_okay(okay), okay
    for not_okay in ("ठीक नहीं लग रहा", "ठीक है", "हाँ", "मी बरी नाही", ""):
        assert not rules.feels_okay(not_okay), not_okay


def test_help_with_a_task_is_not_an_alert():
    assert rules.alert("मुझे दवाई मँगवाने में मदद चाहिए") is None
    assert rules.alert("टीवी चलाने में मदद करो") is None
    assert rules.alert("मदद चाहिए") == (1, [])
    assert rules.alert("मदद करो, बचाओ") == (1, [])
    assert rules.alert("मुझे उठने में मदद चाहिए")[0] == 1  # help with the body still is


def test_the_loop_after_call_kat_gayi_is_gone(monkeypatch):
    """The reported bug: she says she is fine on the call back and hangs up. No more call backs."""
    called = calls_back(monkeypatch)
    engine.start_call("kaushalya", channel="browser", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    assert engine.hangup() is True
    assert wait_for(lambda: len(called) == 1)
    t = engine.start_call("kaushalya", channel="browser")
    assert "कॉल कट गई थी" in t["text"]
    t = say("मैं ठीक हूँ")
    assert t["end"] and "अच्छा लगा सुनकर" in t["text"] and "बता देता हूँ कि आप ठीक हैं" in t["text"]
    assert engine.hangup() is False  # the call is already over
    time.sleep(0.1)
    assert len(called) == 1 and not pending_call_back()
    texts_ = [m["text"] for m in db.get().messages.find({"elder_id": "kaushalya"})]
    assert any("says they are okay now" in m for m in texts_)


def test_okay_at_stage_3_keeps_the_doctor_informed():
    engine.start_call("kaushalya", kind="inbound")
    say("बहुत ज़्यादा दुख रहा है, जल्दी मदद भेजो")
    t = say("अब ठीक हूँ")
    assert t["end"] and "डॉक्टर को खबर दी जा चुकी है" in t["text"]
    texts_ = [m["text"] for m in db.get().messages.find({"elder_id": "kaushalya"})]
    assert any("stays informed" in m for m in texts_)


def test_only_one_call_back(monkeypatch):
    called = calls_back(monkeypatch)
    engine.start_call("kaushalya", channel="browser", kind="inbound")
    say("सीने में दर्द हो रहा है")
    engine.hangup()
    assert wait_for(lambda: len(called) == 1)
    engine.start_call("kaushalya", channel="browser")
    assert engine.hangup() is False  # dropped again: urgent alert, no second call back
    time.sleep(0.1)
    assert len(called) == 1 and not pending_call_back()
    assert any("call dropped during emergency" in m and "dropped too" in m for m in urgent_messages())


def test_silence_on_the_call_back_alerts_instead_of_calling_again(monkeypatch):
    called = calls_back(monkeypatch)
    engine.start_call("kaushalya", channel="browser", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    engine.hangup()
    assert wait_for(lambda: len(called) == 1)
    engine.start_call("kaushalya", channel="browser")
    for _ in range(engine.EMERGENCY_SILENCES):
        t = say(silence=True)
    assert t["end"] and "दोबारा कॉल" not in t["text"]
    time.sleep(0.1)
    assert len(called) == 1 and not pending_call_back()
    assert any("call dropped during emergency" in m for m in urgent_messages())


def test_family_says_she_is_safe_closes_the_call(monkeypatch):
    monkeypatch.setattr(config, "MOCKUP_WEBHOOK_URL", "https://mockup.test/api/alert")
    monkeypatch.setattr(mockup, "_post", lambda url, payload: None)
    monkeypatch.setattr(engine, "FAMILY_CHECK_SECONDS", 0.01)
    safe = {"resolved": False}
    monkeypatch.setattr(mockup, "status", lambda alert_id=None: {"responded": safe["resolved"], **safe})
    engine.start_call("kaushalya", kind="inbound")
    say("सीने में दर्द हो रहा है")
    safe["resolved"] = True
    assert wait_for(lambda: engine.STATE["call"]["emergency"].get("family_closed"))
    t = say(silence=True)
    assert t["end"] and "आप सुरक्षित हैं" in t["text"]
    assert engine.hangup() is False and not pending_call_back()


def test_no_call_back_when_family_already_said_safe(monkeypatch):
    called = calls_back(monkeypatch)
    monkeypatch.setattr(mockup, "status", lambda alert_id=None: {"responded": True, "resolved": True})
    engine.start_call("kaushalya", channel="browser", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    engine.hangup()
    assert wait_for(lambda: not pending_call_back())
    assert called == []


def test_an_old_call_back_never_takes_over_a_later_call():
    engine.start_call("kaushalya", kind="inbound")
    say("मुझे चक्कर आ रहा है")
    engine.hangup()
    db.get().elders.update_one({"_id": "kaushalya"}, {"$set": {"emergency_callback.at": time.time() - 3600}})
    t = engine.start_call("kaushalya")
    assert t["step"] != "emergency" and engine.STATE["call"]["kind"] == "morning"
    assert any("never connected" in m for m in urgent_messages())
    assert not pending_call_back()
