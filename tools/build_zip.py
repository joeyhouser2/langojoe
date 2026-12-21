"""Package LangoJoe for another Windows PC (the laptop ZIP).

    python tools/build_zip.py             # writes LangoJoe-laptop.zip

Includes the reader, the pipeline, the processed texts and their source text,
the sense cache and the desktop launcher. Leaves out the lexicons and Wiktionary
dumps (hundreds of MB; rebuild them with pipeline.build_lexicon if needed).
"""
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP = [".gitignore", "Create Desktop Shortcut.cmd", "LangoJoe.ico", "LangoJoe.pyw",
       "README.md", "requirements.txt", "serve.py"]
TREES = [("pipeline", "*.py"), ("tests", "*"), ("tools", "*.py"), ("reader", "**/*"),
         ("data/work", "*.log")]


def files():
    for name in TOP:
        yield ROOT / name
    for folder, pattern in TREES:
        for p in sorted((ROOT / folder).glob(pattern)):
            if p.is_file() and "node_modules" not in p.parts and "__pycache__" not in p.parts:
                yield p
    yield ROOT / "data" / "library.json"
    yield ROOT / "data" / "sources.json"
    yield ROOT / "data" / "cache" / "senses.jsonl"
    for keep in ("data/lexicon/.gitkeep", "data/raw/.gitkeep"):
        if (ROOT / keep).exists():
            yield ROOT / keep
    library = json.loads((ROOT / "data" / "library.json").read_text(encoding="utf-8"))
    for text in library["texts"]:
        yield ROOT / "data" / "texts" / text["file"]
        if (ROOT / "data" / "translations" / text["file"]).exists():
            yield ROOT / "data" / "translations" / text["file"]
        raw =ROOT / "data" / "raw" / (text["id"] + ".txt")
        if raw.exists():
            yield raw
    for raw in ("candide.txt", "faust.txt"):
        if (ROOT / "data" / "raw" / raw).exists():
            yield ROOT / "data" / "raw" / raw


def main() -> int:
    out = ROOT / "LangoJoe-laptop.zip"
    tmp = out.with_suffix(".zip.tmp")
    seen = set()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files():
            rel = p.relative_to(ROOT).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            z.write(p, "LangoJoe/" + rel)
    tmp.replace(out)
    print(f"Wrote {out.name}: {len(seen)} files, {out.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
