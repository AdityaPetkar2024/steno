"""Backend tests. Run: pip install -r backend/requirements.txt pytest && pytest -q"""
import pytest
from fastapi.testclient import TestClient

from backend import app as appmod

client = TestClient(appmod.app)


class FakeSarvam:
    """Stands in for Sarvam: returns canned JSON per system prompt."""
    enabled = True

    def __init__(self, understand=None, draft=None, edit=None):
        self.u, self.d, self.e = understand, draft, edit

    async def chat_json(self, system, user, max_tokens=0):
        if system.startswith("You are the listening part"):
            return self.u
        if system.startswith("You write formal letters"):
            return self.d
        return self.e


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.setattr(appmod.sarvam, "key", "")


def test_config_and_index(no_key):
    c = client.get("/api/config").json()
    assert c["ai"] is False and "not set" in c["message"]
    assert {t["id"] for t in c["templates"]} == {"utility", "leave", "rti", "police", "bank"}
    r = client.get("/")
    assert r.status_code == 200 and "Steno" in r.text
    assert client.get("/app.js").status_code == 200


def test_keys_needed_features_say_key_not_set(no_key):
    assert client.post("/api/tts", json={"text": "hi"}).status_code == 503
    r = client.post("/api/stt", files={"file": ("a.webm", b"x" * 10, "audio/webm")})
    assert r.status_code == 503 and "key not set" in r.json()["detail"]


def test_basic_first_utterance(no_key):
    r = client.post("/api/understand", json={
        "transcript": "Mera naam Ramesh Kumar hai, teen din se bijli nahi hai, meter number chaar chaar saat ek do zero nau teen",
        "mode": "first"}).json()
    assert r["doc_type"] == "utility"
    assert r["fields"]["name"] == "Ramesh Kumar"
    assert r["fields"]["consumer_no"] == "44712093"
    assert r["next"]["key"] == "address"


def test_basic_answer_and_unknown_doc(no_key):
    r = client.post("/api/understand", json={"transcript": "nau aath chaar zero, double five, saat saat teen ek",
                                             "doc_type": "utility", "fields": {"name": "A"},
                                             "mode": "answer", "asked_field": "phone"}).json()
    assert r["fields"]["phone"] == "9840557731"
    r = client.post("/api/understand", json={"transcript": "namaste", "mode": "first"}).json()
    assert r["doc_type"] is None and r["clarify"]


def test_basic_correction(no_key):
    r = client.post("/api/understand", json={"transcript": "nahi, meter number 4471 2039 hai", "doc_type": "utility",
                                             "fields": {"consumer_no": "44712093"}, "mode": "correction"}).json()
    assert r["fields"]["consumer_no"] == "44712039" and r["changed"] == ["consumer_no"]


def test_readback_and_template_drafts(no_key):
    f = {"name": "Ramesh Kumar", "address": "Shivaji Nagar, Pune", "consumer_no": "44712093",
         "problem": "no power for 3 days", "since": "26 November"}
    rb = client.post("/api/readback", json={"doc_type": "utility", "fields": f}).json()
    assert "4471 2093" in rb["display"] and "4 4 7 1 2 0 9 3" in rb["speak"]
    for doc in ("utility", "leave", "rti", "police", "bank"):
        for lang in ("en", "hi"):
            d = client.post("/api/draft", json={"doc_type": doc, "fields": f, "lang": lang}).json()
            assert d["source"] == "template" and d["letter"]["body"]
    d = client.post("/api/draft", json={"doc_type": "utility", "fields": f, "lang": "en"}).json()
    assert "[Phone]" in d["text"] and "4471 2093" in d["text"]


def test_basic_edit_language_switch(no_key):
    f = {"name": "Asha", "institution": "DPS", "reason": "fever", "dates": "1 to 3 December"}
    d = client.post("/api/draft", json={"doc_type": "leave", "fields": f}).json()
    r = client.post("/api/edit", json={"doc_type": "leave", "fields": f, "letter": d["letter"], "lang": "en",
                                       "instruction": "Hindi mein karo"}).json()
    assert r["lang"] == "hi" and "अवकाश" in r["text"]
    r = client.post("/api/edit", json={"doc_type": "leave", "fields": f, "letter": d["letter"], "lang": "en",
                                       "instruction": "aur polite banao"}).json()
    assert r["source"] == "none" and "AI key" in r["summary"]


