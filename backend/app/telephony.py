"""Real phone calls with Twilio, turn by turn.

Each turn, Twilio plays Sahachar's line (Sarvam audio we host) and then records the elder's answer.
A recording ends after 3 s of silence or when a key is pressed, which gives us the keypad fallback for free.
The recording goes to Sarvam speech-to-text, then the call flow in engine.py decides the next line.
No audio stream needs to stay open, so this runs on any https host (Cloud Run, or a tunnel locally).
"""

import logging
import time
from xml.sax.saxutils import escape

import httpx

from app import config, speech

log = logging.getLogger("sahachar.telephony")

API = "https://api.twilio.com/2010-04-01/Accounts/{sid}"


class TelephonyError(Exception):
    pass


def configured():
    """Real phone calls are on: PHONE_LINE=twilio and every Twilio setting is there."""
    return config.PHONE_LINE == "twilio" and config.status()["twilio"] and bool(config.PUBLIC_BASE_URL)


def _digits(number):
    """The last 10 digits of a phone number, so "+91 98000 00000" and "09800000000" match."""
    return "".join(ch for ch in (number or "") if ch.isdigit())[-10:]


def elder_for_caller(elders, caller):
    """Which registered elder is calling the hotline, from the caller's number. None if not registered.
    The demo elder (phone_mode "real") is also matched by DEMO_ELDER_PHONE."""
    want = _digits(caller)
    if len(want) < 10:
        return None
    for elder in elders:
        numbers = [elder.get("phone")]
        if elder.get("phone_mode") == "real":
            numbers.append(config.DEMO_ELDER_PHONE)
        if any(_digits(n) == want for n in numbers if n):
            return elder["_id"]
    return None


def _auth():
    return (config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)


def place_call(elder_id):
    """Ask Twilio to ring the demo elder's phone (DEMO_ELDER_PHONE) for `elder_id`. Returns the call SID."""
    if not config.status()["twilio"]:
        raise TelephonyError("Twilio is not configured (set TWILIO_* and DEMO_ELDER_PHONE in .env)")
    if not config.PUBLIC_BASE_URL:
        raise TelephonyError("PUBLIC_BASE_URL is not set: Twilio needs a public https address to reach this server")
    base = config.PUBLIC_BASE_URL
    data = {
        "To": config.DEMO_ELDER_PHONE,
        "From": config.TWILIO_FROM_NUMBER,
        "Url": f"{base}/twilio/answer?elder={elder_id}",
        "Method": "POST",
        "StatusCallback": f"{base}/twilio/status?elder={elder_id}",
        "StatusCallbackMethod": "POST",
        "StatusCallbackEvent": ["answered", "completed"],  # a list is sent as the field repeated
        "Timeout": "25",
    }
    try:
        response = httpx.post(f"{API.format(sid=config.TWILIO_ACCOUNT_SID)}/Calls.json", data=data, auth=_auth(), timeout=20)
    except httpx.HTTPError as err:
        raise TelephonyError(f"Could not reach Twilio: {err}") from err
    if response.status_code >= 300:
        raise TelephonyError(f"Twilio error {response.status_code}: {response.text[:300]}")
    return response.json().get("sid")


def download_recording(recording_url):
    """The elder's answer as WAV. Twilio may need a moment before the file is ready."""
    for attempt in range(4):
        try:
            response = httpx.get(f"{recording_url}.wav", auth=_auth(), timeout=20, follow_redirects=True)
        except httpx.HTTPError as err:
            raise TelephonyError(f"Could not download the recording: {err}") from err
        if response.status_code == 200 and response.content:
            return response.content
        time.sleep(0.4 * (attempt + 1))
    raise TelephonyError(f"Recording not available (status {response.status_code})")


def _speak_xml(turn):
    if not turn.get("text"):
        return ""
    if speech.available():
        try:
            ids = speech.speak_lines(turn.get("parts") or [turn["text"]], turn["lang"], turn.get("pace"))
            base = escape(config.PUBLIC_BASE_URL)
            return "".join(f"<Play>{base}/twilio/audio/{audio_id}.mp3</Play>" for audio_id in ids)
        except speech.SpeechError as err:
            log.warning("Sarvam TTS failed, using Twilio's voice: %s", err)
    return f'<Say language="hi-IN">{escape(turn["text"])}</Say>'


def twiml(turn):
    """TwiML for one turn: speak, then record the answer (or hang up at the end)."""
    base = escape(config.PUBLIC_BASE_URL)
    parts = [_speak_xml(turn)]
    if turn.get("end"):
        parts.append("<Hangup/>")
    else:
        parts.append(
            f'<Record action="{base}/twilio/turn" method="POST" timeout="3" maxLength="25" '
            f'playBeep="false" trim="trim-silence" finishOnKey="0123456789*#"/>'
        )
        # Reached only if nothing was said: counts as silence.
        parts.append(f'<Redirect method="POST">{base}/twilio/turn?silence=1</Redirect>')
    return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(parts) + "</Response>"


def unavailable_twiml(message="Sahachar is not configured. Goodbye."):
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{escape(message)}</Say><Hangup/></Response>'
