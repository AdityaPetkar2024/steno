/* Steno — voice-first letters. One conversation:
   speak freely -> fill fields -> ask only what is missing (max 4) -> read back critical facts -> confirm or correct
   -> formal letter -> read aloud / edit by voice / print / WhatsApp. */
"use strict";

const $ = (id) => document.getElementById(id);
const MAX_QUESTIONS = 4;
const S = {
  cfg: null, phase: "start", doc: null, fields: {}, asked: 0, current: null, retries: 0,
  letter: null, letterLang: "en", lang: "en", greeted: false, listening: false, speaking: false, busy: false,
};
const YES = ["haan", "han", "haa", "ha", "haanji", "hanji", "yes", "yeah", "yep", "ok", "okay", "sahi", "theek", "thik",
  "correct", "bilkul", "right", "done", "हाँ", "हां", "हा", "जी", "सही", "ठीक", "बिल्कुल", "ओके"];
const NO = ["nahi", "nahin", "nai", "na", "no", "galat", "wrong", "नहीं", "नही", "ना", "गलत"];

// ---------------------------------------------------------------- helpers
async function api(path, body) {
  const opt = body instanceof FormData ? { method: "POST", body }
    : body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `HTTP ${r.status}`);
  return j;
}
const words = (t) => t.toLowerCase().replace(/[.,!?।]/g, " ").split(/\s+/).filter(Boolean);
function isYes(t) { const w = words(t); return w.length <= 5 && w.some((x) => YES.includes(x)) && !w.some((x) => NO.includes(x)); }
function isNoOnly(t) { const w = words(t); return w.length <= 3 && w.some((x) => NO.includes(x)); }
function tpl(doc = S.doc) { return S.cfg.templates.find((t) => t.id === doc); }
function status(t) { $("status").textContent = t; }
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

function bubble(kind, html) {
  const d = document.createElement("div");
  d.className = `bubble ${kind}`;
  d.innerHTML = html;
  $("bubbles").appendChild(d);
  d.scrollIntoView({ behavior: "smooth", block: "nearest" });
  return d;
}
function logLine(t) { const li = document.createElement("li"); li.textContent = t; $("log").appendChild(li); }

// ---------------------------------------------------------------- speaking (Sarvam voice, else the phone's voice)
let audioEl = null;
function stopSpeaking() {
  S.speaking = false;
  if (audioEl) { audioEl.pause(); audioEl = null; }
  if (window.speechSynthesis) speechSynthesis.cancel();
}
async function speak(text, lang = "hi-IN") {
  if (!text) return;
  stopSpeaking();
  S.speaking = true;
  try {
    if (S.cfg.ai) {
      try {
        const r = await api("/api/tts", { text, lang });
        for (const b64 of r.audios) {
          if (!S.speaking) break;
          await new Promise((res) => {
            audioEl = new Audio(`data:${r.mime};base64,${b64}`);
            audioEl.onended = res; audioEl.onerror = res;
            audioEl.play().catch(res);
          });
        }
        return;
      } catch (e) { console.warn("Sarvam voice failed, using phone voice", e); }
    }
    await browserSpeak(text, lang);
  } finally { S.speaking = false; }
}
function browserSpeak(text, lang) {
  return new Promise((res) => {
    if (!window.speechSynthesis) return res();
    const u = new SpeechSynthesisUtterance(text);
    const voices = speechSynthesis.getVoices();
    const v = voices.find((x) => x.lang === lang) || voices.find((x) => x.lang.startsWith(lang.slice(0, 2)));
    if (v) u.voice = v;
    u.lang = lang; u.rate = 0.95;
    const guard = setTimeout(res, 1500 + text.length * 120);   // never hang if the engine stays silent
    u.onend = u.onerror = () => { clearTimeout(guard); res(); };
    speechSynthesis.speak(u);
  });
}
async function say(display, speakText, { listenAfter = true } = {}) {
  bubble("bot", esc(display));
  await speak(speakText || display);
  // Hands-free: listen again once the current step has finished (after S.busy is released).
  if (listenAfter && S.autoListen) setTimeout(() => { if (!S.busy && !S.listening) startListening(); }, 0);
}

