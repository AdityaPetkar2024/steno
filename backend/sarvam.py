"""Thin client for the Sarvam AI APIs Steno uses (speech-to-text, chat, text-to-speech).
The key is read from the environment on the server and never sent to the browser."""
from __future__ import annotations

import json
import logging
import os
import re

import httpx

BASE = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai")
log = logging.getLogger("steno")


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
        self._chat_variant = 0                                          # index into _chat_shapes() that works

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
        mime = clean_audio_mime(content_type, filename)
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            r = await c.post(f"{BASE}/speech-to-text", headers=self._headers(), data=data,
                             files={"file": (filename, audio, mime)})
            if r.status_code == 400 and "keyterms" in data and "file" not in r.text.lower():
                data.pop("keyterms")                                  # older models: retry without hints
                r = await c.post(f"{BASE}/speech-to-text", headers=self._headers(), data=data,
                                 files={"file": (filename, audio, mime)})
        if r.status_code != 200:
            self._raise(r, "Speech-to-text")
        j = r.json()
        return {"transcript": j.get("transcript", "") or "", "language_code": j.get("language_code"),
                "language_probability": j.get("language_probability")}

    # ------------------------------------------------------------ chat (JSON out)
    def _chat_shapes(self) -> list[dict]:
        """Request shapes to try, most wanted first. The real API rejected reasoning_effort "none" (the docs say
        null turns reasoning off), so we try null, then "low", then leaving the field out (default reasoning),
        then plain text without JSON mode. Reasoning uses up output tokens, so those shapes get more of them."""
        setting = (self.llm_reasoning or "").strip().lower()
        first = None if setting in ("", "none", "null", "off") else setting
        return [{"json": True, "reasoning": first, "send_reasoning": True, "extra_tokens": 0},
                {"json": True, "reasoning": "low", "send_reasoning": True, "extra_tokens": 800},
                {"json": True, "reasoning": None, "send_reasoning": False, "extra_tokens": 1500},
                {"json": False, "reasoning": None, "send_reasoning": False, "extra_tokens": 1500}]

    def _chat_body(self, shape: dict, system: str, user: str, max_tokens: int) -> dict:
        body = {"model": self.llm_model, "temperature": 0.2, "max_tokens": max_tokens + shape["extra_tokens"],
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if shape["json"]:
            body["response_format"] = {"type": "json_object"}
        if shape["send_reasoning"]:
            body["reasoning_effort"] = shape["reasoning"]
        return body

    async def chat_json(self, system: str, user: str, max_tokens: int = 1200) -> dict:
        shapes = self._chat_shapes()
        start = self._chat_variant                                  # the shape that worked last time
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            for i in range(start, len(shapes)):
                body = self._chat_body(shapes[i], system, user, max_tokens)
                r = await c.post(f"{BASE}/v1/chat/completions", headers=self._headers(), json=body)
                if r.status_code in (400, 422) and i + 1 < len(shapes):
                    log.warning("chat request shape %d rejected (HTTP %d): %s", i + 1, r.status_code, r.text[:300])
                    continue
                break
        if r.status_code != 200:
            self._raise(r, "Chat")
        if i != self._chat_variant:
            log.info("chat request shape %d accepted; using it from now on", i + 1)
            self._chat_variant = i
        msg = (r.json().get("choices") or [{}])[0].get("message") or {}
        content = msg.get("content") or ""
        if not content.strip():
            raise SarvamError("model returned an empty reply (output token limit reached?)")
        return parse_json(content)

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


_EXT_MIME = {"webm": "audio/webm", "ogg": "audio/ogg", "opus": "audio/opus", "m4a": "audio/x-m4a", "mp4": "audio/mp4",
             "wav": "audio/wav", "mp3": "audio/mpeg", "aac": "audio/aac", "flac": "audio/flac"}


def clean_audio_mime(content_type: str | None, filename: str | None = None) -> str:
    """Browsers label recordings like 'audio/webm;codecs=opus'. Sarvam only accepts the bare type ('audio/webm'),
    so drop the parameters, and fall back to the file extension when the browser sent nothing useful."""
    base = (content_type or "").split(";")[0].strip().lower()
    if base == "video/webm":
        base = "audio/webm"
    if not base.startswith("audio/"):
        ext = (filename or "").rsplit(".", 1)[-1].lower()
        base = _EXT_MIME.get(ext, "audio/webm")
    return base


_THINK = re.compile(r"<think>.*?</think>|^.*?</think>", re.S | re.I)


def parse_json(text: str) -> dict:
    """Parse model output that should be JSON. Tolerates <think> blocks, ```json fences and stray text, and
    takes the last complete top-level JSON object when there are several (models sometimes draft one first)."""
    t = _THINK.sub("", text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t).strip()
    try:
        j = json.loads(t)
        if isinstance(j, dict):
            return j
    except json.JSONDecodeError:
        pass
    dec, found, i = json.JSONDecoder(), None, 0
    while True:
        i = t.find("{", i)
        if i < 0:
            break
        try:
            obj, end = dec.raw_decode(t, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(obj, dict):
            found = obj
        i = end
    if found is None:
        raise SarvamError("model did not return JSON")
    return found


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
