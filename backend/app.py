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
{"doc_type": one of "utility", "leave", "rti", "police", "bank", or null (a plain string, exactly one of these ids),
 "fields": {"<field_key>": "<value>", ...} (a flat object; keys are the field keys listed below, values are plain strings),
 "clarify": null or one short polite question in Roman Hinglish when two readings of a name/place/number are equally likely,
 "clarify_hi": null or the same question in Hindi (Devanagari)}
Example: {"doc_type": "utility", "fields": {"name": "Ramesh Kumar", "since": "the last 4 days", "problem": "No electricity supply at home"}, "clarify": null, "clarify_hi": null}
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


def _norm_key(k) -> str:
    return re.sub(r"[\s\-/.()]+", "_", str(k).strip().lower()).strip("_")


# Names the model has used, or may use, for Steno's fields and letter types.
_FIELD_ALIASES = [  # (alias, field key); the first one that exists for the letter type wins
    ("full_name", "name"), ("applicant_name", "name"), ("complainant_name", "name"), ("your_name", "name"),
    ("student_name", "name"), ("employee_name", "name"), ("naam", "name"), ("consumer_number", "consumer_no"),
    ("consumer_no", "consumer_no"), ("meter_number", "consumer_no"), ("meter_no", "consumer_no"),
    ("meter", "consumer_no"), ("consumer_id", "consumer_no"), ("ca_number", "consumer_no"),
    ("account_number", "account_no"), ("account", "account_no"), ("khata_number", "account_no"),
    ("phone_number", "phone"), ("mobile", "phone"), ("mobile_number", "phone"), ("contact", "phone"),
    ("contact_number", "phone"), ("mobile_no", "phone"), ("phone_no", "phone"), ("residence", "address"),
    ("location_address", "address"), ("pata", "address"), ("issue", "problem"), ("complaint", "problem"),
    ("problem_description", "problem"), ("description", "problem"), ("since_when", "since"), ("duration", "since"),
    ("start_date", "since"), ("school", "institution"), ("office_name", "institution"),
    ("school_or_office", "institution"), ("class", "class_or_role"), ("designation", "class_or_role"),
    ("role", "class_or_role"), ("leave_dates", "dates"), ("date", "dates"), ("from_to", "dates"),
    ("leave_reason", "reason"), ("parent", "parent_name"), ("guardian", "parent_name"),
    ("guardian_name", "parent_name"), ("to", "recipient"), ("addressed_to", "recipient"),
    ("department", "authority"), ("public_authority", "authority"), ("information_sought", "information"),
    ("time_period", "period"), ("station", "police_station"), ("thana", "police_station"),
    ("what_happened", "incident"), ("incident_details", "incident"), ("date_time", "when"), ("time", "when"),
    ("location", "place"), ("where", "place"), ("bank", "bank_branch"), ("branch", "bank_branch"),
    ("bank_name", "bank_branch"), ("request_type", "request"), ("service_type", "service"),
    ("date", "when"), ("description", "incident"), ("description", "details"), ("details", "incident"),
    ("details", "details"), ("date", "since"), ("dates", "since"), ("problem_details", "problem"),
]
_DOC_KEYS = ("doc_type", "document_type", "letter_type", "type", "document", "doc", "category")


def _scalar(v) -> str:
    """A field value as text: unwraps {"value": ...}, joins lists, drops null-like strings."""
    if isinstance(v, dict):
        for k in ("value", "text", "answer", "val"):
            if k in v:
                return _scalar(v[k])
        return ""
    if isinstance(v, (list, tuple)):
        return ", ".join(s for s in (_scalar(x) for x in v) if s)
    if v is None or isinstance(v, bool):
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("null", "none", "n/a", "na", "unknown", "not given", "(not given)", "-") else s


def _ai_doc_type(j) -> str | None:
    """The letter type from a model reply. Accepts "utility", {"id": "utility"}, a title such as
    "Electricity complaint" or "बिजली की शिकायत", or anything with the usual keywords."""
    if not isinstance(j, dict):
        return None
    for k in _DOC_KEYS:
        if k in j and j[k]:
            v = j[k]
            cands = [v.get(x) for x in ("id", "key", "value", "type", "name", "title", "label")] if isinstance(v, dict) \
                else [v]
            for c in cands:
                if not isinstance(c, str) or not c.strip():
                    continue
                c0 = _norm_key(c)
                if c0 in T.TEMPLATES:
                    return c0
                for doc, t in T.TEMPLATES.items():
                    if c.strip().lower() in (t["title_en"].lower(), t["title_hi"], t["chip"].lower()):
                        return doc
                found = T.detect_doc_type(c.replace("_", " "))
                if found:
                    return found
    for doc in T.TEMPLATES:                                   # {"utility": {...fields...}}
        if isinstance(j.get(doc), dict):
            return doc
    return None