// ---------------------------------------------------------------- listening
// Brave exposes the browser speech-recognition API but has no service behind it (it fails with a "network" error).
const IS_BRAVE = !!navigator.brave;
const SR = IS_BRAVE ? null : (window.SpeechRecognition || window.webkitSpeechRecognition);
const SR_FATAL = ["network", "service-not-allowed", "not-allowed", "audio-capture", "language-not-supported"];
let stopRecording = null, srError = null;

function canRecord() { return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder && window.isSecureContext); }

function setMic(state) {
  const m = $("mic");
  m.classList.toggle("listening", state === "listening");
  m.classList.toggle("busy", state === "busy");
  m.setAttribute("aria-label", state === "listening" ? "Tap to stop" : "Tap to speak");
}

// Records one answer with noise suppression; stops after ~1.8 s of silence (or 25 s, Sarvam's REST limit is 30 s).
async function recordUtterance() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser(); an.fftSize = 1024; src.connect(an);
  const buf = new Float32Array(an.fftSize);
  const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find((m) => MediaRecorder.isTypeSupported?.(m)) || "";
  const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const t0 = performance.now();
  let floor = 0.01, calib = [], spoke = false, lastVoice = t0, done = false;
  return await new Promise((resolve) => {
    const finish = () => {
      if (done) return; done = true;
      clearInterval(timer); drawLevel(0);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop()); ctx.close();
        resolve({ blob: new Blob(chunks, { type: rec.mimeType || "audio/webm" }), spoke });
      };
      rec.state !== "inactive" ? rec.stop() : rec.onstop();
    };
    stopRecording = finish;
    rec.start(250);
    const timer = setInterval(() => {
      an.getFloatTimeDomainData(buf);
      let s = 0; for (const x of buf) s += x * x;
      const rms = Math.sqrt(s / buf.length), now = performance.now();
      drawLevel(rms);
      if (now - t0 < 350) { calib.push(rms); floor = Math.max(0.006, [...calib].sort((a, b) => a - b)[calib.length >> 1] || 0.01); return; }
      const thr = Math.max(0.018, floor * 3);   // speech must stand out from the background noise
      if (rms > thr) { spoke = true; lastVoice = now; }
      if (spoke && now - lastVoice > 1800) finish();
      else if (!spoke && now - t0 > 8000) finish();
      else if (now - t0 > 25000) finish();
    }, 60);
  });
}

function drawLevel(rms) {
  const c = $("wave"), g = c.getContext("2d");
  g.clearRect(0, 0, c.width, c.height);
  const bars = 12, lvl = Math.min(1, rms * 12);
  $("mic").style.setProperty("--lvl", lvl.toFixed(3));
  for (let i = 0; i < bars; i++) {
    const h = Math.max(2, (lvl * (0.5 + 0.5 * Math.sin(i * 1.7 + performance.now() / 120))) * c.height);
    g.fillStyle = lvl > 0.05 ? "#3E2A92" : "#B9C8E2";
    g.fillRect(i * (c.width / bars), (c.height - h) / 2, c.width / bars - 3, h);
  }
}

function browserRecognize() {
  return new Promise((resolve) => {
    const r = new SR();
    r.lang = "hi-IN"; r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
    let finalText = "", interim = null, settled = false;
    const done = () => { if (!settled) { settled = true; drawLevel(0); resolve(finalText.trim()); } };
    r.onresult = (e) => {
      let t = "";
      for (const res of e.results) { t += res[0].transcript; if (res.isFinal) finalText = t; }
      if (!interim) interim = bubble("user", "");
      interim.textContent = t + " …";
      drawLevel(0.08);
      if (!finalText) finalText = t;
    };
    r.onerror = (e) => { srError = e.error; done(); };
    r.onend = () => { if (interim) interim.remove(); done(); };
    stopRecording = () => r.stop();
    r.start();
  });
}

