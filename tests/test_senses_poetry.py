import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline import lexicon, llm_senses, senses
from pipeline.analyze import DictionaryAnalyzer, NullAnalyzer
from pipeline.lexicon import Lexicon, head_gender
from pipeline.normalize import POETIC, fold_apostrophe, normalize_token
from pipeline.process_text import make_elision_checker, process
from pipeline.schema import validate
from pipeline.tokens import merge_elisions, sentence_spans, tokenize_lines


def S(g, *tags):
    return {"g": g, "tags": list(tags)}


class RankTests(unittest.TestCase):
    def test_gender_decides_french_livre(self):
        sn = [S("book", "masculine"), S("pound", "feminine")]
        self.assertEqual(senses.rank_senses(sn, "NOUN", {"Gender": "Masc"}, {}), (0, ["masculine"]))
        self.assertEqual(senses.rank_senses(sn, "NOUN", {"Gender": "Fem"}, {}), (1, ["feminine"]))

    def test_gender_ignored_when_senses_do_not_differ(self):
        sn = [S("end", "feminine"), S("aim", "feminine")]
        self.assertEqual(senses.rank_senses(sn, "NOUN", {"Gender": "Fem"}, {}), (0, []))

    def test_reflexive(self):
        sn = [S("to open"), S("to open up", "reflexive")]
        self.assertEqual(senses.rank_senses(sn, "VERB", {}, {"reflexive": True}), (1, ["reflexive"]))
        self.assertEqual(senses.rank_senses(sn, "VERB", {}, {"reflexive": False}), (0, []))

    def test_german_preposition_case(self):
        sn = [S("in, inside", "with-dative"), S("into", "with-accusative")]
        self.assertEqual(senses.rank_senses(sn, "ADP", {}, {"case": "Dat"}), (0, ["dative"]))
        self.assertEqual(senses.rank_senses(sn, "ADP", {}, {"case": "Acc"}), (1, ["accusative"]))
        self.assertEqual(senses.rank_senses(sn, "ADP", {}, {"case": None}), (0, []))

    def test_case_read_from_gloss_text(self):
        self.assertEqual(senses.sense_case(S("(with dative) at")), "Dat")
        self.assertEqual(senses.sense_case(S("(+ accusative) towards")), "Acc")
        self.assertIsNone(senses.sense_case(S("plain")))

    def test_register_demotes_archaic_in_modern_prose_only(self):
        sn = [S("old word", "archaic"), S("current word")]
        self.assertEqual(senses.rank_senses(sn, "NOUN", {}, {"register": "modern"})[0], 1)
        self.assertEqual(senses.rank_senses(sn, "NOUN", {}, {"register": "historical"})[0], 0)

    def test_domain_senses_demoted_and_order_breaks_ties(self):
        self.assertEqual(senses.rank_senses([S("a", "nautical"), S("b")], "NOUN", {}, {})[0], 1)
        self.assertEqual(senses.rank_senses([S("a"), S("b")], "NOUN", {}, {})[0], 0)

    def test_single_sense_needs_no_choice(self):
        self.assertEqual(senses.rank_senses([S("only")], "NOUN", {}, {}), (None, []))

    def test_senses_of_old_glosses_format(self):
        self.assertEqual(senses.senses_of({"glosses": ["a", "b"]}), [S("a"), S("b")])
        self.assertEqual(senses.senses_of(None), [])


def mini_text(tokens, lexicon_entries, **kw):
    t = {"id": "x", "title": "T", "author": "A", "lang": "de", "era": "modern",
         "chapters": [{"title": "c", "paragraphs": [tokens]}], "lexicon": lexicon_entries}
    t.update(kw)
    return t


def W(t, l, p, m="", **kw):
    d = {"t": t, "l": l, "p": p, "s": True}
    if m:
        d["m"] = m
    d.update(kw)
    return d


