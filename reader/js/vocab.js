// Pure vocabulary logic: statuses, coverage, review scheduling. No DOM, no storage.
// A vocab object maps "lang:lemma|POS" to { status, box, due, added, lemma, pos, gloss, ctx, word }.

export const DAY = 24 * 60 * 60 * 1000;
export const BOXES = [0, 1, 3, 7, 14, 30, 60]; // days until the next review, per box
const AGAIN_DELAY = 10 * 60 * 1000;
const GRAMMAR_POS = new Set(["DET", "ADP", "PRON", "CCONJ", "SCONJ", "AUX", "PART"]);
const SENT_END = new Set([".", "!", "?", "\u2026"]);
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
  let a = i;
  while (a > 0 && !SENT_END.has(tokens[a - 1].t) && !CLOSERS.has(tokens[a - 1].t)) a--;
  let b = i;
  while (b < tokens.length - 1 && !SENT_END.has(tokens[b].t)) b++;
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
