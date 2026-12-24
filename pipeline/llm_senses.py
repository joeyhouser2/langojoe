"""Optional second pass: let Claude choose the dictionary sense that fits each word.

Why: rules (senses.py) settle gender, reflexive verbs and German prepositions, but
most ambiguity is about meaning: is "fin" the end or the aim? Is "ombre" shade or a
ghost? In verse, words are often used in unexpected senses. A language model reading
the whole sentence (or stanza) decides these well.

Design:
  * Runs at processing time, never in the reader, so the reader stays a static page
    and no API key is ever shipped.
  * One request covers several passages (default up to 25 words), not one per word.
  * Answers are cached on disk by request hash: re-running costs nothing.
  * The model must return a candidate index, or null plus a short gloss of its own.
    Indexes are validated; anything malformed is ignored and the rules' choice stays.
  * Two backends: "anthropic" (needs ANTHROPIC_API_KEY; text goes to Anthropic's API) and
    "local" (any OpenAI-compatible server on your machine: Ollama, LM Studio, llama.cpp,
    mlx_lm.server; nothing leaves your computer). Small local models get stricter handling:
    small batches, JSON-object output, no free-text glosses, and they cannot override a
    rule-based decision. Run `python -m pipeline.llm_eval` to measure a model first.
  * Votes: small models lean toward the first option listed. With votes > 1 each question is
    asked again with the candidates rotated, and an answer is kept only if every vote picks the
    same sense. Disagreement means "undecided": a wrong "Here:" is worse than none.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .senses import NON_LEXICAL, parse_feats, senses_of
from .tokens import ABBREVIATIONS

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_POS = ("NOUN", "VERB", "ADJ", "ADV")
LANG_NAMES = {"fr": "French", "de": "German", "pl": "Polish"}
SENT_END = {".", "!", "?", "\u2026"}
CLOSERS = {'"', "\u00bb", "\u201d", "\u2019", ")", "\u201c"}
POS_WORDS = {"NOUN": "noun", "VERB": "verb", "ADJ": "adjective", "ADV": "adverb",
             "ADP": "preposition", "AUX": "auxiliary verb", "PRON": "pronoun",
             "DET": "determiner", "SCONJ": "conjunction", "CCONJ": "conjunction"}

SYSTEM = (
    "You are a careful lexicographer and a teacher of French and German literature. "
    "You choose, for each marked word in a passage, the dictionary sense that fits its meaning "
    "in that exact passage. Spelling may be historical and verse may use rare or figurative senses. "
    "You answer with JSON only."
)


def system_for(system: str, lang: str) -> str:
    """The instructions for one language. French and German share theirs, so their cached answers stay valid."""
    return system.replace("French and German", LANG_NAMES[lang]) if lang not in ("fr", "de") else system


Client = Callable[[str, str], str]  # (system, prompt) -> response text


class LLMError(RuntimeError):
    pass


def anthropic_client(
    model: str = DEFAULT_MODEL, api_key: Optional[str] = None, max_tokens: int = 4096,
    timeout: int = 120, retries: int = 3, sleep: Callable[[float], None] = time.sleep,
) -> Client:
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise LLMError("Set the ANTHROPIC_API_KEY environment variable to use --llm.")

    def call(system: str, prompt: str) -> str:
        body = json.dumps({
            "model": model, "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        req = urllib.request.Request(API_URL, data=body, headers={
            "content-type": "application/json", "x-api-key": key,
            "anthropic-version": API_VERSION,
        })
        last: Any = None
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code not in (408, 429, 500, 502, 503, 529):
                    raise LLMError(f"API error {exc.code}: {exc.read()[:200]!r}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last = exc
            sleep(2 ** attempt)
        raise LLMError(f"API unavailable after {retries} attempts: {last}")

    return call


class Cache:
    """Append-only JSONL cache of raw responses keyed by request hash."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: Dict[str, str] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    self.data[row["k"]] = row["v"]
                except (json.JSONDecodeError, KeyError):
                    continue

    def get(self, key: str) -> Optional[str]:
        return self.data.get(key)

    def put(self, key: str, value: str) -> None:
        self.data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"k": key, "v": value}, ensure_ascii=False) + "\n")


def cache_key(model: str, prompt: str) -> str:
    return hashlib.sha256(f"{model}\n{SYSTEM}\n{prompt}".encode("utf-8")).hexdigest()


