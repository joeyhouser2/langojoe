// Pure vocabulary logic: statuses, coverage, review scheduling. No DOM, no storage.
// A vocab object maps "lang:lemma|POS" to { status, box, due, added, lemma, pos, gloss, ctx, word }.

export const DAY = 24 * 60 * 60 * 1000;
export const BOXES = [0, 1, 3, 7, 14, 30, 60]; // days until the next review, per box
const AGAIN_DELAY = 10 * 60 * 1000;
const GRAMMAR_POS = new Set(["DET", "ADP", "PRON", "CCONJ", "SCONJ", "AUX", "PART"]);
const SENT_END = new Set([".", "!", "?", "\u2026"]);
const ABBREVIATIONS = new Set(["M", "Mme", "Mlle", "MM", "Dr", "Hr", "Nr", "St", "Fr", "Prof"]); // as in pipeline/tokens.py
const CLOSERS = new Set(['"', "\u00bb", "\u201d", "\u2019", ")", "\u201c"]);

export const keyOf = (lang, lemma, pos) => `${lang}:${lemma}|${pos}`;

const NON_WORD = new Set(["PUNCT", "NUM", "SYM", "BR"]);
export const isWord = (tok) => !NON_WORD.has(tok.p);
export const isCountable = (tok) => isWord(tok) && tok.p !== "PROPN";

export function tokenParts(tok) {
  if (!isWord(tok)) return [];
  return tok.parts && tok.parts.length ? tok.parts : [{ l: tok.l, p: tok.p, m: tok.m, k: tok.k, kw: tok.kw, c: tok.c }];
}

export function tokenKeys(lang, tok) {
  return tokenParts(tok).map((p) => keyOf(lang, p.l, p.p));
}

export function statusOf(vocab, keys) {
  if (keys.length === 0) return "none";
  let allKnown = true;
  let anyLearning = false;
  for (const k of keys) {
    const s = vocab[k] ? vocab[k].status : "new";
    if (s !== "known") allKnown = false;
    if (s === "learning") anyLearning = true;
  }
  return allKnown ? "known" : anyLearning ? "learning" : "new";
}

// info: { lemma, pos, gloss, ctx, word } (all optional) stored with the word for review.
export function setStatus(vocab, key, status, now, info = {}) {
  const next = { ...vocab };
  const prev = vocab[key];
  if (status === "new") {
    delete next[key];
    return next;
  }
  if (status === "known") {
    next[key] = { ...(prev || {}), ...info, status: "known", added: (prev && prev.added) || now };
    delete next[key].due;
    delete next[key].box;
    return next;
  }
  const keepSchedule = prev && prev.status === "learning";
  next[key] = {
    ...(prev || {}), ...info,
    status: "learning",
    added: (prev && prev.added) || now,
    box: keepSchedule ? prev.box : 0,
    due: keepSchedule ? prev.due : now,
  };
  return next;
}

export function dueCards(vocab, lang, now) {
  return Object.entries(vocab)
    .filter(([k, v]) => k.startsWith(lang + ":") && v.status === "learning" && v.due <= now)
    .sort((a, b) => a[1].due - b[1].due);
}

export function learningCount(vocab, lang) {
  return Object.entries(vocab).filter(([k, v]) => k.startsWith(lang + ":") && v.status === "learning").length;
}

export function grade(vocab, key, good, now) {
  const entry = vocab[key];
  if (!entry || entry.status !== "learning") return vocab;
  const next = { ...vocab };
  if (!good) {
    next[key] = { ...entry, box: 0, due: now + AGAIN_DELAY };
    return next;
  }
  const box = (entry.box || 0) + 1;
  if (box >= BOXES.length) {
    const done = { ...entry, status: "known" };
    delete done.box;
    delete done.due;
    next[key] = done;
    return next;
  }
  next[key] = { ...entry, box, due: now + BOXES[box] * DAY };
  return next;
}

export function coverage(tokens, vocab, lang) {
  let total = 0, known = 0, learning = 0;
  const unseen = new Set();
  for (const t of tokens) {
    if (!isCountable(t)) continue;
    const keys = tokenKeys(lang, t);
    const st = statusOf(vocab, keys);
    total++;
    if (st === "known") known++;
    else if (st === "learning") learning++;
    else keys.forEach((k) => { if (!vocab[k]) unseen.add(k); });
  }
  const pct = (n) => (total ? Math.round((100 * n) / total) : 0);
  return { total, known, learning, newTokens: total - known - learning,
           uniqueNew: unseen.size, pctKnown: pct(known), pctSeen: pct(known + learning) };
}

export function bulkKnownGrammar(vocab, tokens, lang, now) {
  let next = vocab;
  let changed = 0;
  for (const t of tokens) {
    if (!isCountable(t)) continue;
    for (const part of tokenParts(t)) {
      if (!GRAMMAR_POS.has(part.p)) continue;
      const key = keyOf(lang, part.l, part.p);
      if (next[key]) continue; // never override learning or known
      next = setStatus(next, key, "known", now, { lemma: part.l, pos: part.p });
      changed++;
    }
  }
  return { vocab: next, changed };
}

export function tokenText(tok, modern) {
  return modern && tok.n ? tok.n : tok.t;
}