class AnnotateTests(unittest.TestCase):
    def setUp(self):
        self.lex = {
            "in|ADP": {"senses": [S("inside", "with-dative"), S("into", "with-accusative")]},
            "der|DET": {"senses": [S("the")]},
            "Haus|NOUN": {"senses": [S("house")]},
            "ouvrir|VERB": {"senses": [S("to open"), S("to open up", "reflexive")]},
            "se|PRON": {"senses": [S("oneself")]},
            "livre|NOUN": {"senses": [S("book", "masculine"), S("pound", "feminine")]},
        }

    def run_annotate(self, tokens, **kw):
        t = mini_text(tokens, self.lex, **kw)
        senses.annotate(t)
        return t["chapters"][0]["paragraphs"][0]

    def test_preposition_takes_case_from_following_noun_phrase(self):
        toks = self.run_annotate([W("in", "in", "ADP"), W("das", "der", "DET", "Case=Acc"), W("Haus", "Haus", "NOUN")])
        self.assertEqual((toks[0]["k"], toks[0]["kw"]), (1, ["accusative"]))
        toks = self.run_annotate([W("in", "in", "ADP"), W("dem", "der", "DET", "Case=Dat"), W("Haus", "Haus", "NOUN")])
        self.assertEqual((toks[0]["k"], toks[0]["kw"]), (0, ["dative"]))

    def test_contraction_part_uses_its_own_article(self):
        ins = {"t": "ins", "l": "in", "p": "ADP", "s": True, "parts": [
            {"l": "in", "p": "ADP"}, {"l": "der", "p": "DET", "m": "Case=Acc|Number=Sing"}]}
        toks = self.run_annotate([ins])
        self.assertEqual(toks[0]["parts"][0]["k"], 1)
        self.assertNotIn("k", toks[0]["parts"][1])

    def test_case_search_stops_at_next_verb_or_clause_break(self):
        toks = self.run_annotate([W("in", "in", "ADP"), W("geht", "gehen", "VERB"), W("dem", "der", "DET", "Case=Acc")])
        self.assertNotIn("k", toks[0])
        toks = self.run_annotate([W("in", "in", "ADP"), {"t": ",", "p": "PUNCT"}, W("dem", "der", "DET", "Case=Acc")])
        self.assertNotIn("k", toks[0])

    def test_reflexive_pronoun_in_same_clause(self):
        toks = self.run_annotate([W("s'", "se", "PRON"), W("ouvre", "ouvrir", "VERB")])
        self.assertEqual((toks[1]["k"], toks[1]["kw"]), (1, ["reflexive"]))
        toks = self.run_annotate([W("s'", "se", "PRON"), {"t": ",", "p": "PUNCT"}, W("ouvre", "ouvrir", "VERB")])
        self.assertNotIn("k", toks[2])  # pronoun belongs to another clause

    def test_reflexive_feature_counts_for_me_and_te(self):
        toks = self.run_annotate([W("me", "me", "PRON", "Reflex=Yes"), W("ouvre", "ouvrir", "VERB")])
        self.assertEqual(toks[1]["k"], 1)
        toks = self.run_annotate([W("me", "me", "PRON"), W("ouvre", "ouvrir", "VERB")])
        self.assertNotIn("k", toks[1])  # ordinary object pronoun

    def test_gender_from_tagger(self):
        toks = self.run_annotate([W("la", "le", "DET"), W("livre", "livre", "NOUN", "Gender=Fem")])
        self.assertEqual((toks[1]["k"], toks[1]["kw"]), (1, ["feminine"]))

    def test_annotate_is_idempotent_and_clears_stale_choices(self):
        t = mini_text([W("livre", "livre", "NOUN", "Gender=Fem", k=0, kw=["old"], c="stale")], self.lex)
        senses.annotate(t)
        first = copy.deepcopy(t)
        senses.annotate(t)
        self.assertEqual(t, first)
        self.assertNotIn("c", t["chapters"][0]["paragraphs"][0][0])

    def test_poem_register_does_not_demote_archaic(self):
        lex = {"licht|ADJ": {"senses": [S("bright", "poetic"), S("sparse")]}}
        prose = mini_text([W("licht", "licht", "ADJ")], lex)
        poem = mini_text([W("licht", "licht", "ADJ")], lex, form="poem")
        senses.annotate(prose)
        senses.annotate(poem)
        self.assertEqual(prose["chapters"][0]["paragraphs"][0][0]["k"], 1)
        self.assertNotIn("k", poem["chapters"][0]["paragraphs"][0][0])


