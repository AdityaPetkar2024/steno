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
