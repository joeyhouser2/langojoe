import json
import tempfile
import unittest
from pathlib import Path

from pipeline import lexicon
from pipeline.analyze import DictionaryAnalyzer, NullAnalyzer
from pipeline.gutenberg import strip_boilerplate
from pipeline.library import manifest_entry
from pipeline.lexicon import Lexicon, tags_to_feats
from pipeline.normalize import apply_case, normalize_token
from pipeline.process_text import process, split_chapters
from pipeline.schema import validate
from pipeline.tokens import sentence_spans, tokenize


class NormalizeTests(unittest.TestCase):
    def test_french_dictionary_and_case(self):
        self.assertEqual(normalize_token("icy", "fr"), "ici")
        self.assertEqual(normalize_token("Foy", "fr"), "Foi")
        self.assertEqual(normalize_token("ESTOIT", "fr"), "ÉTAIT")
        self.assertEqual(normalize_token("avoit", "fr"), "avait")

    def test_long_s(self):
        self.assertEqual(normalize_token("ſont", "fr", era="modern"), "sont")

    def test_modern_era_leaves_words_alone(self):
        self.assertEqual(normalize_token("icy", "fr", era="modern"), "icy")

    def test_german_orthography(self):
        self.assertEqual(normalize_token("daß", "de"), "dass")
        self.assertEqual(normalize_token("Daß", "de"), "Dass")
        self.assertEqual(normalize_token("seyn", "de"), "sein")
        self.assertEqual(normalize_token("That", "de"), "Tat")

    def test_german_th_rule(self):
        self.assertEqual(normalize_token("Thür", "de"), "Tür")
        self.assertEqual(normalize_token("Theil", "de"), "Teil")
        self.assertEqual(normalize_token("Muth", "de"), "Mut")
        self.assertEqual(normalize_token("Thränen", "de"), "Tränen")

    def test_german_th_exceptions_untouched(self):
        for w in ["Theater", "Thema", "Goethe", "Luther", "Thomas", "Thron", "Ruth", "Methode"]:
            self.assertEqual(normalize_token(w, "de"), w, w)

    def test_extra_variants_lower_priority(self):
        self.assertEqual(normalize_token("foo", "fr", extra={"foo": "bar"}), "bar")
        self.assertEqual(normalize_token("icy", "fr", extra={"icy": "WRONG"}), "ici")

    def test_apply_case(self):
        self.assertEqual(apply_case("A", "x"), "X")  # single capital is title case
        self.assertEqual(apply_case("abc", "xyz"), "xyz")