# ------------------------------------------------------------- passages


@dataclass
class Item:
    para: List[dict]
    idx: int           # token index within para
    target: dict       # dict that receives k / kw / c
    surface: str
    lemma: str
    pos: str
    feats: str
    senses: List[dict]
    n: int = 0         # number inside one request, set when the prompt is built
    order: List[int] = field(default_factory=list)  # order[displayed index] = real sense index


@dataclass
class Passage:
    para: List[dict]
    a: int
    b: int
    items: List[Item] = field(default_factory=list)


def _unit_ranges(para: List[dict], poem: bool) -> List[Tuple[int, int]]:
    if poem or not para:
        return [(0, len(para))] if para else []
    ranges, start, i = [], 0, 0
    while i < len(para):
        abbreviated = i > 0 and para[i].get("t") == "." and para[i - 1].get("t") in ABBREVIATIONS  # M. Seguin
        if para[i].get("p") == "PUNCT" and para[i].get("t") in SENT_END and not abbreviated:
            j = i + 1
            while j < len(para) and para[j].get("t") in CLOSERS:
                j += 1
            ranges.append((start, j))
            start, i = j, j
            continue
        i += 1
    if start < len(para):
        ranges.append((start, len(para)))
    return ranges


def build_passages(text: Dict[str, Any], include_pos=DEFAULT_POS, only: Optional[set] = None) -> List[Passage]:
    """`only`: ids of the token dicts to ask about (default: all)."""
    poem = text.get("form") == "poem"
    lexicon = text["lexicon"]
    out: List[Passage] = []
    for ch in text["chapters"]:
        for para in ch["paragraphs"]:
            for a, b in _unit_ranges(para, poem):
                items = []
                for i in range(a, b):
                    tok = para[i]
                    if only is not None and id(tok) not in only:
                        continue
                    if tok.get("p") in NON_LEXICAL or tok.get("parts") or tok["p"] not in include_pos:
                        continue
                    senses = senses_of(lexicon.get(f"{tok['l']}|{tok['p']}"))
                    if len(senses) < 2:
                        continue
                    items.append(Item(para, i, tok, tok["t"], tok["l"], tok["p"], tok.get("m", ""), senses))
                if items:
                    out.append(Passage(para, a, b, items))
    return out


def split_long(p: Passage, max_items: int) -> List[Passage]:
    """Ask about a very long passage in several requests, each with the whole passage as context.

    A La Fontaine fable can be a single stanza with 90 words to decide; in one request the candidate
    senses overflow a local model's context. Passages up to 4 * max_items words stay whole."""
    if len(p.items) <= 4 * max_items:
        return [p]
    size = 2 * max_items
    return [Passage(p.para, p.a, p.b, p.items[i:i + size]) for i in range(0, len(p.items), size)]


def group_passages(passages: List[Passage], max_items: int = 25) -> List[List[Passage]]:
    groups: List[List[Passage]] = []
    cur: List[Passage] = []
    count = 0
    for p in (part for whole in passages for part in split_long(whole, max_items)):
        if cur and count + len(p.items) > max_items:
            groups.append(cur)
            cur, count = [], 0
        cur.append(p)
        count += len(p.items)
    if cur:
        groups.append(cur)
    return groups


def _passage_text(p: Passage) -> str:
    marks = {it.idx: it.n for it in p.items}
    out: List[str] = []
    for i in range(p.a, p.b):
        tok = p.para[i]
        if tok.get("p") == "BR":
            out.append("\n")
            continue
        out.append(tok["t"])
        if i in marks:
            out.append(f"[{marks[i]}]")
        nxt = p.para[i + 1] if i + 1 < p.b else None
        if tok.get("s") and nxt is not None and nxt.get("p") != "BR":
            out.append(" ")
    return "".join(out).strip()


def rotation(n_senses: int, vote: int) -> List[int]:
    """Display order for a vote: vote 0 is the dictionary order, later votes rotate it."""
    r = vote % n_senses
    base = list(range(n_senses))
    return base[r:] + base[:r]


