import { h, fill } from "./dom.js";
import * as V from "./vocab.js";
import { describeFeats, posLabel } from "./morph.js";
import { senseView, summaryGloss, alsoGlosses } from "./senses.js";
import * as A from "./audio.js";
import { ancientRoots, readOrigin } from "./roots.js";
import * as L from "./listen.js";

const VOCAB_KEY = "langojoe.vocab.v1";
const PREFS_KEY = "langojoe.prefs.v1";
const LANG_NAMES = { fr: "Fran\u00e7ais", de: "Deutsch", pl: "Polski" };
const LANG_REVIEW = { fr: "French", de: "German", pl: "Polish" };

const root = document.getElementById("app");
const desktopToken = new URLSearchParams(location.search).get("desktop");
// Keep the connection open while this desktop reader window is alive.
const desktopConnection = desktopToken && new EventSource(`/_desktop/${encodeURIComponent(desktopToken)}`);
const cache = new Map();
let library = null;
let art = null; // illustrations above chapters: reader/art/art.json, keyed "textId/chapterIndex"
let vocab = load(VOCAB_KEY, {});
let resizeHandler = null;
let notePlace = null; // set by the reader page: saves where you are, for Continue reading
let lastLang = "fr"; // language of the last text opened, for the My words link
let prefs = Object.assign({ modern: false, scale: 1, english: false }, load(PREFS_KEY, {}));

function load(key, fallback) {
  try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; }
  catch { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode: keep in memory */ }
}
const saveVocab = () => save(VOCAB_KEY, vocab);
const savePrefs = () => save(PREFS_KEY, prefs);

// The last text opened: { id, ci: chapter, p: paragraph at the top of the screen, part: chapter title }
const PLACE_KEY = "langojoe.place";
let placeTimer = null;
window.addEventListener("scroll", () => {
  if (placeTimer || !notePlace) return;
  placeTimer = setTimeout(() => { placeTimer = null; if (notePlace) notePlace(); }, 400);
}, { passive: true });

function continueLink() {
  const place = load(PLACE_KEY, null);
  const t = place && library.texts.find((x) => x.id === place.id);
  if (!t) return null;
  return h("p", { class: "continue" }, "Continue reading: ",
    h("a", { href: `#/read/${encodeURIComponent(t.id)}/${place.ci || 0}${place.p ? `/${place.p}` : ""}`, lang: t.lang }, t.title),
    t.chapters > 1 && place.part ? [", ", h("span", { lang: t.lang }, place.part)] : null);
}

async function getJSON(url) {
  const res = await fetch(url, { cache: "no-cache" }); // revalidate: fresh after edits, cheap when hosted
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}
// A text is one file, or (on the hosted site) a folder: index.json with the chapter
// titles, then one file per chapter holding its paragraphs and the dictionary entries
// they use. Long texts then open with a small download instead of several MB.
async function getText(id) {
  if (!cache.has(id)) {
    const meta = library.texts.find((t) => t.id === id);
    if (!meta) throw new Error(`Unknown text: ${id}`);
    cache.set(id, await getJSON(`../data/texts/${meta.dir ? `${meta.dir}/index.json` : meta.file}`));
  }
  return cache.get(id);
}
async function getChapter(id, text, ci) {
  if (!text.split) {
    // Local reader: the English comes from data/translations (the hosted build puts it in each chapter).
    if (!cache.has(`${id}/en`)) cache.set(`${id}/en`, getJSON(`../data/translations/${id}.json`).catch(() => null));
    const tr = await cache.get(`${id}/en`);
    return { ...text.chapters[ci], lexicon: text.lexicon, en: localEnglish(text.chapters[ci], tr && tr.chapters[ci]) };
  }
  const key = `${id}/${ci}`;
  if (!cache.has(key)) {
    const meta = library.texts.find((t) => t.id === id);
    cache.set(key, getJSON(`../data/texts/${meta.dir}/${ci}.json`).then(
      (c) => ({ ...c, title: text.chapters[ci].title }),
      (err) => { cache.delete(key); throw err; }));
  }
  return cache.get(key);
}

/* ------------------------------------------------------------------ chrome */
function topBar() {
  const now = Date.now();
  // One "Review" with a link per language, so the bar stays on one line.
  const links = Object.entries(LANG_REVIEW).flatMap(([lang, name], i) => {
    const n = V.dueCards(vocab, lang, now).length;
    return [i ? " \u00b7 " : "", h("a", { href: `#/review/${lang}`, title: `Review ${name}: ${n} due` }, name, n ? h("span", { class: "due" }, ` (${n} due)`) : null)];
  });
  return h("header", { class: "bar" },
    h("a", { class: "wordmark", href: "#/" }, h("img", { class: "wordmark-icon", src: "icons/langojoe-192.png", alt: "" }), "LangoJoe"),
    h("a", { class: "nav", href: "#/" }, "Library"),
    h("a", { class: "nav", href: `#/words/${lastLang}` }, "My words"),
    h("a", { class: "nav", href: "#/guide" }, "How to use"),
    h("a", { class: "nav", href: "#/support" }, "Support"),
    h("span", { class: "nav review-nav" }, "Review: ", ...links));
}

function showError(err) {
  fill(root, topBar(), h("div", { class: "empty" },
    h("h2", {}, "Something went wrong"),
    h("p", {}, String(err.message || err)),
    h("p", {}, "If the library will not load, start the app with python serve.py and open the address it prints.")));
}

/* ----------------------------------------------------------------- library */
function renderLibrary() {
  const groups = {};
  for (const t of library.texts) (groups[t.lang] = groups[t.lang] || []).push(t);
  // Easiest first: A1 to C2, then by year, then by title.
  const LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"];
  const rank = (t) => (LEVELS.includes(t.level) ? LEVELS.indexOf(t.level) : LEVELS.length);
  for (const list of Object.values(groups)) {
    list.sort((a, b) => rank(a) - rank(b) || (a.year || 0) - (b.year || 0) || a.title.localeCompare(b.title));
  }
  const langOrder = Object.keys(groups).sort((a, b) => Object.keys(LANG_NAMES).indexOf(a) - Object.keys(LANG_NAMES).indexOf(b));

  const specimen = h("div", { class: "intro" },
    h("div", {},
      h("h1", {}, "Read French, German and Polish classics, verse included, with the grammar explained beside every word."),
      h("p", {}, "Click a word to see its dictionary form, what the ending means, and the meaning that fits this sentence. Older spellings and poetic elisions are expanded so you can learn from the text as it was printed."),
      h("p", { class: "new-here" }, "New here? ", h("a", { href: "#/guide" }, "See how to use LangoJoe"), ".")),
    h("div", {},
      h("p", { class: "specimen", lang: "fr" }, "C\u2019est ", h("span", { class: "hist-word" }, "icy"), " un livre de bonne ", h("span", { class: "hist-word" }, "foy"), "."),
      h("div", { class: "specimen-note" },
        h("b", {}, "icy"), " is the 1580 spelling of ", h("b", {}, "ici"), " (here). ",
        h("b", {}, "foy"), " is ", h("b", {}, "foi"), " (faith). LangoJoe keeps the printed form and shows the modern one.")));

  const blocks = langOrder.map((lang) =>
    h("section", { class: "lang-block" },
      h("h2", { lang }, LANG_NAMES[lang] || lang),
      h("ul", { class: "rows" }, groups[lang].map((t) =>
        h("li", { class: "row" },
          h("div", {},
            h("a", { class: "title", href: `#/read/${t.id}/0`, lang }, t.title),
            h("div", { class: "by" }, `${t.author}${t.year ? `, ${t.year}` : ""}`)),
          h("div", { class: "facts" },
            t.era === "historical" ? h("span", { class: "hist" }, "original spelling ") : null,
            t.form === "poem" ? h("span", { class: "hist" }, "verse ") : null,
            `${t.words} words, ${t.chapters} ${partName(t)}`,
            t.level ? h("span", { class: "level", title: "Rough reading level" }, t.level) : null))))));

  fill(root, topBar(), continueLink(), specimen, ...blocks, siteFooter());
}

