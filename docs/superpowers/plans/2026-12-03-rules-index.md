# Rules Index Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A complete, cited, ruleset-scoped rules index: both ORC SRDs searchable in full (keyword + meaning), ORC-only skeletons, owned PDFs ingested locally, campaigns and sheets that name their ruleset.

**Architecture:** A pure-logic module `rules_index.py` (rulesets, chunker, embedders, Qdrant local index, search, skeletons) and `pdf_ingest.py` (owned PDFs), wrapped by thin CLI commands in `mythras_gm.py`. TypeDB keeps the curated facet graph, which now holds skeleton entries plus our powers. Qdrant runs embedded (`QdrantClient(path=…)`), one folder per ruleset under the rules home.

**Tech Stack:** Python 3.11–3.13, qdrant-client (local mode), fastembed (`BAAI/bge-small-en-v1.5` dense, `Qdrant/bm25` sparse, RRF fusion), kreuzberg + pypdf + cryptography (optional `ingest` group), TypeDB 3.8 (unchanged), pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-rules-index-design.md`

## Global Constraints

- Owned text and anything derived from it never enters git, the plugin, tests, exports or committed output. Building refuses any target inside the plugin root or a git work tree.
- Skeletons are derived only from the ORC SRDs in `vendor/`. Vendored files are never edited.
- Rules home: `$MYTHRAS_RULES_HOME`, else `~/.claude/mythras-gm/rules/`.
- Ruleset ids: `mythras-imperative`, `cfi` (shipped); `mythras`, `cf` (owned). Legacy `mythras` → `mythras-imperative` when used as a system value and no owned `mythras` exists; `classic-fantasy` → `cfi`.
- Search results: id, citation, score, snippet ≤300 chars; default limit 5.
- Tests never touch live campaigns; TypeDB tests use the `throwaway_database` fixture; rules-home tests use a tmp `MYTHRAS_RULES_HOME`.
- Engine version → 1.3.0.

## Review Focus

1. A ruleset whose index is missing or stale (chunker version / model changed) → search rebuilds (shipped) or fails with the build command (owned), never silently returns old results.
2. Two processes opening the same index folder → brief retry, then a clear error naming the lock.
3. A legacy rule id cited on a sheet (`magic/power-life-support`, `magic/cfi/spell-fireball`) → `get-rule` still answers, via the retired-alias map, with the SRD passage.
4. A campaign package with `system:`-era values or no ruleset → imports as the mapped ruleset; export writes `ruleset:`.
5. An encrypted owned PDF (empty user password) → ingest decrypts and extracts; pages keep their numbers.

---

### Task 1: Rulesets, rules home, chunker

**Files:** Create `skills/mythras-gm/rules_index.py`, `skills/mythras-gm/rulesets/{mythras-imperative,cfi}.yaml`; Test `tests/test_rules_index.py`.

**Produces:** `rules_home() -> str`; `load_ruleset(id) -> dict` (owned first, then shipped; keys id,title,licence,skeleton,books[{id,title,source,kind:'markdown'|'pages'}]); `list_rulesets() -> list[dict]`; `canonical_ruleset(value) -> str`; `guard_target(path)` raises `RulesHomeError` inside plugin root or a git tree; `chunk_markdown(text, book, chapter_slug, chapter_title) -> list[Chunk]`; `chunk_ruleset(rs) -> list[Chunk]`; `Chunk` dict keys: id, ruleset, book, chapter, section_path, page, licence, kind, text.

- [ ] Tests: heading stack handles skipped levels (`#` then `####` then `##`); tables never split; long sections split at blank lines into `#2` parts; nav files skipped; Know Alignment chunk contains its strength table rows; Cleric › Ranked Abilities › Rank 1 chunk contains "Weapon Precision"; ids unique per ruleset; `guard_target` refuses plugin root and a tmp git repo; `canonical_ruleset('classic-fantasy') == 'cfi'`.
- [ ] Implement; run `pytest tests/test_rules_index.py`; commit.

### Task 2: Index and hybrid search

**Files:** Modify `rules_index.py`; `skills/mythras-gm/pyproject.toml` (+qdrant-client, fastembed); Test `tests/test_rules_search.py`.

**Produces:** `get_embedder()` (`MYTHRAS_EMBEDDER=stub` → `StubEmbedder`, else `FastEmbedder(cache_dir=<home>/models)`); `build_index(ruleset_id, rebuild=False) -> manifest`; `ensure_index(ruleset_id)` (auto-builds shipped when missing/stale, raises `IndexMissing` with the build command for owned); `search(query, ruleset_id, limit=5, book=None) -> list[{id, citation, score, snippet}]`; `get_passage(chunk_id, ruleset_id) -> {id, citation, text}` (from the chunker; no Qdrant needed); `citation(chunk) -> str`. Manifest: books, chunks, dense_model, sparse_model, chunker_version, source_fingerprint, built_at. Lock: retry 5 s on "already accessed", then `IndexLocked`.

