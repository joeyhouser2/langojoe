"""Historical spelling normalisation for French, German and Polish.

Strategy: map every printed word to a modern spelling BEFORE tagging, so a
modern tagger (Stanza) can analyse it. Both forms are kept in the output so the
reader can show the original spelling and still explain the modern one.

This module is deliberately conservative: a hand-curated dictionary first, a
few safe rules second. Wrong "corrections" are worse than none, because they
silently put the wrong lemma in front of a learner. Extend the dictionaries as
you meet new texts, or merge in variants harvested from Wiktionary
(see lexicon.py, table `variants`).
"""
from __future__ import annotations

import re
from typing import Dict, Optional

# Early modern French (Montaigne, Rabelais, 17th century prints) -> modern.
FR_VARIANTS: Dict[str, str] = {
    "icy": "ici", "cy": "ci", "foy": "foi", "loy": "loi", "roy": "roi",
    "moy": "moi", "toy": "toi", "soy": "soi", "luy": "lui", "ainsy": "ainsi",
    "aussy": "aussi", "ny": "ni", "parmy": "parmi",
    "ie": "je", "iamais": "jamais", "iour": "jour", "iours": "jours",
    "iusques": "jusque", "jusques": "jusque", "vn": "un", "vne": "une",
    "avoit": "avait", "avoient": "avaient", "estoit": "était", "etoit": "était",
    "estoient": "étaient", "faisoit": "faisait", "disoit": "disait",
    "vouloit": "voulait", "pouvoit": "pouvait", "sçavoir": "savoir",
    "sçait": "sait", "sçay": "sais", "sçavent": "savent",
    "estre": "être", "esté": "été", "fust": "fût", "eust": "eût",
    "advertit": "avertit", "advertir": "avertir", "advis": "avis",
    "encores": "encore", "mesme": "même", "mesmes": "mêmes",
    "apres": "après", "aprés": "après", "dés": "dès",
    "long-temps": "longtemps", "tousjours": "toujours", "tousiours": "toujours",
    "vostre": "votre", "nostre": "notre", "vostres": "vos", "nostres": "nos",
    "aultre": "autre", "aultres": "autres", "autheur": "auteur",
    "escrire": "écrire", "escrit": "écrit", "escrivain": "écrivain",
    "filz": "fils", "soubs": "sous", "entree": "entrée",
    "fesait": "faisait", "fesaient": "faisaient", "fesoit": "faisait", "fesant": "faisant",
    "moeurs": "mœurs", "soeur": "sœur", "soeurs": "sœurs", "coeur": "cœur", "coeurs": "cœurs",
    "oeil": "œil", "oeuvre": "œuvre", "oeuvres": "œuvres", "voeu": "vœu", "voeux": "vœux",
    "plustost": "plutôt", "tost": "tôt",
    "cognoistre": "connaître", "paroistre": "paraître", "naistre": "naître",
    "monstrer": "montrer", "ay": "ai",
    "riviere": "rivière", "priere": "prière", "lumiere": "lumière",
    "premiere": "première", "derniere": "dernière", "matiere": "matière",
    # Ronsard (1550s) and La Fontaine (1668) prints
    "ceste": "cette", "cest": "cet", "beautez": "beautés", "cheoir": "choir",
    "desclose": "déclose", "marastre": "marâtre", "vrayment": "vraiment",
    "étoit": "était", "étoient": "étaient", "étois": "étais", "tenoit": "tenait",
    "cherchoit": "cherchait", "attiroit": "attirait", "désaltéroit": "désaltérait",
    "manquoit": "manquait", "aimoit": "aimait", "passoit": "passait",
    "prendroit": "prendrait", "aurois": "aurais", "chantois": "chantais",
    "paîrai": "paierai",
    # Leprince de Beaumont (1806 print) and La Fontaine, later books
    "tems": "temps", "long-tems": "longtemps", "sur-tout": "surtout", "par-tout": "partout",
    "enfans": "enfants", "amans": "amants", "appartemens": "appartements",
    "complimens": "compliments", "momens": "moments", "sentimens": "sentiments",
    "présens": "présents", "parens": "parents", "nétoyer": "nettoyer",
    "touchoit": "touchait", "touchoient": "touchaient", "seroit": "serait",
    "disoit": "disait", "avint": "advint",
    # Du Bellay, 1558
    "helas": "hélas", "cheminee": "cheminée", "sejour": "séjour", "aage": "âge", "basty": "bâti", "ayeux": "aïeux", "loyre": "loire",
    "cestui": "celui", "plaist": "plaît", "reverray-je": "reverrai-je",
}