// What a text's parts are called on its card: "scenes" for Faust, "fables", "tales"...
// (set per text in data/site.json); otherwise poems for verse, chapters for prose.
function partNames(t) {
  return Array.isArray(t.parts) && t.parts.length === 2 ? t.parts
    : t.form === "poem" ? ["poem", "poems"] : ["chapter", "chapters"];
}
function partName(t) {
  const [one, many] = partNames(t);
  return t.chapters === 1 ? one : many;
}

// Your donation page (Ko-fi, GitHub Sponsors, ...). Left empty, the Support page says donations open soon.
const DONATE_URL = "";
const REPO_URL = "https://github.com/joeyhouser2/langojoe";
const SISTERS = [
  { name: "Kevilex", href: "https://kevilex.com/", what: "Read Ancient Greek and Old English, with the dictionary entry and grammar of every word beside the text." },
  { name: "Lectio", href: "https://lectio.studiuminstitute.org/", what: "Greek and Latin texts with English, from the Studium Institute." },
];

// A new GitHub issue with the title and body filled in. Readers need a GitHub account to send it.
function issueLink(title, body) {
  return `${REPO_URL}/issues/new?${new URLSearchParams({ title, body })}`;
}

function siteFooter() {
  return h("footer", { class: "site-foot" },
    DONATE_URL ? h("p", { class: "support" },
      "LangoJoe is free and has no ads. If it helps you read, ",
      h("a", { href: DONATE_URL, rel: "noopener", target: "_blank" }, "support LangoJoe"), ".") : "",
    h("p", { class: "foot-links" },
      h("a", { href: "#/support" }, "Support and feedback"), " \u00b7 Sister readers: ",
      ...SISTERS.flatMap((x, i) => [i ? " and " : "", h("a", { href: x.href, target: "_blank", rel: "noopener" }, x.name)])),
    h("a", { href: "#/sources" }, "Sources and licences"),
    " \u00b7 Texts are in the public domain. Dictionary data from ",
    h("a", { href: "https://en.wiktionary.org/", rel: "noopener" }, "Wiktionary"),
    ", CC BY-SA 4.0.");
}

/* ----------------------------------------------------------------- sources */
const link = (href, text) => h("a", { href, rel: "noopener" }, text || href);

async function renderSources() {
  let sources = {};
  try { sources = await getJSON("../data/sources.json"); } catch { /* list texts without sources */ }
  if (!art) art = await getJSON("art/art.json").catch(() => ({}));
  // French, German, Polish: the same order as the library
  const place = (t) => (t ? Object.keys(LANG_NAMES).indexOf(t.lang) : 99);
  const texts = [...library.texts].sort((a, b) => place(a) - place(b));
  const pictures = Object.entries(art || {}).map(([key, a]) => {
    const [tid, ch] = key.split("/");
    return { tid, ch, a, t: library.texts.find((x) => x.id === tid) };
  }).sort((x, y) => place(x.t) - place(y.t));
  const rows = texts.map((t) => {
    const src = sources[t.id] || {};
    return h("tr", {},
      h("td", { lang: t.lang }, h("a", { href: `#/read/${t.id}/0` }, t.title)),
      h("td", {}, `${t.author}${t.year ? `, ${t.year}` : ""}`),
      h("td", {}, src.url ? link(src.url, src.source) : (src.source || "")));
  });
  fill(root, topBar(), h("article", { class: "prose" },
    h("h1", {}, "Sources and licences"),

    h("h2", {}, "Texts"),
    h("p", {}, "Every work in the library is in the public domain: the authors died long ago and the editions used are old. ",
      "The transcriptions come from Project Gutenberg, Wikisource and, for Polish, the free library Wolne Lektury; LangoJoe removed their headers, split the works into chapters ",
      "and poems, and added word-by-word analysis. Wikisource transcriptions are shared under ",
      link("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA 4.0"), "."),
    h("div", { class: "table-wrap" }, h("table", { class: "sources" },
      h("thead", {}, h("tr", {}, h("th", {}, "Text"), h("th", {}, "Author"), h("th", {}, "Source"))),
      h("tbody", {}, rows))),

    h("h2", {}, "Illustrations"),
    h("p", {}, "The pictures above the chapters are public-domain paintings, engravings and drawings from the same period and region as the texts where possible, ",
      "taken from Wikimedia Commons, the Cleveland Museum of Art and the Rijksmuseum. Each caption names the artist and links to the file's page, which gives its licence."),
    h("div", { class: "table-wrap" }, h("table", { class: "sources" },
      h("thead", {}, h("tr", {}, h("th", {}, "Text"), h("th", {}, "Picture"), h("th", {}, "Licence"))),
      h("tbody", {}, pictures.map(({ tid, ch, a, t }) => {
        return h("tr", {},
          h("td", {}, h("a", { href: `#/read/${tid}/${ch}` }, t ? t.title : tid)),
          h("td", {}, link(a.source, `${a.caption} (${a.artist}, ${a.year})`)),
          h("td", {}, a.licence));
      })))),

    h("h2", {}, "Dictionary"),
    h("p", {}, "Definitions, grammatical information and the Origin notes come from ",
      link("https://en.wiktionary.org/", "Wiktionary"), ", the free dictionary written by its contributors, ",
      "as extracted by ", link("https://kaikki.org/", "kaikki.org"), " (wiktextract by Tatu Ylonen). ",
      "Wiktionary's text is available under the ",
      link("https://creativecommons.org/licenses/by-sa/4.0/", "Creative Commons Attribution-ShareAlike 4.0 License"),
      " (and the GNU Free Documentation License). LangoJoe shortened and reordered some entries and, for each word in a text, ",
      "chose the sense that fits the passage. The dictionary data inside this site's text files (data/texts/*.json) is ",
      "shared under the same CC BY-SA 4.0 licence."),
    h("p", {}, "The choice of sense was made by rules and, for many words, by a language model running locally (Qwen). ",
      "These choices have not been checked word by word."),

    h("h2", {}, "Analysis"),
    h("p", {}, "Parts of speech and word forms were tagged with ", link("https://stanfordnlp.github.io/stanza/", "Stanza"),
      " (Stanford NLP Group, Apache License 2.0)."),

    h("h2", {}, "Fonts"),
    h("p", {}, link("https://github.com/octaviopardo/EBGaramond12", "EB Garamond"), " by Georg Duffner and Octavio Pardo, ",
      "served from this site under the ", link("https://openfontlicense.org/", "SIL Open Font License 1.1"), " (",
      h("a", { href: "fonts/OFL-EBGaramond.txt" }, "licence text"), ")."),

    h("h2", {}, "Audio"),
    h("p", {}, "Read-aloud uses the voices built into your browser or operating system. LangoJoe sends nothing anywhere; ",
      "some browsers use online voices of their own."),

    h("h2", {}, "Your data"),
    h("p", {}, "Your reading progress and review cards are stored only in this browser (local storage). ",
      "Clearing the browser's site data deletes them. ",
      "To keep your words or move them to another device, use Export backup on the ", h("a", { href: "#/words/fr" }, "My words"), " page."),
    h("p", {}, "LangoJoe has no accounts, cookies or ads, and never sends your words or reading anywhere. ",
      "The site is hosted by Cloudflare, which may count page visits in aggregate (without cookies) to report traffic; ",
      "your browser also downloads the texts from it as you read.")));
}

