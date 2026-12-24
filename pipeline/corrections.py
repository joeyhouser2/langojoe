"""Fix dictionary forms and parts of speech after tagging: by rule, then from data/corrections.json.

  python -m pipeline.corrections data/texts/*.json                     # apply to processed texts
  python -m pipeline.corrections data/texts/*.json --backend local     # and choose senses for changed words

Rules cover habits of the taggers that are always wrong for a reader. The French model files every
personal pronoun under the stressed form and every possessive under "son", so "je" led to "moi: me"
and "mon" to "his, her".

data/corrections.json holds single words reviewed one by one (see check_tags.py):

  {"<text id>": [{"h": paragraph hash, "i": token index, "t": "pesant", "l": "pesant", "p": "ADJ", "m": ""}]}

"h" and "t" must both match, so a correction never lands on another word if a text changes.
process_text applies both steps, so reprocessing a text keeps its corrections.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import llm_senses, senses
from .lexicon import UPOS_TO_WIKT, Lexicon
from .translate import para_hash

ROOT = Path(__file__).resolve().parent.parent
CORRECTIONS = ROOT / "data" / "corrections.json"

FR_PRONOUNS = {
    **{w: w for w in ("je", "me", "tu", "te", "il", "ils", "elle", "elles", "se", "soi", "moi", "toi", "lui", "leur")},
    "j'": "je", "m'": "me", "t'": "te", "s'": "se", "le": "le", "la": "la", "les": "le",
}
FR_POSSESSIVES = {form: lemma for lemma, forms in {
    "mon": "mon ma mes", "ton": "ton ta tes", "son": "son sa ses", "notre": "notre nos",
    "votre": "votre vos", "leur": "leur leurs"}.items() for form in forms.split()}
FR_WRONG_LEMMAS = {"moi", "toi", "soi", "lui", "le", "il", "ils", "elle", "son", "leur"}
DE_PRONOUNS = {"mich": "ich", "mir": "ich", "dich": "du", "dir": "du", "uns": "wir", "euch": "ihr",
               "ihn": "er", "ihm": "er"}
# The tagger often calls du, dich and dir "1st person". These forms leave no doubt, so they are set outright.
SURE_FEATS = {
    "de": {"ich": {"Person": "1", "Case": "Nom"}, "mich": {"Person": "1", "Case": "Acc"}, "mir": {"Person": "1", "Case": "Dat"},
           "du": {"Person": "2", "Case": "Nom"}, "dich": {"Person": "2", "Case": "Acc"}, "dir": {"Person": "2", "Case": "Dat"}},
    "fr": {**{f: {"Person": "1"} for f in ("je", "j'", "me", "m'", "moi")},
           **{f: {"Person": "2"} for f in ("tu", "te", "t'", "toi")}},
}
DE_ALL = {"all", "alle", "alles", "aller", "allen", "allem"}


def tokens(text: Dict[str, Any]) -> Iterator[Tuple[List[dict], int, dict]]:
    for ch in text["chapters"]:
        for para in ch["paragraphs"]:
            for i, tok in enumerate(para):
                if "l" in tok and not tok.get("parts"):
                    yield para, i, tok


def has_entry(lex: Lexicon, lemma: str, upos: str) -> bool:
    return any(r["pos"] in UPOS_TO_WIKT.get(upos, []) for r in
               lex.con.execute("SELECT pos FROM entries WHERE word = ?", (lemma,)))


def rule_lemma(tok: dict, lang: str, lex: Optional[Lexicon]) -> str:
    form = (tok.get("n") or tok["t"]).lower().replace("\u2019", "'")
    pos, lemma = tok["p"], tok["l"]
    if lang == "fr":
        if pos == "PRON" and lemma in FR_WRONG_LEMMAS:
            return FR_PRONOUNS.get(form, lemma)
        if pos == "DET" and lemma == "son":
            return FR_POSSESSIVES.get(form, lemma)
    elif lang == "de":
        if pos == "PRON" and form in DE_PRONOUNS:
            return DE_PRONOUNS[form]
        if pos in ("DET", "PRON") and form in DE_ALL and lemma in DE_ALL:
            return "all"
        # der erste: the entry is "erste" (first); "erst" is the adverb "only just"
        if pos == "ADJ" and lex and not has_entry(lex, lemma, "ADJ") and has_entry(lex, lemma.lower() + "e", "ADJ"):
            return lemma.lower() + "e"
    return lemma


def fix_feats(tok: dict, lang: str) -> bool:
    """Set the person (and case) of pronouns whose form allows only one; True when that changed something."""
    form = (tok.get("n") or tok["t"]).lower().replace("\u2019", "'")
    sure = SURE_FEATS.get(lang, {}).get(form)
    if not sure or tok["p"] != "PRON" or not tok.get("m"):
        return False
    feats = dict(f.split("=", 1) for f in tok["m"].split("|"))
    feats.update(sure)
    new = "|".join(f"{k}={v}" for k, v in sorted(feats.items(), key=lambda f: f[0].lower()))
    if new == tok["m"]:
        return False
    tok["m"] = new
    return True


def apply(text: Dict[str, Any], lex: Optional[Lexicon] = None,
          corrections: Optional[Dict[str, List[dict]]] = None) -> List[dict]:
    """Change the tokens in place; returns the ones that changed. Lexicon entries are up to the caller."""
    changed = []
    wanted: Dict[Tuple[str, int], dict] = {(c["h"], c["i"]): c for c in (corrections or {}).get(text["id"], [])}
    hashes: Dict[int, str] = {}
    for para, i, tok in tokens(text):
        before = (tok["l"], tok["p"])
        tok["l"] = rule_lemma(tok, text["lang"], lex)
        fix = wanted.get((hashes.setdefault(id(para), para_hash(para)), i)) if wanted else None
        if fix and fix["t"] == tok["t"]:
            tok["l"], tok["p"] = fix["l"], fix["p"]
            if fix.get("m"):
                tok["m"] = fix["m"]
            elif before[1] != fix["p"]:
                tok.pop("m", None)
        fix_feats(tok, text["lang"])
        if (tok["l"], tok["p"]) != before:
            changed.append(tok)
    return changed


def load(path: Path = CORRECTIONS) -> Dict[str, List[dict]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def lexicon_entry(lex: Optional[Lexicon], lemma: str, pos: str) -> Dict[str, Any]:
    found = (lex.entry(lemma, pos) if lex else None) or {}
    entry = {"lemma": lemma, "pos": pos, "glosses": found.get("glosses", []), "senses": found.get("senses", [])}
    if found.get("etymology"):
        entry["etymology"] = found["etymology"]
    return entry


def update_text(text: Dict[str, Any], lex: Lexicon, corrections: Dict[str, List[dict]], settings=None,
                cache: Optional[llm_senses.Cache] = None) -> Tuple[int, Dict[str, int]]:
    """Correct a processed text. Senses already chosen stay; changed words get theirs chosen anew."""
    changed = apply(text, lex, corrections)
    for tok in changed:
        for key in ("k", "kw", "c"):
            tok.pop(key, None)
        text["lexicon"].setdefault(f"{tok['l']}|{tok['p']}", lexicon_entry(lex, tok["l"], tok["p"]))
    used = {f"{p['l']}|{p['p']}" for ch in text["chapters"] for para in ch["paragraphs"]
            for t in para for p in (t.get("parts") or [t]) if "l" in p}
    text["lexicon"] = {k: v for k, v in sorted(text["lexicon"].items()) if k in used}
    ids = {id(t) for t in changed}
    ruled = copy.deepcopy(text)
    senses.annotate(ruled)
    for (_, _, tok), (_, _, new) in zip(tokens(text), tokens(ruled)):
        if id(tok) in ids and "k" in new:
            tok.update({k: new[k] for k in ("k", "kw") if k in new})
    stats: Dict[str, int] = {}
    if settings and changed:
        stats = llm_senses.annotate_with_llm(
            text, settings.client, cache=cache, model=settings.label, max_items=settings.max_items,
            allow_gloss=settings.allow_gloss, as_object=settings.as_object,
            protect_rules=settings.protect_rules, votes=settings.votes, only=ids)
    return len(changed), stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--backend", choices=["local"], help="let the local model choose senses for changed words")
    ap.add_argument("--model")
    args = ap.parse_args()
    settings = cache = None
    if args.backend:
        settings = llm_senses.make_settings("local", args.model)
        cache = llm_senses.Cache(ROOT / "data" / "cache" / "senses.jsonl")
    corrections = load()
    for path in args.files:
        text = json.loads(path.read_text(encoding="utf-8"))
        lex = Lexicon(ROOT / "data" / "lexicon" / f"{text['lang']}.sqlite")
        n, stats = update_text(text, lex, corrections, settings, cache)
        lex.close()
        path.write_text(json.dumps(text, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        extra = f", senses chosen for {stats['applied']} ({stats['failed']} requests failed)" if stats else ""
        print(f"{path.name}: {n} words corrected{extra}", flush=True)


if __name__ == "__main__":
    main()