class PoetryTokenTests(unittest.TestCase):
    def known(self, j):
        return fold_apostrophe(j.lower()) in POETIC["de"]

    def test_lines_get_br_tokens(self):
        toks = tokenize_lines(["Eins zwei,", "drei vier."], "de")
        self.assertEqual([t.kind for t in toks].count("br"), 1)
        self.assertEqual(toks[3].kind, "br")

    def test_elisions_merge(self):
        toks = merge_elisions(tokenize_lines(["Ich hab’ ew’ge Ruh’, glüh’n"], "de"), "de", self.known)
        self.assertEqual([t.text for t in toks], ["Ich", "hab’", "ew’ge", "Ruh’", ",", "glüh’n"])
        self.assertEqual(toks[3].space, False)

    def test_german_clitic_s(self):
        toks = merge_elisions(tokenize_lines(["Wie geht’s?"], "de"), "de", self.known)
        self.assertEqual([t.text for t in toks], ["Wie", "geht", "’s", "?"])
        self.assertEqual(normalize_token("’s", "de", era="historical"), "es")

    def test_quotes_and_unknown_apostrophes_untouched(self):
        toks = merge_elisions(tokenize_lines(["Er sagte 'Hallo' laut"], "de"), "de", self.known)
        self.assertEqual([t.text for t in toks], ["Er", "sagte", "'", "Hallo", "'", "laut"])

    def test_poetic_normalisation_even_in_modern_era(self):
        self.assertEqual(normalize_token("hab'", "de", era="modern"), "hab'")
        self.assertEqual(normalize_token("hab'", "de", era="modern", poetic=True), "habe")
        self.assertEqual(normalize_token("Aug’", "de", era="historical"), "Auge")
        self.assertEqual(normalize_token("Ie", "fr"), "Je")
        self.assertEqual(normalize_token("riviere", "fr"), "rivière")

    def test_sentence_spans_ignore_br(self):
        toks = [t for t in tokenize_lines(["Ein Satz", "geht weiter. Neu"], "de") if t.kind != "br"]
        self.assertEqual(len(sentence_spans(toks)), 2)


class PoemProcessTests(unittest.TestCase):
    RAW = "Ich hab’ die Welt\nim ew’gen Licht,\n\nDer Mond geht auf\nund alles ruht.\n"

    def test_structure_and_normalisation(self):
        out = process(self.RAW, lang="de", text_id="p", title="P", author="A", era="historical",
                      form="poem", analyzer=NullAnalyzer())
        self.assertEqual(out["form"], "poem")
        stanzas = out["chapters"][0]["paragraphs"]
        self.assertEqual(len(stanzas), 2)
        self.assertEqual([t["p"] for t in stanzas[0] if t["p"] == "BR"], ["BR"])
        by = {t["t"]: t for t in stanzas[0]}
        self.assertEqual(by["hab’"]["n"], "habe")
        self.assertEqual(by["ew’gen"]["n"], "ewigen")
        self.assertEqual(validate(out), [])

    def test_prose_has_no_br(self):
        out = process("Eins\nzwei drei.\n\nVier.", lang="de", text_id="p", title="P", author="A",
                      analyzer=NullAnalyzer())
        self.assertFalse(any(t["p"] == "BR" for t in out["chapters"][0]["paragraphs"][0]))
        self.assertEqual(out["form"], "prose")

    def test_lexicon_based_elision_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            jsonl = Path(tmp) / "de.jsonl"
            rows = [{"word": "Rose", "pos": "noun", "senses": [{"glosses": ["rose"]}]},
                    {"word": "Hallo", "pos": "intj", "senses": [{"glosses": ["hello"]}]}]
            jsonl.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            db = Path(tmp) / "de.sqlite"
            lexicon.build(jsonl, db, log=lambda *_: None)
            lex = Lexicon(db)
            known = make_elision_checker("de", lex)
            self.assertTrue(known("Ros’"))      # Rose is a word, Ros is not
            self.assertFalse(known("Hallo'"))   # Hallo is already a word
            self.assertFalse(known("Xyz’"))
            lex.close()


class LexiconTests(unittest.TestCase):
    def test_head_gender(self):
        self.assertEqual(head_gender({"head_templates": [{"expansion": "Haus n (genitive Hauses)"}]}), ["neuter"])
        self.assertEqual(head_gender({"head_templates": [{"expansion": "élève m or f (plural élèves)"}]}),
                         ["feminine", "masculine"])
        self.assertEqual(head_gender({"head_templates": [{"expansion": "beau (feminine belle)"}]}), [])
        self.assertEqual(head_gender({"tags": ["feminine"]}), ["feminine"])

    def test_old_schema_is_rejected_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "old.sqlite"
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE entries(word TEXT, pos TEXT, glosses TEXT, etymology TEXT)")
            con.commit()
            con.close()
            with self.assertRaises(RuntimeError) as cm:
                Lexicon(db)
            self.assertIn("Rebuild", str(cm.exception))


class SchemaTests(unittest.TestCase):
    def test_sense_index_range_checked(self):
        lex = {"a|NOUN": {"lemma": "a", "pos": "NOUN", "glosses": ["x", "y"], "senses": [S("x"), S("y")]}}
        ok = mini_text([W("a", "a", "NOUN", k=1, kw=["context"])], lex, lang="fr")
        bad = mini_text([W("a", "a", "NOUN", k=5)], lex, lang="fr")
        self.assertEqual(validate(ok), [])
        self.assertTrue(any("out of range" in e for e in validate(bad)))

    def test_br_tokens_allowed_and_form_checked(self):
        t = mini_text([{"t": "\n", "p": "BR"}], {}, lang="fr", form="poem")
        self.assertEqual(validate(t), [])
        t["form"] = "ballad"
        self.assertTrue(any("bad form" in e for e in validate(t)))


