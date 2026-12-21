"""Download the public-domain illustrations shown above chapters in the reader.

Reads the SPEC below (text id, chapter index -> Wikimedia Commons file), checks that
Commons lists each file as public domain or CC0, saves a 900 px copy in reader/art/
and writes reader/art/art.json, which the reader and the Sources page use.

    python tools/fetch_art.py          # fetch what is missing
    python tools/fetch_art.py --force  # fetch everything again

Wikimedia rate-limits clients, so this is slow on purpose.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reader" / "art"
UA = {"User-Agent": "LangoJoe-art-fetch/1.0 (open-source language reader; public-domain images only)"}
OK_LICENCES = ("public domain", "cc0", "pd")

# (text id, chapter index, Commons file, artist, year, caption)
SPEC = [
    # Goethe, Faust I: Delacroix's 1828 lithographs (Cleveland Museum of Art, CC0)
    ("faust-1", 3, "Eugène Delacroix - Illustrations for Faust- Faust in his dressing-room - 1933.145.3 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Faust in his study, from Delacroix's lithographs for Faust"),
    ("faust-1", 4, "Eugène Delacroix - Illustrations for Faust- Faust and Wagner - 1933.145.4 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Faust and Wagner on their walk"),
    ("faust-1", 5, "Eugène Delacroix - Illustrations for Faust- Faust, Méphistophélé and the barbet - 1933.145.5 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Faust, Mephistopheles and the poodle"),
    ("faust-1", 6, "Eugène Delacroix - Illustrations for Faust- Méphistophélés visits Faust - 1933.145.6 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Mephistopheles visits Faust"),
    ("faust-1", 9, "Eugène Delacroix - Illustrations for Faust- Faust seeks to allure Marguerite - 1933.145.9 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Faust approaches Gretchen in the street"),
    ("faust-1", 16, "Eugène Delacroix - Illustrations for Faust- Marguerite with the wheel - 1933.145.11 - Cleveland Museum of Art.jpg", "Eugène Delacroix", "1828", "Gretchen at her spinning wheel"),
    ("faust-1", 21, "Eugène Delacroix - Illustrations for Faust- Marguerite at church - 1933.145.14 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Gretchen in the cathedral"),
    ("faust-1", 22, "Eugène Delacroix - Illustrations for Faust- Marguerite's shadow appears to Faust - 1933.145.16 - Cleveland Museum of Art.jpg", "Eugène Delacroix", "1828", "Gretchen's apparition appears to Faust on Walpurgis Night"),
    ("faust-1", 26, "Eugène Delacroix - Illustrations for Faust- Faust in the prison of Marguerite - 1933.145.18 - Cleveland Museum of Art.tif", "Eugène Delacroix", "1828", "Faust in Gretchen's prison"),
    # Voltaire, Candide: Moreau le Jeune's engravings for the 1787 Kehl edition
    ("candide-full", 0, "Voltaire - Candide - Dambrun - Moreau.jpg", "Jean-Michel Moreau le Jeune, engraved by Dambrun", "1787", "The Baron kicks Candide out of the castle (chapter 1)"),
    ("candide-full", 4, "1755 Lisbon earthquake.jpg", "Unknown engraver", "1755", "Lisbon during the earthquake of 1 November 1755 (chapter 5)"),
    ("candide-full", 8, "Voltaire - Candide - Trière - Moreau.jpg", "Jean-Michel Moreau le Jeune, engraved by Trière", "1787", "Cunégonde finds the dead man in her room (chapter 9)"),
    ("candide-full", 10, "Candide Moreau b V.jpg", "Jean-Michel Moreau le Jeune, engraved by Villerey", "1801", "The old woman's tale (chapter 11)"),
    ("candide-full", 18, "Voltaire - Candide - Baquoy - Moreau.jpg", "Jean-Michel Moreau le Jeune, engraved by Baquoy", "1787", "“This is the price of the sugar you eat in Europe” (chapter 19)"),
    ("candide-full", 28, "Voltaire - Candide - Delignon - Moreau.jpg", "Jean-Michel Moreau le Jeune, engraved by Delignon", "1787", "Candide meets Cunégonde again at Constantinople (chapter 29)"),
    # La Fontaine: engravings after Oudry's drawings for the 1755-59 Fables
    ("lafontaine-fables", 0, "J.-B. Oudry -Fables de La Fontaine- la cigale et la fourmi.jpg", "After Jean-Baptiste Oudry, engraved by Sornique", "1755–59", "La Cigale et la Fourmi, from Oudry's illustrated edition"),
    ("lafontaine-fables", 1, "Tardieu-oudry -La Fontaine-Le corbeau et le renard.jpg", "After Jean-Baptiste Oudry, engraved by Tardieu", "1755–59", "Le Corbeau et le Renard"),
    ("lafontaine-fables", 2, "Gaillard-Oudry-La Fontaine- La grenouille.jpg", "After Jean-Baptiste Oudry, engraved by Gaillard", "1755–59", "La Grenouille qui se veut faire aussi grosse que le Bœuf"),
    ("lafontaine-fables", 3, "Ouvrier-Oudry-La Fontaine-Le rat des villes et le rat des champs.jpg", "After Jean-Baptiste Oudry, engraved by Ouvrier", "1755–59", "Le Rat de ville et le Rat des champs"),
    ("lafontaine-fables", 4, "Jean-Baptiste Oudry - Le loup et l'agneau.jpg", "Jean-Baptiste Oudry", "1740s", "Le Loup et l'Agneau (painting)"),
    ("lafontaine-fables-2", 0, "Tardieu-Oudry-La Fontaine-Le chêne et le roseau.jpg", "After Jean-Baptiste Oudry, engraved by Tardieu", "1755–59", "Le Chêne et le Roseau"),
    ("lafontaine-fables-2", 1, "Legrand-Oury-La Fontaine-Le lion et le rat.jpg", "After Jean-Baptiste Oudry, engraved by Legrand", "1755–59", "Le Lion et le Rat"),
    ("lafontaine-fables-2", 2, "Aubert-Oudry-La Fontaine-Le renard et la cigogne.jpg", "After Jean-Baptiste Oudry, engraved by Aubert", "1755–59", "Le Renard et la Cigogne"),
    ("lafontaine-fables-2", 3, "Chedel-Oudry-La Fontaine-Le lièvre et la tortue.jpg", "After Jean-Baptiste Oudry, engraved by Chedel", "1755–59", "Le Lièvre et la Tortue"),
    ("lafontaine-fables-2", 4, "Ryland-Oudry-La Fontaine-La laitière et le pot au lait.jpg", "After Jean-Baptiste Oudry, engraved by Ryland", "1755–59", "La Laitière et le Pot au lait"),
    # Perrault: Gustave Doré's plates of 1862
    ("perrault-chaperon", 0, "GustaveDore She was astonished to see how her grandmother looked.1.jpg", "Gustave Doré", "1862", "Le petit Chaperon rouge et le loup"),
    ("perrault-cendrillon", 0, "Cinderella by Gustav Dore (136548285).jpg", "Gustave Doré", "1862", "Cendrillon, from Doré's illustrations of Perrault"),
    ("perrault-fees", 0, "Les Fées Gustav Doré illustration for Charles Perrault - Il libro delle fate, Longanesi, Milano, 1891.jpg", "Gustave Doré", "1862", "Les Fées, from Doré's illustrations of Perrault"),
    ("beaumont-belle", 0, "Beauty and the Beast-1874-0012.jpg", "Walter Crane", "1874", "From Walter Crane's picture book of the tale (English edition)"),
    # Grimm: Otto Ubbelohde's illustrations for the Hessian Grimm edition, 1907–09
    ("grimm-maerchen", 0, "Otto Ubbelohde - Rotkäppchen.jpg", "Otto Ubbelohde", "1909", "Rotkäppchen"),
    ("grimm-maerchen", 1, "Otto Ubbelohde - Die Bremer Stadtmusikanten.jpg", "Otto Ubbelohde", "1909", "Die Bremer Stadtmusikanten"),
    ("grimm-maerchen", 2, "Otto Ubbelohde - Hänsel und Gretel.jpg", "Otto Ubbelohde", "1909", "Hänsel und Gretel"),
    ("grimm-maerchen-2", 0, "Otto Ubbelohde - Der Wolf und die sieben jungen Geißlein.jpg", "Otto Ubbelohde", "1909", "Der Wolf und die sieben jungen Geißlein"),
    ("grimm-maerchen-2", 1, "Otto Ubbelohde - Frau Holle.jpg", "Otto Ubbelohde", "1909", "Frau Holle"),
    ("grimm-maerchen-2", 2, "Otto Ubbelohde - Dornröschen.jpg", "Otto Ubbelohde", "1909", "Dornröschen"),
    ("grimm-kurz", 0, "Otto Ubbelohde - Der süße Brei.jpg", "Otto Ubbelohde", "1909", "Der süße Brei"),
    ("grimm-kurz", 1, "Otto Ubbelohde - Die Sterntaler.jpg", "Otto Ubbelohde", "1909", "Die Sterntaler"),
    # Aesop (Chambry's French): Arthur Rackham's drawings for the 1912 Heinemann Aesop
    ("esope-fables", 0, "Fable-Esope-Rackham 03.jpg", "Arthur Rackham", "1912", "Le Renard et les Raisins"),
    ("esope-fables", 1, "Tortoise and hare rackham.jpg", "Arthur Rackham", "1912", "La Tortue et le Lièvre"),
    ("esope-fables", 3, "Fable-Esope-Rackham 35.jpg", "Arthur Rackham", "1912", "La Cigale et les Fourmis"),
    ("esope-fables", 7, "Fable-Esope-Rackham 06.jpg", "Arthur Rackham", "1912", "Borée et le Soleil"),
    ("esope-fables", 9, "Fable-Esope-Rackham 20.jpg", "Arthur Rackham", "1912", "Le Chien qui porte de la viande"),
    ("esope-fables-2", 3, "Aesops Fables-Rackham-173.jpg", "Arthur Rackham", "1912", "Le Loup et le Héron"),
    ("esope-fables-2", 7, "Fable-Esope-Rackham-21.jpg", "Arthur Rackham", "1912", "Le Cheval et l’Âne"),
    # Single images for short texts
    ("montaigne-au-lecteur", 0, "Montaigne-Dumonstier.jpg", "Anonymous, after Dumonstier", "1578", "Michel de Montaigne, two years before the Essais appeared"),
    ("claudius-abendlied", 0, "Caspar David Friedrich - Mondaufgang am Meer - Google Art Project.jpg", "Caspar David Friedrich", "1822", "Moonrise over the Sea, a German evening landscape of the same era"),
    ("kinderlieder-fr", 0, "Jean-Antoine Watteau - Pierrot, dit autrefois Gilles.jpg", "Jean-Antoine Watteau", "c. 1718–19", "Pierrot, the moonlit figure of “Au clair de la lune”"),
    ("hebel-kannitverstan", 0, "Gezicht op het stadhuis op de Dam te Amsterdam Civilis Consilu Basilica Amstellodami So.e Vue D'Optique Répresentant L'Hotel de Ville d'Amsterdam (titel op object), RP-P-2015-5-6-4.jpg", "Unknown printmaker (Rijksmuseum)", "c. 1760–1800", "The town hall on the Dam, Amsterdam, where the story is set"),
]


def get(url: str, raw: bool = False):
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                body = r.read()
            return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(min(int(e.headers.get("Retry-After", "20")), 60) + 2 * attempt)
    raise RuntimeError(f"rate limited: {url}")


def commons_info(titles: list[str]) -> dict:
    out = {}
    for i in range(0, len(titles), 10):
        chunk = titles[i:i + 10]
        q = urllib.parse.urlencode({
            "action": "query", "format": "json", "titles": "|".join("File:" + t for t in chunk),
            "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 900})
        data = get("https://commons.wikimedia.org/w/api.php?" + q)
        for page in data["query"]["pages"].values():
            ii = (page.get("imageinfo") or [None])[0]
            if ii:
                out[page["title"][5:]] = ii
        time.sleep(3)
    return out


def main() -> int:
    force = "--force" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    info = commons_info(sorted({s[2] for s in SPEC}))
    art, problems = {}, []
    for text_id, ci, title, artist, year, caption in SPEC:
        ii = info.get(title.replace("_", " "))
        if not ii:
            problems.append(f"not found on Commons: {title}")
            continue
        lic = re.sub("<[^>]+>", "", ii["extmetadata"].get("LicenseShortName", {}).get("value", ""))
        if not lic.lower().startswith(OK_LICENCES):
            problems.append(f"licence is {lic!r}, skipped: {title}")
            continue
        name = f"{text_id}-{ci}.jpg"
        if force or not (OUT / name).exists():
            try:
                (OUT / name).write_bytes(get(ii["thumburl"], raw=True))
            except (RuntimeError, urllib.error.URLError) as e:
                problems.append(f"download failed, run again: {title} ({e})")
                continue
            time.sleep(5)
        art[f"{text_id}/{ci}"] = {
            "file": name, "caption": caption, "artist": artist, "year": year,
            "licence": lic, "source": ii["descriptionurl"]}
    (OUT / "art.json").write_text(json.dumps(art, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(art)} images in {OUT}")
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
