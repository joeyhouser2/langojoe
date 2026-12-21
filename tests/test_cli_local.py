import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_local_llm import FakeServer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, "-m", *args], cwd=ROOT, capture_output=True, text=True, timeout=120)


def always_first(body):
    prompt = body["messages"][1]["content"]
    return json.dumps({"answers": [{"n": int(n), "sense": 0} for n in re.findall(r'\[(\d+)\] "', prompt)]})


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.file = self.dir / "montaigne.json"
        shutil.copy(ROOT / "data" / "texts" / "montaigne-au-lecteur.json", self.file)
        self.srv = FakeServer(models=("tiny-model",), reply=always_first)

    def tearDown(self):
        self.srv.close()
        self.tmp.cleanup()

    def tokens(self):
        t = json.loads(self.file.read_text(encoding="utf-8"))
        return t, {tok["t"]: tok for p in t["chapters"][0]["paragraphs"] for tok in p}

    def test_enrich_with_local_backend_protects_rules_and_records_the_model(self):
        r = run("pipeline.enrich_senses", str(self.file), "--llm", "--backend", "local", "--votes", "1",
                "--local-url", self.srv.url, "--cache", str(self.dir / "c.jsonl"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("local:tiny-model", r.stdout)
        text, toks = self.tokens()
        self.assertEqual(toks["proposé"]["k"], 1)          # reflexive rule beat the model's "0"
        self.assertEqual(toks["proposé"]["kw"], ["reflexive"])
        self.assertEqual(toks["fin"]["k"], 0)              # no rule decided it: the model's answer applies
        self.assertEqual(toks["fin"]["kw"], ["context"])
        self.assertIn("senses:rules+llm", text["annotation"])
        self.assertIn("llm:local:tiny-model", text["annotation"])
        self.assertGreaterEqual(len(self.srv.requests), 1)
        self.assertTrue(all(len(req["messages"][1]["content"]) > 100 for req in self.srv.requests))

    def test_default_two_votes_make_a_position_biased_model_decline(self):
        r = run("pipeline.enrich_senses", str(self.file), "--llm", "--backend", "local",
                "--local-url", self.srv.url, "--cache", str(self.dir / "c.jsonl"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("undecided", r.stdout)
        text, toks = self.tokens()
        self.assertNotIn("k", toks["fin"])               # the model flip-flopped, so nothing was claimed
        self.assertEqual(toks["proposé"]["k"], 1)        # the rule's decision is untouched
        self.assertIn("llm:local:tiny-model[votes=2]", text["annotation"])
        self.assertEqual(len(self.srv.requests) % 2, 0)  # every question asked twice

    def test_second_run_is_served_from_cache(self):
        args = ("pipeline.enrich_senses", str(self.file), "--llm", "--backend", "local",
                "--local-url", self.srv.url, "--cache", str(self.dir / "c.jsonl"))
        run(*args)
        n = len(self.srv.requests)
        r = run(*args)
        self.assertEqual(len(self.srv.requests), n)
        self.assertIn("0 requests", r.stdout)

    def test_dry_run_needs_no_model_and_calls_nothing(self):
        r = run("pipeline.enrich_senses", str(self.file), "--llm", "--backend", "local",
                "--local-url", self.srv.url, "--dry-run", "--cache", str(self.dir / "c.jsonl"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dry run", r.stdout)
        self.assertEqual(self.srv.requests, [])

    def test_missing_server_exits_with_a_clear_message(self):
        r = run("pipeline.enrich_senses", str(self.file), "--llm", "--backend", "local",
                "--local-url", "http://127.0.0.1:1", "--cache", str(self.dir / "c.jsonl"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not reach", r.stderr)

    def test_llm_eval_cli_reports_accuracy(self):
        r = run("pipeline.llm_eval", "--backend", "local", "--local-url", self.srv.url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/17 correct", r.stdout)
        self.assertIn("Verdict: weak", r.stdout)  # a model that always answers 0 is weak

    def test_process_text_with_local_backend(self):
        raw = self.dir / "t.txt"
        raw.write_text("Il avait un livre et une fin.\n", encoding="utf-8")
        data = self.dir / "data"
        r = run("pipeline.process_text", "--lang", "fr", "--input", str(raw), "--id", "t", "--title", "T",
                "--author", "A", "--analyzer", "none", "--data-dir", str(data),
                "--llm-senses", "--backend", "local", "--local-url", self.srv.url)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((data / "texts" / "t.json").read_text(encoding="utf-8"))
        self.assertIn("llm:local:tiny-model", out["annotation"])


if __name__ == "__main__":
    unittest.main()
