"""Nitya Sahachar: the API, the Twilio webhooks, and the family/admin dashboard.

/api/login, /api/me, /api/logout          sign in with email + password
/api/elders, /api/elders/{id}             what the family sees: history, Day 1 vs 30 vs 90, signs to watch
/api/admin/*                              admin only: run the morning calls, call one elder, simulate no answer
                                          (from the dashboard, or from /docs after POST /api/login as the admin)
/api/worklist                             the care coordinator's (admin's) list: who needs a person today
/api/elders/{id}/follow-up                mark that a person followed up with this elder today
/twilio/*                                 webhooks for real phone calls
/                                         the built React dashboard
"""

import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import (accounts, auth, onboarding, browser_phone, care, config, db, engine, insights, llm, seed, simulate, speech,
                 telephony, voice_forms, worklist)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("sahachar")

@asynccontextmanager
async def lifespan(_app):
    try:
        if seed.ensure_seeded():
            log.info("Database was empty: seeded 4 elders with 89 days of history")
    except Exception as err:  # the database may not be up yet; requests will retry
        log.warning("Could not reach MongoDB at startup: %s", err)
    log.info("Services: %s", {k: v for k, v in config.status().items() if k != "twilio_parts"})
    yield


app = FastAPI(title="Nitya Sahachar", lifespan=lifespan)


def _call_back(elder_id, channel):
    """Sahachar calls back after a call dropped during an emergency: a real call on the phone line, otherwise the
    elder's phone screen rings. If the call back can't even be placed, it counts as not answered."""
    try:
        if channel == "phone" and telephony.configured():
            telephony.place_call(elder_id)  # Twilio reports no-answer to /twilio/status
        else:
            browser_phone.ring(elder_id)
            # A ring nobody answers is noticed even if no phone screen is open to check it.
            timer = threading.Timer(browser_phone.RING_SECONDS + 1, browser_phone.is_ringing, args=(elder_id,))
            timer.daemon = True
            timer.start()
    except Exception as err:
        log.warning("Could not call %s back: %s", elder_id, err)
        try:
            engine.no_answer(elder_id)
        except engine.CallBusy:
            pass


engine.CALL_BACK = _call_back


def _seeded():
    """Recreate the test data if someone emptied the database (delete the data, refresh the page)."""
    try:
        seed.ensure_seeded()
    except Exception as err:
        raise HTTPException(503, f"The database is not reachable: {err}") from err


# ---------- login ----------

class LoginBody(BaseModel):
    email: str
    password: str


@app.post("/api/login")
def login(body: LoginBody, response: Response):
    _seeded()
    token = auth.login(body.email, body.password)
    if not token:
        raise HTTPException(401, "That email and password don't match")
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", max_age=auth.SESSION_DAYS * 86400)
    return {"ok": True}


@app.post("/api/signup")
def signup(body: accounts.SignupIn, response: Response):
    """Step 1 of registration: a helper's account (name, email, password). Logs them in straight away.
    Anyone who already invited this email as a helper is connected automatically."""
    _seeded()
    try:
        accounts.sign_up(body)
    except accounts.SignupError as err:
        raise HTTPException(400, str(err)) from err
    token = auth.login(body.email, body.password)
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", max_age=auth.SESSION_DAYS * 86400)
    return {"ok": True}


@app.get("/api/relations")
def relations():
    return care.RELATIONS


@app.post("/api/voice/describe")
def voice_describe(audio: list[UploadFile] = File(default=[]), text: Optional[str] = Form(None),
                   user=Depends(auth.current_user)):
    """Speak (or type) a description of the elder; get back what was heard and the form fields found in it.
    A long description arrives as several short clips (the speech service takes ~30 s each, we allow ~1 min)."""
    transcript = (text or "").strip()
    if audio:
        if not speech.available():
            raise HTTPException(503, "Voice input needs SARVAM_API_KEY. You can type the description instead")
        heard = []
        try:
            for clip in audio[:3]:
                said, _ = speech.speech_to_text(clip.file.read(), clip.filename or "voice.webm",
                                                clip.content_type or "audio/webm")
                if said:
                    heard.append(said)
        except speech.SpeechError as err:
            raise HTTPException(502, f"Couldn't hear that clearly: {err}") from err
        transcript = " ".join(heard).strip()
    fields, source = voice_forms.extract(transcript)
    return {"transcript": transcript, "fields": fields, "source": source}