// Translation units of one chapter, as stored in data/translations: kept only where the paragraph
// count matches and every unit fits its paragraph (the build also checks a hash of the words).
function localEnglish(chapter, trChapter) {
  if (!trChapter || trChapter.paragraphs.length !== chapter.paragraphs.length) return null;
  const en = trChapter.paragraphs.map((p, i) =>
    p.u.length && p.u.every(([a, b]) => a < b && b <= chapter.paragraphs[i].length) ? p.u : null);
  return en.some(Boolean) ? en : null;
}
// The English unit (sentence, or stanza in verse) that holds token idx of paragraph pi.
function englishAt(en, pi, idx) {
  const units = en && en[pi];
  const u = units && units.find(([a, b]) => idx >= a && idx < b);
  return u ? u[2] : null;
}
const englishBlock = (text) => h("div", { class: "en", lang: "en" },
  ...text.split("\n").flatMap((line, i) => (i ? [h("br"), line] : [line])));

/* ------------------------------------------------------------------ reader */
async function renderReader(id, chapterIndex, startAt = 0) {
  if (!art) art = await getJSON("art/art.json").catch(() => ({}));
  const text = await getText(id);
  const ci = Math.min(Math.max(chapterIndex, 0), text.chapters.length - 1);
  const chapter = await getChapter(id, text, ci);
  const lexicon = chapter.lexicon;
  if (ci + 1 < text.chapters.length) getChapter(id, text, ci + 1).catch(() => {}); // fetch the next one early
  const lang = text.lang;
  const meta = library.texts.find((t) => t.id === id) || {};
  const partLabel = text.chapters.length > 1 ? partNames({ ...meta, form: text.form })[0] : "text";
  lastLang = lang;
  const historical = text.era === "historical";
  const flat = chapter.paragraphs.flat();
  let selected = null; // { el, para, idx }

  document.documentElement.style.setProperty("--scale", prefs.scale);

  const isPoem = text.form === "poem";
  const showEnglish = Boolean(prefs.english && chapter.en);
  const page = h("article", { class: "page" + (isPoem ? " poem" : ""), lang, tabindex: "0", "aria-label": `${text.title}, ${chapter.title}` });
  let lineNo = 0;
  const blocks = [];
  chapter.paragraphs.forEach((para, pi) => {
    const block = h(isPoem ? "div" : "p", { class: isPoem ? "stanza" : null });
    blocks.push(block);
    const newLine = () => {
      lineNo++;
      const el = h("span", { class: "verse", "data-n": lineNo === 1 || lineNo % 5 === 0 ? lineNo : null });
      block.append(el);
      return el;
    };
    let line = isPoem ? newLine() : block;
    para.forEach((tok, ti) => {
      if (tok.p === "BR") {
        if (isPoem) line = newLine();
        return;
      }
      if (!V.isWord(tok)) {
        line.append(document.createTextNode(tok.t + (tok.s ? " " : "")));
        return;
      }
      const span = h("span", { class: "w", "data-p": pi, "data-i": ti });
      span.textContent = V.tokenText(tok, prefs.modern);
      line.append(span);
      if (tok.s) line.append(document.createTextNode(" "));
    });
    const enUnits = showEnglish && chapter.en[pi];
    const enLines = isPoem && enUnits ? enUnits.flatMap((u) => u[2].split("\n")) : [];
    const verses = Array.from(block.children);
    if (enLines.length && enLines.length === verses.length) {
      // Verse: each English line sits beside its own line, so long stanzas cannot drift apart.
      block.classList.add("lines");
      verses.forEach((v, i) => v.after(h("span", { class: "en", lang: "en" }, enLines[i])));
      page.append(block);
    } else {
      page.append(enUnits
        ? h("div", { class: "pair" }, block, englishBlock(enUnits.map((u) => u[2]).join(isPoem ? "\n\n" : " ")))
        : block);
    }
  });

  const margin = h("aside", { class: "margin", hidden: true, "aria-live": "polite", "aria-label": "Word details" });
  const grid = h("div", { class: "reader-grid" + (showEnglish ? " with-en" : "") }, page, margin);
  const coverageLine = h("p", { class: "coverage" });
  const flash = h("p", { class: "flash", role: "status" });

  const spans = () => Array.from(page.querySelectorAll(".w"));
  const tokenOf = (el) => chapter.paragraphs[+el.dataset.p][+el.dataset.i];

  function refresh() {
    for (const el of spans()) {
      const tok = tokenOf(el);
      const st = V.statusOf(vocab, V.tokenKeys(lang, tok));
      el.className = "w s-" + st + (el === (selected && selected.el) ? " sel" : "") +
        (historical && !prefs.modern && tok.n ? " hist" : "");
    }
    const c = V.coverage(flat, vocab, lang);
    fill(coverageLine, 
      h("b", {}, `${c.pctKnown}%`), ` of the words in this ${partLabel} are marked known, `,
      h("b", {}, `${c.pctSeen}%`), ` known or learning. `,
      `${c.uniqueNew} dictionary words are new to you.`);
  }

  function setStatusFor(tok, status, ctxText) {
    const now = Date.now();
    for (const part of V.tokenParts(tok)) {
      const view = senseView(lexicon[`${part.l}|${part.p}`], part);
      vocab = V.setStatus(vocab, V.keyOf(lang, part.l, part.p), status, now, {
        lemma: part.l, pos: part.p,
        gloss: summaryGloss(view), also: alsoGlosses(view),
        ctx: ctxText, word: tok.t,
      });
    }
    saveVocab();
    refresh();
    renderPanel();
  }

  function renderPanel() {
    if (!selected) { margin.hidden = true; return; }
    const tok = tokenOf(selected.el);
    const status = V.statusOf(vocab, V.tokenKeys(lang, tok));
    const ctxText = V.contextAround(chapter.paragraphs[selected.para], selected.idx, text.form);

    const parts = V.tokenParts(tok).map((part) => {
      const entry = lexicon[`${part.l}|${part.p}`] || {};
      const morph = describeFeats(part.m);
      const view = senseView(entry, part);
      const chosen = view.primary ? view.primary.g : view.contextual;
      const senseList = (list) => h("ol", {}, list.map((x) => h("li", {}, x.g)));
      return h("div", { class: "part" },
        h("p", { class: "lemma", lang }, part.l, " ", h("span", {}, posLabel(part.p))),
        morph ? h("p", { class: "morph" }, morph) : null,
        chosen
          ? h("p", { class: "here" }, h("b", {}, "Here: "), chosen,
              view.why.length ? h("span", { class: "why" }, ` (${view.why.join(", ")})`) : null)
          : null,
        chosen
          ? (view.others.length
              ? h("details", { class: "others" }, h("summary", {}, `Other meanings (${view.others.length})`), senseList(view.others))
              : null)
          : (view.others.length ? senseList(view.others) : h("p", { class: "nogloss" }, "No definition yet for this word.")),
        entry.note ? h("p", { class: "note" }, entry.note) : null,
        entry.etymology ? originBlock(entry.etymology, lang, part.l) : null);
    });

    const setter = (label, value, cls) => h("button", {
      type: "button", class: cls, "aria-pressed": String(status === value),
      onclick: () => setStatusFor(tok, status === value ? "new" : value, ctxText),
    }, label);

    const [ca, cb] = V.contextRange(chapter.paragraphs[selected.para], selected.idx, text.form);
    const listen = A.canSpeak() ? h("div", { class: "listen" },
      speakButton("Hear word", () => A.speak(A.spokenText([{ ...tok, s: false }]), lang, { rate: 0.8 })),
      speakButton(isPoem ? "Hear line" : "Hear sentence",
        () => A.speak(A.spokenText(chapter.paragraphs[selected.para].slice(ca, cb + 1)), lang)),
      A.hasVoice(lang) ? null : h("span", { class: "why" }, ` No ${LANG_REVIEW[lang]} voice found on this device; the default voice is used.`)) : null;

    const body = h("div", { class: "margin-body" },
      h("p", { class: "head", lang }, tok.t),
      listen,
      tok.n && tok.n !== tok.t
        ? h("p", { class: "modern" }, "Modern spelling: ", h("b", { lang }, tok.n))
        : null,
      tok.n && tok.n !== tok.t ? h("p", { class: "hist-note" }, "Older spelling") : null,
      tok.parts ? h("p", { class: "modern" }, lang === "pl" ? "Two words written as one" : "Contraction of two words") : null,
      ...parts,
      englishAt(chapter.en, selected.para, selected.idx) ? h("details", { class: "sentence-en" },
        h("summary", {}, isPoem ? "Translate this stanza" : "Translate this sentence"),
        englishBlock(englishAt(chapter.en, selected.para, selected.idx))) : null,
      h("div", { class: "setters" },
        setter("Learning", "learning", "learning"),
        setter("Known", "known", "known")),
      h("p", { class: "hint" }, "Keys: 1 learning, 2 known, 0 reset, left and right arrows move between words."),
      h("p", { class: "report" }, h("a", {
        href: issueLink(`Wrong meaning: ${tok.t} (${text.title})`, [
          `Text: ${text.title} (${id}), chapter ${ci + 1}: ${chapter.title}`,
          `Word: ${tok.t}`,
          ...V.tokenParts(tok).map((part) => {
            const v = senseView(lexicon[`${part.l}|${part.p}`], part);
            return `LangoJoe shows: ${part.l} (${posLabel(part.p)})${describeFeats(part.m) ? `, ${describeFeats(part.m)}` : ""}; here: ${(v.primary ? v.primary.g : v.contextual) || "no meaning chosen"}`;
          }),
          `Sentence: ${ctxText}`,
          `Link: ${location.href}`,
          "",
          "What is wrong, and what should it be?",
          "",
        ].join("\n")),
        target: "_blank", rel: "noopener" }, "Report this word")));
    fill(margin, h("button", { type: "button", class: "close", "aria-label": "Close word details", onclick: closePanel }, "\u00d7"), body);
    margin.hidden = false;
    placeMargin();
  }

  function closePanel() { selected = null; refresh(); renderPanel(); }

  // Where the word panel is a sheet along the bottom; the English column needs its place sooner.
  // Keep in step with the same widths in style.css.
  const isSheet = () => window.matchMedia(showEnglish ? "(max-width: 1359px)" : "(max-width: 900px)").matches;

  function placeMargin() {
    if (!selected || isSheet()) {
      margin.style.top = "";
      return;
    }
    const g = grid.getBoundingClientRect();
    const r = selected.el.getBoundingClientRect();
    let top = r.top - g.top - 8;
    top = Math.min(top, grid.offsetHeight - margin.offsetHeight);
    margin.style.top = Math.max(0, top) + "px";
  }

  function select(el) {
    selected = { el, para: +el.dataset.p, idx: +el.dataset.i };
    refresh();
    renderPanel();
    // When the panel is a bottom sheet, keep the chosen word and the next line or two visible above it.
    if (isSheet()) {
      const word = el.getBoundingClientRect();
      const limit = margin.getBoundingClientRect().top - 2.5 * parseFloat(getComputedStyle(page).lineHeight);
      if (word.bottom > limit) window.scrollBy({ top: Math.min(word.bottom - limit, Math.max(0, word.top - 16)) });
    }
  }

  page.addEventListener("click", (e) => {
    const el = e.target.closest(".w");
    // On a sheet, tapping the page beside the words, or the chosen word again, puts it away.
    if (isSheet() && selected && (!el || el === selected.el)) { closePanel(); return; }
    if (!el) return;
    page.focus({ preventScroll: true });
    select(el);
  });

  page.addEventListener("keydown", (e) => {
    const all = spans();
    const at = selected ? all.indexOf(selected.el) : -1;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const next = all[Math.min(Math.max(at + (e.key === "ArrowRight" ? 1 : -1), 0), all.length - 1)];
      if (next) { select(next); next.scrollIntoView({ block: "nearest" }); }
    } else if (selected && ["0", "1", "2"].includes(e.key)) {
      const tok = tokenOf(selected.el);
      const ctxText = V.contextAround(chapter.paragraphs[selected.para], selected.idx, text.form);
      setStatusFor(tok, { "0": "new", "1": "learning", "2": "known" }[e.key], ctxText);
    } else if (e.key === "Escape") {
      closePanel();
    }
  });
  if (resizeHandler) window.removeEventListener("resize", resizeHandler);
  resizeHandler = placeMargin;
  window.addEventListener("resize", resizeHandler);

  let reading = false;
  const doneReading = () => {
    reading = false;
    if (readButton) readButton.textContent = "Read aloud";
    blocks.forEach((b) => b.classList.remove("speaking"));
  };
  const readButton = A.canSpeak() ? h("button", { type: "button", class: "read-aloud", onclick: () => {
    if (reading) { A.stop(); doneReading(); return; }
    const start = selected ? selected.para : 0;
    const passages = chapter.paragraphs.slice(start).map((p) => A.spokenText(p));
    const done = doneReading;
    reading = true; readButton.textContent = "Stop reading";
    A.speak(passages, lang, {
      onStep: (i) => {
        blocks.forEach((b) => b.classList.remove("speaking"));
        const b = blocks[start + i];
        if (b) { b.classList.add("speaking"); b.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
      },
      onEnd: done,
    });
  } }, "Read aloud") : null;

  const controls = h("div", { class: "controls" },
    readButton,
    A.canSpeak() ? h("a", { class: "btn", href: `#/listen/${id}/${ci}` }, "Listen mode") : null,
    chapter.en ? h("label", {},
      h("input", { type: "checkbox", checked: prefs.english, onchange: (e) => { prefs.english = e.target.checked; savePrefs(); renderReader(id, ci); } }),
      "Show English") : null,
    historical ? h("label", {},
      h("input", { type: "checkbox", checked: prefs.modern, onchange: (e) => { prefs.modern = e.target.checked; savePrefs(); renderReader(id, ci); } }),
      "Show modern spelling") : null,
    h("button", { type: "button", onclick: () => { prefs.scale = Math.max(0.8, +(prefs.scale - 0.1).toFixed(2)); savePrefs(); document.documentElement.style.setProperty("--scale", prefs.scale); placeMargin(); } }, "Smaller text"),
    h("button", { type: "button", onclick: () => { prefs.scale = Math.min(1.6, +(prefs.scale + 0.1).toFixed(2)); savePrefs(); document.documentElement.style.setProperty("--scale", prefs.scale); placeMargin(); } }, "Larger text"),
    h("button", { type: "button", onclick: () => {
      const r = V.bulkKnownGrammar(vocab, flat, lang, Date.now());
      vocab = r.vocab; saveVocab(); refresh(); renderPanel();
      flash.textContent = r.changed ? `Marked ${r.changed} grammar words as known.` : "No new grammar words to mark.";
    } }, "Mark grammar words as known"));

  const pic = art[`${id}/${ci}`];
  const figure = pic ? h("figure", { class: "plate" },
    h("img", { src: `art/${pic.file}`, alt: pic.caption, width: pic.w, height: pic.h, loading: "lazy" }),
    h("figcaption", {}, `${pic.caption}. ${pic.artist}, ${pic.year}. `,
      h("a", { href: pic.source, target: "_blank", rel: "noopener" }, pic.licence))) : null;

  const nav = text.chapters.length > 1 ? h("nav", { class: "chapter-nav" },
    ci > 0 ? h("a", { href: `#/read/${id}/${ci - 1}` }, `Previous ${partLabel}`) : h("span", {}),
    ci < text.chapters.length - 1 ? h("a", { href: `#/read/${id}/${ci + 1}` }, `Next ${partLabel}`) : h("span", {})) : null;

  fill(root, 
    topBar(),
    h("div", { class: "reader-head" },
      h("h1", { lang }, text.title),
      h("p", { class: "by" }, `${text.author}${text.year ? `, ${text.year}` : ""}. ${chapter.title}.`),
      figure,
      controls,
      showEnglish ? h("p", { class: "en-note" }, "The English is a machine translation made for this site: a help for when you are stuck, not a literary version.") : null,
      coverageLine, flash),
    grid,
    nav ? h("div", { class: "reader-head" }, nav) : null);
  refresh();

  if (startAt > 0 && blocks[startAt]) blocks[startAt].scrollIntoView({ block: "start" });
  notePlace = () => {
    if (!page.isConnected) return;
    const at = blocks.findIndex((b) => b.getBoundingClientRect().bottom > 80);
    save(PLACE_KEY, { id, ci, p: at < 0 ? blocks.length - 1 : at, part: chapter.title });
  };
  notePlace();
}

