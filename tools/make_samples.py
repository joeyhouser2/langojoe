"""Generate the hand-annotated sample texts (public domain) in data/texts.

These exist so the reader works immediately, with no models or downloads, and so
the JSON schema has a reference implementation. Annotation was done by hand;
run the real pipeline (pipeline/process_text.py) for anything longer.

Token line format:  surface;lemma;UPOS;features;modern-spelling
Punctuation tokens are a single character.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.library import update_manifest, write_text  # noqa: E402
from pipeline.schema import validate  # noqa: E402
from pipeline.senses import annotate  # noqa: E402

CLOSERS = set(",.;:!?)\u00bb\u201d\u2026")
OPENERS = set("(\u00ab\u201e\u201c")

SG3 = "Mood=Ind|Number=Sing|Person=3"


def build(lines, lang="fr"):
    toks = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line == "@BR":
            toks.append({"t": "\n", "p": "BR"})
            continue
        if line.startswith("@"):
            toks.append(json.loads(line[1:]))
            continue
        f = line.split(";")
        if len(f) == 1 or line == ";":
            toks.append({"t": line if line == ";" else f[0], "p": "PUNCT"})
            continue
        d = {"t": f[0], "l": f[1], "p": f[2]}
        if len(f) > 3 and f[3]:
            d["m"] = f[3]
        if len(f) > 4 and f[4]:
            d["n"] = f[4]
        toks.append(d)
    for i, t in enumerate(toks):
        if t["p"] == "BR":
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if nxt is None or nxt["p"] == "BR" or nxt["t"] in CLOSERS or t["t"] in OPENERS:
            t["s"] = False
        elif lang == "fr" and t["t"].endswith(("\u2019", "'")):
            t["s"] = False  # French elision: l', qu', s' are glued to the next word
        else:
            t["s"] = True
    return toks


# ---------------------------------------------------------------- French
MONTAIGNE = build("""
C\u2019;ce;PRON;PronType=Dem
est;\u00eatre;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Pres
icy;ici;ADV;;ici
un;un;DET;Definite=Ind|Gender=Masc|Number=Sing
livre;livre;NOUN;Gender=Masc|Number=Sing
de;de;ADP
bonne;bon;ADJ;Gender=Fem|Number=Sing
foy;foi;NOUN;Gender=Fem|Number=Sing;foi
,
lecteur;lecteur;NOUN;Gender=Masc|Number=Sing
.
Il;il;PRON;Gender=Masc|Number=Sing|Person=3
t\u2019;te;PRON;Number=Sing|Person=2
advertit;avertir;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Pres;avertit
d\u00e9s;d\u00e8s;ADP;;d\u00e8s
l\u2019;le;DET;Definite=Def|Gender=Fem|Number=Sing
entr\u00e9e;entr\u00e9e;NOUN;Gender=Fem|Number=Sing
,
que;que;SCONJ
je;je;PRON;Number=Sing|Person=1
ne;ne;ADV;Polarity=Neg
m\u2019;me;PRON;Number=Sing|Person=1|Reflex=Yes
y;y;PRON
suis;\u00eatre;AUX;Mood=Ind|Number=Sing|Person=1|Tense=Pres
propos\u00e9;proposer;VERB;Tense=Past|VerbForm=Part
aucune;aucun;DET;Gender=Fem|Number=Sing
fin;fin;NOUN;Gender=Fem|Number=Sing
,
que;que;ADV
domestique;domestique;ADJ;Number=Sing
et;et;CCONJ
priv\u00e9e;priv\u00e9;ADJ;Gender=Fem|Number=Sing
.
""".strip().splitlines(), "fr")

CANDIDE = build("""
Il;il;PRON;Gender=Masc|Number=Sing|Person=3
y;y;PRON
avait;avoir;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Imp
en;en;ADP
Westphalie;Westphalie;PROPN
,
dans;dans;ADP
le;le;DET;Definite=Def|Gender=Masc|Number=Sing
ch\u00e2teau;ch\u00e2teau;NOUN;Gender=Masc|Number=Sing
de;de;ADP
monsieur;monsieur;NOUN;Gender=Masc|Number=Sing
le;le;DET;Definite=Def|Gender=Masc|Number=Sing
baron;baron;NOUN;Gender=Masc|Number=Sing
de;de;ADP
Thunder-ten-tronckh;Thunder-ten-tronckh;PROPN
,
un;un;DET;Definite=Ind|Gender=Masc|Number=Sing
jeune;jeune;ADJ;Number=Sing
gar\u00e7on;gar\u00e7on;NOUN;Gender=Masc|Number=Sing
\u00e0;\u00e0;ADP
qui;qui;PRON;PronType=Rel
la;le;DET;Definite=Def|Gender=Fem|Number=Sing
nature;nature;NOUN;Gender=Fem|Number=Sing
avait;avoir;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Imp
donn\u00e9;donner;VERB;Tense=Past|VerbForm=Part
les;le;DET;Definite=Def|Number=Plur
m\u0153urs;m\u0153urs;NOUN;Gender=Fem|Number=Plur
les;le;DET;Definite=Def|Number=Plur
plus;plus;ADV
douces;doux;ADJ;Gender=Fem|Number=Plur
.
""".strip().splitlines(), "fr")

# ---------------------------------------------------------------- German
WERTHER = build("""
Wie;wie;ADV
froh;froh;ADJ;Degree=Pos
bin;sein;AUX;Mood=Ind|Number=Sing|Person=1|Tense=Pres
ich;ich;PRON;Case=Nom|Number=Sing|Person=1
,
da\u00df;dass;SCONJ;;dass
ich;ich;PRON;Case=Nom|Number=Sing|Person=1
weg;weg;ADV
bin;sein;AUX;Mood=Ind|Number=Sing|Person=1|Tense=Pres
!
Bester;gut;ADJ;Case=Nom|Degree=Sup|Gender=Masc|Number=Sing
Freund;Freund;NOUN;Case=Nom|Gender=Masc|Number=Sing
,
was;was;PRON;PronType=Int
ist;sein;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Pres
das;der;DET;Case=Nom|Gender=Neut|Number=Sing
Herz;Herz;NOUN;Case=Nom|Gender=Neut|Number=Sing
des;der;DET;Case=Gen|Gender=Masc|Number=Sing
Menschen;Mensch;NOUN;Case=Gen|Gender=Masc|Number=Sing
!
""".strip().splitlines(), "de")

FROSCH = build("""
In;in;ADP
den;der;DET;Case=Dat|Number=Plur
alten;alt;ADJ;Case=Dat|Degree=Pos|Number=Plur
Zeiten;Zeit;NOUN;Case=Dat|Gender=Fem|Number=Plur
,
wo;wo;ADV;PronType=Rel
das;der;DET;Case=Nom|Gender=Neut|Number=Sing
W\u00fcnschen;W\u00fcnschen;NOUN;Case=Nom|Gender=Neut|Number=Sing
noch;noch;ADV
geholfen;helfen;VERB;Tense=Past|VerbForm=Part
hat;haben;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Pres
,
lebte;leben;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Past
ein;ein;DET;Case=Nom|Gender=Masc|Number=Sing
K\u00f6nig;K\u00f6nig;NOUN;Case=Nom|Gender=Masc|Number=Sing
,
dessen;der;PRON;Case=Gen|PronType=Rel
T\u00f6chter;Tochter;NOUN;Case=Nom|Gender=Fem|Number=Plur
waren;sein;AUX;Mood=Ind|Number=Plur|Person=3|Tense=Past
alle;alle;PRON;Case=Nom|Number=Plur
sch\u00f6n;sch\u00f6n;ADJ;Degree=Pos
,
aber;aber;CCONJ
die;der;DET;Case=Nom|Gender=Fem|Number=Sing
j\u00fcngste;jung;ADJ;Case=Nom|Degree=Sup|Gender=Fem|Number=Sing
war;sein;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Past
so;so;ADV
sch\u00f6n;sch\u00f6n;ADJ;Degree=Pos
,
dass;dass;SCONJ
die;der;DET;Case=Nom|Gender=Fem|Number=Sing
Sonne;Sonne;NOUN;Case=Nom|Gender=Fem|Number=Sing
selbst;selbst;ADV
,
die;der;PRON;Case=Nom|Gender=Fem|Number=Sing|PronType=Rel
doch;doch;ADV
so;so;ADV
vieles;viel;PRON;Case=Acc|Gender=Neut|Number=Sing
gesehen;sehen;VERB;Tense=Past|VerbForm=Part
hat;haben;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Pres
,
sich;sich;PRON;Reflex=Yes
verwunderte;verwundern;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Past
,
sooft;sooft;SCONJ
sie;sie;PRON;Case=Nom|Gender=Fem|Number=Sing|Person=3
ihr;sie;PRON;Case=Dat|Gender=Fem|Number=Sing|Person=3
@{"t":"ins","l":"in","p":"ADP","parts":[{"l":"in","p":"ADP"},{"l":"der","p":"DET","m":"Case=Acc|Gender=Neut|Number=Sing"}]}
Gesicht;Gesicht;NOUN;Case=Acc|Gender=Neut|Number=Sing
schien;scheinen;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Past
.
""".strip().splitlines(), "de")

# ---------------------------------------------------------------- Verse (original pastiches)
SOIR = build("""
Le;le;DET;Definite=Def|Gender=Masc|Number=Sing
soir;soir;NOUN;Gender=Masc|Number=Sing
descend;descendre;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Pres
sur;sur;ADP
la;le;DET;Definite=Def|Gender=Fem|Number=Sing
riviere;rivi\u00e8re;NOUN;Gender=Fem|Number=Sing;rivi\u00e8re
,
@BR
Et;et;CCONJ
l\u2019;le;DET;Definite=Def|Gender=Fem|Number=Sing
ombre;ombre;NOUN;Gender=Fem|Number=Sing
endort;endormir;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Pres
les;le;DET;Definite=Def|Number=Plur
vieux;vieux;ADJ;Gender=Masc|Number=Plur
moulins;moulin;NOUN;Gender=Masc|Number=Plur
;
@BR
Ie;je;PRON;Number=Sing|Person=1;Je
n\u2019;ne;ADV;Polarity=Neg
ay;avoir;VERB;Mood=Ind|Number=Sing|Person=1|Tense=Pres;ai
,
pour;pour;ADP
toute;tout;DET;Gender=Fem|Number=Sing
ma;mon;DET;Gender=Fem|Number=Sing|Poss=Yes
priere;pri\u00e8re;NOUN;Gender=Fem|Number=Sing;pri\u00e8re
,
@BR
Qu\u2019;que;ADV
un;un;DET;Definite=Ind|Gender=Masc|Number=Sing
c\u0153ur;c\u0153ur;NOUN;Gender=Masc|Number=Sing
qui;qui;PRON;PronType=Rel
s\u2019;se;PRON;Reflex=Yes
ouvre;ouvrir;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Pres
@{"t":"aux","l":"\u00e0","p":"ADP","parts":[{"l":"\u00e0","p":"ADP"},{"l":"le","p":"DET","m":"Definite=Def|Number=Plur"}]}
clairs;clair;ADJ;Gender=Masc|Number=Plur
matins;matin;NOUN;Gender=Masc|Number=Plur
.
""".strip().splitlines(), "fr")

ABEND = build("""
Der;der;DET;Case=Nom|Definite=Def|Gender=Masc|Number=Sing
Abend;Abend;NOUN;Case=Nom|Gender=Masc|Number=Sing
sinkt;sinken;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Pres
,
der;der;DET;Case=Nom|Definite=Def|Gender=Masc|Number=Sing
Wald;Wald;NOUN;Case=Nom|Gender=Masc|Number=Sing
wird;werden;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Pres
still;still;ADJ;Degree=Pos
,
@BR
Ich;ich;PRON;Case=Nom|Number=Sing|Person=1
geh\u2019;gehen;VERB;Mood=Ind|Number=Sing|Person=1|Tense=Pres;gehe
den;der;DET;Case=Acc|Definite=Def|Gender=Masc|Number=Sing
Weg;Weg;NOUN;Case=Acc|Gender=Masc|Number=Sing
,
den;der;PRON;Case=Acc|Gender=Masc|Number=Sing|PronType=Rel
niemand;niemand;PRON
will;wollen;VERB;Mood=Ind|Number=Sing|Person=3|Tense=Pres
;
@BR
Die;der;DET;Case=Nom|Definite=Def|Number=Plur
Sterne;Stern;NOUN;Case=Nom|Gender=Masc|Number=Plur
gl\u00fch\u2019n;gl\u00fchen;VERB;Mood=Ind|Number=Plur|Person=3|Tense=Pres;gl\u00fchen
@{"t":"im","l":"in","p":"ADP","parts":[{"l":"in","p":"ADP"},{"l":"der","p":"DET","m":"Case=Dat|Gender=Neut|Number=Sing"}]}
ew\u2019gen;ewig;ADJ;Case=Dat|Degree=Pos|Gender=Neut|Number=Sing;ewigen
Licht;Licht;NOUN;Case=Dat|Gender=Neut|Number=Sing
,
@BR
Und;und;CCONJ
meiner;mein;DET;Case=Dat|Gender=Fem|Number=Sing|Poss=Yes
Seele;Seele;NOUN;Case=Dat|Gender=Fem|Number=Sing
wird;werden;AUX;Mood=Ind|Number=Sing|Person=3|Tense=Pres
es;es;PRON;Case=Nom|Gender=Neut|Number=Sing|Person=3
licht;licht;ADJ;Degree=Pos
.
""".strip().splitlines(), "de")

# ---------------------------------------------------------------- Dictionary
FR_LEX = {
    "soir|NOUN": ([("evening", ["masculine"])], ""),
    "descendre|VERB": ([("to go down, to descend", []), ("to take down, to bring down", ["transitive"])], "Conjugated with \u00eatre when it means to go down."),
    "sur|ADP": ([("on, upon, over", []), ("about, concerning", [])], ""),
    "rivi\u00e8re|NOUN": ([("river (smaller than a fleuve)", ["feminine"])], "Printed riviere in early modern texts."),
    "ombre|NOUN": ([("shade, shadow", ["feminine"]), ("ghost, spirit", ["feminine", "literary"])], ""),
    "endormir|VERB": ([("to put to sleep, to lull", []), ("to bore, to dull", ["figuratively"])], ""),
    "vieux|ADJ": ([("old", [])], "Feminine: vieille."),
    "moulin|NOUN": ([("mill (windmill or watermill)", ["masculine"])], ""),
    "tout|DET": ([("all, whole, every", [])], "Toute ma pri\u00e8re = all my prayer."),
    "mon|DET": ([("my", [])], "Ma before feminine nouns, mes before plurals."),
    "pri\u00e8re|NOUN": ([("prayer", ["feminine"])], ""),
    "matin|NOUN": ([("morning", ["masculine"])], ""),
    "clair|ADJ": ([("bright, clear", []), ("light (of colour), pale", [])], ""),
    "ouvrir|VERB": ([("to open", []), ("to open up, to be opened", ["reflexive"])], "S\u2019ouvrir = to open (of its own accord), to open oneself."),
    "c\u0153ur|NOUN": ([("heart", ["masculine"]), ("courage, spirit", ["masculine"])], ""),
    "pour|ADP": ([("for", [])], ""),
    "se|PRON": ([("oneself, himself, herself, itself (reflexive)", [])], "Becomes s\u2019 before a vowel."),
    "ce|PRON": (["this, that, it (c\u2019est = it is, this is)"], ""),
    "\u00eatre|AUX": (["to be", "auxiliary of compound tenses, with reflexive verbs"], "Je me suis propos\u00e9 = I set myself (reflexive, so \u00eatre not avoir)."),
    "ici|ADV": (["here"], "Printed icy in 16th century books."),
    "un|DET": (["a, an", "one"], ""),
    "livre|NOUN": ([("book", ["masculine"]), ("pound (unit of weight or money)", ["feminine"])], "Gender decides: le livre is a book, la livre is a pound."),
    "de|ADP": (["of, from", "about"], ""),
    "bon|ADJ": (["good"], "De bonne foi = in good faith, sincerely."),
    "foi|NOUN": (["faith, trust", "good faith"], "Printed foy in older texts."),
    "lecteur|NOUN": (["reader"], ""),
    "il|PRON": (["he, it", "impersonal subject (il y a = there is)"], ""),
    "te|PRON": (["you (object)", "to you"], "Becomes t\u2019 before a vowel."),
    "avertir|VERB": (["to warn", "to inform, to notify"], "Printed advertit here; the d was an etymological spelling."),
    "d\u00e8s|ADP": (["from, as early as, since"], "Printed d\u00e9s in this edition."),
    "le|DET": (["the (masculine singular; la, les for feminine and plural)"], "Elided to l\u2019 before a vowel."),
    "entr\u00e9e|NOUN": (["entrance, entry", "start, outset"], ""),
    "que|SCONJ": (["that (introduces a clause)"], ""),
    "que|ADV": (["only (in ne ... que)"], "Je ne m\u2019y suis propos\u00e9 aucune fin que domestique et priv\u00e9e = I set myself no aim but a private, domestic one."),
    "je|PRON": (["I"], "Becomes j\u2019 before a vowel."),
    "ne|ADV": (["not (first half of ne ... pas, ne ... jamais)"], "With que it means only."),
    "me|PRON": (["me, to me", "myself (reflexive)"], "Becomes m\u2019 before a vowel."),
    "y|PRON": (["there", "in it, to it (replaces \u00e0 or dans plus a thing)"], "In il y avait it is part of the fixed phrase meaning there was."),
    "proposer|VERB": ([("to propose, to put forward", []), ("to set oneself (an aim)", ["reflexive"])], "Se proposer un but = to set oneself a goal."),
    "aucun|DET": (["no, not any (with ne)", "any (in questions or comparisons)"], ""),
    "fin|NOUN": ([("end", ["feminine"]), ("aim, purpose", ["feminine"])], ""),
    "domestique|ADJ": (["domestic, of the household", "private, personal"], ""),
    "et|CCONJ": (["and"], ""),
    "priv\u00e9|ADJ": (["private"], ""),
    "avoir|VERB": (["to have", "il y a: there is"], "Il y avait = there was (imperfect of il y a)."),
    "avoir|AUX": (["to have", "auxiliary of compound tenses"], "Avait donn\u00e9 = had given (pluperfect)."),
    "en|ADP": (["in, to (with countries and regions)"], ""),
    "Westphalie|PROPN": (["Westphalia, a region of north-western Germany"], ""),
    "dans|ADP": (["in, inside"], ""),
    "ch\u00e2teau|NOUN": (["castle, manor house"], ""),
    "monsieur|NOUN": (["Mr, sir", "gentleman"], ""),
    "baron|NOUN": (["baron"], ""),
    "Thunder-ten-tronckh|PROPN": (["invented place name: the baron\u2019s fictional castle"], "Voltaire\u2019s comic imitation of a German name."),
    "jeune|ADJ": (["young"], ""),
    "gar\u00e7on|NOUN": (["boy", "young man"], ""),
    "\u00e0|ADP": (["to, at, in"], ""),
    "qui|PRON": (["who, whom (after a preposition)", "which, that (as subject)"], ""),
    "nature|NOUN": (["nature"], ""),
    "donner|VERB": (["to give"], ""),
    "m\u0153urs|NOUN": (["customs, manners", "character, disposition"], "Always plural; the oe is a ligature."),
    "plus|ADV": (["more", "le/la/les plus + adjective: the most"], "Les plus douces = the gentlest."),
    "doux|ADJ": (["sweet, gentle, mild"], "Feminine: douce."),
}

DE_LEX = {
    "Abend|NOUN": ([("evening", ["masculine"])], ""),
    "sinken|VERB": ([("to sink, to go down", []), ("to fall, to decline", [])], ""),
    "Wald|NOUN": ([("forest, woods", ["masculine"])], ""),
    "werden|AUX": ([("to become, to get", []), ("auxiliary of the future tense", []), ("auxiliary of the passive voice", [])], "With an adjective (wird still) it means becomes."),
    "still|ADJ": ([("quiet, silent", []), ("still, motionless, calm", [])], ""),
    "gehen|VERB": ([("to go, to walk", []), ("to work, to function", [])], "Printed geh\u2019, an elision of gehe."),
    "Weg|NOUN": ([("way, path, road", ["masculine"])], ""),
    "niemand|PRON": ([("nobody, no one", [])], ""),
    "wollen|VERB": ([("to want, to wish", [])], ""),
    "Stern|NOUN": ([("star", ["masculine"])], ""),
    "gl\u00fchen|VERB": ([("to glow, to be red-hot", []), ("to burn (with passion)", ["figuratively"])], "Printed gl\u00fch\u2019n, an elision of gl\u00fchen."),
    "ewig|ADJ": ([("eternal, everlasting", [])], "Printed ew\u2019gen, an elision of ewigen."),
    "Licht|NOUN": ([("light", ["neuter"]), ("lamp, candle", ["neuter"])], ""),
    "und|CCONJ": ([("and", [])], ""),
    "mein|DET": ([("my", [])], "Meiner is the dative feminine form."),
    "Seele|NOUN": ([("soul", ["feminine"])], ""),
    "es|PRON": ([("it", [])], "Es wird licht = it grows light, it becomes bright."),
    "licht|ADJ": ([("bright, light", ["poetic"]), ("sparse, thin", [])], ""),
    "wie|ADV": (["how", "as, like"], ""),
    "froh|ADJ": (["glad, happy, cheerful"], ""),
    "sein|AUX": (["to be", "auxiliary of the perfect (with verbs of motion and change)"], ""),
    "ich|PRON": (["I"], ""),
    "dass|SCONJ": (["that (conjunction)"], "Printed da\u00df before the 1996 spelling reform; the clause verb goes to the end."),
    "weg|ADV": (["away, gone"], ""),
    "gut|ADJ": (["good"], "Bester = best (superlative: gut, besser, best-)."),
    "Freund|NOUN": (["friend (masculine; Freundin for a woman)"], ""),
    "was|PRON": (["what"], ""),
    "der|DET": (["the (masculine nominative; also das, des, dem, den, die)"], "Forms: der, die, das, des, dem, den. Das is neuter, des is genitive."),
    "der|PRON": (["who, which (relative pronoun)", "whose (dessen, deren)"], "Dessen = whose (masculine or neuter)."),
    "Herz|NOUN": (["heart (neuter)"], ""),
    "Mensch|NOUN": (["human being, person"], "Weak noun: Menschen in every case except the nominative singular."),
    "in|ADP": ([("in, inside, within", ["with-dative"]), ("into, to", ["with-accusative"])], "Dative answers wo? (where), accusative answers wohin? (where to). Ins is in + das, im is in + dem."),
    "alt|ADJ": (["old"], ""),
    "Zeit|NOUN": (["time (feminine)"], ""),
    "wo|ADV": (["where", "when (in a time clause, older style)"], ""),
    "W\u00fcnschen|NOUN": (["wishing, the act of wishing"], "Noun formed from the infinitive w\u00fcnschen (das W\u00fcnschen)."),
    "noch|ADV": (["still, yet"], ""),
    "helfen|VERB": (["to help", "to be of use, to work"], "Takes the dative. Here: wishing still worked."),
    "haben|AUX": (["to have", "auxiliary of the perfect"], ""),
    "leben|VERB": (["to live"], ""),
    "ein|DET": (["a, an", "one"], ""),
    "K\u00f6nig|NOUN": (["king"], ""),
    "Tochter|NOUN": (["daughter"], "Plural with umlaut: T\u00f6chter."),
    "alle|PRON": (["all, everyone"], ""),
    "sch\u00f6n|ADJ": (["beautiful, pretty", "nice, fine"], ""),
    "aber|CCONJ": (["but"], ""),
    "jung|ADJ": (["young"], "J\u00fcngste = youngest (superlative with a feminine ending)."),
    "so|ADV": (["so, thus", "such"], "So ... dass = so ... that."),
    "Sonne|NOUN": (["sun"], ""),
    "selbst|ADV": (["even", "-self (emphasis)"], "Die Sonne selbst = the sun itself."),
    "doch|ADV": (["yet, after all, though", "yes (contradicting a negative)"], ""),
    "viel|PRON": (["much, many"], "Vieles = much, a great deal."),
    "sehen|VERB": (["to see"], ""),
    "sich|PRON": (["oneself, himself, herself, itself (reflexive)"], ""),
    "verwundern|VERB": (["to astonish", "sich verwundern: to be astonished"], ""),
    "sooft|SCONJ": (["whenever, as often as"], "Subordinating: the verb goes to the end."),
    "sie|PRON": (["she, her", "they, them", "Sie (capitalised): you, formal"], "Ihr here is dative feminine: to her."),
    "Gesicht|NOUN": (["face"], ""),
    "scheinen|VERB": (["to shine", "to seem"], "Die Sonne schien ihr ins Gesicht = the sun shone in her face."),
}


def lexicon_for(tokens, source):
    out = {}
    for t in tokens:
        for part in t.get("parts") or [t]:
            if part["p"] in ("PUNCT", "NUM", "BR"):
                continue
            key = f"{part['l']}|{part['p']}"
            raw, note = source[key]
            senses = [{"g": x, "tags": []} if isinstance(x, str) else {"g": x[0], "tags": list(x[1])} for x in raw]
            entry = {"lemma": part["l"], "pos": part["p"],
                     "glosses": [x["g"] for x in senses], "senses": senses}
            if note:
                entry["note"] = note
            out[key] = entry
    return out


def text(tid, title, author, lang, year, era, level, chapters, source, form="prose"):
    all_tokens = [t for _, paras in chapters for p in paras for t in p]
    return {
        "id": tid, "title": title, "author": author, "lang": lang, "year": year,
        "era": era, "form": form, "level": level, "annotation": "hand-annotated sample",
        "chapters": [{"title": ct, "paragraphs": paras} for ct, paras in chapters],
        "lexicon": lexicon_for(all_tokens, source),
    }


SAMPLES = [
    text("montaigne-au-lecteur", "Au lecteur (extrait)", "Michel de Montaigne", "fr", 1580,
         "historical", "C1", [("Au lecteur", [MONTAIGNE])], FR_LEX),
    text("voltaire-candide", "Candide, chapitre 1 (extrait)", "Voltaire", "fr", 1759,
         "modern", "B2", [("Chapitre 1", [CANDIDE])], FR_LEX),
    text("goethe-werther", "Die Leiden des jungen Werthers (Auszug)", "Johann Wolfgang von Goethe", "de", 1774,
         "historical", "C1", [("Am 4. Mai 1771", [WERTHER])], DE_LEX),
    text("sample-soir-riviere", "Soir sur la rivi\u00e8re (pastiche)", "LangoJoe sample verse, original", "fr", None,
         "historical", "B2", [("Soir sur la rivi\u00e8re", [SOIR])], FR_LEX, form="poem"),
    text("sample-abendlied", "Abendlied (Pastiche)", "LangoJoe sample verse, original", "de", None,
         "historical", "B1", [("Abendlied", [ABEND])], DE_LEX, form="poem"),
    text("grimm-froschkoenig", "Der Froschk\u00f6nig (Auszug)", "Br\u00fcder Grimm", "de", 1812,
         "modern", "B1", [("Der Froschk\u00f6nig", [FROSCH])], DE_LEX),
]

# Where the rules cannot decide, a reader of the passage can. These hand choices stand in
# for what the optional LLM pass (pipeline/llm_senses.py) would write: (lemma, sense index).
HAND_SENSES = {"montaigne-au-lecteur": {"fin": 1}}


def apply_hand_senses(sample):
    for lemma, k in HAND_SENSES.get(sample["id"], {}).items():
        for ch in sample["chapters"]:
            for para in ch["paragraphs"]:
                for t in para:
                    if t.get("l") == lemma:
                        t["k"] = k
                        t["kw"] = ["context"]


if __name__ == "__main__":
    data_dir = ROOT / "data"
    lib = data_dir / "library.json"
    if lib.exists():
        lib.unlink()
    for s in SAMPLES:
        annotate(s)
        apply_hand_senses(s)
        s["annotation"] = "hand-annotated sample, senses:rules+hand"
        errs = validate(s)
        if errs:
            raise SystemExit(f"{s['id']}: {errs[:5]}")
        write_text(data_dir, s)
        update_manifest(data_dir, s)
        print("wrote", s["id"])
