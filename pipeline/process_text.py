"""Turn a raw text file into the JSON the reader displays.

Example:
  python -m pipeline.process_text --lang fr --input data/raw/essais.txt \
      --id essais --title "Essais (extrait)" --author Montaigne --year 1580 \
      --era historical --level C1 --lexicon data/lexicon/fr.sqlite

Pipeline: split chapters -> tokenise -> normalise old spelling -> analyse
(Stanza or dictionary) -> attach dictionary entries -> choose senses -> write JSON.

Poetry: add --form poem. Stanzas (blank-line separated) and verse lines are kept,
poetic elisions (hab', ew'ge, glüh'n) are restored, and the reader numbers the lines.
Use --chapter-pattern to split an anthology into poems at their title lines.
Add --llm-senses to let a language model pick senses in context: Claude (needs
ANTHROPIC_API_KEY) or, with --backend local, a model running on this machine.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import corrections, llm_senses, polish, senses
from .analyze import CONTRACTIONS, Analyzer, make_analyzer
from .library import update_manifest, write_text
from .lexicon import Lexicon
from .normalize import POETIC, fold_apostrophe, normalize_token
from .tokens import RawToken, merge_elisions, sentence_spans, tokenize_lines

SKIP_LEXICON_POS = {"PUNCT", "SYM", "BR"}


def wants_lexicon_entry(lemma: str, pos: str) -> bool:
    """Spelled-out numbers (deux, tausend) get an entry; digits and Roman numerals do not.

    Roman numerals (XV, IV) would otherwise match the dictionary's entries for the letters.
    """
    if not pos or pos in SKIP_LEXICON_POS:
        return False
    if pos == "NUM":
        return lemma.islower() and all(ch.isalpha() or ch == "-" for ch in lemma)
    return True


def split_chapters(text: str, pattern: Optional[str], default_title: str) -> List[Tuple[str, str]]:
    """Split on heading lines matching `pattern` (a regex); else one chapter."""
    if not pattern:
        return [(default_title, text)]
    rx = re.compile(pattern, re.M)
    matches: List[re.Match] = []
    for m in rx.finditer(text):
        # A poem named after its first line: the repeat right below the heading is the line, not a heading.
        if matches and m.group().strip() == matches[-1].group().strip() and not text[matches[-1].end():m.start()].strip():
            continue
        matches.append(m)
    if not matches:
        return [(default_title, text)]
    chapters: List[Tuple[str, str]] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chapters.append((m.group().strip(), text[m.end():end]))
    return [(t, b) for t, b in chapters if b.strip()]


def make_elision_checker(lang: str, lexicon: Optional[Lexicon]):
    """Decide whether word + apostrophe (+ word) is a real poetic elision."""
    table = POETIC.get(lang, {})

    def known(joined: str) -> bool:
        if fold_apostrophe(joined.lower()) in table:
            return True
        if lexicon and lang == "de" and joined[-1:] in ("'", "\u2019"):
            stem = joined[:-1]
            return lexicon.has_form(stem + "e") and not lexicon.has_form(stem)
        return False

    return known


# French inversion: dit-il, êtes-vous, a-t-elle. The tagger lemmatises the whole hyphenated
# string, so take the lemma of the verb in front of the pronoun instead.
_FR_INVERSION = re.compile(
    r"^(?P<base>.+?)-(?:t-)?(?:il|ils|elle|elles|on|je|tu|nous|vous|ce|moi|toi|lui|le|la|les|y|en)$",
    re.IGNORECASE)


_FR_OBJECT_PRONOUNS = {"moi", "toi", "lui", "le", "la", "les", "y", "en", "leur"}

_FR_NEGATION_NOUNS = {"point", "pas"}
_NOT_BEFORE_NEGATION = {"DET", "ADJ", "NUM", "ADP"}


def fix_french_negation(words, analyses) -> None:
    """Retag point/pas as adverbs in "ne ... point", where taggers say NOUN.

    Only when no determiner or adjective stands right before it (un point, le pas).
    """
    for i, (word, an) in enumerate(zip(words, analyses)):
        if an.upos != "NOUN" or word.lower() not in _FR_NEGATION_NOUNS:
            continue
        before = [w.lower().rstrip("'’") for w in words[max(0, i - 6):i]]
        if "ne" not in before and "n" not in before:
            continue
        if i and analyses[i - 1].upos in _NOT_BEFORE_NEGATION and words[i - 1].lower() not in ("ne", "n"):
            continue
        an.upos = "ADV"


class LemmaRepairAnalyzer:
    """Wraps a tagger and replaces lemmas the dictionary does not know (see repair_lemma)."""

    def __init__(self, inner: Analyzer, lexicon: Lexicon):
        self.inner, self.lexicon = inner, lexicon

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def analyze(self, sentences, lang):
        if lang == "pl":
            return polish.analyze(self.inner, sentences, lang, self.lexicon)
        result = self.inner.analyze(sentences, lang)
        for words, analyses in zip(sentences, result):
            if lang == "fr":
                fix_french_negation(words, analyses)
            for word, an in zip(words, analyses):
                if an.upos in ("PUNCT", "SYM", "X") or not any(c.isalpha() for c in word):
                    continue
                inv = _FR_INVERSION.match(word) if lang == "fr" else None
                if inv and an.upos not in ("VERB", "AUX") and not self.lexicon.has_headword(word.lower()):
                    # dit-il, Prête-moi, Dormez-vous: taggers often call these adverbs or nouns
                    verbs = [h for h in self.lexicon.lookup_form(inv.group("base").lower())
                             if h[1] in ("VERB", "AUX") and self.lexicon.has_headword(h[0])]
                    # an object pronoun after the hyphen marks an imperative (Prête-moi, Porte-lui);
                    # a subject pronoun marks a question (dit-il, Dormez-vous)
                    obj = word.rsplit("-", 1)[-1].lower() in _FR_OBJECT_PRONOUNS
                    verbs.sort(key=lambda h: ("Mood=Imp" not in h[2]) if obj else ("Mood=Ind" not in h[2]))
                    verb = verbs[0] if verbs else None
                    if verb:
                        an.upos, an.feats = verb[1], verb[2] or an.feats
                if inv and an.upos in ("VERB", "AUX"):
                    an.lemma = self.lexicon.repair_lemma("", an.upos, inv.group("base"))
                else:
                    an.lemma = self.lexicon.repair_lemma(an.lemma, an.upos, word)
        return result


def _process_unit(
    lines: List[str], lang: str, era: str, analyzer: Analyzer,
    variants: Optional[Dict[str, str]], poetic: bool, known,
) -> List[Dict[str, Any]]:
    """One paragraph (one line) or one stanza (several lines) -> token dicts."""
    raw: List[RawToken] = tokenize_lines(lines, lang)
    if poetic:
        raw = merge_elisions(raw, lang, known)
    core = [t for t in raw if t.kind != "br"]
    modern = [
        normalize_token(t.text, lang, era, variants, poetic) if t.is_word else t.text
        for t in core
    ]
    spans = sentence_spans(core)
    analyses = analyzer.analyze([modern[a:b] for a, b in spans], lang)
    flat = iter([an for sent in analyses for an in sent])
    mods = iter(modern)

    out: List[Dict[str, Any]] = []
    for tok in raw:
        if tok.kind == "br":
            out.append({"t": "\n", "p": "BR"})
            continue
        mod, an = next(mods), next(flat)
        d: Dict[str, Any] = {"t": tok.text, "s": tok.space}
        if tok.kind == "punct":
            d["p"] = "PUNCT"
        elif tok.kind == "num":
            d["p"] = "NUM"
        else:
            d["l"], d["p"] = an.lemma, an.upos
            if an.feats:
                d["m"] = an.feats
            if mod != tok.text:
                d["n"] = mod
            if an.alts:
                d["alts"] = an.alts
            parts = CONTRACTIONS.get(lang, {}).get(mod.lower()) or an.parts
            if parts:
                d["parts"] = [
                    {"l": l, "p": p, **({"m": m} if m else {})} for l, p, m in parts
                ]
                d["l"], d["p"] = parts[0][0], parts[0][1]
        out.append(d)
    return out


def process(
    text: str, *, lang: str, text_id: str, title: str, author: str,
    era: str = "modern", year: Optional[int] = None, level: str = "",
    analyzer: Analyzer, lexicon: Optional[Lexicon] = None,
    chapter_pattern: Optional[str] = None, use_lexicon_variants: bool = True,
    form: str = "prose", llm_client: Optional[llm_senses.Client] = None,
    llm_cache: Optional[llm_senses.Cache] = None, llm_model: str = llm_senses.DEFAULT_MODEL,
    llm_settings: Optional[llm_senses.Settings] = None,
) -> Dict[str, Any]:
    if lexicon is not None:
        analyzer = LemmaRepairAnalyzer(analyzer, lexicon)
    variants = lexicon.variants() if (lexicon and use_lexicon_variants and era == "historical") else None
    if lang == "pl" and lexicon is not None:
        variants = {**(variants or {}), **polish.old_spellings(re.findall(r"[^\W\d_]+", text), lexicon)}
        variants = {k: v for k, v in variants.items() if not lexicon.has_form(k) or k in polish.ALWAYS_OLD}
    chapters: List[Dict[str, Any]] = []
    keys: set = set()
    poem = form == "poem"
    poetic = poem or era == "historical"
    known = make_elision_checker(lang, lexicon)

    for ch_title, body in split_chapters(text, chapter_pattern, title):
        paragraphs = []
        for block in re.split(r"\n\s*\n", body):
            if poem:
                lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
            else:
                one = " ".join(block.split())
                lines = [one] if one else []
            if not lines:
                continue
            toks = _process_unit(lines, lang, era, analyzer, variants, poetic, known)
            paragraphs.append(toks)
        if paragraphs:
            chapters.append({"title": ch_title, "paragraphs": paragraphs})

    corrections.apply({"id": text_id, "lang": lang, "chapters": chapters}, lexicon, corrections.load())
    for ch in chapters:
        for t in (t for para in ch["paragraphs"] for t in para):
            for part in t.get("parts") or [t]:
                if wants_lexicon_entry(part.get("l", ""), part.get("p", "")):
                    keys.add((part["l"], part["p"]))

    entries: Dict[str, Any] = {}
    for lemma, pos in sorted(keys):
        found = lexicon.entry(lemma, pos) if lexicon else None
        entry: Dict[str, Any] = {"lemma": lemma, "pos": pos,
                                 "glosses": (found or {}).get("glosses", []),
                                 "senses": (found or {}).get("senses", [])}
        if found and found.get("etymology"):
            entry["etymology"] = found["etymology"]
        entries[f"{lemma}|{pos}"] = entry

    kind = type(analyzer).__name__.replace("Analyzer", "").lower()
    result = {
        "id": text_id, "title": title, "author": author, "lang": lang, "era": era,
        "form": form, "year": year, "level": level,
        "annotation": f"{kind}{'+wiktionary' if lexicon else ''}, unreviewed",
        "chapters": chapters, "lexicon": entries,
    }
    senses.annotate(result)
    note = "senses:rules"
    label = None
    if llm_settings is not None:
        stats = llm_senses.annotate_with_llm(
            result, llm_settings.client, cache=llm_cache, model=llm_settings.label,
            max_items=llm_settings.max_items, allow_gloss=llm_settings.allow_gloss,
            as_object=llm_settings.as_object, protect_rules=llm_settings.protect_rules,
            votes=llm_settings.votes)
        label = llm_settings.label
    elif llm_client is not None:
        stats = llm_senses.annotate_with_llm(result, llm_client, cache=llm_cache, model=llm_model)
        label = llm_model
    if label is not None:
        print(f"  LLM senses ({label}): {stats['applied']} words decided, {stats['calls']} requests, "
              f"{stats['cached']} cached, {stats['failed']} failed")
        note = "senses:rules+llm"
    result["annotation"] += f", {note}" + (f", llm:{label}" if label else "")
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", required=True, choices=["fr", "de", "pl"])
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--id", required=True, dest="text_id")
    ap.add_argument("--title", required=True)
    ap.add_argument("--author", required=True)
    ap.add_argument("--year", type=int)
    ap.add_argument("--level", default="")
    ap.add_argument("--era", choices=["modern", "historical"], default="modern")
    ap.add_argument("--form", choices=["prose", "poem"], default="prose")
    ap.add_argument("--llm-senses", action="store_true", help="let a language model pick senses in context")
    llm_senses.add_cli_args(ap)
    ap.add_argument("--lexicon", type=Path, help="SQLite lexicon from build_lexicon")
    ap.add_argument("--analyzer", choices=["auto", "stanza", "dictionary", "none"], default="auto")
    ap.add_argument("--chapter-pattern", help="regex matching chapter heading lines")
    ap.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parent.parent / "data")
    args = ap.parse_args()

    lex = Lexicon(args.lexicon) if args.lexicon and args.lexicon.exists() else None
    if args.lexicon and lex is None:
        print(f"Warning: lexicon {args.lexicon} not found, continuing without it.")
    settings = None
    if args.llm_senses:
        try:
            settings = llm_senses.settings_from_args(args)
        except llm_senses.LLMError as exc:
            raise SystemExit(str(exc))
    analyzer = make_analyzer(args.analyzer, args.lang, lex)
    text = args.input.read_text(encoding="utf-8")
    result = process(
        text, lang=args.lang, text_id=args.text_id, title=args.title, author=args.author,
        era=args.era, year=args.year, level=args.level, analyzer=analyzer, lexicon=lex,
        chapter_pattern=args.chapter_pattern, form=args.form,
        llm_settings=settings,
        llm_cache=llm_senses.Cache(args.data_dir / "cache" / "senses.jsonl") if settings else None,
    )
    out = write_text(args.data_dir, result)
    update_manifest(args.data_dir, result)
    n = sum(1 for c in result["chapters"] for p in c["paragraphs"] for t in p if t["p"] not in ("PUNCT", "NUM", "BR"))
    print(f"Wrote {out} ({len(result['chapters'])} chapters, {n:,} words, "
          f"{len(result['lexicon']):,} dictionary entries)")


if __name__ == "__main__":
    main()
