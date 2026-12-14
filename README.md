# <img src="frontend/public/favicon.svg" width="36" alt="" align="top"> Nitya Sahachar

**A daily phone companion for elderly Indians who live alone.** Every morning an AI agent phones the elder, on any phone (including a keypad phone), in Hindi or Marathi. It checks their medicine and health, remembers yesterday, reorders medicine before it runs out, orders groceries by voice, and alerts family and a neighbour when something sounds wrong. The elder only has to pick up.

**This app is the family's side:** log in to see how your parent is doing. It shows signs to watch over the last two weeks, how things changed from the first week to now, week-by-week trends, every call with its transcript, and the WhatsApp updates. Admins see everyone, check setup, and trigger the morning calls.

Wispr Flow hackathon "India Runs on Voice" · Track: Everyday access · Full idea and design: [docs/idea.md](docs/idea.md)

---

## Run it (one command)

```bash
docker compose up --build
```

Open **http://localhost:3000** and log in with a test account (they are listed on the login screen):

| Who | Email | Password |
|---|---|---|
| Meera, care coordinator: today's worklist, all 8 elders, enrol, run calls, setup | `admin@example.com` | `admin1234` |
| Amit, Kaushalya's son (day 90, the real-phone demo) | `amit@example.com` | `demo1234` |
| Anjali, care volunteer: helps **Kaushalya and Vasant** | `anjali@example.com` | `demo1234` |
| Kavita, Sushila's daughter (day 1, first call asks permission) | `kavita@example.com` | `demo1234` |
| Kaushalya, the elder: the phone screen, where Sahachar's call rings | `kaushalya@example.com` | `demo1234` |

The other elders (Ganesh day 4, Fatima day 14, Prakash day 30, Vasant day 45, Shanta day 60, Ramesh day 90) are seen
through the admin account. Each also has a family login (`<name>@example.com` for the family member in
[seed.py](backend/app/seed.py), password `demo1234`), for example `priya@example.com` for Ramesh.

**Registration works in steps and can be done by voice:**
1. **Create an account:** name, email and password only.
2. **Who will Sahachar call?** Press the mic and describe them in Hindi, Marathi or English, for example "My mother Kaushalya Patil, 72, lives in Jalna, speaks Hindi, takes Telma 40 for BP once a day". Sarvam transcribes it and Gemini fills in the form; check it, then save. Only name, relation and language are required.
3. **Details on a need basis:** the elder's page asks for what's missing and says why, for example a neighbour (needed before Sahachar can alert someone nearby) or the medicine (needed for the daily check and refills). Each card can be filled by voice too.

**Elders and helpers are many-to-many:** one elder can have several helpers, and one helper can look after several elders. Add a helper by email from the elder's page. If they don't have an account yet, they're connected as soon as they sign up with that email.

**No keys are needed.** Docker runs MongoDB alongside the app. On first start, the app seeds 8 elders at different stages, from day 1 to day 90. Each elder has a story:
- **Sushila (day 1)** has just joined: the first call asks her permission.
- **Ganesh (day 4)** is still getting used to it and presses the keypad a lot.
- **Fatima (day 14)** was lonely at first and is warming up to the daily chat.
- **Prakash (day 30)** is forming the habit with a new diabetes medicine.
- **Vasant (day 45)** is hard of hearing, often misses calls and uses the keypad.
- **Shanta (day 60)** feels less lonely, and her mood is rising.
- **Kaushalya (day 90)** takes her medicine more regularly over time.
- **Ramesh (day 90)** mentions dizziness more in the last three weeks, which shows up as "Act soon".

As the care coordinator, press **Run this morning's calls** to have the agent call everyone. The calls are simulated through the same call flow, and the results appear on each family page.