// The sentence containing tokens[i], as plain text, for review cards.
// Index range [a, b] of the sentence containing tokens[i].
export function sentenceRange(tokens, i) {
  // the full stop of "M. Seguin" ends nothing
  const ends = (k) => SENT_END.has(tokens[k].t) && !(tokens[k].t === "." && k > 0 && ABBREVIATIONS.has(tokens[k - 1].t));
  let a = i;
  while (a > 0 && !ends(a - 1) && !CLOSERS.has(tokens[a - 1].t)) a--;
  let b = i;
  while (b < tokens.length - 1 && !ends(b)) b++;
  while (b < tokens.length - 1 && CLOSERS.has(tokens[b + 1].t)) b++;
  return [a, b];
}

export function sentenceAround(tokens, i) {
  const [a, b] = sentenceRange(tokens, i);
  const slice = tokens.slice(a, b + 1);
  return slice
    .map((t, k) => (t.p === "BR" ? " / " : t.t + (t.s && k < slice.length - 1 ? " " : "")))
    .join("")
    .replace(/\s+/g, " ")
    .trim();
}

// The verse line containing tokens[i] (lines are separated by BR tokens).
export function lineRange(tokens, i) {
  let a = i;
  while (a > 0 && tokens[a - 1].p !== "BR") a--;
  let b = i;
  while (b < tokens.length - 1 && tokens[b + 1].p !== "BR") b++;
  return [a, b];
}

export function lineAround(tokens, i) {
  const [a, b] = lineRange(tokens, i);
  const slice = tokens.slice(a, b + 1);
  return slice.map((t, k) => t.t + (t.s && k < slice.length - 1 ? " " : "")).join("").trim();
}

// Context shown on review cards: the line for poems, the sentence for prose.
export function contextRange(tokens, i, form) {
  return form === "poem" ? lineRange(tokens, i) : sentenceRange(tokens, i);
}

export function contextAround(tokens, i, form) {
  return form === "poem" ? lineAround(tokens, i) : sentenceAround(tokens, i);
}

/* ---- word list and backup ---- */
const lemmaOfKey = (key) => key.slice(key.indexOf(":") + 1, key.lastIndexOf("|"));
const posOfKey = (key) => key.slice(key.lastIndexOf("|") + 1);
// Lower case without accents, so a search for "etre" finds "être".
export const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export function wordCounts(vocab, lang) {
  const c = { known: 0, learning: 0 };
  for (const [k, v] of Object.entries(vocab)) if (k.startsWith(lang + ":") && v.status in c) c[v.status]++;
  return c;
}

// status: "all" | "learning" | "known"; query matches the word, its meaning or the form it was saved from.
export function wordList(vocab, lang, { status = "all", query = "" } = {}) {
  const q = fold(query.trim());
  return Object.entries(vocab)
    .filter(([k, v]) => k.startsWith(lang + ":") && (status === "all" || v.status === status))
    .map(([key, v]) => ({ ...v, key, lemma: v.lemma || lemmaOfKey(key), pos: v.pos || posOfKey(key) }))
    .filter((e) => !q || [e.lemma, e.word, e.gloss].some((s) => fold(s).includes(q)))
    .sort((a, b) => a.lemma.localeCompare(b.lemma, lang, { sensitivity: "base" }) || a.pos.localeCompare(b.pos));
}

export const BACKUP_FORMAT = "langojoe-words";
const KEY_RE = /^[a-z]{2}:.+\|[A-Z]+$/;
const TEXT_FIELDS = ["lemma", "pos", "gloss", "also", "ctx", "word"];

export function makeBackup(vocab, now) {
  return { format: BACKUP_FORMAT, version: 1, exported: new Date(now).toISOString(), words: vocab };
}

// Keep only fields the reader uses, with the right types.
function cleanEntry(v) {
  const out = { status: v.status };
  for (const f of TEXT_FIELDS) if (typeof v[f] === "string") out[f] = v[f];
  if (Number.isFinite(v.added)) out.added = v.added;
  if (v.status === "learning") {
    out.box = Number.isInteger(v.box) && v.box >= 0 && v.box < BOXES.length ? v.box : 0;
    out.due = Number.isFinite(v.due) ? v.due : 0;
  }
  return out;
}

// More progress wins: known beats learning, and a later review box beats an earlier one.
const progress = (v) => (v.status === "known" ? BOXES.length : v.box || 0);

// Merge a backup into the current words. Nothing is deleted.
export function mergeBackup(vocab, data) {
  const words = data && data.format === BACKUP_FORMAT && data.words;
  if (!words || typeof words !== "object") throw new Error("This file is not a LangoJoe word backup.");
  const next = { ...vocab };
  let added = 0, updated = 0;
  for (const [key, v] of Object.entries(words)) {
    if (!KEY_RE.test(key) || !v || (v.status !== "known" && v.status !== "learning")) continue;
    const entry = cleanEntry(v);
    const cur = next[key];
    if (!cur) { next[key] = entry; added++; }
    else if (progress(entry) > progress(cur)) {
      const merged = { ...cur, ...entry };
      if (entry.status === "known") { delete merged.box; delete merged.due; }
      next[key] = merged; updated++;
    }
  }
  return { vocab: next, added, updated };
}

// Where the saved word form sits in its sentence, as a whole word ("da" not inside "das"); -1 if absent.
export function wordIndex(ctx, word) {
  if (!ctx || !word) return -1;
  const isLetter = (ch) => !!ch && /[\p{L}\p{M}]/u.test(ch);
  for (let at = ctx.indexOf(word); at >= 0; at = ctx.indexOf(word, at + 1)) {
    if (!isLetter(ctx[at - 1]) && !isLetter(ctx[at + word.length])) return at;
  }
  return ctx.indexOf(word);
}