function speakButton(label, onclick) {
  return h("button", { type: "button", class: "speak", onclick }, h("span", { "aria-hidden": "true" }, "\u{1F50A} "), label);
}

// Wiktionary etymology: first sentence shown, the rest behind "More".
function originBlock(text, lang, lemma) {
  const { prose, line, roots } = readOrigin(text, LANG_REVIEW[lang], lemma);
  if (!prose) return null;
  const m = prose.match(/^[\s\S]*?[.;](?=\s|$)/);
  const first = m ? m[0] : prose;
  const rest = prose.slice(first.length).trim();
  return h("div", { class: "origin" },
    h("p", { class: "origin-label" }, "Origin"),
    h("p", {}, first),
    rest || line ? h("details", {}, h("summary", {}, "More"), rest ? h("p", {}, rest) : null, line ? h("p", {}, line) : null) : null,
    rootLinks(roots));
}

function rootLinks(etymology) {
  const roots = ancientRoots(etymology);
  if (!roots.length) return null;
  return h("ul", { class: "roots" }, roots.map((r) => h("li", {},
    h("span", { class: "roots-lang" }, `${r.lang} `), h("i", {}, r.word), " \u00b7 ",
    h("a", { href: r.href, target: "_blank", rel: "noopener" }, r.label))));
}