@app.post("/api/logout")
def logout(response: Response, user=Depends(auth.current_user)):
    db.get().sessions.delete_many({"user_id": user["_id"]})
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(auth.current_user)):
    me_ = {"email": user["email"], "name": user["name"], "role": user["role"], "elder_ids": care.elder_ids_of(user)}
    if user["role"] == "admin":  # the admin is the programme's care coordinator
        me_ |= {"org": config.ORG_NAME, "role_label": seed.ADMIN_LABEL}
    return me_


@app.get("/api/demo-logins")
def demo_logins():
    """A handful of test accounts, shown by name on the login screen. Everyone else is seen through the admin account."""
    names = {e["family"]["email"]: e["family"]["name"] for e in seed.ELDERS}
    names |= {h["email"]: h["name"] for h in seed.EXTRA_HELPERS}
    names |= {seed.elder_email(e["_id"]): f"{e['name']} (elder)" for e in seed.ELDERS}
    return [{"email": seed.ADMIN_EMAIL, "password": seed.ADMIN_PASSWORD, "who": seed.ADMIN_LABEL}] + [
        {"email": email, "password": seed.DEMO_PASSWORD, "who": names[email]} for email in seed.SHOWN_LOGINS]


# ---------- what the family sees ----------

def _elder_or_404(elder_id, user):
    if not auth.can_see(user, elder_id):
        raise HTTPException(403, "You can't see this person's details")
    elder = db.get().elders.find_one({"_id": elder_id})
    if not elder:
        raise HTTPException(404, "No such elder")
    return elder


@app.get("/api/elders")
def list_elders(user=Depends(auth.current_user)):
    query = {} if user["role"] == "admin" else {"_id": {"$in": care.elder_ids_of(user)}}
    result = []
    for elder in db.get().elders.find(query).sort("enrolled_on", -1):  # newest first: the journey from day 1
        rows = insights.daily_rows(elder["_id"])
        signs = insights.signs(rows, elder)
        last = rows[-1] if rows else None
        day = insights.day_number(elder)
        result.append({
            **db.clean(elder),
            "day": day,
            "stage": insights.stage(elder, day, sum(r["answered"] for r in rows)),
            "last_call": last,
            "latest_week": insights.summarise(rows[-7:]),
            "top_sign": signs[0] if signs else None,
        })
    return result


@app.post("/api/elders")
def add_elder(body: accounts.ElderIn, user=Depends(auth.current_user)):
    """Step 2 of registration: someone to care for. Only name, relation and language are required."""
    try:
        return {"id": accounts.add_elder(user, body)}
    except accounts.SignupError as err:
        raise HTTPException(400, str(err)) from err


@app.post("/api/onboard")
def onboard_elder(body: onboarding.OnboardIn, user=Depends(auth.current_user)):
    """Full onboarding at discharge: patient, medicines, care people, neighbours, doctor, hospital. See onboarding.py."""
    try:
        return {"id": onboarding.onboard(user, body)}
    except accounts.SignupError as err:
        raise HTTPException(400, str(err)) from err


@app.patch("/api/elders/{elder_id}")
def update_elder(elder_id: str, body: accounts.ElderUpdate, user=Depends(auth.current_user)):
    """Step 3: details, added when they're needed (neighbour, medicine, phone...)."""
    _elder_or_404(elder_id, user)
    accounts.update_elder(elder_id, body)
    return {"ok": True}


class HelperIn(BaseModel):
    name: str
    email: str
    relation: str


@app.post("/api/elders/{elder_id}/helpers")
def add_helper(elder_id: str, body: HelperIn, user=Depends(auth.current_user)):
    """Add another helper by email. If they have no account yet, they're connected when they sign up."""
    _elder_or_404(elder_id, user)
    if body.relation not in care.RELATIONS or "@" not in body.email or len(body.name.strip()) < 2:
        raise HTTPException(400, "Please give a name, a valid email and how they are related")
    return {"result": care.invite(elder_id, body.email, body.name, body.relation, invited_by=user["name"])}