# ------------------------------------------------------------------ LLM layer


class FakeClient:
    """Stands in for the API: answers from a function of the prompt, and counts calls."""

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def __call__(self, system, prompt):
        self.prompts.append(prompt)
        return self.answer(prompt)


def llm_text():
    lex = {
        "fin|NOUN": {"lemma": "fin", "pos": "NOUN", "senses": [S("end"), S("aim, purpose")]},
        "ombre|NOUN": {"lemma": "ombre", "pos": "NOUN", "senses": [S("shade"), S("ghost", "literary")]},
        "le|DET": {"lemma": "le", "pos": "DET", "senses": [S("the"), S("it")]},
        "jour|NOUN": {"lemma": "jour", "pos": "NOUN", "senses": [S("day")]},
        "et|CCONJ": {"lemma": "et", "pos": "CCONJ", "senses": [S("and")]},
        "un|DET": {"lemma": "un", "pos": "DET", "senses": [S("a")]},
    }
    toks = [W("la", "le", "DET"), W("fin", "fin", "NOUN"), W("et", "et", "CCONJ"), W("l’", "le", "DET"),
            W("ombre", "ombre", "NOUN", s=False), {"t": ".", "p": "PUNCT", "s": True},
            W("Un", "un", "DET"), W("jour", "jour", "NOUN")]
    return mini_text(toks, lex, lang="fr", title="Titre", author="Auteur", year=1700)


