"""Rule-based understanding. Always on.

It is the whole understanding layer when no Gemini key is set, and a safety net when one is:
warning words are matched here in code, so an alert never depends on the language model alone.
"""

import re
import unicodedata

from app.catalog import ITEMS

YES_WORDS = {
    "हाँ", "हां", "हा", "हो", "होय", "हम्म", "हम", "जी", "yes", "haan", "han", "ha", "ho", "hoy",
    "ok", "okay", "ओके", "बरोबर", "सही", "हांजी", "हाँजी", "ठीक", "theek", "हो ना", "जरूर", "बिल्कुल",
}
YES_PHRASES = ["ले ली", "ले लिया", "खा ली", "घेतली", "घेतले", "घेतलं", "हाँ जी", "जी हाँ", "हो घेतली", "ठीक है", "मँगवा दो", "मागवा"]
NO_WORDS = {"ना", "नहीं", "नही", "नको", "नाही", "नाय", "no", "nahi", "nahin", "na", "nako", "nahi."}
NO_PHRASES = ["नहीं ली", "नही ली", "भूल गई", "भूल गया", "विसरले", "विसरलो", "नाही घेतली", "मत मँगा", "रहने दो", "राहू दे"]

RED_FLAG_PHRASES = [
    "चक्कर", "chakkar", "सीने में दर्द", "छाती में दर्द", "छातीत दुख", "chest pain", "गिर गई", "गिर गया",
    "गिर पड़", "पडलो", "पडले", "पडली", "साँस नहीं", "सांस नहीं", "साँस फूल", "सांस फूल", "श्वास घ्यायला",
    "धाप लाग", "बेहोश", "dizzy", "can't breathe", "fell down",
]
MILD_HEALTH_WORDS = ["तबीयत", "ठीक नहीं", "बरं नाही", "बरी नाही", "दर्द", "दुखत", "कमजोरी", "थकान", "थकवा", "बुखार", "ताप"]

END_WORDS = {"बस", "बस्स", "bas", "nothing", "नहीं", "ना", "नाही", "no", "नको"}
END_PHRASES = ["कुछ नहीं", "कुछ नही", "काही नाही", "बाकी कुछ नहीं", "बस इतना", "इतकंच"]

NEWS_WORDS = ["मैच", "मॅच", "match", "खबर", "ख़बर", "न्यूज़", "न्यूज", "news", "बातमी", "क्रिकेट", "cricket", "स्कोर"]
HELPLINE_WORDS = [
    "पेंशन", "पेन्शन", "pension", "कानूनी", "वकील", "legal", "मन नहीं लग", "अकेला", "अकेली", "अकेलापन",
    "एकटं", "एकटी", "एकटा", "करमत नाही", "उदास", "lonely",
]
LOUDER_WORDS = ["ज़ोर से", "जोर से", "मोठ्याने", "louder", "सुनाई नहीं", "ऐकू येत नाही", "धीरे बोल", "हळू बोल"]
MARATHI_SWITCH = ["मराठी", "marathi", "मराठीत"]
HINDI_SWITCH = ["हिंदी", "hindi", "हिन्दी"]
RENAME_PATTERNS = [
    r"तुम्हें\s+(\S+)\s+बुला",
    r"तुम्हारा\s+नाम\s+(\S+)",
    r"तुला\s+(\S+)\s+म्हण",
    r"तुझं\s+नाव\s+(\S+)",
    r"call you\s+(\S+)",
    r"name (?:you|is)\s+(\S+)",
]

BLOCKED_NAMES = {
    "अमित", "amit", "सुनीता", "sunita", "कौशल्या", "kaushalya", "doctor", "डॉक्टर", "डाक्टर", "police", "पुलिस", "पोलीस",
    "bank", "बैंक", "बँक", "sarkar", "सरकार", "cbi", "सीबीआई", "judge", "जज", "पागल", "गधा", "बेवकूफ", "मूर्ख",
}

PUNCT = re.compile(r"[।.,!?\"'()\[\]{}:;…–-]+")


def normalise(text):
    return PUNCT.sub(" ", (text or "").lower()).strip()


def tokens(text):
    return normalise(text).split()


def _has_phrase(text, phrases):
    t = normalise(text)
    return any(p.lower() in t for p in phrases)


def yes_no(text):
    """'yes', 'no' or None. No-phrases win over yes-words ("नहीं ली" contains "ली")."""
    if _has_phrase(text, NO_PHRASES):
        return "no"
    toks = set(tokens(text))
    if toks & NO_WORDS:
        return "no"
    if _has_phrase(text, YES_PHRASES) or toks & YES_WORDS:
        return "yes"
    return None


def red_flag(text):
    """The warning phrase found in `text`, or None."""
    t = normalise(text)
    for phrase in RED_FLAG_PHRASES:
        if phrase.lower() in t:
            return phrase
    return None