async function startListening() {
  if (S.listening || S.busy) return;
  if (!S.cfg.ai && !SR) { showNoVoice(); return; }
  if (S.cfg.ai && !canRecord()) { status("Mic ke liye HTTPS ya localhost chahiye — tab tak type karein."); return; }
  stopSpeaking();
  S.listening = true; setMic("listening"); status("Sun raha hoon… boliye");
  let text = "";
  try {
    if (S.cfg.ai) {
      const { blob, spoke } = await recordUtterance();
      S.listening = false; setMic("busy"); status("Samajh raha hoon…");
      if (spoke && blob.size > 1000) {
        const fd = new FormData(); fd.append("file", blob, blob.type.includes("mp4") ? "speech.m4a" : "speech.webm");
        try { text = (await api("/api/stt", fd)).transcript || ""; }
        catch (e) { status("Speech service error: " + e.message); }
      }
    } else {
      srError = null;
      text = await browserRecognize();
      if (!text && SR_FATAL.includes(srError)) { S.listening = false; setMic("idle"); stopRecording = null; showNoVoice(srError); return; }
    }
  } catch (e) {
    status("Mic nahi mila: " + e.message + " — aap type kar sakte hain.");
  } finally { S.listening = false; setMic("idle"); stopRecording = null; }
  if (text.trim()) await handleUser(text.trim());
  else onUnclear();
}

function showNoVoice(err) {
  const msg = err === "not-allowed" || err === "audio-capture"
    ? "Mic ki permission nahi mili. Browser mein microphone allow karein, ya neeche type karein."
    : IS_BRAVE
      ? "Brave browser apni speech recognition band rakhta hai. Chrome mein kholiye, ya server par Sarvam key lagaiye — tab tak neeche type karein."
      : "Is browser ki speech recognition kaam nahi kar rahi. Chrome mein kholiye ya neeche type karein.";
  $("banner").hidden = false; $("banner").textContent = msg;
  status("Neeche type karein"); $("type-input").focus();
}

async function onUnclear() {
  S.retries++;
  if (S.retries <= 2) {
    await say("Maaf kijiye, theek se sunai nahi diya. Ek baar phir boliye?", "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। एक बार फिर बोलिए?");
  } else {
    S.retries = 0;
    bubble("sys", "Aap yeh jawab neeche type bhi kar sakte hain.");
    status("Neeche type karein ya mic dabaiye");
    $("type-input").focus();
  }
}

// ---------------------------------------------------------------- the conversation
function beginConvo() { $("hero").hidden = true; }

async function handleUser(text) {
  beginConvo();
  bubble("user", esc(text)); logLine(text);
  S.busy = true; setMic("busy"); status("Samajh raha hoon…");
  try {
    if (S.phase === "start") await understand(text, "first");
    else if (S.phase === "asking") await understand(text, "answer", S.current);
    else if (S.phase === "clarify") await understand(text, "correction");
    else if (S.phase === "confirm") await onConfirmReply(text);
    else if (S.phase === "offer-read") { if (isYes(text)) await readLetter(); else enterPreview(); }
    else if (S.phase === "preview") await editByVoice(text);
  } catch (e) {
    bubble("sys", "Error: " + esc(e.message));
  } finally { S.busy = false; setMic("idle"); status("Mic dabaiye aur boliye"); }
}

