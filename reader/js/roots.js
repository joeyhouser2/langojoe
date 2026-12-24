// Links from a word's origin to sister readers for the ancient languages it comes from.
// Kevilex (Ancient Greek, Old English) opens a Greek word directly with ?q=; its language
// is a visitor setting, so Old English roots link to the site itself. Lectio (Greek, Latin)
// has no word address, so Latin roots link to its Latin course.
const KEVILEX = "https://kevilex.com/";
const LECTIO = "https://lectio.studiuminstitute.org/";

const SOURCES = [
  { lang: "Ancient Greek", site: "Kevilex", href: (w) => `${KEVILEX}dictionary?q=${encodeURIComponent(w)}`, label: (w) => `Look up ${w} on Kevilex` },
  { lang: "Latin", site: "Lectio", href: () => `${LECTIO}index.html?course=latin`, label: () => "Read Latin on Lectio" },
  { lang: "Old English", site: "Kevilex", href: () => KEVILEX, label: () => "Read Old English on Kevilex" },
];

// Many entries open with an "Etymology tree": one ancestor per line, with notes such as "bor." (borrowed)
// stuck to the word, ending at the headword itself. Then comes the etymology in words.
const TREE_NOTE = /(?:der|ubor|slbor|bor|flu|influ|sl|clip|dup|bf|calq|inh)\.\??$/;

/** { prose, line, roots }: the etymology in words, the ancestors in a row if the tree has one branch, and text to find roots in. */
export function readOrigin(etymology, language, lemma) {
  const text = (etymology || "").trim();
  if (!text.startsWith("Etymology tree")) return { prose: text, line: "", roots: text };
  const lines = text.split("\n").slice(1).map((l) => l.trim().replace(TREE_NOTE, "").trim());
  const end = lines.lastIndexOf(`${language} ${lemma}`);
  const tree = end < 0 ? lines : lines.slice(0, end + 1);
  const prose = end < 0 ? "" : lines.slice(end + 1).join("\n").trim();
  const line = tree.includes("\u25b2") || tree.length < 2 || tree.length > 8 ? "" : tree.join(" \u2192 ");
  return { prose: prose || line, line: prose ? line : "", roots: `${lines.join("\n")}` };
}

// The first root word named for each language, e.g. "from Latin stēlla" -> { lang: "Latin", word: "stēlla", ... }.
// "Vulgar Latin", "Medieval Latin" etc. count as Latin; a reconstructed *form is skipped.
export function ancientRoots(etymology) {
  if (!etymology) return [];
  const out = [];
  for (const s of SOURCES) {
    const re = new RegExp(`(?:^|[^\\p{L}])${s.lang} (?!\\*)([\\p{L}\\p{M}ʼ’'-]+)`, "u");
    const m = etymology.match(re);
    if (!m) continue;
    const word = m[1].replace(/[-'’]+$/, "");
    if (!word) continue;
    out.push({ lang: s.lang, word, site: s.site, href: s.href(word), label: s.label(word) });
  }
  return out;
}
