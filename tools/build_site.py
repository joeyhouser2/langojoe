"""Build a static copy of the reader for web hosting.

    python tools/build_site.py            # writes site/
    python tools/build_site.py --out dist

The output holds only what the reader needs: reader/, data/library.json and the
texts it lists. Upload the folder to any static host (Netlify, Cloudflare Pages,
GitHub Pages, S3). No server code runs there; reading progress stays in each
visitor's browser.
"""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REDIRECT = """<!doctype html>
<meta charset="utf-8">
<title>LangoJoe</title>
<link rel="icon" href="reader/icons/langojoe.ico">
<meta http-equiv="refresh" content="0; url=reader/">
<a href="reader/">Open LangoJoe</a>
"""


NOT_FOUND = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found \u00b7 LangoJoe</title>
<link rel="icon" href="/reader/icons/langojoe.ico">
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #e8ecea; color: #17222d;
         font-family: "EB Garamond", "Iowan Old Style", "Palatino Linotype", Georgia, serif; }
  @media (prefers-color-scheme: dark) { body { background: #10181f; color: #e6ecea; } a { color: #5cc0b6; } }
  main { max-width: 30rem; padding: 2rem; }
  h1 { font-weight: 500; font-size: 2.2rem; margin: 0 0 0.5rem; }
  p { font-size: 1.2rem; line-height: 1.5; }
  a { color: #2b7a73; }
</style>
<main>
  <h1>Page not found</h1>
  <p lang="fr"><i>Rien ne sert de courir\u2009; il faut partir \u00e0 point.</i></p>
  <p>This address does not exist. <a href="/reader/">Go to the LangoJoe library</a>.</p>
</main>
</html>
"""

# Cloudflare static assets: send the bare domain straight to the reader.
REDIRECTS = "/ /reader/ 301\n"
ROBOTS = "User-agent: *\nAllow: /\n"


def chapter_keys(paragraphs) -> set[str]:
    keys = set()
    for para in paragraphs:
        for tok in para:
            for part in tok.get("parts") or [tok]:
                if part.get("l") is not None and part.get("p"):
                    keys.add(f"{part['l']}|{part['p']}")
    return keys


def para_hash(para: list) -> str:
    """Same as pipeline.translate.para_hash (kept here so the build needs only the standard library)."""
    words = "\u0001".join(t.get("t", "") for t in para)
    return hashlib.sha1(words.encode("utf-8")).hexdigest()[:10]


def english_for(text: dict, tr: dict | None, ci: int) -> list | None:
    """The chapter's English, one list of [start, end, text] per paragraph; None where a paragraph
    changed since it was translated, and None overall when nothing matches."""
    if not tr or ci >= len(tr.get("chapters", [])):
        return None
    paras = text["chapters"][ci]["paragraphs"]
    got = tr["chapters"][ci]["paragraphs"]
    if len(got) != len(paras):
        return None
    out = [(g["u"] or None) if g.get("h") == para_hash(p) else None for p, g in zip(paras, got)]
    return out if any(out) else None


def split_text(text: dict, texts_dir: Path, tr: dict | None = None) -> str:
    """Write <id>/index.json (everything but the chapters' contents) and <id>/<n>.json per chapter.

    Each chapter file carries only the dictionary entries its words use, and its English
    ("en") when data/translations has it. Returns the folder name.
    """
    folder = texts_dir / text["id"]
    folder.mkdir(parents=True)
    lexicon = text["lexicon"]
    index = {k: v for k, v in text.items() if k not in ("chapters", "lexicon")}
    index["split"] = True
    if tr:
        index["english"] = tr.get("model", "")
    index["chapters"] = [{"title": ch["title"]} for ch in text["chapters"]]
    dump = lambda obj: json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    (folder / "index.json").write_text(dump(index), encoding="utf-8")
    for n, ch in enumerate(text["chapters"]):
        keys = chapter_keys(ch["paragraphs"])
        part = {"paragraphs": ch["paragraphs"], "lexicon": {k: lexicon[k] for k in sorted(keys) if k in lexicon}}
        en = english_for(text, tr, n)
        if en:
            part["en"] = en
        (folder / f"{n}.json").write_text(dump(part), encoding="utf-8")
    return text["id"]


def stamp_assets(reader: Path) -> str:
    """Add ?v=<content hash> to the page's script, style and module addresses.

    Browsers and Cloudflare's edge may keep an old app.js even after a deploy; a new
    address for every change makes them fetch the new code. Returns the version.
    """
    files = sorted(p for p in reader.rglob("*") if p.suffix in {".js", ".css", ".html"})
    digest = hashlib.sha1()
    for p in files:
        digest.update(p.relative_to(reader).as_posix().encode())
        digest.update(p.read_bytes())
    version = digest.hexdigest()[:10]
    index = reader / "index.html"
    html = index.read_text(encoding="utf-8")
    html = re.sub(r'((?:src|href)="(?:js/app\.js|style\.css|fonts/fonts\.css))"', rf'\1?v={version}"', html)
    index.write_text(html, encoding="utf-8")
    for js in (reader / "js").glob("*.js"):
        code = js.read_text(encoding="utf-8")
        code = re.sub(r'(\bfrom\s+"\./[\w.-]+\.js)"', rf'\1?v={version}"', code)
        js.write_text(code, encoding="utf-8")
    return version


def load_site_settings() -> dict:
    """data/site.json: texts hidden from the hosted library, and what each text's parts are called."""
    path = ROOT / "data" / "site.json"
    site = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {"hidden": set(site.get("hidden", [])), "parts": site.get("parts", {})}


def build(out: Path) -> int:
    if out.resolve() == ROOT:
        raise SystemExit("Refusing to build into the project folder itself.")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "reader", out / "reader",
                    ignore=shutil.ignore_patterns("package.json", "node_modules"))
    library = json.loads((ROOT / "data" / "library.json").read_text(encoding="utf-8"))
    site = load_site_settings()
    library["texts"] = [t for t in library["texts"] if t["id"] not in site["hidden"]]
    for meta in library["texts"]:
        if meta["id"] in site["parts"]:
            meta["parts"] = site["parts"][meta["id"]]
    (out / "data" / "texts").mkdir(parents=True)
    if (ROOT / "data" / "sources.json").exists():
        shutil.copy2(ROOT / "data" / "sources.json", out / "data" / "sources.json")
    total = 0
    for meta in library["texts"]:
        src = ROOT / "data" / "texts" / meta["file"]
        total += src.stat().st_size
        tr_path = ROOT / "data" / "translations" / meta["file"]
        tr = json.loads(tr_path.read_text(encoding="utf-8")) if tr_path.exists() else None
        meta["dir"] = split_text(json.loads(src.read_text(encoding="utf-8")), out / "data" / "texts", tr)
        if tr:
            meta["english"] = True
    (out / "data" / "library.json").write_text(json.dumps(library, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "index.html").write_text(REDIRECT, encoding="utf-8")  # fallback for hosts without _redirects
    (out / "404.html").write_text(NOT_FOUND, encoding="utf-8")
    (out / "_redirects").write_text(REDIRECTS, encoding="utf-8")
    (out / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    version = stamp_assets(out / "reader")
    print(f"Built {out} with {len(library['texts'])} texts ({total / 1e6:.1f} MB of text data), version {version}.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    return build(ap.parse_args().out)


if __name__ == "__main__":
    raise SystemExit(main())