def _field_lookup(doc_type: str) -> dict:
    look = {}
    for f in T.field_defs(doc_type):
        look[_norm_key(f["key"])] = f["key"]
        look[_norm_key(f["en"])] = f["key"]
        look[f["hi"].strip()] = f["key"]
        look[_norm_key(f["hi"])] = f["key"]
        for part in re.split(r"/", f["en"]) + re.split(r"/", f["hi"]):
            if part.strip():
                look.setdefault(_norm_key(part), f["key"])
                look.setdefault(part.strip(), f["key"])
    keys = {f["key"] for f in T.field_defs(doc_type)}
    for alias, key in _FIELD_ALIASES:
        if key in keys:
            look.setdefault(alias, key)
    return look


def _ai_fields(j, doc_type: str) -> dict:
    """Field values from a model reply, whatever shape it came in: {"fields": {...}}, labels or Hindi labels
    as keys, {"value": ...} values, a list of {"key"/"field"/"name", "value"} items, fields nested under the
    letter type, or fields at the top level."""
    if not isinstance(j, dict):
        return {}
    look = _field_lookup(doc_type)
    raw = j.get("fields")
    if raw is None:
        raw = j.get("extracted_fields") or j.get("data") or j.get("details_extracted")
    if isinstance(raw, dict) and isinstance(raw.get(doc_type), dict):
        raw = raw[doc_type]
    if raw is None and isinstance(j.get(doc_type), dict):
        raw = j[doc_type]
    if raw is None:
        raw = {k: v for k, v in j.items() if k not in _DOC_KEYS and k not in ("clarify", "clarify_hi")}
    pairs = []
    if isinstance(raw, dict):
        pairs = list(raw.items())
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                k = next((it[x] for x in ("key", "field", "name", "label", "id") if isinstance(it.get(x), str)), None)
                if k is not None and any(x in it for x in ("value", "answer", "text")):
                    pairs.append((k, it.get("value", it.get("answer", it.get("text")))))
                else:                                              # [{"name": "Ramesh"}, {"phone": "98..."}]
                    pairs.extend(it.items())
    out = {}
    for k, v in pairs:
        key = look.get(_norm_key(k)) or look.get(str(k).strip())
        val = _scalar(v)
        if key and val and key not in out:
            out[key] = val
    return out


