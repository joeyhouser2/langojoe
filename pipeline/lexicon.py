"""Dictionary layer built from Wiktionary extracts (Wiktextract / kaikki.org JSONL).

One SQLite file per language. Tables:
  meta      schema version
  entries   headword, part of speech, senses (gloss + tags each), etymology
  forms     inflected form -> lemma (+ tags), for analysing without a tagger
  variants  archaic spelling -> modern spelling (alt_of senses tagged obsolete etc.)
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

# Wiktionary part of speech -> Universal Dependencies UPOS.
WIKT_TO_UPOS = {
    "noun": "NOUN", "verb": "VERB", "adj": "ADJ", "adv": "ADV", "prep": "ADP",
    "postp": "ADP", "conj": "CCONJ", "pron": "PRON", "det": "DET",
    "article": "DET", "name": "PROPN", "num": "NUM", "intj": "INTJ",
    "particle": "PART", "contraction": "ADP",
}
UPOS_TO_WIKT = {
    "NOUN": ["noun"], "VERB": ["verb"], "AUX": ["verb"], "ADJ": ["adj"],
    "ADV": ["adv"], "ADP": ["prep", "postp", "contraction"],
    "DET": ["det", "article"], "PRON": ["pron"], "CCONJ": ["conj"],
    "SCONJ": ["conj"], "PROPN": ["name", "noun"], "NUM": ["num"],
    "INTJ": ["intj"], "PART": ["particle"],
}
# When the dictionary has no entry of the tagger's part of speech, borrow the closest one
# (tout tagged ADJ has no adjective entry; its determiner entry says "all", its noun "whole").
CLOSEST_POS = {
    "ADJ": ["det", "pron", "adv", "noun"], "DET": ["adj", "pron", "article"],
    "ADV": ["adj", "prep", "conj"], "PRON": ["det", "noun"], "NOUN": ["adj", "name"],
    "PROPN": ["noun"], "ADP": ["adv", "conj"], "SCONJ": ["adv", "pron"],
    "CCONJ": ["adv"], "VERB": ["noun"], "AUX": ["verb"],
}
# When several analyses are possible, prefer these first.
UPOS_PREFERENCE = ["VERB", "NOUN", "ADJ", "ADV", "PRON", "DET", "ADP", "CCONJ", "SCONJ", "AUX"]

TAG_TO_FEAT = {
    "singular": "Number=Sing", "plural": "Number=Plur",
    "masculine": "Gender=Masc", "feminine": "Gender=Fem", "neuter": "Gender=Neut",
    "nominative": "Case=Nom", "accusative": "Case=Acc", "dative": "Case=Dat",
    "genitive": "Case=Gen", "vocative": "Case=Voc",
    "instrumental": "Case=Ins", "locative": "Case=Loc",
    "first-person": "Person=1", "second-person": "Person=2", "third-person": "Person=3",
    "present": "Tense=Pres", "past": "Tense=Past", "preterite": "Tense=Past", "imperfect": "Tense=Imp",
    "pluperfect": "Tense=Pqp", "future": "Tense=Fut",
    "indicative": "Mood=Ind", "subjunctive": "Mood=Sub", "imperative": "Mood=Imp",
    "conditional": "Mood=Cnd", "infinitive": "VerbForm=Inf",
    "participle": "VerbForm=Part", "comparative": "Degree=Cmp",
    "superlative": "Degree=Sup",
}
VARIANT_TAGS = {"obsolete", "archaic", "dated", "historical", "superseded"}
SCHEMA_VERSION = 2
# Wiktionary "alt_of" senses that are not spelling variants: abbreviations and the like.
NOT_A_VARIANT_TAGS = {"abbreviation", "initialism", "acronym", "clipping", "contraction",
                      "ellipsis", "pronunciation-spelling", "eye-dialect", "slang"}
_NOT_CURRENT_TAGS = {"alt-of", "obsolete", "archaic", "dated", "alternative", "poetic",
                     "dialectal", "colloquial", "regional", "historical", "informal",
                     "nonstandard", "superseded", "rare"}
_INFLECTION_ENDINGS = {"e", "en", "er", "es", "em", "n", "s"}
_DEPRECATED_GLOSS = re.compile(r"^(\S+)\s+which was (?:deprecated|superseded)")


def clean_variant_target(modern: str, tags) -> Optional[str]:
    """The modern spelling an archaic variant maps to, or None if the entry is not one.

    Wiktionary sometimes puts a gloss in the target ("gewiss which was deprecated in the
    spelling reform"), a phrase ("inoffizieller Mitarbeiter") or an abbreviation. Only a
    single word is a usable spelling, so everything else is dropped or trimmed.
    """
    if NOT_A_VARIANT_TAGS & set(tags or ()):
        return None
    m = _DEPRECATED_GLOSS.match(modern.strip())
    if m:
        modern = m.group(1)
    modern = modern.strip()
    if not modern or re.search(r"\s|/", modern):
        return None
    return modern
GENDER_TAGS = {"masculine", "feminine", "neuter"}
MAX_SENSES = 8
_HEAD_GENDER = re.compile(r"\s(m|f|n)(?=[\s,(;]|$)")
_GENDER_WORD = {"m": "masculine", "f": "feminine", "n": "neuter"}
# Polish: kotek, leczenie and aktorka are words to learn, not just forms of kot, leczyć and aktor.
_DERIVED_WORD = re.compile(r"^(?:diminutive|augmentative|verbal noun|female equivalent|frequentative|emphatic form|endearing form) of ")
_SKIP_FORM_TAGS = {"table-tags", "inflection-template", "class", "romanization"}


def tags_to_feats(tags: Iterable[str]) -> str:
    feats = sorted({TAG_TO_FEAT[t] for t in tags if t in TAG_TO_FEAT})
    return "|".join(feats)


def iter_jsonl(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def head_gender(obj: dict) -> List[str]:
    """Grammatical gender of a noun entry, from entry tags or the head template text."""
    found = {t for t in (obj.get("tags") or []) if t in GENDER_TAGS}
    for ht in obj.get("head_templates") or []:
        exp = ht.get("expansion") or ""
        if " m or f" in exp or " mf" in exp:
            found |= {"masculine", "feminine"}
            continue
        m = _HEAD_GENDER.search(exp)
        if m:
            found.add(_GENDER_WORD[m.group(1)])
    return sorted(found)


EXTRA_DIR = Path(__file__).resolve().parent.parent / "data" / "lexicon_extra"


def extra_words(lang: str) -> Iterator[Tuple[str, str, str, List[str]]]:
    """(lemma, pos, meaning, printed forms) from data/lexicon_extra/<lang>.txt: words the extract lacks."""
    path = EXTRA_DIR / f"{lang}.txt"
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        if line.strip() and not line.startswith("#"):
            lemma, pos, gloss, forms = [x.strip() for x in line.split("|")]
            yield lemma, pos, gloss, forms.split()


def build(jsonl_path: Path, db_path: Path, log=print) -> Dict[str, int]:
    """Create (or replace) the SQLite lexicon from a Wiktextract JSONL file."""
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        CREATE TABLE meta(key TEXT, value TEXT);
        CREATE TABLE entries(word TEXT, pos TEXT, senses TEXT, etymology TEXT);
        CREATE TABLE forms(form TEXT, lemma TEXT, pos TEXT, tags TEXT);
        CREATE TABLE variants(variant TEXT, modern TEXT, tags TEXT);
        """
    )
    con.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    counts = {"entries": 0, "forms": 0, "variants": 0}
    e_rows: List[tuple] = []
    f_rows: List[tuple] = []
    v_rows: List[tuple] = []

    def flush() -> None:
        con.executemany("INSERT INTO entries VALUES (?,?,?,?)", e_rows)
        con.executemany("INSERT INTO forms VALUES (?,?,?,?)", f_rows)
        con.executemany("INSERT INTO variants VALUES (?,?,?)", v_rows)
        e_rows.clear(); f_rows.clear(); v_rows.clear()

    for n, obj in enumerate(iter_jsonl(Path(jsonl_path)), 1):
        word = (obj.get("word") or "").split("/languages ")[0]  # long pages are split: "i/languages M to Z"
        pos = obj.get("pos")
        if not word or not pos:
            continue
        senses: List[dict] = []
        gender = head_gender(obj) if pos in ("noun", "name") else []
        for sense in obj.get("senses", []):
            tags = sense.get("tags", []) or []
            for fo in sense.get("form_of", []) or []:
                if fo.get("word"):
                    f_rows.append((word, fo["word"], pos, json.dumps(tags)))
                    counts["forms"] += 1
            for alt in sense.get("alt_of", []) or []:
                if alt.get("word"):
                    f_rows.append((word, alt["word"], pos, json.dumps(tags)))
                    counts["forms"] += 1
                    target = clean_variant_target(alt["word"], tags)
                    if VARIANT_TAGS & set(tags) and target:
                        v_rows.append((word.lower(), target.lower(), json.dumps(tags)))
                        counts["variants"] += 1
            g = sense.get("glosses") or []
            derived = db_path.stem == "pl" and g and _DERIVED_WORD.match(g[-1])
            if (sense.get("form_of") or sense.get("alt_of")) and not derived:
                continue
            if g:
                merged = list(dict.fromkeys(list(tags) + gender))[:MAX_SENSES]
                senses.append({"g": g[-1], "tags": merged})
        for f in obj.get("forms", []) or []:
            form = f.get("form")
            ftags = f.get("tags", []) or []
            if not form or form in ("-", "") or _SKIP_FORM_TAGS & set(ftags):
                continue
            f_rows.append((form, word, pos, json.dumps(ftags)))
            counts["forms"] += 1
        if senses:
            # a headword is also a form of itself, so lemmas get a part of speech too
            f_rows.append((word, word, pos, "[]"))
            e_rows.append((word, pos, json.dumps(senses, ensure_ascii=False),
                           obj.get("etymology_text") or ""))
            counts["entries"] += 1
        if n % 50000 == 0:
            flush()
            log(f"  processed {n:,} lines")
    for lemma, pos, gloss, forms in extra_words(db_path.stem):
        e_new = [(lemma, pos, json.dumps([{"g": gloss, "tags": []}], ensure_ascii=False), "")] if gloss else []
        e_rows.extend(e_new)
        counts["entries"] += len(e_new)
        if gloss:
            f_rows.append((lemma, lemma, pos, "[]"))
            if "-" not in forms:
                forms.append(lemma.lower())
        f_rows.extend((form, lemma, pos, '["by-hand"]') for form in forms if form != "-")
    flush()
    con.executescript(
        """
        CREATE INDEX idx_entries_word ON entries(word);
        CREATE INDEX idx_forms_form ON forms(form);
        CREATE INDEX idx_variants_variant ON variants(variant);
        """
    )
    con.commit()
    con.close()
    return counts


