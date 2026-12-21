"""Measure how well a language model chooses word senses, before you trust it on a text.

  python -m pipeline.llm_eval --backend local                 # the model on this machine
  python -m pipeline.llm_eval --backend local --model qwen2.5:7b
  python -m pipeline.llm_eval --backend anthropic

Runs 17 hand-written ambiguous words (French and German, prose and verse) through exactly the
prompts, voting and parsing that processing uses. It reports two numbers, because a model may
decline to decide (votes disagree):
  precision  of the words it decided, how many were right (this is what readers experience)
  coverage   how many of the 17 it decided at all
Small sample, so treat the verdict as a rough guide, not a benchmark.
"""
from __future__ import annotations

import argparse
from typing import Any, Callable, Dict, List

from . import llm_senses
from .tokens import tokenize

# (lang, text, target as printed, lemma, part of speech, senses, index of the right sense, form)
GOLD = [
    ("fr", "Il n'avait pas d'autre fin que de plaire.", "fin", "fin", "NOUN", ["end", "aim, purpose"], 1, "prose"),
    ("fr", "Le film touche à sa fin.", "fin", "fin", "NOUN", ["end", "aim, purpose"], 0, "prose"),
    ("fr", "Elle marchait dans l'ombre des arbres.", "ombre", "ombre", "NOUN", ["shade, shadow", "ghost, spirit"], 0, "prose"),
    ("fr", "On disait que l'ombre du mort revenait chaque nuit.", "ombre", "ombre", "NOUN", ["shade, shadow", "ghost, spirit"], 1, "prose"),
    ("fr", "Il a du cœur et ne recule jamais.", "cœur", "cœur", "NOUN", ["heart", "courage, spirit"], 1, "prose"),
    ("fr", "Son cœur battait très fort.", "cœur", "cœur", "NOUN", ["heart", "courage, spirit"], 0, "prose"),
    ("fr", "L'oiseau vole au-dessus du lac.", "vole", "voler", "VERB", ["to fly", "to steal"], 0, "prose"),
    ("fr", "On lui a volé son portefeuille.", "volé", "voler", "VERB", ["to fly", "to steal"], 1, "prose"),
    ("fr", "Le poète loue la beauté de la nuit.", "loue", "louer", "VERB", ["to rent", "to praise"], 1, "prose"),
    ("de", "Das Schloss an der Tür war kaputt.", "Schloss", "Schloss", "NOUN", ["castle, palace", "lock"], 1, "prose"),
    ("de", "Das Schloss liegt hoch auf dem Berg.", "Schloss", "Schloss", "NOUN", ["castle, palace", "lock"], 0, "prose"),
    ("de", "Er setzte sich auf die Bank im Park.", "Bank", "Bank", "NOUN", ["bench", "bank (financial)"], 0, "prose"),
    ("de", "Sie holte Geld von der Bank.", "Bank", "Bank", "NOUN", ["bench", "bank (financial)"], 1, "prose"),
    ("de", "Der Zahnarzt untersuchte seinen Kiefer.", "Kiefer", "Kiefer", "NOUN", ["jaw", "pine tree"], 0, "prose"),
    ("de", "Im Wald standen alte Kiefern.", "Kiefern", "Kiefer", "NOUN", ["jaw", "pine tree"], 1, "prose"),
    ("fr", "Le soir descend sur la rivière,\nEt l'ombre endort les vieux moulins;", "ombre", "ombre", "NOUN",
     ["shade, shadow", "ghost, spirit"], 0, "poem"),
    ("de", "Der Abend sinkt, der Wald wird still,\nUnd meiner Seele wird es licht.", "licht", "licht", "ADJ",
     ["bright, light", "sparse, thin"], 0, "poem"),
]


