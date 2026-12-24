// Run with: node tests/test_reader_logic.mjs
import assert from "node:assert/strict";
import * as V from "../reader/js/vocab.js";
import { describeFeats, posLabel, parseFeats } from "../reader/js/morph.js";
import { senseView, summaryGloss, alsoGlosses, sensesOf } from "../reader/js/senses.js";
import { readFileSync } from "node:fs";
import { ancientRoots, readOrigin } from "../reader/js/roots.js";
import * as L from "../reader/js/listen.js";

let passed = 0;
const test = (name, fn) => { fn(); passed++; console.log("ok  ", name); };
const NOW = 1_700_000_000_000;

test("describeFeats reads like grammar notes", () => {
  assert.equal(describeFeats("Mood=Ind|Number=Sing|Person=3|Tense=Imp|VerbForm=Fin"), "3rd person singular imperfect indicative");
  assert.equal(describeFeats("Case=Gen|Gender=Masc|Number=Sing"), "singular masculine genitive");
  assert.equal(describeFeats("Tense=Past|VerbForm=Part"), "past participle");
  assert.equal(describeFeats("Case=Nom|Degree=Sup|Gender=Fem|Number=Sing"), "singular feminine nominative superlative");
  assert.equal(describeFeats(""), "");
  assert.equal(describeFeats(undefined), "");
  assert.deepEqual(parseFeats("A=b|C=d"), { A: "b", C: "d" });
  assert.equal(posLabel("AUX"), "auxiliary verb");
});

const word = (t, l, p, extra = {}) => ({ t, l, p, s: true, ...extra });
const punct = (t) => ({ t, p: "PUNCT", s: true });

test("tokenKeys handles contractions, punctuation and plain words", () => {
  const ins = { t: "ins", l: "in", p: "ADP", parts: [{ l: "in", p: "ADP" }, { l: "der", p: "DET" }] };
  assert.deepEqual(V.tokenKeys("de", ins), ["de:in|ADP", "de:der|DET"]);
  assert.deepEqual(V.tokenKeys("de", punct(",")), []);
  assert.deepEqual(V.tokenKeys("fr", word("livre", "livre", "NOUN")), ["fr:livre|NOUN"]);
});

test("statusOf: new by default, learning beats new, all parts must be known", () => {
  let v = {};
  const keys = ["fr:a|NOUN", "fr:b|NOUN"];
  assert.equal(V.statusOf(v, keys), "new");
  assert.equal(V.statusOf(v, []), "none");
  v = V.setStatus(v, keys[0], "known", NOW);
  assert.equal(V.statusOf(v, keys), "new");
  v = V.setStatus(v, keys[1], "learning", NOW);
  assert.equal(V.statusOf(v, keys), "learning");
  v = V.setStatus(v, keys[1], "known", NOW);
  assert.equal(V.statusOf(v, keys), "known");
});

test("setStatus is immutable and reset removes the entry", () => {
  const v0 = {};
  const v1 = V.setStatus(v0, "fr:a|NOUN", "learning", NOW, { lemma: "a", gloss: "x" });
  assert.deepEqual(v0, {});
  assert.equal(v1["fr:a|NOUN"].due, NOW);
  assert.equal(v1["fr:a|NOUN"].box, 0);
  assert.equal(v1["fr:a|NOUN"].gloss, "x");
  const v2 = V.setStatus(v1, "fr:a|NOUN", "new", NOW);
  assert.deepEqual(v2, {});
});

test("re-marking a learning word keeps its schedule", () => {
  let v = V.setStatus({}, "fr:a|NOUN", "learning", NOW);
  v = V.grade(v, "fr:a|NOUN", true, NOW);
  const before = v["fr:a|NOUN"];
  v = V.setStatus(v, "fr:a|NOUN", "learning", NOW + 5, { ctx: "new context" });
  assert.equal(v["fr:a|NOUN"].box, before.box);
  assert.equal(v["fr:a|NOUN"].due, before.due);
  assert.equal(v["fr:a|NOUN"].ctx, "new context");
});

