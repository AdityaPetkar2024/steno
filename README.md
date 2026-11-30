# Steno — boliye, hum likhenge

[![ci](https://github.com/AdityaPetkar2024/steno/actions/workflows/ci.yml/badge.svg)](https://github.com/AdityaPetkar2024/steno/actions/workflows/ci.yml)

![Steno: speak in Hinglish, get a formal letter](docs/screenshots/hero.png)

**Speak a messy Hindi / Hinglish / English voice note. Get a correctly formatted formal letter.**

Steno is a voice-first "roadside typist" for India. People who can explain a problem fluently by speaking, but
struggle to write formal English or formal Hindi, tap the mic and talk the way they normally talk:

> "Mera naam Ramesh Kumar hai, Shivaji Nagar, Pune. Teen din se bijli nahi hai, meter number 4471 2093, complaint likhni hai."

Steno works out what kind of letter they need, asks **only** for missing details (one short spoken question at a
time, at most four), **reads the critical facts back** (names, numbers, dates) for a spoken "haan / nahi", and
produces a formal letter in English or Hindi that they can print, save as PDF, share on WhatsApp or copy.

Theme: **Public infrastructure and civic services** (also Everyday access for all).

## Run it

```bash
docker compose up --build
# open http://localhost:8000
```

That's all. **No keys are needed to start.** Without a key Steno runs in *basic mode*. Copy `.env.example` to
`.env` and add a Sarvam AI key to turn on the AI features:

```bash
cp .env.example .env      # then put your key in SARVAM_API_KEY
docker compose up --build
```

| | Basic mode (no key) | AI mode (`SARVAM_API_KEY` set) |
|---|---|---|
| Speech-to-text | Browser's built-in recognition (Chrome, `hi-IN`) | Sarvam `saaras:v4`, `codemix` mode (Hindi in Devanagari, English words in English) |
| Understanding | Keywords to pick the letter type, then one question per missing field | Sarvam `sarvam-105b` extracts every fact from one free-form voice note |
| Letter | Correct template letter built only from the user's answers | AI-written formal letter, checked against the user's facts, with the template as a safe fallback |
| Voice replies | Phone's built-in voice | Sarvam `bulbul:v3` Hindi voice |
| Edit by voice | Language switch ("Hindi mein karo") | Any instruction ("subject chhota karo", "aur polite banao") |

Features that need the key say **"key not set"** instead of failing (the chip in the header shows the mode).

> **Browsers:** without a key, voice uses the browser's built-in speech recognition, which works in Chrome (and usually Edge).
> Brave turns that feature off, so in Brave use typing, or run with a Sarvam key: then the app records the audio itself
> and the mic works in every modern browser, Brave included.
>
> The microphone needs a secure page: `http://localhost` works, and so does any `https://` deployment.
> On a phone, open the HTTPS live link (or type in the box under the mic).

## The voice flow

1. Tap the mic. Steno says *"Boliye, kya likhwana hai?"* and listens.
2. Speak freely. Recording uses the browser's echo cancellation, noise suppression and auto gain, and stops by
   itself after ~1.8 s of silence (voice-activity detection calibrated to the room's background noise).
3. Steno detects the letter type (electricity/water complaint, leave application, RTI application, police complaint
   letter, bank request) and fills the fields it heard. They appear as chips you can tap to fix.
4. For each **missing required** field it asks one short question by voice ("Aapka phone number kya hai? Number
   ek-ek karke boliye."). Hands-free: after each spoken question it starts listening again.
5. **Read-back:** it reads only the critical facts aloud, numbers digit by digit ("chaar chaar saat ek…"), and
   asks *"Sahi hai?"*.
6. *"Haan"* drafts the letter. A spoken correction ("nahi, meter number 4471 2039 hai") changes only that field and
   reads back only that field.
7. The letter appears as an A4 preview with: **Padh ke sunao** (read aloud), **Voice se badlo** (edit by voice),
   **PDF / Print**, **WhatsApp**, **Copy**, and the English / हिंदी switch. You can also tap the letter to type changes.

## How it handles noise, accents and mixed languages

- **Mixed language by design:** Sarvam's `codemix` transcription keeps English words in English and Hindi in
  Devanagari, which matches how people actually speak. Extraction works on any mix of Hindi/English, in either script.
- **Numbers spoken as words** in Hindi or English ("chaar chaar saat ek", "double five", "nau aath", Devanagari
  digits) become digits.
- **Critical facts are always confirmed** by read-back before anything is generated.
- **No invented facts:** if the AI returns a meter/account/phone number that was not in the speech, Steno drops it
  and says so. If an AI-written letter contains any number the user didn't give, Steno shows the safe template
  letter instead. Missing details appear as visible blanks like `[Phone]`, never guesses.
- **Unclear audio:** empty or too-short speech gets "Maaf kijiye, theek se sunai nahi diya…" (twice), then the
  text box is offered for that one answer.
- **Accents:** if two readings of a name or place are equally likely, the AI asks ("Shivaji Nagar ya Shivaji Marg?")
  instead of silently "correcting".
- The raw transcript of every turn is kept visible (collapsed) so the user, or a helper, can check it.

## Privacy

- Audio is sent once for transcription and **not stored**.
- No login, no database. The last 10 letters stay **only in the phone's browser** (localStorage) with a
  **Delete all** button.
- The Sarvam key stays on the server; the browser never sees it.

## Architecture

```
browser (frontend/: one page, vanilla JS)          server (backend/: FastAPI)                 Sarvam AI
 mic + VAD → audio ───────────────────────────────► POST /api/stt ──────────────────────────► speech-to-text (saaras:v4)
 transcript ──────────────────────────────────────► POST /api/understand ───────────────────► chat (sarvam-105b, JSON)
                                                     (rules fallback, number guard)
 ◄── fields + next question ─────────────────────── 
 confirm ─────────────────────────────────────────► POST /api/readback (deterministic)
 "haan" ──────────────────────────────────────────► POST /api/draft ────────────────────────► chat (+ invented-number check,
                                                                                               template fallback)
 voice edit ──────────────────────────────────────► POST /api/edit
 spoken replies ◄─────────────────────────────────── POST /api/tts ──────────────────────────► text-to-speech (bulbul:v3)
```

- `backend/templates.py` – the five letter types: fields, spoken questions (Roman Hinglish to show, Devanagari to
  speak), digit parsing, read-back and template letters in English and Hindi.
- `backend/sarvam.py` – the Sarvam client (speech-to-text, chat JSON, text-to-speech).
- `backend/app.py` – the API, the prompts and the safety checks.
- `frontend/` – `index.html`, `style.css`, `app.js` (conversation, recording with VAD, speaking, preview).

## Tests

```bash
pip install -r backend/requirements.txt pytest
pytest -q
```

`tests/test_api.py` covers basic mode (no key) and the AI path with a fake Sarvam: number guard, invented-number
fallback, drafts in all 5 types × 2 languages, voice edits. `tests/mock_sarvam.py` is a local stand-in for the
Sarvam API for running the whole app without a key or network:

```bash
uvicorn tests.mock_sarvam:app --port 8765 &
SARVAM_API_KEY=test SARVAM_BASE_URL=http://127.0.0.1:8765 uvicorn backend.app:app --port 8000
```

## Environment variables

See `.env.example`. All are optional.

| Variable | Default | Purpose |
|---|---|---|
| `SARVAM_API_KEY` | (empty) | Turns on AI mode |
| `SARVAM_STT_MODEL` / `SARVAM_STT_MODE` / `SARVAM_STT_LANGUAGE` | `saaras:v4` / `codemix` / `unknown` | Speech-to-text |
| `SARVAM_LLM_MODEL` / `SARVAM_LLM_REASONING` | `sarvam-105b` / `none` | Understanding and drafting |
| `SARVAM_TTS_MODEL` / `SARVAM_TTS_SPEAKER` | `bulbul:v3` / `priya` | Spoken replies |
| `PORT` | `8000` | Host port |

## Limitations (honest list)

- A drafting aid, not legal advice; users must check letters before submitting. RTI fee lines are left as blanks
  because rules differ by state.
- Basic mode's browser speech recognition works best in Chrome and depends on the browser vendor's service.
- Five letter types for now; Hindi and English output (other Indian languages are a configuration step away with
  Sarvam's speech models, but the templates are not written yet).

## License

MIT (see `LICENSE`). Uses the Sarvam AI APIs under their own terms when a key is provided.
