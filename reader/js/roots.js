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
