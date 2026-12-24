"""Polish: the parts of the pipeline that French and German do not need.

Endings that are words of their own. "zrobiłem" is zrobił + em (I), "poszłaby" is poszła + by
(would), and in older Polish the ending can sit on any word: "com widział" is co + em. The
tagger was trained on the separated pieces and guesses wrongly on the joined word, so words are
split before tagging and put together again afterwards.

Dictionary forms. Polish has many forms per word and Wiktionary lists nearly all of them, so the
tagger's dictionary form is checked against the ones the printed form can really have.

Old spellings. Before 1936: "tem dobrem", "dyeta", "kompanja", "takiéj". A respelling is used only
when the printed word is unknown and the new one is a word.
"""
from __future__ import annotations

import json
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .lexicon import WIKT_TO_UPOS, Lexicon, tags_to_feats

PERSONS = {"em": ("1", "Sing"), "m": ("1", "Sing"), "eś": ("2", "Sing"), "ś": ("2", "Sing"),
           "śmy": ("1", "Plur"), "ście": ("2", "Plur")}
_PAST = re.compile(r"^(?P<stem>.*?(?:ł|ła|ło|li|ły))(?P<by>by)?(?P<end>em|m|eś|ś|śmy|ście)?$", re.I)
_POWINIEN = re.compile(r"^(?P<stem>powin(?:ien|na|no|ni|ny))(?P<end>em|m|eś|ś|śmy|ście)$", re.I)
_BY = re.compile(r"^(?P<stem>(?:(?:że|a|gdy|jak|choć|o|niech|co)?by))(?P<end>m|ś|śmy|ście)$", re.I)
_CLITIC_ENDS = ("śmy", "ście", "ś", "m", "eś", "em")  # ale + m, już + em
_EMPHATIC = re.compile(r"^(?P<stem>.+?)(?:że|ż|ć|ci)$", re.I)
KEEP_FEATS = {"Case", "Number", "Gender", "Animacy", "Person", "Tense", "Mood", "VerbForm", "Voice",
              "Aspect", "Degree", "PronType", "Poss", "Reflex", "Polarity"}
SAME_CLASS = [{"NOUN", "PROPN"}, {"VERB", "AUX"}, {"DET", "PRON", "ADJ", "NUM"},
              {"CCONJ", "SCONJ", "ADV", "PART", "ADP", "INTJ"}]
CLITIC_BASES = {"PRON", "DET", "ADV", "CCONJ", "SCONJ", "PART", "ADJ", "NUM"}


def feats_dict(feats: str) -> Dict[str, str]:
    return dict(p.split("=", 1) for p in (feats or "").split("|") if "=" in p)


def feats_str(d: Dict[str, str]) -> str:
    return "|".join(f"{k}={v}" for k, v in sorted(d.items()))


# Rows of the forms table that name a related word, not a form of the headword.
_RELATED = {"derived", "diminutive", "augmentative", "demonym", "abbreviation", "noun-from-verb", "adverb",
            "surname", "endearing", "dialectal"}


def _readings(lex: Lexicon, form: str) -> List[Tuple[str, str, str]]:
    """(lemma, UPOS, features) for every reading the dictionary gives this printed form."""
    out: List[Tuple[str, str, str]] = []
    for w in dict.fromkeys([form, form.lower()]):
        for lemma, pos, tags in lex.con.execute("SELECT lemma, pos, tags FROM forms WHERE form = ?", (w,)):
            tags = set(json.loads(tags))
            upos = WIKT_TO_UPOS.get(pos)
            if not upos or "/" in lemma or (tags & _RELATED and lemma.lower() != w.lower()):
                continue
            r = (lemma, upos, tags_to_feats(tags))
            if r not in out and lex.has_headword(lemma):
                out.append(r)
    return out


def _by_hand(lex: Lexicon, form: str) -> Optional[Tuple[str, str]]:
    """(lemma, UPOS) from data/lexicon_extra, which says what a form is where the dictionary is silent."""
    row = lex.con.execute("SELECT f.lemma, f.pos, e.pos FROM forms f LEFT JOIN entries e ON e.word = f.lemma "
                          "WHERE f.form = ? AND f.tags = '[\"by-hand\"]'", (form.lower(),)).fetchone()
    pos = row and (row[1] or row[2])
    return (row[0], WIKT_TO_UPOS.get(pos, "X")) if row and pos else None


