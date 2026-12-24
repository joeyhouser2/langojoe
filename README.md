# LangoJoe

A reading tool for French, German and Polish classics, verse included, in the spirit of
[Kevilex](https://www.kevilex.com/): click any word to see its dictionary form, what its ending
means, and **the meaning that fits this sentence**, in the margin beside the text. It is built
around historical spelling and poetry: Montaigne's "icy", Goethe's "daß" and a poet's "ew'gen"
are shown as printed and explained in their modern form.

## Quick start

On Windows, extract the ZIP and double-click **Create Desktop Shortcut.cmd** once. Open
**LangoJoe** from your desktop. The shortcut needs Python 3.9 or newer and Google Chrome or
Microsoft Edge (Chrome is used when both are installed). Closing
the LangoJoe window stops its local server after a short delay. The desktop reader saves reading
progress in its own browser profile between launches.

To open the reader in your usual browser, run:

```
python serve.py
```

Your browser opens at http://127.0.0.1:8765/. The library includes the full *Candide* and *Faust I*,
four short prose excerpts, two original verse pastiches, and a shelf of easier classics (A1 to B1).
The hosted site leaves out the excerpts and pastiches except Montaigne, and names each text's parts
(scenes, fables, tales); both are set in `data/site.json`:

| French | German |
|---|---|
| *Chansons enfantines*: seven traditional songs, from *Au clair de la lune* to *Savez-vous planter les choux* (A1) | Hey, *Fabeln für Kinder*, 10 rhymed fables (1833, A1) |
| Ésope, twelve fables in Chambry's prose translation, from *Le Renard et les Raisins* to *Le Laboureur et ses Enfants* (1927, A1) | Grimm, *Der süße Brei*, *Die Sterntaler* (1857 text, A1) |
| Ésope, twelve more, from *Le Loup et le Chien* to *La Grenouille médecin et le Renard* (1927, A1) | Hey, *Fabeln für Kinder*, 10 more rhymed fables (1833, A1) |
| | Grimm, *Der alte Großvater und der Enkel*, *Der goldene Schlüssel*, *Das eigensinnige Kind*, *Das Hirtenbüblein* (1857 text, A1) |
| Ronsard, *Mignonne, allons voir si la rose* (1550, verse, B1) | Lessing, *Fabeln*, 12 fables (1759, B1) |
| La Fontaine, *Fables*, five from Book I (1668, verse, B1) | Goethe, *Heidenröslein*, *Wandrers Nachtlied*, *Ein Gleiches* (1771 to 1780, verse, A2) |
| Perrault, *Le petit Chaperon rouge* (1697, A2) | Claudius, *Abendlied* (1779, verse, B1) |
| Perrault, *Cendrillon* (1697, B1) | Grimm, *Rotkäppchen*, *Die Bremer Stadtmusikanten*, *Hänsel und Gretel* (1812, A2) |
| Perrault, *Les Fées* (1697, A2) | Grimm, *Der Wolf und die sieben jungen Geißlein*, *Frau Holle*, *Dornröschen* (1812, A2) |
| La Fontaine, five more fables, from *Le Chêne et le Roseau* to *La Laitière et le Pot au lait* (1668 to 1678, verse, B1) | Hebel, *Kannitverstan* (1808, B1) |
| Leprince de Beaumont, *La Belle et la Bête* (1756, 1806 edition, B1) | Hoffmann, *Der Struwwelpeter*, 8 stories (1845, verse, A2) |
| Perrault, *Le Chat botté* (1697, A2) | Grimm, *Aschenputtel*, *Sneewittchen*, *Rumpelstilzchen*, *Rapunzel* (1857 text, A2) |
| Perrault, *La Barbe-Bleue* (1697, B1) | Busch, *Max und Moritz* (1865, verse, B1) |
| Daudet, *La chèvre de monsieur Seguin* (1866, B1) | Heine, 4 poems with *Die Lore-Ley* (1827, B1) |
| Verlaine, 3 poems with *Chanson d’automne* (1866, B1) | Goethe, *Erlkönig*, *Der Zauberlehrling* (1782, B2) |
| Hugo, *Demain, dès l’aube*, *Vieille chanson du jeune temps* (1856, B1) | Rilke, 4 poems with *Der Panther* (1907, B2) |
| Maupassant, *La Parure* (1884, B2) | Kafka, *Vor dem Gesetz*, *Eine kaiserliche Botschaft* (1915, C1) |
| Rimbaud, *Le Dormeur du val*, *Ma Bohême* (1870, B2) | |
| Du Bellay, *Heureux qui, comme Ulysse* (1558, original spelling, B2) | |
| Baudelaire, *L’Albatros*, *L’Invitation au voyage* (1857, C1) | |

The Polish shelf, below French and German in the library:

| Level | Polish |
|---|---|
| A1 | Jachowicz, *Bajki*, 8 rhymed fables; Konopnicka, 10 poems for children |
| A2 | Konopnicka, *Stefek Burczymucha* and 5 more; Andersen, *Dziewczynka z zapałkami* (tr. Niewiadomska); Niewiadomska, *Legendy polskie* (Lech, Krakus, Wanda, Popiel, Piast); Kraszewski, *Dziad i baba* |
| B1 | Fredro, 5 fables; Krasicki, 14 fables (1779); Kraszewski, *Kwiat paproci*; Oppman, 3 legends of Warsaw |
| B2 | Mickiewicz, *Powrót taty*, *Pani Twardowska*; Sienkiewicz, *Janko Muzykant*; Prus, *Katarynka* |
| C1 | Mickiewicz, 4 *Sonety krymskie* and *Pan Tadeusz*, Book 1; Kochanowski, *Fraszki* and *Treny* (16th century) |

The Polish texts come from [Wolne Lektury](https://wolnelektury.pl/), whose editions of these public-domain
works may be reused freely. What Polish needs beyond the other two languages is in `pipeline/polish.py`:
endings that are words of their own (zrobiłem is zrobił + em), dictionary forms checked against Wiktionary's
tables, spellings from before 1936 and plainer wording for prepositions. `data/lexicon_extra/pl.txt` holds
meanings written by hand for about 450 words Wiktionary's extract lacks.

Ronsard, La Fontaine and the German texts keep their period spelling; Perrault is in the 1902
edition's modern spelling. Sources: Project Gutenberg (La Fontaine, Lessing, Grimm) and Wikisource
(Perrault, Ronsard, Goethe, Claudius, Hey, the short Grimm tales, Ésope in Émile Chambry's 1927 translation, the songs, from Weckerlin 1870
and *Chansons populaires enfantines*). *Frère Jacques* was typed from the traditional text because
the Wikisource edition has its words only inside the score. In Hey's fables the speaker
abbreviations (Kn., V.) are written out (Knabe:, Vogel:). The full works and the new classics have model-selected word
senses (local Qwen3.8 27B, two votes). Python 3.9 or newer is sufficient to read them.

In the reader: click a word, or use the left and right arrow keys. The word panel can say the word
or its line or sentence aloud, and **Read aloud** reads the chapter from the selected stanza or
paragraph, in modern spelling. This uses the voices built into the browser: Chrome and Edge usually
include online French, German and Polish voices; otherwise install the speech packs in
Windows Settings, Time & language, Speech. The panel's **Origin** section is Wiktionary's
etymology for the word. Press 1 for Learning, 2 for
Known, 0 to reset. Learning words appear under Review (1, 3, 7, 14, 30, 60 day ladder). Progress
is stored in your browser's local storage. Review cards show the meaning that fit the passage, and
for verse the line the word came from.

**How to use** (`#/guide`, linked from the top bar) walks a new reader through every feature in
eight short steps, with a still example of the word panel.

When a word's origin names an Ancient Greek, Latin or Old English root, the Origin section links
it to sister readers: a Greek root opens in the [Kevilex](https://kevilex.com/) dictionary,
Old English roots link to Kevilex and Latin roots to [Lectio](https://lectio.studiuminstitute.org/).

**My words** lists every saved word for a language, Learning and Known, with its meaning and the
sentence it was saved from. Search ignores accents (`etre` finds *être*). Words can be moved between
Learning and Known or removed there. **Export backup** saves a JSON file of all words; **Import
backup** merges one in (it never removes words, and keeps whichever copy is further along), which
is how to move words to another browser or device.

## Hosting on the web

The reader is a static site; nothing runs on the server.

```
python tools/build_site.py      # writes site/ (reader + texts, about 29 MB, no lexicons)
```

Upload `site/` to any static host (Netlify, Cloudflare Pages, GitHub Pages, S3). Reading progress
and review cards stay in each visitor's browser. The desktop shortcut and `serve.py` keep working
as before.

To package the project for another PC, `python tools/build_zip.py` rewrites
`LangoJoe-laptop.zip` (no lexicons; rebuild them on that machine if you want to add texts there).

## Sentence-aware definitions

A dictionary entry lists several senses. LangoJoe picks the one that fits, in three layers. Each
decision is stored in the text file, so the reader needs no server and no API key.

1. **Rules** (`pipeline/senses.py`, free, always on). Uses the tagger's output, and only where the
   senses actually differ on the signal, so it never takes credit for a choice it did not make:
   * gender: masculine *livre* is a book, feminine *la livre* is a pound
   * reflexive: a reflexive pronoun in the same clause selects *s'ouvrir* over *ouvrir*
   * case: German *in* with the dative means inside, with the accusative into; contractions use
     their own article (*im*, *ins*)
   * register: archaic senses are demoted in modern prose, never promoted in verse
   The panel says why: "Here: into, to (takes the accusative here)".
2. **Claude pass** (`pipeline/llm_senses.py`, optional). For meaning questions rules cannot settle
   (is *fin* the end or the aim?). It sends each sentence, or each whole stanza for verse, with the
   numbered candidate senses, and takes back an index or a short gloss of its own when no listed
   sense fits. Indexes are validated, answers are cached on disk, and a failed request leaves the
   rules' choice in place. Words the model glossed itself are flagged "no listed sense fits".
   ```
   python -m pipeline.enrich_senses data/texts/my-poem.json --llm --dry-run   # size of the job
   export ANTHROPIC_API_KEY=...                                              # your key
   python -m pipeline.enrich_senses data/texts/my-poem.json --llm
   ```
   Or add `--llm-senses` to `process_text`. By default only nouns, verbs, adjectives and adverbs
   with two or more senses are sent, about 25 words per request. With this backend the text of the
   work goes to Anthropic's API, so use it for public domain literature. Change the model with
   `--model`. To keep everything on your machine, use a local model (next section).
3. **Reader.** Shows the chosen sense first, other meanings under "Other meanings", and the
   order of the dictionary when nothing was decided.

### Using a model on your own machine

`--backend local` talks to any OpenAI-compatible server running locally: Ollama, LM Studio,
llama.cpp's `llama-server`, or `mlx_lm.server` on a Mac. It needs no extra Python packages and
nothing leaves your computer. LangoJoe looks for a server on ports 11434, 1234 and 8080 and uses
the model it finds (if there are several, pick one with `--model`).

```
python -m pipeline.llm_eval --backend local                       # 1. is this model any good?
python -m pipeline.enrich_senses data/texts/x.json --llm --backend local --dry-run
python -m pipeline.enrich_senses data/texts/x.json --llm --backend local
```

Step 1 matters. Small models are much less reliable than Claude at French and German word
senses, so the check runs 17 hand-written ambiguous words (prose and verse) through the exact
prompts used for real texts and tells you whether the model is good, usable or weak. Try a few
models and keep the best one.

#### Choosing a model (December 2026)

From model cards, Ollama's documentation and community reports from March to November 2026.
Local-model behaviour changes quickly, and the sources disagree in places (noted below), so
check `ollama list` and the model page for exact names and sizes.

| Memory | Try first | Also try |
|---|---|---|
| about 8 GB | `qwen3.5:4b` (3.3 to 4 GB) | `gemma4:e2b` |
| about 16 GB | `qwen3.5:9b` (6.6 to 7.6 GB) | `gemma4:e4b` (about 6 to 9 GB) |
| 24 GB or more | `qwen3.8:27b` (about 18 GB) | `gemma4:12b` |

* **There is no Qwen3.8 below 27B**, so on smaller machines Qwen3.5 (February to March 2026) is
  still the newest Qwen you can run. Qwen4-Max is API-only; smaller open Qwen4 models are
  promised but have no names or dates yet.
* **Qwen or Gemma for French and German?** Benchmarks favour Qwen3.5 overall, but on the
  multilingual MMMLU test Qwen3.5-4B and Gemma 4 E4B are effectively tied (76.1 against 76.6),
  and some early community reports preferred Gemma on German and French. Neither claim is about
  word senses, so do not take either on trust: run the check below on both.
* **Thinking.** Sources disagree on whether Qwen3.5's small models think by default (several say
  they ship with it off, others say they think). LangoJoe sends an explicit "no thinking" request
  either way (`--reasoning off`), so it does not matter. Gemma is not a thinking model, so that
  request is ignored, or rejected and dropped with a one-time note. For Qwen3.8-27B the default is
  the deepest reasoning level and one report measured 21 minutes against 137 seconds, so leaving
  it off matters most there. Levels `low`, `medium` and `xhigh` exist (`--reasoning`), and `default`
  sends no control at all.
* **Ollama needs its native API for this.** Ollama's OpenAI-compatible endpoint is reported to
  ignore `think`, and its `generate` endpoint ignores it for Qwen3.5; the `chat` endpoint honours
  it. Ollama also gives only 4K tokens of context on smaller GPUs unless asked. When the server
  is Ollama, LangoJoe automatically uses `/api/chat` with `think` and `num_ctx` (`--num-ctx`,
  default 8192). Force a route with `--local-api openai|ollama`.
* **llama.cpp:** start `llama-server` with `--jinja` (otherwise the model's template is not used).
  LangoJoe then switches thinking off through `chat_template_kwargs`.
* **Temperature.** Qwen advises against greedy decoding because it can loop, so the local default
  is 0.2, not 0 (`--temperature`).

```
ollama pull qwen3.5:9b
ollama pull gemma4:e4b
python -m pipeline.llm_eval --backend local --model qwen3.5:9b
python -m pipeline.llm_eval --backend local --model gemma4:e4b
```

The check reports two numbers, because the model is allowed to decline:

* **precision**: of the words it decided, how many were right. This is what a reader experiences.
* **coverage**: how many of the 17 it decided at all.

Pick on precision first, then coverage. A model that is right 95% of the time on a third of the
words is better for learning than one that is right 70% of the time on all of them.

Because small models guess more, the local backend is stricter than the Claude one:

* smaller batches (8 words per request, 4 for models of 5B or less) and a plain JSON-object
  answer format,
* **two votes by default** (`--votes`): small models tend to pick whichever option is listed
  first, so each question is asked twice with the options rotated, and an answer is kept only if
  both votes choose the same sense. Disagreement means the word is left undecided and shows its
  dictionary senses in the usual order. A wrong "Here:" misleads a learner more than none does.
  It doubles the work; use `--votes 1` for speed,
* the model must pick a listed sense, it cannot write a gloss of its own,
* a decision made by a rule (gender, reflexive, case) is never overridden by the model.

Each processed file records which model made its choices (`llm:local:<model>`). Re-running
`enrich_senses` recomputes every choice from scratch (rules, then model, with answers cached),
so hand edits to `k` in a text file are overwritten.

## Poetry

Add `--form poem` to `process_text`:

* Stanzas (blank-line separated) and verse lines are kept; the reader numbers lines (1, then every
  fifth) and shows each line on its own line.
* Poetic elisions are restored: *hab'* to habe, *ew'ge* to ewige, *glüh'n* to glühen, *geht's* to
  geht es. A built-in table covers common ones, and with a lexicon loaded, a trailing apostrophe is
  expanded only when stem plus *e* is a real word and the stem alone is not, so quotation marks
  and possessives are left alone.
* Whole stanzas go to the tagger and to the Claude pass as one passage, so the analysis sees the
  sentence across line breaks.
* Review cards show the verse line.
* Use `--chapter-pattern` to split an anthology into poems at their title lines.

## English translations

Texts with a file in `data/translations/` get a **Show English** switch in the reader (off by
default), which puts an English version to the right of each paragraph or line of verse (below it on phones), and the word panel gets
**Translate this sentence**. The English is a machine translation made for this site by a local
model, a help for when you are stuck, not a literary version.

    python -m pipeline.translate data/texts/esope-fables.json --backend local --model qwen3.8:27b

Sentences (whole stanzas in verse) go to the model in small batches; answers are cached in
`data/cache/translations.jsonl`, so a rerun only asks for what is missing. Each paragraph is
stored with a hash of its words, and the site build leaves out English whose paragraph has
since changed.

Lines corrected by hand are in `data/translation_fixes.json`. They are put back after every run;
after editing the file, apply it with:

    python -m pipeline.translate data/texts/faust-1.json --fixes-only

## Listen mode

**Listen mode** above a text plays it hands-free with the browser's own voices: each sentence (two
lines at a time in verse) in the original, then in English, then the original again more slowly.
My words has the same for the words being learned. Nothing is recorded or sent anywhere, so the
sound depends on the voices installed on the device, and phones usually stop it when the screen
locks; the page keeps the screen on while it plays. The logic is in `reader/js/listen.js`.

## Checking the grammar

The tagger makes mistakes a learner cannot spot. Two steps correct them, and `process_text` applies
both, so reprocessing a text keeps its corrections:

* **Rules** in `pipeline/corrections.py` fix habits that are always wrong for a reader, such as the
  French model filing *je* under *moi* and *mon* under *son*.
* **`data/corrections.json`** holds single words. `pipeline/check_tags.py` finds candidates: it
  looks up every reading the dictionary allows for a form and asks a local model, without showing
  the tagger's answer, which one fits. Where it disagrees with the tagger it is asked again.

      python -m pipeline.check_tags data/texts/hey-fabeln.json --model qwen3.8:27b
      # read data/work/tag-review/hey-fabeln.json, set "ok": false on wrong suggestions, then
      python -m pipeline.check_tags data/texts/hey-fabeln.json --accept
      python -m pipeline.corrections data/texts/hey-fabeln.json --backend local --model qwen3.8:27b

  The last step also chooses meanings for the words that changed; all others keep theirs.

## Pictures

`python tools/fetch_art.py` downloads the chapter pictures listed in its table from Wikimedia
Commons, keeping only files marked public domain or CC0. It saves 900 px copies in `reader/art/`
and writes `art.json`; the reader shows each picture under its chapter title with artist, year
and licence, and the Sources page lists them all. Commons rate-limits downloads, so run it again
later to fetch any it reports as failed.

## Adding a real text

You need two things once per language: a dictionary and (recommended) a tagger.

1. **Dictionary.** From the French, German or Polish page under https://kaikki.org/dictionary/ download the
   postprocessed JSONL file (the link is at the bottom of each language page; kaikki.org marks
   these downloads as deprecated, so check the page for the current location). Then:
   ```
   python -m pipeline.build_lexicon --jsonl path/to/French.jsonl --out data/lexicon/fr.sqlite
   python -m pipeline.build_lexicon --jsonl path/to/German.jsonl --out data/lexicon/de.sqlite
   ```
   The lexicon format changed with this version: rebuild any lexicon built earlier.
2. **Tagger (optional but better).** `pip install stanza`. The first run downloads the model. Without
   it the pipeline looks forms up in the dictionary: no context, so ambiguous forms get the most
   common part of speech and the gender and case rules have less to work with.
3. **Text.** Find a book number on gutenberg.org (it is in the page URL), then:
   ```
   python -m pipeline.gutenberg 12345 --out data/raw/my-book.txt
   python -m pipeline.process_text --lang de --input data/raw/my-book.txt \
       --id my-book --title "Title" --author "Author" --year 1800 --level B2 \
       --era historical --form poem --lexicon data/lexicon/de.sqlite \
       --chapter-pattern "^[A-ZÄÖÜ][^a-z]+$"
   ```
   Use `--era historical` for pre-reform spelling. Reload the reader and the text is in the library.

Always skim the first poem or chapter of a new text. Automatic analysis is good, not perfect, and
each file records how it was made ("... unreviewed, senses:rules+llm") until you fix it.

## How it works

```
raw text -> tokenise -> restore elisions -> normalise old spelling -> tag -> attach senses
         -> rule-based sense choice -> (optional) Claude sense choice -> JSON
```

* `pipeline/normalize.py` maps printed words to modern spellings before tagging. A hand-curated
  dictionary comes first, then a few safe rules (long s; German th to t with an exceptions list for
  names and loanwords). Wiktionary variants are a lower-priority fallback. It is conservative on
  purpose: a wrong "correction" puts the wrong lemma in front of a learner.
* `pipeline/tokens.py` handles French elision, German poetic elision, verse line breaks and
  sentence splitting.
* `pipeline/analyze.py` has the Stanza and dictionary analyzers and splits contractions.
* `pipeline/lexicon.py` builds a SQLite lexicon from Wiktionary: senses with their tags and noun
  gender, an index of inflected forms, and a table of archaic spellings.
* `pipeline/senses.py` and `pipeline/llm_senses.py` choose senses (above).
* `reader/` is a static web app with no build step. `js/vocab.js`, `js/morph.js` and
  `js/senses.js` are pure logic with tests.

Each processed text is one JSON file in `data/texts/` (checked by `pipeline/schema.py`). Tokens use
short keys: `t` printed form, `n` modern spelling, `l` lemma, `p` part of speech (`BR` marks a verse
line break), `m` morphology (Universal Dependencies features), `s` whitespace follows, `parts` for
contractions, `k` index of the chosen sense, `kw` the reasons, `c` a gloss written for this
context. Lexicon entries hold `senses: [{g, tags}]`.

## Tests

```
python -m unittest discover -s tests      # pipeline, senses, poetry, LLM layer, local backend, Polish (165 tests)
node tests/test_reader_logic.mjs          # reader logic (30 tests)
python -m pipeline.schema data/texts/*.json
python tools/make_samples.py              # regenerate the sample texts
```

## Status and honest limits

Verified in the build environment: tokenisation, spelling and elision normalisation, lexicon
building, the dictionary analyzer, the text-to-JSON pipeline for prose and verse (using a small fake
Wiktionary extract), the sense rules, the model layer against a **fake client** and, for the
local backend, a **stand-in HTTP server** on loopback that behaves like Ollama or LM Studio
(request format, JSON-mode fallback, model detection, reasoning-block stripping, rule protection,
caching, error messages, all three command-line tools), all reader logic, and the reader in a
headless browser (verse, sense display, review, phone layout, no console errors).

On December 4, 2026, the final local Qwen3.8 27B pass used two votes per word and finished with
zero failed requests. The saved reader files contain 9,816 model-selected senses in *Candide* and
9,316 in *Faust I*. The choices have not been reviewed word by word.

**Remaining verification:**

* the **live Anthropic API call**. The request follows the documented Messages API format, but it
  has never been sent. Try `--dry-run` first, then one short poem.
* accuracy across local models. The recorded enrichment run counts model decisions. The separate
  `python -m pipeline.llm_eval --backend local` check scores decisions on 17 hand-written cases.
* the sense rules on **real Wiktionary data**. They are tested on hand-made entries. Two
  assumptions need checking on your first lexicon: that noun gender is readable from each entry's
  head template text (for example "livre m (plural livres)"), and that German prepositions carry a
  tag or gloss prefix naming their case ("with dative" or "(+ dative)"). If a signal is missing,
  the rules simply abstain, so the worst case is no choice, not a wrong one.

### Real-data findings (Candide, Faust I; kaikki French and German, Stanza 1.11)

Lexicons: French 98,664 entries, German 94,578. Output: 34,288 words of Candide and 30,752 of
Faust I, both validating. Share of words with no dictionary sense: 2.6% and 3.6% (about 1.7% and
1.0% of those are proper nouns). Problems the first run exposed, now fixed and covered by
`tests/test_real_data_variants.py`:

* Wiktionary's "archaic variant" table rewrote living words: *das* to *dass* (400 times), *im*
  to "inoffizieller Mitarbeiter", *cette* to *Sète* (85), *peut* to *put*, *Ferne* to *Fern*.
  Variants are now dropped when the word is a headword in any capitalisation, a plain inflection
  of its target, or a current form of another word; glosses and phrases are no longer accepted
  as targets.
* Stanza returns unusable lemmas on historical text ("zeihen|ziehen", "daß", *ils* to *eux*,
  *ziehn* to *ziehnen*). `Lexicon.repair_lemma` checks each lemma against the dictionary and
  falls back to the printed form. About a third of the previously empty entries were this.
* Spelled-out numbers had no entry; Roman numerals are still skipped on purpose.
* Fetching from a mirror skipped the Gutenberg boilerplate stripping (1,000 English words of
  licence text in Candide). `pipeline.gutenberg` strips it, so use that tool.
* Rules chose a sense for about 465 to 480 words of each text. The subsequent local model pass
  selected additional senses for ambiguous content words and abstained when its two votes disagreed.

Known gaps:
* German *-ne* contractions are covered only where listed (*goldne*, *goldnen*). French
  verb-pronoun forms (*dit-il*, *Prête-moi*) are repaired in texts processed since December 21;
  *Candide* and *Faust I* were processed before and still show the old gap.
* Voltaire's *parcequ'il* is split wrongly; Stanza's case/gender tags on historical nouns are
  sometimes wrong (*Bemühn* shown as masculine dative).
* The rules decide only gender, reflexive use and prepositional case. Meaning is left to the
  optional Claude pass, and the model can be wrong, especially in verse. It shows its work only as
  an index, so skim the choices on texts you care about.
* Spelling dictionaries cover a few dozen common variants per language; poetic elision tables
  likewise. Rabelais needs far more than Flaubert.
* No scansion or rhyme analysis, no Fraktur or OCR handling.
* The review scheduler is a simple Leitner ladder, not FSRS.

## Ideas for next steps

* Rhyme scheme and metre markers for verse (alexandrine caesura, German meter).
* A correction mode: fix a sense or lemma once and re-use it across texts.
* Sentence-level explanations and comprehension quizzes (Kevilex has both for Greek).
* Anki export, audio, import by pasting text in the browser.
