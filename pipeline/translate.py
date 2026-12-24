"""English translations lined up with the text, sentence by sentence (stanza by stanza in verse).

  python -m pipeline.translate data/texts/esope-fables.json --backend local   # model on this machine
  python -m pipeline.translate data/texts/esope-fables.json --dry-run         # count requests only

Each paragraph is cut into the same units the sense pass uses (sentences in prose, whole stanzas
in verse). The model translates a run of units at once, so it sees the context, and must return
exactly one translation per unit. Results go to data/translations/<id>.json:

  {"id", "model", "chapters": [{"paragraphs": [{"h": hash, "u": [[start, end, "English"], ...]}]}]}

start/end are token indexes in the paragraph (end exclusive). "h" is a hash of the paragraph's
words: when a text is reprocessed and a paragraph changes, its old translation no longer matches
and is dropped (tools/build_site.py and the reader check it). Answers are cached in
data/cache/translations.jsonl, so re-running costs nothing.

Lines corrected by hand live in data/translation_fixes.json and are put back after every run;
--fixes-only applies them to the stored translations without asking a model.

These are machine translations meant as a crutch for learners: plain, faithful English rather
than a literary version.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import llm_senses
from .llm_senses import LANG_NAMES, LLMError, _json_payload, _unit_ranges

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "translations"
DEFAULT_CACHE = ROOT / "data" / "cache" / "translations.jsonl"
FIXES = ROOT / "data" / "translation_fixes.json"
MAX_UNITS = 8          # units per request
MAX_CHARS = 1800       # and roughly this much source text

SYSTEM = (
    "You translate French and German literature into plain, natural modern English for language "
    "learners who read the original beside your version. Stay close to the meaning and the order of "
    "ideas, keep names as they are, do not add explanations, and translate every unit separately. "
    "Spelling may be historical. You answer with JSON only."
)


def unit_text(para: List[dict], a: int, b: int) -> str:
    """The words of para[a:b] as printed, with verse line breaks as newlines."""
    out: List[str] = []
    for i in range(a, b):
        tok = para[i]
        if tok.get("p") == "BR":
            out.append("\n")
            continue
        out.append(tok["t"])
        nxt = para[i + 1] if i + 1 < b else None
        if tok.get("s") and nxt is not None and nxt.get("p") != "BR":
            out.append(" ")
    return "".join(out).strip()


def para_hash(para: List[dict]) -> str:
    """Short hash of a paragraph's words: changes when the text is reprocessed differently."""
    words = "\u0001".join(t.get("t", "") for t in para)
    return hashlib.sha1(words.encode("utf-8")).hexdigest()[:10]


def split_verse(para: List[dict], a: int, b: int, most: int = 14) -> List[Tuple[int, int]]:
    """Cut a long verse paragraph (Pan Tadeusz has some of 60 lines) where a sentence ends with a line.

    Each piece ends with its line break, so the pieces cover the paragraph and keep whole lines."""
    out, start, lines, good = [], a, 0, None
    for i in range(a, b):
        if para[i].get("p") != "BR":
            continue
        lines += 1
        if para[i - 1].get("t") in {".", "!", "?", "\u2026", ";", ":", "\u00bb", "\u201d", ")"}:
            good = i + 1
        left = sum(t.get("p") == "BR" for t in para[i + 1:b]) + 1
        if lines >= most - 4 and left >= 4 and good and (good == i + 1 or lines >= most):
            out.append((start, good))
            start, lines, good = good, sum(t.get("p") == "BR" for t in para[good:i + 1]), None
    out.append((start, b))
    return out


def units(text: Dict[str, Any]) -> List[Tuple[int, int, int, int, str]]:
    """(chapter, paragraph, start, end, source text) for every unit worth translating."""
    poem = text.get("form") == "poem"
    out = []
    for ci, ch in enumerate(text["chapters"]):
        for pi, para in enumerate(ch["paragraphs"]):
            ranges = _unit_ranges(para, poem)
            if poem and text["lang"] == "pl":  # French and German keep the units their stored English has
                ranges = [r for a, b in ranges for r in split_verse(para, a, b)]
            for a, b in ranges:
                src = unit_text(para, a, b)
                if any(ch_.isalpha() for ch_ in src):
                    out.append((ci, pi, a, b, src))
    return out