@app.get("/api/elders/{elder_id}")
def elder_detail(elder_id: str, user=Depends(auth.current_user)):
    elder = _elder_or_404(elder_id, user)
    rows = insights.daily_rows(elder_id)
    today = insights.day_number(elder)
    calls = list(db.get().calls.find({"elder_id": elder_id}, {"transcript": 0}).sort("started_at", -1).limit(20))
    messages = list(db.get().messages.find({"elder_id": elder_id}).sort("created_at", -1).limit(40))
    orders = list(db.get().orders.find({"elder_id": elder_id}).sort("created_at", -1).limit(10))
    return {
        "elder": db.clean(elder),
        "day": today,
        "stage": insights.stage(elder, today, sum(r["answered"] for r in rows)),
        "compare": insights.compare(rows, today),
        "weekly": insights.weekly(rows),
        "daily": rows,
        "signs": insights.signs(rows, elder),
        "calls": [db.clean(c) for c in calls],
        "messages": [db.clean(m) for m in reversed(messages)],
        "orders": [db.clean(o) for o in orders],
        "helpers": [{"name": h["name"], "relation": h["relation"], "role": h["role"], "status": h["status"],
                     "is_you": h.get("user_id") == user["_id"]} for h in care.helpers_of(elder_id)],
        "gaps": accounts.profile_gaps(elder),
    }


@app.get("/api/elders/{elder_id}/calls/{call_id}")
def call_detail(elder_id: str, call_id: str, user=Depends(auth.current_user)):
    _elder_or_404(elder_id, user)
    call = db.get().calls.find_one({"_id": call_id, "elder_id": elder_id})
    if not call:
        raise HTTPException(404, "No such call")
    return db.clean(call)


class FollowUpBody(BaseModel):
    note: str = ""


@app.post("/api/elders/{elder_id}/follow-up")
def follow_up(elder_id: str, body: FollowUpBody, user=Depends(auth.current_user)):
    """Someone called, visited or spoke to the doctor: clears today's worklist entry until something new comes up."""
    elder = _elder_or_404(elder_id, user)
    worklist.follow_up(elder, user, body.note)
    return {"ok": True}


class DecisionBody(BaseModel):
    approve: bool


@app.post("/api/orders/{order_id}/decision")
def decide_order(order_id: str, body: DecisionBody, user=Depends(auth.current_user)):
    database = db.get()
    order = database.orders.find_one({"_id": order_id})
    if not order or order["status"] != "pending_approval":
        raise HTTPException(404, "No order is waiting for approval with that id")
    elder = _elder_or_404(order["elder_id"], user)
    status = "approved" if body.approve else "declined"
    database.orders.update_one({"_id": order_id}, {"$set": {"status": status, "decided_by": user["name"]}})
    database.messages.update_many({"order_id": order_id}, {"$set": {"decided": status}})
    database.elders.update_one({"_id": elder["_id"]}, {"$push": {"announcements": {"order_id": order_id, "approved": body.approve}}})
    if body.approve and any(i["key"] == "medicine" for i in order["items"]):
        database.elders.update_one({"_id": elder["_id"]}, {"$set": {"medicine.refill_pending": True}})
    database.messages.insert_one({
        "elder_id": elder["_id"], "created_at": datetime.now(timezone.utc), "date": order["date"], "kind": "info",
        "level": "info", "text": f"{'✅' if body.approve else '❌'} {user['name']} {status} the order (₹{order['total']}). "
                                 f"{elder['name']} will hear this on the next call.",
    })
    return {"ok": True, "status": status}


# ---------- admin ----------

def _admin(user=Depends(auth.current_user)):
    auth.require_admin(user)
    return user


@app.get("/api/status")
def status():
    s = config.status()
    s["phone_calls_ready"] = telephony.configured()
    s["database"] = _db_ok()
    return s


def _db_ok():
    try:
        db.get().command("ping")
        return True
    except Exception:
        return False


@app.get("/api/live")
def live_call(user=Depends(auth.current_user)):
    call = engine.live()
    if call and not auth.can_see(user, call["elder_id"]):
        return None
    return call


