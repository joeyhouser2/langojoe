"""Rule fixes, reviewed corrections and the second-opinion checker."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import check_tags, corrections, llm_senses  # noqa: E402
from pipeline.lexicon import SCHEMA_VERSION, Lexicon  # noqa: E402
from pipeline.translate import para_hash  # noqa: E402


def W(t, l, p, m="", n=None):
    d = {"t": t, "s": True, "l": l, "p": p}
    if m:
        d["m"] = m
    if n:
        d["n"] = n
    return d


def text(tokens, lang="fr", form="prose"):
    return {"id": "x", "title": "T", "author": "A", "lang": lang, "era": "modern", "form": form,
            "chapters": [{"title": "c", "paragraphs": [tokens]}], "lexicon": {}}


def make_lexicon(folder, entries, forms):
    path = Path(folder) / "l.sqlite"
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE meta(key TEXT, value TEXT); CREATE TABLE entries(word TEXT, pos TEXT, senses TEXT, "
                      "etymology TEXT); CREATE TABLE forms(form TEXT, lemma TEXT, pos TEXT, tags TEXT);"
                      "CREATE TABLE variants(variant TEXT, modern TEXT, tags TEXT);")
    con.execute("INSERT INTO meta VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
    con.executemany("INSERT INTO entries VALUES(?,?,?,'')", [(w, p, json.dumps([{"g": g, "tags": []} for g in gs])) for w, p, gs in entries])
    con.executemany("INSERT INTO forms VALUES(?,?,?,?)", [(f, l, p, json.dumps(t)) for f, l, p, t in forms])
    con.commit()
    con.close()
    return Lexicon(path)


class Rules(unittest.TestCase):
    def test_du_dich_dir_and_te_are_second_person(self):
        toks = [W("dir", "du", "PRON", "Case=Nom|Number=Sing|Person=1|PronType=Prs"), W("Du", "du", "PRON", "Case=Nom|Number=Sing|Person=2|PronType=Prs")]
        corrections.apply(text(toks, lang="de"))
        self.assertEqual(toks[0]["m"], "Case=Dat|Number=Sing|Person=2|PronType=Prs")
        self.assertEqual(toks[1]["m"], "Case=Nom|Number=Sing|Person=2|PronType=Prs")
        te = [W("t\u2019", "te", "PRON", "Number=Sing|Person=1|PronType=Prs")]
        corrections.apply(text(te))
        self.assertEqual(te[0]["m"], "Number=Sing|Person=2|PronType=Prs")

    def test_french_pronouns_and_possessives_keep_their_own_entry(self):
        toks = [W("Je", "moi", "PRON"), W("j\u2019", "moi", "PRON"), W("elle", "lui", "PRON"), W("la", "lui", "PRON"),
                W("lui", "lui", "PRON"), W("ma", "son", "DET"), W("vostre", "son", "DET", n="votre"), W("sa", "son", "DET"),
                W("eux", "ils", "PRON"), W("la", "le", "DET")]
        corrections.apply(text(toks))
        self.assertEqual([t["l"] for t in toks], ["je", "je", "elle", "la", "lui", "mon", "votre", "son", "ils", "le"])

    def test_german_all_and_pronouns(self):
        toks = [W("alle", "alle", "DET"), W("mich", "ich", "PRON"), W("dich", "er", "PRON"), W("der", "der", "DET")]
        corrections.apply(text(toks, "de"))
        self.assertEqual([t["l"] for t in toks], ["all", "ich", "du", "der"])


class Reviewed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lex = make_lexicon(self.tmp.name,
            [("pesant", "adj", ["heavy", "ponderous"]), ("pesant", "noun", ["nightmare"]), ("\u00eatre", "verb", ["to be"]),
             ("seoir", "verb", ["to suit"]), ("fardeau", "noun", ["burden"]), ("un", "article", ["a"])],
            [("seyait", "seoir", "verb", ["imperfect", "indicative", "singular", "third-person"])])
        self.toks = [W("un", "un", "DET"), W("pesant", "pesant", "NOUN", "Gender=Masc"), W("fardeau", "fardeau", "NOUN"),
                     W("seyait", "\u00eatre", "VERB", "Tense=Pres")]
        self.toks[2]["k"] = 0
        self.t = text(self.toks)

    def tearDown(self):
        self.lex.close()
        self.tmp.cleanup()

    def test_correction_needs_the_same_paragraph_and_word(self):
        fix = {"h": para_hash(self.toks), "i": 1, "t": "pesant", "l": "pesant", "p": "ADJ", "m": ""}
        corrections.apply(self.t, None, {"x": [{**fix, "h": "0"}, {**fix, "i": 2}], "y": [fix]})
        self.assertEqual(self.toks[1]["p"], "NOUN")
        self.assertEqual(self.toks[2]["l"], "fardeau")
        corrections.update_text(self.t, self.lex, {"x": [fix]})
        self.assertEqual(self.toks[1]["p"], "ADJ")
        self.assertNotIn("m", self.toks[1])
        self.assertIn("pesant|ADJ", self.t["lexicon"])
        self.assertNotIn("pesant|NOUN", self.t["lexicon"])
        self.assertEqual(self.toks[2]["k"], 0)  # words that did not change keep their sense

    def test_checker_asks_only_real_questions(self):
        qs = {q["t"]: q for q in check_tags.questions(self.t, self.lex)}
        self.assertEqual(set(qs), {"pesant", "seyait"})
        self.assertTrue(qs["seyait"]["sure"])
        self.assertFalse(qs["pesant"]["sure"])

    def test_disagreement_needs_two_votes_and_becomes_a_correction(self):
        def client(system, prompt):
            rows, n = [], 0
            for line in prompt.splitlines():
                if line.startswith("["):
                    n = int(line[1:line.index("]")])
                elif ("adjective" in line or "seoir" in line) and line.startswith("    "):
                    rows.append({"n": n, "r": int(line.split(":")[0])})
            return json.dumps({"answers": rows})
        cache = llm_senses.Cache(Path(self.tmp.name) / "c.jsonl")
        review, stats = check_tags.check(self.t, self.lex, client, cache=cache, label="m")
        self.assertEqual([(r["t"], r["l"], r["p"]) for r in review], [("pesant", "pesant", "ADJ"), ("seyait", "seoir", "VERB")])
        self.assertEqual(stats["requests"], 2)
        review[0]["ok"] = False
        fixes = {}
        self.assertEqual(check_tags.accept(self.t, self.lex, review, fixes), 1)
        self.assertEqual(fixes["x"][0]["m"], "Mood=Ind|Number=Sing|Person=3|Tense=Imp")

        # a model that always picks the first line contradicts itself when rotated
        fickle = lambda s, p: json.dumps({"answers": [{"n": n, "r": 0} for n in (1, 2)]})
        review, _ = check_tags.check(self.t, self.lex, fickle, cache=llm_senses.Cache(Path(self.tmp.name) / "d.jsonl"), label="n")
        self.assertNotIn("pesant", [r["t"] for r in review])


if __name__ == "__main__":
    unittest.main()
