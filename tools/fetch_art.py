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
import io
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
    # Polish texts
    ("jachowicz-bajki", 0, "Szkolne przygody Pimpusia Sadełko page 0005.jpg", "Unknown illustrator", "1922", "A kitten, from an edition of Konopnicka's Szkolne przygody Pimpusia Sadełko"),
    ("jachowicz-bajki", 5, "Józef Chełmoński - Pierwszy skowronek 1895.jpg", "Józef Chełmoński", "1895", "Children in a meadow listen to the first skylark"),
    ("konopnicka-wiersze", 0, "Nowe latko ilustracja page10.png", "Piotr Stachiewicz", "1896", "A willow in the snow, from Konopnicka's Nowe latko"),
    ("konopnicka-wiersze", 4, "Nowe latko ilustracja page25.png", "Piotr Stachiewicz", "1896", "Storks at their nest, from Konopnicka's Nowe latko"),
    ("konopnicka-wiersze", 5, "PL Maria Konopnicka - Na jagody page017.jpg", "Unknown illustrator", "1913", "In the forest, from an edition of Konopnicka's Na jagody"),
    ("konopnicka-wiersze", 7, "Carl Friedrich Deiker Hasen am Feldrand.jpg", "Carl Friedrich Deiker", "before 1892", "Watchful hares at the edge of a field"),
    ("konopnicka-wiersze", 8, "Maria Konopnicka - Szczęśliwy światek (1895) page 16a.png", "Unknown illustrator", "1895", "Geese on a village road, from Konopnicka's Szczęśliwy światek"),
    ("konopnicka-wiersze-2", 1, "Szkolne przygody Pimpusia Sadełko page 0008.jpg", "Unknown illustrator", "1922", "A kitten, from an edition of Konopnicka's Szkolne przygody Pimpusia Sadełko"),
    ("konopnicka-wiersze-2", 5, "Nowe latko ilustracja page13.png", "Piotr Stachiewicz", "1896", "Carol singers with their star, from Konopnicka's Nowe latko"),
    ("andersen-zapalki", 0, "Hans Andersen's Fairy Tales (1888) - p. 233.png", "Unknown illustrator", "1888", "The little match girl, from an English edition of Andersen"),
    ("niewiadomska-legendy", 0, "Chronica Polonorum Lech & Czech.jpg", "Unknown woodcutter, for Maciej Miechowita's chronicle", "1519", "Lech and Czech, the legendary brothers"),
    ("niewiadomska-legendy", 1, "Wawel Dragon from Cosmographia by Munster 1550.jpg", "Unknown woodcutter, for Sebastian Münster's Cosmographia", "1550", "The dragon below Wawel hill"),
    ("niewiadomska-legendy", 3, "Chronica Polonorum, Pompilius II.jpg", "Unknown woodcutter, for Maciej Miechowita's chronicle", "1519", "King Popiel and the mice"),
    ("niewiadomska-legendy", 4, "Paulin Gardzielewski - Angels Visiting Piast.jpg", "Paulin Gardzielewski", "around 1900", "Two strangers visit Piast"),
    ("fredro-bajki", 1, "Constable Donkeys in the stable.JPG", "John Constable", "early 19th century", "Donkeys in a stable"),
    ("fredro-bajki", 3, "Melchior d' Hondecoeter - Cocks Fighting - 68.015 - Rhode Island School of Design Museum.jpg", "Melchior d'Hondecoeter", "around 1663", "Two cocks fighting"),
    ("krasicki-bajki", 4, "Nowe latko ilustracja page16.png", "Piotr Stachiewicz", "1896", "Wolves in the snow, from Konopnicka's Nowe latko"),
    ("kraszewski-kwiat-paproci", 0, "Franciszek Kostrzewski - Sobótka 1869.jpg", "Franciszek Kostrzewski", "1869", "Midsummer bonfires on St John's Eve"),
    ("oppman-legendy", 1, "Basilisk aldrovandi.jpg", "Unknown woodcutter, for Ulisse Aldrovandi", "1640", "A basilisk, from Aldrovandi's natural history"),
    ("oppman-legendy", 2, "AGAD Herb Warszawy 1652.png", "Unknown painter", "1652", "The siren in the arms of Old Warsaw, on the cover of a city account book"),
    ("mickiewicz-ballady", 0, "Franciszek Kostrzewski - Powrót z jarmarku.jpg", "Franciszek Kostrzewski", "around 1850", "Coming home from the fair, with a wayside pillar"),
    ("mickiewicz-ballady", 1, "Ilustracja do \"Pani Twardowskiej\" Adama Mickiewicza 1858 (96538317).jpg", "William Colley Wrankmore", "1858", "The devil runs from Mrs Twardowska"),
    ("sienkiewicz-janko", 0, "Jacek Malczewski - Janko Muzykant 1892.jpg", "Jacek Malczewski", "1892", "Janko Muzykant"),
    ("prus-katarynka", 0, "Alois Greil Der Drehorgelspieler.jpg", "Alois Greil", "1872", "A barrel organ player and his audience"),
    ("mickiewicz-sonety", 0, "Aivazovsky Shepherds with a flock of sheep.jpg", "Ivan Aivazovsky", "1872", "Shepherds with a flock of sheep at sunset"),
    ("mickiewicz-sonety", 1, "A Moonlit Night on the Crimean Coast).jpg", "Ivan Aivazovsky", "19th century", "A moonlit night on the Crimean coast"),
    ("mickiewicz-sonety", 2, "Hovhannes Aivazovsky - The Ninth Wave - Google Art Project.jpg", "Ivan Aivazovsky", "1850", "The Ninth Wave"),
    ("mickiewicz-sonety", 3, "Carlo Bossoli Khanpalast von Bachcisaraj 1857.jpg", "Carlo Bossoli", "1857", "The khan's palace at Bakhchysarai"),
    ("pan-tadeusz-1", 0, "Leonard Ludwik Straszyński - Zosia in th e Morning - MNK II-a-1243 - National Museum in Kraków.jpg", "Leonard Straszyński", "1863", "Zosia in the morning"),
    ("kochanowski-wiersze", 4, "Jan Matejko - Jan Kochanowski nad zwłokami Urszulki (1862).png", "Jan Matejko", "1862", "Kochanowski mourns his daughter Urszula"),
    # French and German classics added in December 2026
    ("perrault-chat-botte", 0, "Lechatbotte1.jpg", "Gustave Doré", "1867", "Le Chat botté calls for help for his master, from Doré's illustrations of Perrault"),
    ("perrault-barbe-bleue", 0, "Barbebleue1.jpg", "Gustave Doré (later coloured)", "1862", "La Barbe-Bleue hands over the keys"),
    ("daudet-chevre", 0, "La Chèvre de monsieur Seguin de Daudet.jpg", "Flammarion edition", "1904", "The opening page in an illustrated edition of Lettres de mon moulin"),
    ("maupassant-parure", 0, "La Parure - Gil Blas.jpg", "Théophile Steinlen", "1893", "La Parure on the cover of Gil Blas illustré"),
    ("verlaine-poemes", 0, "Dornac Paul Verlaine 1892.jpg", "Dornac", "1892", "Paul Verlaine in a Paris café, photograph"),
    ("verlaine-poemes", 1, "Paul Verlaine by Cazals (Il pleure dans mon coeur).jpg", "Frédéric-Auguste Cazals", "1896", "Verlaine in the rain, with the poem's first lines"),
    ("hugo-poemes", 0, "Charles Hugo - Victor Hugo on the Rock of the Exiles - Google Art Project.jpg", "Charles Hugo", "c. 1853", "Victor Hugo in exile on Jersey, photographed by his son"),
    ("hugo-poemes", 1, "Atelier Nadar - Victor Hugo (1802-1885), Schriftsteller (Zeno Fotografie).jpg", "Atelier Nadar", "c. 1883", "Victor Hugo in old age, photograph"),
    ("rimbaud-poemes", 0, "Carjat Arthur Rimbaud 1872.jpg", "Étienne Carjat", "c. 1872", "Arthur Rimbaud at seventeen, photograph"),
    ("dubellay-ulysse", 0, "Joachim du Bellay - Gaultier, Léonard - btv1b105812319.jpg", "Léonard Gaultier", "1622", "Joachim du Bellay"),
    ("baudelaire-poemes", 0, "Charles Baudelaire MET DP109640.jpg", "Étienne Carjat", "c. 1863", "Charles Baudelaire, photograph"),
    ("grimm-maerchen-3", 0, "Aschenputtel.jpg", "Alexander Zick", "19th century", "Aschenputtel and the doves"),
    ("grimm-maerchen-3", 1, "Franz Jüttner Schneewittchen 5.jpg", "Franz Jüttner", "c. 1905–10", "Sneewittchen and the seven dwarfs"),
    ("grimm-maerchen-3", 2, "J. E. Rogers, Rumpelstiltzchen.jpg", "J. E. Rogers", "1870", "Rumpelstilzchen and the miller's daughter"),
    ("grimm-maerchen-3", 3, "Arthur Rackham Rapunzel.jpg", "Arthur Rackham", "1909", "The enchantress climbs up to Rapunzel"),
    ("heine-gedichte", 0, "Moritz Daniel Oppenheim Portrait Heinrich Heine.jpeg", "Moritz Daniel Oppenheim", "1831", "Heinrich Heine"),
    ("heine-gedichte", 2, "Eduard Jakob von Steinle - The Lorelei - WGA21781.jpg", "Eduard von Steinle", "1864", "The Lore-Ley above the Rhine"),
    ("heine-gedichte", 3, "Heinrich Heine 1837.jpg", "Tony Johannot, engraved by Jakob Felsing", "1837", "Heine during his years in Paris"),
    ("goethe-balladen", 0, "Moritz von Schwind - Der Erlkönig - 615 - Österreichische Galerie Belvedere.jpg", "Moritz von Schwind", "c. 1830", "The Erlkönig reaches for the child"),
    ("goethe-balladen", 1, "Tovenaarsleerling S Barth.png", "Ferdinand Barth", "1882", "The sorcerer's apprentice and the broom"),
    ("rilke-gedichte", 0, "Rainer Maria Rilke 1900.jpg", "Unknown photographer", "1900", "Rainer Maria Rilke, photograph"),
    ("rilke-gedichte", 1, "Rilke in Moscow by L.Pasternak (1928).jpg", "Leonid Pasternak", "1928", "Rilke in Moscow, painted from memory"),
    ("kafka-parabeln", 0, "Kafka1906.jpg", "Atelier Jacobi", "1906", "Franz Kafka as a young doctor of law, photograph"),
    ("kafka-parabeln", 1, "Franz Kafka 1917.jpg", "Unknown photographer", "1917", "Franz Kafka, photograph"),
    ("hoffmann-struwwelpeter", 0, "H Hoffmann Struwwel 04.jpg", "Heinrich Hoffmann", "1858", "Der böse Friederich, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 1, "H Hoffmann Struwwel 07.jpg", "Heinrich Hoffmann", "1858", "Paulinchen, Minz and Maunz, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 2, "H Hoffmann Struwwel 14.jpg", "Heinrich Hoffmann", "1858", "The hare takes aim at the hunter, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 3, "H Hoffmann Struwwel 17.jpg", "Heinrich Hoffmann", "1858", "Konrad and the tailor, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 4, "H Hoffmann Struwwel 18.jpg", "Heinrich Hoffmann", "1858", "Suppen-Kaspar, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 5, "H Hoffmann Struwwel 20.jpg", "Heinrich Hoffmann", "1858", "Zappel-Philipp pulls down the tablecloth, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 6, "H Hoffmann Struwwel 22.jpg", "Heinrich Hoffmann", "1858", "Hanns Guck-in-die-Luft, from the author's own picture book"),
    ("hoffmann-struwwelpeter", 7, "H Hoffmann Struwwel 25.jpg", "Heinrich Hoffmann", "1858", "The flying Robert, from the author's own picture book"),
    ("busch-max-moritz", 0, "Max und Moritz (Busch) 001.png", "Wilhelm Busch", "1865", "Max und Moritz"),
    ("busch-max-moritz", 1, "Max und Moritz (Busch) 010.png", "Wilhelm Busch", "1865", "Witwe Bolte's hens in the apple tree"),
    ("busch-max-moritz", 2, "Max und Moritz (Busch) 024.png", "Wilhelm Busch", "1865", "Witwe Bolte blames the dog"),
    ("busch-max-moritz", 3, "Max und Moritz (Busch) 034.png", "Wilhelm Busch", "1865", "Schneider Böck in the water"),
    ("busch-max-moritz", 4, "Max und Moritz (Busch) 045.png", "Wilhelm Busch", "1865", "Lehrer Lämpel lights his pipe"),
    ("busch-max-moritz", 5, "Max und Moritz (Busch) 060.png", "Wilhelm Busch", "1865", "Onkel Fritz and the beetles"),
    ("busch-max-moritz", 6, "Max und Moritz (Busch) 076.png", "Wilhelm Busch", "1865", "Into the oven"),
    ("busch-max-moritz", 7, "Max und Moritz (Busch) 084.png", "Wilhelm Busch", "1865", "Bauer Mecke finds the boys in the grain"),
    ("busch-max-moritz", 8, "Max und Moritz (Busch) 092.png", "Wilhelm Busch", "1865", "What the ducks were given"),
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


def as_jpeg(data: bytes) -> bytes:
    """Commons gives PNG previews of PNG files; as JPEGs they are far smaller."""
    if not data.startswith(b"\x89PNG"):
        return data
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    flat = Image.new("RGB", im.size, "white")
    flat.paste(im, mask=im.getchannel("A"))
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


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
                (OUT / name).write_bytes(as_jpeg(get(ii["thumburl"], raw=True)))
            except (RuntimeError, urllib.error.URLError) as e:
                problems.append(f"download failed, run again: {title} ({e})")
                continue
            time.sleep(12)
        with Image.open(OUT / name) as im:
            width, height = im.size
        art[f"{text_id}/{ci}"] = {
            "file": name, "w": width, "h": height, "caption": caption, "artist": artist, "year": year,
            "licence": lic, "source": ii["descriptionurl"]}
    (OUT / "art.json").write_text(json.dumps(art, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(art)} images in {OUT}")
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