def _ai_text(j, key: str) -> str | None:
    v = j.get(key) if isinstance(j, dict) else None
    v = _scalar(v) if not isinstance(v, str) else v.strip()
    return v if v and v.lower() not in ("null", "none", "false") else None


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
    clarify = clarify_hi = None
    source, warnings, warnings_hi = "rules", [], []
    new: dict = {}

    if transcript and sarvam.enabled:
        try:
            user = json.dumps({"mode": inp.mode, "asked_field": inp.asked_field, "doc_type": doc_type,
                               "current_fields": fields, "transcript": transcript}, ensure_ascii=False)
            j = await sarvam.chat_json(UNDERSTAND_SYSTEM + _templates_for_prompt(), user, max_tokens=700)
            dt = _ai_doc_type(j)
            if dt and (doc_type is None or inp.mode == "first"):
                doc_type = dt
            if doc_type:
                new = _clean_fields(doc_type, _ai_fields(j, doc_type))
                new, dropped = _guard_numbers(doc_type, new, transcript)
                if dropped:
                    warnings.append(f"ignored numbers not heard in the speech: {', '.join(dropped)}")
                    warnings_hi.append("जो नंबर बोले नहीं गए, उन्हें छोड़ दिया: "
                                       + ", ".join(T.field_def(doc_type, k)["hi"] for k in dropped))
            clarify, clarify_hi = _ai_text(j, "clarify"), _ai_text(j, "clarify_hi")
            if doc_type and (new or clarify or inp.mode == "first" and dt):
                source = "ai"
            else:
                log.warning("understand: AI reply had nothing usable, adding basic rules. Reply: %s",
                            json.dumps(j, ensure_ascii=False)[:800])
                source = "ai+rules"
        except Exception as e:  # any AI problem: fall back to rules, never block the user
            log.warning("understand AI failed, using rules: %s", e)
            warnings.append("AI unavailable for this step; used basic rules")
            warnings_hi.append("इस बार AI नहीं चला, इसलिए सीधे नियमों से भरा")

    # Basic rules: without a key, when the AI failed, and also when the AI found no fields, so an answer is
    # never lost. AI values always win over rule values.
    if transcript and (source != "ai" or not new and not clarify):
        if doc_type is None:
            doc_type = T.detect_doc_type(transcript)
        if doc_type:
            ruled: dict = {}
            if inp.mode == "answer" and inp.asked_field and T.field_def(doc_type, inp.asked_field):
                # If the answer clearly names a different field ("meter number ... hai"), treat it as that field.
                other = _rules_correction(doc_type, transcript)
                if other and inp.asked_field not in other:
                    ruled = other
                else:
                    f = T.field_def(doc_type, inp.asked_field)
                    ruled = {inp.asked_field: T.clean_answer(transcript, f["kind"], f["key"])}
            elif inp.mode == "correction":
                ruled = _rules_correction(doc_type, transcript)
            else:
                ruled = _rules_extract(doc_type, transcript)
            new = {**ruled, **new}

    if not doc_type:
        return {"doc_type": None, "fields": fields, "changed": [], "missing": [], "next": None,
                "clarify": "Kaunsa letter likhna hai? Bijli-paani complaint, chhutti, RTI, police ya bank?",
                "clarify_hi": "कौन सा पत्र लिखना है? बिजली-पानी की शिकायत, छुट्टी, आरटीआई, पुलिस या बैंक?",
                "source": source, "warnings": warnings, "warnings_hi": warnings_hi}

    changed = [k for k, v in new.items() if v and fields.get(k) != v]
    fields.update({k: v for k, v in new.items() if v})
    fields = _clean_fields(doc_type, fields)
    missing = T.missing_required(doc_type, fields)
    nxt = None
    if missing:
        f = T.field_def(doc_type, missing[0])
        nxt = {"key": f["key"], "ask": f["ask"], "ask_hi": f["ask_hi"], "kind": f["kind"]}
    return {"doc_type": doc_type, "fields": fields, "changed": changed, "missing": missing, "next": nxt,
            "clarify": clarify, "clarify_hi": clarify_hi or clarify, "source": source, "warnings": warnings,
            "warnings_hi": warnings_hi}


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
Return ONLY a JSON object: {"letter": {"to_lines": [...], "subject": "...", "salutation": "...", "body": [...], "closing": "...", "sign_lines": [...]}, "lang": "en" or "hi", "summary": "one short sentence in Roman Hinglish saying what you changed", "summary_hi": "the same sentence in Hindi (Devanagari)"}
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


def _lines(v, split_on=r"\n+") -> list[str]:
    """A list of non-empty strings from a list, or from one string split into lines (or paragraphs)."""
    if isinstance(v, str):
        return [x.strip() for x in re.split(split_on, v) if x.strip()]
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if x is not None and str(x).strip()]
    return []