def split(word: str, lex: Lexicon) -> Optional[Tuple[str, List[str]]]:
    """(kind, pieces) for a word that carries a personal or conditional ending, else None.

    verb: ["zrobił", "em"]; clitic: ["Co", "m"]; emphatic: ["Jak"] for "Jakże" (no piece to tag);
    phrase: ["nie", "ma"] for the old spelling "niema".
    """
    if " " in word:
        return "phrase", word.split()
    m = _PAST.match(word)
    if m and (m["by"] or m["end"]) and any(r[1] == "VERB" for r in _readings(lex, word) + _readings(lex, m["stem"])):
        if any(r[1] == "VERB" for r in _readings(lex, m["stem"])) or m["end"]:
            return "verb", [p for p in (m["stem"], m["by"], m["end"]) if p]
    m = _POWINIEN.match(word)
    if m:
        return "verb", [m["stem"], m["end"]]
    m = _BY.match(word)
    if m:
        return "clitic", [m["stem"], m["end"]]
    if lex.has_form(word) or lex.has_form(word.lower()):
        return None
    if word.lower().endswith("em") and _old_ending(word.lower(), lex):
        return None  # głębokiem is an old głębokim, not głębokie + m
    for end in _CLITIC_ENDS:
        stem = word[:-len(end)]
        if len(stem) > 1 and word.lower().endswith(end) and any(r[1] in CLITIC_BASES for r in _readings(lex, stem)):
            return "clitic", [stem, word[-len(end):]]
    m = _EMPHATIC.match(word)
    if m and _readings(lex, m["stem"]):
        return "emphatic", [m["stem"]]
    return None


def same_class(a: str, b: str) -> bool:
    return a == b or any(a in s and b in s for s in SAME_CLASS)


def pick_lemma(form: str, lemma: str, upos: str, feats: str, lex: Lexicon) -> str:
    """The tagger's lemma if the dictionary allows it for this form, else the best one it lists."""
    if upos == "ADP" and lemma.lower() in _LONG_FORMS:
        return _LONG_FORMS[lemma.lower()]
    found = _readings(lex, form)
    have = feats_dict(feats)

    def clashes(r):
        return sum(1 for k, v in feats_dict(r[2]).items() if have.get(k, v) != v)

    for same in (lambda x: x == lemma, lambda x: x.lower() == lemma.lower()):
        own = [r for r in found if same(r[0]) and same_class(r[1], upos)]
        if own:
            # "kotek" as a masculine subject is kotek, not the genitive plural of kotka
            if upos == "NOUN" and min(map(clashes, own)):
                better = [r for r in found if r[1] == "NOUN" and "Case=" in r[2] and not clashes(r)]
                if better:
                    return better[0][0]
            return own[0][0]
    fits = [r for r in found if same_class(r[1], upos)]
    if not fits and "VerbForm=Part" in feats:
        fits = [r for r in found if r[1] == "VERB"]
    if fits:
        want = set((feats or "").split("|"))
        # the tagger's stem decides between equals: łóżeczku is łóżeczko, not a rarer look-alike
        def score(r):
            common = len(want & set(r[2].split("|")) - {""})
            head = 0
            for x, y in zip(r[0].lower(), lemma.lower()):
                if x != y:
                    break
                head += 1
            return (-clashes(r), common, head)
        return max(fits, key=score)[0]
    for cand in (lemma, lemma.lower(), lemma.capitalize()):
        if lex.has_headword(cand):
            return cand
    return found[0][0] if found else lemma


def analyze(inner, sentences: Sequence[Sequence[str]], lang: str, lex: Lexicon) -> List[list]:
    """Tag with endings split off, then rejoin: one analysis per printed word."""
    plans = [[split(w, lex) if any(c.isalpha() for c in w) else None for w in sent] for sent in sentences]
    pieces = [[p for w, plan in zip(sent, row) for p in (plan[1] if plan else [w])]
              for sent, row in zip(sentences, plans)]
    tagged = inner.analyze(pieces, lang)
    out = []
    for sent, row, tags in zip(sentences, plans, tagged):
        it = iter(tags)
        line = []
        for word, plan in zip(sent, row):
            an = next(it)
            rest = [next(it) for _ in (plan[1][1:] if plan else [])]
            if plan and plan[0] == "phrase":
                done = [_finish(p, None, a, lex) for p, a in zip(plan[1], [an] + rest)]
                an.parts = [(a.lemma, a.upos, a.feats) for a in done]
                line.append(an)
            else:
                line.append(_finish(word, plan, an, lex))
        out.append(line)
    return out


