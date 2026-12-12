# A complete rules index, per ruleset

Date: 2026-11-30 · Status: draft for approval

## Why

The Games Master currently looks rules up through a faceted graph in TypeDB:
`query-rules`, `get-rule` and `list-facets`. That graph holds 273 entries:

- **Mythras:** 113 paraphrases, hand-written in June. None cites a source, and none
  has been checked against the vendored text.
- **CFI:** 160 entries, generated from only the Magic and Spells chapters.
- **Powers:** 9 entries, written by us.

Most of Classic Fantasy Imperative is missing from the graph: classes, equipment,
combat and monsters. Lookup works only by id or facet, and there is no full-text
search. In play this showed up as Gardwen's Rank 1 cleric abilities, which nobody
could find in the graph. Ingestion has also lost tables, such as the Know Alignment
strength table.

Gully wants two things:

- **A complete rules index inside mythras-gm.** The ORC Imperative rules ship with
  the plugin, and both are ingested in full.
- **An ingestion protocol for books people own.** Somebody who owns the full Mythras
  core or Classic Fantasy runs it on their own PDF on their own machine. The book is
  catalogued and broken into the same index, so the GM can run the fuller rules.

Every game declares which ruleset it uses. The same character can differ between
rulesets: Gardwen is a cleric in CFI and a druid in CF.

## Goals

1. **Both SRDs ingested in full.** That means every chapter of
   `vendor/mythras-srd/rules-en` and `vendor/cfi-srd/rules-en`, appendices included,
   with tables kept intact.
2. **Owned books ingested locally.** One command reads a PDF the user owns and indexes
   it on their machine, with page numbers.
3. **Search by keyword and by meaning.** "Weapon Precision" finds its entry by name,
   and "can I add DEX to sling damage" finds the same entry.
4. **Every result is cited.** Each one carries the ruleset, book, chapter and section,
   plus the page for PDFs.
5. **Named rulesets.** A campaign names exactly one ruleset, and every lookup is
   limited to it. A campaign package carries its ruleset through export and import.
6. **Sheets can vary by ruleset.** A character can have a second sheet for a
   particular ruleset, and import picks the sheet that matches the campaign.

## Non-goals

- Storing anything derived from an owned book other than its extracted text and its
  index, both local. No skeleton, summary or curated entry is ever written from an
  owned book. That rule is Gully's.
- OCR of scanned books. Owned PDFs are assumed to have a text layer.
- Writing Gardwen's CF sheet. The mechanism is in scope; the content comes later.
- Rules for games outside the Mythras family.
- Native TypeDB vector search. It is an invite-only alpha as of 3.15, so we revisit it
  when it is generally available.

## Anti-goals: these count as failures even if everything else works

- **Owned text leaves the user's machine:** in git, the plugin, campaign exports,
  artifacts, or an embedding API.
- **The GM's context fills up with rules text.** Search returns short snippets, and
  full text comes only on request.
- **The answer comes from the wrong ruleset,** for example a CFI cleric rule given in
  a CF game, with nothing to say so.
- **A player has to run Docker, a server or an API key** just to look up rules.

## Constraints

- **Engine requirements:** Python 3.11–3.13, installed with `uv` as the engine's own
  project (`skills/mythras-gm/pyproject.toml`). TypeDB stays pinned at 3.8.0.
- **Vendored text is never edited.** `vendor/README.md` forbids it. House rules go in
  the curated graph, marked as ours.
- **The plugin installs by tag.** A change reaches players only through the release
  chain: tag, then marketplace ref.
- **There are two single-process limits:**
  - Only one Qdrant client can hold a local index folder open at a time.
  - Local mode searches by brute force. That's fine at rulebook scale, about 1,240
    headings across the two SRDs, but would not suit a much larger corpus.

## Approaches considered

| | How | Trade-off |
|---|---|---|
| **A. A SQLite FTS5 file beside TypeDB** | Keyword search only | No new software, but no search by meaning |
| **B. One SQLite file per ruleset**, rules moved out of TypeDB | Keyword search, with vectors added later | One copy of everything, but the graph commands need a new backend |
| **C. Qdrant, as in Alhazen** (chosen) | Qdrant in embedded local mode (`QdrantClient(path=…)`), one folder per ruleset, local embeddings from `fastembed`; keyword (BM25 sparse) and meaning (dense) search blended with RRF in one query | No server and no API key; the cost is the one-time model download (~100 MB) and the single-process limit |