def make_prompt(group: List[Passage], text: Dict[str, Any], allow_gloss: bool = True,
                as_object: bool = False, vote: int = 0) -> Tuple[str, Dict[int, Item]]:
    n = 0
    by_n: Dict[int, Item] = {}
    for p in group:
        for it in p.items:
            n += 1
            it.n = n
            it.order = rotation(len(it.senses), vote)
            by_n[n] = it
    poem = text.get("form") == "poem"
    lines = [
        f"Language: {LANG_NAMES.get(text['lang'], text['lang'])}.",
        f"Work: {text['title']} by {text['author']}" + (f" ({text['year']})" if text.get("year") else "") + ".",
        "Form: verse (line breaks in the passages are verse lines)." if poem else "Form: prose.",
        "",
        "For each numbered word, choose the candidate sense that fits its meaning in its passage.",
        "",
    ]
    for k, p in enumerate(group, 1):
        lines += [f"Passage {k}:", _passage_text(p), ""]
    lines.append("Words:")
    for it in by_n.values():
        feats = ", ".join(f"{a}={b}" for a, b in parse_feats(it.feats).items())
        lines.append(f'[{it.n}] "{it.surface}" lemma "{it.lemma}", {POS_WORDS.get(it.pos, it.pos)}' + (f" ({feats})" if feats else ""))
        for shown, real in enumerate(it.order):
            sense = it.senses[real]
            tags = f" [{', '.join(sense['tags'])}]" if sense.get("tags") else ""
            lines.append(f"    {shown}: {sense['g']}{tags}")
    if as_object:
        example = ('{"answers": [{"n": 1, "sense": 0}, {"n": 2, "sense": 1}]}' if not allow_gloss else
                   '{"answers": [{"n": 1, "sense": 0}, {"n": 2, "sense": null, "gloss": "short English gloss"}]}')
        head = 'Reply with ONLY a JSON object with one key, "answers", holding one object per word, for example:'
    else:
        example = '[{"n": 1, "sense": 0}, {"n": 2, "sense": null, "gloss": "short English gloss"}]'
        head = "Reply with ONLY a JSON array with one object per word, for example:"
    lines += ["", head, example]
    if allow_gloss:
        lines += [
            'Use the index of the best candidate as "sense". Use null only if no candidate fits, and then give',
            '"gloss" with the meaning in this passage in at most 8 words. No commentary.',
        ]
    else:
        lines += ['Always give the index of the best candidate as "sense", for every word. No commentary.']
    return "\n".join(lines), by_n


def _json_payload(raw: str):
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S)  # reasoning models
    if "<think>" in text:
        raise ValueError("answer was cut off while the model was still thinking")
    m = re.search(r"\[.*\]", text, re.S)
    if m:
        return json.loads(m.group())
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        return json.loads(m.group())
    raise ValueError("no JSON in response")


def parse_response(raw: str, by_n: Dict[int, Item]) -> Dict[int, Tuple[Optional[int], Optional[str]]]:
    """Accepts a JSON array, an object holding one (e.g. {"answers": [...]}), or {"1": 0, ...}."""
    payload = _json_payload(raw)
    if isinstance(payload, dict):
        lists = [v for v in payload.values() if isinstance(v, list)]
        if lists:
            payload = lists[0]
        elif payload and all(str(k).isdigit() for k in payload):
            payload = [{"n": int(k), "sense": v} for k, v in payload.items()]
        else:
            raise ValueError("response object has no answers")
    if not isinstance(payload, list):
        raise ValueError("response is not a list")
    out: Dict[int, Tuple[Optional[int], Optional[str]]] = {}
    for obj in payload:
        if not isinstance(obj, dict):
            continue
        n = obj.get("n")
        if isinstance(n, bool) or not isinstance(n, int) or n not in by_n:
            continue
        sense = obj.get("sense")
        if sense is None:
            gloss = str(obj.get("gloss") or "").strip()[:80]
            if gloss:
                out[n] = (None, gloss)
        elif not isinstance(sense, bool) and isinstance(sense, int) and 0 <= sense < len(by_n[n].senses):
            out[n] = (sense, None)
    return out


def apply_results(
    by_n: Dict[int, Item], results: Dict[int, Tuple[Optional[int], Optional[str]]],
    protect_rules: bool = False,
) -> Tuple[int, int]:
    """Write the model's choices into the tokens. Returns (applied, kept_rules).

    With protect_rules, a decision made by a rule (gender, reflexive, case) stands even
    if the model disagrees: deterministic signals beat a small model's guess.
    """
    applied = kept = 0
    for n, (sense, gloss) in results.items():
        target = by_n[n].target
        rule_reasons = [w for w in target.get("kw", []) if w != "context"]
        if protect_rules and rule_reasons and "k" in target and sense != target["k"]:
            kept += 1
            continue
        if sense is not None:
            if target.get("k") != sense:
                target["kw"] = []
            target["k"] = sense
            target.pop("c", None)
        else:
            target.pop("k", None)
            target["c"] = gloss
            target["kw"] = []
        target["kw"] = list(dict.fromkeys(target.get("kw", []) + ["context"]))
        applied += 1
    return applied, kept


