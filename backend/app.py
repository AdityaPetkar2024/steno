"""Steno API: speak a messy Hindi/Hinglish/English voice note, get a formal letter.

Runs without any keys ("basic mode": browser speech recognition + one question per field + template letters).
With SARVAM_API_KEY set, it adds Sarvam speech-to-text, AI understanding/drafting and a natural Hindi voice."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import templates as T
from .sarvam import Sarvam, SarvamError

log = logging.getLogger("steno")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = FastAPI(title="Steno", version="1.0")
sarvam = Sarvam()
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
MAX_AUDIO_BYTES = 10 * 1024 * 1024


# ---------------------------------------------------------------- models
class UnderstandIn(BaseModel):
    transcript: str = ""
    doc_type: str | None = None
    fields: dict[str, str] = Field(default_factory=dict)
    mode: str = "first"                      # first | answer | correction
    asked_field: str | None = None


class ReadbackIn(BaseModel):
    doc_type: str
    fields: dict[str, str]
    only: list[str] | None = None


class DraftIn(BaseModel):
    doc_type: str
    fields: dict[str, str]
    lang: str = "en"


class EditIn(BaseModel):
    doc_type: str
    fields: dict[str, str]
    letter: dict
    lang: str = "en"
    instruction: str


class TtsIn(BaseModel):
    text: str
    lang: str = "hi-IN"


def _check_doc(doc_type: str | None) -> str:
    if doc_type not in T.TEMPLATES:
        raise HTTPException(400, f"unknown doc_type; use one of {T.DOC_TYPES}")
    return doc_type


def _clean_fields(doc_type: str, fields: dict) -> dict:
    keys = {f["key"] for f in T.field_defs(doc_type)}
    return {k: str(v).strip() for k, v in (fields or {}).items() if k in keys and v is not None and str(v).strip()}


# ---------------------------------------------------------------- config / health
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    on = sarvam.enabled
    return {
        "ai": on,
        "provider": "Sarvam AI" if on else None,
        "message": None if on else "SARVAM_API_KEY not set: basic mode (browser speech recognition, template letters).",
        "templates": T.public_templates(),
        "today": {"en": T.today_str("en"), "hi": T.today_str("hi")},
    }


# ---------------------------------------------------------------- speech-to-text
KEYTERMS = ["RTI", "consumer number", "meter number", "account number", "cheque book", "statement", "Principal",
            "police station", "electricity", "बिजली", "छुट्टी", "थाना"]


@app.post("/api/stt")
async def stt(file: UploadFile = File(...)):
    if not sarvam.enabled:
        raise HTTPException(503, "key not set: SARVAM_API_KEY is needed for server speech-to-text")
    audio = await file.read()
    if not audio:
        raise HTTPException(400, "empty audio")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "audio too long; keep each answer under 30 seconds")
    try:
        out = await sarvam.transcribe(audio, file.filename or "speech.webm", file.content_type or "", KEYTERMS)
    except SarvamError as e:
        log.warning("stt: %s", e)
        raise HTTPException(502, str(e))
    return out


# ---------------------------------------------------------------- understanding
UNDERSTAND_SYSTEM = """You are the listening part of Steno, an app that turns spoken Hindi, Hinglish or English into formal letters for people in India.
You get ONE spoken transcript (it may mix Hindi and English, in Devanagari or Roman script, and may contain speech-recognition mistakes) and the current state.
Return ONLY a JSON object:
{"doc_type": one of ["utility","leave","rti","police","bank"] or null,
 "fields": {"<field_key>": "<value>", ...},
 "clarify": null or one short polite question in Roman Hinglish when two readings of a name/place/number are equally likely}
