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


def build(out: Path) -> int:
    if out.resolve() == ROOT:
        raise SystemExit("Refusing to build into the project folder itself.")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "reader", out / "reader",
                    ignore=shutil.ignore_patterns("package.json", "node_modules"))
    library = json.loads((ROOT / "data" / "library.json").read_text(encoding="utf-8"))
    (out / "data" / "texts").mkdir(parents=True)
    shutil.copy2(ROOT / "data" / "library.json", out / "data" / "library.json")
    if (ROOT / "data" / "sources.json").exists():
        shutil.copy2(ROOT / "data" / "sources.json", out / "data" / "sources.json")
    total = 0
    for text in library["texts"]:
        src = ROOT / "data" / "texts" / text["file"]
        shutil.copy2(src, out / "data" / "texts" / text["file"])
        total += src.stat().st_size
    (out / "index.html").write_text(REDIRECT, encoding="utf-8")
    version = stamp_assets(out / "reader")
    print(f"Built {out} with {len(library['texts'])} texts ({total / 1e6:.1f} MB of text data), version {version}.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    return build(ap.parse_args().out)


if __name__ == "__main__":
    raise SystemExit(main())
