"""Second opinion on every word's dictionary form and part of speech.

  python -m pipeline.check_tags data/texts/hey-fabeln.json --dry-run          # counts only
  python -m pipeline.check_tags data/texts/hey-fabeln.json --backend local    # ask a model

The tagger sometimes picks a word the dictionary knows is impossible ("seyait" as a form of être;
it is seoir) or the wrong one of two possible readings ("un pesant fardeau" with pesant as a noun).
For every content word this looks up all readings of the printed form in the lexicon and asks the
model which one fits, without telling it what the tagger said. The model can only pick one of the
dictionary's readings or "none", and every vote (with the options rotated) must agree.

Nothing is changed here. Disagreements go to data/work/tag-review/<id>.json to be read by a person;
accepted ones are added to data/corrections.json, which pipeline/corrections.py applies.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import llm_senses
from .lexicon import WIKT_TO_UPOS, Lexicon, tags_to_feats
from .llm_senses import LANG_NAMES, LLMError, _json_payload, _unit_ranges
from .translate import para_hash, unit_text

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "work" / "tag-review"
DEFAULT_CACHE = ROOT / "data" / "cache" / "tag-checks.jsonl"
OPEN = {"NOUN", "PROPN", "VERB", "AUX", "ADJ", "ADV", "INTJ"}
CONTENT = {"NOUN", "VERB", "ADJ"}
INFLECTED = {"singular", "plural", "nominative", "genitive", "dative", "accusative", "instrumental", "locative", "form-of"}
LIGHT_VERBS = {"être", "avoir", "sein", "haben", "werden", "być", "mieć"}
SKIP_TAGS = {"auxiliary", "table-tags", "inflection-template", "class", "romanization", "misspelling"}
MAX_WORDS = 10         # questions per request
VOTES = 2

SYSTEM = (
    "You are an expert in French and German grammar, including the language of 1500 to 1900. For each "
    "numbered word you decide which dictionary reading it has in its sentence. You answer with JSON only."
)

Reading = Tuple[str, str]  # (lemma, UPOS)


def word_class(upos: str) -> str:
    return {"AUX": "VERB", "PROPN": "NOUN"}.get(upos, upos)


def surfaces(tok: dict, lang: str, starts: bool) -> List[str]:
    """Spellings to look up. German capitals tell nouns from the rest, except at a line start."""
    form = tok.get("n") or tok["t"]
    if lang in ("fr", "pl") or (starts and form[:1].isupper()):
        return list(dict.fromkeys([form, form.lower()]))
    return [form]


def readings(lex: Lexicon, forms: List[str]) -> Dict[Reading, List[str]]:
    """Every (lemma, UPOS) the dictionary allows for a form, with the feature sets of each."""
    out: Dict[Reading, List[str]] = {}
    for w in forms:
        for r in lex.con.execute("SELECT lemma, pos, tags FROM forms WHERE form = ?", (w,)):
            tags = set(json.loads(r["tags"] or "[]"))
            if r["pos"] == "noun" and r["lemma"].lower() != w.lower() and not tags & INFLECTED:
                continue  # Herr under Lady, Kätzchen under Katze: related words, not forms
            upos = WIKT_TO_UPOS.get(r["pos"])
            if not upos or tags & SKIP_TAGS or not lex.has_headword(r["lemma"]):
                continue
            feats = out.setdefault((r["lemma"], upos), [])
            f = tags_to_feats(tags)
            if f and f not in feats:
                feats.append(f)
        for r in lex.con.execute("SELECT pos FROM entries WHERE word = ?", (w,)):
            upos = WIKT_TO_UPOS.get(r["pos"])
            if upos:
                out.setdefault((w, upos), [])
    return out


def same_reading(tok: dict, lemma: str, upos: str) -> bool:
    """Differences that would not mislead a reader count as the same reading."""
    a, b = word_class(tok["p"]), word_class(upos)
    if tok["l"].lower() != lemma.lower():
        if a == b == "NOUN" and tok["l"] == (tok.get("n") or tok["t"]):
            return True  # Töpfchen has its own entry; Topf is only where it comes from
        # aimé as an adjective or as a form of aimer: the reader learns the same thing
        return ("VerbForm=Part" in tok.get("m", "") and b == "ADJ") or \
               (a == "ADJ" and b == "VERB" and tok["l"].lower() == tok["t"].lower())
    if a == b or {a, b} <= {"ADJ", "ADV"} or {a, b} <= {"ADJ", "DET", "PRON", "NUM"}:
        return True
    if b == "ADJ" and a == "NOUN" and tok["t"][:1].isupper():
        return True  # der Alte: a noun made from alt
    return a not in CONTENT and b not in CONTENT  # ne, nicht, où: the label differs, the word does not


def questions(text: Dict[str, Any], lex: Lexicon) -> List[dict]:
    """Words whose reading needs checking, with the alternatives. `sure`: the tag is impossible."""
    out = []
    poem, lang = text.get("form") == "poem", text["lang"]
    for ci, ch in enumerate(text["chapters"]):
        for pi, para in enumerate(ch["paragraphs"]):
            for a, b in _unit_ranges(para, poem):
                for i in range(a, b):
                    tok = para[i]
                    if "l" not in tok or tok.get("parts") or not any(c.isalpha() for c in tok["t"]):
                        continue
                    if "-" in tok["t"] and tok["p"] in ("VERB", "AUX"):
                        continue  # dit-il: process_text resolves these
                    if tok["t"][-1] in "'\u2019":
                        continue  # j', l', s': elisions are handled by rule
                    starts = i == a or not para[i - 1].get("l")
                    found = readings(lex, surfaces(tok, lang, starts))
                    agree = [r for r in found if same_reading(tok, *r)]
                    other = [r for r in found if r not in agree]
                    lower_noun = lang == "de" and tok["p"] in ("NOUN", "PROPN") and tok["t"][:1].islower()
                    if not other and not lower_noun:
                        continue
                    if not found or (agree and not lower_noun and (
                            tok["p"] not in ("NOUN", "PROPN", "VERB", "ADJ", "INTJ", "X")
                            or tok["l"] in LIGHT_VERBS)):
                        continue  # a possible reading of a function word, adverb or auxiliary: trust the tagger
                    if not agree and tok["p"] == "PRON" and all(u in ("PRON", "DET") for _, u in other):
                        continue  # pronoun lemmas are fixed by rule in process_text
                    out.append({"c": ci, "p": pi, "i": i, "a": a, "b": b, "t": tok["t"], "l": tok["l"],
                                "pos": tok["p"], "m": tok.get("m", ""), "sure": not agree or lower_noun,
                                "options": [list(r) for r in found]})
    return out


def dictionary_feats(found: List[str], imperative: bool = False) -> str:
    """What every full analysis of a form agrees on: person stays out when it could be ich or er."""
    sets = [set(f.split("|")) for f in found]
    if imperative and any("Mood=Imp" in s for s in sets):
        return "|".join(sorted(next(s for s in sets if "Mood=Imp" in s)))
    if not sets:
        return ""
    most = max(len(s) for s in sets)
    return "|".join(sorted(set.intersection(*[s for s in sets if len(s) == most])))


def question_groups(qs: List[dict]) -> List[List[dict]]:
    """Runs of questions from one paragraph, at most MAX_WORDS and not too far apart."""
    out: List[List[dict]] = []
    for q in qs:
        last = out[-1] if out else None
        if last and (last[0]["c"], last[0]["p"]) == (q["c"], q["p"]) and len(last) < MAX_WORDS and q["i"] - last[0]["i"] < 160:
            last.append(q)
        else:
            out.append([q])
    # short paragraphs share a request
    merged: List[List[dict]] = []
    for g in out:
        if merged and len(merged[-1]) + len(g) <= MAX_WORDS and merged[-1][0]["c"] == g[0]["c"]:
            merged[-1].extend(g)
        else:
            merged.append(list(g))
    return merged


def make_prompt(group: List[dict], text: Dict[str, Any], lex: Lexicon, vote: int) -> Tuple[str, List[List[int]]]:
    lines = [f"Language: {LANG_NAMES.get(text['lang'], text['lang'])}. Work: {text['title']} by {text['author']}"
             + (f" ({text['year']})" if text.get("year") else "") + ".", ""]
    orders = []
    n = 0
    seen = None
    for q in group:
        n += 1
        para = text["chapters"][q["c"]]["paragraphs"][q["p"]]
        if seen != (q["c"], q["p"]):
            seen = (q["c"], q["p"])
            mine = [x for x in group if (x["c"], x["p"]) == seen]
            marks = {x["i"]: n + k for k, x in enumerate(mine)}
            lo, hi = max(0, mine[0]["i"] - 30), min(len(para), mine[-1]["i"] + 25)
            shown = [dict(t, t=f"{t['t']}[{marks[i]}]") if i in marks else t for i, t in enumerate(para)]
            lines += ["Text: " + unit_text(shown, lo, hi).replace("\n", " / "), ""]
        opts = q["options"]
        r = vote * max(1, len(opts) // 2) % len(opts)
        order = list(range(len(opts)))[r:] + list(range(len(opts)))[:r]
        orders.append(order)
        lines.append(f'[{n}] "{q["t"]}"')
        for k, o in enumerate(order):
            lemma, upos = opts[o]
            glosses = (lex.entry(lemma, upos) or {}).get("glosses", [])
            lines.append(f"    {k}: {llm_senses.POS_WORDS.get(upos, upos.lower())}, from \"{lemma}\"" +
                         (f": {glosses[0][:70]}" if glosses else ""))
        lines.append("")
    lines += ["For each numbered word, give the reading it has in this text: the right dictionary word and part of speech.",
              "Use -1 if none of them is right.",
              f'Answer with JSON only: {{"answers": [{{"n": 1, "r": 0}}, ...]}} with {len(group)} entries.']
    return "\n".join(lines), orders


def parse(raw: str, orders: List[List[int]]) -> Dict[int, int]:
    """Question index -> option index (rotation undone), -1 for none of them."""
    data = _json_payload(raw)
    rows = data.get("answers") if isinstance(data, dict) else data
    out = {}
    for row in rows if isinstance(rows, list) else []:
        n, r = (row.get("n"), row.get("r")) if isinstance(row, dict) else (None, None)
        if isinstance(n, int) and isinstance(r, int) and 1 <= n <= len(orders) and -1 <= r < len(orders[n - 1]):
            out[n - 1] = r if r == -1 else orders[n - 1][r]
    return out


def check(text: Dict[str, Any], lex: Lexicon, client, *, cache: llm_senses.Cache, label: str,
          log=print) -> Tuple[List[dict], Dict[str, int]]:
    """Ask once about every question, and a second time (options rotated) where the answer differs from the tag."""
    qs = questions(text, lex)
    stats = {"words": len(qs), "requests": 0, "failed": 0, "confirmed": 0, "unsure": 0}

    def ask(group: List[dict], vote: int) -> Dict[int, int]:
        prompt, orders = make_prompt(group, text, lex, vote)
        key = llm_senses.cache_key(label, SYSTEM + "\n" + prompt)
        raw = cache.get(key)
        try:
            if raw is None:
                raw = client(llm_senses.system_for(SYSTEM, text["lang"]), prompt)
                stats["requests"] += 1
                parse(raw, orders)
                cache.put(key, raw)
            return parse(raw, orders)
        except (LLMError, ValueError, AttributeError) as exc:
            stats["failed"] += 1
            log(f"  request failed: {exc}")
            return {}

    def differs(q: dict, r: int) -> bool:
        return r == -1 or q["sure"] or not same_reading({**q, "p": q["pos"]}, *q["options"][r])

    doubtful = []
    for group in question_groups(qs):
        got = ask(group, 0)
        for k, q in enumerate(group):
            if k not in got:
                stats["unsure"] += 1
            elif differs(q, got[k]):
                doubtful.append({**q, "first": got[k]})
            else:
                stats["confirmed"] += 1
    review = []
    for group in question_groups(doubtful):
        got = ask(group, 1)
        for k, q in enumerate(group):
            if got.get(k) != q["first"]:
                stats["unsure"] += 1
                continue
            para = text["chapters"][q["c"]]["paragraphs"][q["p"]]
            r = q["first"]
            lemma, upos = q["options"][r] if r >= 0 else (None, None)
            review.append({"h": para_hash(para), "i": q["i"], "t": q["t"], "was": f"{q['l']}|{q['pos']}",
                           "l": lemma, "p": upos, "m": q["m"], "sure": q["sure"], "chapter": q["c"],
                           "near": unit_text(para, max(0, q["i"] - 8), min(len(para), q["i"] + 7)).replace("\n", " / ")})
    return review, stats


def accept(text: Dict[str, Any], lex: Lexicon, review: List[dict], corrections: Dict[str, List[dict]]) -> int:
    """Add reviewed suggestions to the corrections, with word forms taken from the dictionary."""
    have = {(c["h"], c["i"]): c for c in corrections.get(text["id"], [])}
    n = 0
    for r in review:
        if r.get("ok") is False or not r["l"]:
            continue
        lemma, upos = r["l"], r["p"]
        old_pos = r["was"].rsplit("|", 1)[1]
        feats = r["m"] if old_pos == upos and upos != "VERB" else ""
        if upos in ("VERB", "AUX"):
            forms = [r["t"], r["t"].lower()]
            feats = dictionary_feats(readings(lex, forms).get((lemma, upos), []), old_pos in ("INTJ", "X")) or feats
        have[(r["h"], r["i"])] = {"h": r["h"], "i": r["i"], "t": r["t"], "was": r["was"], "l": lemma, "p": upos, "m": feats}
        n += 1
    if have:
        corrections[text["id"]] = sorted(have.values(), key=lambda c: (c["h"], c["i"]))
    return n


def write_corrections(corrections: Dict[str, List[dict]], path: Path) -> None:
    """One correction per line, so changes read well in git."""
    dump = lambda o: json.dumps(o, ensure_ascii=False)
    blocks = [f"{dump(k)}: [\n" + ",\n".join("  " + dump(c) for c in v) + "\n]" for k, v in sorted(corrections.items())]
    path.write_text("{\n" + ",\n".join(blocks) + "\n}\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--model")
    ap.add_argument("--dry-run", action="store_true", help="count the words that need a check")
    ap.add_argument("--accept", action="store_true", help="add the reviewed suggestions to data/corrections.json")
    ap.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    client, label = None, ""
    if not args.dry_run and not args.accept:
        base, name = llm_senses.resolve_local(None, args.model)
        client = llm_senses.local_client(base, name, api=llm_senses.detect_api(base))
        label = f"local:{name}"
    cache = llm_senses.Cache(args.cache)
    for path in args.files:
        text = json.loads(path.read_text(encoding="utf-8"))
        lex = Lexicon(ROOT / "data" / "lexicon" / f"{text['lang']}.sqlite")
        if args.accept:
            from . import corrections as C
            all_fixes = C.load()
            review = json.loads((OUT_DIR / f"{text['id']}.json").read_text(encoding="utf-8"))
            n = accept(text, lex, review, all_fixes)
            write_corrections(all_fixes, C.CORRECTIONS)
            print(f"{path.name}: {n} of {len(review)} accepted")
            continue
        if args.dry_run:
            qs = questions(text, lex)
            print(f"{path.name}: {len(qs)} words to check, {sum(q['sure'] for q in qs)} with a tag the "
                  f"dictionary rules out, {len(question_groups(qs))} requests")
            continue
        review, stats = check(text, lex, client, cache=cache, label=label)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / f"{text['id']}.json").write_text(json.dumps(review, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{path.name}: {stats}, {len(review)} to review", flush=True)


if __name__ == "__main__":
    main()