@app.get("/api/worklist")
def todays_worklist(user=Depends(_admin)):
    """Who needs a person today: Act soon first, then Keep an eye on; and who was already followed up."""
    return worklist.build()


@app.post("/api/admin/morning-calls")
def admin_morning_calls(user=Depends(_admin)):
    """The morning-call agent: calls every elder once (simulated, or a real phone call when Twilio is set up)."""
    try:
        return simulate.run_morning_calls()
    except engine.CallBusy as err:
        raise HTTPException(409, str(err)) from err
    except telephony.TelephonyError as err:
        raise HTTPException(400, str(err)) from err


@app.post("/api/admin/elders/{elder_id}/call")
def admin_call_one(elder_id: str, user=Depends(_admin)):
    try:
        return simulate.call_elder(elder_id)
    except engine.CallBusy as err:
        raise HTTPException(409, str(err)) from err
    except telephony.TelephonyError as err:
        raise HTTPException(400, str(err)) from err


@app.post("/api/admin/elders/{elder_id}/ring")
def admin_ring(elder_id: str, user=Depends(_admin)):
    """Ring this elder's phone screen in the app (#phone/<elder_id>), for any elder."""
    _elder_or_404(elder_id, user)
    if engine.call_active():
        raise HTTPException(409, "A call is already in progress")
    browser_phone.ring(elder_id)
    return {"ringing": elder_id}


# ---------- the elder's phone, in a browser (see browser_phone.py) ----------

@app.get("/api/phone/{elder_id}")
def phone_status(elder_id: str, user=Depends(auth.current_user)):
    elder = _elder_or_404(elder_id, user)
    return {
        "elder": {"name": elder["name"], "spoken_name": elder.get("spoken_name"), "language": elder["language"]},
        "caller": elder.get("agent_name") or "Sahachar",
        "ringing": browser_phone.is_ringing(elder_id),
        "in_call": browser_phone.in_call(elder_id),
        "listens": speech.available(),  # without Sarvam, the person types instead of speaking
    }


@app.post("/api/phone/{elder_id}/answer")
def phone_answer(elder_id: str, user=Depends(auth.current_user)):
    _elder_or_404(elder_id, user)
    try:
        return browser_phone.answer(elder_id)
    except engine.CallBusy as err:
        raise HTTPException(409, str(err)) from err


@app.post("/api/phone/{elder_id}/call-sahachar")
def phone_call_sahachar(elder_id: str, user=Depends(auth.current_user)):
    """The elder calls Sahachar from the phone screen, to talk whenever they like."""
    _elder_or_404(elder_id, user)
    try:
        return browser_phone.call_sahachar(elder_id)
    except engine.CallBusy as err:
        raise HTTPException(409, str(err)) from err


@app.post("/api/phone/{elder_id}/decline")
def phone_decline(elder_id: str, user=Depends(auth.current_user)):
    _elder_or_404(elder_id, user)
    try:
        browser_phone.decline(elder_id)
    except engine.CallBusy:
        pass
    return {"ok": True}


@app.post("/api/phone/{elder_id}/turn")
def phone_turn(elder_id: str, audio: Optional[UploadFile] = File(None), text: Optional[str] = Form(None),
               digit: Optional[str] = Form(None), silence: bool = Form(False), user=Depends(auth.current_user)):
    """The elder's answer: a recording, typed text, a keypad digit, or silence. Returns what was heard and the reply."""
    _elder_or_404(elder_id, user)
    if not browser_phone.in_call(elder_id):
        raise HTTPException(409, "This call has ended")
    heard = (text or "").strip()
    if audio is not None:
        try:
            heard, _ = speech.speech_to_text(audio.file.read(), audio.filename or "turn.webm",
                                             audio.content_type or "audio/webm")
        except speech.SpeechError as err:
            log.warning("Could not transcribe the answer: %s", err)
            heard = ""
    if digit:
        reply = browser_phone.turn(digit=digit[0])
    elif silence:
        reply = browser_phone.turn(silence=True)
    else:
        reply = browser_phone.turn(text=heard)
    return {"heard": heard, "reply": reply}