async function understand(text, mode, asked = null) {
  const r = await api("/api/understand", { transcript: text, doc_type: S.doc, fields: S.fields, mode, asked_field: asked });
  for (const w of r.warnings || []) bubble("sys", esc(w));
  if (!r.doc_type) { S.phase = "start"; return say(r.clarify, r.clarify_hi); }
  const firstTime = !S.doc;
  S.doc = r.doc_type; S.fields = r.fields;
  renderFields(r.changed);
  if (mode === "answer" && !r.changed.length) return onUnclear();
  S.retries = 0;
  if (mode === "correction" && S.phase === "clarify") { S.phase = "confirm"; return readback(r.changed.length ? r.changed : null); }
  if (r.clarify) { S.phase = "clarify"; return say(r.clarify); }
  const intro = firstTime ? `Samajh gaya: ${tpl().title_en}. ` : "";
  const introHi = firstTime ? `समझ गया: ${tpl().title_hi}। ` : "";
  if (r.next && S.asked < MAX_QUESTIONS) {
    S.asked++; S.current = r.next.key; S.phase = "asking";
    return say(intro + r.next.ask, introHi + r.next.ask_hi);
  }
  if (intro) bubble("bot", esc(intro.trim()));
  S.phase = "confirm"; return readback(null);
}

async function readback(only) {
  const r = await api("/api/readback", { doc_type: S.doc, fields: S.fields, only });
  $("confirm-bar").hidden = false;
  if (!r.display) return draftLetter();
  return say(r.display, r.speak);
}

async function onConfirmReply(text) {
  if (isYes(text)) return draftLetter();
  if (isNoOnly(text)) {
    return say("Kya badalna hai? Jaise: “meter number 4471 2039 hai” ya “naam Ramesh Kumar Yadav hai”.",
      "क्या बदलना है? जैसे, मीटर नंबर चार चार सात एक, दो शून्य तीन नौ है।");
  }
  const r = await api("/api/understand", { transcript: text, doc_type: S.doc, fields: S.fields, mode: "correction" });
  for (const w of r.warnings || []) bubble("sys", esc(w));
  S.fields = r.fields; renderFields(r.changed);
  if (r.changed.length) return readback(r.changed);
  return say("Samajh nahi aaya kya badalna hai. Field ka naam aur nayi value boliye, ya upar field par tap karke badliye.",
    "समझ नहीं आया क्या बदलना है। फ़ील्ड का नाम और नई जानकारी बोलिए।");
}

async function draftLetter(lang = S.lang) {
  $("confirm-bar").hidden = true;
  S.phase = "drafting"; status("Letter likh raha hoon…");
  bubble("sys", "Letter likh raha hoon…");
  const r = await api("/api/draft", { doc_type: S.doc, fields: S.fields, lang });
  showLetter(r);
  saveRecent();
  S.phase = "offer-read";
  return say("Aapka letter tayyar hai. Main padh kar sunaun?", "आपका पत्र तैयार है। क्या मैं पढ़कर सुनाऊँ?");
}

function showLetter(r) {
  S.letter = r.letter; S.letterLang = r.lang;
  const L = r.letter, hi = r.lang === "hi";
  const fmt = (s) => esc(s).replace(/\[[^\]]+\]/g, (m) => `<span class="blank">${m}</span>`);
  $("letter").innerHTML =
    `<p class="to">${L.to_lines.map(fmt).join("\n")}</p>` +
    `<p class="date">${hi ? "दिनांक" : "Date"}: ${esc(L.date)}</p>` +
    `<p class="subject">${hi ? "विषय" : "Subject"}: ${fmt(L.subject)}</p>` +
    `<p>${fmt(L.salutation)}</p>` + L.body.map((p) => `<p>${fmt(p)}</p>`).join("") +
    `<p>${fmt(L.closing)}</p><p class="sign">${L.sign_lines.map(fmt).join("\n")}</p>`;
  $("letter").lang = hi ? "hi" : "en";
  const w = (r.warnings || []).join(" ");
  $("warn").hidden = !w; $("warn").textContent = w;
  $("preview").hidden = false; $("shortcuts").hidden = true; $("convo").classList.add("compact");
  $("preview").scrollIntoView({ behavior: "smooth" });
}

function letterPlainText() { return $("letter").innerText.replace(/\n{3,}/g, "\n\n").trim(); }