/* ------------------------------------------------------------------ review */
function renderReview(lang) {
  const queue = V.dueCards(vocab, lang, Date.now());
  const name = LANG_REVIEW[lang] || lang;

  if (queue.length === 0) {
    const learning = V.learningCount(vocab, lang);
    fill(root, topBar(), h("div", { class: "empty" },
      h("h2", {}, `No ${name} cards are due`),
      h("p", {}, learning
        ? `You are learning ${learning} ${name} words. They will come back here when they are due.`
        : "Click a word while reading and mark it Learning. It will show up here for review."),
      h("p", {}, h("a", { href: "#/" }, "Back to the library"))));
    return;
  }

  let i = 0;
  const wrap = h("div", { class: "card-wrap" });
  fill(root, topBar(), wrap);

  function step(revealed) {
    if (i >= queue.length) {
      fill(wrap, h("div", { class: "empty" },
        h("h2", {}, "Review finished"),
        h("p", {}, `You reviewed ${queue.length} ${name} ${queue.length === 1 ? "word" : "words"}.`),
        h("p", {}, h("a", { href: "#/" }, "Back to the library"))));
      root.replaceChild(topBar(), root.firstChild);
      return;
    }
    const [key, entry] = queue[i];
    const card = h("div", { class: "card" },
      h("p", { class: "front", lang }, entry.lemma || key.split(":")[1].split("|")[0]),
      h("p", { class: "pos" }, posLabel(entry.pos)));
    if (revealed) {
      const back = h("div", { class: "back" },
        h("p", {}, h("b", {}, entry.gloss || "No definition saved for this word.")),
        entry.also ? h("p", { class: "also" }, `Also: ${entry.also}`) : null);
      if (entry.ctx) {
        const word = entry.word || "";
        const at = V.wordIndex(entry.ctx, word);
        back.append(h("p", { class: "ctx", lang }, at >= 0
          ? [entry.ctx.slice(0, at), h("mark", {}, word), entry.ctx.slice(at + word.length)]
          : entry.ctx));
      }
      card.append(back);
    }
    const answer = (good) => { vocab = V.grade(vocab, key, good, Date.now()); saveVocab(); i++; step(false); };
    const actions = h("div", { class: "card-actions" },
      revealed
        ? [h("button", { class: "btn", type: "button", onclick: () => answer(false) }, "Again"),
           h("button", { class: "btn primary", type: "button", onclick: () => answer(true) }, "Good")]
        : h("button", { class: "btn primary", type: "button", onclick: () => step(true) }, "Show answer"));
    fill(wrap, h("p", { class: "progress" }, `Card ${i + 1} of ${queue.length}`), card, actions);
  }
  step(false);
}

/* ------------------------------------------------------------------- words */
const PAGE_SIZE = 200;