class LLMTests(unittest.TestCase):
    def test_passages_skip_function_words_and_single_sense_entries(self):
        passages = llm_senses.build_passages(llm_text())
        items = [it.surface for p in passages for it in p.items]
        self.assertEqual(items, ["fin", "ombre"])  # DET and single-sense nouns skipped
        self.assertEqual(len(passages), 1)         # one sentence has candidates

    def test_prompt_contains_numbered_candidates_and_markers(self):
        group = llm_senses.group_passages(llm_senses.build_passages(llm_text()))[0]
        prompt, by_n = llm_senses.make_prompt(group, llm_text())
        self.assertIn("fin[1]", prompt)
        self.assertIn("ombre[2]", prompt)
        self.assertIn("0: end", prompt)
        self.assertIn("1: aim, purpose", prompt)
        self.assertIn("[literary]", prompt)
        self.assertEqual(sorted(by_n), [1, 2])
        self.assertIn("French", prompt)

    def test_verse_passages_keep_line_breaks_and_whole_stanza(self):
        t = llm_text()
        para = t["chapters"][0]["paragraphs"][0]
        para.insert(3, {"t": "\n", "p": "BR"})
        t["form"] = "poem"
        passages = llm_senses.build_passages(t)
        self.assertEqual(len(passages), 1)
        prompt, _ = llm_senses.make_prompt(llm_senses.group_passages(passages)[0], t)
        self.assertIn("\n", prompt.split("Passage 1:")[1].split("Words:")[0].strip())
        self.assertIn("verse", prompt)

    def test_full_run_applies_choices_and_validates(self):
        t = llm_text()
        client = FakeClient(lambda p: '```json\n[{"n": 1, "sense": 1}, {"n": 2, "sense": null, "gloss": "darkness at dusk"}, {"n": 9, "sense": 0}]\n```')
        stats = llm_senses.annotate_with_llm(t, client, log=lambda *_: None)
        toks = t["chapters"][0]["paragraphs"][0]
        fin = next(x for x in toks if x["t"] == "fin")
        ombre = next(x for x in toks if x["t"] == "ombre")
        self.assertEqual((fin["k"], fin["kw"]), (1, ["context"]))
        self.assertEqual(ombre["c"], "darkness at dusk")
        self.assertNotIn("k", ombre)
        self.assertEqual((stats["calls"], stats["applied"], stats["failed"]), (1, 2, 0))
        self.assertEqual(validate(t), [])

    def test_rule_reason_is_kept_when_model_agrees(self):
        t = llm_text()
        fin = t["chapters"][0]["paragraphs"][0][1]
        fin["k"], fin["kw"] = 1, ["feminine"]
        llm_senses.annotate_with_llm(t, FakeClient(lambda p: '[{"n": 1, "sense": 1}, {"n": 2, "sense": 0}]'), log=lambda *_: None)
        self.assertEqual(fin["kw"], ["feminine", "context"])

    def test_invalid_answers_are_ignored(self):
        t = llm_text()
        client = FakeClient(lambda p: '[{"n": 1, "sense": 7}, {"n": 2, "sense": true}, {"n": "x"}, "junk", {"n": 2, "sense": null}]')
        stats = llm_senses.annotate_with_llm(t, client, log=lambda *_: None)
        self.assertEqual(stats["applied"], 0)
        self.assertFalse(any("k" in x or "c" in x for x in t["chapters"][0]["paragraphs"][0]))

    def test_unparseable_answer_counts_as_failed_and_changes_nothing(self):
        t = llm_text()
        before = copy.deepcopy(t)
        stats = llm_senses.annotate_with_llm(t, FakeClient(lambda p: "Sorry, I cannot do that."), log=lambda *_: None)
        self.assertEqual((stats["failed"], stats["applied"]), (1, 0))
        self.assertEqual(t, before)

    def test_api_failure_keeps_existing_choices(self):
        def boom(system, prompt):
            raise llm_senses.LLMError("network down")
        t = llm_text()
        stats = llm_senses.annotate_with_llm(t, boom, log=lambda *_: None)
        self.assertEqual((stats["failed"], stats["calls"]), (1, 0))

    def test_cache_prevents_repeat_calls_and_is_keyed_by_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c" / "senses.jsonl"
            client = FakeClient(lambda p: '[{"n": 1, "sense": 1}, {"n": 2, "sense": 0}]')
            a = llm_senses.annotate_with_llm(llm_text(), client, cache=llm_senses.Cache(path), log=lambda *_: None)
            b = llm_senses.annotate_with_llm(llm_text(), client, cache=llm_senses.Cache(path), log=lambda *_: None)
            self.assertEqual((a["calls"], a["cached"], b["calls"], b["cached"]), (1, 0, 0, 1))
            self.assertEqual(len(client.prompts), 1)
            changed = llm_text()
            changed["chapters"][0]["paragraphs"][0][1]["t"] = "FIN"
            c = llm_senses.annotate_with_llm(changed, client, cache=llm_senses.Cache(path), log=lambda *_: None)
            self.assertEqual(c["calls"], 1)

    def test_bad_answer_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            llm_senses.annotate_with_llm(llm_text(), FakeClient(lambda p: "nope"), cache=llm_senses.Cache(path), log=lambda *_: None)
            self.assertFalse(path.exists())

    def test_dry_run_calls_nothing(self):
        client = FakeClient(lambda p: "[]")
        stats = llm_senses.annotate_with_llm(llm_text(), client, dry_run=True)
        self.assertEqual((stats["items"], stats["groups"]), (2, 1))
        self.assertGreater(stats["chars"], 100)
        self.assertEqual(client.prompts, [])

    def test_grouping_respects_max_items(self):
        t = llm_text()
        para = t["chapters"][0]["paragraphs"][0]
        para.extend([{"t": ".", "p": "PUNCT", "s": True}, W("fin", "fin", "NOUN"), {"t": ".", "p": "PUNCT", "s": True}])
        groups = llm_senses.group_passages(llm_senses.build_passages(t), max_items=2)
        self.assertEqual([sum(len(p.items) for p in g) for g in groups], [2, 1])

    def test_very_long_passage_is_split_but_keeps_its_context(self):
        p = llm_senses.build_passages(llm_text())[0]
        long = llm_senses.Passage(p.para, p.a, p.b, [p.items[0]] * 9)
        groups = llm_senses.group_passages([long], max_items=2)
        self.assertEqual([sum(len(q.items) for q in g) for g in groups], [4, 4, 1])
        self.assertTrue(all((q.a, q.b) == (p.a, p.b) for g in groups for q in g))
        whole = llm_senses.Passage(p.para, p.a, p.b, [p.items[0]] * 8)
        self.assertEqual(len(llm_senses.group_passages([whole], max_items=2)), 1)

    def test_client_requires_api_key(self):
        import os
        old = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            with self.assertRaises(llm_senses.LLMError):
                llm_senses.anthropic_client()
        finally:
            if old is not None:
                os.environ["ANTHROPIC_API_KEY"] = old

    def test_process_with_llm_client_end_to_end(self):
        client = FakeClient(lambda p: "[]")
        out = process("Un jour.", lang="fr", text_id="t", title="T", author="A",
                      analyzer=NullAnalyzer(), llm_client=client, llm_cache=None)
        self.assertIn("senses:rules+llm", out["annotation"])
        self.assertIn("llm:", out["annotation"])


if __name__ == "__main__":
    unittest.main()