def annotate_with_llm(
    text: Dict[str, Any], client: Optional[Client], *, cache: Optional[Cache] = None,
    model: str = DEFAULT_MODEL, include_pos=DEFAULT_POS, max_items: int = 25,
    dry_run: bool = False, log: Callable[[str], None] = print,
    allow_gloss: bool = True, as_object: bool = False, protect_rules: bool = False,
    votes: int = 1, only: Optional[set] = None,
) -> Dict[str, int]:
    """Ask the model to choose senses. With votes > 1 an answer needs every vote to agree."""
    votes = max(1, votes)
    groups = group_passages(build_passages(text, include_pos, only), max_items)
    stats = {"groups": len(groups), "items": sum(len(p.items) for g in groups for p in g),
             "requests": len(groups) * votes, "calls": 0, "cached": 0, "failed": 0,
             "applied": 0, "kept_rules": 0, "abstained": 0, "chars": 0}
    for gi, group in enumerate(groups, 1):
        answers: Dict[int, List[Tuple[Optional[int], Optional[str]]]] = {}
        by_n: Dict[int, Item] = {}
        for vote in range(votes):
            prompt, by_n = make_prompt(group, text, allow_gloss, as_object, vote)
            stats["chars"] += len(prompt)
            if dry_run:
                continue
            key = cache_key(model, prompt)
            raw = cache.get(key) if cache else None
            fresh = raw is None
            if fresh:
                try:
                    raw = client(system_for(SYSTEM, text["lang"]), prompt)  # type: ignore[misc]
                    stats["calls"] += 1
                except LLMError as exc:
                    stats["failed"] += 1
                    log(f"  request {gi}/{len(groups)} (vote {vote + 1}) failed: {exc}")
                    continue
            else:
                stats["cached"] += 1
            try:
                results = parse_response(raw, by_n)  # type: ignore[arg-type]
            except (ValueError, json.JSONDecodeError) as exc:
                stats["failed"] += 1
                log(f"  request {gi}/{len(groups)} (vote {vote + 1}): unusable answer ({exc}); keeping rule-based senses")
                continue
            if fresh and cache:
                cache.put(key, raw)  # type: ignore[arg-type]
            for n, (shown, gloss) in results.items():
                real = by_n[n].order[shown] if shown is not None else None  # undo the rotation
                answers.setdefault(n, []).append((real, gloss))
        if dry_run:
            continue
        agreed: Dict[int, Tuple[Optional[int], Optional[str]]] = {}
        for n in by_n:
            got = answers.get(n, [])
            if votes == 1:
                if got:
                    agreed[n] = got[0]
            elif len(got) == votes and got[0][0] is not None and len({g[0] for g in got}) == 1:
                agreed[n] = (got[0][0], None)
            else:
                stats["abstained"] += 1
        applied, kept = apply_results(by_n, agreed, protect_rules)
        stats["applied"] += applied
        stats["kept_rules"] += kept
    return stats


# ------------------------------------------------------------ local backend

LOCAL_PORTS = (11434, 1234, 8080)  # Ollama, LM Studio, llama.cpp / mlx_lm.server


def _get_json(url: str, timeout: float) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_local_models(base_url: str, timeout: float = 2.0) -> List[str]:
    """Model names a local OpenAI-compatible server offers (embedding models left out)."""
    data = _get_json(base_url.rstrip("/") + "/v1/models", timeout)
    names = [m["id"] for m in data.get("data", []) if isinstance(m, dict) and "id" in m]
    return [n for n in names if "embed" not in n.lower()]


def detect_local(timeout: float = 1.0) -> Optional[Tuple[str, List[str]]]:
    for port in LOCAL_PORTS:
        base = f"http://127.0.0.1:{port}"
        try:
            models = list_local_models(base, timeout)
        except (OSError, ValueError):
            continue
        if models:
            return base, models
    return None


