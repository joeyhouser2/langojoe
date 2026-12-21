"""Add sentence-aware senses to texts that are already processed.

  python -m pipeline.enrich_senses data/texts/my-poem.json                  # rules only, free
  python -m pipeline.enrich_senses data/texts/my-poem.json --llm --dry-run  # how big would the LLM pass be?
  python -m pipeline.enrich_senses data/texts/my-poem.json --llm            # needs ANTHROPIC_API_KEY
  python -m pipeline.enrich_senses data/texts/my-poem.json --llm --backend local   # model on this machine

With the default backend the text of the work is sent to Anthropic's API; with --backend local
nothing leaves your computer. Answers are cached in data/cache/senses.jsonl, so re-running costs
nothing. Check a local model first with: python -m pipeline.llm_eval --backend local
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import llm_senses, senses

DEFAULT_CACHE = Path(__file__).resolve().parent.parent / "data" / "cache" / "senses.jsonl"


def enrich(path: Path, *, settings, cache_path: Path, dry_run: bool, include_pos) -> None:
    text = json.loads(path.read_text(encoding="utf-8"))
    n = senses.annotate(text)
    print(f"{path.name}: rules chose a sense for {n} words")
    note = "senses:rules"
    extra = None
    if settings is not None:
        stats = llm_senses.annotate_with_llm(
            text, None if dry_run else settings.client, cache=llm_senses.Cache(cache_path),
            model=settings.label, include_pos=include_pos, max_items=settings.max_items,
            dry_run=dry_run, allow_gloss=settings.allow_gloss, as_object=settings.as_object,
            protect_rules=settings.protect_rules, votes=settings.votes)
        if dry_run:
            print(f"  dry run: {stats['items']} words, {stats['requests']} requests, "
                  f"about {stats['chars']:,} characters of prompt")
            return
        print(f"  LLM ({settings.label}): {stats['applied']} words decided, {stats['abstained']} undecided, {stats['kept_rules']} left to the rules, "
              f"{stats['calls']} requests, {stats['cached']} from cache, {stats['failed']} failed")
        note, extra = "senses:rules+llm", f"llm:{settings.label}"
    base = [p for p in text.get("annotation", "").split(", ")
            if p and not p.startswith(("senses:", "llm:"))]
    text["annotation"] = ", ".join(base + [note] + ([extra] if extra else []))
    path.write_text(json.dumps(text, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--llm", action="store_true", help="also ask a language model to choose senses")
    ap.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    ap.add_argument("--pos", default=",".join(llm_senses.DEFAULT_POS), help="parts of speech to send")
    ap.add_argument("--dry-run", action="store_true", help="count requests, call nothing")
    llm_senses.add_cli_args(ap)
    args = ap.parse_args()
    pos = tuple(p.strip().upper() for p in args.pos.split(",") if p.strip())
    settings = None
    if args.llm:
        if args.dry_run and args.backend == "anthropic":
            # a dry run calls nothing, so it must not demand a key
            os.environ.setdefault("ANTHROPIC_API_KEY", "dry-run-placeholder")
        try:
            settings = llm_senses.settings_from_args(args)
        except llm_senses.LLMError as exc:
            raise SystemExit(str(exc))
        if args.dry_run:  # no network needed to count requests
            settings.client = None  # type: ignore[assignment]
    for f in args.files:
        enrich(f, settings=settings, cache_path=args.cache, dry_run=args.dry_run, include_pos=pos)


if __name__ == "__main__":
    main()