async function readLetter() {
  S.phase = "preview";
  await speak(letterPlainText(), S.letterLang === "hi" ? "hi-IN" : "en-IN");
  enterPreview();
}
function enterPreview() {
  S.phase = "preview";
  bubble("sys", "Badlav ke liye “🎙 Voice se badlo” dabaiye — jaise “thoda aur polite banao” ya “Hindi mein karo”.");
}

async function editByVoice(text) {
  if (/padh|sunao|read/i.test(text) && text.split(/\s+/).length <= 4) return readLetter();
  if (/^(naya|new)\b/i.test(text)) return reset();
  const r = await api("/api/edit", { doc_type: S.doc, fields: S.fields, letter: S.letter, lang: S.letterLang, instruction: text });
  if (r.source !== "none") showLetter(r);
  await say(r.summary, r.summary, { listenAfter: false });
}

// ---------------------------------------------------------------- fields panel
function renderFields(changed = []) {
  const t = tpl(); if (!t) return;
  $("doc-title").hidden = false; $("doc-title").textContent = `${t.title_en} · ${t.title_hi}`;
  const box = $("fields"); box.hidden = false; box.innerHTML = "";
  for (const f of t.fields) {
    const v = S.fields[f.key];
    if (!v && !f.required) continue;
    const b = document.createElement("button");
    b.className = `field ${f.required ? "req" : ""} ${v ? "" : "missing"} ${changed.includes(f.key) ? "flash" : ""}`;
    b.innerHTML = `<span class="k">${esc(f.en)}</span>${v ? esc(v) : "—"}`;
    b.title = "Tap to edit";
    b.onclick = () => {
      const nv = prompt(`${f.en} / ${f.hi}`, v || "");
      if (nv !== null) { S.fields[f.key] = nv.trim(); if (!nv.trim()) delete S.fields[f.key]; renderFields([f.key]); }
    };
    box.appendChild(b);
  }
}

// ---------------------------------------------------------------- start / reset / recent
async function startDoc(docId) {
  if (S.busy) return;
  reset(false);
  beginConvo();
  S.doc = docId; S.phase = "asking"; S.autoListen = true;
  renderFields();
  const r = await api("/api/understand", { transcript: "", doc_type: docId, fields: {}, mode: "first" });
  S.asked = 1; S.current = r.next.key;
  await say(`${tpl().title_en}. ${r.next.ask}`, `${tpl().title_hi}। ${r.next.ask_hi}`);
}