def batches(items: List[Tuple[int, int, int, int, str]]) -> List[List[Tuple[int, int, int, int, str]]]:
    """Consecutive runs of units from one chapter, small enough for one request."""
    out: List[List] = []
    cur: List = []
    size = 0
    for it in items:
        if cur and (it[0] != cur[-1][0] or len(cur) >= MAX_UNITS or size + len(it[4]) > MAX_CHARS):
            out.append(cur)
            cur, size = [], 0
        cur.append(it)
        size += len(it[4])
    if cur:
        out.append(cur)
    return out


def make_prompt(group, text: Dict[str, Any]) -> str:
    lang = LANG_NAMES.get(text["lang"], text["lang"])
    chapter = text["chapters"][group[0][0]].get("title", "")
    verse = text.get("form") == "poem"
    lines = [
        f"Work: {text['title']} by {text['author']}" + (f" ({text['year']})" if text.get("year") else ""),
        f"Part: {chapter}" if chapter else "",
        f"Translate each numbered {lang} unit into English.",
        ("Units are stanzas: keep one English line for each original line, separated by \\n."
         if verse else "Units are sentences: give one English sentence (or two short ones) for each."),
        f'Answer with JSON: {{"translations": [{len(group)} strings, in order]}}',
        "",
    ]
    for n, it in enumerate(group, 1):
        lines.append(f"{n}. {it[4]}")
    return "\n".join(l for l in lines if l is not None)


def parse(raw: str, n: int) -> Optional[List[str]]:
    try:
        data = _json_payload(raw)
    except (ValueError, json.JSONDecodeError):
        return None
    if isinstance(data, dict):
        data = data.get("translations")
    if not isinstance(data, list) or len(data) != n:
        return None
    out = []
    for x in data:
        if isinstance(x, dict):  # {"n": 1, "text": "..."} and similar
            x = next((v for v in x.values() if isinstance(v, str)), None)
        if not isinstance(x, str) or not x.strip():
            return None
        out.append(x.strip())
    return out


def cut_off(source: str, english: str) -> bool:
    """A model answering in JSON sometimes stops at a closing quotation mark inside the sentence."""
    return len(source) > 25 and len(english) < 0.5 * len(source)


def apply_fixes(tr: Dict[str, Any], fixes: List[Dict[str, Any]]) -> int:
    """Replace units by their hand-corrected English, found by paragraph hash and token range."""
    todo = {(f["h"], f["a"], f["b"]): f["en"] for f in fixes}
    n = 0
    for ch in tr["chapters"]:
        for para in ch["paragraphs"]:
            for unit in para["u"]:
                en = todo.get((para["h"], unit[0], unit[1]))
                if en is not None:
                    unit[2] = en
                    n += 1
    return n