class TokenTests(unittest.TestCase):
    def words(self, text, lang):
        return [t.text for t in tokenize(text, lang)]

    def test_french_elision(self):
        self.assertEqual(self.words("C’est l’homme qu’il a vu.", "fr"),
                         ["C’", "est", "l’", "homme", "qu’", "il", "a", "vu", "."])

    def test_french_special_words(self):
        self.assertEqual(self.words("aujourd’hui quelqu’un", "fr"), ["aujourd’hui", "quelqu’", "un"])

    def test_hyphenated(self):
        self.assertEqual(self.words("Thunder-ten-tronckh, dit-il", "fr"),
                         ["Thunder-ten-tronckh", ",", "dit-il"])

    def test_german_no_elision(self):
        self.assertEqual(self.words("Wie froh bin ich, daß ich weg bin!", "de"),
                         ["Wie", "froh", "bin", "ich", ",", "daß", "ich", "weg", "bin", "!"])

    def test_space_flags(self):
        toks = tokenize("l’homme est là.", "fr")
        self.assertEqual([t.space for t in toks], [False, True, True, False, False])

    def test_sentence_spans(self):
        toks = tokenize("Il dit non. Elle dit oui! « Bien », dit M. Dupont. Fin", "fr")
        spans = sentence_spans(toks)
        sents = [" ".join(t.text for t in toks[a:b]) for a, b in spans]
        self.assertEqual(len(sents), 4)
        self.assertTrue(sents[2].endswith("Dupont ."))
        self.assertEqual(spans[0][0], 0)
        self.assertEqual(spans[-1][1], len(toks))
        for (a1, b1), (a2, b2) in zip(spans, spans[1:]):
            self.assertEqual(b1, a2)  # contiguous, nothing dropped


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        lines = [
            {"word": "avoir", "pos": "verb", "senses": [{"glosses": ["to have"]}],
             "forms": [{"form": "avait", "tags": ["imperfect", "indicative", "singular", "third-person"]},
                       {"form": "table-tags", "tags": ["table-tags"]}],
             "etymology_text": "From Latin habere."},
            {"word": "ici", "pos": "adv", "senses": [{"glosses": ["here"]}]},
            {"word": "icy", "pos": "adv", "senses": [{"glosses": ["obsolete spelling of ici"],
                                                     "tags": ["obsolete"], "alt_of": [{"word": "ici"}]}]},
            {"word": "foi", "pos": "noun", "senses": [{"glosses": ["faith"]}]},
            {"word": "livre", "pos": "noun", "head_templates": [{"expansion": "livre m (plural livres)"}],
             "senses": [{"glosses": ["book"]}]},
            {"word": "livre", "pos": "noun", "head_templates": [{"expansion": "livre f (plural livres)"}],
             "senses": [{"glosses": ["pound"], "tags": ["historical"]}]},
            {"word": "il", "pos": "pron", "senses": [{"glosses": ["he, it"]}]},
            {"word": "le", "pos": "det", "senses": [{"glosses": ["the"]}]},
            {"word": "la", "pos": "det", "senses": [{"form_of": [{"word": "le"}], "glosses": ["feminine of le"],
                                                    "tags": ["feminine", "singular"]}]},
            {"word": "du", "pos": "contraction", "senses": [{"glosses": ["of the"]}]},
        ]
        jsonl = base / "fr.jsonl"
        jsonl.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        self.db = base / "fr.sqlite"
        self.counts = lexicon.build(jsonl, self.db, log=lambda *_: None)
        self.lex = Lexicon(self.db)

    def tearDown(self):
        self.lex.close()
        self.tmp.cleanup()

    def test_build_counts(self):
        by_hand = sum(1 for _, _, gloss, _ in lexicon.extra_words("fr") if gloss)
        self.assertEqual(self.counts["entries"] - by_hand, 8)
        self.assertEqual(self.counts["variants"], 1)

    def test_tags_to_feats(self):
        self.assertEqual(tags_to_feats(["imperfect", "indicative", "singular", "third-person", "x"]),
                         "Mood=Ind|Number=Sing|Person=3|Tense=Imp")

    def test_entry_lookup_and_fallback(self):
        e = self.lex.entry("avoir", "AUX")  # AUX falls back to verb entries
        self.assertEqual(e["glosses"], ["to have"])
        self.assertIn("Latin", e["etymology"])
        livre = self.lex.entry("livre", "NOUN")
        self.assertEqual(livre["glosses"], ["book", "pound"])
        self.assertEqual(livre["senses"][0]["tags"], ["masculine"])
        self.assertEqual(livre["senses"][1]["tags"], ["historical", "feminine"])
        self.assertIsNone(self.lex.entry("inconnu", "NOUN"))

    def test_lookup_form(self):
        self.assertEqual(self.lex.lookup_form("avait")[0],
                         ("avoir", "VERB", "Mood=Ind|Number=Sing|Person=3|Tense=Imp"))
        self.assertEqual(self.lex.lookup_form("la")[0][0], "le")
        self.assertEqual(self.lex.variants(), {"icy": "ici"})

    def test_process_end_to_end_dictionary(self):
        raw = "C’est icy le livre. Il avait foy du roy.\n\nSecond paragraphe."
        out = process(raw, lang="fr", text_id="t", title="T", author="A", era="historical",
                      analyzer=DictionaryAnalyzer(self.lex), lexicon=self.lex)
        self.assertEqual(validate(out), [])
        paras = out["chapters"][0]["paragraphs"]
        self.assertEqual(len(paras), 2)
        by_surface = {t["t"]: t for t in paras[0]}
        self.assertEqual(by_surface["icy"]["n"], "ici")
        self.assertEqual(by_surface["icy"]["l"], "ici")
        self.assertEqual(by_surface["avait"]["l"], "avoir")
        self.assertEqual(by_surface["foy"]["n"], "foi")
        self.assertEqual(by_surface["C’"]["l"], "ce")
        self.assertEqual([p["l"] for p in by_surface["du"]["parts"]], ["de", "le"])
        self.assertEqual(out["lexicon"]["ici|ADV"]["glosses"], ["here"])
        self.assertEqual(out["lexicon"]["avoir|VERB"]["etymology"], "From Latin habere.")

    def test_process_without_any_lexicon(self):
        out = process("Il avait un livre.", lang="fr", text_id="t", title="T", author="A",
                      analyzer=NullAnalyzer())
        self.assertEqual(validate(out), [])
        self.assertEqual(out["lexicon"]["avait|X"]["glosses"], [])

    def test_manifest_entry(self):
        out = process("Un. Deux.", lang="fr", text_id="t", title="T", author="A", analyzer=NullAnalyzer())
        m = manifest_entry(out)
        self.assertEqual((m["id"], m["chapters"], m["words"], m["form"]), ("t", 1, 2, "prose"))


class HelperTests(unittest.TestCase):
    def test_a_poem_named_after_its_first_line_keeps_the_line(self):
        text = "Mignonne\n\nMignonne\nQui ce matin\n\nOde\n\nLa nuit\n"
        self.assertEqual([(t, b.split()) for t, b in split_chapters(text, "^(Mignonne|Ode)$", "x")],
                         [("Mignonne", ["Mignonne", "Qui", "ce", "matin"]), ("Ode", ["La", "nuit"])])

    def test_split_chapters(self):
        text = "CHAPITRE I\nun deux\n\nCHAPITRE II\ntrois\n"
        ch = split_chapters(text, r"^CHAPITRE [IVX]+$", "Titre")
        self.assertEqual([c[0] for c in ch], ["CHAPITRE I", "CHAPITRE II"])
        self.assertIn("trois", ch[1][1])
        self.assertEqual(split_chapters(text, None, "Titre")[0][0], "Titre")
        self.assertEqual(split_chapters(text, r"^NOPE$", "Titre")[0][0], "Titre")

    def test_strip_gutenberg(self):
        raw = "junk\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\nBody text\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\nlicense"
        self.assertEqual(strip_boilerplate(raw), "Body text\n")

    def test_validate_catches_problems(self):
        bad = {"id": "x", "title": "t", "author": "a", "lang": "fr", "era": "modern",
               "chapters": [{"title": "c", "paragraphs": [[{"t": "mot", "p": "NOUN", "l": "mot"}]]}],
               "lexicon": {}}
        self.assertTrue(any("no lexicon entry" in e for e in validate(bad)))


class SampleDataTests(unittest.TestCase):
    def test_shipped_samples_validate(self):
        for f in (Path(__file__).resolve().parent.parent / "data" / "texts").glob("*.json"):
            self.assertEqual(validate(json.loads(f.read_text(encoding="utf-8"))), [], f.name)


if __name__ == "__main__":
    unittest.main()