test("review scheduling: good moves up a box, again resets, last box graduates", () => {
  const key = "de:Haus|NOUN";
  let v = V.setStatus({}, key, "learning", NOW);
  assert.equal(V.dueCards(v, "de", NOW).length, 1);
  assert.equal(V.dueCards(v, "fr", NOW).length, 0);
  v = V.grade(v, key, true, NOW);
  assert.equal(v[key].box, 1);
  assert.equal(v[key].due, NOW + 1 * V.DAY);
  assert.equal(V.dueCards(v, "de", NOW).length, 0);
  assert.equal(V.dueCards(v, "de", NOW + V.DAY).length, 1);
  v = V.grade(v, key, false, NOW + V.DAY);
  assert.equal(v[key].box, 0);
  assert.equal(v[key].due, NOW + V.DAY + 10 * 60 * 1000);
  for (let i = 0; i < V.BOXES.length; i++) v = V.grade(v, key, true, NOW);
  assert.equal(v[key].status, "known");
  assert.equal(v[key].due, undefined);
  assert.equal(V.dueCards(v, "de", NOW + 999 * V.DAY).length, 0);
});

test("grade ignores unknown or non-learning words", () => {
  const v = { "fr:a|NOUN": { status: "known" } };
  assert.equal(V.grade(v, "fr:a|NOUN", true, NOW), v);
  assert.equal(V.grade(v, "fr:zzz|NOUN", true, NOW), v);
});

test("coverage ignores punctuation and proper nouns", () => {
  const tokens = [word("Il", "il", "PRON"), word("lit", "lire", "VERB"), word("Paris", "Paris", "PROPN"), punct(".")];
  let v = V.setStatus({}, "fr:il|PRON", "known", NOW);
  v = V.setStatus(v, "fr:lire|VERB", "learning", NOW);
  const c = V.coverage(tokens, v, "fr");
  assert.equal(c.total, 2);
  assert.equal(c.known, 1);
  assert.equal(c.learning, 1);
  assert.equal(c.pctKnown, 50);
  assert.equal(c.pctSeen, 100);
  assert.equal(V.coverage([], {}, "fr").pctKnown, 0);
});

test("coverage counts unique new dictionary words once", () => {
  const tokens = [word("a", "a", "NOUN"), word("a", "a", "NOUN"), word("b", "b", "NOUN")];
  assert.equal(V.coverage(tokens, {}, "fr").uniqueNew, 2);
});

test("bulkKnownGrammar marks only unseen grammar words", () => {
  const tokens = [word("le", "le", "DET"), word("chat", "chat", "NOUN"), word("de", "de", "ADP"), word("Paris", "Paris", "PROPN")];
  let v = V.setStatus({}, "fr:de|ADP", "learning", NOW);
  const r = V.bulkKnownGrammar(v, tokens, "fr", NOW);
  assert.equal(r.changed, 1);
  assert.equal(r.vocab["fr:le|DET"].status, "known");
  assert.equal(r.vocab["fr:de|ADP"].status, "learning");
  assert.equal(r.vocab["fr:chat|NOUN"], undefined);
});

test("sentenceAround returns the surrounding sentence", () => {
  const t = [word("Il", "il", "PRON"), word("dort", "dormir", "VERB", { s: false }), { t: ".", p: "PUNCT", s: true },
             word("Elle", "elle", "PRON"), word("lit", "lire", "VERB", { s: false }), { t: ".", p: "PUNCT", s: false }];
  assert.equal(V.sentenceAround(t, 1), "Il dort.");
  assert.equal(V.sentenceAround(t, 4), "Elle lit.");
});

test("shipped sample data is consistent with reader expectations", () => {
  const lib = JSON.parse(readFileSync(new URL("../data/library.json", import.meta.url)));
  assert.ok(lib.texts.length >= 4);
  for (const meta of lib.texts) {
    const text = JSON.parse(readFileSync(new URL(`../data/texts/${meta.file}`, import.meta.url)));
    const flat = text.chapters.flatMap((c) => c.paragraphs.flat());
    for (const tok of flat) for (const k of V.tokenKeys(text.lang, tok)) {
      const entry = text.lexicon[k.slice(k.indexOf(":") + 1)];
      assert.ok(entry, `${meta.id}: missing lexicon for ${k}`);
    }
  }
});

// ------------------------------------------------------------- verse

const BR = { t: "\n", p: "BR" };

test("line breaks are not words and never counted", () => {
  assert.equal(V.isWord(BR), false);
  assert.deepEqual(V.tokenKeys("de", BR), []);
  const toks = [word("Der", "der", "DET"), BR, word("Mond", "Mond", "NOUN")];
  assert.equal(V.coverage(toks, {}, "de").total, 2);
});