**Why C.** It came from reviewing Alhazen's Qdrant setup
(`~/skillful-alhazen/src/skillful_alhazen/utils/vector_store.py`). Gully chose it.

**What we keep from Alhazen:**
- TypeDB stays the source of truth for structure.
- Each Qdrant point gets a stable id and carries a small payload.
- Search filters on that payload.

**What we don't copy from Alhazen:**
- The Docker server: its Qdrant was simply down when Docker wasn't running.
- Voyage embeddings: they need a key and send text off the machine.
- A registry with nothing filling it: four of Alhazen's five registered collections
  have nothing that writes to them.
- Embedding queries as `"document"` instead of as queries.

## The design

### Rulesets

A ruleset is a named list of books, defined in a small YAML file.

```yaml
# rulesets/cfi.yaml (shipped)
id: cfi
title: Classic Fantasy Imperative
licence: orc
books:
  - id: cfi-srd
    title: Classic Fantasy Imperative SRD
    source: vendor/cfi-srd/rules-en      # markdown, chapter files
```

```yaml
# <rules-home>/rulesets/cf.yaml (owned, written by ingest-book)
id: cf
title: Classic Fantasy
licence: owned
skeleton: cfi          # owned rulesets borrow the nearest ORC skeleton
books:
  - id: classic-fantasy
    title: Classic Fantasy (Design Mechanism)
    source: <rules-home>/sources/classic-fantasy   # extracted pages
  - id: mythras-core
    title: Mythras
    source: <rules-home>/sources/mythras-core
```

**The rulesets:**

| Ruleset | Built from | Status |
|---|---|---|
| `mythras-imperative` | the Mythras SRD | shipped |
| `cfi` | the CFI SRD, which is self-contained | shipped; Purewater's ruleset |
| `mythras` | the Mythras core rulebook | owned |
| `cf` | the CF book and the Mythras core book | owned |

A supplement book is simply one more book in a ruleset's list.

**Where the files live.** Shipped definitions live in `skills/mythras-gm/rulesets/`.
Owned definitions live only under the rules home.

**Where an id resolves.** A ruleset id resolves to the owned definition first, then
the shipped one. **(My call.)**

**Mapping from today's `--system` values:**
- `classic-fantasy` becomes `cfi`.
- `mythras` becomes `mythras-imperative`.

### The rules home: where everything local lives

The rules home is `~/.claude/mythras-gm/rules/`, or `$MYTHRAS_RULES_HOME` if that is
set. This matches `MYTHRAS_TYPEDB_HOME`.

```
<rules-home>/
  rulesets/<id>.yaml        owned ruleset definitions
  sources/<book-id>/        extracted text of owned books, one file per page plus a manifest
  index/<ruleset-id>/       one Qdrant local folder per ruleset, shipped and owned
  index/<ruleset-id>/manifest.json   books, chunk count, embedding models, build time, chunker version
  models/                   fastembed model cache (passed as cache_dir), so nothing lands in the plugin
```

**Building is refused inside the plugin.** Index building and ingestion refuse to
write anywhere inside the plugin directory or inside any git work tree. This is
tested. `export-campaign` never reads the rules home.

**Shipped indices are built on first use.** A shipped ruleset's index is built the
first time a lookup needs it, or by `build-index` directly. It is rebuilt when the
manifest's chunker version or embedding model differs from the engine's.

### Chunking

**One chunk per section.** A section is the text under its deepest heading, with the
full heading path kept as context, for example *Combat › Special Effects › Bleed*.

**Rules for the content:**
- **Tables are never split.** A table belongs to the section it sits in.
- **Long sections split at paragraph boundaries,** never inside a table or a list.
  The size cap is the builder's choice.
- **The SRD navigation files are not ingested:** `_sidebar`, `_navbar`, `HowTo`,
  `Changelog`, `Sample`, `README` and `Style_Guide`.

**Each chunk's payload:**
- `id`: `<book-id>/<chapter-slug>/<section-path-slug>`, unique within a ruleset.
- `ruleset`
- `book`
- `chapter`
- `section_path`, a list of headings.
- `page`, for PDFs only. The SRD markdown has no pages; it is cited by chapter and
  section instead.
- `licence`: `orc`, `owned` or `ours`.
- `kind`: `source` or `curated`.
- `text`
- `rule_id`, for curated entries only.

