import json
import re
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pipeline import llm_eval, llm_senses
from pipeline.llm_senses import Item, LLMError


class FakeServer:
    """A stand-in for Ollama / LM Studio: /v1/models and /v1/chat/completions on loopback."""

    def __init__(self, models=("qwen-test",), reply=None, reject_json_mode=False,
                 ollama=False, reject_think=False, thinking_text=""):
        self.models = list(models)
        self.reply = reply or (lambda body: "[]")
        self.reject_json_mode = reject_json_mode
        self.ollama = ollama
        self.reject_think = reject_think
        self.thinking_text = thinking_text
        self.requests = []
        self.paths = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/v1/models":
                    self._send(200, {"data": [{"id": m} for m in outer.models]})
                elif self.path == "/api/tags" and outer.ollama:
                    self._send(200, {"models": [{"name": m} for m in outer.models]})
                else:
                    self._send(404, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.requests.append(body)
                outer.paths.append(self.path)
                if self.path == "/api/chat":
                    if outer.reject_think and "think" in body:
                        self._send(400, {"error": "think not supported"})
                        return
                    self._send(200, {"message": {"role": "assistant", "content": outer.reply(body),
                                                 "thinking": outer.thinking_text}})
                    return
                if outer.reject_json_mode and "response_format" in body:
                    self._send(400, {"error": "response_format not supported"})
                    return
                msg = {"content": outer.reply(body)}
                if outer.thinking_text:
                    msg["reasoning_content"] = outer.thinking_text
                self._send(200, {"choices": [{"message": msg}]})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def S(g, *tags):
    return {"g": g, "tags": list(tags)}


class LocalClientTests(unittest.TestCase):
    def setUp(self):
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.close()

    def serve(self, **kw):
        s = FakeServer(**kw)
        self.servers.append(s)
        return s

    def test_request_shape(self):
        srv = self.serve(reply=lambda b: '{"answers": []}')
        call = llm_senses.local_client(srv.url, "qwen-test")
        self.assertEqual(call("SYS", "PROMPT"), '{"answers": []}')
        body = srv.requests[0]
        self.assertEqual(body["model"], "qwen-test")
        self.assertEqual(body["temperature"], 0.2)  # not greedy: Qwen advises against it
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(body["messages"], [{"role": "system", "content": "SYS"}, {"role": "user", "content": "PROMPT"}])
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertFalse(body["stream"])

    def test_falls_back_when_server_rejects_json_mode(self):
        srv = self.serve(reject_json_mode=True, reply=lambda b: "[]")
        call = llm_senses.local_client(srv.url, "m")
        self.assertEqual(call("s", "p"), "[]")
        self.assertEqual(["response_format" in r for r in srv.requests], [True, False])
        call("s", "again")  # remembers: no second rejected attempt
        self.assertEqual(["response_format" in r for r in srv.requests], [True, False, False])

    def test_unreachable_server_gives_a_helpful_error(self):
        srv = self.serve()
        url = srv.url
        srv.close()
        self.servers.remove(srv)
        with self.assertRaises(LLMError) as cm:
            llm_senses.local_client(url, "m", timeout=2)("s", "p")
        self.assertIn("Is it running", str(cm.exception))

    def test_model_listing_skips_embedding_models(self):
        srv = self.serve(models=("nomic-embed-text", "qwen-test"))
        self.assertEqual(llm_senses.list_local_models(srv.url), ["qwen-test"])

    def test_resolve_single_model_and_explicit_model(self):
        srv = self.serve(models=("only-one",))
        self.assertEqual(llm_senses.resolve_local(srv.url), (srv.url, "only-one"))
        self.assertEqual(llm_senses.resolve_local(srv.url, "other"), (srv.url, "other"))

    def test_resolve_several_models_asks_the_user_to_choose(self):
        srv = self.serve(models=("a", "b"))
        with self.assertRaises(LLMError) as cm:
            llm_senses.resolve_local(srv.url)
        self.assertIn("a, b", str(cm.exception))

    def test_detect_local_scans_known_ports(self):
        srv = self.serve(models=("m",))
        old = llm_senses.LOCAL_PORTS
        llm_senses.LOCAL_PORTS = (1, srv.port)  # port 1 is closed
        try:
            self.assertEqual(llm_senses.detect_local(timeout=1), (srv.url, ["m"]))
            llm_senses.LOCAL_PORTS = (1,)
            self.assertIsNone(llm_senses.detect_local(timeout=1))
            with self.assertRaises(LLMError) as cm:
                llm_senses.resolve_local()
            self.assertIn("No local model server", str(cm.exception))
        finally:
            llm_senses.LOCAL_PORTS = old

    def test_make_settings_local_uses_strict_small_model_defaults(self):
        srv = self.serve(models=("tiny",))
        st = llm_senses.make_settings("local", local_url=srv.url)
        self.assertEqual(st.label, "local:tiny[votes=2]")
        self.assertFalse(st.allow_gloss)
        self.assertTrue(st.as_object)
        self.assertTrue(st.protect_rules)
        self.assertEqual((st.max_items, st.votes), (8, 2))
        self.assertEqual(llm_senses.make_settings("local", local_url=srv.url, max_items=3).max_items, 3)
        one = llm_senses.make_settings("local", local_url=srv.url, votes=1)
        self.assertEqual((one.votes, one.label), (1, "local:tiny"))


class ThinkingControlTests(unittest.TestCase):
    def setUp(self):
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.close()

    def serve(self, **kw):
        s = FakeServer(**kw)
        self.servers.append(s)
        return s

    def test_openai_route_reasoning_levels(self):
        srv = self.serve()
        for level, expected in [("off", {"enable_thinking": False}),
                                ("low", {"enable_thinking": True, "reasoning_effort": "low"}),
                                ("xhigh", {"enable_thinking": True, "reasoning_effort": "xhigh"})]:
            srv.requests.clear()
            llm_senses.local_client(srv.url, "m", reasoning=level)("s", "p")
            self.assertEqual(srv.requests[0]["chat_template_kwargs"], expected, level)
        srv.requests.clear()
        llm_senses.local_client(srv.url, "m", reasoning="default")("s", "p")
        self.assertNotIn("chat_template_kwargs", srv.requests[0])

    def test_unknown_reasoning_level_is_refused_before_any_request(self):
        with self.assertRaises(ValueError):
            llm_senses.local_client("http://127.0.0.1:1", "m", reasoning="high")  # not a Qwen3.8 level

    def test_answer_budget_grows_when_thinking_is_allowed(self):
        srv = self.serve()
        llm_senses.local_client(srv.url, "m")("s", "p")
        llm_senses.local_client(srv.url, "m", reasoning="medium")("s", "p")
        self.assertEqual([r["max_tokens"] for r in srv.requests], [2048, 8192])

    def test_ollama_native_request_shape(self):
        srv = self.serve(ollama=True, reply=lambda b: '{"answers": []}')
        out = llm_senses.local_client(srv.url, "qwen3.8:27b", api="ollama")("SYS", "PROMPT")
        self.assertEqual(out, '{"answers": []}')
        body = srv.requests[0]
        self.assertEqual(srv.paths, ["/api/chat"])
        self.assertIs(body["think"], False)
        self.assertEqual(body["format"], "json")
        self.assertFalse(body["stream"])
        self.assertEqual(body["options"], {"temperature": 0.2, "num_ctx": 8192, "num_predict": 2048})
        self.assertEqual(body["messages"][1], {"role": "user", "content": "PROMPT"})

    def test_ollama_native_levels_and_default(self):
        srv = self.serve(ollama=True)
        llm_senses.local_client(srv.url, "m", api="ollama", reasoning="medium", num_ctx=16384, temperature=0.5)("s", "p")
        llm_senses.local_client(srv.url, "m", api="ollama", reasoning="default")("s", "p")
        self.assertEqual(srv.requests[0]["think"], "medium")
        self.assertEqual(srv.requests[0]["options"]["num_ctx"], 16384)
        self.assertEqual(srv.requests[0]["options"]["temperature"], 0.5)
        self.assertNotIn("think", srv.requests[1])

    def test_rejected_think_is_dropped_once_with_a_warning(self):
        srv = self.serve(ollama=True, reject_think=True)
        warnings = []
        call = llm_senses.local_client(srv.url, "m", api="ollama", warn=warnings.append)
        call("s", "p")
        call("s", "p")
        self.assertEqual(["think" in r for r in srv.requests], [True, False, False])
        self.assertEqual(len(warnings), 1)
        self.assertIn("thinking", warnings[0])

    def test_empty_answer_after_thinking_gets_a_useful_error(self):
        for api, kw in (("openai", {}), ("ollama", {"ollama": True})):
            srv = self.serve(reply=lambda b: "", thinking_text="Let me think about this at length...", **kw)
            with self.assertRaises(LLMError) as cm:
                llm_senses.local_client(srv.url, "m", api=api)("s", "p")
            self.assertIn("--reasoning off", str(cm.exception), api)

    def test_detect_api(self):
        self.assertEqual(llm_senses.detect_api(self.serve(ollama=True).url), "ollama")
        self.assertEqual(llm_senses.detect_api(self.serve().url), "openai")

    def test_make_settings_uses_native_ollama_api_and_labels_the_thinking_level(self):
        srv = self.serve(ollama=True, models=("qwen3.8:27b",))
        st = llm_senses.make_settings("local", local_url=srv.url)
        self.assertEqual(st.label, "local:qwen3.8:27b[votes=2]")
        st.client("s", "p")
        self.assertEqual(srv.paths, ["/api/chat"])
        low = llm_senses.make_settings("local", local_url=srv.url, reasoning="low")
        self.assertEqual(low.label, "local:qwen3.8:27b[think=low,votes=2]")  # different cache key
        forced = llm_senses.make_settings("local", local_url=srv.url, local_api="openai")
        forced.client("s", "p")
        self.assertEqual(srv.paths[-1], "/v1/chat/completions")

    def test_cli_flags_reach_the_client(self):
        import argparse
        ap = argparse.ArgumentParser()
        llm_senses.add_cli_args(ap)
        srv = self.serve(ollama=True)
        args = ap.parse_args(["--backend", "local", "--local-url", srv.url, "--reasoning", "medium",
                              "--temperature", "0.4", "--num-ctx", "12000"])
        llm_senses.settings_from_args(args).client("s", "p")
        body = srv.requests[0]
        self.assertEqual((body["think"], body["options"]["temperature"], body["options"]["num_ctx"]),
                         ("medium", 0.4, 12000))


def items(*sense_counts):
    out = {}
    for i, n in enumerate(sense_counts, 1):
        out[i] = Item([], 0, {"t": "x"}, "x", "x", "NOUN", "", [S(f"s{k}") for k in range(n)], n=i)
    return out


class ParsingTests(unittest.TestCase):
    def test_thinking_blocks_are_removed(self):
        raw = '<think>Let me consider [1] and {x}...</think>\n[{"n": 1, "sense": 1}]'
        self.assertEqual(llm_senses.parse_response(raw, items(2)), {1: (1, None)})

    def test_truncated_thinking_is_reported(self):
        with self.assertRaises(ValueError):
            llm_senses.parse_response("<think>still going [1]", items(2))

    def test_object_with_answers_list(self):
        raw = '{"answers": [{"n": 1, "sense": 0}, {"n": 2, "sense": 1}]}'
        self.assertEqual(llm_senses.parse_response(raw, items(2, 2)), {1: (0, None), 2: (1, None)})

    def test_object_mapping_numbers_to_senses(self):
        self.assertEqual(llm_senses.parse_response('{"1": 1, "2": 0}', items(2, 2)), {1: (1, None), 2: (0, None)})

    def test_object_without_answers_is_an_error(self):
        with self.assertRaises(ValueError):
            llm_senses.parse_response('{"error": "no"}', items(2))


class PromptVariantTests(unittest.TestCase):
    def make(self, **kw):
        texts = llm_eval.build_texts("fr")
        text = texts["prose"]
        group = llm_senses.group_passages(llm_senses.build_passages(text), 3)[0]
        return llm_senses.make_prompt(group, text, **kw)[0]

    def test_local_variant_forbids_glosses_and_asks_for_an_object(self):
        p = self.make(allow_gloss=False, as_object=True)
        self.assertIn('"answers"', p)
        self.assertNotIn("null", p)
        self.assertIn("for every word", p)

    def test_default_variant_is_unchanged(self):
        p = self.make()
        self.assertIn("Reply with ONLY a JSON array", p)
        self.assertIn("Use null only if no candidate fits", p)


class SizeAwareTests(unittest.TestCase):
    def test_model_size_from_name(self):
        for name, size in [("qwen3.5:9b", 9.0), ("qwen3.5:4b-q4_K_M", 4.0), ("Qwen3.5-4B", 4.0),
                           ("gemma4:e2b", 2.0), ("gemma4:e4b", 4.0), ("gemma4:12b", 12.0),
                           ("qwen3.8:27b", 27.0), ("qwen3.5:0.8b", 0.8), ("mystery", None)]:
            self.assertEqual(llm_senses.model_size_b(name), size, name)

    def test_small_models_get_smaller_batches(self):
        for name, expected in [("qwen3.5:4b", 4), ("gemma4:e2b", 4), ("qwen3.5:9b", 8), ("mystery", 8)]:
            srv = FakeServer(models=(name,))
            try:
                self.assertEqual(llm_senses.make_settings("local", local_url=srv.url).max_items, expected, name)
            finally:
                srv.close()


class VotingTests(unittest.TestCase):
    def run_eval(self, answer, votes, max_items=8):
        """answer(prompt) -> reply text; wrapped into the (system, prompt) client signature."""
        st = llm_senses.Settings(lambda system, prompt: answer(prompt), "fake", allow_gloss=False,
                                 as_object=True, max_items=max_items, votes=votes)
        return llm_eval.evaluate(st, log=lambda *_: None)

    def test_rotation_orders(self):
        self.assertEqual(llm_senses.rotation(2, 0), [0, 1])
        self.assertEqual(llm_senses.rotation(2, 1), [1, 0])
        self.assertEqual(llm_senses.rotation(2, 2), [0, 1])
        self.assertEqual(llm_senses.rotation(3, 1), [1, 2, 0])
        self.assertEqual(llm_senses.rotation(3, 2), [2, 0, 1])

    def test_candidates_are_shown_rotated_on_later_votes(self):
        text = llm_eval.build_texts("fr")["prose"]
        group = llm_senses.group_passages(llm_senses.build_passages(text), 3)[0]
        first, _ = llm_senses.make_prompt(group, text, vote=0)
        second, by_n = llm_senses.make_prompt(group, text, vote=1)
        self.assertEqual(candidates(first)[1], {0: "end", 1: "aim, purpose"})
        self.assertEqual(candidates(second)[1], {0: "aim, purpose", 1: "end"})
        self.assertEqual(by_n[1].order, [1, 0])

    def test_a_correct_model_is_right_whatever_the_order(self):
        r = self.run_eval(oracle, votes=3)
        self.assertEqual((r["correct"], r["decided"], r["wrong"]), (17, 17, []))

    def test_position_bias_becomes_abstention_not_wrong_answers(self):
        single = self.run_eval(position_biased, votes=1)
        voted = self.run_eval(position_biased, votes=2)
        self.assertGreater(len(single["wrong"]), 0)           # one vote: confidently wrong
        self.assertEqual((voted["decided"], voted["wrong"]), (0, []))  # two votes: declines instead
        self.assertEqual(voted["unanswered"], 17)

    def test_only_answers_every_vote_agrees_on_survive(self):
        calls = {"n": 0}

        def alternating(prompt):  # vote 1 of each question is right, vote 2 always takes the first listed
            calls["n"] += 1
            return oracle(prompt) if calls["n"] % 2 else position_biased(prompt)
        r = self.run_eval(alternating, votes=2)
        # In the rotated second vote "first listed" is sense 1, so the votes agree exactly when sense 1 is right.
        expected = sum(1 for g in llm_eval.GOLD if g[6] == 1)
        self.assertEqual((r["decided"], r["correct"], r["wrong"]), (expected, expected, []))
        self.assertEqual(r["precision"], 1.0)
        self.assertLess(r["coverage"], 1.0)

    def test_a_failed_vote_means_undecided(self):
        seen = {"n": 0}

        def second_fails(prompt):
            seen["n"] += 1
            if seen["n"] % 2 == 0:
                raise LLMError("boom")
            return oracle(prompt)
        r = self.run_eval(second_fails, votes=2)
        self.assertEqual((r["decided"], r["correct"]), (0, 0))
        self.assertGreater(r["failed_requests"], 0)

    def test_stats_report_abstentions_and_request_count(self):
        text = llm_eval.build_texts("de")["prose"]
        stats = llm_senses.annotate_with_llm(text, lambda s, p: position_biased(p), max_items=50, as_object=True,
                                             allow_gloss=False, votes=2, log=lambda *_: None)
        self.assertEqual((stats["requests"], stats["calls"]), (2, 2))
        self.assertEqual((stats["applied"], stats["abstained"]), (0, stats["items"]))

    def test_dry_run_counts_every_vote(self):
        text = llm_eval.build_texts("fr")["prose"]
        one = llm_senses.annotate_with_llm(text, None, dry_run=True, max_items=4, votes=1)
        two = llm_senses.annotate_with_llm(text, None, dry_run=True, max_items=4, votes=2)
        self.assertEqual(two["requests"], 2 * one["requests"])
        self.assertGreater(two["chars"], one["chars"])

    def test_votes_one_behaves_as_before_including_cache_sharing(self):
        text = llm_eval.build_texts("de")["prose"]
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as tmp:
            cache = llm_senses.Cache(pathlib.Path(tmp) / "c.jsonl")
            a = llm_senses.annotate_with_llm(text, lambda s, p: oracle(p), cache=cache, max_items=50, votes=1, log=lambda *_: None)
            b = llm_senses.annotate_with_llm(text, lambda s, p: oracle(p), cache=cache, max_items=50, votes=2, log=lambda *_: None)
            self.assertEqual((a["calls"], b["cached"], b["calls"]), (1, 1, 1))  # vote 0 prompt is reused


class ProtectRulesTests(unittest.TestCase):
    def test_rule_decisions_stand_against_the_model(self):
        it = items(2, 2, 2)
        it[1].target.update({"k": 1, "kw": ["feminine"]})       # decided by a rule
        it[2].target.update({"k": 0, "kw": ["context"]})        # decided earlier by a model
        applied, kept = llm_senses.apply_results(it, {1: (0, None), 2: (1, None), 3: (1, None)}, protect_rules=True)
        self.assertEqual((applied, kept), (2, 1))
        self.assertEqual(it[1].target["k"], 1)
        self.assertEqual(it[2].target["k"], 1)
        self.assertEqual(it[3].target["k"], 1)

    def test_model_may_override_rules_when_not_protected(self):
        it = items(2)
        it[1].target.update({"k": 1, "kw": ["feminine"]})
        llm_senses.apply_results(it, {1: (0, None)}, protect_rules=False)
        self.assertEqual(it[1].target["k"], 0)

    def test_agreeing_with_a_rule_is_applied_not_kept(self):
        it = items(2)
        it[1].target.update({"k": 1, "kw": ["feminine"]})
        self.assertEqual(llm_senses.apply_results(it, {1: (1, None)}, protect_rules=True), (1, 0))
        self.assertEqual(it[1].target["kw"], ["feminine", "context"])


# ------------------------------------------------------------- evaluation harness


def gold_glosses(prompt: str) -> dict:
    """{n: the gloss of the right sense} for every numbered word in a prompt, from the gold set."""
    body = prompt.split("\nWords:")[0]
    right = {}
    for chunk in (c.strip() for c in re.split(r"Passage \d+:\n", body)[1:]):
        plain = re.sub(r"\[\d+\]", "", chunk)
        gold = next(g for g in llm_eval.GOLD if " ".join(g[1].split()) == " ".join(plain.split()))
        for n in re.findall(r"\[(\d+)\]", chunk):
            right[int(n)] = gold[5][gold[6]]
    return right


def candidates(prompt: str) -> dict:
    """{n: {displayed index: gloss}} as the model sees them."""
    out, cur = {}, None
    for line in prompt.split("\nWords:\n")[1].split("\n\nReply")[0].splitlines():
        m = re.match(r'\[(\d+)\] "', line)
        if m:
            cur = out.setdefault(int(m.group(1)), {})
            continue
        m = re.match(r"\s+(\d+): (.*)$", line)
        if m and cur is not None:
            cur[int(m.group(1))] = m.group(2)
    return out


def oracle(prompt: str) -> str:
    """Answers every word correctly whatever order the candidates are shown in."""
    right, shown = gold_glosses(prompt), candidates(prompt)
    answers = []
    for n, gloss in right.items():
        idx = next(d for d, g in shown[n].items() if g == gloss)
        answers.append({"n": n, "sense": idx})
    return json.dumps({"answers": answers})


def position_biased(prompt: str) -> str:
    """Always picks whatever is listed first, like a weak small model."""
    return json.dumps({"answers": [{"n": n, "sense": 0} for n in candidates(prompt)]})


class EvalTests(unittest.TestCase):
    def settings(self, client, **kw):
        return llm_senses.Settings(client, "fake", **kw)

    def test_gold_set_is_well_formed(self):
        self.assertGreaterEqual(len(llm_eval.GOLD), 15)
        self.assertEqual({g[0] for g in llm_eval.GOLD}, {"fr", "de"})
        self.assertEqual({g[7] for g in llm_eval.GOLD}, {"prose", "poem"})
        for lang, text, target, lemma, pos, senses, answer, form in llm_eval.GOLD:
            self.assertTrue(0 <= answer < len(senses), text)
            self.assertIn(target.lower(), text.lower())
        for lang in ("fr", "de"):
            for text in llm_eval.build_texts(lang).values():
                tagged = [t for p in text["chapters"][0]["paragraphs"] for t in p if "_gold" in t]
                self.assertEqual(len(tagged), len(text["chapters"][0]["paragraphs"]))

    def test_perfect_model_scores_full_marks_through_batching(self):
        calls = []
        def client(system, prompt):
            calls.append(prompt)
            return oracle(prompt)
        r = llm_eval.evaluate(self.settings(client, allow_gloss=False, as_object=True, max_items=4), log=lambda *_: None)
        self.assertEqual((r["correct"], r["total"], r["wrong"]), (17, 17, []))
        self.assertGreater(len(calls), 3)  # batched by max_items, not one call per item
        self.assertTrue(llm_eval.verdict(r["precision"], r["coverage"]).startswith("good"))

    def test_always_first_sense_model_scores_the_base_rate(self):
        def lazy(system, prompt):
            return json.dumps({"answers": [{"n": int(n), "sense": 0} for n in re.findall(r"\[(\d+)\] \"", prompt)]})
        r = llm_eval.evaluate(self.settings(lazy, allow_gloss=False, as_object=True, max_items=8), log=lambda *_: None)
        expected = sum(1 for g in llm_eval.GOLD if g[6] == 0)
        self.assertEqual(r["correct"], expected)
        self.assertEqual(len(r["wrong"]), 17 - expected)
        self.assertEqual(llm_eval.verdict(r["precision"], r["coverage"]).split(":")[0], "weak")

    def test_broken_model_is_reported_not_crashed(self):
        r = llm_eval.evaluate(self.settings(lambda s, p: "I do not understand."), log=lambda *_: None)
        self.assertEqual((r["correct"], r["unanswered"]), (0, 17))
        self.assertGreater(r["failed_requests"], 0)

    def test_verdict_thresholds(self):
        self.assertTrue(llm_eval.verdict(0.95, 0.9).startswith("good"))
        self.assertTrue(llm_eval.verdict(0.95, 0.5).startswith("cautious"))
        self.assertTrue(llm_eval.verdict(0.85, 0.7).startswith("usable"))
        self.assertTrue(llm_eval.verdict(0.6, 1.0).startswith("weak"))
        self.assertTrue(llm_eval.verdict(1.0, 0.1).startswith("weak"))  # right, but decides almost nothing

    def test_end_to_end_over_http_with_fake_server(self):
        srv = FakeServer(models=("qwen-test",), reply=lambda body: oracle(body["messages"][1]["content"]))
        try:
            st = llm_senses.make_settings("local", local_url=srv.url)
            r = llm_eval.evaluate(st, log=lambda *_: None)
        finally:
            srv.close()
        self.assertEqual(r["correct"], 17)  # two votes over real HTTP, rotated candidates mapped back
        self.assertTrue(all(req["response_format"] == {"type": "json_object"} for req in srv.requests))


if __name__ == "__main__":
    unittest.main()