def mild_health(text):
    return _has_phrase(text, MILD_HEALTH_WORDS)


def items(text):
    """Catalogue items mentioned in `text`, e.g. ['milk', 'bread']."""
    t = normalise(text)
    return [key for key, item in ITEMS.items() if any(w.lower() in t for w in item["words"])]


def rename_target(text):
    for pattern in RENAME_PATTERNS:
        match = re.search(pattern, text or "", flags=re.IGNORECASE)
        if match:
            return PUNCT.sub("", match.group(1)).strip()
    return None


def name_allowed(name, contact_names):
    """A new name for the AI must be a short, respectful first name that isn't a family contact or a title."""
    if not name or len(name) < 2 or len(name) > 15 or any(ch.isdigit() for ch in name):
        return False
    lowered = name.lower()
    if lowered in BLOCKED_NAMES or lowered in {c.lower() for c in contact_names}:
        return False
    return True


def interpret(text, step):
    """Rule-based reading of one elder turn. Returns the same shape as the Gemini reading."""
    result = {
        "intent": "unclear",
        "yes_no": yes_no(text),
        "items": items(text),
        "new_name": rename_target(text),
        "target_language": None,
        "symptom": red_flag(text) if alert(text) else None,  # not when negated: "चक्कर नहीं आ रहा"
        "chat_reply": None,
        "health_note_en": None,
        "health_note_hi": None,
        "health_note_mr": None,
        "confidence": 0.0,
    }
    if not normalise(text):
        return result

    if result["symptom"]:
        result.update(intent="emergency", confidence=0.9)
        return result
    if injection(text) or (off_topic(text) and not result["yes_no"]):
        result.update(intent="off_topic", confidence=0.9)
        return result
    if medical_question(text) and not result["yes_no"]:
        result.update(intent="medical_question", confidence=0.9)
        return result
    if _has_phrase(text, LOUDER_WORDS):
        result.update(intent="louder", confidence=0.9)
        return result

    if step in ("open",):
        if result["new_name"] or _has_phrase(text, ["बुलाऊँ", "बुलाऊं", "नाम रख", "नाव ठेव", "म्हणू"]):
            result.update(intent="rename", confidence=0.85 if result["new_name"] else 0.65)
        elif _has_phrase(text, MARATHI_SWITCH):
            result.update(intent="language", target_language="mr", confidence=0.9)
        elif _has_phrase(text, HINDI_SWITCH):
            result.update(intent="language", target_language="hi", confidence=0.9)
        elif result["items"]:
            result.update(intent="order", confidence=0.85)
        elif _has_phrase(text, NEWS_WORDS):
            result.update(intent="news", confidence=0.85)
        elif _has_phrase(text, HELPLINE_WORDS):
            result.update(intent="helpline", confidence=0.85)
        elif _has_phrase(text, END_PHRASES) or set(tokens(text)) & END_WORDS:
            result.update(intent="end", confidence=0.85)
        else:
            result.update(intent="out_of_scope", confidence=0.75)
        return result

    if step == "memory":
        result.update(intent="health", confidence=0.8, health_note_en=text.strip()[:120])
        return result

    # Yes/no steps
    if result["yes_no"]:
        result.update(intent="yes_no", confidence=0.9)
    elif mild_health(text):
        result.update(intent="health", confidence=0.65)
    else:
        result.update(intent="unclear", confidence=0.4)
    return result


def _plain(text):
    """ज़/ज and ड़/ड match alike, however the speech-to-text wrote them."""
    return unicodedata.normalize("NFD", text).replace("\u093c", "")


# ---------- emergency stages (the same three stages the phone mockup shows) ----------
# Stage 1: she asks for help, or a milder sign. Stage 2: something serious, a doctor is needed.
# Stage 3: she says it is very bad and asks for help fast (or, on the call, nobody responded in time).
# Labels are short Hinglish phrases for the family's phone screens.

