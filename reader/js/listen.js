// Listen mode: turns a chapter (or a word list) into short passages, each with its English,
// and into the spoken steps for one passage. No DOM and no speech here, so it can be tested.
import { spokenText } from "./audio.js";

export const LISTEN_DEFAULTS = { english: true, repeat: true, rate: 0.85, gap: 1, next: true };
const LINES_AT_ONCE = 2; // verse: a couplet is short enough to remember, long enough to make sense
const hasWord = (s) => /\p{L}/u.test(s);

function verseLines(tokens) {
  const out = [[]];
  for (const tok of tokens) (tok.p === "BR" ? out.push([]) : out[out.length - 1].push(tok));
  return out.filter((l) => l.length);
}

/** [{ src, say, en }] in reading order. `src` is shown as printed, `say` is in modern spelling. */
export function passages(chapter, form) {
  const out = [];
  const add = (tokens, en) => {
    const say = spokenText(tokens);
    if (hasWord(say)) out.push({ src: printed(tokens), say, en: en || null });
  };
  chapter.paragraphs.forEach((para, pi) => {
    const units = chapter.en && chapter.en[pi];
    if (form !== "poem") {
      if (units) units.forEach(([a, b, en]) => add(para.slice(a, b), en));
      else add(para, null);
      return;
    }
    const lines = verseLines(para);
    const en = units ? units.flatMap((u) => u[2].split("\n")).filter((l) => l.trim()) : [];
    if (units && en.length !== lines.length) { add(para, en.join(" ")); return; }
    for (let i = 0; i < lines.length; i += LINES_AT_ONCE) {
      const group = lines.slice(i, i + LINES_AT_ONCE);
      const tokens = group.flatMap((l, k) => (k ? [{ t: "\n", p: "BR" }, ...l] : l));
      add(tokens, units ? en.slice(i, i + LINES_AT_ONCE).join("\n") : null);
    }
  });
  return out;
}

function printed(tokens) {
  return tokens.map((t) => (t.p === "BR" ? "\n" : t.t + (t.s ? " " : ""))).join("").replace(/ *\n */g, "\n").trim();
}

/** Saved words as passages: the word, its meaning, and the word again. */
export function wordPassages(words) {
  return words.filter((w) => w.lemma && w.gloss).map((w) => ({
    src: w.lemma, say: w.lemma, en: w.gloss.replace(/\s*\([^)]*\)/g, "").trim() || w.gloss, note: w.ctx || "",
  }));
}

/** What to say for one passage: original, English, then the original again more slowly. */
export function steps(passage, lang, opts) {
  const out = [{ text: passage.say, lang, rate: opts.rate }];
  if (opts.english && passage.en) out.push({ text: passage.en.replace(/\s*\n\s*/g, " "), lang: "en", rate: 1 });
  if (opts.repeat) out.push({ text: passage.say, lang, rate: Math.max(0.5, +(opts.rate * 0.75).toFixed(2)) });
  return out;
}

/** Some browsers cut off speech after about 15 seconds, so long sentences are said in pieces. */
export function pieces(text, max = 180) {
  const out = [];
  let rest = text.trim();
  while (rest.length > max) {
    const head = rest.slice(0, max);
    const at = Math.max(...[", ", "; ", ": ", ". ", "! ", "? "].map((m) => head.lastIndexOf(m)));
    const cut = at > max / 3 ? at + 1 : Math.max(head.lastIndexOf(" "), 1);
    out.push(rest.slice(0, cut).trim());
    rest = rest.slice(cut).trim();
  }
  if (rest) out.push(rest);
  return out;
}
