"""A tiny stand-in for the Sarvam API, for testing Steno's AI path without a key or network.
Run: uvicorn tests.mock_sarvam:app --port 8765   then start Steno with
     SARVAM_API_KEY=test SARVAM_BASE_URL=http://127.0.0.1:8765"""
import asyncio, base64, io, json, os, wave
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile

app = FastAPI()
TRANSCRIPTS = ["Mera naam Ramesh Kumar hai, Shivaji Nagar Pune mein rehta hoon, teen din se bijli nahi hai, "
               "meter number 4471 2093, complaint likhni hai.", "मेरा फ़ोन नंबर 98409 50950 है", "haan sahi hai"]
calls = {"stt": 0}
DELAY = float(os.getenv("MOCK_DELAY", "0"))   # seconds; set e.g. 1.5 to feel like the real API


def _auth(key):
    if not key:
        raise HTTPException(403, "missing api-subscription-key")


@app.post("/speech-to-text")
async def stt(file: UploadFile = File(...), model: str = Form(...), mode: str = Form("transcribe"),
              language_code: str = Form("unknown"), keyterms: str | None = Form(None),
              api_subscription_key: str = Header(None, alias="api-subscription-key")):
    _auth(api_subscription_key)
    # Like the real API: only bare MIME types are accepted ("audio/webm", not "audio/webm;codecs=opus").
    if file.content_type not in {"audio/webm", "audio/ogg", "audio/opus", "audio/mp4", "audio/x-m4a", "audio/wav",
                                 "audio/x-wav", "audio/mpeg", "audio/aac", "audio/flac"}:
        raise HTTPException(400, f"Invalid file type: {file.content_type}")
    audio = await file.read()
    assert model == "saaras:v4" and mode == "codemix" and len(audio) > 0, (model, mode, len(audio))
    t = TRANSCRIPTS[min(calls["stt"], len(TRANSCRIPTS) - 1)]; calls["stt"] += 1
    return {"request_id": "x", "transcript": t, "language_code": "hi-IN", "language_probability": 0.9}


@app.post("/v1/chat/completions")
async def chat(req: Request, api_subscription_key: str = Header(None, alias="api-subscription-key")):
    _auth(api_subscription_key)
    await asyncio.sleep(DELAY)
    body = await req.json()
    # Like the real API: the string "none" is not accepted for reasoning_effort (null turns reasoning off).
    if body.get("reasoning_effort") == "none":
        raise HTTPException(400, "reasoning_effort: invalid value 'none'")
    assert body["model"] == "sarvam-105b"
    system, user = body["messages"][0]["content"], json.loads(body["messages"][1]["content"])
    if system.startswith("You are the listening part"):
        if user["mode"] == "first":
            out = {"doc_type": "utility", "fields": {"name": "Ramesh Kumar", "address": "Shivaji Nagar, Pune",
                   "consumer_no": "44712093", "problem": "No electricity supply", "since": "the last 3 days"}, "clarify": None}
        elif user["mode"] == "answer":
            digits = "".join(ch for ch in user["transcript"] if ch.isdigit())
            out = {"doc_type": "utility", "fields": {user["asked_field"]: digits or user["transcript"]}, "clarify": None}
        else:
            out = {"doc_type": "utility", "fields": {"consumer_no": "44712039"}, "clarify": None}
    elif system.startswith("You write formal letters") and user["language"] == "Hindi":
        f = user["facts"]
        out = {"to_lines": ["सेवा में,", "सहायक अभियंता,", "विद्युत वितरण कार्यालय"],
               "subject": "बिजली आपूर्ति बंद होने के संबंध में शिकायत",
               "salutation": "आदरणीय महोदय/महोदया,",
               "body": [f"मैं, {f['Name']}, निवासी {f['Address']}, सूचित करना चाहता हूँ कि मेरे घर पर बिजली नहीं है। "
                        "मेरा उपभोक्ता क्रमांक ४४७१२०९३ है।", "कृपया जल्द से जल्द आपूर्ति बहाल करें।"],
               "closing": "धन्यवाद,", "sign_lines": ["भवदीय,", f["Name"]]}
    elif system.startswith("You write formal letters"):
        f = user["facts"]
        out = {"to_lines": ["To,", "The Assistant Engineer,", "Electricity Distribution Office"],
               "subject": f"Complaint regarding power outage – Consumer No. {f['Meter / consumer no.']}",
               "salutation": "Respected Sir/Madam,",
               "body": [f"I, {f['Name']}, residing at {f['Address']}, wish to report that there has been no electricity "
                        f"supply at my residence for {f['Since when']}. My consumer number is {f['Meter / consumer no.']}.",
                        "I kindly request you to restore the supply at the earliest.",
                        f"I can be reached at {f['Phone']}."],
               "closing": "Thanking you,", "sign_lines": ["Yours faithfully,", f["Name"], f"Phone: {f['Phone']}"]}
    elif any(w in user["instruction"].lower() for w in ("hindi", "हिंदी")):
        f = user["facts"]                                 # a good model: the whole letter rewritten in Hindi
        out = {"letter": {"to_lines": ["सेवा में,", "सहायक अभियंता,", "विद्युत वितरण कार्यालय"],
                          "subject": "बिजली आपूर्ति बंद होने के संबंध में शिकायत", "salutation": "आदरणीय महोदय/महोदया,",
                          "body": [f"मैं, {f['Name']}, सूचित करना चाहता हूँ कि मेरे घर पर बिजली नहीं है।",
                                   "कृपया जल्द से जल्द आपूर्ति बहाल करें।"],
                          "closing": "धन्यवाद,", "sign_lines": ["भवदीय,", f["Name"]]},
               "lang": "hi", "summary": "Hindi mein kar diya.", "summary_hi": "हिंदी में कर दिया।"}
    else:
        letter = user["letter"]; letter["subject"] = "Power outage complaint"
        out = {"letter": letter, "lang": "en", "summary": "Subject chhota kar diya.", "summary_hi": "विषय छोटा कर दिया।"}
    return {"id": "c", "object": "chat.completion", "model": body["model"],
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(out), "reasoning_content": None}}]}


def _silent_wav(sec=0.3, sr=22050):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(b"\x00\x00" * int(sec * sr))
    return base64.b64encode(b.getvalue()).decode()


@app.post("/text-to-speech")
async def tts(req: Request, api_subscription_key: str = Header(None, alias="api-subscription-key")):
    _auth(api_subscription_key)
    body = await req.json()
    assert body["language_code"] in ("hi-IN", "en-IN") and body["speaker"] == "priya" and 0 < len(body["text"]) <= 2500
    return {"request_id": "t", "audios": [_silent_wav(float(os.getenv("MOCK_TTS_SEC", "0.3")))]}
