"""Letter templates for Steno: fields, spoken questions, and template-based letters (used without an AI key,
and as the safe fallback when the AI draft fails a check)."""
from __future__ import annotations

import datetime as _dt
import re

# Each field: key, labels, question (display in Roman Hinglish + speak in Devanagari for the TTS voice),
# kind (text | number | phone | date), required, critical (read back before drafting).
TEMPLATES: dict[str, dict] = {
    "utility": {
        "title_en": "Electricity / water complaint",
        "title_hi": "बिजली / पानी की शिकायत",
        "chip": "Bijli / Paani",
        "chip_hi": "बिजली / पानी",
        "keywords": ["bijli", "bijlee", "electricity", "light", "current", "power", "meter", "transformer",
                     "paani", "pani", "water", "nal", "tanker", "supply",
                     "बिजली", "लाइट", "करंट", "मीटर", "पानी", "नल", "सप्लाई"],
        "fields": [
            {"key": "name", "en": "Name", "hi": "नाम", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka poora naam kya hai?", "ask_hi": "आपका पूरा नाम क्या है?"},
            {"key": "address", "en": "Address", "hi": "पता", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka pata kya hai? Mohalla aur shahar boliye.", "ask_hi": "आपका पता क्या है? मोहल्ला और शहर बोलिए।"},
            {"key": "service", "en": "Service", "hi": "सेवा", "kind": "text", "required": False, "critical": False,
             "ask": "Bijli ki problem hai ya paani ki?", "ask_hi": "बिजली की समस्या है या पानी की?"},
            {"key": "consumer_no", "en": "Meter / consumer no.", "hi": "मीटर / उपभोक्ता संख्या", "kind": "number",
             "required": True, "critical": True,
             "ask": "Aapka meter ya consumer number kya hai? Number ek-ek karke boliye.",
             "ask_hi": "आपका मीटर या कंज़्यूमर नंबर क्या है? नंबर एक-एक करके बोलिए।"},
            {"key": "problem", "en": "Problem", "hi": "समस्या", "kind": "text", "required": True, "critical": False,
             "ask": "Problem kya hai? Thoda detail mein boliye.", "ask_hi": "समस्या क्या है? थोड़ा विस्तार से बोलिए।"},
            {"key": "since", "en": "Since when", "hi": "कब से", "kind": "date", "required": True, "critical": True,
             "ask": "Yeh problem kab se hai?", "ask_hi": "यह समस्या कब से है?"},
            {"key": "phone", "en": "Phone", "hi": "फ़ोन", "kind": "phone", "required": True, "critical": True,
             "ask": "Aapka phone number kya hai? Number ek-ek karke boliye.",
             "ask_hi": "आपका फ़ोन नंबर क्या है? नंबर एक-एक करके बोलिए।"},
            {"key": "office", "en": "Office", "hi": "कार्यालय", "kind": "text", "required": False, "critical": False,
             "ask": "Kis office ko bhejna hai?", "ask_hi": "किस कार्यालय को भेजना है?"},
        ],
    },
    "leave": {
        "title_en": "Leave application",
        "title_hi": "छुट्टी का आवेदन",
        "chip": "Chhutti",
        "chip_hi": "छुट्टी",
        "keywords": ["chutti", "chhutti", "chhuti", "leave", "absent", "holiday", "छुट्टी", "अवकाश"],
        "fields": [
            {"key": "name", "en": "Name", "hi": "नाम", "kind": "text", "required": True, "critical": True,
             "ask": "Kiske liye chhutti chahiye? Poora naam boliye.", "ask_hi": "किसके लिए छुट्टी चाहिए? पूरा नाम बोलिए।"},
            {"key": "class_or_role", "en": "Class / designation", "hi": "कक्षा / पद", "kind": "text", "required": False,
             "critical": False, "ask": "Class ya designation kya hai?", "ask_hi": "कक्षा या पद क्या है?"},
            {"key": "institution", "en": "School / office", "hi": "स्कूल / कार्यालय", "kind": "text", "required": True,
             "critical": True, "ask": "School ya office ka naam kya hai?", "ask_hi": "स्कूल या ऑफ़िस का नाम क्या है?"},
            {"key": "recipient", "en": "Addressed to", "hi": "किसे", "kind": "text", "required": False, "critical": False,
             "ask": "Letter kisko likhna hai? Jaise Principal ya Manager.",
             "ask_hi": "पत्र किसे लिखना है? जैसे प्रिंसिपल या मैनेजर।"},
            {"key": "reason", "en": "Reason", "hi": "कारण", "kind": "text", "required": True, "critical": False,
             "ask": "Chhutti kyun chahiye?", "ask_hi": "छुट्टी क्यों चाहिए?"},
            {"key": "dates", "en": "Dates", "hi": "तारीख़", "kind": "date", "required": True, "critical": True,
             "ask": "Kis tareekh se kis tareekh tak chhutti chahiye?",
             "ask_hi": "किस तारीख़ से किस तारीख़ तक छुट्टी चाहिए?"},
            {"key": "parent_name", "en": "Parent / guardian", "hi": "अभिभावक", "kind": "text", "required": False,
             "critical": False, "ask": "Parent ka naam?", "ask_hi": "अभिभावक का नाम?"},
        ],
    },
    "rti": {
        "title_en": "RTI application",
        "title_hi": "सूचना का अधिकार (RTI) आवेदन",
        "chip": "RTI",
        "chip_hi": "आरटीआई",
        "keywords": ["rti", "r t i", "jaankari", "jankari", "information", "soochna", "suchna",
                     "आरटीआई", "सूचना", "जानकारी"],
        "fields": [
            {"key": "name", "en": "Name", "hi": "नाम", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka poora naam kya hai?", "ask_hi": "आपका पूरा नाम क्या है?"},
            {"key": "address", "en": "Address", "hi": "पता", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka pata kya hai?", "ask_hi": "आपका पता क्या है?"},
            {"key": "authority", "en": "Department / office", "hi": "विभाग / कार्यालय", "kind": "text",
             "required": True, "critical": True,
             "ask": "Kis department ya office se jaankari chahiye?",
             "ask_hi": "किस विभाग या कार्यालय से जानकारी चाहिए?"},
            {"key": "information", "en": "Information sought", "hi": "माँगी गई सूचना", "kind": "text",
             "required": True, "critical": False,
             "ask": "Aapko kya jaankari chahiye? Saaf saaf boliye.", "ask_hi": "आपको क्या जानकारी चाहिए? साफ़-साफ़ बोलिए।"},
            {"key": "period", "en": "Time period", "hi": "अवधि", "kind": "date", "required": False, "critical": False,
             "ask": "Kis samay ki jaankari chahiye?", "ask_hi": "किस समय की जानकारी चाहिए?"},
            {"key": "phone", "en": "Phone", "hi": "फ़ोन", "kind": "phone", "required": False, "critical": True,
             "ask": "Aapka phone number kya hai? Number ek-ek karke boliye.",
             "ask_hi": "आपका फ़ोन नंबर क्या है? नंबर एक-एक करके बोलिए।"},
        ],
    },
    "police": {
        "title_en": "Police complaint letter (not an FIR)",
        "title_hi": "पुलिस शिकायत पत्र (FIR नहीं)",
        "chip": "Police",
        "chip_hi": "पुलिस",
        "keywords": ["police", "thana", "thane", "chori", "stolen", "theft", "lost", "gum", "kho gaya", "kho gayi",
                     "complaint police", "पुलिस", "थाना", "थाने", "चोरी", "गुम", "खो"],
        "fields": [
            {"key": "name", "en": "Name", "hi": "नाम", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka poora naam kya hai?", "ask_hi": "आपका पूरा नाम क्या है?"},
            {"key": "address", "en": "Address", "hi": "पता", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka pata kya hai?", "ask_hi": "आपका पता क्या है?"},
            {"key": "police_station", "en": "Police station", "hi": "थाना", "kind": "text", "required": True,
             "critical": True, "ask": "Kaunse police station ko likhna hai?", "ask_hi": "किस थाने को लिखना है?"},
            {"key": "incident", "en": "What happened", "hi": "क्या हुआ", "kind": "text", "required": True,
             "critical": False, "ask": "Kya hua? Thoda detail mein boliye.", "ask_hi": "क्या हुआ? थोड़ा विस्तार से बोलिए।"},
            {"key": "when", "en": "When", "hi": "कब", "kind": "date", "required": True, "critical": True,
             "ask": "Yeh kab hua? Tareekh aur samay boliye.", "ask_hi": "यह कब हुआ? तारीख़ और समय बोलिए।"},
            {"key": "place", "en": "Where", "hi": "कहाँ", "kind": "text", "required": True, "critical": True,
             "ask": "Yeh kahan hua?", "ask_hi": "यह कहाँ हुआ?"},
            {"key": "phone", "en": "Phone", "hi": "फ़ोन", "kind": "phone", "required": True, "critical": True,
             "ask": "Aapka phone number kya hai? Number ek-ek karke boliye.",
             "ask_hi": "आपका फ़ोन नंबर क्या है? नंबर एक-एक करके बोलिए।"},
        ],
    },
    "bank": {
        "title_en": "Request letter to bank",
        "title_hi": "बैंक को अनुरोध पत्र",
        "chip": "Bank",
        "chip_hi": "बैंक",
        "keywords": ["bank", "khata", "account", "cheque", "check book", "chequebook", "passbook", "statement",
                     "atm", "kyc", "बैंक", "खाता", "चेक", "पासबुक", "स्टेटमेंट"],
        "fields": [
            {"key": "name", "en": "Name", "hi": "नाम", "kind": "text", "required": True, "critical": True,
             "ask": "Aapka poora naam kya hai?", "ask_hi": "आपका पूरा नाम क्या है?"},
            {"key": "bank_branch", "en": "Bank and branch", "hi": "बैंक और शाखा", "kind": "text", "required": True,
             "critical": True, "ask": "Kaunsa bank aur kaunsi branch?", "ask_hi": "कौन सा बैंक और कौन सी शाखा?"},
            {"key": "account_no", "en": "Account no.", "hi": "खाता संख्या", "kind": "number", "required": True,
             "critical": True, "ask": "Aapka account number kya hai? Ek-ek karke boliye.",
             "ask_hi": "आपका खाता नंबर क्या है? एक-एक करके बोलिए।"},
            {"key": "request", "en": "Request", "hi": "अनुरोध", "kind": "text", "required": True, "critical": False,
             "ask": "Bank se kya chahiye? Jaise cheque book, statement ya address change.",
             "ask_hi": "बैंक से क्या चाहिए? जैसे चेक बुक, स्टेटमेंट या पता बदलना।"},
            {"key": "details", "en": "Details", "hi": "विवरण", "kind": "text", "required": False, "critical": False,
             "ask": "Aur koi detail?", "ask_hi": "और कोई विवरण?"},
            {"key": "phone", "en": "Phone", "hi": "फ़ोन", "kind": "phone", "required": True, "critical": True,
             "ask": "Aapka phone number kya hai? Number ek-ek karke boliye.",
             "ask_hi": "आपका फ़ोन नंबर क्या है? नंबर एक-एक करके बोलिए।"},
        ],
    },
}

DOC_TYPES = list(TEMPLATES)


def field_defs(doc_type: str) -> list[dict]:
    return TEMPLATES[doc_type]["fields"]


def field_def(doc_type: str, key: str) -> dict | None:
    return next((f for f in field_defs(doc_type) if f["key"] == key), None)


def missing_required(doc_type: str, fields: dict) -> list[str]:
    return [f["key"] for f in field_defs(doc_type) if f["required"] and not str(fields.get(f["key"], "")).strip()]


def public_templates() -> list[dict]:
    """Template info the browser needs (no keywords)."""
    return [{"id": k, "title_en": t["title_en"], "title_hi": t["title_hi"], "chip": t["chip"], "chip_hi": t["chip_hi"],
             "fields": t["fields"]} for k, t in TEMPLATES.items()]


# ---------------------------------------------------------------- doc-type detection (no AI)
def detect_doc_type(text: str) -> str | None:
    t = " " + text.lower() + " "
    best, best_score = None, 0
    for k, tpl in TEMPLATES.items():
        score = sum(1 for kw in tpl["keywords"] if re.search(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])", t))
        if score > best_score:
            best, best_score = k, score
    return best


# ---------------------------------------------------------------- numbers spoken as words
_DIGIT_WORDS = {
    # English
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9",
    # Hindi in Roman script (common spellings)
    "shunya": "0", "shoonya": "0", "sunya": "0", "ek": "1", "do": "2", "teen": "3", "tin": "3", "char": "4",
    "chaar": "4", "panch": "5", "paanch": "5", "pach": "5", "chhe": "6", "chhah": "6", "che": "6", "chah": "6",
    "cheh": "6", "saat": "7", "sat": "7", "aath": "8", "ath": "8", "nau": "9",
    # Hindi in Devanagari
    "शून्य": "0", "ज़ीरो": "0", "जीरो": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पांच": "5", "पाँच": "5",
    "छह": "6", "छः": "6", "छे": "6", "सात": "7", "आठ": "8", "नौ": "9",
}
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_REPEAT = {"double": 2, "triple": 3, "डबल": 2, "ट्रिपल": 3}


def spoken_digits(text: str) -> str:
    """'chaar chaar saat ek, do zero nau teen' -> '44712093'. Keeps digits already written as digits,
    understands 'double 5'. Used for meter, account and phone numbers, which people say digit by digit."""
    t = text.translate(_DEVANAGARI_DIGITS).lower()
    tokens = re.findall(r"[0-9]+|[a-z]+|[ऀ-ॿ]+", t)
    out, repeat = [], 1
    for tok in tokens:
        if tok in _REPEAT:
            repeat = _REPEAT[tok]
            continue
        if tok.isdigit():
            out.append(tok[0] * repeat + tok[1:] if repeat > 1 else tok)
        elif tok in _DIGIT_WORDS:
            out.append(_DIGIT_WORDS[tok] * repeat)
        repeat = 1
    return "".join(out)


def normalise_digits(text: str) -> str:
    return text.translate(_DEVANAGARI_DIGITS)


_FILLERS = [r"^\s*(mera|meri|mere|my|मेरा|मेरी|मेरे)\s+(poora\s+|pura\s+|full\s+|पूरा\s+)?(naam|name|नाम)\s+(hai|is|है)?\s*",
            r"^\s*(naam|name|नाम)\s+(hai|है)?\s*", r"^\s*(ji|जी)\s+", r"\s+(hai|है|hain|हैं)\s*[.।]?\s*$"]


_SHORT_KEYS = {"name", "address", "institution", "police_station", "bank_branch", "place", "authority", "recipient",
               "class_or_role", "parent_name", "office", "service"}


def clean_answer(text: str, kind: str, key: str | None = None) -> str:
    """Turn a spoken answer to one question into a field value (no-AI mode)."""
    text = normalise_digits(text.strip())
    if kind in ("number", "phone"):
        d = spoken_digits(text)
        return d if len(d) >= 3 else text.strip(" .।")
    if key is None or key in _SHORT_KEYS:          # names/places: drop "mera naam ... hai"
        for pat in _FILLERS:
            text = re.sub(pat, "", text, flags=re.IGNORECASE)
    if key in ("since", "when"):                    # "26 November se" -> "26 November"
        text = re.sub(r"\s+(se|से|sey)\s*[.।]?\s*$", "", text, flags=re.IGNORECASE)
    return text.strip(" ,.।")


def group_digits(d: str) -> str:
    """Show long numbers in groups of 4 so they are easy to check."""
    return " ".join(d[i:i + 4] for i in range(0, len(d), 4)) if d.isdigit() and len(d) > 5 else d


def digits_for_speech(value: str) -> str:
    """'44712093' -> '4 4 7 1 2 0 9 3' so the voice reads every digit separately."""
    return re.sub(r"\d{3,}", lambda m: " ".join(m.group(0)), value)


# ---------------------------------------------------------------- read-back (critical facts only)
def readback(doc_type: str, fields: dict, only: list[str] | None = None) -> dict:
    defs = [f for f in field_defs(doc_type) if f["critical"] and str(fields.get(f["key"], "")).strip()]
    if only is not None:
        defs = [f for f in field_defs(doc_type) if f["key"] in only and str(fields.get(f["key"], "")).strip()]
    items = [{"key": f["key"], "label": f["en"], "label_hi": f["hi"], "value": str(fields[f["key"]])} for f in defs]
    if not items:
        return {"display": "", "display_hi": "", "speak": "", "items": []}
    def shown(i):
        v = i["value"]
        if i["key"] == "phone" and v.isdigit() and len(v) == 10:
            return f"{v[:5]} {v[5:]}"                     # Indian mobile numbers are read as 5 + 5
        return group_digits(v) if i["key"] in ("consumer_no", "account_no", "phone") else v
    disp_parts = [f"{i['label']}: {shown(i)}" for i in items]
    disp_hi_parts = [f"{i['label_hi']}: {shown(i)}" for i in items]
    speak_parts = [f"{i['label_hi']}: {digits_for_speech(i['value'])}" for i in items]
    if only is None:
        display = "Maine yeh likha hai: " + "; ".join(disp_parts) + ". Sahi hai?"
        display_hi = "मैंने यह लिखा है: " + "; ".join(disp_hi_parts) + "। क्या यह सही है?"
        speak = "मैंने यह लिखा है। " + "। ".join(speak_parts) + "। क्या यह सही है?"
    else:
        display = "Theek kiya: " + "; ".join(disp_parts) + ". Ab sahi hai?"
        display_hi = "ठीक किया: " + "; ".join(disp_hi_parts) + "। अब सही है?"
        speak = "ठीक किया। " + "। ".join(speak_parts) + "। अब सही है?"
    return {"display": display, "display_hi": display_hi, "speak": speak, "items": items}


# ---------------------------------------------------------------- template letters
_MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"]
_MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]


def today_str(lang: str, today: _dt.date | None = None) -> str:
    d = today or _dt.date.today()
    return f"{d.day} {(_MONTHS_HI if lang == 'hi' else _MONTHS_EN)[d.month - 1]} {d.year}"


def _v(fields: dict, key: str, label: str) -> str:
    v = str(fields.get(key, "") or "").strip()
    return v if v else f"[{label}]"


def template_letter(doc_type: str, fields: dict, lang: str = "en", today: _dt.date | None = None) -> dict:
    """A correct, plain letter built only from the fields. Missing details become visible [blanks]."""
    f = {k: (group_digits(str(v)) if k in ("consumer_no", "account_no") else v) for k, v in fields.items()}
    hi = lang == "hi"
    L = lambda key: _v(f, key, (field_def(doc_type, key) or {}).get("hi" if hi else "en", key))  # noqa: E731
    date = today_str(lang, today)

    if doc_type == "utility":
        svc = str(fields.get("service", "")).lower()
        is_water = any(w in svc for w in ("paani", "pani", "water", "पानी"))
        if hi:
            what = "पानी" if is_water else "बिजली"
            office = fields.get("office") or ("जल आपूर्ति कार्यालय" if is_water else "विद्युत वितरण कार्यालय")
            return _letter(["सेवा में,", "सहायक अभियंता,", office], date,
                           f"{what} आपूर्ति की समस्या के संबंध में शिकायत – उपभोक्ता संख्या {L('consumer_no')}",
                           "महोदय/महोदया,",
                           [f"मैं, {L('name')}, निवासी {L('address')}, आपका ध्यान {what} आपूर्ति की निम्नलिखित समस्या की ओर "
                            f"दिलाना चाहता/चाहती हूँ: \"{L('problem')}\"। यह समस्या {L('since')} से बनी हुई है। "
                            f"मेरी उपभोक्ता संख्या {L('consumer_no')} है।",
                            "इस कारण मेरे परिवार को बहुत असुविधा हो रही है। कृपया इस मामले की जाँच करवाकर शीघ्र सामान्य "
                            "आपूर्ति बहाल करें।",
                            f"संपर्क हेतु मेरा फ़ोन नंबर {L('phone')} है।"],
                           "धन्यवाद सहित,", ["भवदीय/भवदीया,", L("name"), L("address"), f"फ़ोन: {L('phone')}"])
        what = "water" if is_water else "electricity"
        office = fields.get("office") or ("Water Supply Office" if is_water else "Electricity Distribution Office")
        return _letter(["To,", "The Assistant Engineer,", office], date,
                       f"Complaint regarding {what} supply problem – Consumer No. {L('consumer_no')}",
                       "Respected Sir/Madam,",
                       [f"I, {L('name')}, residing at {L('address')}, wish to bring to your notice the following problem "
                        f"with the {what} supply: \"{L('problem')}\". The problem has continued since {L('since')}. "
                        f"My consumer number is {L('consumer_no')}.",
                        "This is causing serious inconvenience to my family. I kindly request you to look into the "
                        "matter and restore normal supply at the earliest.",
                        f"I can be contacted at {L('phone')}."],
                       "Thanking you,", ["Yours faithfully,", L("name"), L("address"), f"Phone: {L('phone')}"])

    if doc_type == "leave":
        recipient = str(fields.get("recipient") or "").strip()
        by_parent = bool(str(fields.get("parent_name") or "").strip())
        if hi:
            to = recipient or "प्रधानाचार्य / प्रबंधक"
            role = f", {fields['class_or_role']}" if fields.get("class_or_role") else ""
            who = (f"मेरे पुत्र/पुत्री {L('name')}{role}" if by_parent else f"मैं, {L('name')}{role},")
            ask = "उसे" if by_parent else "मुझे"
            return _letter(["सेवा में,", to + ",", L("institution")], date, "अवकाश हेतु प्रार्थना-पत्र", "महोदय/महोदया,",
                           [f"सविनय निवेदन है कि {who} {L('reason')} के कारण विद्यालय/कार्यालय आने में असमर्थ "
                            f"{'है' if by_parent else 'हूँ'}।",
                            f"अतः कृपया {ask} {L('dates')} तक का अवकाश प्रदान करने की कृपा करें।"],
                           "धन्यवाद सहित,", ["आपका/आपकी आज्ञाकारी,", L("parent_name") if by_parent else L("name")])
        to = recipient or "The Principal / Manager"
        role = f" ({fields['class_or_role']})" if fields.get("class_or_role") else ""
        who = f"my ward {L('name')}{role}" if by_parent else f"I, {L('name')}{role},"
        return _letter(["To,", to + ",", L("institution")], date, "Application for leave", "Respected Sir/Madam,",
                       [f"With due respect, I wish to inform you that {who} "
                        f"{'is' if by_parent else 'am'} unable to attend because of the following reason: "
                        f"{L('reason')}.",
                        f"I kindly request you to grant leave for {L('dates')}."],
                       "Thanking you,", ["Yours sincerely,", L("parent_name") if by_parent else L("name")])

    if doc_type == "rti":
        if hi:
            return _letter(["सेवा में,", "लोक सूचना अधिकारी,", L("authority")], date,
                           "सूचना का अधिकार अधिनियम, 2005 की धारा 6(1) के अंतर्गत सूचना हेतु आवेदन", "महोदय/महोदया,",
                           [f"मैं, {L('name')}, निवासी {L('address')}, सूचना का अधिकार अधिनियम, 2005 के अंतर्गत निम्नलिखित "
                            f"सूचना प्रदान करने का अनुरोध करता/करती हूँ:",
                            f"1. {L('information')}" + (f" (अवधि: {fields['period']})" if fields.get("period") else ""),
                            "आवेदन शुल्क [राशि] रुपये लागू नियमों के अनुसार [भुगतान का माध्यम] द्वारा जमा किया गया है।",
                            "कृपया यह सूचना अधिनियम में निर्धारित समय-सीमा के भीतर ऊपर दिए गए पते पर उपलब्ध कराएँ।"],
                           "धन्यवाद सहित,", ["आवेदक,", L("name"), L("address")]
                           + ([f"फ़ोन: {fields['phone']}"] if fields.get("phone") else []))
        return _letter(["To,", "The Public Information Officer,", L("authority")], date,
                       "Application for information under Section 6(1) of the Right to Information Act, 2005",
                       "Respected Sir/Madam,",
                       [f"I, {L('name')}, residing at {L('address')}, request the following information under the "
                        f"Right to Information Act, 2005:",
                        f"1. {L('information')}" + (f" (period: {fields['period']})" if fields.get("period") else ""),
                        "The application fee of Rs. [amount] has been paid as per the applicable rules by "
                        "[mode of payment].",
                        "Kindly provide the information at the address above within the time limit set by the Act."],
                       "Thanking you,", ["Yours faithfully,", L("name"), L("address")]
                       + ([f"Phone: {fields['phone']}"] if fields.get("phone") else []))

    if doc_type == "police":
        if hi:
            return _letter(["सेवा में,", "थाना प्रभारी,", f"थाना {L('police_station')}"], date,
                           "घटना के संबंध में शिकायत", "महोदय/महोदया,",
                           [f"मैं, {L('name')}, निवासी {L('address')}, आपको सूचित करना चाहता/चाहती हूँ कि {L('when')} को "
                            f"{L('place')} पर निम्नलिखित घटना हुई: \"{L('incident')}\"।",
                            "कृपया इस मामले में आवश्यक कार्रवाई करें। आवश्यकता होने पर मैं और जानकारी देने के लिए उपलब्ध हूँ।",
                            f"मेरा फ़ोन नंबर {L('phone')} है।"],
                           "धन्यवाद सहित,", ["प्रार्थी,", L("name"), L("address"), f"फ़ोन: {L('phone')}"])
        return _letter(["To,", "The Station House Officer,", f"{L('police_station')} Police Station"], date,
                       "Complaint regarding an incident", "Respected Sir/Madam,",
                       [f"I, {L('name')}, residing at {L('address')}, wish to report that on {L('when')}, at "
                        f"{L('place')}, the following incident took place: \"{L('incident')}\".",
                        "I request you to kindly take the necessary action in this matter. I am available to provide "
                        "any further information required.",
                        f"I can be contacted at {L('phone')}."],
                       "Thanking you,", ["Yours faithfully,", L("name"), L("address"), f"Phone: {L('phone')}"])

    if doc_type == "bank":
        if hi:
            return _letter(["सेवा में,", "शाखा प्रबंधक,", L("bank_branch")], date,
                           f"खाता संख्या {L('account_no')} के संबंध में अनुरोध", "महोदय/महोदया,",
                           [f"मैं, {L('name')}, आपकी शाखा में खाता संख्या {L('account_no')} का खाताधारक हूँ।",
                            f"मेरा अनुरोध है: {L('request')}।" + (f" {fields['details']}।" if fields.get("details") else ""),
                            "कृपया आवश्यक कार्रवाई करें।", f"संपर्क हेतु मेरा फ़ोन नंबर {L('phone')} है।"],
                           "धन्यवाद सहित,", ["भवदीय/भवदीया,", L("name"), f"फ़ोन: {L('phone')}"])
        return _letter(["To,", "The Branch Manager,", L("bank_branch")], date,
                       f"Request regarding Account No. {L('account_no')}", "Respected Sir/Madam,",
                       [f"I, {L('name')}, hold account number {L('account_no')} at your branch.",
                        f"I request the following: {L('request')}." + (f" {fields['details']}." if fields.get("details") else ""),
                        "Kindly do the needful at the earliest.", f"I can be contacted at {L('phone')}."],
                       "Thanking you,", ["Yours faithfully,", L("name"), f"Phone: {L('phone')}"])
    raise ValueError(f"unknown doc_type {doc_type}")


def _letter(to_lines, date, subject, salutation, body, closing, sign_lines) -> dict:
    return {"to_lines": to_lines, "date": date, "subject": subject, "salutation": salutation,
            "body": body, "closing": closing, "sign_lines": sign_lines}


def letter_text(letter: dict, lang: str = "en") -> str:
    """Plain text of a letter (for copy / WhatsApp)."""
    date_label = "दिनांक" if lang == "hi" else "Date"
    subj_label = "विषय" if lang == "hi" else "Subject"
    parts = ["\n".join(letter["to_lines"]), f"{date_label}: {letter['date']}",
             f"{subj_label}: {letter['subject']}", letter["salutation"], *letter["body"], letter["closing"],
             "\n".join(letter["sign_lines"])]
    return "\n\n".join(p for p in parts if p)