def _valid_letter(j) -> dict | None:
    """A letter from a model reply, or None. Accepts {"letter": {...}} and bodies or address lines given as
    one string instead of a list."""
    if isinstance(j, dict) and isinstance(j.get("letter"), dict):
        j = j["letter"]
    if not isinstance(j, dict):
        return None
    letter = {"to_lines": _lines(j.get("to_lines")), "subject": _scalar(j.get("subject")),
              "salutation": _scalar(j.get("salutation")), "body": _lines(j.get("body"), r"\n\s*\n|\n"),
              "closing": _scalar(j.get("closing")), "sign_lines": _lines(j.get("sign_lines"))}
    if not letter["body"] or not letter["subject"] or not letter["to_lines"] or not letter["sign_lines"]:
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
    warnings, warnings_hi, source, letter = [], [], "template", safe
    if sarvam.enabled:
        try:
            user = json.dumps({"document": T.TEMPLATES[doc]["title_en"], "language": "Hindi" if lang == "hi" else "English",
                               "facts": _facts(doc, fields)}, ensure_ascii=False)
            j = await sarvam.chat_json(DRAFT_SYSTEM + DRAFT_GUIDE[doc], user, max_tokens=1400)
            cand = _valid_letter(j)
            if cand is None:
                log.warning("draft: AI letter had the wrong shape. Reply: %s", json.dumps(j, ensure_ascii=False)[:800])
                warnings.append("AI draft had the wrong shape; showing the safe template letter")
                warnings_hi.append("AI का पत्र ठीक नहीं बना, इसलिए सुरक्षित नमूना पत्र दिखा रहे हैं")
            else:
                allowed = json.dumps(fields, ensure_ascii=False) + " " + T.letter_text(safe, lang)
                bad = _invented_numbers(cand, allowed)
                if bad:
                    warnings.append(f"AI draft contained numbers you did not say ({', '.join(bad[:3])}); "
                                    "showing the safe template letter instead")
                    warnings_hi.append(f"AI के पत्र में ऐसे नंबर थे जो आपने नहीं बोले ({', '.join(bad[:3])}), "
                                       "इसलिए सुरक्षित नमूना पत्र दिखा रहे हैं")
                else:
                    letter, source = cand, "ai"
        except Exception as e:
            log.warning("draft AI failed: %s", e)
            warnings.append("AI unavailable; showing the template letter")
            warnings_hi.append("AI अभी उपलब्ध नहीं, इसलिए नमूना पत्र दिखा रहे हैं")
    letter = {**letter, "date": T.today_str(lang)}
    return {"letter": letter, "text": T.letter_text(letter, lang), "lang": lang, "source": source,
            "warnings": warnings, "warnings_hi": warnings_hi}


def _is_hindi(letter: dict) -> bool:
    text = " ".join(_letter_strings(letter))
    return len(re.findall(r"[\u0900-\u097F]", text)) > len(re.findall(r"[A-Za-z]", text))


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
            cand = _valid_letter(j)
            lang = j.get("lang") if j.get("lang") in ("en", "hi") else (want_lang or inp.lang)
            if cand and want_lang and (lang != want_lang or _is_hindi(cand) != (want_lang == "hi")):
                log.warning("edit: asked for %s but the AI letter is not in it; redrafting instead", want_lang)
                cand = None
            if cand:
                allowed = (json.dumps(fields, ensure_ascii=False) + " " + instr + " "
                           + T.letter_text(inp.letter if _valid_letter(inp.letter) else T.template_letter(doc, fields, lang), lang)
                           + " " + T.letter_text(T.template_letter(doc, fields, lang), lang))
                bad = _invented_numbers(cand, allowed)
                if not bad:
                    cand["date"] = T.today_str(lang)
                    summary = _ai_text(j, "summary") or "Letter badal diya."
                    return {"letter": cand, "text": T.letter_text(cand, lang), "lang": lang, "source": "ai",
                            "summary": summary, "summary_hi": _ai_text(j, "summary_hi") or "पत्र बदल दिया।",
                            "warnings": [], "warnings_hi": []}
                log.warning("edit introduced numbers %s; rejected", bad)
        except Exception as e:
            log.warning("edit AI failed: %s", e)

    if want_lang:  # basic mode (or AI failed): language switch still works
        r = await draft(DraftIn(doc_type=doc, fields=fields, lang=want_lang))
        r["summary"] = "Hindi mein kar diya." if want_lang == "hi" else "English mein kar diya."
        r["summary_hi"] = "हिंदी में कर दिया।" if want_lang == "hi" else "अंग्रेज़ी में कर दिया।"
        return r
    return JSONResponse(status_code=200, content={
        "letter": inp.letter, "text": T.letter_text(inp.letter, inp.lang) if _valid_letter(inp.letter) else "",
        "lang": inp.lang, "source": "none", "warnings": ["voice editing needs the AI key; you can switch language "
                                                         "by voice or edit the text directly"],
        "warnings_hi": ["बोलकर बदलाव के लिए AI key चाहिए। भाषा बोलकर बदल सकते हैं, या पत्र को सीधे एडिट कर सकते हैं"],
        "summary": "Yeh badlav abhi AI key ke bina nahi ho sakta. Aap text ko seedhe edit kar sakte hain.",
        "summary_hi": "यह बदलाव अभी AI key के बिना नहीं हो सकता। आप पत्र को सीधे एडिट कर सकते हैं।"})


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