**Curated entries are indexed too.** The curated entries that survive (see The
skeleton) go into their ruleset's index as `kind: curated`, with `rule_id` set to
their graph id. Owned rulesets get none.

### The skeleton

**Decided by Gully.** The GM needs a bare-bones map of the system and where to look
for more. Skeletons are derived **only from ORC-licensed rules**.

**Files.** There are two, both shipped and written by hand from the vendored SRDs:
`skills/mythras-gm/rulesets/mythras-imperative.skeleton.md` and
`skills/mythras-gm/rulesets/cfi.skeleton.md`. Each has 30–40 entries and comes to
about a page and a half.

**Each entry** has a name and one or two lines on what the rule is. It also has:
- `engine:`, naming the CLI command that already resolves it, or `none`;
- `more:`, a list of **topics**.
- facet tags.

```
## Classes & ranks
A class sets starting abilities; each Rank unlocks a list of class abilities, one
free pick at creation, plus HP, Luck and AP at Rank 2.
engine: none, so read the sheet and look the ability up
more: class abilities by rank -> cfi-srd/0003-classes ; ranks and advancement -> cfi-srd/0001-characters/...
facets: kind=character, phase=creation
```

**Topics resolve two ways.** In the skeleton's own ruleset, each topic is pinned to an
SRD chunk id. Every pin is checked by a test. In a ruleset that borrows the skeleton
(`skeleton:` in its YAML), the topic text runs as `search-rules` against that
ruleset's own index instead. So a CF game asking about "druid class abilities rank 1"
finds the druid in the user's book, and nothing about the druid is ever stored.

**Where the skeleton is silent.** Each skeleton ends with one entry, worded in ORC
terms, saying the active ruleset may add magic systems, classes and other rules the
skeleton doesn't list, and that the GM searches before ruling.

**Loading.** The skeleton loads once per session. A new `get-skeleton [--ruleset]`
command prints it, for the active campaign's ruleset by default, with topics already
resolved to ids or to search hints. `/mythras-gm:play` and `SKILL.md` call it at
session start.

**The old curated graph.**
- The 113 hand-written Mythras entries are retired. Their facets move onto skeleton
  entries, and `query-rules` keeps working on the skeleton.
- The 160 generated CFI magic entries are retired too. The full SRD index supersedes
  them.
- The 9 powers under `rules/magic/powers` stay as curated entries, marked as ours, and
  so does any house rule.

### Gully's books (for testing `ingest-book`)

They live in `~/Library/Mobile Documents/com~apple~CloudDocs/Documents/Personal/games/mythras/rules/`.
The key ones are encrypted, but they open with an empty password and allow text
extraction (permission flags 2868), so decrypt with `""`. The extractor needs
`cryptography`.

| Book | File | Pages | Bookmarks |
|---|---|---|---|
| Mythras core (Rev 2) | `TDM110_Mythras_Interactive_Revision_2.pdf` | 306 | 36 |
| Classic Fantasy | `Classic_Fantasy_-_TDM500.pdf` | 338 | 15 |
| Expert Set | `Classic_Fantasy_Expert_Set_-_TDM501.pdf` | 36 | none |
| Mythras Companion | `TDM111_Mythras_Companion.pdf` | 58 | 7 |
| CF Unearthed Companion | `tdm510_classic_fantasy_unearthed_companion_191124.pdf` | 336 | 16 |

Leave out RQ6, the older Interactive edition, `CF_COPY.pdf`, and the Imperative PDFs
that duplicate the SRDs. Bookmarks give chapter structure where they exist. Owned
books are tested by hand only: no test in the repo may read them, and the CI suite
uses a small PDF it generates itself.

### Search

**How a query runs:**
- `fastembed` embeds the query twice: a dense query embedding, and a BM25 sparse
  vector.
- One `query_points` call runs a prefetch on each and blends the results with RRF.
- The query is embedded as a query, not as a document.

**Embedding models.** The dense model is a small English `fastembed` model such as
`BAAI/bge-small-en-v1.5`, and the sparse model is `Qdrant/bm25`. The exact models are
the builder's choice, but they are pinned and recorded in each manifest.

**What a result contains:** the chunk id, a citation line, the score and a snippet of
about 300 characters. The full text is fetched separately.

**Scope.** A search is always limited to one ruleset:
- the campaign's ruleset by default;
- `--ruleset` overrides it;
- if the ruleset has no index, the search fails with the command that builds it.

### Commands

