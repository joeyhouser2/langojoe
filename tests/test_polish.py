"""Polish: split endings, dictionary forms, old spellings, dictionary wording."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import lexicon, llm_senses, polish, translate  # noqa: E402
from pipeline.analyze import Analysis  # noqa: E402


def entry(word, pos, gloss, *forms, tags=()):
    return {"word": word, "pos": pos, "senses": [{"glosses": [gloss], "tags": list(tags)}],
            "forms": [{"form": f, "tags": t.split()} for f, t in forms]}


ENTRIES = [
    entry("zrobić", "verb", "to do", ("zrobiłem", "first-person masculine past singular"),
          ("zrobił", "third-person masculine past singular")),
    entry("ale", "conj", "but"), entry("nie", "particle", "not"), entry("dom", "noun", "house"),
    entry("mieć", "verb", "to have", ("ma", "third-person present singular")),
    entry("dobry", "adj", "good", ("dobrym", "instrumental masculine singular"), ("dobrymi", "instrumental plural")),
    entry("łóżeczko", "noun", "cot", ("łóżeczku", "locative neuter singular")),
    entry("mysz", "noun", "mouse (rodent)"),
    {"word": "myszka", "pos": "noun", "senses": [
        {"glosses": ["diminutive of mysz"], "tags": ["diminutive", "form-of"], "form_of": [{"word": "mysz"}]},
        {"glosses": ["rude word"], "tags": ["slang"]}]},
    entry("i/languages M to Z", "conj", "and"),
    {"word": "w", "pos": "prep", "senses": [{"glosses": ["denotes inessive position; in, at"]},
                                             {"glosses": ["denotes illative movement; into"]}]},
]


class FakeTagger:
    """Tags every piece it is given the same way and records what it saw."""
    def __init__(self, **tags):
        self.tags, self.seen = tags, []

    def analyze(self, sentences, lang):
        self.seen += [list(s) for s in sentences]
        return [[Analysis(*self.tags.get(w, (w.lower(), "X", ""))) for w in s] for s in sentences]


class TestPolish(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        (d / "pl.jsonl").write_text("\n".join(json.dumps(e) for e in ENTRIES), encoding="utf-8")
        (d / "extra").mkdir()
        (d / "extra" / "pl.txt").write_text("# note\nimćpan|noun|the honourable gentleman|imćpana\n"
                                            "wojska|noun|the Wojski's wife|wojskiej -\n", encoding="utf-8")
        with mock.patch.object(lexicon, "EXTRA_DIR", d / "extra"):
            lexicon.build(d / "pl.jsonl", d / "pl.sqlite", log=lambda *_: None)
        cls.lex = lexicon.Lexicon(d / "pl.sqlite")

    @classmethod
    def tearDownClass(cls):
        cls.lex.close()
        cls.dir.cleanup()

    def test_split(self):
        self.assertEqual(polish.split("zrobiłem", self.lex), ("verb", ["zrobił", "em"]))
        self.assertEqual(polish.split("zrobiłby", self.lex), ("verb", ["zrobił", "by"]))
        self.assertEqual(polish.split("alem", self.lex), ("clitic", ["ale", "m"]))
        self.assertEqual(polish.split("gdybyś", self.lex), ("clitic", ["gdyby", "ś"]))
        self.assertEqual(polish.split("nie ma", self.lex), ("phrase", ["nie", "ma"]))
        self.assertIsNone(polish.split("dom", self.lex))
        self.assertIsNone(polish.split("dobrem", self.lex))  # old dobrym, not dobre + m

    def test_verb_ending_gives_person_and_tense(self):
        tagger = FakeTagger(zrobił=("zrobić", "VERB", "Gender=Masc|Number=Sing|Person=3|Tense=Past"))
        [[an]] = polish.analyze(tagger, [["zrobiłem"]], "pl", self.lex)
        self.assertEqual(tagger.seen, [["zrobił", "em"]])
        self.assertEqual((an.lemma, an.upos), ("zrobić", "VERB"))
        for f in ("Person=1", "Number=Sing", "Tense=Past", "Mood=Ind"):
            self.assertIn(f, an.feats.split("|"))
        [[an]] = polish.analyze(tagger, [["zrobiłby"]], "pl", self.lex)
        self.assertIn("Mood=Cnd", an.feats)
        self.assertNotIn("Tense", an.feats)

    def test_two_words_in_one_keep_both(self):
        [[a, b]] = polish.analyze(FakeTagger(ale=("ale", "CCONJ", ""), nie=("nie", "PART", ""), ma=("mieć", "VERB", "")),
                                  [["alem", "nie ma"]], "pl", self.lex)
        self.assertEqual([p[0] for p in a.parts], ["ale", "być"])
        self.assertEqual([p[0] for p in b.parts], ["nie", "mieć"])

    def test_dictionary_corrects_the_lemma(self):
        self.assertEqual(polish.pick_lemma("łóżeczku", "łóżeczek", "NOUN", "Case=Loc", self.lex), "łóżeczko")
        self.assertEqual(polish.pick_lemma("ze", "ze", "ADP", "", self.lex), "z")

    def test_old_spellings(self):
        self.assertEqual(polish.old_spellings(["dobremi", "dobrem", "dom", "zrobiłem", "nieznane"], self.lex),
                         {"dobremi": "dobrymi", "dobrem": "dobrym"})

    def test_dictionary_wording(self):
        senses = self.lex.entry("w", "ADP")["senses"]
        self.assertEqual(senses[0]["g"], "in, at (being in a place)")
        self.assertIn("with-locative", senses[0]["tags"])
        self.assertIn("with-accusative", senses[1]["tags"])
        self.assertEqual(self.lex.entry("myszka", "NOUN")["glosses"], ["diminutive of mysz: mouse"])
        self.assertEqual(self.lex.entry("i", "CCONJ")["glosses"], ["and"])

    def test_words_written_by_hand(self):
        self.assertEqual(self.lex.entry("imćpan", "NOUN")["glosses"], ["the honourable gentleman"])
        self.assertEqual(polish._by_hand(self.lex, "Imćpana"), ("imćpan", "NOUN"))
        self.assertEqual(polish._by_hand(self.lex, "wojskiej"), ("wojska", "NOUN"))
        self.assertIsNone(polish._by_hand(self.lex, "wojska"))  # "armies", a form of wojsko

    def test_long_verse_paragraph_is_cut_at_sentence_ends(self):
        para = []
        for n in range(1, 31):
            para += [{"t": "słowo", "l": "słowo", "s": True}, {"t": "." if n % 6 == 0 else ","}, {"t": "\n", "p": "BR"}]
        para.pop()
        cuts = translate.split_verse(para, 0, len(para))
        self.assertEqual((cuts[0][0], cuts[-1][1]), (0, len(para)))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(cuts, cuts[1:])))
        texts = [translate.unit_text(para, a, b).split("\n") for a, b in cuts]
        self.assertEqual(sum(map(len, texts)), 30)
        self.assertGreater(len(cuts), 1)
        self.assertTrue(all(t[-1].endswith(".") and len(t) <= 14 for t in texts))

    def test_only_polish_changes_the_instructions(self):
        system = "You read French and German."
        self.assertEqual(llm_senses.system_for(system, "fr"), system)
        self.assertEqual(llm_senses.system_for(system, "pl"), "You read Polish.")


if __name__ == "__main__":
    unittest.main()
