// Read aloud with the browser's own voices (Web Speech API). Nothing is sent to
// a server by this code; some browsers use online voices of their own.
const synth = typeof window !== "undefined" ? window.speechSynthesis : null;
const LOCALES = { fr: "fr-FR", de: "de-DE", pl: "pl-PL", en: "en-US" };

export const canSpeak = () => !!synth && typeof SpeechSynthesisUtterance !== "undefined";

function voiceFor(lang) {
  const voices = synth.getVoices();
  const want = LOCALES[lang] || lang;
  const local = (v) => v.localService ? 0 : 1;
  return voices.filter((v) => v.lang.replace("_", "-") === want).sort((a, b) => local(a) - local(b))[0]
    || voices.find((v) => v.lang.toLowerCase().startsWith(lang)) || null;
}

export function hasVoice(lang) {
  return canSpeak() && !!voiceFor(lang);
}

// Voices load asynchronously in Chrome; call back once they are known.
export function onVoices(cb) {
  if (!canSpeak()) return;
  if (synth.getVoices().length) cb();
  synth.addEventListener("voiceschanged", cb, { once: true });
}

// Each speak() call is a run; events from a cancelled run are ignored.
let run = 0;

export function stop() {
  run++;
  if (canSpeak()) synth.cancel();
}

export const speaking = () => canSpeak() && (synth.speaking || synth.pending);

// Speak a list of passages in order. `onStep(i)` fires as each starts; `onEnd` once at the end or on stop.
export function speak(passages, lang, { rate = 0.9, onStep, onEnd } = {}) {
  if (!canSpeak()) return;
  stop();
  const mine = run;
  const live = (fn) => (...args) => { if (mine === run && fn) fn(...args); };
  const list = (Array.isArray(passages) ? passages : [passages]).map((p) => p.trim()).filter(Boolean);
  if (!list.length) { onEnd && onEnd(); return; }
  const voice = voiceFor(lang);
  list.forEach((text, i) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = LOCALES[lang] || lang;
    if (voice) u.voice = voice;
    u.rate = rate;
    if (onStep) u.onstart = live(() => onStep(i));
    if (i === list.length - 1 && onEnd) { u.onend = live(onEnd); u.onerror = live(onEnd); }
    synth.speak(u);
  });
}

// Say one short text; resolves true when it has been spoken, false when stopped or refused.
// Some browsers lose the end event, so a generous timer keeps a listener from getting stuck.
export function say(text, lang, { rate = 0.9 } = {}) {
  if (!canSpeak()) return Promise.resolve(false);
  const mine = run;
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(text);
    u.lang = LOCALES[lang] || lang;
    const voice = voiceFor(lang);
    if (voice) u.voice = voice;
    u.rate = rate;
    const timer = setTimeout(() => done(true), 6000 + (text.length * 200) / rate);
    const done = (ok) => { clearTimeout(timer); resolve(ok && mine === run); };
    u.onend = () => done(true);
    u.onerror = () => done(false);
    synth.speak(u);
  });
}

// Plain text of a run of tokens, spoken in modern spelling so the voice pronounces it correctly.
export function spokenText(tokens) {
  let out = "";
  for (const tok of tokens) {
    if (tok.p === "BR") {
      out = out.trimEnd();
      if (out && !/[,.;:!?\u2026\u00bb"]$/.test(out)) out += ",";
      out += " ";
      continue;
    }
    out += (tok.n || tok.t) + (tok.s ? " " : "");
  }
  return out.replace(/\s+/g, " ").trim();
}
