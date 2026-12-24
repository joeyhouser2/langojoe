"""Tokenisation and sentence splitting for French, German and Polish."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

_WORD = r"[^\W\d_]+(?:-[^\W\d_]+)*"
_FR_ELISION = r"(?:qu|jusqu|lorsqu|puisqu|quoiqu|quelqu|presqu|[cdjlmnst])['\u2019]"

_FR_RE = re.compile(
    rf"(?P<word>aujourd['\u2019]hui)"
    rf"|(?P<elision>{_FR_ELISION})"
    rf"|(?P<word2>{_WORD})"
    rf"|(?P<num>\d+(?:[.,]\d+)*)"
    rf"|(?P<punct>[^\w\s])",
    re.IGNORECASE | re.UNICODE,
)
_DE_RE = re.compile(
    rf"(?P<word>{_WORD})"
    rf"|(?P<num>\d+(?:[.,]\d+)*)"
    rf"|(?P<punct>[^\w\s])",
    re.UNICODE,
)

SENT_END = {".", "!", "?", "\u2026"}
CLOSERS = {'"', "\u00bb", "\u201d", "\u2019", ")", "\u201c"}
OPENERS = {'"', "\u00ab", "\u201e", "\u201c", "("}
ABBREVIATIONS = {"M", "Mme", "Mlle", "MM", "Dr", "Hr", "Nr", "St", "Fr", "Prof"}


@dataclass
class RawToken:
    text: str
    space: bool  # whitespace follows this token in the source
    kind: str    # "word" | "elision" | "num" | "punct" | "br" (verse line break)

    @property
    def is_word(self) -> bool:
        return self.kind in ("word", "elision")


def tokenize(text: str, lang: str) -> List[RawToken]:
    pattern = _FR_RE if lang == "fr" else _DE_RE
    out: List[RawToken] = []
    for m in pattern.finditer(text):
        kind = m.lastgroup or "punct"
        if kind == "word2":
            kind = "word"
        nxt = text[m.end():m.end() + 1]
        out.append(RawToken(m.group(), nxt != "" and nxt.isspace(), kind))
    return out


def tokenize_lines(lines: List[str], lang: str) -> List[RawToken]:
    """Tokenise verse lines, putting a "br" token between lines."""
    out: List[RawToken] = []
    for n, line in enumerate(lines):
        if n:
            out.append(RawToken("\n", False, "br"))
        out.extend(tokenize(line, lang))
    return out


APOSTROPHES = {"'", "\u2019"}


def merge_elisions(tokens: List[RawToken], lang: str, is_known) -> List[RawToken]:
    """Rejoin poetic elisions the tokeniser split at the apostrophe.

    hab' ; ew'ge ; glüh'n ; and the German clitic 's (geht's). `is_known(joined)`
    decides whether a candidate is a real elision, so quotation marks and
    possessives are left alone.
    """
    out: List[RawToken] = []
    n = len(tokens)
    i = 0
    while i < n:
        t = tokens[i]
        if t.kind == "word" and not t.space and i + 1 < n and tokens[i + 1].text in APOSTROPHES:
            a = tokens[i + 1]
            if not a.space and i + 2 < n and tokens[i + 2].kind == "word":
                joined = t.text + a.text + tokens[i + 2].text
                if is_known(joined):
                    out.append(RawToken(joined, tokens[i + 2].space, "word"))
                    i += 3
                    continue
            joined = t.text + a.text
            if is_known(joined):
                out.append(RawToken(joined, a.space, "word"))
                i += 2
                continue
        if (lang == "de" and t.kind == "punct" and t.text in APOSTROPHES and out
                and out[-1].kind == "word" and not out[-1].space
                and i + 1 < n and tokens[i + 1].text.lower() == "s"):
            s_tok = tokens[i + 1]
            out.append(RawToken(t.text + s_tok.text, s_tok.space, "word"))
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def _starts_sentence(tok: RawToken) -> bool:
    first = tok.text[:1]
    return first.isupper() or first in OPENERS


def sentence_spans(tokens: List[RawToken]) -> List[Tuple[int, int]]:
    """Return (start, end_exclusive) index spans, one per sentence."""
    spans: List[Tuple[int, int]] = []
    n = len(tokens)
    start = 0
    i = 0
    while i < n:
        if tokens[i].text in SENT_END:
            if tokens[i].text == "." and i > 0 and tokens[i - 1].text in ABBREVIATIONS:
                i += 1
                continue
            j = i + 1
            while j < n and tokens[j].text in CLOSERS:
                j += 1
            if j >= n or _starts_sentence(tokens[j]):
                spans.append((start, j))
                start = j
            i = j
            continue
        i += 1
    if start < n:
        spans.append((start, n))
    return spans
