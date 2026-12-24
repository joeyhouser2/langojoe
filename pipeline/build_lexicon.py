"""Build the SQLite lexicon from a Wiktextract JSONL dump.

1. Download the language extract from https://kaikki.org (English Wiktionary
   entries for French, German or Polish words, as JSONL).
2. python -m pipeline.build_lexicon --jsonl path/to/extract.jsonl --out data/lexicon/fr.sqlite
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import lexicon


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jsonl", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    counts = lexicon.build(args.jsonl, args.out)
    print(f"Built {args.out}: {counts['entries']:,} entries, "
          f"{counts['forms']:,} forms, {counts['variants']:,} spelling variants")


if __name__ == "__main__":
    main()