@app.post("/api/phone/{elder_id}/hangup")
def phone_hangup(elder_id: str, user=Depends(auth.current_user)):
    _elder_or_404(elder_id, user)
    if browser_phone.in_call(elder_id):
        browser_phone.hang_up()
    return {"ok": True}


@app.post("/api/admin/elders/{elder_id}/no-answer")
def admin_no_answer(elder_id: str, user=Depends(_admin)):
    try:
        return {"count": engine.no_answer(elder_id)}
    except engine.CallBusy as err:
        raise HTTPException(409, str(err)) from err


# ---------- Twilio webhooks (real phone calls) ----------

def _xml(body):
    return Response(body, media_type="application/xml")


@app.post("/twilio/answer")
def twilio_answer(elder: str = "kaushalya"):
    try:
        turn = engine.start_call(elder, "phone", "morning")
    except (engine.CallBusy, KeyError) as err:
        log.warning("Could not start the phone call: %s", err)
        return _xml(telephony.unavailable_twiml("Sahachar is busy. Please try again later."))
    return _xml(telephony.twiml(turn))


@app.post("/twilio/incoming")
def twilio_incoming(From: Optional[str] = Form(None)):
    """The 24/7 hotline: set this as the Twilio number's "A call comes in" webhook. A registered elder who dials
    in gets the same call flow (warning words, emergency stages, alerts to family and neighbour), started as "inbound"."""
    elders = db.get().elders.find({}, {"_id": 1, "phone": 1, "phone_mode": 1})
    elder_id = telephony.elder_for_caller(elders, From)
    if not elder_id:
        log.warning("Hotline call from an unregistered number")
        return _xml(telephony.unavailable_twiml(
            "This number is not registered with Sahachar. In an emergency, please call 112."))
    try:
        turn = engine.start_call(elder_id, "phone", "inbound")
    except engine.CallBusy:
        return _xml(telephony.unavailable_twiml("Sahachar is on another call. In an emergency, please call 112."))
    return _xml(telephony.twiml(turn))


@app.post("/twilio/turn")
def twilio_turn(silence: int = 0, Digits: Optional[str] = Form(None), RecordingUrl: Optional[str] = Form(None)):
    if silence:
        turn = engine.handle(silence=True)
    elif Digits == "hangup":
        engine.hangup()
        return _xml('<?xml version="1.0" encoding="UTF-8"?><Response/>')
    elif Digits:
        turn = engine.handle(digit=Digits[0])
    elif RecordingUrl:
        text = ""
        try:
            audio = telephony.download_recording(RecordingUrl)
            text, seconds = speech.speech_to_text(audio, "turn.wav", "audio/wav")
            log.info("STT %.2fs: %s", seconds, text)
        except (telephony.TelephonyError, speech.SpeechError) as err:
            log.warning("Could not transcribe the answer: %s", err)
        turn = engine.handle(text=text)
    else:
        turn = engine.handle(silence=True)
    return _xml(telephony.twiml(turn))


@app.post("/twilio/status")
def twilio_status(elder: str = "kaushalya", CallStatus: Optional[str] = Form(None)):
    log.info("Twilio call status for %s: %s", elder, CallStatus)
    if CallStatus in ("no-answer", "busy", "failed", "canceled"):
        try:
            engine.no_answer(elder)
        except engine.CallBusy:
            pass
    elif CallStatus == "completed":
        engine.hangup()
    return {"ok": True}


@app.get("/twilio/audio/{audio_id}.mp3")
def twilio_audio(audio_id: str):
    audio = speech.cached_audio(audio_id)
    if audio is None:
        raise HTTPException(404, "Unknown audio")
    # The id is a fingerprint of the line and the voice, so the file never changes: let browsers keep it.
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})


# ---------- the dashboard (built React app) ----------

if (config.FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    dist = config.FRONTEND_DIST.resolve()
    index = dist / "index.html"
    candidate = (dist / path).resolve()
    if path and candidate.is_file() and dist in candidate.parents:
        return FileResponse(candidate)
    if index.is_file():
        return FileResponse(index)
    return HTMLResponse("<h1>Nitya Sahachar API is running</h1><p>Build the dashboard: <code>npm run build</code> in frontend/.</p>")


log.info("Gemini model: %s", config.GEMINI_MODEL if llm.available() else "not set")