def test_ai_understand_drops_invented_number(monkeypatch):
    fake = FakeSarvam(understand={"doc_type": "utility",
                                  "fields": {"name": "Ramesh Kumar", "consumer_no": "99999999", "phone": "9840950950"},
                                  "clarify": None})
    monkeypatch.setattr(appmod, "sarvam", fake)
    r = client.post("/api/understand", json={"transcript": "Ramesh Kumar, bijli nahi hai, phone 9840950950",
                                             "mode": "first"}).json()
    assert r["source"] == "ai" and r["fields"]["phone"] == "9840950950"
    assert "consumer_no" not in r["fields"] and r["warnings"]


def test_ai_draft_guard(monkeypatch):
    f = {"name": "Ramesh Kumar", "address": "Pune", "consumer_no": "44712093", "problem": "no power",
         "since": "26 November", "phone": "9840950950"}
    good = {"to_lines": ["To,", "The Assistant Engineer"], "subject": "Power cut – Consumer No. 4471 2093",
            "salutation": "Respected Sir/Madam,", "body": ["Since 26 November there is no power. Call 9840950950."],
            "closing": "Thanking you,", "sign_lines": ["Ramesh Kumar"]}
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(draft=good))
    d = client.post("/api/draft", json={"doc_type": "utility", "fields": f}).json()
    assert d["source"] == "ai" and d["letter"]["date"]
    bad = dict(good, body=["Please fix within 48 hours, complaint no. 5521."])
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(draft=bad))
    d = client.post("/api/draft", json={"doc_type": "utility", "fields": f}).json()
    assert d["source"] == "template" and "numbers you did not say" in d["warnings"][0]


def test_ai_edit(monkeypatch):
    f = {"name": "Asha", "institution": "DPS", "reason": "fever", "dates": "1 to 3 December"}
    d = client.post("/api/draft", json={"doc_type": "leave", "fields": f}).json()
    new = dict(d["letter"]); new["subject"] = "Leave application"
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(edit={"letter": new, "lang": "en", "summary": "Subject chhota kiya."}))
    r = client.post("/api/edit", json={"doc_type": "leave", "fields": f, "letter": d["letter"], "lang": "en",
                                       "instruction": "subject chhota karo"}).json()
    assert r["source"] == "ai" and r["summary"] == "Subject chhota kiya."


def test_audio_mime_is_cleaned_for_sarvam():
    from backend.sarvam import clean_audio_mime
    assert clean_audio_mime("audio/webm;codecs=opus", "speech.webm") == "audio/webm"   # Chrome, Edge
    assert clean_audio_mime("audio/mp4;codecs=mp4a.40.2", "speech.m4a") == "audio/mp4"  # Safari
    assert clean_audio_mime("audio/ogg; codecs=opus", "speech.ogg") == "audio/ogg"      # Firefox
    assert clean_audio_mime("video/webm", "speech.webm") == "audio/webm"
    assert clean_audio_mime("", "speech.m4a") == "audio/x-m4a"
    assert clean_audio_mime("application/octet-stream", "speech.webm") == "audio/webm"


# ---------------------------------------------------------------- copies of failures seen with the real Sarvam API
def test_chat_tries_request_shapes_and_remembers(monkeypatch, caplog):
    """The real API rejected reasoning_effort "none" with HTTP 400. Steno must move on to the next request shape,
    log which one was rejected, and start from the working shape next time (so at most one 400 per process)."""
    import asyncio, json as _json, httpx
    from backend import sarvam as sv

    seen = []

    def handler(req: httpx.Request):
        body = _json.loads(req.content)
        seen.append(body)
        if "reasoning_effort" in body and body["reasoning_effort"] in (None, "none"):
            return httpx.Response(400, json={"error": {"message": "reasoning_effort: invalid value"}})
        content = '<think>user wants a complaint</think>{"doc_type": "utility", "fields": {}}'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(sv.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    s = sv.Sarvam(key="test")
    with caplog.at_level("WARNING", logger="steno"):
        out = asyncio.run(s.chat_json("sys", "user", max_tokens=100))
    assert out["doc_type"] == "utility"
    assert seen[0]["reasoning_effort"] is None and seen[1]["reasoning_effort"] == "low"
    assert seen[1]["max_tokens"] == 900 and seen[1]["response_format"] == {"type": "json_object"}
    assert "chat request shape 1 rejected" in caplog.text
    seen.clear()
    asyncio.run(s.chat_json("sys", "user", max_tokens=100))
    assert len(seen) == 1 and seen[0]["reasoning_effort"] == "low"      # remembered: no second 400


def test_ai_reply_with_doc_type_object_and_field_list(monkeypatch):
    """Seen: doc_type came back as an object ("unhashable type: 'dict'") and the name was never captured."""
    reply = {"doc_type": {"id": "utility", "title": "Electricity complaint"},
             "fields": [{"key": "Name", "value": "Ramesh Kumar"}, {"field": "since_when", "value": "the last 4 days"},
                        {"name": "problem", "value": {"value": "No electricity at home"}}], "clarify": None}
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(understand=reply))
    r = client.post("/api/understand", json={"transcript": "Mera naam Ramesh Kumar, 4 din se bijli nahi",
                                             "mode": "first"}).json()
    assert r["doc_type"] == "utility" and r["source"] == "ai"
    assert r["fields"]["name"] == "Ramesh Kumar" and r["fields"]["since"] == "the last 4 days"
    assert r["fields"]["problem"] == "No electricity at home"


