"""Thin client for the Sarvam AI APIs Steno uses (speech-to-text, chat, text-to-speech).
The key is read from the environment on the server and never sent to the browser."""
from __future__ import annotations

import json
import os
import re

import httpx

BASE = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai")


class SarvamError(RuntimeError):
    pass


class Sarvam:
    def __init__(self, key: str | None = None):
        self.key = (key if key is not None else os.getenv("SARVAM_API_KEY", "")).strip()
        self.stt_model = os.getenv("SARVAM_STT_MODEL", "saaras:v4")
        self.stt_mode = os.getenv("SARVAM_STT_MODE", "codemix")        # English words in English, Hindi in Devanagari
        self.stt_lang = os.getenv("SARVAM_STT_LANGUAGE", "unknown")     # auto-detect
        self.llm_model = os.getenv("SARVAM_LLM_MODEL", "sarvam-105b")
        self.llm_reasoning = os.getenv("SARVAM_LLM_REASONING", "none")  # fast extraction: reasoning off
        self.tts_model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
        self.tts_speaker = os.getenv("SARVAM_TTS_SPEAKER", "priya")
        self.timeout = float(os.getenv("SARVAM_TIMEOUT_S", "45"))

    @property
    def enabled(self) -> bool:
        return bool(self.key) and not self.key.startswith("your_")

    def _headers(self) -> dict:
        return {"api-subscription-key": self.key}

    @staticmethod
    def _raise(r: httpx.Response, what: str):
        try:
            msg = r.json().get("error", {}).get("message") or r.text
        except Exception:
            msg = r.text
        raise SarvamError(f"{what} failed (HTTP {r.status_code}): {str(msg)[:300]}")

    # ------------------------------------------------------------ speech-to-text
    async def transcribe(self, audio: bytes, filename: str, content_type: str, keyterms: list[str] | None = None) -> dict:
        data = {"model": self.stt_model, "mode": self.stt_mode, "language_code": self.stt_lang}
        if keyterms and self.stt_model.endswith("v4"):
            data["keyterms"] = json.dumps(keyterms[:50], ensure_ascii=False)
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await c.post(f"{BASE}/speech-to-text", headers=self._headers(), data=data,
                             files={"file": (filename, audio, content_type or "application/octet-stream")})
            if r.status_code == 400 and "keyterms" in data:          # older models: retry without hints
                data.pop("keyterms")
                r = await c.post(f"{BASE}/speech-to-text", headers=self._headers(), data=data,
                                 files={"file": (filename, audio, content_type or "application/octet-stream")})
        if r.status_code != 200:
            self._raise(r, "Speech-to-text")
        j = r.json()
        return {"transcript": j.get("transcript", "") or "", "language_code": j.get("language_code"),
                "language_probability": j.get("language_probability")}

    # ------------------------------------------------------------ chat (JSON out)
    async def chat_json(self, system: str, user: str, max_tokens: int = 1200) -> dict:
        body = {"model": self.llm_model, "temperature": 0.2, "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.llm_reasoning:
            body["reasoning_effort"] = None if self.llm_reasoning.lower() == "null" else self.llm_reasoning
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await c.post(f"{BASE}/v1/chat/completions", headers=self._headers(), json=body)
            if r.status_code == 400 and ("reasoning_effort" in body or "response_format" in body):
                body.pop("reasoning_effort", None)                    # be tolerant of API changes
                r = await c.post(f"{BASE}/v1/chat/completions", headers=self._headers(), json=body)
        if r.status_code != 200:
            self._raise(r, "Chat")
        msg = r.json()["choices"][0]["message"]
        return parse_json(msg.get("content") or "")

    # ------------------------------------------------------------ text-to-speech
    async def speak(self, text: str, lang: str = "hi-IN") -> list[str]:
        """Returns base64 WAV chunks (the API takes up to 2,500 characters per request)."""
        out = []
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            for chunk in split_text(text, 1500):
                r = await c.post(f"{BASE}/text-to-speech", headers=self._headers(), json={
                    "text": chunk, "language_code": lang, "model": self.tts_model, "speaker": self.tts_speaker,
                    "pace": 0.95, "speech_sample_rate": 22050})
                if r.status_code != 200:
                    self._raise(r, "Text-to-speech")
                out.extend(r.json().get("audios", []))
        return out


def parse_json(text: str) -> dict:
    """Parse model output that should be JSON, tolerating ```json fences or stray text around it."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise SarvamError("model did not return JSON")


def split_text(text: str, limit: int) -> list[str]:
    parts, cur = [], ""
    for piece in re.split(r"(?<=[.!?।])\s+|\n+", text):
        if not piece.strip():
            continue
        if len(cur) + len(piece) + 1 > limit and cur:
            parts.append(cur)
            cur = piece
        else:
            cur = f"{cur} {piece}".strip()
    if cur:
        parts.append(cur)
    return [p[:limit] for p in parts] or [text[:limit]]