- [ ] Tests (stub embedder): build writes manifest; keyword query finds Turn Undead; scoping — index two rulesets, results never cross; stale chunker version triggers rebuild; owned missing → `IndexMissing` message contains `ingest-book`; get_passage returns full text + citation. Slow tests (`MYTHRAS_SLOW_TESTS=1`, real fastembed): ~10 golden queries on `cfi` incl. "add dex to sling damage" → a Weapon Precision chunk, "cleric rank 1 abilities" → Cleric › Rank 1.
- [ ] Implement; run both; commit.

### Task 3: CLI commands

**Files:** Modify `mythras_gm.py`; Test `tests/test_rules_cli.py`.

**Produces:** `list-rulesets`, `build-index --ruleset [--rebuild]`, `search-rules QUERY [--ruleset] [--limit] [--book]`, `get-passage --id [--ruleset]`. Default ruleset = active campaign's (`myth-system`, canonicalised) when a campaign resolves, else `mythras-imperative`.

- [ ] Tests via `main()` with stub embedder and tmp home; JSON shape; missing owned ruleset error. Implement; commit.

### Task 4: Skeletons and get-skeleton

**Files:** Create `rulesets/mythras-imperative.skeleton.md`, `rulesets/cfi.skeleton.md`; modify `rules_index.py` (`parse_skeleton`, `resolve_skeleton(ruleset_id)`), `mythras_gm.py` (`get-skeleton`); Test `tests/test_skeletons.py`.

Entry format: `## Name`, 1–2 lines, `engine:`, `more: topic -> chunk-id ; topic -> chunk-id`, `facets: dim=value, …`. Last entry: "Beyond this map".

- [ ] Tests: every `more:` pin resolves to a real chunk id in its ruleset; 25–45 entries each; each has engine/more; a borrowing ruleset (tmp owned yaml with `skeleton: cfi`) resolves topics to `search:` hints, not ids; all 22 `mythras_effects` ids appear as `effect=` facets on the special-effects entry in both skeletons.
- [ ] Write skeletons by reading the vendored chapters; implement; commit.

### Task 5: Retire curated entries; graph loads skeletons

**Files:** Delete `rules/` Mythras pieces and `rules/magic/cfi/` (keep `rules/magic/powers/`); create `rulesets/retired-aliases.json` via `scripts/build_retired_aliases.py`; modify `cmd_load_rules`, `cmd_get_rule`, init-db loop, `_piece_system`; update the 9 powers' `links`; update `tests/test_command_smoke.py` rules fixture.

- [ ] Tests: load-rules `--ruleset cfi` loads skeleton pieces (`skeleton/cfi/<slug>`) + powers; `query-rules --facet effect=impale` returns a skeleton entry; `get-rule magic/power-life-support` and `magic/cfi/spell-fireball` answer through aliases with SRD text; every alias target resolves; legacy `myth-rule-system` rows `mythras`/`classic-fantasy` cleared on load.
- [ ] Implement; commit.

### Task 6: Campaign ruleset and sheets per ruleset

**Files:** `mythras_gm.py` (create/update-campaign `--ruleset`, `--system` alias, choices from `list_rulesets`), `campaign_io.py` (manifest `ruleset:`; variant sheets); Test `tests/test_campaign_ruleset.py`.

- [ ] Tests: `ruleset:` round-trips; missing → `mythras-imperative`; legacy `system: classic-fantasy` → `cfi`; unknown ruleset imports with a warning; `gardwen.cf.json` chosen when ruleset is `cf`, default otherwise, variants never imported as extra characters; export writes the in-play sheet back to `<slug>.<ruleset>.json` when it came from a variant (recorded in `extras._sheet_ruleset`).
- [ ] Implement; commit.

### Task 7: Agent and docs

**Files:** `agents/rules-lookup.md`, `skills/mythras-gm/USAGE.md`, `skills/mythras-gm/SKILL.md`, `commands/play.md` (get-skeleton at session start), `campaign_io.py` README text.

- [ ] Replace retired `get-rule --id cfi/...` examples with `search-rules`/`get-passage`; the contract tests (`test_command_contract.py`) still pass. Commit.

### Task 8: ingest-book

**Files:** Create `skills/mythras-gm/pdf_ingest.py`; `pyproject.toml` optional group `ingest = [kreuzberg, pypdf, cryptography]`; `mythras_gm.py` (`ingest-book`); Test `tests/test_ingest_book.py` (generates a 3-page PDF with reportlab-free raw PDF writer or pypdf).

**Produces:** `extract_pdf(path) -> list[{page, text}]` (decrypt with `""`); `pages_to_markdown(pages, outline) -> list[(page, markdown)]` (bookmarks → headings where present, else font-size/heading heuristics); `ingest_book(pdf, book_id, title, ruleset, check=False, skeleton=None)` writes `sources/<book>/page-NNNN.md` + `manifest.json`, upserts the owned ruleset yaml, builds the index unless `check`.

- [ ] Tests: generated PDF → pages numbered 1–3, a heading becomes a section, chunk payload `page` correct, `--check` writes no index, refuses a target in a git tree. Implement; commit.

### Task 9: Release prep

- [ ] Version 1.3.0 in both pyproject + plugin.json; full suite; hand-test ingest on TDM500 + TDM110; self-review; PR.
