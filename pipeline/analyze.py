"""Morphological analysis: lemma, part of speech and features for each token.

Two analyzers share one interface:
  StanzaAnalyzer      neural tagger, context-aware (best quality, needs `pip install stanza`)
  DictionaryAnalyzer  looks forms up in the Wiktionary-derived lexicon (no ML, ambiguous
                      forms get the most likely part of speech only)
Both receive MODERN spellings, so normalisation must run first.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .lexicon import Lexicon


@dataclass
class Analysis:
    lemma: str
    upos: str
    feats: str = ""
    alts: List[str] = field(default_factory=list)  # other candidate lemmas (dictionary mode)
    parts: List[tuple] = field(default_factory=list)  # (lemma, upos, feats) of a word written as two


def _is_punct(s: str) -> bool:
    return not any(ch.isalnum() for ch in s)


def _is_number(s: str) -> bool:
    return s[:1].isdigit()


FR_ELISIONS = {
    "c'": ("ce", "PRON"), "d'": ("de", "ADP"), "j'": ("je", "PRON"),
    "l'": ("le", "DET"), "m'": ("me", "PRON"), "n'": ("ne", "ADV"),
    "s'": ("se", "PRON"), "t'": ("te", "PRON"), "qu'": ("que", "SCONJ"),
    "jusqu'": ("jusque", "ADP"), "lorsqu'": ("lorsque", "SCONJ"),
    "puisqu'": ("puisque", "SCONJ"), "quoiqu'": ("quoique", "SCONJ"),
    "quelqu'": ("quelque", "DET"), "presqu'": ("presque", "ADV"),
}

# Contractions: written as one word, analysed as two. Shown as parts in the reader.
CONTRACTIONS = {
    "fr": {
        "du": [("de", "ADP", ""), ("le", "DET", "Definite=Def|Gender=Masc|Number=Sing")],
        "au": [("à", "ADP", ""), ("le", "DET", "Definite=Def|Gender=Masc|Number=Sing")],
        "aux": [("à", "ADP", ""), ("le", "DET", "Definite=Def|Number=Plur")],
    },
    "de": {
        "im": [("in", "ADP", ""), ("der", "DET", "Case=Dat|Gender=Masc|Number=Sing")],
        "ins": [("in", "ADP", ""), ("der", "DET", "Case=Acc|Gender=Neut|Number=Sing")],
        "am": [("an", "ADP", ""), ("der", "DET", "Case=Dat|Gender=Masc|Number=Sing")],
        "ans": [("an", "ADP", ""), ("der", "DET", "Case=Acc|Gender=Neut|Number=Sing")],
        "zum": [("zu", "ADP", ""), ("der", "DET", "Case=Dat|Gender=Masc|Number=Sing")],
        "zur": [("zu", "ADP", ""), ("der", "DET", "Case=Dat|Gender=Fem|Number=Sing")],
        "vom": [("von", "ADP", ""), ("der", "DET", "Case=Dat|Gender=Masc|Number=Sing")],
        "beim": [("bei", "ADP", ""), ("der", "DET", "Case=Dat|Gender=Masc|Number=Sing")],
        "aufs": [("auf", "ADP", ""), ("der", "DET", "Case=Acc|Gender=Neut|Number=Sing")],
        "fürs": [("für", "ADP", ""), ("der", "DET", "Case=Acc|Gender=Neut|Number=Sing")],
        "ums": [("um", "ADP", ""), ("der", "DET", "Case=Acc|Gender=Neut|Number=Sing")],
        "durchs": [("durch", "ADP", ""), ("der", "DET", "Case=Acc|Gender=Neut|Number=Sing")],
    },
}


class Analyzer:
    def analyze(self, sentences: Sequence[Sequence[str]], lang: str) -> List[List[Analysis]]:
        raise NotImplementedError


class NullAnalyzer(Analyzer):
    """No analysis: lemma is the lower-cased form. Useful to test the rest of the pipeline."""

    def analyze(self, sentences, lang):
        out = []
        for sent in sentences:
            row = []
            for w in sent:
                if _is_punct(w):
                    row.append(Analysis(w, "PUNCT"))
                elif _is_number(w):
                    row.append(Analysis(w, "NUM"))
                else:
                    row.append(Analysis(w.lower(), "X"))
            out.append(row)
        return out


class StanzaAnalyzer(Analyzer):
    """Context-aware tagging with Stanza (https://stanfordnlp.github.io/stanza/)."""

    def __init__(self, lang: str):
        import stanza  # imported lazily so the rest of the package works without it

        try:
            # the copy on disk: a check online can unpack it again while another process reads it
            self.nlp = stanza.Pipeline(
                lang=lang, processors="tokenize,pos,lemma",
                tokenize_pretokenized=True, verbose=False, download_method=None,
            )
        except Exception:
            stanza.download(lang, verbose=False)
            self.nlp = stanza.Pipeline(
                lang=lang, processors="tokenize,pos,lemma",
                tokenize_pretokenized=True, verbose=False,
            )

    def analyze(self, sentences, lang):
        if not sentences:
            return []
        doc = self.nlp([list(s) for s in sentences])
        out: List[List[Analysis]] = []
        for sent, src in zip(doc.sentences, sentences):
            row = []
            for word, surface in zip(sent.words, src):
                lemma = word.lemma or surface.lower()
                row.append(Analysis(lemma, word.upos or "X", word.feats or ""))
            out.append(row)
        return out


class DictionaryAnalyzer(Analyzer):
    """Look every form up in the lexicon's `forms` table. No context, no ML."""

    def __init__(self, lexicon: Lexicon):
        self.lex = lexicon

    def _one(self, w: str, lang: str, sentence_initial: bool) -> Analysis:
        if _is_punct(w):
            return Analysis(w, "PUNCT")
        if _is_number(w):
            return Analysis(w, "NUM")
        elided = w.lower().replace("\u2019", "'")
        if lang == "fr" and elided in FR_ELISIONS:
            lemma, upos = FR_ELISIONS[elided]
            return Analysis(lemma, upos)
        if lang == "de":
            tries = list(dict.fromkeys([w, w.lower(), w.capitalize()]))
        else:
            tries = list(dict.fromkeys([w, w.lower()]))
        for cand in tries:
            hits = self.lex.lookup_form(cand)
            if hits:
                lemma, upos, feats = hits[0]
                return Analysis(lemma, upos, feats, [h[0] for h in hits[1:4]])
            if self.lex.has_headword(cand):
                return Analysis(cand, "X")
        return Analysis(w.lower() if lang == "fr" else w, "X")

    def analyze(self, sentences, lang):
        return [
            [self._one(w, lang, i == 0) for i, w in enumerate(sent)]
            for sent in sentences
        ]


def make_analyzer(kind: str, lang: str, lexicon: Optional[Lexicon]) -> Analyzer:
    """kind: auto | stanza | dictionary | none."""
    if kind == "none":
        return NullAnalyzer()
    if kind == "stanza":
        return StanzaAnalyzer(lang)
    if kind == "dictionary":
        if lexicon is None:
            raise SystemExit("The dictionary analyzer needs --lexicon (build one with pipeline.build_lexicon).")
        return DictionaryAnalyzer(lexicon)
    # auto
    try:
        return StanzaAnalyzer(lang)
    except ImportError:
        if lexicon is not None:
            print("stanza not installed: using the dictionary analyzer (lower quality).")
            return DictionaryAnalyzer(lexicon)
        print("stanza not installed and no lexicon given: tokens will have no lemmas.")
        return NullAnalyzer()
