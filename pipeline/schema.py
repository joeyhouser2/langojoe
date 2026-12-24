"""Validate processed text JSON files (and catch pipeline regressions).

Usage: python -m pipeline.schema data/texts/*.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

REQUIRED_TOP = ["id", "title", "author", "lang", "era", "chapters", "lexicon"]
NON_LEXICAL = {"PUNCT", "NUM", "SYM", "BR"}


def validate(text: Dict[str, Any]) -> List[str]:
    errs: List[str] = []
    for k in REQUIRED_TOP:
        if k not in text:
            errs.append(f"missing top-level key: {k}")
    if errs:
        return errs
    if text["lang"] not in ("fr", "de", "pl"):
        errs.append(f"unsupported lang: {text['lang']}")
    if text["era"] not in ("modern", "historical"):
        errs.append(f"bad era: {text['era']}")
    if text.get("form", "prose") not in ("prose", "poem"):
        errs.append(f"bad form: {text.get('form')}")
    for ci, ch in enumerate(text["chapters"]):
        if "title" not in ch or "paragraphs" not in ch:
            errs.append(f"chapter {ci}: needs title and paragraphs")
            continue
        for pi, para in enumerate(ch["paragraphs"]):
            for ti, tok in enumerate(para):
                where = f"chapter {ci} paragraph {pi} token {ti}"
                if "t" not in tok or "p" not in tok:
                    errs.append(f"{where}: needs t and p")
                    continue
                if tok["p"] in NON_LEXICAL:
                    continue
                targets = tok["parts"] if tok.get("parts") else ([tok] if "l" in tok else [])
                if not targets:
                    errs.append(f"{where}: word without lemma ({tok['t']})")
                for part in targets:
                    key = f"{part['l']}|{part['p']}"
                    entry = text["lexicon"].get(key)
                    if entry is None:
                        errs.append(f"{where}: no lexicon entry for {key}")
                        continue
                    if "k" in part:
                        n_senses = len(entry.get("senses") or entry.get("glosses") or [])
                        if not isinstance(part["k"], int) or not 0 <= part["k"] < n_senses:
                            errs.append(f"{where}: sense index {part['k']} out of range for {key}")
                    if "kw" in part and not all(isinstance(x, str) for x in part["kw"]):
                        errs.append(f"{where}: kw must be a list of strings")
    return errs


def main(argv: List[str]) -> int:
    bad = 0
    for name in argv:
        errs = validate(json.loads(Path(name).read_text(encoding="utf-8")))
        if errs:
            bad += 1
            print(f"{name}: {len(errs)} problem(s)")
            for e in errs[:10]:
                print("  ", e)
        else:
            print(f"{name}: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