def _finish(word: str, plan, an, lex: Lexicon):
    if an.upos in ("PUNCT", "SYM") or not any(c.isalpha() for c in word):
        return an
    base = plan[1][0] if plan else word
    f = feats_dict(an.feats)
    if plan and plan[0] == "verb":
        an.upos = an.upos if an.upos in ("VERB", "AUX") else "VERB"
        f = {k: v for k, v in f.items() if k not in ("Case", "Degree", "Person", "PronType")}
        f.update({"VerbForm": "Fin", "Mood": "Ind", "Tense": "Past"})
        if "by" in [p.lower() for p in plan[1][1:]]:
            f["Mood"] = "Cnd"
            f.pop("Tense", None)
        end = plan[1][-1].lower()
        if end in PERSONS:
            f["Person"], f["Number"] = PERSONS[end]
        elif f["Mood"] == "Cnd":
            f["Person"] = "3"
    if an.upos == "ADJ" and f.get("VerbForm") == "Part":
        an.upos = "VERB"
    if an.upos in ("VERB", "AUX") and f.get("VerbForm") != "Part" and f.get("Number") != "Plur":
        f.pop("Animacy", None)  # był is masculine; "personal" says nothing in the singular
    if an.upos == "PRON" or f.get("Gender") != "Masc":
        f.pop("Animacy", None)
    lemma = an.lemma or base.lower()
    by_hand = _by_hand(lex, base)
    if by_hand:
        an.lemma, an.upos = by_hand[0], by_hand[1] if not same_class(by_hand[1], an.upos) else an.upos
    else:
        an.lemma = pick_lemma(base, lemma, an.upos, feats_str(f), lex)
    if an.upos == "X":
        hit = next((r for r in _readings(lex, base)), None)
        if hit:
            an.lemma, an.upos = hit[0], hit[1]
    an.feats = feats_str({k: v for k, v in f.items() if k in KEEP_FEATS})
    if plan and plan[0] == "clitic":
        person, number = PERSONS[plan[1][1].lower()]
        an.parts = [(an.lemma, an.upos, an.feats), ("być", "AUX", f"Number={number}|Person={person}")]
    return an


# ---------------------------------------------------------------- old spellings

_CONS = "bcdfghjklłmnprstwzżźćńś"
_RESPELL = [
    (re.compile("é"), "e"),
    (re.compile("emi$"), "ymi"), (re.compile("emi$"), "imi"),
    (re.compile("em$"), "ym"), (re.compile("em$"), "im"),
    (re.compile(f"(?<=[{_CONS}])[jy](?=[aeoóuąę])"), "i"),
    (re.compile("dz$"), "c"), (re.compile("zk"), "sk"), (re.compile("^z(?=[tkp])"), "s"),
    (re.compile("^wz(?=[tkp])"), "ws"),
    (re.compile("sie$"), "się"), (re.compile("x"), "ks"),
]


# Known to the dictionary only as old spellings, so has_form() alone would keep them.
ALWAYS_OLD = {"tem", "niemi", "nakoniec", "wtenczas", "przytem", "zaczem", "doktór", "dyeta", "wszystkiem", "każdem",
              "jednem", "któremi", "swemi", "memi", "temi"}


def _old_ending(word: str, lex: Lexicon) -> Optional[str]:
    """głębokiem -> głębokim, dobremi -> dobrymi: only for words that decline like adjectives."""
    for old, ends in (("emi", ("ymi", "imi", "mi")), ("em", ("ym", "im", "m"))):
        if word.endswith(old):
            for new in ends:
                v = word[:-len(old)] + new
                if any(r[1] in ("ADJ", "DET", "PRON", "NUM", "VERB") and "Case=" in r[2] for r in _readings(lex, v)):
                    return v
    return None


def respell(word: str, lex: Lexicon) -> Optional[str]:
    """Modern spelling of an unknown word, by one or two of the changes above."""
    if _old_ending(word, lex):
        return _old_ending(word, lex)
    seen = {word}
    layer = [word]
    for _ in range(2):
        nxt = []
        for w in layer:
            for rx, new in _RESPELL:
                v = rx.sub(new, w)
                if v not in seen:
                    seen.add(v)
                    nxt.append(v)
        for v in nxt:
            if lex.has_form(v) or lex.has_form(v.capitalize()):
                return v
        layer = nxt
    return None


