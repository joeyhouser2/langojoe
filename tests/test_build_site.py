import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_site  # noqa: E402


class SplitTextTest(unittest.TestCase):
    def test_each_chapter_gets_only_the_entries_it_uses(self):
        text = {
            "id": "t", "title": "T", "lang": "de", "form": "prose",
            "lexicon": {"a|NOUN": {"g": 1}, "b|VERB": {"g": 2}, "in|ADP": {}, "der|DET": {}, "unused|X": {}},
            "chapters": [
                {"title": "Eins", "paragraphs": [[{"t": "A", "l": "a", "p": "NOUN"}, {"t": ".", "p": "PUNCT"}]]},
                {"title": "Zwei", "paragraphs": [[{"t": "ins", "l": "in", "p": "ADP",
                                                   "parts": [{"l": "in", "p": "ADP"}, {"l": "der", "p": "DET"}]},
                                                  {"t": "b", "l": "b", "p": "VERB"}]]},
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(build_site.split_text(text, Path(d)), "t")
            folder = Path(d) / "t"
            index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
            self.assertTrue(index["split"])
            self.assertEqual(index["chapters"], [{"title": "Eins"}, {"title": "Zwei"}])
            self.assertNotIn("lexicon", index)
            one = json.loads((folder / "0.json").read_text(encoding="utf-8"))
            two = json.loads((folder / "1.json").read_text(encoding="utf-8"))
            self.assertEqual(set(one["lexicon"]), {"a|NOUN"})
            self.assertEqual(set(two["lexicon"]), {"in|ADP", "der|DET", "b|VERB"})
            self.assertEqual(two["paragraphs"], text["chapters"][1]["paragraphs"])


    def test_site_settings_name_real_texts(self):
        """Every text data/site.json hides or renames exists, and part names are singular/plural pairs."""
        site = build_site.load_site_settings()
        ids = {t["id"] for t in json.loads((build_site.ROOT / "data" / "library.json").read_text(encoding="utf-8"))["texts"]}
        self.assertLessEqual(site["hidden"], ids)
        self.assertLessEqual(set(site["parts"]), ids)
        self.assertNotIn("montaigne-au-lecteur", site["hidden"])  # the How to use page links to it
        for names in site["parts"].values():
            self.assertEqual(len(names), 2)


if __name__ == "__main__":
    unittest.main()