def load_fixes(path: Path = FIXES) -> Dict[str, List[Dict[str, Any]]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def translate(text: Dict[str, Any], client, *, cache: llm_senses.Cache, label: str,
              dry_run: bool = False, existing: Optional[Dict[str, Any]] = None,
              log=print) -> Tuple[Dict[str, Any], Dict[str, int]]:
    items = units(text)
    groups = batches(items)
    stats = {"units": len(items), "requests": 0, "cached": 0, "failed": 0, "done": 0}
    result: Dict[Tuple[int, int], List] = {}
    if dry_run:
        stats["requests"] = len(groups)
        return {}, stats

    def usable(raw: str, group) -> Optional[List[str]]:
        got = parse(raw, len(group))
        return None if got is None or any(cut_off(it[4], en) for it, en in zip(group, got)) else got

    def ask(group) -> Optional[List[str]]:
        prompt = make_prompt(group, text)
        key = llm_senses.cache_key(label, SYSTEM + "\n" + prompt)
        raw = cache.get(key)
        got = usable(raw, group) if raw is not None else None
        if got is not None:
            stats["cached"] += 1
            return got
        try:
            raw = client(llm_senses.system_for(SYSTEM, text["lang"]), prompt)
        except LLMError as exc:
            log(f"  request failed: {exc}")
            return None
        stats["requests"] += 1
        got = usable(raw, group)
        if got is not None:
            cache.put(key, raw)
        return got

    for gi, group in enumerate(groups, 1):
        got = ask(group)
        if got is None and len(group) > 1:  # wrong count: one unit at a time
            got = []
            for it in group:
                one = ask([it])
                got.append(one[0] if one else None)
        for it, en in zip(group, got or [None] * len(group)):
            if en is None:
                stats["failed"] += 1
                continue
            result.setdefault((it[0], it[1]), []).append([it[2], it[3], en])
            stats["done"] += 1
        if gi % 10 == 0:
            log(f"  {gi}/{len(groups)} requests' worth done")

    chapters = []
    for ci, ch in enumerate(text["chapters"]):
        paras = []
        for pi, para in enumerate(ch["paragraphs"]):
            paras.append({"h": para_hash(para), "u": result.get((ci, pi), [])})
        chapters.append({"paragraphs": paras})
    return {"id": text["id"], "lang": "en", "model": label, "chapters": chapters}, stats


def aligned(text: Dict[str, Any], tr: Optional[Dict[str, Any]], ci: int) -> Optional[List[List]]:
    """Per-paragraph translation units for chapter ci, or None for a paragraph that changed since."""
    if not tr or ci >= len(tr.get("chapters", [])):
        return None
    paras = text["chapters"][ci]["paragraphs"]
    got = tr["chapters"][ci]["paragraphs"]
    if len(got) != len(paras):
        return None
    out = [(g["u"] if g.get("h") == para_hash(p) else None) for p, g in zip(paras, got)]
    return out if any(out) else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--backend", choices=["anthropic", "local"], default="local")
    ap.add_argument("--model")
    ap.add_argument("--local-url")
    ap.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fixes-only", action="store_true", help="only apply data/translation_fixes.json")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    fixes = load_fixes()
    if args.fixes_only:
        for path in args.files:
            tr = json.loads((args.out_dir / path.name).read_text(encoding="utf-8"))
            n = apply_fixes(tr, fixes.get(tr["id"], []))
            (args.out_dir / path.name).write_text(json.dumps(tr, ensure_ascii=False, separators=(",", ":")),
                                                  encoding="utf-8")
            print(f"{path.name}: {n} of {len(fixes.get(tr['id'], []))} corrected lines applied")
        return

    client, label = None, "dry-run"
    if not args.dry_run:
        if args.backend == "local":
            base, name = llm_senses.resolve_local(args.local_url, args.model)
            client = llm_senses.local_client(base, name, api=llm_senses.detect_api(base), max_tokens=4096,
                                             temperature=0.2, num_ctx=8192)
            label = f"local:{name}"
        else:
            client = llm_senses.anthropic_client(args.model or llm_senses.DEFAULT_MODEL)
            label = args.model or llm_senses.DEFAULT_MODEL
    cache = llm_senses.Cache(args.cache)
    for path in args.files:
        text = json.loads(path.read_text(encoding="utf-8"))
        tr, stats = translate(text, client, cache=cache, label=label, dry_run=args.dry_run)
        if args.dry_run:
            print(f"{path.name}: {stats['units']} units, {stats['requests']} requests")
            continue
        apply_fixes(tr, fixes.get(text["id"], []))
        args.out_dir.mkdir(parents=True, exist_ok=True)
        out = args.out_dir / f"{text['id']}.json"
        out.write_text(json.dumps(tr, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"{path.name}: {stats['done']}/{stats['units']} units translated, {stats['requests']} requests, "
              f"{stats['cached']} from cache, {stats['failed']} failed -> {out.name}")


if __name__ == "__main__":
    main()
