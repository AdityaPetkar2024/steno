# Steno

[![ci](https://github.com/AdityaPetkar2024/steno/actions/workflows/ci.yml/badge.svg)](https://github.com/AdityaPetkar2024/steno/actions/workflows/ci.yml)

Boliye, hum likhenge. You speak, Steno writes the letter.

![Steno screens: speak in Hinglish, answer a couple of questions, get a formal letter](docs/screenshots/hero.png)

Outside every court and collectorate in India there's a typist turning what people say into formal letters. Most
people can explain their problem perfectly well out loud. What they struggle with is writing it in formal English or
formal Hindi, in the format an office expects.

Steno does that job on the phone. You tap the mic and talk the way you normally would, in Hindi, English or a mix:

> Mera naam Ramesh Kumar hai, Shivaji Nagar, Pune. Teen din se bijli nahi hai, meter number 4471 2093, complaint likhni hai.

Steno figures out it's an electricity complaint, asks only for what's missing (here, your phone number), reads the
important details back to you, and gives you a properly formatted letter in English or Hindi. You can print it,
save it as a PDF, send it on WhatsApp or copy it.

Built for the Wispr Flow hackathon, theme: public infrastructure and civic services.

## Running it

```bash
docker compose up --build
```

Then open http://localhost:8000 in Chrome.

It starts without any API keys. In that mode it uses the browser's own speech recognition, asks one question per
missing detail, and fills in a letter template. To get the better experience, add a Sarvam AI key:

```bash
cp .env.example .env    # put your key in SARVAM_API_KEY
docker compose up --build
```

With the key, Steno uses Sarvam for speech-to-text (good with Hinglish), for understanding a whole rambling voice
note in one go, for writing the letter, and for a natural Hindi voice. Anything that needs the key shows
"key not set" when it isn't there.

A few practical notes:

- The mic only works on `localhost` or an `https://` address. That's a browser rule, not ours.
- Without a key, voice input needs Chrome (Edge usually works too). Brave switches off the browser's speech
  recognition, so in Brave you can type, or run with a Sarvam key; then the mic works there as well.
- Typing always works, in every browser.

## What it can write right now

- Complaint to the electricity or water department
- Leave application for school or office
- RTI application (the fee line is left blank because the rules differ by state)
- Complaint letter to a police station (this is not an FIR)
- Request letter to a bank: cheque book, statement, address change and so on

## How a conversation goes

1. Tap the mic. Steno asks "Boliye, kya likhwana hai?" and listens.
2. Say what happened. Recording stops on its own when you pause for about two seconds.
3. Steno picks the letter type and fills in what it heard. Each detail shows up as a small field you can tap to fix.
4. If something required is missing, it asks for it, one short question at a time and never more than four.
   After each question it starts listening again, so you don't have to keep tapping.
5. It reads back the details that matter (name, address, numbers, dates). Numbers are read digit by digit.
6. Say "haan" and the letter is written. Say something like "nahi, meter number 4471 2039 hai" and only that detail
   changes and gets read back again.
7. On the letter screen you can have it read aloud, change it by voice ("thoda aur polite banao", "Hindi mein karo"),
   or edit the text directly.

The English / हिंदी switch at the top changes everything at once: the letter, Steno's questions, the chat so far and
every button. In English mode the conversation is in Roman Hinglish; in Hindi mode it is in Devanagari. You can flip
it at any point, even while Steno is talking or still writing the letter, and saying "Hindi mein karo" moves it too.
The app remembers your choice.

## Noise, accents and mixed language

People will use this on the street, at a shop counter, with a TV on. So:

- The mic uses the browser's echo cancellation, noise suppression and automatic gain. Before deciding someone has
  started talking, Steno measures how loud the room is, so background noise on its own doesn't trigger or drag out
  a recording.
- Sarvam's `codemix` mode writes Hindi words in Devanagari and English words in English, which matches how people
  actually speak. Understanding works on any mix of the two, in either script.
- Numbers said as words get turned into digits: "chaar chaar saat ek", "double five", "nau aath", Devanagari digits.
- If Steno can't make out what was said, it asks again twice, then offers the text box for that one answer.
- When two readings of a name or place are equally likely, it asks ("Shivaji Nagar ya Shivaji Marg?") rather than
  picking one quietly.
- The raw transcript of every turn is kept on screen (folded away) in case someone wants to check it.

## Not making things up

An official letter with a wrong account number is worse than no letter. A few rules are built in:

- Names, numbers and dates are always read back before the letter is written.
- If the AI returns a meter, account or phone number that wasn't actually in what you said, Steno throws it away
  and tells you.
- If the AI-written letter contains any number you didn't give, Steno shows the plain template letter instead.
- Anything you didn't say stays as a visible blank like `[Phone]`. It never guesses.
- There's a note on screen that this is a draft to check, not legal advice.

## Privacy

Audio goes to the speech service once to be transcribed and isn't stored. There's no login and no database. The last
ten letters stay in your browser's local storage only, with a button to delete them. The API key lives on the server
and never reaches the browser.

## Code layout

```
backend/
  app.py          API routes, prompts and the safety checks
  templates.py    the five letter types: fields, spoken questions, number parsing, read-back, template letters
  sarvam.py       small client for Sarvam speech-to-text, chat and text-to-speech
frontend/
  index.html, style.css, app.js    the whole interface, plain JavaScript, no build step
tests/
  test_api.py     backend tests (no key, and a fake Sarvam for the AI path)
  mock_sarvam.py  a local stand-in for the Sarvam API
docs/
  Steno_pitch_deck.pdf, demo_script.md, screenshots/
```

The server is FastAPI. The browser records audio, sends it to `/api/stt`, and then walks through `/api/understand`,
`/api/readback`, `/api/draft` and `/api/edit`. Spoken replies come from `/api/tts` when there's a key, and from the
phone's own voice otherwise.

## Tests

```bash
pip install -r backend/requirements.txt pytest
pytest -q
```

To run the whole app with the AI path switched on but without a real key or internet:

```bash
uvicorn tests.mock_sarvam:app --port 8765 &
SARVAM_API_KEY=test SARVAM_BASE_URL=http://127.0.0.1:8765 uvicorn backend.app:app --port 8000
```

GitHub Actions runs the tests on every push and also checks that `docker compose up` starts with no keys.

If the chat API turns down a request setting, Steno tries the next one (reasoning off, then low, then the default,
then plain text instead of JSON mode), logs `chat request shape N rejected`, and keeps using the one that worked.
If an AI reply comes back in a shape Steno can't use, the basic rules fill in what they can, so an answer is never
lost, and the log line starting `understand: AI reply had nothing usable` shows the raw reply.

## Settings

All optional. See `.env.example`.

| Variable | Default | What it does |
|---|---|---|
| `SARVAM_API_KEY` | empty | Turns on the Sarvam features |
| `SARVAM_STT_MODEL`, `SARVAM_STT_MODE`, `SARVAM_STT_LANGUAGE` | `saaras:v4`, `codemix`, `unknown` | Speech-to-text |
| `SARVAM_LLM_MODEL`, `SARVAM_LLM_REASONING` | `sarvam-105b`, `none` | Understanding and drafting. `none` turns reasoning off (sent to Sarvam as `null`) |
| `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER` | `bulbul:v3`, `priya` | The voice |
| `PORT` | `8000` | Port on your machine |

## What's missing

- Only five letter types so far, and only English and Hindi output. Sarvam already handles other Indian languages
  for speech, but the letter templates for them aren't written yet.
- Without a key, voice depends on the browser's speech service, which varies by browser.
- It drafts letters. It doesn't know the law, and you should read the letter before sending it.

## License

MIT. When a key is set, the Sarvam APIs are used under Sarvam's own terms.