# German before the 1901/1996 reforms (Goethe, Lessing, Kant, Grimm prints).
DE_VARIANTS: Dict[str, str] = {
    "daß": "dass", "muß": "muss", "müßen": "müssen", "müßte": "müsste",
    "läßt": "lässt", "laß": "lass", "paß": "pass", "naß": "nass",
    "gieng": "ging", "ward": "wurde", "kömmt": "kommt",
    "seyn": "sein", "sey": "sei", "seyd": "seid", "bey": "bei", "frey": "frei",
    "drey": "drei", "freyheit": "freiheit", "zwey": "zwei",
    "that": "tat", "thaten": "taten", "thun": "tun", "thut": "tut",
    "nemlich": "nämlich", "iezt": "jetzt", "jezt": "jetzt", "itzt": "jetzt",
    "itzo": "jetzt", "gantz": "ganz", "gantze": "ganze", "hertz": "herz",
    "hertzen": "herzen", "schmertz": "schmerz", "schmertzen": "schmerzen",
    "creutz": "kreuz", "cultur": "kultur", "kayser": "kaiser",
    "teutsch": "deutsch", "teutschen": "deutschen",
    "dämmrung": "dämmerung", "freun": "freuen", "balde": "bald",
    "goldne": "goldene", "goldnen": "goldenen", "goldner": "goldener",
    # Hebel (1808) and Grimm prints
    "seyen": "seien", "dieß": "dies", "reichthümer": "reichtümer", "wehmüthiges": "wehmütiges",
    "vermeynten": "vermeinten", "solcherley": "solcherlei", "lezten": "letzten", "lezte": "letzte",
    "todtenkleid": "totenkleid", "waaren": "waren", "rauhen": "rauen", "rauh": "rau",
    "fiengen": "fingen", "vergiengen": "vergingen", "gethan": "getan", "todtenbettchen": "totenbettchen",
    "secunden": "sekunden", "secunde": "sekunde", "nüßchen": "nüsschen", "munterm": "munterem",
    "erschrack": "erschrak", "anfieng": "anfing", "vergieng": "verging", "hieng": "hing", "empfieng": "empfing",
    "bethören": "betören", "angethan": "angetan", "übermüthig": "übermütig", "rothe": "rote", "rothen": "roten", "gemüs": "gemüse",
    "athme": "atme", "gieb": "gib", "giebt": "gibt", "entzwey": "entzwei", "oeffnete": "öffnete", "düstern": "düsteren", "trocknes": "trockenes",
    "arzenei": "arznei", "bittre": "bittere", "stühl": "stühle", "peitsch": "peitsche", "leut": "leute",
}

