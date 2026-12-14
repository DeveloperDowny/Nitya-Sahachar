"""All settings in one place. Every key is optional: the app starts and runs without any of them."""

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent

load_dotenv(ROOT_DIR / ".env")


def _env(name, default=""):
    return os.getenv(name, default).strip()


# Speech (Sarvam): speech-to-text and text-to-speech in Indian languages.
SARVAM_API_KEY = _env("SARVAM_API_KEY")
# Sahachar's voice: one of Sarvam bulbul:v3's speakers (e.g. shubh, ritu, priya, anand). Empty = Sarvam's default.
SARVAM_SPEAKER = _env("SARVAM_SPEAKER").lower()
# Sarvam model versions (speech-to-text: saaras, text-to-speech: bulbul). Change here after testing a newer version.
SARVAM_STT_MODEL = _env("SARVAM_STT_MODEL", "saaras:v3")
SARVAM_TTS_MODEL = _env("SARVAM_TTS_MODEL", "bulbul:v3")

# Understanding (Gemini). Without it, a rule-based understanding layer is used.
GEMINI_API_KEY = _env("GEMINI_API_KEY")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-2.5-flash")

# Real phone calls (Twilio). Without them, the call runs in the browser simulator.
TWILIO_ACCOUNT_SID = _env("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = _env("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = _env("TWILIO_FROM_NUMBER")
DEMO_ELDER_PHONE = _env("DEMO_ELDER_PHONE")
# The public https address Twilio uses to reach this server (Cloud Run URL or a tunnel).
PUBLIC_BASE_URL = _env("PUBLIC_BASE_URL").rstrip("/")
# Which phone the demo elder's call rings: "browser" (a phone screen in the app, at #phone/<elder>) or
# "twilio" (a real phone call; needs the Twilio keys above and a paid Twilio account).
PHONE_LINE = _env("PHONE_LINE", "browser").lower()

# Database. docker-compose runs a local MongoDB; for a deployed app, use MongoDB Atlas (free tier).
MONGODB_URI = _env("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB = _env("MONGODB_DB", "sahachar")

# The programme that runs Sahachar: an NGO, a hospital, a district NCD programme. Shown on the care
# coordinator's console.
ORG_NAME = _env("ORG_NAME", "Jalna Elder Care Programme")

# The phone mockup that shows live alerts on five phones during the demo. Set it empty to turn it off.
MOCKUP_WEBHOOK_URL = _env("MOCKUP_WEBHOOK_URL", "https://nitya-sahachar-phone-mockups.vercel.app/api/alert")

# In an emergency, if nobody responds for this long after a doctor is needed, Sahachar informs the doctor.
EMERGENCY_WAIT_SECONDS = float(_env("EMERGENCY_WAIT_SECONDS", "20"))

PORT = int(_env("PORT", "3000"))

# Built React app, served by FastAPI.
FRONTEND_DIST = Path(_env("FRONTEND_DIST", str(ROOT_DIR / "frontend" / "dist")))


def status():
    """Which services are configured. Shown in the dashboard; never reveals the keys."""
    return {
        "sarvam": bool(SARVAM_API_KEY),
        "gemini": bool(GEMINI_API_KEY),
        "twilio": bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER and DEMO_ELDER_PHONE),
        "public_url": bool(PUBLIC_BASE_URL),
        "gemini_model": GEMINI_MODEL if GEMINI_API_KEY else None,
        "phone_line": PHONE_LINE,
        # Each part of the phone-call setup, so the Setup screen can say exactly what is missing.
        "twilio_parts": {
            "TWILIO_ACCOUNT_SID": bool(TWILIO_ACCOUNT_SID),
            "TWILIO_AUTH_TOKEN": bool(TWILIO_AUTH_TOKEN),
            "TWILIO_FROM_NUMBER": bool(TWILIO_FROM_NUMBER),
            "DEMO_ELDER_PHONE": bool(DEMO_ELDER_PHONE),
            "PUBLIC_BASE_URL": bool(PUBLIC_BASE_URL),
        },
    }