function renderWords(lang) {
  if (!LANG_REVIEW[lang]) lang = "fr";
  lastLang = lang;
  const name = LANG_REVIEW[lang];
  let status = "all", query = "", shown = PAGE_SIZE;

  const counts = h("p", { class: "word-counts" });
  const list = h("ul", { class: "word-list" });
  const more = h("p", {});
  const flash = h("p", { class: "flash", role: "status" });
  const search = h("input", { type: "search", class: "word-search", placeholder: `Search ${name} words or meanings`,
    "aria-label": `Search ${name} words`,
    oninput: (e) => { query = e.target.value; shown = PAGE_SIZE; draw(); } });
  const filterButtons = [["all", "All"], ["learning", "Learning"], ["known", "Known"]].map(([value, label]) =>
    h("button", { type: "button", "data-value": value, onclick: () => { status = value; shown = PAGE_SIZE; draw(); } }, label));

  function setWord(key, next) {
    const entry = vocab[key];
    if (next === "new" && !confirm(`Remove "${entry.lemma || key}" from your words?`)) return;
    vocab = V.setStatus(vocab, key, next, Date.now());
    saveVocab();
    draw();
  }

  function dueText(entry, now) {
    if (entry.due <= now) return "review due now";
    const days = Math.ceil((entry.due - now) / V.DAY);
    return days <= 1 ? "next review tomorrow" : `next review in ${days} days`;
  }

  function row(entry, now) {
    const learning = entry.status === "learning";
    let ctx = null;
    if (entry.ctx) {
      const at = V.wordIndex(entry.ctx, entry.word);
      ctx = h("p", { class: "word-ctx", lang }, at >= 0
        ? [entry.ctx.slice(0, at), h("mark", {}, entry.word), entry.ctx.slice(at + entry.word.length)]
        : entry.ctx);
    }
    return h("li", { class: `word-row ${entry.status}` },
      h("div", {},
        h("p", { class: "word-head" },
          h("span", { class: "word-lemma", lang }, entry.lemma), " ",
          h("span", { class: "word-pos" }, posLabel(entry.pos))),
        entry.gloss ? h("p", { class: "word-gloss" }, entry.gloss) : null,
        ctx),
      h("div", { class: "word-side" },
        h("span", { class: `word-status ${entry.status}` }, learning ? "Learning" : "Known"),
        learning ? h("span", { class: "word-due" }, dueText(entry, now)) : null,
        h("span", { class: "word-actions" },
          h("button", { type: "button", onclick: () => setWord(entry.key, learning ? "known" : "learning") },
            learning ? "Mark known" : "Learn again"),
          h("button", { type: "button", onclick: () => setWord(entry.key, "new") }, "Remove"))));
  }

  function draw() {
    if (root.firstChild && root.firstChild.matches("header.bar")) root.replaceChild(topBar(), root.firstChild); // due counts
    const c = V.wordCounts(vocab, lang);
    fill(counts, h("b", {}, String(c.known)), " known · ", h("b", {}, String(c.learning)), " learning");
    for (const b of filterButtons) b.setAttribute("aria-pressed", String(b.dataset.value === status));
    const words = V.wordList(vocab, lang, { status, query });
    const now = Date.now();
    if (words.length === 0) {
      fill(list, h("li", { class: "word-none" }, c.known + c.learning === 0
        ? `No ${name} words yet. Click a word while reading and mark it Learning or Known.`
        : "No words match."));
    } else {
      fill(list, words.slice(0, shown).map((e) => row(e, now)));
    }
    fill(more, words.length > shown
      ? h("button", { type: "button", class: "btn", onclick: () => { shown += PAGE_SIZE; draw(); } },
          `Show more (${words.length - shown} left)`)
      : null);
  }

  function exportWords() {
    const data = JSON.stringify(V.makeBackup(vocab, Date.now()), null, 1);
    const url = URL.createObjectURL(new Blob([data], { type: "application/json" }));
    const a = h("a", { href: url, download: `langojoe-words-${new Date().toISOString().slice(0, 10)}.json` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    flash.textContent = "Backup saved. It holds your words in every language.";
  }

  const fileInput = h("input", { type: "file", accept: ".json,application/json", hidden: true,
    onchange: async (e) => {
      const file = e.target.files[0];
      e.target.value = "";
      if (!file) return;
      try {
        const r = V.mergeBackup(vocab, JSON.parse(await file.text()));
        vocab = r.vocab; saveVocab(); draw();
        flash.textContent = `Imported: ${r.added} new ${r.added === 1 ? "word" : "words"}, ${r.updated} updated. Nothing was removed.`;
      } catch (err) {
        flash.textContent = err instanceof SyntaxError ? "That file could not be read as a LangoJoe backup." : err.message;
      }
    } });

  const otherLang = Object.keys(LANG_REVIEW).filter((l) => l !== lang);
  fill(root, topBar(), h("section", { class: "words" },
    h("div", { class: "words-head" },
      h("h1", {}, `My ${name} words`),
      h("p", { class: "words-switch" }, ...otherLang.map((l) => h("a", { href: `#/words/${l}` }, `${LANG_REVIEW[l]} words →`)))),
    counts,
    A.canSpeak() && V.wordCounts(vocab, lang).learning
      ? h("p", {}, h("a", { class: "btn", href: `#/listen/words/${lang}` }, "Listen to the words you are learning")) : null,
    h("div", { class: "word-tools" }, search, h("span", { class: "word-filter" }, ...filterButtons)),
    list, more,
    h("div", { class: "backup" },
      h("h2", {}, "Backup"),
      h("p", {}, "Your words are saved only in this browser. Export a backup to keep them safe or to move them to another device, then import it there. Importing adds to the words you have and never removes any."),
      h("p", { class: "backup-buttons" },
        h("button", { type: "button", class: "btn", onclick: exportWords }, "Export backup"),
        h("button", { type: "button", class: "btn", onclick: () => fileInput.click() }, "Import backup"),
        fileInput),
      flash)));
  draw();
}

/* ------------------------------------------------------------------ listen */
let stopListening = () => {};
let listenOn = false; // carry on playing when one chapter leads to the next

// Hands-free listening: each sentence (couplet in verse) in the original, in English, then again slowly.
async function renderListen(id, where) {
  const opts = prefs.listen = Object.assign({}, L.LISTEN_DEFAULTS, prefs.listen);
  const words = id === "words";
  let lang = where, title, sub, list, back, next = null;
  if (words) {
    list = L.wordPassages(V.wordList(vocab, lang, { status: "learning" }));
    title = `${LANG_REVIEW[lang]} words you are learning`;
    sub = `${list.length} ${list.length === 1 ? "word" : "words"}`;
    back = h("a", { href: `#/words/${lang}` }, "Back to My words");
  } else {
    const text = await getText(id);
    const ci = Math.min(Math.max(where, 0), text.chapters.length - 1);
    const chapter = await getChapter(id, text, ci);
    lang = text.lang;
    lastLang = lang;
    list = L.passages(chapter, text.form);
    title = text.title;
    sub = `${text.author}. ${chapter.title}.`;
    back = h("a", { href: `#/read/${id}/${ci}` }, "Read this text");
    if (ci + 1 < text.chapters.length) next = `#/listen/${id}/${ci + 1}`;
  }
  const saveOpts = () => { prefs.listen = opts; savePrefs(); };
  let at = 0, playing = false, turn = 0, lock = null;

  const now = h("div", { class: "listen-now", "aria-live": "off" });
  const count = h("p", { class: "listen-count" });
  const playButton = h("button", { type: "button", class: "btn primary listen-play", onclick: () => (playing ? pause() : play()) }, "Play");
  const rows = list.map((p, i) => h("li", {}, h("button", { type: "button", lang, onclick: () => go(i, true) }, p.src)));
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  function show() {
    const p = list[at];
    fill(now,
      h("p", { class: "listen-src", lang }, p.src),
      p.en ? h("p", { class: "listen-en", lang: "en" }, p.en) : null);
    count.textContent = `${at + 1} of ${list.length}`;
    rows.forEach((r, i) => r.classList.toggle("on", i === at));
    playButton.textContent = playing ? "Pause" : "Play";
  }
  // Keep the screen on while playing: phones silence browser voices when they lock.
  async function holdScreen(on) {
    try {
      if (on && !lock && navigator.wakeLock) lock = await navigator.wakeLock.request("screen");
      if (!playing && lock) { const l = lock; lock = null; await l.release(); }
    } catch { lock = null; }
  }
  function halt() { turn++; playing = false; A.stop(); holdScreen(false); }
  function pause() { halt(); listenOn = false; show(); }
  function go(i, start) {
    const on = start || playing;
    halt();
    at = Math.min(Math.max(i, 0), list.length - 1);
    if (on) play(); else show();
  }
  async function play() {
    const mine = ++turn;
    const live = () => mine === turn;
    fill(flash);
    playing = true;
    show();
    holdScreen(true);
    while (live()) {
      const said = L.steps(list[at], lang, opts);
      for (const [n, s] of said.entries()) {
        if (n) await wait(400);
        for (const piece of L.pieces(s.text)) {
          if (!live()) return;
          if (!(await A.say(piece, s.lang, { rate: s.rate }))) {
            if (live()) { pause(); fill(flash, "This browser could not speak just now. Press Play to try again."); }
            return;
          }
        }
      }
      if (!live()) return;
      await wait(opts.gap * 1000);
      if (!live()) return;
      if (at + 1 < list.length) { at++; show(); continue; }
      if (words) { at = 0; show(); continue; } // a word drill goes round until stopped
      halt();
      if (next && opts.next) { listenOn = true; location.hash = next; return; }
      at = 0; show();
      return;
    }
  }
  stopListening = () => { halt(); stopListening = () => {}; };

  const flash = h("p", { class: "flash", role: "status" });
  const tick = (key, label) => h("label", {},
    h("input", { type: "checkbox", checked: opts[key], onchange: (e) => { opts[key] = e.target.checked; saveOpts(); } }), label);
  const pick = (key, label, choices) => h("label", {}, label,
    h("select", { onchange: (e) => { opts[key] = +e.target.value; saveOpts(); } },
      choices.map(([v, name]) => h("option", { value: String(v), selected: opts[key] === v }, name))));
  const voiceNote = h("p", { class: "listen-note" });
  const checkVoices = () => {
    const missing = [lang, "en"].filter((l) => !A.hasVoice(l)).map((l) => (l === "en" ? "English" : LANG_REVIEW[l]));
    voiceNote.textContent = missing.length
      ? `This device has no ${missing.join(" or ")} voice, so it will be read with the wrong accent. You can add voices in your system's language or text-to-speech settings.`
      : "";
  };

  const shell = (...body) => fill(root, topBar(), h("section", { class: "listen-page" },
    h("h1", { lang: words ? null : lang }, title), h("p", { class: "by" }, sub), ...body));
  if (!A.canSpeak() || !list.length) {
    shell(h("p", {}, A.canSpeak() ? "Nothing to listen to here yet. Mark some words as Learning while you read." : "This browser cannot read aloud."), h("p", {}, back));
    return;
  }
  shell(
    now,
    h("div", { class: "listen-buttons" },
      h("button", { type: "button", class: "btn", onclick: () => go(at - 1) }, "Back"),
      playButton,
      h("button", { type: "button", class: "btn", onclick: () => go(at + 1) }, "Next"),
      count),
    flash, voiceNote,
    h("div", { class: "controls listen-options" },
      tick("english", "Say the English"),
      tick("repeat", "Repeat slowly"),
      next ? tick("next", "Go on to the next part") : null,
      pick("rate", "Speed ", [[0.6, "Very slow"], [0.7, "Slow"], [0.85, "Normal"], [1, "Fast"]]),
      pick("gap", "Pause ", [[0.5, "Short"], [1, "Normal"], [3, "Long, to repeat aloud"]])),
    h("p", { class: "listen-note" }, "Keep this page open while you listen: phones usually stop browser voices when the screen locks, so the screen stays on while it plays."),
    h("p", {}, back),
    h("details", { class: "listen-all" }, h("summary", {}, words ? "All words" : "Full text"), h("ol", {}, rows)));
  show();
  checkVoices();
  A.onVoices(checkVoices);
  if (listenOn) { listenOn = false; play(); }
}

/* ------------------------------------------------------------------- guide */
function renderGuide() {
  const step = (n, title, ...body) => h("section", { class: "guide-step", id: `step-${n}` },
    h("h2", {}, h("span", { class: "guide-n" }, String(n)), title), ...body);
  const p = (...c) => h("p", {}, ...c);
  const key = (k) => h("kbd", {}, k);
  const fr = (t) => h("i", { lang: "fr" }, t);

  // A still picture of the reader, made from the real styles and the real Montaigne data.
  const w = (t, cls = "s-new") => h("span", { class: `w ${cls}` }, t);
  const demoText = h("p", { class: "page guide-demo-text", lang: "fr" },
    w("C’", "s-known"), w("est", "s-known"), " ", w("icy", "s-new hist"), " ", w("un", "s-known"), " ",
    w("livre", "s-learning"), " ", w("de", "s-known"), " ", w("bonne"), " ", w("foy", "s-new hist sel"), ", ",
    w("lecteur"), ".");
  const demoPanel = h("div", { class: "margin guide-demo-panel", "aria-label": "Example word panel" },
    h("p", { class: "head", lang: "fr" }, "foy"),
    h("p", { class: "modern" }, "Modern spelling: ", h("b", { lang: "fr" }, "foi")),
    h("p", { class: "hist-note" }, "Older spelling"),
    h("div", { class: "part" },
      h("p", { class: "lemma", lang: "fr" }, "foi ", h("span", {}, posLabel("NOUN"))),
      h("p", { class: "morph" }, describeFeats("Gender=Fem|Number=Sing")),
      h("p", { class: "here" }, h("b", {}, "Here: "), "faith, trust"),
      h("p", { class: "note" }, "Printed foy in older texts.")),
    h("div", { class: "setters" },
      h("button", { type: "button", class: "learning", "aria-pressed": "false", tabindex: "-1" }, "Learning"),
      h("button", { type: "button", class: "known", "aria-pressed": "false", tabindex: "-1" }, "Known")));
  const demo = h("figure", { class: "guide-demo" },
    h("div", {}, demoText,
      h("ul", { class: "guide-legend" },
        h("li", {}, h("span", { class: "w s-new" }, "underlined"), " new to you"),
        h("li", {}, h("span", { class: "w s-learning" }, "yellow"), " learning"),
        h("li", {}, h("span", { class: "w s-known" }, "plain"), " known"),
        h("li", {}, h("span", { class: "w hist" }, "red dot"), " older spelling"))),
    demoPanel,
    h("figcaption", {}, "Clicking ", fr("foy"), " in Montaigne’s preface (1580) opens this panel."));

  fill(root, topBar(), h("article", { class: "prose guide" },
    h("h1", {}, "How to use LangoJoe"),
    p("LangoJoe is a reader for French, German and Polish classics. You read the real text, and every word explains itself when you click it. Nothing to install and no account: your progress stays in this browser."),
    demo,

    step(1, "Pick a text",
      p("The ", h("a", { href: "#/" }, "library"), " lists every text by language, with a rough level from ", h("b", {}, "A1"), " (first steps) to ", h("b", {}, "C1"), " (fluent). Start with an A1 song or fable even if you know some of the language: short, repetitive texts build vocabulary fast."),
      p(h("b", {}, "original spelling"), " means the text is printed as it first appeared, with older spellings. ", h("b", {}, "verse"), " means it is a poem or song."),
      p("When you come back, ", h("b", {}, "Continue reading"), " at the top of the library takes you to where you stopped.")),

    step(2, "Click any word",
      p("A panel opens beside the text (at the bottom of the screen on a phone). It shows:"),
      h("ul", {},
        h("li", {}, h("b", {}, "the dictionary form"), " and word type: ", fr("bonne"), " is listed under ", fr("bon"), ", adjective;"),
        h("li", {}, h("b", {}, "what the ending means"), ": singular feminine, 3rd person present indicative, and so on; in Polish also the case and whether the verb is perfective;"),
        h("li", {}, h("b", {}, "Here:"), " the meaning that fits this sentence, with the other meanings one click away under ", h("i", {}, "Other meanings"), ";"),
        h("li", {}, h("b", {}, "Origin"), ": where the word comes from. When it goes back to Greek, Latin or Old English, links take you to the sister readers ", h("a", { href: "https://kevilex.com/", target: "_blank", rel: "noopener" }, "Kevilex"), " and ", h("a", { href: "https://lectio.studiuminstitute.org/", target: "_blank", rel: "noopener" }, "Lectio"), ".")),
      p("On a keyboard, ", key("←"), " and ", key("→"), " move to the previous or next word, and ", key("Esc"), " closes the panel. On a phone, tap × or a blank part of the page to close it."),
      p(h("span", { class: "guide-note" }, "The meanings are chosen automatically and have not all been checked by a person. If one looks wrong, open Other meanings."))),

    step(3, "Older spellings",
      p("A small red dot marks a word printed in an older spelling, like ", fr("icy"), " for ", fr("ici"), " or ", fr("foy"), " for ", fr("foi"), ". The panel gives the modern form. To read the whole text in modern spelling, tick ", h("b", {}, "Show modern spelling"), " above the text; untick it to see the original again.")),

    step(4, "Mark what you know",
      p("Every word starts ", h("b", {}, "underlined"), ", which means new to you. In the panel, choose:"),
      h("ul", {},
        h("li", {}, h("b", {}, "Learning"), " (key ", key("1"), "): you want to learn it. It turns yellow and goes into your reviews."),
        h("li", {}, h("b", {}, "Known"), " (key ", key("2"), "): you already know it. The underline goes away."),
        h("li", {}, "Click the same button again, or press ", key("0"), ", to set it back to new.")),
      p("A word is saved under its dictionary form, so marking ", fr("livre"), " also marks ", fr("livres"), ", in every text."),
      p(h("b", {}, "Mark grammar words as known"), " marks the little words of this chapter (", fr("le, de, et, il"), "…) in one go, so the underlines show only what is worth learning. The line under the title tells you how much of the chapter you already know.")),

    step(5, "Review",
      p(h("b", {}, "Review"), " in the top bar has a link for each language and shows how many cards are due. A card shows the word; think of the meaning, then ", h("b", {}, "Show answer"), ". The back has the meaning and the sentence you saved it from."),
      p("Choose ", h("b", {}, "Good"), " if you knew it and ", h("b", {}, "Again"), " if not. Each Good pushes the next review further away: 1, 3, 7, 14, 30 and 60 days. After the last step the word becomes Known. Again brings it back in a few minutes.")),

    step(6, "Listen",
      p("In the panel, ", h("b", {}, "Hear word"), " says the word slowly and ", h("b", {}, "Hear sentence"), " (", h("b", {}, "Hear line"), " in a poem) reads it in context. ", h("b", {}, "Read aloud"), " above the text reads the chapter aloud, starting at the paragraph of the word you clicked and highlighting each one as it goes."),
      p(h("b", {}, "Listen mode"), " above the text is for listening hands-free. It says each sentence in the original, then in English, then again slowly, and goes on to the next part by itself. You can turn the English or the repeat off, change the speed, and leave a longer pause to say the sentence yourself. ",
        h("a", { href: "#/words/fr" }, "My words"), " has the same for the words you are learning."),
      p("The voice comes from your device. If it sounds English or there is a note that no French, German or Polish voice was found, add one:"),
      h("ul", {},
        h("li", {}, h("b", {}, "Windows: "), "Settings → Time & language → Speech → Add voices."),
        h("li", {}, h("b", {}, "Mac: "), "System Settings → Accessibility → Spoken Content → System voice → Manage Voices."),
        h("li", {}, h("b", {}, "iPhone and iPad: "), "Settings → Accessibility → Spoken Content → Voices."),
        h("li", {}, h("b", {}, "Android: "), "Settings → Accessibility → Text-to-speech output, then install the language in the speech engine.")),
      p("Then reload this page.")),

    step(7, "My words and backups",
      p(h("a", { href: "#/words/fr" }, "My words"), " lists everything you have marked, Learning and Known, with its meaning and sentence. Search it (accents optional: ", fr("etre"), " finds ", fr("être"), "), filter it, move words between Learning and Known, or remove them."),
      p("Your words live only in this browser. ", h("b", {}, "Export backup"), " on that page saves them to a file; ", h("b", {}, "Import backup"), " on another device or browser adds them there. Export now and then: clearing your browser’s data deletes your words.")),

    step(8, "Make it comfortable",
      p(h("b", {}, "Smaller text"), " and ", h("b", {}, "Larger text"), " above the text change the reading size, and the site follows your device’s light or dark mode.")),

    h("p", { class: "guide-start" },
      h("a", { class: "btn primary", href: "#/read/montaigne-au-lecteur/0" }, "Try it on Montaigne’s preface"), " ",
      h("a", { class: "btn", href: "#/" }, "Go to the library"))));
}

/* ----------------------------------------------------------------- support */
function renderSupport() {
  const ask = (label, title, body) => h("li", {},
    h("a", { href: issueLink(title, body), target: "_blank", rel: "noopener" }, label));
  fill(root, topBar(), h("article", { class: "prose support-page" },
    h("h1", {}, "Support LangoJoe"),
    h("p", {}, "LangoJoe is free, with no ads and no account. It is made by one person in their spare time."),

    h("section", { class: "support-box" },
      h("h2", {}, "Donate"),
      DONATE_URL
        ? [h("p", {}, "If LangoJoe helps you read, a small donation pays for the domain and keeps new texts coming."),
           h("p", {}, h("a", { class: "btn primary", href: DONATE_URL, target: "_blank", rel: "noopener" }, "Donate to LangoJoe"))]
        : h("p", {}, "Donations open soon. Until then, the best support is telling a fellow learner about LangoJoe, and sending feedback below.")),

    h("section", { class: "support-box" },
      h("h2", {}, "Feedback"),
      h("p", {}, "The meanings beside each word are chosen automatically, so readers who spot mistakes are the best reviewers. Each link opens a short form on GitHub (a free GitHub account is needed):"),
      h("ul", {},
        ask("Report a wrong meaning or grammar note", "Wrong meaning: ",
          "Text and chapter:\nWord:\nWhat LangoJoe shows:\nWhat it should be:\n\nTip: the Report link at the bottom of the word panel fills this in for you."),
        ask("Suggest a text to add", "Text suggestion: ",
          "Title and author:\nLanguage and rough level (A1 to C1):\nWhere to find it (Wikisource, Project Gutenberg, ...):\n"),
        ask("Something else (a bug, an idea, a question)", "", "")),
      h("p", { class: "hint-line" }, "For a mistake in one word, the quickest way is the ", h("b", {}, "Report this word"), " link at the bottom of the word panel: it fills in the word, text and chapter for you.")),

    h("section", { class: "support-box" },
      h("h2", {}, "Sister readers"),
      h("p", {}, "Reading other old languages? These sites work the same way:"),
      h("ul", { class: "sisters" }, SISTERS.map((x) => h("li", {},
        h("a", { href: x.href, target: "_blank", rel: "noopener" }, x.name), " \u2014 ", x.what))),
      h("p", {}, "When a word goes back to Greek, Latin or Old English, its ", h("b", {}, "Origin"), " section in the word panel links straight to them.")),

    h("p", {}, "The code is open on ", h("a", { href: REPO_URL, target: "_blank", rel: "noopener" }, "GitHub"), ". See also ", h("a", { href: "#/sources" }, "sources and licences"), ".")));
}

/* ------------------------------------------------------------------ router */
async function route() {
  try {
    if (!library) library = await getJSON("../data/library.json");
    const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
    notePlace = null;
    window.scrollTo(0, 0);
    if (parts[0] === "read" && parts[1]) await renderReader(decodeURIComponent(parts[1]), parseInt(parts[2] || "0", 10) || 0, parseInt(parts[3] || "0", 10) || 0);
    else if (parts[0] === "review" && parts[1]) renderReview(parts[1]);
    else if (parts[0] === "words") renderWords(parts[1] || lastLang);
    else if (parts[0] === "listen" && parts[1] === "words") await renderListen("words", parts[2] || lastLang);
    else if (parts[0] === "listen" && parts[1]) await renderListen(decodeURIComponent(parts[1]), parseInt(parts[2] || "0", 10) || 0);
    else if (parts[0] === "sources") await renderSources();
    else if (parts[0] === "guide") renderGuide();
    else if (parts[0] === "support") renderSupport();
    else renderLibrary();
  } catch (err) {
    showError(err);
  }
}
window.addEventListener("hashchange", () => { stopListening(); A.stop(); route(); });
route();