def _tokens(text: str, lang: str, target: str, lemma: str, pos: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for li, line in enumerate(text.split("\n")):
        if li:
            out.append({"t": "\n", "p": "BR"})
        for t in tokenize(line, lang):
            d: Dict[str, Any] = {"t": t.text, "s": t.space, "p": "PUNCT" if t.kind == "punct" else "X"}
            if t.kind in ("word", "elision") and t.text.lower() == target.lower():
                d.update({"l": lemma, "p": pos})
            out.append(d)
    return out


def build_texts(lang: str) -> Dict[str, Dict[str, Any]]:
    """One synthetic text per form (prose, poem) holding every gold item of this language."""
    texts: Dict[str, Dict[str, Any]] = {}
    for item_id, (l, text, target, lemma, pos, senses, answer, form) in enumerate(GOLD):
        if l != lang:
            continue
        t = texts.setdefault(form, {
            "id": f"eval-{lang}-{form}", "title": "Evaluation", "author": "LangoJoe", "lang": lang,
            "era": "modern", "form": form, "chapters": [{"title": "e", "paragraphs": []}], "lexicon": {}})
        toks = _tokens(text, lang, target, lemma, pos)
        for tok in toks:
            if tok.get("l") == lemma:
                tok["_gold"] = item_id
        t["chapters"][0]["paragraphs"].append(toks)
        t["lexicon"][f"{lemma}|{pos}"] = {"lemma": lemma, "pos": pos, "senses": [{"g": g, "tags": []} for g in senses]}
    return texts


def evaluate(settings: llm_senses.Settings, log: Callable[[str], None] = print) -> Dict[str, Any]:
    results: Dict[int, Any] = {}
    stats = {"failed": 0}
    for lang in ("fr", "de"):
        for text in build_texts(lang).values():
            s = llm_senses.annotate_with_llm(
                text, settings.client, model=settings.label, max_items=settings.max_items,
                allow_gloss=settings.allow_gloss, as_object=settings.as_object,
                protect_rules=settings.protect_rules, votes=settings.votes, log=log)
            stats["failed"] += s["failed"]
            for para in text["chapters"][0]["paragraphs"]:
                for tok in para:
                    if "_gold" in tok:
                        results[tok["_gold"]] = tok.get("k")
    wrong, abstained, correct = [], 0, 0
    for i, (lang, text, target, lemma, pos, senses, answer, form) in enumerate(GOLD):
        got = results.get(i)
        if got is None:
            abstained += 1
        elif got == answer:
            correct += 1
        else:
            wrong.append({"text": text.replace("\n", " / "), "word": target,
                          "expected": senses[answer], "got": senses[got]})
    total = len(GOLD)
    decided = total - abstained
    return {"total": total, "correct": correct, "decided": decided, "unanswered": abstained,
            "accuracy": correct / total, "coverage": decided / total,
            "precision": correct / decided if decided else 0.0,
            "wrong": wrong, "failed_requests": stats["failed"]}


def verdict(precision: float, coverage: float = 1.0) -> str:
    if precision >= 0.9 and coverage >= 0.7:
        return "good: fine to use, but still skim the first chapter"
    if precision >= 0.9 and coverage >= 0.4:
        return "cautious: right when it answers, but it leaves many words undecided"
    if precision >= 0.8 and coverage >= 0.5:
        return "usable: expect some wrong senses, review the output"
    return "weak: stick to the rules, try another model, or a larger one"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    llm_senses.add_cli_args(ap)
    args = ap.parse_args()
    try:
        settings = llm_senses.settings_from_args(args)
    except llm_senses.LLMError as exc:
        raise SystemExit(str(exc))
    print(f"Testing {settings.label} on {len(GOLD)} ambiguous words ...")
    r = evaluate(settings)
    for w in r["wrong"]:
        print(f"  wrong: {w['word']!r} in \"{w['text']}\"\n         expected {w['expected']!r}, got {w['got']!r}")
    print(f"\n{r['correct']}/{r['total']} correct ({r['accuracy']:.0%}). Decided {r['decided']} "
          f"({r['coverage']:.0%} coverage), precision {r['precision']:.0%}; "
          f"{r['failed_requests']} failed requests")
    print("Verdict:", verdict(r["precision"], r["coverage"]))


if __name__ == "__main__":
    main()