def _regular_inflection(form: str, lemma: str) -> bool:
    """paroles/parole, ancienne/ancien, quelle/quel, chère/cher: plain gender or number endings."""
    if not lemma:
        return False
    plain = {lemma + e for e in ("s", "x", "e", "es")}
    plain |= {lemma + lemma[-1] + e for e in ("e", "es")}
    if lemma.endswith("er"):
        plain |= {lemma[:-2] + "ère", lemma[:-2] + "ères"}
    return form in plain


class Lexicon:
    """Read-only access to a lexicon built by `build`."""

    def __init__(self, db_path: Path):
        self.con = sqlite3.connect(str(db_path))
        self.con.row_factory = sqlite3.Row
        self.lang = Path(db_path).stem  # data/lexicon/pl.sqlite
        try:
            row = self.con.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None or int(row["value"]) != SCHEMA_VERSION:
            self.con.close()
            raise RuntimeError(
                f"{db_path} was built by an older version of LangoJoe. "
                "Rebuild it with: python -m pipeline.build_lexicon --jsonl ... --out ..."
            )

    def close(self) -> None:
        self.con.close()

    def entry(self, lemma: str, upos: str) -> Optional[dict]:
        """Best entry for (lemma, upos); falls back to any part of speech.

        Returns {"senses": [{"g", "tags"}], "glosses": [str], "etymology": str}.
        """
        wanted = UPOS_TO_WIKT.get(upos, [])
        for cand in dict.fromkeys([lemma, lemma.lower(), lemma.capitalize()]):
            rows = self.con.execute(
                "SELECT pos, senses, etymology FROM entries WHERE word = ?", (cand,)
            ).fetchall()
            if not rows:
                continue
            pick = [r for r in rows if r["pos"] in wanted]
            if not pick:
                for alt in CLOSEST_POS.get(upos, []):
                    pick = [r for r in rows if r["pos"] == alt]
                    if pick:
                        break
            pick = pick or rows
            senses: List[dict] = []
            seen = set()
            for r in pick:
                for sense in json.loads(r["senses"]):
                    if sense["g"] not in seen:
                        seen.add(sense["g"])
                        senses.append(sense)
            if self.lang == "pl":
                from .polish import tidy_senses
                senses = tidy_senses(cand, upos, senses, self)
            senses = senses[:MAX_SENSES]
            etym = next((r["etymology"] for r in pick if r["etymology"]), "")
            return {"senses": senses, "glosses": [x["g"] for x in senses],
                    "etymology": etym.strip()}
        return None

    def has_form(self, form: str) -> bool:
        return self.con.execute(
            "SELECT 1 FROM forms WHERE form = ? LIMIT 1", (form,)
        ).fetchone() is not None

    def lookup_form(self, form: str) -> List[Tuple[str, str, str]]:
        """Candidate analyses (lemma, upos, feats) for an inflected form."""
        rows = self.con.execute(
            "SELECT lemma, pos, tags FROM forms WHERE form = ?", (form,)
        ).fetchall()
        seen, out = set(), []
        for r in rows:
            upos = WIKT_TO_UPOS.get(r["pos"], "X")
            feats = tags_to_feats(json.loads(r["tags"]))
            key = (r["lemma"], upos, feats)
            if key not in seen:
                seen.add(key)
                out.append(key)
        out.sort(key=lambda c: UPOS_PREFERENCE.index(c[1]) if c[1] in UPOS_PREFERENCE else 99)
        return out

    def _headword_variant(self, word: str) -> Optional[str]:
        """`word` as a headword, trying case and the ß/ss spelling difference."""
        cands = [word, word.lower(), word.capitalize()]
        for w in list(cands):
            if "ß" in w:
                cands.append(w.replace("ß", "ss"))
            elif "ss" in w:
                cands.append(w.replace("ss", "ß"))
        for c in dict.fromkeys(cands):
            if self.has_headword(c):
                return c
        return None

    def repair_lemma(self, lemma: str, upos: str, *surfaces: str) -> str:
        """A lemma the dictionary knows, when the tagger's guess is not one.

        Taggers trained on modern text return things like "zeihen|ziehen" (two candidates),
        "daß" (old spelling), "eux" for ils (a form, not a headword) or "ziehnen" for ziehn.
        Order: the tagger's own lemma (or one of its candidates), then the dictionary's
        lemma for the printed form. If nothing is found, the tagger's lemma stays.
        """
        if upos in ("NOUN", "ADJ"):
            # a form with an entry of its own (maîtresse, belle) is not just an inflection of
            # the tagger's lemma (maître, beau)
            for surface in surfaces:
                low = surface.lower()
                if low and low != lemma.lower() and not _regular_inflection(low, lemma.lower()) and any(
                        r["pos"] in UPOS_TO_WIKT[upos] for r in self.con.execute(
                            "SELECT pos FROM entries WHERE word = ?", (low,))):
                    return low
        for cand in lemma.split("|"):
            hit = self._headword_variant(cand)
            if hit:
                return hit
        wanted = {upos} | ({"VERB", "AUX"} if upos in ("VERB", "AUX") else set())
        extra = []
        for s in surfaces:
            # poetic contraction: geschehn -> geschehen, ruhn -> ruhen
            if len(s) > 4 and s.lower().endswith("hn"):
                extra.append(s[:-2] + "hen")
        for surface in dict.fromkeys([s for s in surfaces if s] + extra):
            for form in dict.fromkeys([surface, surface.lower(), surface.capitalize()]):
                hits = [h for h in self.lookup_form(form) if self.has_headword(h[0])]
                same = [h for h in hits if h[1] in wanted]
                for h in same or hits:
                    return h[0]
        return lemma

    def has_headword(self, word: str) -> bool:
        return self.con.execute(
            "SELECT 1 FROM entries WHERE word = ? LIMIT 1", (word,)
        ).fetchone() is not None

    def variants(self) -> Dict[str, str]:
        """Archaic spelling -> modern spelling, safe to apply to running text.

        A word that is still a headword of its own (das, für, Ferne, in any capitalisation) is
        never rewritten, nor is a plain inflected form of its target (enge for eng); and
        entries older lexicons stored with a gloss or phrase as target are cleaned or dropped.
        """
        rows = self.con.execute(
            "SELECT variant, modern, tags FROM variants "
            "WHERE variant NOT IN (SELECT lower(word) FROM entries)"
        ).fetchall()
        out: Dict[str, str] = {}
        for r in rows:
            target = clean_variant_target(r["modern"], json.loads(r["tags"] or "[]"))
            if not target or target.lower() == r["variant"] or r["variant"] in out:
                continue
            target = target.lower()
            # enge -> eng, Türe -> Tür: an inflected form, which the lemmatiser already handles
            if r["variant"].startswith(target) and r["variant"][len(target):] in _INFLECTION_ENDINGS:
                continue
            if self._is_live_form(r["variant"], target):
                continue
            out[r["variant"]] = target
        return out

    def _is_live_form(self, variant: str, target: str) -> bool:
        """True if `variant` is an ordinary current inflected form of some word.

        wage is a present form of wagen and peut of pouvoir, so neither is an old spelling of
        Waage or put. A form row counts as ordinary when its tags carry no archaic marker.
        """
        for w in {variant, variant.capitalize()}:
            rows = self.con.execute("SELECT lemma, tags FROM forms WHERE form = ?", (w,)).fetchall()
            for r in rows:
                if r["lemma"].lower() in (variant.lower(), target.lower()):
                    continue
                if _NOT_CURRENT_TAGS & set(json.loads(r["tags"] or "[]")):
                    continue
                if self.has_headword(r["lemma"]):
                    return True
        return False