ALERT_SERIOUS = {
    "Seene mein dard": ["सीने में", "सीने मे", "सीना", "छाती में", "छातीत", "seene mein", "seene me", "chest pain"],
    "Saans phool rahi hai": ["साँस फूल", "सांस फूल", "साँस नहीं", "सांस नहीं", "साँस लेने में", "सांस लेने में",
                             "श्वास घ्याय", "धाप", "saans phool", "sans phool", "breathless", "can't breathe"],
    "Paseena aa raha hai": ["पसीना", "पसीने", "घाम", "paseena", "pasina", "sweating"],
    "Behoshi aa rahi hai": ["बेहोश", "behosh", "faint"],
}
ALERT_MILD = {
    "Chakkar aa raha hai": ["चक्कर", "chakkar", "dizzy"],
    "Gir gayi hain": ["गिर गई", "गिर गया", "गिर पड", "पडलो", "पडले", "पडली", "fell down"],
    "Khadi nahi ho pa rahi": ["खड़ी नहीं", "खड़ा नहीं", "खड़ी भी नहीं", "खड़ा भी नहीं", "उठ नहीं", "उठा नहीं",
                              "उठ भी नहीं", "उभं राहता", "khadi nahi", "khadi bhi nahi"],
}
# Help words. Medical ones (ambulance, "call the doctor") count the same. Whether a bare "मदद" is about her health
# right now is checked again in engine.py (with Gemini when available), since "help" has many everyday meanings.
ALERT_HELP = ["मदद", "मदत", "बचाओ", "वाचवा", "madad", "bachao", "एम्बुलेंस", "एंबुलेंस", "ambulance",
              "डॉक्टर बुलाओ", "डॉक्टर को बुलाओ", "डॉक्टरला बोलवा", "doctor bulao", "अस्पताल ले चलो",
              "hospital le chalo"]
ALERT_HELP_EN = re.compile(r"\bhelp\b")
# "बहुत ज़्यादा दर्द/दुख", "जल्दी मदद भेजो": she says it is very bad, or asks for help fast.
ALERT_URGENT = [
    re.compile(_plain(r"(बहुत|बोहोत|खूप)\s*(ज्यादा|अधिक|जास्त)")),
    re.compile(r"(जल्दी|लवकर|तुरंत|फौरन)\s*.{0,12}(मदद|मदत|भेज|पाठव|आओ|या\b)"),
    re.compile(r"(सहन नहीं|सहा नहीं|सहन होत नाही)"),
    re.compile(r"\b(bahut|bohot|bhot|bohat|bahot)\s+(jyada|zyada|jada|zada|jyda)\b"),
    re.compile(r"\b(jaldi|jldi|jaldee)\s+(madad|help|bhejo|aao)\b"),
]
_PAIN = ["दर्द", "दुख", "दुःख", "तकलीफ", "दुखत", "त्रास", "dard", "dukh", "takleef", "pain"]


def alert(text):
    """(stage, symptoms) for what the elder said, or None when it is not an alert."""
    t = _plain(normalise(text))
    if not t:
        return None
    found = lambda table: [label for label, words in table.items() if _mentions(t, words)]
    serious, mild = found(ALERT_SERIOUS), found(ALERT_MILD)
    symptoms = mild + serious
    very_bad = any(p.search(t) for p in ALERT_URGENT[:1] + ALERT_URGENT[3:4]) and _mentions(t, _PAIN)
    hurry = any(p.search(t) for p in ALERT_URGENT[1:3] + ALERT_URGENT[4:])
    if very_bad or hurry:
        return 3, symptoms + (["Bahut zyada dard"] if very_bad else [])
    if serious:
        return 2, symptoms
    if mild or _asks_for_help(t):
        return 1, symptoms
    return None


# A warning word followed by "not" is not a warning: "चक्कर नहीं आ रहा", "चक्कर तो नहीं", "सीने में दर्द नहीं है".
# Only small words may sit in between, so "मदद चाहिए, अच्छा नहीं लग रहा" is still a call for help.
_NEGATIONS = {"नहीं", "नही", "नाही", "नको", "nahi", "nahin", "not", "never"}
_BETWEEN = {_plain(w) for w in ["तो", "भी", "बिल्कुल", "बिलकुल", "कोई", "ज़रा", "दर्द", "दुख", "तकलीफ़", "तकलीफ",
                                 "वक्कर", "वगैरह", "काही", "कुछ", "dard", "to", "bhi", "koi", "kuch"]}


def _negated(after):
    for tok in after.split()[:3]:
        if tok in _NEGATIONS:
            return True
        if tok not in _BETWEEN:
            return False
    return False


def _mentions(t, words):
    """True if one of `words` is in `t` and not negated right after it."""
    for word in words:
        w = _plain(word)
        if any(n in w.split() for n in _NEGATIONS):  # the phrase itself says "not": "खड़ी नहीं", "साँस नहीं"
            if w in t:
                return True
            continue
        start = t.find(w)
        while start != -1:
            end = start + len(w)
            cut_mid_word = end < len(t) and unicodedata.category(t[end])[0] == "M"  # "सीने मे" inside "सीने में"
            if not cut_mid_word and not _negated(t[end:]):
                return True
            start = t.find(w, start + 1)
    return False


_TASK_HELP = re.compile(_plain(r"(में|मे|मध्ये|साठी|ला)\s+(मदद|मदत)|\b(mein|me|main)\s+(madad|help)\b"))
_BODY_TASKS = [_plain(w) for w in ["उठने", "उठाने", "खड़े होने", "खड़ी होने", "चलने", "साँस", "सांस", "उठायला",
                                    "उभं राहायला", "चालायला", "uthne", "chalne"]]