def old_spellings(words: Iterable[str], lex: Lexicon) -> Dict[str, str]:
    out = {}
    for w in {x.lower() for x in words}:
        if lex.has_form(w) or lex.has_form(w.capitalize()) or split(w, lex):
            continue
        new = respell(w, lex)
        if new:
            out[w] = new
    return out


# ---------------------------------------------------------------- dictionary wording

# The dictionary describes prepositions in linguists' terms and leaves out the case they take.
_PLAIN = {
    "inessive position": "being in a place", "superessive position": "being on something",
    "approximate position": "being near", "position in time": "time", "illative movement": "movement into",
    "sublative movement": "movement onto", "allative movement": "movement towards",
    "elative movement": "movement out of", "delative movement": "movement down from",
    "ablative movement": "movement away from", "surjective usage": "mathematics",
    "comitative or sociative relation": "company", "instrumental relation": "tool or means",
    "dative action, used to indicate the target or recipient of an action": "aim of an action",
}
_AT_REST = {"w": "locative", "na": "locative", "o": "locative", "po": "locative", "przy": "locative",
            "za": "instrumental", "pod": "instrumental", "nad": "instrumental", "przed": "instrumental",
            "między": "instrumental"}
_NOTE = re.compile(r"^(?:used to )?(?:denotes?|indicates?) (.+?);\s*(.+)$")
_LONG_FORMS = {"we": "w", "ze": "z", "nade": "nad", "ode": "od", "pode": "pod", "przede": "przed", "beze": "bez",
               "ponade": "ponad", "spode": "spod"}


def _preposition(lemma: str, sense: dict) -> dict:
    gloss, tags = sense["g"], list(sense.get("tags") or [])
    low = gloss.lower()
    case = None
    if lemma == "z":
        case = "instrumental" if "comitative" in low or "instrumental" in low else "genitive"
    elif lemma in _AT_REST:
        if re.search(r"movement|motion|change of state|surjective", low):
            case = "accusative"
        elif re.search(r"location|position", low):
            case = _AT_REST[lemma]
    m = _NOTE.match(gloss)
    if m:
        gloss = f"{m[2].rstrip(';')} ({_PLAIN.get(m[1], m[1])})"
    return {"g": gloss, "tags": tags + ([f"with-{case}"] if case else [])}


def _is_local(sense: dict) -> bool:
    """Known in one region only: Wiktionary tags these with the name of the place."""
    tags = sense.get("tags") or []
    return "dialectal" in tags or "regional" in tags or any(
        t[:1].isupper() and t not in ("Middle", "Polish") for t in tags)


_OF = re.compile(r"^((?:diminutive|augmentative|verbal noun|female equivalent|frequentative|emphatic form|endearing form) of (\S+?))$")
_CRUDE = {"slang", "vulgar", "derogatory", "offensive"}


def _with_meaning(gloss: str, lex: Lexicon, depth: int = 0) -> str:
    """'diminutive of mysz' says little to a learner: add what mysz means."""
    m = _OF.match(gloss)
    row = m and lex.con.execute("SELECT senses FROM entries WHERE word = ? AND pos IN ('noun', 'verb', 'adj') "
                                "ORDER BY pos = 'verb' DESC", (m[2],)).fetchone()
    if not row:
        return gloss
    base = json.loads(row[0])[0]["g"]
    if _OF.match(base) and depth < 2:
        base = _with_meaning(base, lex, depth + 1).split(": ", 1)[-1]
    return f"{m[1]}: {re.sub(r' [(].*', '', base)}"


def tidy_senses(lemma: str, pos: str, senses: List[dict], lex: Lexicon) -> List[dict]:
    """Everyday senses first, then 16th to 18th century ones; dialect and slang only if there is nothing else."""
    kept = [s for s in senses if not _is_local(s) and not _CRUDE & set(s["tags"])] or senses
    kept = [s for s in kept if "Middle" not in s["tags"]] + [s for s in kept if "Middle" in s["tags"]]
    if pos == "ADP":
        return [_preposition(lemma, s) for s in kept]
    return [{**s, "g": _with_meaning(s["g"], lex)} for s in kept]