def test_ai_reply_title_labels_and_nested_fields(monkeypatch):
    reply = {"document_type": "Electricity / water complaint",
             "utility": {"नाम": "Asha Devi", "Meter / consumer no.": "4471 2093", "Phone": None}}
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(understand=reply))
    r = client.post("/api/understand", json={"transcript": "Asha Devi, meter 4471 2093, bijli nahi", "mode": "first"}).json()
    assert r["doc_type"] == "utility" and r["fields"]["name"] == "Asha Devi" and r["fields"]["consumer_no"] == "44712093"
    assert "phone" not in r["fields"]


def test_hindi_electricity_sentence_when_ai_reply_is_unusable(monkeypatch, caplog):
    """Seen: this sentence was not detected and Steno looped on "Kaunsa letter likhna hai?"."""
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(understand={"response": "शिकायत पत्र", "ok": True}))
    with caplog.at_level("WARNING", logger="steno"):
        r = client.post("/api/understand", json={"transcript": "घर में पिछले 4 दिन से बिजली नहीं आया है",
                                                 "mode": "first"}).json()
    assert r["doc_type"] == "utility" and r["next"]["key"] == "name"
    assert "AI reply had nothing usable" in caplog.text


def test_answer_kept_by_rules_when_ai_returns_no_fields(monkeypatch):
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(understand={"doc_type": "utility", "fields": {}}))
    r = client.post("/api/understand", json={"transcript": "Shivaji Nagar, Pune", "doc_type": "utility",
                                             "fields": {"name": "A"}, "mode": "answer", "asked_field": "address"}).json()
    assert r["fields"]["address"] == "Shivaji Nagar, Pune" and r["changed"] == ["address"]


def test_parse_json_and_letter_shapes():
    from backend.sarvam import parse_json
    assert parse_json('<think>{"draft": 1}</think>\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('First try {"a": 1} then the fix {"a": 2, "b": {"c": 3}} done') == {"a": 2, "b": {"c": 3}}
    assert parse_json('thinking without an opening tag</think>{"ok": true}') == {"ok": True}
    wrapped = {"letter": {"to_lines": "To,\nThe Principal", "subject": "Leave", "salutation": "Sir,",
                          "body": "Para one.\n\nPara two.", "closing": "Thanks,", "sign_lines": ["Asha"]}}
    L = appmod._valid_letter(wrapped)
    assert L["to_lines"] == ["To,", "The Principal"] and L["body"] == ["Para one.", "Para two."]
    assert appmod._valid_letter({"subject": "x", "body": []}) is None


def test_readback_has_hindi_display(no_key):
    f = {"name": "Ramesh Kumar", "consumer_no": "44712093", "phone": "9840950950"}
    rb = client.post("/api/readback", json={"doc_type": "utility", "fields": f}).json()
    assert rb["display_hi"].startswith("मैंने यह लिखा है") and "4471 2093" in rb["display_hi"]
    assert "98409 50950" in rb["display"] and "9 8 4 0 9 5 0 9 5 0" in rb["speak"]
    c = client.get("/api/config").json()
    assert all(t["chip_hi"] for t in c["templates"])


def test_edit_language_switch_rejects_letter_in_wrong_language(monkeypatch):
    f = {"name": "Asha", "institution": "DPS", "reason": "fever", "dates": "1 to 3 December"}
    d = client.post("/api/draft", json={"doc_type": "leave", "fields": f}).json()
    monkeypatch.setattr(appmod, "sarvam", FakeSarvam(edit={"letter": d["letter"], "lang": "en", "summary": "Done."},
                                                     draft={"bad": "shape"}))
    r = client.post("/api/edit", json={"doc_type": "leave", "fields": f, "letter": d["letter"], "lang": "en",
                                       "instruction": "Hindi mein karo"}).json()
    assert r["lang"] == "hi" and "अवकाश" in r["text"] and r["summary_hi"] == "हिंदी में कर दिया।"