function reset(clearChat = true) {
  stopSpeaking(); if (stopRecording) stopRecording();
  Object.assign(S, { phase: "start", doc: null, fields: {}, asked: 0, current: null, retries: 0, letter: null });
  $("fields").hidden = true; $("doc-title").hidden = true; $("confirm-bar").hidden = true;
  $("preview").hidden = true; $("shortcuts").hidden = false; $("convo").classList.remove("compact");
  if (clearChat) {
    $("bubbles").innerHTML = "";
    $("hero").hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}

function saveRecent() {
  try {
    const list = JSON.parse(localStorage.getItem("steno_letters") || "[]");
    list.unshift({ t: Date.now(), title: tpl().title_en, name: S.fields.name || "", text: letterPlainText() });
    localStorage.setItem("steno_letters", JSON.stringify(list.slice(0, 10)));
  } catch (_) { /* storage may be blocked */ }
  renderRecent();
}
function renderRecent() {
  let list = [];
  try { list = JSON.parse(localStorage.getItem("steno_letters") || "[]"); } catch (_) {}
  $("recent").hidden = !list.length;
  $("recent-list").innerHTML = "";
  for (const it of list) {
    const li = document.createElement("li"), b = document.createElement("button");
    b.textContent = `${it.title} — ${it.name || "…"} · ${new Date(it.t).toLocaleDateString()}`;
    b.onclick = () => { navigator.clipboard?.writeText(it.text); status("Letter copy ho gaya"); };
    li.appendChild(b); $("recent-list").appendChild(li);
  }
}

// ---------------------------------------------------------------- wiring
function setLang(lang) {
  S.lang = lang;
  $("lang-en").classList.toggle("on", lang === "en"); $("lang-en").setAttribute("aria-pressed", lang === "en");
  $("lang-hi").classList.toggle("on", lang === "hi"); $("lang-hi").setAttribute("aria-pressed", lang === "hi");
  if (S.letter && S.letterLang !== lang && !S.busy) {
    S.busy = true;
    api("/api/draft", { doc_type: S.doc, fields: S.fields, lang }).then(showLetter)
      .catch((e) => bubble("sys", esc(e.message))).finally(() => { S.busy = false; });
  }
}

async function init() {
  S.cfg = await api("/api/config");
  const chip = $("mode-chip");
  chip.textContent = S.cfg.ai ? `${S.cfg.provider} on` : "Basic mode · key not set";
  chip.className = "mode" + (S.cfg.ai ? " on" : "");
  chip.title = S.cfg.message || "Sarvam speech-to-text, drafting and voice are on";
  if (!window.isSecureContext) {
    $("banner").hidden = false;
    $("banner").textContent = "Mic needs HTTPS (or localhost). Open the secure link, or type below meanwhile.";
  } else if (!S.cfg.ai && !SR) {
    $("banner").hidden = false;
    $("banner").textContent = IS_BRAVE
      ? "Brave blocks the browser's built-in speech recognition. Open this page in Chrome, or run Steno with a Sarvam key (then the mic works in Brave too). You can also type below."
      : "This browser has no built-in speech recognition. Use Chrome, add a Sarvam key, or type below.";
  }
  for (const t of S.cfg.templates) {
    const b = document.createElement("button"); b.textContent = t.chip; b.onclick = () => startDoc(t.id);
    $("chips").appendChild(b);
  }
  renderRecent();
  if (window.speechSynthesis) speechSynthesis.getVoices();

  $("mic").onclick = async () => {
    if (S.listening) { stopRecording && stopRecording(); return; }
    if (S.speaking) { stopSpeaking(); }
    S.autoListen = true;
    if (!S.greeted && S.phase === "start") {
      S.greeted = true;
      beginConvo();
      bubble("bot", "<b>Boliye, kya likhwana hai?</b>");
      await speak("बोलिए, क्या लिखवाना है?");
    }
    startListening();
  };
  $("type-form").onsubmit = (e) => {
    e.preventDefault();
    const v = $("type-input").value.trim(); if (!v || S.busy) return;
    $("type-input").value = ""; S.autoListen = false; handleUser(v);
  };
  $("yes").onclick = () => { if (!S.busy) { stopSpeaking(); handleUser("haan, sahi hai"); } };
  $("no").onclick = () => { if (!S.busy) { stopSpeaking(); handleUser("nahi"); } };
  $("lang-en").onclick = () => setLang("en");
  $("lang-hi").onclick = () => setLang("hi");
  $("act-read").onclick = () => readLetter();
  $("act-voice").onclick = () => { S.phase = "preview"; S.autoListen = false; startListening(); };
  $("act-print").onclick = () => window.print();
  $("act-wa").onclick = () => window.open("https://wa.me/?text=" + encodeURIComponent(letterPlainText()), "_blank");
  $("act-copy").onclick = async () => {
    try { await navigator.clipboard.writeText(letterPlainText()); status("Letter copy ho gaya"); }
    catch (_) { status("Copy nahi hua — letter select karke copy karein"); }
  };
  $("act-new").onclick = () => reset();
  $("more").onclick = () => $("convo").classList.remove("compact");
  $("del-all").onclick = () => { localStorage.removeItem("steno_letters"); renderRecent(); };
}

window.steno = { S, handleUser, startDoc, reset };   // used by the automated browser test
init().catch((e) => { $("banner").hidden = false; $("banner").textContent = "Could not reach the Steno server: " + e.message; });