def resolve_local(base_url: Optional[str] = None, model: Optional[str] = None) -> Tuple[str, str]:
    if base_url:
        try:
            models = list_local_models(base_url)
        except (OSError, ValueError) as exc:
            raise LLMError(f"Could not reach a model server at {base_url}: {exc}") from exc
    else:
        found = detect_local()
        if not found:
            raise LLMError(
                "No local model server found on ports " + ", ".join(map(str, LOCAL_PORTS)) + ". Start one "
                "(Ollama, LM Studio, llama.cpp server or mlx_lm.server) or pass --local-url."
            )
        base_url, models = found
    if model:
        return base_url, model
    if len(models) == 1:
        return base_url, models[0]
    raise LLMError(f"{base_url} offers several models; choose one with --model: " + ", ".join(models))


REASONING_LEVELS = ("off", "low", "medium", "xhigh", "default")


def _is_ollama(base_url: str, timeout: float = 2.0) -> bool:
    try:
        data = _get_json(base_url.rstrip("/") + "/api/tags", timeout)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and "models" in data


def detect_api(base_url: str) -> str:
    """"ollama" if the server speaks Ollama's native API, else "openai" (LM Studio, llama.cpp, ...)."""
    return "ollama" if _is_ollama(base_url) else "openai"


def local_client(
    base_url: str, model: str, timeout: int = 300, max_tokens: Optional[int] = None,
    json_mode: bool = True, api: str = "openai", reasoning: str = "off",
    temperature: float = 0.2, num_ctx: int = 8192,
    warn: Optional[Callable[[str], None]] = None,
) -> Client:
    """Chat client for a model server on this machine. Standard library only.

    api="openai"  /v1/chat/completions (LM Studio, llama.cpp, mlx_lm.server, Ollama's compatibility layer)
    api="ollama"  /api/chat, Ollama's own API: the only Ollama route that honours `think` and
                  `num_ctx` (Ollama otherwise gives 4K tokens of context on smaller GPUs)

    reasoning: off | low | medium | xhigh | default. Qwen3.8 thinks at length by default, which
    wrecks short JSON answers, so the default here is "off". "default" sends no thinking control.
    Optional request fields a server rejects with HTTP 400 are dropped one by one and remembered.
    """
    if reasoning not in REASONING_LEVELS:
        raise ValueError(f"reasoning must be one of {', '.join(REASONING_LEVELS)}")
    if api not in ("openai", "ollama"):
        raise ValueError("api must be openai or ollama")
    if max_tokens is None:
        max_tokens = 2048 if reasoning == "off" else 8192  # thinking spends the budget first
    base = base_url.rstrip("/")
    say = warn or (lambda msg: print(msg, file=sys.stderr))
    dropped: set = set()
    optional = ["think", "format"] if api == "ollama" else ["response_format", "chat_template_kwargs"]

    def build(system: str, prompt: str) -> Tuple[str, Dict[str, Any]]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        if api == "ollama":
            body: Dict[str, Any] = {
                "model": model, "stream": False, "messages": messages,
                "options": {"temperature": temperature, "num_ctx": num_ctx, "num_predict": max_tokens},
            }
            if json_mode and "format" not in dropped:
                body["format"] = "json"
            if reasoning != "default" and "think" not in dropped:
                body["think"] = False if reasoning == "off" else reasoning
            return base + "/api/chat", body
        body = {"model": model, "stream": False, "messages": messages,
                "temperature": temperature, "max_tokens": max_tokens}
        if json_mode and "response_format" not in dropped:
            body["response_format"] = {"type": "json_object"}
        if reasoning != "default" and "chat_template_kwargs" not in dropped:
            body["chat_template_kwargs"] = (
                {"enable_thinking": False} if reasoning == "off"
                else {"enable_thinking": True, "reasoning_effort": reasoning})
        return base + "/v1/chat/completions", body

    def call(system: str, prompt: str) -> str:
        data: Any = None
        for _ in range(len(optional) + 1):
            url, body = build(system, prompt)
            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                         headers={"content-type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read()[:200]
                nxt = next((k for k in optional if k not in dropped and k in body), None)
                if exc.code in (400, 422) and nxt:
                    dropped.add(nxt)
                    if nxt in ("think", "chat_template_kwargs"):
                        say("Note: the server rejected the thinking control, so the model may think at "
                            "length. Use --local-api ollama (for Ollama) or a server started with --jinja.")
                    continue
                raise LLMError(f"local model server error {exc.code}: {detail!r}") from exc
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                raise LLMError(f"Could not reach the local model server at {base_url}: {exc}. Is it running?") from exc
        try:
            if api == "ollama":
                msg = data["message"]
                content, thinking = msg.get("content") or "", msg.get("thinking") or ""
            else:
                msg = data["choices"][0]["message"]
                content = msg.get("content") or ""
                thinking = msg.get("reasoning_content") or msg.get("reasoning") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("unexpected reply from the local model server") from exc
        if not content.strip() and thinking:
            raise LLMError("The model spent its whole answer budget thinking and never answered. "
                           "Use --reasoning off, or a model without a thinking mode.")
        return content

    return call


@dataclass
class Settings:
    """Everything that differs between backends, in one place."""
    client: Client
    label: str                 # goes into the cache key and the file's annotation
    allow_gloss: bool = True   # may the model write a gloss of its own?
    as_object: bool = False    # ask for {"answers": [...]} (works with JSON mode)
    protect_rules: bool = False
    max_items: int = 25
    votes: int = 1


def model_size_b(name: str) -> Optional[float]:
    """Parameter count in billions read from a model name ("qwen3.5:4b-q4_K_M", "gemma4:e2b", "Qwen3.5-9B")."""
    m = re.search(r"(?:^|[^a-z0-9.])e?(\d+(?:\.\d+)?)b(?![a-z])", name.lower())
    return float(m.group(1)) if m else None


def make_settings(
    backend: str = "anthropic", model: Optional[str] = None, local_url: Optional[str] = None,
    max_items: Optional[int] = None, local_api: str = "auto", reasoning: str = "off",
    temperature: float = 0.2, num_ctx: int = 8192, votes: Optional[int] = None,
) -> Settings:
    if backend == "local":
        base, name = resolve_local(local_url, model)
        api = detect_api(base) if local_api == "auto" else local_api
        client = local_client(base, name, api=api, reasoning=reasoning, temperature=temperature, num_ctx=num_ctx)
        votes = votes or 2
        size = model_size_b(name)
        if max_items is None:
            max_items = 4 if (size is not None and size <= 5) else 8  # smaller model, smaller batches
        bits = ([] if reasoning == "off" else [f"think={reasoning}"]) + ([f"votes={votes}"] if votes > 1 else [])
        label = f"local:{name}" + (f"[{','.join(bits)}]" if bits else "")
        return Settings(client, label, allow_gloss=False, as_object=True, protect_rules=True,
                        max_items=max_items, votes=votes)
    name = model or DEFAULT_MODEL
    return Settings(anthropic_client(name), name, max_items=max_items or 25, votes=votes or 1)


def add_cli_args(ap) -> None:
    g = ap.add_argument_group("LLM sense choice")
    g.add_argument("--backend", choices=["anthropic", "local"], default="anthropic",
                   help="anthropic (needs ANTHROPIC_API_KEY) or local (a model server on this machine)")
    g.add_argument("--model", default=None, help="model name (default: claude-sonnet-5-5, or the one local model found)")
    g.add_argument("--local-url", default=None, help="local server address (default: look for Ollama, LM Studio, llama.cpp)")
    g.add_argument("--local-api", choices=["auto", "openai", "ollama"], default="auto",
                   help="auto uses Ollama's native API when the server is Ollama (needed to control thinking)")
    g.add_argument("--reasoning", choices=list(REASONING_LEVELS), default="off",
                   help="thinking of local models: off (default), low, medium, xhigh, or default (send nothing)")
    g.add_argument("--temperature", type=float, default=0.2,
                   help="local models; Qwen advises against greedy decoding, so not 0 (default 0.2)")
    g.add_argument("--num-ctx", type=int, default=8192, help="context window requested from Ollama (default 8192)")
    g.add_argument("--max-items", type=int, default=None,
                   help="words per request (default 25; local: 8, or 4 for models of 5B or less)")
    g.add_argument("--votes", type=int, default=None,
                   help="ask each question N times with the options rotated and keep only unanimous answers "
                        "(default 1; local: 2). Use 1 for speed.")


def settings_from_args(args) -> Settings:
    return make_settings(
        args.backend, args.model, args.local_url, args.max_items,
        getattr(args, "local_api", "auto"), getattr(args, "reasoning", "off"),
        getattr(args, "temperature", 0.2), getattr(args, "num_ctx", 8192), getattr(args, "votes", None))