**For institutions: the care coordinator's console.** Sahachar is built for programmes that look after many elders
(NGOs, hospitals, nursing homes, district NCD programmes). The admin login is the programme's care coordinator
(Meera, of the "Jalna Elder Care Programme"; set `ORG_NAME` in `.env` for your own). Her **Today** page shows:
- **Today's worklist:** of everyone Sahachar called, who needs a person today. **Act soon** first (a warning sign on
  today's call, two missed calls, or a worrying trend such as rising dizziness), then **Keep an eye on** (a missed
  call, missing doses, loneliness, medicine running out). "Going well" never puts anyone on the list.
- **Mark as followed up**, with an optional note: clears that elder for the day, tells the family, and anything new
  raised afterwards puts them back on the list.
- **Add someone:** the coordinator enrols elders by voice, the same way families do.
- **Cohort:** everyone in the programme with this week's numbers.

**Talk to Sahachar yourself: the phone screen.** Kaushalya is the demo elder, and you play her:
1. On a phone, log in as **`kaushalya@example.com`** (password `demo1234`). Kaushalya's login opens only her phone, waiting
   for a call. (Or open `<this server>/#phone/kaushalya` logged in as admin.) Tap "Turn on sound and microphone".
2. On the laptop, log in as admin, open Kaushalya and press **Ring Kaushalya's phone** (or "Call phone now", or
   `POST /api/admin/elders/kaushalya/call` in `/docs`). The phone rings.
3. Answer and talk in Hindi. Sahachar speaks with Sarvam's voice, listens until you stop talking, and replies through the
   same call flow as a real phone call. The keypad works too (1 = yes, 2 = no). The dashboard follows the call live.

Every elder has a login like this (`ramesh@example.com` speaks Marathi). Calls are started only from the admin side.
Each line Sahachar says is voiced by Sarvam once and saved in MongoDB (`voice_cache`), so a repeated question,
a slow repeat or a restart never pays for the same line twice. Without a Sarvam key, the browser's own
voice reads Sahachar's lines and you type your answers.

**Or trigger it from the API:** open **http://localhost:3000/docs** and follow these steps:
1. Run `POST /api/login` with `{"email": "admin@example.com", "password": "admin1234"}`. This sets the login cookie for the page.
2. Run `POST /api/admin/morning-calls` to call everyone, or `POST /api/admin/elders/{id}/call` for one elder (`sushila`, `ganesh`, `fatima`, `prakash`, `vasant`, `shanta`, `kaushalya` or `ramesh`).

**Starting over:** delete the data in MongoDB (for example, drop the `sahachar` database) and refresh the page. The test data is seeded again.

### Optional keys (`.env`)

Copy `.env.example` to `.env`. Every value is optional.

| Key | Turns on |
|---|---|
| `MONGODB_URI` | Your own database, e.g. **MongoDB Atlas (free tier)** for a deployed app. Without it, docker compose's MongoDB is used |
| `SARVAM_API_KEY` | Sarvam listening and speaking in Hindi and Marathi on real calls |
| `SARVAM_SPEAKER` | Sahachar's voice: one of Sarvam bulbul:v3's speakers (for example `shubh`, `ritu`, `priya`, `anand`). Empty means Sarvam's default |
| `GEMINI_API_KEY` (+ `GEMINI_MODEL`) | Gemini understanding of free speech and companion chat. Warning words are still checked in code |
| `PHONE_LINE=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `DEMO_ELDER_PHONE`, `PUBLIC_BASE_URL` | **Real phone calls**: "Call phone now" (Kaushalya) rings `DEMO_ELDER_PHONE` instead of the phone screen, and the call shows up live in the dashboard |

`PUBLIC_BASE_URL` must be a public https address of this server, so Twilio can reach it (the Cloud Run URL, or a tunnel locally).
A Twilio **trial** account can't run Sahachar's call: it only allows Twilio's sample call flows and blocks recording.
Real calls need a paid Twilio account, with calls to India turned on in Geo permissions.

---

### Deploy (Google Cloud Run)

```bash
PROJECT=your-gcp-project ./deploy.sh
```

[deploy.sh](deploy.sh) builds the Dockerfile on Cloud Build, passes the keys from `.env` to Cloud Run (without printing
them) and sets `PUBLIC_BASE_URL` to the service's own address, so Twilio can reach it. It scales to zero when idle and
runs at most one copy, because a live call is kept in memory. `MONGODB_URI` must point at MongoDB Atlas, and Atlas
Network Access must allow Cloud Run (0.0.0.0/0).

---

## How it works

```
Scheduler / admin ──► simulate.py ──► engine.py (one call flow) ◄── Twilio (real phone: play → record → webhook)
                                           │  rules.py   warning words, yes/no, items (always on)
                                           │  llm.py     Gemini reading → JSON (optional)
                                           │  speech.py  Sarvam speech-to-text and text-to-speech (real calls)
                                           ▼
                         MongoDB: elders · calls · messages · orders · users · sessions · care_links
                                           ▲
                         insights.py: day 1 vs 30 vs latest, weekly trends, signs to watch
                                           ▲
                          React dashboard: login → family page / admin people + setup
