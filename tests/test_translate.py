"""The English translation step: units, requests, parsing and how the build attaches the English."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from pipeline import llm_senses, translate  # noqa: E402
import build_site  # noqa: E402


def tok(t, s=True, p="NOUN"):
    return {"t": t, "s": s, "l": t.lower(), "p": p}


def punct(t, s=True):
    return {"t": t, "s": s, "p": "PUNCT"}


PROSE = {
    "id": "t", "title": "Fables", "author": "Ésope", "lang": "fr", "year": 1927, "form": "prose", "lexicon": {},
    "chapters": [
        {"title": "Le Renard", "paragraphs": [
            [tok("Un"), tok("renard", False), punct(".", True), tok("Il"), tok("part", False), punct(".", False)],
        ]},
        {"title": "Le Loup", "paragraphs": [[tok("Un"), tok("loup", False), punct("!", False)]]},
    ],
}


class FakeModel:
    """Answers every request with one English string per numbered unit; counts calls."""

    def __init__(self, wrong_count_first=False):
        self.calls = 0
        self.wrong = wrong_count_first

    def __call__(self, system, prompt):
        self.calls += 1
        lines = [l for l in prompt.splitlines() if l[:1].isdigit() and ". " in l]
        n = len(lines)
        if self.wrong and n > 1:
            n -= 1
        return json.dumps({"translations": [f"EN {i}" for i in range(n)]})


class TranslateTest(unittest.TestCase):
    def test_units_follow_sentences_in_prose(self):
        units = translate.units(PROSE)
        self.assertEqual([(u[0], u[1], u[2], u[3]) for u in units], [(0, 0, 0, 3), (0, 0, 3, 6), (1, 0, 0, 3)])
        self.assertEqual(units[0][4], "Un renard.")

    def test_an_abbreviated_title_does_not_end_a_unit(self):
        para = [tok("Voici"), tok("M", False), punct("."), tok("Seguin", False), punct(".")]
        self.assertEqual(llm_senses._unit_ranges(para, False), [(0, 5)])

    def test_verse_units_are_stanzas_with_line_breaks(self):
        poem = dict(PROSE, form="poem", chapters=[{"title": "x", "paragraphs": [
            [tok("Vogel"), tok("singt", False), {"t": "", "p": "BR"}, tok("Kind"), tok("lacht", False)]]}])
        units = translate.units(poem)
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0][4], "Vogel singt\nKind lacht")

    def test_batches_never_cross_chapters(self):
        groups = translate.batches(translate.units(PROSE))
        self.assertEqual([len(g) for g in groups], [2, 1])

    def test_parse_needs_exactly_one_string_per_unit(self):
        self.assertEqual(translate.parse('{"translations": ["a", "b"]}', 2), ["a", "b"])
        self.assertIsNone(translate.parse('{"translations": ["a"]}', 2))
        self.assertIsNone(translate.parse("no json", 1))
        self.assertIsNone(translate.parse('{"translations": ["a", ""]}', 2))

    def test_translate_aligns_units_and_uses_the_cache(self):
        with tempfile.TemporaryDirectory() as d:
            cache = llm_senses.Cache(Path(d) / "c.jsonl")
            model = FakeModel()
            tr, stats = translate.translate(PROSE, model, cache=cache, label="fake", log=lambda *_: None)
            self.assertEqual(stats["done"], 3)
            self.assertEqual(tr["chapters"][0]["paragraphs"][0]["u"], [[0, 3, "EN 0"], [3, 6, "EN 1"]])
            calls = model.calls
            tr2, stats2 = translate.translate(PROSE, model, cache=llm_senses.Cache(Path(d) / "c.jsonl"),
                                              label="fake", log=lambda *_: None)
            self.assertEqual(model.calls, calls)  # all from cache
            self.assertEqual(tr2, tr)

    def test_wrong_count_falls_back_to_one_unit_at_a_time(self):
        with tempfile.TemporaryDirectory() as d:
            tr, stats = translate.translate(PROSE, FakeModel(wrong_count_first=True),
                                            cache=llm_senses.Cache(Path(d) / "c.jsonl"), label="f", log=lambda *_: None)
            self.assertEqual(stats["done"], 3)
            self.assertEqual(stats["failed"], 0)

    def test_build_attaches_english_only_to_unchanged_paragraphs(self):
        with tempfile.TemporaryDirectory() as d:
            tr, _ = translate.translate(PROSE, FakeModel(), cache=llm_senses.Cache(Path(d) / "c.jsonl"),
                                        label="f", log=lambda *_: None)
        self.assertEqual(build_site.para_hash(PROSE["chapters"][0]["paragraphs"][0]),
                         translate.para_hash(PROSE["chapters"][0]["paragraphs"][0]))
        self.assertEqual(build_site.english_for(PROSE, tr, 0), [[[0, 3, "EN 0"], [3, 6, "EN 1"]]])
        changed = json.loads(json.dumps(PROSE))
        changed["chapters"][0]["paragraphs"][0][1]["t"] = "loup"
        self.assertIsNone(build_site.english_for(changed, tr, 0))
        with tempfile.TemporaryDirectory() as d:
            build_site.split_text(PROSE, Path(d), tr)
            one = json.loads((Path(d) / "t" / "1.json").read_text(encoding="utf-8"))
            self.assertEqual(one["en"], [[[0, 3, "EN 0"]]])
            index = json.loads((Path(d) / "t" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["english"], "f")

    def test_cut_off_answers_are_not_accepted(self):
        source = "« Ei was, du Rotkopf,« sagte der Esel, »zieh lieber mit uns fort, wir gehen nach Bremen."
        self.assertTrue(translate.cut_off(source, "Well, you redhead,"))
        self.assertFalse(translate.cut_off(source, "Well, you redhead, said the donkey, come away with us to Bremen."))
        self.assertFalse(translate.cut_off("« Hé !", "Hey"))

    def test_corrected_lines_replace_only_their_unit(self):
        with tempfile.TemporaryDirectory() as d:
            tr, _ = translate.translate(PROSE, FakeModel(), cache=llm_senses.Cache(Path(d) / "c.jsonl"),
                                        label="f", log=lambda *_: None)
        h = tr["chapters"][0]["paragraphs"][0]["h"]
        fixes = [{"h": h, "a": 3, "b": 6, "en": "It leaves."}, {"h": "gone", "a": 0, "b": 3, "en": "No."}]
        self.assertEqual(translate.apply_fixes(tr, fixes), 1)
        self.assertEqual([u[2] for u in tr["chapters"][0]["paragraphs"][0]["u"]], ["EN 0", "It leaves."])

    def test_every_stored_fix_is_in_the_translations(self):
        for tid, fixes in translate.load_fixes().items():
            tr = json.loads((translate.OUT_DIR / f"{tid}.json").read_text(encoding="utf-8"))
            have = {(p["h"], u[0], u[1]): u[2] for c in tr["chapters"] for p in c["paragraphs"] for u in p["u"]}
            for f in fixes:
                self.assertEqual(have.get((f["h"], f["a"], f["b"])), f["en"], tid)


if __name__ == "__main__":
    unittest.main()
