"""Sentence-aware choice of dictionary sense, using the tagger's output.

A dictionary entry often lists several senses. This module picks the one that fits
the word's surroundings, using only signals that are reliable and explainable:

  gender      masculine "livre" is a book, feminine "livre" is a pound
  reflexive   "s'ouvrir" is not "ouvrir"; a reflexive pronoun in the clause selects it
  case        German prepositions: "in" + dative = inside, "in" + accusative = into
  register    archaic senses are demoted in modern prose (never promoted in verse)

A signal counts only when the senses actually differ on it, so it can never be
credited for a choice it did not make. Each token that gets a decision stores:
  k   index of the chosen sense in its dictionary entry
  kw  short reasons ("feminine", "reflexive", "dative", "context")
Anything these rules cannot decide is left alone for the optional LLM pass
(llm_senses.py) or the reader's default order.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

NON_LEXICAL = {"PUNCT", "NUM", "SYM", "BR"}
CLAUSE_BREAKS = {",", ";", ":", ".", "!", "?", "\u2026", "(", ")"}
GENDER_OF = {"Masc": "masculine", "Fem": "feminine", "Neut": "neuter"}
GENDER_TAGS = set(GENDER_OF.values())
REFLEXIVE_TAGS = {"reflexive", "pronominal"}
REFLEXIVE_LEMMAS = {"se", "sich", "się"}
ARCHAIC_TAGS = {"archaic", "obsolete", "dated", "poetic", "historical"}
DOMAIN_TAGS = {
    "nautical", "chemistry", "mathematics", "music", "anatomy", "law", "medicine",
    "botany", "zoology", "military", "heraldry", "geology", "physics", "computing",
}
CASE_WORDS = {"dative": "Dat", "accusative": "Acc", "genitive": "Gen",
              "instrumental": "Ins", "locative": "Loc"}
CASE_NAME = {v: k for k, v in CASE_WORDS.items()}
GOVERNED_POS = {"NOUN", "PROPN", "PRON", "DET", "ADJ"}
_GLOSS_CASE = re.compile(r"\((?:\+|with)\s*(dative|accusative|genitive|instrumental|locative)\)", re.I)


def parse_feats(feats: Optional[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for pair in (feats or "").split("|"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            out[k] = v
    return out


def senses_of(entry: Optional[dict]) -> List[dict]:
    """Senses of a lexicon entry; older files only have plain glosses."""
    if not entry:
        return []
    if entry.get("senses"):
        return entry["senses"]
    return [{"g": g, "tags": []} for g in entry.get("glosses", [])]


def sense_case(sense: dict) -> Optional[str]:
    """Case a sense requires (German prepositions), from its tags or its gloss."""
    for tag in sense.get("tags") or []:
        low = tag.lower()
        if "with" in low or "+" in low:
            for word, code in CASE_WORDS.items():
                if word in low:
                    return code
    m = _GLOSS_CASE.search(sense.get("g", ""))
    return CASE_WORDS[m.group(1).lower()] if m else None


def rank_senses(
    senses: List[dict], pos: str, feats: Dict[str, str], ctx: Dict[str, Any]
) -> Tuple[Optional[int], List[str]]:
    """Return (best sense index, reasons). (None, []) when there is nothing to choose."""
    n = len(senses)
    if n < 2:
        return None, []
    tagsets = [set(s.get("tags") or []) for s in senses]

    gender_sets = [frozenset(t & GENDER_TAGS) for t in tagsets]
    token_gender = GENDER_OF.get(feats.get("Gender", ""))
    use_gender = pos in ("NOUN", "PROPN") and token_gender and len(set(gender_sets)) > 1

    refl_flags = [bool(t & REFLEXIVE_TAGS) for t in tagsets]
    use_refl = pos in ("VERB", "AUX") and len(set(refl_flags)) > 1

    cases = [sense_case(s) for s in senses]
    use_case = pos == "ADP" and ctx.get("case") and len(set(cases)) > 1

    scores: List[float] = []
    reasons: List[List[str]] = []
    for i in range(n):
        score = -0.1 * i  # Wiktionary lists common senses first: the tie-breaker
        why: List[str] = []
        if use_gender and gender_sets[i]:
            if token_gender in gender_sets[i]:
                score += 3
                why.append(token_gender)
            else:
                score -= 3
        if use_refl:
            if refl_flags[i] == bool(ctx.get("reflexive")):
                score += 2
                if refl_flags[i]:
                    why.append("reflexive")
            else:
                score -= 2
        if use_case and cases[i]:
            if cases[i] == ctx["case"]:
                score += 3
                why.append(CASE_NAME[cases[i]])
            else:
                score -= 3
        if ctx.get("register") == "modern" and tagsets[i] & ARCHAIC_TAGS:
            score -= 2
        if tagsets[i] & DOMAIN_TAGS:
            score -= 0.5
        scores.append(score)
        reasons.append(why)

    best = max(range(n), key=lambda i: (scores[i], -i))
    return best, reasons[best]


# ---------------------------------------------------------------- context


def _is_break(tok: dict) -> bool:
    return tok.get("p") == "PUNCT" and tok.get("t") in CLAUSE_BREAKS


def clause_bounds(tokens: List[dict], i: int) -> Tuple[int, int]:
    lo = i
    while lo > 0 and not _is_break(tokens[lo - 1]):
        lo -= 1
    hi = i
    while hi < len(tokens) - 1 and not _is_break(tokens[hi + 1]):
        hi += 1
    return lo, hi


def _is_reflexive(tok: dict) -> bool:
    for part in tok.get("parts") or [tok]:
        if part.get("p") == "PRON" and part.get("l") in REFLEXIVE_LEMMAS:
            return True
        if "Reflex=Yes" in (part.get("m") or ""):
            return True
    return False


def governed_case(tokens: List[dict], i: int, part_index: int, hi: int) -> Optional[str]:
    """Case of the noun phrase that a preposition at tokens[i] governs."""
    tok = tokens[i]
    parts = tok.get("parts")
    if parts and part_index == 0 and len(parts) > 1:
        case = parse_feats(parts[1].get("m")).get("Case")
        if case:
            return case
    for j in range(i + 1, min(hi, i + 6) + 1):
        t = tokens[j]
        if t.get("p") in ("ADP", "VERB", "AUX"):
            break
        if t.get("p") in GOVERNED_POS:
            case = parse_feats(t.get("m")).get("Case")
            if case:
                return case
    return None


def clear(text: Dict[str, Any]) -> None:
    for ch in text["chapters"]:
        for para in ch["paragraphs"]:
            for tok in para:
                for d in [tok] + list(tok.get("parts") or []):
                    for key in ("k", "kw", "c"):
                        d.pop(key, None)


def annotate(text: Dict[str, Any]) -> int:
    """Set k/kw on every token whose sense the rules can decide. Returns the number set."""
    lexicon = text["lexicon"]
    register = "historical" if (text.get("era") == "historical" or text.get("form") == "poem") else "modern"
    clear(text)
    count = 0
    for ch in text["chapters"]:
        for para in ch["paragraphs"]:
            for i, tok in enumerate(para):
                if tok.get("p") in NON_LEXICAL:
                    continue
                lo, hi = clause_bounds(para, i)
                reflexive = any(_is_reflexive(para[j]) for j in range(lo, hi + 1) if j != i)
                for pi, part in enumerate(tok.get("parts") or [tok]):
                    entry = lexicon.get(f"{part['l']}|{part['p']}")
                    senses = senses_of(entry)
                    if len(senses) < 2:
                        continue
                    ctx = {"reflexive": reflexive, "register": register}
                    if part["p"] == "ADP":
                        ctx["case"] = governed_case(para, i, pi, hi)
                    best, why = rank_senses(senses, part["p"], parse_feats(part.get("m")), ctx)
                    if best is None or (best == 0 and not why):
                        continue
                    part["k"] = best
                    if why:
                        part["kw"] = why
                    count += 1
    return count