```

- **One call flow for real and simulated calls.** STEP 1 consent, 2 medicine (with read-back), 3 memory follow-up, 4 refill when 4 or fewer days are left, 5 "और कुछ?" (orders, news, rename, language, Elderline), 6 goodbye and family summary. Warning words interrupt any step.
- **The model reads; code acts.** Gemini only interprets what the elder said. Orders, alerts and transfers happen in code, and only after a confirmed "हाँ".
- **Every call is saved** with its transcript, medicine status, mood, warning signs and outcome. `insights.py` turns that history into what a family wants to know, using plain rules over the last two weeks compared with the two before. It never diagnoses.
- **Login:** email and password (bcrypt), with sessions stored in MongoDB and an http-only cookie. Family members see only their own elder.
- Calls to 112 and Elderline 14567 are simulated in this prototype.

## Develop

```bash
# backend on :3000 (needs MongoDB: docker compose up mongo, or MONGODB_URI)
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 3000
# no MongoDB handy? run on an in-memory database instead (data is lost on stop)
cd backend && PYTHONPATH=. uv run python scripts/dev_memory_db.py
# dashboard on :5173 (proxies /api to :3000)
cd frontend && npm install && npm run dev
# tests (in-memory MongoDB, no keys needed)
cd backend && uv run pytest -q
```

## Project layout

```
backend/app/engine.py     the call flow (steps, fallbacks, emergency, orders, memory, summaries); saves to MongoDB
backend/app/simulate.py   the morning-call agent: real call for the demo phone, simulated calls for everyone else
backend/app/insights.py   history → day 1 vs 30 vs latest, weekly numbers, signs to watch
backend/app/worklist.py   the care coordinator's worklist: who needs a person today, and follow-ups
backend/app/seed.py       test data: 8 elders from day 1 to day 90, and the test logins
backend/app/auth.py       email + password login, sessions
backend/app/accounts.py   registration in steps: account, elder (minimum to start), details when needed
backend/app/care.py       elders <-> helpers, many-to-many (care_links), invites by email
backend/app/voice_forms.py  a spoken or typed description -> form fields (Sarvam + Gemini)
backend/app/rules.py      rule-based understanding + warning-word safety net
backend/app/llm.py        Gemini structured reading
backend/app/speech.py     Sarvam speech-to-text and text-to-speech
backend/app/telephony.py  Twilio outbound calls and TwiML
backend/app/browser_phone.py  the elder's phone in a browser (#phone/<elder>): ring, answer, talk, hang up
backend/app/texts.py      every spoken line in Hindi and Marathi (gender-neutral for the AI)
backend/app/main.py       API routes, Twilio webhooks, serves the dashboard
frontend/src/components/  Login, Signup, AddElder, VoiceInput, CarePanel, Overview, Worklist, ElderPage, Charts,
                          CallHistory, FamilyFeed, LiveCall, Setup, PhoneScreen (the elder's phone)
docs/idea.md              the idea, research, structure and technical design
```