Rules:
- "fields" contains ONLY facts the person actually said in THIS transcript (new facts, or corrections). Never invent or guess. Leave out anything not said.
- Meter, consumer, account and phone numbers: digits only. Convert spoken number words in Hindi or English ("chaar chaar saat ek", "double five", "nau aath") to digits.
- Names and places: keep them as spoken, in Roman (Latin) script with normal capitalisation (e.g. "Ramesh Kumar", "Shivaji Nagar, Pune").
- Descriptions (problem, reason, incident, information, request, details): a short clear English sentence of what was said, keeping every specific detail and adding nothing.
- Dates and times: as said, in English ("26 November", "the last 3 days", "yesterday evening, around 8 pm").
- mode "first": detect the document type from what they want; extract every field they mentioned.
- mode "answer": they are answering the question for "asked_field"; put the answer there (plus any other fields they mention).
- mode "correction": they are correcting an already recorded value; return only the corrected field(s).
- doc_type: keep the current doc_type unless the person clearly asks for a different kind of letter.
Document types and their fields:
"""


def _templates_for_prompt() -> str:
    return json.dumps({k: {"title": t["title_en"],
                           "fields": {f["key"]: f"{f['en']} ({f['kind']})" for f in t["fields"]}}
                       for k, t in T.TEMPLATES.items()}, ensure_ascii=False)


_NAME_RE = re.compile(r"(?:mera|meri|my|मेरा)\s+(?:poora\s+|pura\s+|full\s+)?(?:naam|name|नाम)\s+(?:is\s+|hai\s+|है\s+)?"
                      r"([A-Za-zऀ-ॿ]+(?:\s+[A-Za-zऀ-ॿ]+){0,2}?)(?=\s*(?:hai|है|,|\.|।|aur|and|$))",
                      re.IGNORECASE)
_NUM_AFTER = {"consumer_no": r"(?:meter|consumer|मीटर|कंज़्यूमर|उपभोक्ता)",
              "account_no": r"(?:account|khata|खाता|अकाउंट)",
              "phone": r"(?:phone|mobile|फ़ोन|फोन|मोबाइल)"}


def _rules_extract(doc_type: str, transcript: str) -> dict:
    """Small no-AI extraction for the first utterance: name and numbers after a keyword."""
    out = {}
    m = _NAME_RE.search(transcript)
    if m:
        out["name"] = m.group(1).strip().title() if m.group(1).isascii() else m.group(1).strip()
    keys = {f["key"] for f in T.field_defs(doc_type)}
    for key, kw in _NUM_AFTER.items():
        if key not in keys:
            continue
        mm = re.search(kw + r"\s*(?:number|no\.?|नंबर|संख्या)?\s*(?:hai|है|is|:)?\s*([0-9०-९a-zऀ-ॿ \-]{3,60})",
                       transcript, re.IGNORECASE)
        if mm:
            d = T.spoken_digits(mm.group(1))
            if len(d) >= 4:
                out[key] = d
    return out


_FIELD_HINTS = [("consumer_no", r"meter|consumer|मीटर|उपभोक्ता"), ("account_no", r"account|khata|खाता"),
                ("phone", r"phone|mobile|फ़ोन|फोन|मोबाइल"), ("name", r"naam|name|नाम"),
                ("address", r"pata|address|पता"), ("dates", r"tareekh|date|तारीख"), ("since", r"kab se|since"),
                ("police_station", r"thana|police station|थाना"), ("institution", r"school|office|college|स्कूल")]


def _rules_correction(doc_type: str, transcript: str) -> dict:
    keys = {f["key"] for f in T.field_defs(doc_type)}
    for key, pat in _FIELD_HINTS:
        if key in keys and re.search(pat, transcript, re.IGNORECASE):
            kind = T.field_def(doc_type, key)["kind"]
            rest = re.split(pat, transcript, maxsplit=1, flags=re.IGNORECASE)[-1]
            rest = re.sub(r"^\s*(number|no\.?|नंबर|hai|है|is|:)\s*", "", rest, flags=re.IGNORECASE)
            val = T.clean_answer(rest, kind, key)
            if kind in ("number", "phone") and not val.isdigit():
                continue
            if val:
                return {key: val}
    return {}


def _guard_numbers(doc_type: str, new: dict, transcript: str) -> tuple[dict, list[str]]:
    """Drop numeric values the person did not actually say (protects meter/account/phone numbers)."""
    said = T.spoken_digits(transcript)
    kept, dropped = {}, []
    for k, v in new.items():
        kind = (T.field_def(doc_type, k) or {}).get("kind")
        if kind in ("number", "phone"):
            d = re.sub(r"\D", "", T.normalise_digits(v))
            if not d or d not in said:
                dropped.append(k)
                continue
            v = d
        kept[k] = v
    return kept, dropped


@app.post("/api/understand")
async def understand(inp: UnderstandIn):
    transcript = (inp.transcript or "").strip()
    doc_type = inp.doc_type if inp.doc_type in T.TEMPLATES else None
    fields = dict(inp.fields or {})
    clarify, source, warnings = None, "rules", []
    new: dict = {}

    if transcript and sarvam.enabled:
        try:
            user = json.dumps({"mode": inp.mode, "asked_field": inp.asked_field, "doc_type": doc_type,
                               "current_fields": fields, "transcript": transcript}, ensure_ascii=False)
            j = await sarvam.chat_json(UNDERSTAND_SYSTEM + _templates_for_prompt(), user, max_tokens=700)
            dt = j.get("doc_type")
            if dt in T.TEMPLATES and (doc_type is None or inp.mode == "first"):
                doc_type = dt
            if doc_type:
                new = _clean_fields(doc_type, j.get("fields") or {})
                new, dropped = _guard_numbers(doc_type, new, transcript)
                if dropped:
                    warnings.append(f"ignored numbers not heard in the speech: {', '.join(dropped)}")
            clarify = j.get("clarify") or None
            source = "ai"
        except Exception as e:  # any AI problem: fall back to rules, never block the user
            log.warning("understand AI failed, using rules: %s", e)
            warnings.append("AI unavailable for this step; used basic rules")

    if source == "rules" and transcript:
        if doc_type is None:
            doc_type = T.detect_doc_type(transcript)
        if doc_type:
            if inp.mode == "answer" and inp.asked_field and T.field_def(doc_type, inp.asked_field):
                # If the answer clearly names a different field ("meter number ... hai"), treat it as that field.
                other = _rules_correction(doc_type, transcript)
                if other and inp.asked_field not in other:
                    new = other
                else:
                    f = T.field_def(doc_type, inp.asked_field)
                    new = {inp.asked_field: T.clean_answer(transcript, f["kind"], f["key"])}
            elif inp.mode == "correction":
                new = _rules_correction(doc_type, transcript)
            else:
                new = _rules_extract(doc_type, transcript)

    if not doc_type:
        return {"doc_type": None, "fields": fields, "changed": [], "missing": [], "next": None,
                "clarify": "Kaunsa letter likhna hai? Bijli-paani complaint, chhutti, RTI, police ya bank?",
                "clarify_hi": "कौन सा पत्र लिखना है? बिजली-पानी की शिकायत, छुट्टी, आरटीआई, पुलिस या बैंक?",
                "source": source, "warnings": warnings}

    changed = [k for k, v in new.items() if v and fields.get(k) != v]
    fields.update({k: v for k, v in new.items() if v})
    fields = _clean_fields(doc_type, fields)
    missing = T.missing_required(doc_type, fields)
    nxt = None
    if missing:
        f = T.field_def(doc_type, missing[0])
        nxt = {"key": f["key"], "ask": f["ask"], "ask_hi": f["ask_hi"], "kind": f["kind"]}
    return {"doc_type": doc_type, "fields": fields, "changed": changed, "missing": missing, "next": nxt,
            "clarify": clarify, "clarify_hi": None, "source": source, "warnings": warnings}


@app.post("/api/readback")
def readback(inp: ReadbackIn):
    doc = _check_doc(inp.doc_type)
    return T.readback(doc, _clean_fields(doc, inp.fields), inp.only)


# ---------------------------------------------------------------- drafting
DRAFT_SYSTEM = """You write formal letters for people in India from facts they spoke. Return ONLY a JSON object:
{"to_lines": ["To,", "...", "..."], "subject": "...", "salutation": "...", "body": ["paragraph", "..."], "closing": "...", "sign_lines": ["...", "..."]}
Rules:
- Use ONLY the facts given. Never add numbers, dates, names, amounts, laws, deadlines or promises that are not in the facts.
- If a fact the letter needs is missing, write a visible blank in square brackets, e.g. [phone number] or [फ़ोन नंबर].
- Body: 80-150 words in 2-4 short paragraphs, polite, clear and concise. Do NOT include a date line (the app adds it).
- Turn casual descriptions into formal language, but keep every specific detail.
- Hindi letters: formal Hindi in Devanagari; write names and places in Devanagari too. If the writer's gender is unknown, use forms like "चाहता/चाहती हूँ".
- English letters: formal Indian English.
Layout guide for this letter: """

DRAFT_GUIDE = {
    "utility": "To the Assistant Engineer of the electricity (or water, if the service is water) distribution office; use the 'office' fact if given. Subject mentions the consumer number. Describe the problem and since when, ask to restore supply soon, give the phone number. Sign: name, address, phone.",
    "leave": "To the recipient (default: The Principal) at the institution. If a parent/guardian name is given, the parent writes for their child. State the reason and ask for leave for the dates. Sign with the writer's name.",
    "rti": "To the Public Information Officer of the authority. Subject: Application for information under Section 6(1) of the Right to Information Act, 2005. List the information sought as numbered points (and the time period if given). Include this fee line with blanks: 'The application fee of Rs. [amount] has been paid as per the applicable rules by [mode of payment].' Ask for the information within the time limit set by the Act. Sign as applicant with name and address (and phone if given).",
    "police": "To the Station House Officer of the named police station. A complaint letter (not an FIR): what happened, when and where; request necessary action; say you can give more information. Sign: name, address, phone.",
    "bank": "To the Branch Manager of the bank and branch. Subject mentions the account number. State the request clearly (and details). Sign: name, phone.",
}

EDIT_SYSTEM = """You revise a formal letter following the person's spoken instruction (Hindi, Hinglish or English).
Return ONLY a JSON object: {"letter": {"to_lines": [...], "subject": "...", "salutation": "...", "body": [...], "closing": "...", "sign_lines": [...]}, "lang": "en" or "hi", "summary": "one short sentence in Roman Hinglish saying what you changed"}
Rules: change only what the instruction asks; keep every fact; never invent facts, numbers or dates unless the instruction itself states them; if asked to switch language, rewrite the whole letter in that language (Hindi = Devanagari) and set "lang". Never include a date line."""

_RTI_NUMBERS = {"2005", "6", "1"}


def _digit_runs(text: str) -> list[str]:
    return re.findall(r"\d+", T.normalise_digits(text))


def _letter_strings(letter: dict) -> list[str]:
    out = [letter.get("subject", ""), letter.get("salutation", ""), letter.get("closing", "")]
    for k in ("to_lines", "body", "sign_lines"):
        out += [str(x) for x in letter.get(k, []) or []]
    return out


def _invented_numbers(letter: dict, allowed_text: str) -> list[str]:
    allowed_runs = set(_digit_runs(allowed_text)) | _RTI_NUMBERS
    allowed_blob = "".join(_digit_runs(allowed_text))
    bad = []
    for s in _letter_strings(letter):
        for run in _digit_runs(s):
            if run not in allowed_runs and run not in allowed_blob:
                bad.append(run)
    return bad


def _valid_letter(j) -> dict | None:
    if not isinstance(j, dict):
        return None
    try:
        letter = {"to_lines": [str(x) for x in j["to_lines"]], "subject": str(j["subject"]),
                  "salutation": str(j["salutation"]), "body": [str(x) for x in j["body"]],
                  "closing": str(j["closing"]), "sign_lines": [str(x) for x in j["sign_lines"]]}
    except (KeyError, TypeError):
        return None
    if not letter["body"] or not letter["subject"]:
        return None
    return letter


def _facts(doc_type: str, fields: dict) -> dict:
    return {f["en"]: fields.get(f["key"], "") or "(not given)" for f in T.field_defs(doc_type)}


@app.post("/api/draft")
async def draft(inp: DraftIn):
    doc = _check_doc(inp.doc_type)
    lang = "hi" if inp.lang == "hi" else "en"
    fields = _clean_fields(doc, inp.fields)
    safe = T.template_letter(doc, fields, lang)
    warnings, source, letter = [], "template", safe
    if sarvam.enabled:
        try:
            user = json.dumps({"document": T.TEMPLATES[doc]["title_en"], "language": "Hindi" if lang == "hi" else "English",
                               "facts": _facts(doc, fields)}, ensure_ascii=False)
            j = await sarvam.chat_json(DRAFT_SYSTEM + DRAFT_GUIDE[doc], user, max_tokens=1400)
            cand = _valid_letter(j)
            if cand is None:
                warnings.append("AI draft had the wrong shape; showing the safe template letter")
            else:
                allowed = json.dumps(fields, ensure_ascii=False) + " " + T.letter_text(safe, lang)
                bad = _invented_numbers(cand, allowed)
                if bad:
                    warnings.append(f"AI draft contained numbers you did not say ({', '.join(bad[:3])}); "
                                    "showing the safe template letter instead")
                else:
                    letter, source = cand, "ai"
        except Exception as e:
            log.warning("draft AI failed: %s", e)
            warnings.append("AI unavailable; showing the template letter")
    letter = {**letter, "date": T.today_str(lang)}
    return {"letter": letter, "text": T.letter_text(letter, lang), "lang": lang, "source": source, "warnings": warnings}


_TO_HI = re.compile(r"hindi|हिंदी|हिन्दी", re.IGNORECASE)
_TO_EN = re.compile(r"english|angrezi|angrezee|इंग्लिश|अंग्रेज़ी|अंग्रेजी", re.IGNORECASE)


@app.post("/api/edit")
async def edit(inp: EditIn):
    doc = _check_doc(inp.doc_type)
    fields = _clean_fields(doc, inp.fields)
    instr = (inp.instruction or "").strip()
    if not instr:
        raise HTTPException(400, "empty instruction")
    want_lang = "hi" if _TO_HI.search(instr) else "en" if _TO_EN.search(instr) else None

    if sarvam.enabled:
        try:
            user = json.dumps({"instruction": instr, "current_language": inp.lang, "letter": inp.letter,
                               "facts": _facts(doc, fields)}, ensure_ascii=False)
            j = await sarvam.chat_json(EDIT_SYSTEM, user, max_tokens=1400)
            cand = _valid_letter(j.get("letter"))
            lang = j.get("lang") if j.get("lang") in ("en", "hi") else (want_lang or inp.lang)
            if cand:
                allowed = (json.dumps(fields, ensure_ascii=False) + " " + instr + " "
                           + T.letter_text(inp.letter if _valid_letter(inp.letter) else T.template_letter(doc, fields, lang), lang)
                           + " " + T.letter_text(T.template_letter(doc, fields, lang), lang))
                bad = _invented_numbers(cand, allowed)
                if not bad:
                    cand["date"] = T.today_str(lang)
                    return {"letter": cand, "text": T.letter_text(cand, lang), "lang": lang, "source": "ai",
                            "summary": str(j.get("summary") or "Letter badal diya."), "warnings": []}
                log.warning("edit introduced numbers %s; rejected", bad)
        except Exception as e:
            log.warning("edit AI failed: %s", e)

    if want_lang:  # basic mode (or AI failed): language switch still works
        r = await draft(DraftIn(doc_type=doc, fields=fields, lang=want_lang))
        r["summary"] = "Hindi mein kar diya." if want_lang == "hi" else "English mein kar diya."
        return r
    return JSONResponse(status_code=200, content={
        "letter": inp.letter, "text": T.letter_text(inp.letter, inp.lang) if _valid_letter(inp.letter) else "",
        "lang": inp.lang, "source": "none", "warnings": ["voice editing needs the AI key; you can switch language "
                                                         "by voice or edit the text directly"],
        "summary": "Yeh badlav abhi AI key ke bina nahi ho sakta. Aap text ko seedhe edit kar sakte hain."})


# ---------------------------------------------------------------- text-to-speech
@app.post("/api/tts")
async def tts(inp: TtsIn):
    if not sarvam.enabled:
        raise HTTPException(503, "key not set: SARVAM_API_KEY is needed for the Sarvam voice")
    text = (inp.text or "").strip()
    if not text:
        raise HTTPException(400, "empty text")
    lang = inp.lang if inp.lang in ("hi-IN", "en-IN") else "hi-IN"
    try:
        audios = await sarvam.speak(text[:6000], lang)
    except SarvamError as e:
        log.warning("tts: %s", e)
        raise HTTPException(502, str(e))
    return {"audios": audios, "mime": "audio/wav"}


# ---------------------------------------------------------------- frontend
@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/", StaticFiles(directory=FRONTEND), name="static")