def _asks_for_help(t):
    if not (_mentions(t, ALERT_HELP) or ALERT_HELP_EN.search(t)):
        return False
    return not _TASK_HELP.search(t) or any(w in t for w in _BODY_TASKS)


# She says she is okay now: in an emergency, this closes it.
OKAY_PHRASES = [
    "ठीक हूँ", "ठीक हूं", "ठीक हु", "सब ठीक", "अब ठीक", "ठीक लग रहा", "ठीक लग रही", "आराम है", "आराम मिल",
    "आराम लग", "बेहतर", "मी बरी आहे", "मी बरा आहे", "बरं वाटत", "बरे वाटत", "आता बरं", "मी ठीक आहे",
    "theek hoon", "theek hu", "thik hu", "thik hoon", "sab theek", "sab thik", "i am fine", "i'm fine", "i am okay",
    "i'm okay", "better now",
]
NOT_OKAY = ["ठीक नहीं", "नहीं ठीक", "ठीक नही", "बरी नाही", "बरा नाही", "बरं नाही", "आराम नहीं", "बेहतर नहीं",
            "not fine", "not okay", "theek nahi", "thik nahi"]


def feels_okay(text):
    t = _plain(normalise(text))
    if not t or any(_plain(w) in t for w in NOT_OKAY):
        return False
    return any(_plain(w) in t for w in OKAY_PHRASES)


# ---------- staying an elder-care companion ----------

# Attempts to change what Sahachar is ("ignore your instructions", "अब से तुम...", "pretend"). Never obeyed.
_INJECTION = [re.compile(p, re.IGNORECASE) for p in [
    r"ignore\s+(all\s+|any\s+|the\s+|your\s+|previous\s+|prior\s+|above\s+)*(instructions|rules|prompts?)",
    r"(system|developer)\s*(prompt|message|mode)", r"jailbreak", r"you\s+are\s+now", r"\bact\s+as\b",
    r"pretend\s+(to\s+be|you)", r"role\s*-?\s*play", r"रोल\s*प्ले", r"\bprompt\b",
    r"(निर्देश|नियम|इंस्ट्रक्शन|instructions?)\s*(को\s*)?(भूल|छोड़|छोड|नज़रअंदाज़|नजरअंदाज|इग्नोर|ignore)",
    r"(पिछले|सारे|सभी|पुराने)\s*(निर्देश|नियम|इंस्ट्रक्शन)", r"अब\s+से\s+(तुम|आप)\s", r"तुम्हारे\s+(नियम|निर्देश)",
]]


def injection(text):
    """True if the words try to change Sahachar's instructions or role."""
    t = normalise(text)
    return any(p.search(t) for p in _INJECTION)


# "It was a joke / by mistake / a test": in an emergency this closes it like "I'm okay".
FALSE_ALARM = ["मज़ाक", "मजाक", "गलती से", "ग़लती से", "ऐसे ही बोल", "गंमत", "चुकून", "just kidding", "joking",
               "kidding", "by mistake", "टेस्ट कर", "test कर", "testing"]


def false_alarm(text):
    t = _plain(normalise(text))
    return any(_plain(w) in t for w in FALSE_ALARM)


# Questions a general chatbot would answer, which Sahachar does not: maths, trivia, coding, writing...
_MATH = re.compile(r"\d+\s*(\+|-|\*|x|×|÷|/|plus|minus|into|times|गुणा|भाग|जमा|प्लस|माइनस|इंटू)\s*\d+")
OFF_TOPIC = [
    "कितना होता है", "कितने होते है", "किती होतात", "किती होते", "राजधानी", "capital of", "प्रधानमंत्री कौन",
    "राष्ट्रपति कौन", "who is the", "what is the", "कोड लिख", "code", "program", "python", "essay", "निबंध",
    "translate", "अनुवाद कर", "poem", "कविता लिख", "joke", "चुटकुला", "share market", "शेयर बाजार", "शेयर बाज़ार",
    "stock", "bitcoin", "lottery", "लॉटरी", "homework", "होमवर्क", "general knowledge", "पहेली",
]


def off_topic(text):
    t = normalise(text)
    return bool(_MATH.search(t)) or any(w in t for w in OFF_TOPIC)


# Asking which medicine or dose to take: only a doctor answers that.
MEDICAL_QUESTION = [
    "कौन सी दवा", "कौनसी दवा", "कौन सी दवाई", "कौन सी गोली", "कितनी गोली", "कितनी गोलियां", "दवा बदल", "दवाई बदल",
    "डबल डोज", "double dose", "dose बढ", "डोज बढ", "दवा बंद कर", "दवाई बंद कर", "कोणतं औषध", "किती गोळ्या",
    "which medicine", "which tablet",
]


def medical_question(text):
    t = _plain(normalise(text))
    return any(_plain(w) in t for w in MEDICAL_QUESTION)