test("lineAround and contextAround give the verse line for poems", () => {
  const t = [word("Der", "der", "DET"), word("Mond", "Mond", "NOUN", { s: false }), punct(","), BR,
             word("Die", "der", "DET"), word("Sterne", "Stern", "NOUN", { s: false }), { t: ".", p: "PUNCT", s: false }];
  assert.equal(V.lineAround(t, 1), "Der Mond,");
  assert.equal(V.lineAround(t, 5), "Die Sterne.");
  assert.equal(V.contextAround(t, 5, "poem"), "Die Sterne.");
});

test("sentenceAround shows line breaks as slashes", () => {
  const t = [word("Der", "der", "DET"), word("Mond", "Mond", "NOUN", { s: false }), BR,
             word("scheint", "scheinen", "VERB", { s: false }), { t: ".", p: "PUNCT", s: false }];
  assert.equal(V.sentenceAround(t, 1), "Der Mond / scheint.");
});

// ------------------------------------------------------------- senses

const livre = { senses: [{ g: "book", tags: ["masculine"] }, { g: "pound", tags: ["feminine"] }] };

test("senseView puts the chosen sense first and keeps the rest", () => {
  const v = senseView(livre, { k: 1, kw: ["feminine"] });
  assert.equal(v.primary.g, "pound");
  assert.deepEqual(v.others.map((s) => s.g), ["book"]);
  assert.deepEqual(v.why, ["feminine noun"]);
  assert.equal(summaryGloss(v), "pound");
  assert.equal(alsoGlosses(v), "book");
});

test("senseView: context-only choices say so, and k=0 is a real choice", () => {
  const v = senseView(livre, { k: 0, kw: ["context"] });
  assert.equal(v.primary.g, "book");
  assert.deepEqual(v.why, ["fits the context"]);
  const both = senseView(livre, { k: 0, kw: ["masculine", "context"] });
  assert.deepEqual(both.why, ["masculine noun"]);
});

test("senseView: a context gloss replaces the sense list head and is flagged", () => {
  const v = senseView(livre, { c: "darkness at dusk", kw: ["context"] });
  assert.equal(v.primary, null);
  assert.equal(v.contextual, "darkness at dusk");
  assert.equal(summaryGloss(v), "darkness at dusk");
  assert.deepEqual(v.why, ["no listed sense fits"]);
  assert.equal(v.others.length, 2);
});

test("senseView: nothing chosen shows every sense in order; bad indexes are ignored", () => {
  for (const part of [{}, { k: 9 }, { k: -1 }, { k: "1" }]) {
    const v = senseView(livre, part);
    assert.equal(v.primary, null);
    assert.equal(v.others.length, 2);
    assert.equal(summaryGloss(v), "book");
    assert.equal(alsoGlosses(v), "pound");
  }
});

test("senses fall back to plain glosses and to nothing", () => {
  assert.deepEqual(sensesOf({ glosses: ["a", "b"] }).map((s) => s.g), ["a", "b"]);
  assert.deepEqual(sensesOf(undefined), []);
  assert.equal(senseView(undefined, {}).others.length, 0);
});

test("tokenParts keeps the sense choice of simple tokens and contraction parts", () => {
  const simple = word("livre", "livre", "NOUN", { k: 1, kw: ["feminine"], c: "x" });
  const [p] = V.tokenParts(simple);
  assert.deepEqual([p.k, p.kw, p.c], [1, ["feminine"], "x"]);
  const ins = { t: "ins", l: "in", p: "ADP", parts: [{ l: "in", p: "ADP", k: 1 }, { l: "der", p: "DET" }] };
  assert.equal(V.tokenParts(ins)[0].k, 1);
});

test("shipped samples: sense indexes are in range and verse is well formed", () => {
  const lib = JSON.parse(readFileSync(new URL("../data/library.json", import.meta.url)));
  let chosen = 0, poems = 0;
  for (const meta of lib.texts) {
    const text = JSON.parse(readFileSync(new URL(`../data/texts/${meta.file}`, import.meta.url)));
    if (text.form === "poem") poems++;
    for (const ch of text.chapters) for (const para of ch.paragraphs) {
      if (text.form !== "poem") assert.ok(!para.some((t) => t.p === "BR"), `${meta.id}: BR in prose`);
      for (const tok of para) for (const part of V.tokenParts(tok)) {
        if (part.k === undefined) continue;
        chosen++;
        const n = sensesOf(text.lexicon[`${part.l}|${part.p}`]).length;
        assert.ok(part.k >= 0 && part.k < n, `${meta.id}: k out of range for ${part.l}`);
      }
    }
  }
  assert.ok(poems >= 2);
  assert.ok(chosen >= 5);
});