# Poetic elisions and contractions. Keys use a straight apostrophe; lookups fold
# the typographic one. "'s" is the clitic of "es" (geht's, ist's).
FR_POETIC: Dict[str, str] = {
    "encor": "encore", "avecque": "avec",
    # sung elisions in children's songs
    "comm'": "comme", "bell's": "belles", "lèv'": "lève", "marionnett's": "marionnettes",
    "g'nou": "genou", "coud'": "coude", "p'tit": "petit", "p'tits": "petits", "ell'": "elle",
    "un'": "une", "second'": "seconde", "troisièm'": "troisième",
}
DE_POETIC: Dict[str, str] = {
    "geh'": "gehe", "seh'": "sehe", "steh'": "stehe", "hab'": "habe",
    "wär'": "wäre", "hätt'": "hätte", "könnt'": "könnte", "möcht'": "möchte",
    "würd'": "würde", "glüh'n": "glühen", "blüh'n": "blühen", "zieh'n": "ziehen",
    "seh'n": "sehen", "geh'n": "gehen", "steh'n": "stehen", "wand'ren": "wandern",
    "wand're": "wandere", "ew'ge": "ewige", "ew'gen": "ewigen", "ew'ger": "ewiger",
    "ew'ges": "ewiges", "ew'gem": "ewigem", "heil'ge": "heilige",
    "heil'gen": "heiligen", "eig'ne": "eigene", "eig'nen": "eigenen",
    "gold'nen": "goldenen", "gold'ne": "goldene", "gold'ner": "goldener",
    "ird'schen": "irdischen", "aug'": "auge", "lieb'": "liebe", "sonn'": "sonne",
    "erd'": "erde", "seel'": "seele", "stund'": "stunde", "ruh'": "ruhe",
    "müh'": "mühe", "wang'": "wange", "gnad'": "gnade", "treu'": "treue",
    "freud'": "freude", "knab'": "knabe", "d'rum": "darum", "drum": "darum", "'s": "es",
    "gold'nes": "goldenes", "gold'nem": "goldenem", "heit'res": "heiteres", "verstorb'nen": "verstorbenen", "kist'": "kiste",
    "bäckersleut'": "bäckersleute", "dacht'": "dachte", "kron'": "krone", "g'rad": "gerade", "thu'": "tue", "eh'": "ehe", "höh'": "höhe",
    "brauch'": "brauche", "merkt'": "merkte", "lechzt'": "lechzte", "werd'": "werde", "sollt'": "sollte", "spiel'": "spiele", "d'raus": "daraus",
}
# Polish before the 1936 reform, and forms the spelling rules in polish.py cannot reach.
PL_VARIANTS: Dict[str, str] = {
    "tem": "tym", "niemi": "nimi", "temi": "tymi", "swemi": "swymi", "memi": "mymi", "któremi": "którymi",
    "wszystkiem": "wszystkim", "każdem": "każdym", "jednem": "jednym", "doktór": "doktor", "dyeta": "dieta",
    "ostróżne": "ostrożne", "paciórek": "paciorek", "wykól": "wykol", "wypłóczę": "wypłuczę", "żórawia": "żurawia",
    "łóżnice": "łożnicy", "zdala": "z dala", "napowrót": "na powrót", "naostatek": "na ostatek", "gdzietam": "gdzie tam",
    "przedemną": "przede mną", "kurytarz": "korytarz", "jenerałem": "generałem", "hijeny": "hieny",
    "niedopuszczają": "nie dopuszczają", "czemś": "czymś", "osieł": "osioł", "nadgroda": "nagroda", "znijść": "zejść", "znijdę": "zejdę",
    "wynidź": "wyjdź", "wnijście": "wejście", "trochu": "trochę", "zcicha": "z cicha", "tj": "to jest",
    "niém": "nim", "tryumfem": "triumfem", "wpośród": "wśród", "jachał": "jechał", "imie": "imię", "partyję": "partię",
    "legijonu": "legionu", "legiją": "legią", "legijonistą": "legionistą", "historyje": "historie", "rosyi": "Rosji",
    "materyjalną": "materialną", "fijołkowe": "fiołkowe", "lewkonija": "lewkonia", "krześcijańska": "chrześcijańska",
    "krzcę": "chrzczę", "uspakajało": "uspokajało", "probuje": "próbuje", "najgorętsząm": "najgorętszą",
    "usieść": "usiąść", "rzęd": "rząd", "mieśca": "miejsca", "szladem": "śladem", "klinocie": "klejnocie",
    "łzam": "łzom", "wniścia": "wejścia", "wynijdzie": "wyjdzie", "znijdzie": "zejdzie", "dajem": "dajemy",
    "pijem": "pijemy", "stoim": "stoimy", "wymościm": "wymościmy", "najdziem": "znajdziemy", "chceta": "chcecie",
    "bójta": "bójcie", "dajta": "dajcie", "schodźta": "schodźcie", "będziewa": "będziemy", "frenzlą": "frędzlą",
    "kapalusie": "kapeluszu", "pierwszybym": "pierwszy bym", "jużby": "już by", "toćby": "toć by",
    "zarazby": "zaraz by", "któremby": "którym by", "tożby": "toż by", "niemające": "nie mające",
    "trojca": "trójca", "najpierwej": "najpierw", "wszytkiś": "wszystkie", "mogłażeś": "mogłaś",
    "pocośmy": "po co", "swojem": "swoim",
    "mię": "mnie", "chróst": "chrust", "chróstu": "chrustu", "niema": "nie ma", "zdaleka": "z daleka",
    "wdal": "w dal", "zczasem": "z czasem", "nakoniec": "na koniec", "codzień": "co dzień",
    "przytem": "przy tym", "wkońcu": "w końcu", "poprostu": "po prostu", "odrazu": "od razu", "naprzykład": "na przykład",
    # Kochanowski, 16th century
    "sie": "się", "barzo": "bardzo", "wszytko": "wszystko", "wszytki": "wszystkie", "jesli": "jeśli",
    "ociec": "ojciec", "nieszczesne": "nieszczęsne", "cory": "córy", "dopiro": "dopiero", "potym": "potem",
    "ślachetne": "szlachetne", "ślachetny": "szlachetny", "ućciwym": "uczciwym", "sumnieniem": "sumieniem",
    "pódźmy": "pójdźmy", "przydziesz": "przyjdziesz", "nawysszej": "najwyższej", "napłodniejszy": "najpłodniejszy",
    "namilszej": "najmilszej", "rośmiać": "roześmiać", "zawżdy": "zawsze", "inszy": "inny",
}
POETIC = {"fr": FR_POETIC, "de": DE_POETIC}

