"""Regression tests for problems found by running the pipeline on real Wiktionary data.

Wiktionary's "archaic variant" entries are noisy: living words are listed as old spellings,
abbreviations and glosses appear as targets. Each case below was seen in Faust or Candide.
"""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import lexicon
from pipeline.lexicon import Lexicon, clean_variant_target
from pipeline.process_text import wants_lexicon_entry


def _entry(word, pos, gloss, **kw):
    return {"word": word, "pos": pos, "senses": [{"glosses": [gloss], **kw.pop("sense", {})}], **kw}


def _alt(word, pos, target, *tags):
    return {"word": word, "pos": pos,
            "senses": [{"glosses": ["old spelling of " + target], "tags": ["alt-of", *tags],
                        "alt_of": [{"word": target}]}]}


class CleanTargetTests(unittest.TestCase):
    def test_gloss_is_trimmed_to_the_word(self):
        self.assertEqual(
            clean_variant_target("gewiss which was deprecated in the spelling reform", ["archaic"]),
            "gewiss")

    def test_phrases_and_abbreviations_are_rejected(self):
        self.assertIsNone(clean_variant_target("inoffizieller Mitarbeiter", ["historical"]))
        self.assertIsNone(clean_variant_target("compagnie maritime", ["obsolete"]))
        self.assertIsNone(clean_variant_target("wurde", ["abbreviation", "archaic"]))

    def test_plain_word_passes(self):
        self.assertEqual(clean_variant_target("dass", ["obsolete"]), "dass")


class VariantFilterTests(unittest.TestCase):
    def setUp(self):
        rows = [
            _entry("dass", "conj", "that"),
            _entry("das", "pron", "that"),
            _entry("Ferne", "noun", "distance"),
            _entry("wagen", "verb", "to dare"),
            _entry("werden", "verb", "to become"),
            _entry("Waage", "noun", "scales"),
            _entry("pouvoir", "verb", "can"),
            _entry("eng", "adj", "narrow"),
            _alt("daß", "conj", "dass", "obsolete"),
            _alt("das", "pron", "dass", "obsolete"),          # living word
            _alt("ferne", "adj", "fern", "dated"),             # headword (capitalised noun)
            _alt("enge", "adj", "eng", "archaic"),             # plain inflection of its target
            _alt("wage", "noun", "waage", "archaic"),          # current form of another verb
            _alt("ward", "verb", "wurde", "archaic"),
            _alt("peut", "verb", "put", "obsolete"),
        ]
        rows += [
            {"word": "wagen", "pos": "verb", "senses": [{"glosses": ["to dare"]}],
             "forms": [{"form": "wage", "tags": ["present", "first-person", "singular"]}]},
            {"word": "werden", "pos": "verb", "senses": [{"glosses": ["to become"]}],
             "forms": [{"form": "ward", "tags": ["archaic", "preterite"]},
                       {"form": "wurde", "tags": ["preterite"]}]},
            {"word": "pouvoir", "pos": "verb", "senses": [{"glosses": ["can"]}],
             "forms": [{"form": "peut", "tags": ["indicative", "present", "third-person"]}]},
        ]
        self.tmp = tempfile.TemporaryDirectory()
        src = Path(self.tmp.name) / "x.jsonl"
        src.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        db = Path(self.tmp.name) / "x.sqlite"
        lexicon.build(src, db, log=lambda *_: None)
        self.lex = Lexicon(db)
        self.variants = self.lex.variants()

    def tearDown(self):
        self.lex.close()
        self.tmp.cleanup()

    def test_real_archaic_spelling_is_kept(self):
        self.assertEqual(self.variants.get("daß"), "dass")
        self.assertEqual(self.variants.get("ward"), "wurde")

    def test_living_headwords_are_never_rewritten(self):
        self.assertNotIn("das", self.variants)
        self.assertNotIn("ferne", self.variants)

    def test_inflected_forms_are_never_rewritten(self):
        self.assertNotIn("enge", self.variants)   # eng + e
        self.assertNotIn("wage", self.variants)   # form of wagen, not an old Waage
        self.assertNotIn("peut", self.variants)   # form of pouvoir, not an old put