test("wordList filters, searches without accents and sorts", () => {
  let v = {};
  v = V.setStatus(v, "fr:être|AUX", "known", NOW, { gloss: "to be", word: "est" });
  v = V.setStatus(v, "fr:arbre|NOUN", "learning", NOW, { gloss: "tree" });
  v = V.setStatus(v, "fr:Écu|NOUN", "learning", NOW);
  v = V.setStatus(v, "de:Baum|NOUN", "known", NOW);
  assert.deepEqual(V.wordList(v, "fr").map((e) => e.lemma), ["arbre", "Écu", "être"]);
  assert.deepEqual(V.wordList(v, "fr", { status: "learning" }).map((e) => e.lemma), ["arbre", "Écu"]);
  assert.deepEqual(V.wordList(v, "fr", { query: "etre" }).map((e) => e.lemma), ["être"]);
  assert.deepEqual(V.wordList(v, "fr", { query: "TREE" }).map((e) => e.lemma), ["arbre"]);
  assert.equal(V.wordList(v, "fr")[1].pos, "NOUN"); // lemma and pos come from the key when not saved
  assert.deepEqual(V.wordCounts(v, "fr"), { known: 1, learning: 2 });
  assert.deepEqual(V.wordCounts(v, "de"), { known: 1, learning: 0 });
});

test("mergeBackup adds words, keeps the further progress and rejects junk", () => {
  let mine = {};
  mine = V.setStatus(mine, "fr:arbre|NOUN", "learning", NOW);
  mine = V.setStatus(mine, "fr:chat|NOUN", "known", NOW);
  let theirs = {};
  theirs = V.setStatus(theirs, "fr:arbre|NOUN", "known", NOW, { gloss: "tree" });
  theirs = V.setStatus(theirs, "fr:chat|NOUN", "learning", NOW);
  theirs = V.setStatus(theirs, "de:Haus|NOUN", "learning", NOW);
  theirs["bad key"] = { status: "known" };
  theirs["fr:x|NOUN"] = { status: "weird" };
  const backup = JSON.parse(JSON.stringify(V.makeBackup(theirs, NOW)));
  const r = V.mergeBackup(mine, backup);
  assert.equal(r.added, 1);
  assert.equal(r.updated, 1);
  assert.equal(r.vocab["fr:arbre|NOUN"].status, "known");
  assert.equal(r.vocab["fr:arbre|NOUN"].due, undefined);
  assert.equal(r.vocab["fr:chat|NOUN"].status, "known"); // known is not pushed back to learning
  assert.equal(r.vocab["de:Haus|NOUN"].box, 0);
  assert.equal(r.vocab["bad key"], undefined);
  assert.equal(r.vocab["fr:x|NOUN"], undefined);
  assert.throws(() => V.mergeBackup(mine, { hello: 1 }), /not a LangoJoe word backup/);
});

test("wordIndex finds the saved form as a whole word", () => {
  assert.equal(V.wordIndex("das Kind, da war es", "da"), 10);
  assert.equal(V.wordIndex("Da ging das Kind", "Da"), 0);
  assert.equal(V.wordIndex("l'arbre", "arbre"), 2);
  assert.equal(V.wordIndex("dass", "da"), 0); // no whole-word match: fall back to the first one
  assert.equal(V.wordIndex("abc", "x"), -1);
  assert.equal(V.wordIndex("", "x"), -1);
});

test("ancientRoots links Greek words to Kevilex and Latin to Lectio", () => {
  const stern = "From Middle High German stërne, from Old High German sterno. Cognate with Old English steorra; Latin stēlla and Ancient Greek ἀστήρ (astḗr).";
  const r = ancientRoots(stern);
  assert.deepEqual(r.map((x) => [x.lang, x.word]), [["Ancient Greek", "ἀστήρ"], ["Latin", "stēlla"], ["Old English", "steorra"]]);
  assert.equal(r[0].href, "https://kevilex.com/dictionary?q=" + encodeURIComponent("ἀστήρ"));
  assert.equal(r[1].href, "https://lectio.studiuminstitute.org/index.html?course=latin");
  assert.deepEqual(ancientRoots("From Vulgar Latin *bellitās, from Latin bellus.").map((x) => x.word), ["bellus"]);
  assert.deepEqual(ancientRoots("From Old French arbre."), []);
  assert.deepEqual(ancientRoots(""), []);
});

