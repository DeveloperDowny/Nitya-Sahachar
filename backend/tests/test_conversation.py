"""Talking with Sahachar: Gemini gets the elder's profile and the conversation so far, the chat keeps going until the
elder wants to stop, and Sahachar never calls the elder "beta". Gemini is faked here; no keys are used."""

from app import engine, llm


def fake_gemini(monkeypatch, replies):
    """Each turn returns the next reading from `replies`, and records what Gemini was sent."""
    sent = []

    def read_turn(text, step, expects, lang, question, context=None):
        sent.append({"text": text, "question": question, **(context or {})})
        reading = engine._blank_reading(confidence=0.9, **replies[len(sent) - 1])
        return reading, 0.1

    monkeypatch.setattr(llm, "read_turn", read_turn)
    return sent


def test_chat_keeps_going_with_the_whole_conversation(monkeypatch):
    sent = fake_gemini(monkeypatch, [
        {"intent": "chat", "chat_reply": "मैं बढ़िया हूँ, कौशल्या जी। आपका दिन कैसा रहा?"},
        {"intent": "chat", "chat_reply": "वाह, आलू के पराठे! किसकी याद आती है उन्हें बनाते हुए?"},
        {"intent": "health", "chat_reply": "घुटने का दर्द थका देता है। आज थोड़ा आराम कर पाईं?",
         "health_note_en": "knee pain", "health_note_hi": "घुटने में दर्द था"},
        {"intent": "end"},
    ])
    engine.start_call("kaushalya", "browser", "inbound")
    first = engine.handle(text="कैसे हो बेटा?")
    assert first["step"] == "open" and first["text"].startswith("मैं बढ़िया हूँ")
    assert engine.handle(text="आज आलू के पराठे बनाए")["text"].startswith("वाह")
    third = engine.handle(text="घुटने में दर्द है थोड़ा")
    assert third["text"].startswith("घुटने का दर्द") and "और कुछ" not in third["text"]
    assert engine.STATE["memory"][-1]["en"] == "knee pain"  # remembered for tomorrow's call
    assert engine.handle(text="अब रखती हूँ")["end"] is True

    # Gemini saw who it is talking to and everything said before this turn.
    assert sent[0]["elder"]["name"] == "कौशल्या" and sent[0]["elder"]["family"].startswith("अमित")
    assert sent[2]["conversation_so_far"][-2:] == [
        "Elder: आज आलू के पराठे बनाए", "Sahachar: वाह, आलू के पराठे! किसकी याद आती है उन्हें बनाते हुए?"]


def test_sahachar_never_calls_the_elder_beta(monkeypatch):
    fake_gemini(monkeypatch, [
        {"intent": "chat", "chat_reply": "मैं ठीक हूँ बेटा, आप कैसे हो?"},
        {"intent": "chat", "chat_reply": "बेटा, आपका बेटा अमित कब आ रहा है?"},
    ])
    engine.start_call("kaushalya", "browser", "inbound")
    assert engine.handle(text="कैसे हो बेटा?")["text"] == "मैं ठीक हूँ कौशल्या जी, आप कैसे हो?"
    # "your son Amit" is about the son, so it stays; only calling the elder "beta" is changed.
    assert engine.handle(text="अच्छी हूँ")["text"] == "कौशल्या जी, आपका बेटा अमित कब आ रहा है?"


def test_loneliness_gets_company_not_a_helpline_number(monkeypatch):
    fake_gemini(monkeypatch, [
        {"intent": "chat", "lonely": True, "chat_reply": "अकेलापन भारी लगता है, कौशल्या जी। मैं हूँ ना। आज किसकी याद आई?"},
        {"intent": "end"},
    ])
    engine.start_call("kaushalya", "browser", "inbound")
    reply = engine.handle(text="बस अकेले मन नहीं लगता कभी कभी")
    assert reply["step"] == "open" and "14567" not in reply["text"]
    assert engine.STATE["call"]["report"]["lonely"] is True  # the family hears about it in the summary
    assert engine.handle(text="अच्छा, अब रखती हूँ")["end"] is True


def test_talking_instead_of_yes_or_no_never_loops(monkeypatch):
    fake_gemini(monkeypatch, [
        {"intent": "helpline"},
        {"intent": "chat", "chat_reply": "अमित पुणे में है, यह तो अच्छी बात है। वह कब आते हैं मिलने?"},
        {"intent": "chat", "chat_reply": "पहले बताइए, आज क्या बनाया?"},
    ])
    engine.start_call("kaushalya", "browser", "inbound")
    assert engine.handle(text="पेंशन की दिक्कत है")["step"] == "elderline_confirm"
    moved_on = engine.handle(text="अमित पुणे में है")
    assert moved_on["step"] == "open" and moved_on["text"].startswith("अमित पुणे में")  # the offer is dropped

    # In the morning call, a chat during the medicine question is answered, then the question is asked again.
    engine.hangup()
    question = engine.start_call("kaushalya")["parts"][-1]
    asked_again = engine.handle(text="पहले ये बताओ, तुम कैसे हो?")
    assert asked_again["step"] == "med" and asked_again["parts"] == ["पहले बताइए, आज क्या बनाया?", question]
