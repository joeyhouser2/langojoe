"""Download a public domain book from Project Gutenberg as plain text.

Usage:  python -m pipeline.gutenberg 12345 --out data/raw/my-book.txt
Find book numbers in the URL of the book's page on gutenberg.org.
"""
from __future__ import annotations

import argparse
import re
import urllib.request
from pathlib import Path

_START = re.compile(r"\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", re.S | re.I)
_END = re.compile(r"\*\*\* ?END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK", re.I)


def strip_boilerplate(text: str) -> str:
    text = text.replace("\r\n", "\n")
    m = _START.search(text)
    if m:
        text = text[m.end():]
    m = _END.search(text)
    if m:
        text = text[:m.start()]
    return text.strip() + "\n"


def fetch(book_id: int) -> str:
    urls = [
        f"https://www.gutenberg.org/cache/epub/{book_id}/pg{book_id}.txt",
        f"https://www.gutenberg.org/files/{book_id}/{book_id}-0.txt",
    ]
    last = None
    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                return strip_boilerplate(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:  # try the next mirror
            last = exc
    raise SystemExit(f"Could not download book {book_id}: {last}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book_id", type=int)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    text = fetch(args.book_id)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"Saved {len(text):,} characters to {args.out}")


if __name__ == "__main__":
    main()