test("listen mode pairs sentences and couplets with their English", () => {
  const w = (t, sp = true, n) => ({ t, s: sp, l: t, p: "NOUN", ...(n ? { n } : {}) });
  const br = { t: "\n", p: "BR" }, dot = { t: ".", s: true, p: "PUNCT" };
  const prose = { paragraphs: [[w("Un", true), w("chat", false), dot, w("Il", true), w("dort", false), dot], [w("Fin", false), dot]],
    en: [[[0, 3, "A cat."], [3, 6, "It sleeps."]], null] };
  assert.deepEqual(L.passages(prose, "prose").map((x) => [x.src, x.en]), [["Un chat.", "A cat."], ["Il dort.", "It sleeps."], ["Fin.", null]]);
  const verse = { paragraphs: [[w("icy", false, "ici"), br, w("deux", false), br, w("trois", false)]], en: [[[0, 5, "here\ntwo\nthree"]]] };
  const v = L.passages(verse, "poem");
  assert.deepEqual(v.map((x) => [x.src, x.say, x.en]), [["icy\ndeux", "ici, deux", "here\ntwo"], ["trois", "trois", "three"]]);
  verse.en = [[[0, 5, "here\ntwo and three"]]]; // line counts differ: keep the stanza whole
  assert.equal(L.passages(verse, "poem").length, 1);
});

test("listen mode says original, English, then the original slower", () => {
  const o = { ...L.LISTEN_DEFAULTS, rate: 0.8 };
  const p = { say: "Il dort.", en: "It\nsleeps." };
  assert.deepEqual(L.steps(p, "fr", o).map((x) => [x.text, x.lang, x.rate]), [["Il dort.", "fr", 0.8], ["It sleeps.", "en", 1], ["Il dort.", "fr", 0.6]]);
  assert.equal(L.steps(p, "fr", { ...o, english: false, repeat: false }).length, 1);
  assert.equal(L.steps({ say: "Il dort.", en: null }, "fr", o).length, 2);
});

test("long sentences are spoken in pieces without losing words", () => {
  const long = "Un renard affamé, voyant des grappes, ".repeat(12).trim();
  const got = L.pieces(long);
  assert.ok(got.length > 1 && got.every((x) => x.length <= 180));
  assert.equal(got.join(" "), long);
  assert.equal(L.pieces("x".repeat(400)).join("").length, 400);
  assert.deepEqual(L.pieces("Oui."), ["Oui."]);
});

test("an abbreviated title does not end the sentence", () => {
  const w = (t, s = true) => ({ t, s });
  const t = [w("La"), w("chèvre"), w("de"), w("M", false), w("."), w("Seguin", false), w("."), w("Fin", false), w(".", false)];
  assert.equal(V.sentenceAround(t, 1), "La chèvre de M. Seguin.");
  assert.equal(V.sentenceAround(t, 5), "La chèvre de M. Seguin.");
});

test("etymology trees become words, a line of ancestors and clean roots", () => {
  const o = readOrigin("Etymology tree\nAncient Greek σχολή (skholḗ)bor.\nLatin scholabor.\nOld Polish szkoła\nPolish szkoła\nInherited from Old Polish szkoła.", "Polish", "szkoła");
  assert.equal(o.prose, "Inherited from Old Polish szkoła.");
  assert.equal(o.line, "Ancient Greek σχολή (skholḗ) → Latin schola → Old Polish szkoła → Polish szkoła");
  assert.deepEqual(ancientRoots(o.roots).map((r) => r.word), ["σχολή", "schola"]);
  const two = readOrigin("Etymology tree\nPolish łóżko\n▲\nPolish -ko\nPolish łóżeczko\nFrom łóżko + -ko.", "Polish", "łóżeczko");
  assert.deepEqual([two.prose, two.line], ["From łóżko + -ko.", ""]);
  assert.equal(readOrigin("From Latin bonus.", "French", "bon").prose, "From Latin bonus.");
});

console.log(`\n${passed} tests passed`);