These are new and live in `mythras_gm.py`. Their output is JSON, like the existing
commands.

| Command | What it does |
|---|---|
| `list-rulesets` | Lists shipped and owned rulesets: books, whether each is built, chunk count and build date. |
| `build-index --ruleset ID [--rebuild]` | Builds or refreshes a ruleset's index from its books. |
| `ingest-book --pdf PATH --book-id ID --title T --ruleset ID [--check]` | Extracts an owned PDF into `sources/<book-id>/`, adds the book to the owned ruleset (creating the ruleset if needed), then builds that ruleset's index. `--check` prints the section tree and chunk counts, and writes no index. |
| `search-rules "QUERY" [--ruleset ID] [--limit N] [--book ID]` | Hybrid search. The default limit is 5. |
| `get-passage --id CHUNK_ID [--ruleset ID]` | The full text of one chunk, with its citation. |

**Changes to existing commands:**
- **`--ruleset`** replaces `--system` on `create-campaign`, `update-campaign`,
  `load-rules`, `list-rules` and `query-rules`.
  - `--system` stays as an alias that maps the old values.
  - Its choices come from the installed rulesets, not a fixed list.
- **`doctor`/`setup`** reports each ruleset's index state.

**Extracting owned PDFs** uses the `kreuzberg` Python library, for text by page, the
headings and the tables. It sits in an optional dependency group, `ingest`, so players
who never ingest a book never install it.

**How headings are found in a PDF** is the builder's choice: from kreuzberg's markdown
output, or by font-size heuristics. That makes `--check`, read by a human, the quality
gate before indexing.

### Campaigns and character sheets

**A campaign declares its ruleset.** `campaign.yaml` gets a `ruleset:` key, which
import reads and export writes. Today the campaign's `system` is not carried through
export or import at all.

**Unknown ruleset on import.** If a package names a ruleset that isn't installed, it
still imports, with a warning. Rules search then fails until that ruleset is built or
ingested.

**Packages without a ruleset.** A package with no `ruleset:` defaults to
`mythras-imperative`, as today. Purewater's `campaign.yaml` gets `ruleset: cfi` in its
own repository's next release.

**Sheets per ruleset.**
- **The default sheet** is `characters/<kind>/<slug>.json`, as now.
- **A ruleset sheet** is `characters/<kind>/<slug>.<ruleset>.json`, for example
  `gardwen.cf.json`. It is a complete sheet, not a diff, and has the same character id.
- **On import:** if `<slug>.<campaign-ruleset>.json` exists, it is loaded instead of
  the default.
- **On export:** the in-play sheet is written back to whichever file it came from.
  Other sheets are copied through untouched.

### The rules-lookup agent and the GM docs

`agents/rules-lookup.md`:
- uses `search-rules` first, then `get-passage` or `get-rule` to settle the answer;
- falls back to `query-rules` facets for situation-shaped questions;
- keeps its fifteen-line answer limit;
- now cites book and section in the ruling.

The rules sections of `USAGE.md` and `SKILL.md` gain the same commands. The memory
note "query the rules graph, don't grep" stays true.

## Testing

**The chunker:**
- headings become section paths;
- tables stay whole (the Know Alignment strength table survives);
- the navigation files are skipped.

**Golden searches on `cfi`:** about ten pairs of question and expected chunk. For
example, "add dex to sling damage" should find Weapon Precision, and "cleric rank 1
abilities" should find Cleric.

**Scoping:**
- a search on one ruleset never returns another ruleset's chunks;
- a missing index gives the build hint.

**Rules home:**
- a build refuses a target inside the plugin or a git work tree;
- an export contains nothing from the rules home.

**Campaigns:**
- `ruleset:` survives a round trip through export and import;
- an unknown ruleset imports with a warning;
- the `--system` alias still works.

**Sheets:**
- a variant sheet is chosen on import and written back on export;
- the default sheet is used when no variant exists.

**PDF ingest:** tested with a small generated PDF (headings, a table, three pages).
Page numbers must survive into the payload, and `--check` must write no index.

**Heavy tests are marked slow.** Tests that download embedding models carry the
marker; the fast suite uses a stub embedder.

## Left to the builder

- Dense model choice and chunk size cap.
- How headings are found in PDFs.
- How to handle the single-process lock. Suggestion: retry briefly, then give a clear
  error.
- The stub-embedder design.
- How to order the work into releases, though the shipped SRD index should land before
  owned-book ingestion.