class LemmaRepairTests(unittest.TestCase):
    def setUp(self):
        rows = [
            _entry("dass", "conj", "that"),
            _entry("ziehen", "verb", "to pull"),
            _entry("dire", "verb", "to say"),
            _entry("il", "pron", "he"),
            {"word": "ziehen", "pos": "verb", "senses": [{"glosses": ["to pull"]}],
             "forms": [{"form": "zieht", "tags": ["present"]}]},
            {"word": "dire", "pos": "verb", "senses": [{"glosses": ["to say"]}],
             "forms": [{"form": "dit", "tags": ["present"]}]},
            {"word": "eux", "pos": "pron", "senses": [{"glosses": ["them"], "form_of": [{"word": "il"}]}]},
        ]
        self.tmp = tempfile.TemporaryDirectory()
        src = Path(self.tmp.name) / "x.jsonl"
        src.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        db = Path(self.tmp.name) / "x.sqlite"
        lexicon.build(src, db, log=lambda *_: None)
        self.lex = Lexicon(db)

    def tearDown(self):
        self.lex.close()
        self.tmp.cleanup()

    def test_pipe_separated_candidates_pick_the_known_one(self):
        self.assertEqual(self.lex.repair_lemma("zeihen|ziehen", "VERB", "zieht"), "ziehen")

    def test_old_spelling_lemma_uses_the_modern_headword(self):
        self.assertEqual(self.lex.repair_lemma("daß", "SCONJ", "Dass"), "dass")

    def test_unknown_lemma_falls_back_to_the_printed_form(self):
        self.assertEqual(self.lex.repair_lemma("ziehnen", "VERB", "zieht"), "ziehen")
        self.assertEqual(self.lex.repair_lemma("", "VERB", "dit"), "dire")

    def test_poetic_hn_contraction(self):
        self.assertEqual(self.lex.repair_lemma("ziehnen", "VERB", "ziehn"), "ziehen")

    def test_nothing_known_keeps_the_tagger_lemma(self):
        self.assertEqual(self.lex.repair_lemma("Cunégonde", "PROPN", "Cunégonde"), "Cunégonde")


class NumeralEntryTests(unittest.TestCase):
    def test_spelled_numbers_get_entries(self):
        self.assertTrue(wants_lexicon_entry("deux", "NUM"))
        self.assertTrue(wants_lexicon_entry("vingt-quatre", "NUM"))

    def test_digits_and_roman_numerals_do_not(self):
        self.assertFalse(wants_lexicon_entry("XV", "NUM"))
        self.assertFalse(wants_lexicon_entry("1759", "NUM"))
        self.assertFalse(wants_lexicon_entry(".", "PUNCT"))



class DryRunNeedsNoKeyTests(unittest.TestCase):
    def test_dry_run_works_without_an_api_key(self):
        import os
        import subprocess
        import sys
        root = Path(__file__).resolve().parent.parent
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [sys.executable, "-m", "pipeline.enrich_senses",
                 str(root / "data" / "texts" / "sample-abendlied.json"),
                 "--llm", "--dry-run", "--cache", str(Path(tmp) / "c.jsonl")],
                cwd=root, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertIn("dry run", res.stdout)


class FrenchTaggerRepairTests(unittest.TestCase):
    def setUp(self):
        rows = [
            _entry("maître", "noun", "master"),
            _entry("maîtresse", "noun", "mistress"),
            _entry("tout", "det", "all"),
            _entry("tout", "noun", "whole"),
            _entry("tout", "adv", "totally"),
        ]
        self.tmp = tempfile.TemporaryDirectory()
        src = Path(self.tmp.name) / "x.jsonl"
        src.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        db = Path(self.tmp.name) / "x.sqlite"
        lexicon.build(src, db, log=lambda *_: None)
        self.lex = Lexicon(db)

    def tearDown(self):
        self.lex.close()
        self.tmp.cleanup()

    def test_form_with_its_own_entry_beats_the_masculine_lemma(self):
        self.assertEqual(self.lex.repair_lemma("maître", "NOUN", "maîtresse"), "maîtresse")
        self.assertEqual(self.lex.repair_lemma("maître", "NOUN", "maîtres"), "maître")

    def test_missing_adjective_entry_borrows_the_determiner(self):
        self.assertEqual(self.lex.entry("tout", "ADJ")["glosses"], ["all"])

    def test_ne_point_is_an_adverb(self):
        from pipeline.analyze import Analysis
        from pipeline.process_text import fix_french_negation
        words = ["ne", "pourrions-nous", "point", "déjeuner"]
        an = [Analysis("ne", "PART"), Analysis("pouvoir", "VERB"),
              Analysis("point", "NOUN"), Analysis("déjeuner", "VERB")]
        fix_french_negation(words, an)
        self.assertEqual(an[2].upos, "ADV")
        words = ["ne", "voir", "un", "point"]
        an = [Analysis("ne", "PART"), Analysis("voir", "VERB"),
              Analysis("un", "DET"), Analysis("point", "NOUN")]
        fix_french_negation(words, an)
        self.assertEqual(an[3].upos, "NOUN")


if __name__ == "__main__":
    unittest.main()
