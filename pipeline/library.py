"""Reading the library manifest and writing processed texts."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict


def write_text(data_dir: Path, text: Dict[str, Any]) -> Path:
    out = Path(data_dir) / "texts" / f"{text['id']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(text, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out


def manifest_entry(text: Dict[str, Any]) -> Dict[str, Any]:
    words = sum(1 for c in text["chapters"] for p in c["paragraphs"] for t in p
                if t["p"] not in ("PUNCT", "NUM", "BR"))
    return {
        "id": text["id"], "title": text["title"], "author": text["author"],
        "lang": text["lang"], "year": text.get("year"), "era": text["era"],
        "form": text.get("form", "prose"),
        "level": text.get("level", ""), "file": f"{text['id']}.json",
        "chapters": len(text["chapters"]), "words": words,
        "annotation": text.get("annotation", ""),
    }


def update_manifest(data_dir: Path, text: Dict[str, Any]) -> Path:
    path = Path(data_dir) / "library.json"
    lib = {"texts": []}
    if path.exists():
        lib = json.loads(path.read_text(encoding="utf-8"))
    entry = manifest_entry(text)
    lib["texts"] = [t for t in lib["texts"] if t["id"] != entry["id"]] + [entry]
    lib["texts"].sort(key=lambda t: (t["lang"], t.get("year") or 0, t["title"]))
    path.write_text(json.dumps(lib, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