# Heuristic "th" -> "t" rule (Thür, Theil, Muth, Noth ...). Names and loanwords
# containing a real "th" must be listed here or they will be mangled.
DE_TH_KEEP = {
    "theater", "theaters", "thema", "themen", "themas", "theorie", "theorien",
    "theologie", "theologe", "theologen", "theodor", "thekla", "therese",
    "theresia", "thermometer", "these", "thesen", "thron", "throns", "throne",
    "thronen", "thront", "thronte", "thronten", "thule", "thüringen", "thomas", "ruth", "seth", "beth", "goth", "kenneth",
}
_DE_TH_START = re.compile(r"^th(?=[aeiouäöüyr])")
_DE_TH_END = re.compile(r"(?<=[aeiouäöüyrln])th$")


def apply_case(original: str, modern: str) -> str:
    """Copy the capitalisation pattern of `original` onto `modern`."""
    if len(original) > 1 and original.isupper():
        return modern.upper()
    if original[:1].isupper():
        return modern[:1].upper() + modern[1:]
    return modern


def load_variants(lang: str) -> Dict[str, str]:
    return {"fr": FR_VARIANTS, "de": DE_VARIANTS, "pl": PL_VARIANTS}[lang]


def fold_apostrophe(text: str) -> str:
    return text.replace("\u2019", "'")


def normalize_token(
    text: str,
    lang: str,
    era: str = "historical",
    extra: Optional[Dict[str, str]] = None,
    poetic: bool = False,
) -> str:
    """Return a modern spelling for one printed word (or `text` unchanged).

    era: "modern" only fixes the long s; "historical" applies dictionaries and rules.
    poetic: also expand poetic elisions (hab', ew'ge) in a modern-era text.
    extra: lower-case variant -> modern mapping (for example harvested from
    Wiktionary). The built-in dictionaries take priority over `extra`.
    """
    t = text.replace("\u017f", "s")  # long s
    if not any(ch.isalpha() for ch in t):
        return t
    key = t.lower()

    if era == "historical":
        table = load_variants(lang)
        if key in table:
            return apply_case(t, table[key])
    if era == "historical" or poetic:
        folded = fold_apostrophe(key)
        if folded in POETIC.get(lang, {}):
            return apply_case(t, POETIC[lang][folded])
    if era != "historical":
        return t

    if lang == "de" and key not in DE_TH_KEEP:
        new = _DE_TH_START.sub("t", key, count=1)
        if new == key:
            new = _DE_TH_END.sub("t", key, count=1)
        if new != key:
            return apply_case(t, new)

    if extra and key in extra:
        return apply_case(t, extra[key])
    return t
