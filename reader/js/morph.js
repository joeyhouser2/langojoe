// Turn Universal Dependencies features ("Case=Nom|Number=Sing") into plain words.

const POS_LABELS = {
  NOUN: "noun", VERB: "verb", AUX: "auxiliary verb", ADJ: "adjective", ADV: "adverb",
  ADP: "preposition", DET: "determiner", PRON: "pronoun",
  CCONJ: "coordinating conjunction", SCONJ: "subordinating conjunction",
  PROPN: "proper noun", NUM: "numeral", INTJ: "interjection", PART: "particle",
  X: "unclassified", SYM: "symbol", PUNCT: "punctuation",
};

const VALUES = {
  PronType: { Rel: "relative", Dem: "demonstrative", Int: "interrogative", Ind: "indefinite", Neg: "negative", Tot: "total", Rcp: "reciprocal" },
  Definite: { Def: "definite", Ind: "indefinite" },
  Person: { "1": "1st person", "2": "2nd person", "3": "3rd person" },
  Number: { Sing: "singular", Plur: "plural" },
  Gender: { Masc: "masculine", Fem: "feminine", Neut: "neuter" },
  Animacy: { Hum: "personal", Nhum: "animate", Inan: "inanimate" },
  Case: { Nom: "nominative", Acc: "accusative", Dat: "dative", Gen: "genitive", Ins: "instrumental", Loc: "locative", Voc: "vocative" },
  Degree: { Cmp: "comparative", Sup: "superlative" },
  Aspect: { Perf: "perfective", Imp: "imperfective" },
  Tense: { Pres: "present", Past: "past", Imp: "imperfect", Pqp: "pluperfect", Fut: "future" },
  Mood: { Ind: "indicative", Sub: "subjunctive", Imp: "imperative", Cnd: "conditional" },
  VerbForm: { Inf: "infinitive", Part: "participle", Ger: "gerund", Conv: "adverbial participle", Vnoun: "verbal noun" },
  Voice: { Pass: "passive" },
  Reflex: { Yes: "reflexive" },
  Poss: { Yes: "possessive" },
  Polarity: { Neg: "negative" },
};
const ORDER = Object.keys(VALUES);

export function posLabel(pos) {
  return POS_LABELS[pos] || String(pos || "").toLowerCase();
}

export function parseFeats(str) {
  const out = {};
  if (!str) return out;
  for (const pair of str.split("|")) {
    const i = pair.indexOf("=");
    if (i > 0) out[pair.slice(0, i)] = pair.slice(i + 1);
  }
  return out;
}

export function describeFeats(str) {
  const f = parseFeats(str);
  const words = [];
  for (const name of ORDER) {
    const v = f[name];
    if (v !== undefined && VALUES[name][v]) words.push(VALUES[name][v]);
  }
  return words.join(" ");
}
