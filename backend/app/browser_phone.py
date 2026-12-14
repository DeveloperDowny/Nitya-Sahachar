"""The elder's phone, simulated in a browser: the demo stand-in for a real phone line (Twilio).

How a call goes:
1. The dashboard (or the API) rings an elder: `ring(elder_id)`.
2. A phone with the app open at #phone/<elder_id> sees the ring and shows an incoming call.
   Or the elder calls Sahachar from that screen to chat: `call_sahachar(elder_id)`.
3. The person holding it answers. Then, turn by turn: the browser records the answer, Sarvam turns it into
   text, the call flow (engine.py, the same one real phone calls use) decides the reply, and Sarvam speaks it.

The ring lives in memory, which is fine because the app runs as a single server.
"""

from datetime import timedelta

from app import clock, engine, speech

RING_SECONDS = 45  # unanswered for this long counts as a missed call
QUIET_SECONDS = 90  # a browser call with no turn for this long was left open: hang it up

_rings = {}  # elder_id -> when it started ringing
_last_turn = {"at": None}


def ring(elder_id):
    _rings[elder_id] = clock.now()


def is_ringing(elder_id):
    """True while the phone is ringing. A ring nobody answered becomes a missed call."""
    started = _rings.get(elder_id)
    if not started:
        return False
    if clock.now() - started < timedelta(seconds=RING_SECONDS):
        return True
    _rings.pop(elder_id, None)
    try:
        engine.no_answer(elder_id)
    except engine.CallBusy:
        pass
    return False


def in_call(elder_id):
    _hang_up_if_left_open()
    live = engine.live()
    return bool(live and live["elder_id"] == elder_id and live["channel"] == "browser")


def answer(elder_id):
    _rings.pop(elder_id, None)
    return _spoken(engine.start_call(elder_id, "browser", "morning"))


def call_sahachar(elder_id):
    """The elder calls Sahachar to talk, any time: a greeting, then an open chat (no morning check-in)."""
    _rings.pop(elder_id, None)
    return _spoken(engine.start_call(elder_id, "browser", "inbound"))


def decline(elder_id):
    _rings.pop(elder_id, None)
    engine.no_answer(elder_id)


def turn(text=None, digit=None, silence=False):
    """One answer from the elder. Returns (what Sahachar says next, ready to play)."""
    return _spoken(engine.handle(text=text, digit=digit, silence=silence))


def hang_up():
    engine.hangup()


def _spoken(reply):
    """Add Sarvam's voice for the reply, one recording per line (played in order). Lines voiced before come
    from the cache. Without Sarvam (or if it fails), `audio_urls` is empty and the browser's own voice reads `text`."""
    _last_turn["at"] = clock.now()
    audio_urls = []
    if reply.get("parts") and speech.available():
        try:
            ids = speech.speak_lines(reply["parts"], reply["lang"], reply.get("pace"))
            audio_urls = [f"/twilio/audio/{audio_id}.mp3" for audio_id in ids]
        except speech.SpeechError:
            pass
    return {**reply, "audio_urls": audio_urls}


def _hang_up_if_left_open():
    live = engine.live()
    last = _last_turn["at"]
    if live and live["channel"] == "browser" and last and clock.now() - last > timedelta(seconds=QUIET_SECONDS):
        engine.hangup()
