# Adventure Templates Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepared adventures stored in a campaign as dormant, relatively-timed groups of agendas and beats that start on a date or a trigger, then run on the world clock, and that a storyline can take up.

**Architecture:** A thin `myth-adventure-template` record carries the start and links to ordinary agendas, beats, cast, places and plan lore. Pure functions in `mythras_engine.py` decide offsets and starts. A new `template_tools.py` (same `install(ns)` pattern as `adventure_tools.py`) holds the commands and the start/spent logic, and `_cascade`/`tick` call it. `campaign_io` reads and writes `adventures/*.md`.

**Tech Stack:** Python 3, TypeDB 3 (TypeQL `define`), pytest, uv.

**Spec:** `docs/superpowers/specs/2026-11-28-adventure-templates-design.md`

## Global Constraints

- All schema additions are additive and in `skills/mythras-gm/schema.tql`. Every read of a new attribute goes through `declared()` so older saves still load (see `mythras_gm.py:225`).
- Names: entity `myth-adventure-template`, attributes `myth-adventure-template-status` (`waiting | running | spent`), `myth-adventure-template-start-json`, `myth-beat-offset`; relation `myth-adventure-template-part` (roles `template`, `part`). The existing `myth-template-instance` is creature templates; don't touch it.
- Offset grammar: `+N/watch` or `+N` (watch = anchor's watch), N ≥ 0, watch ∈ `dawn|day|dusk|night`.
- Start: exactly one of `at` (a time key) or `needs`. Conditions are `fact`, `knows: {who, fact}`, `contact`. `any:` is only legal as a list of `contact` items. The package uses ids, as every other package file does. An unknown kind, or an id that resolves to nothing, is a hard import error naming it.
- One running instance of a template per campaign. Starting never backdates: the anchor is the start time, and beats that fall before it are clamped to it.
- `myth-beat-offset` is kept after start, so export can reproduce the template file.
- Template-start events have visibility `gm`.
- Tests: `uv run -q --with pytest pytest -q tests/`. Integration tests use the `throwaway_database` fixture and skip without TypeDB.

## Review Focus

1. **Older saves.** A database without the new types must still answer `get-campaign`, `tick`, `forecast` and `export-campaign`. Test: in Task 3, `tick` on a campaign with no templates returns `started_templates == []`, and `_campaign_templates` returns `[]` when `declared()` lacks the type.
2. **Template beats firing while waiting.** A waiting template's beats have no `time_index` and its agendas are dormant, so nothing fires. Test: in Task 3, ticking far past every offset leaves the beats pending and absent from `due_beats`.
3. **Double start.** `start-template` on a running or spent template refuses, and `tick` never restarts one. Test: in Task 3.
4. **Clock triggers inside templates.** A `clock>=N` beat has no offset and must keep working once the agenda wakes. Test: in Task 3, the agenda advances and the beat comes due.
5. **Reimporting an exported running game** keeps `running`, absolute `when`, and the offset. Test: in Task 2, round-trip after start.

---

### Task 1: Pure offset and start logic

**Files:**
- Modify: `skills/mythras-gm/mythras_engine.py` (after `format_time_key`, ~line 410)
- Create: `tests/test_templates.py`

**Interfaces:**
- Produces:
  - `parse_offset(offset: str) -> tuple[int, str | None]`, which raises ValueError.
  - `resolve_offset(offset: str, anchor_index: int) -> int`, with the clamp applied.
  - `start_errors(start: dict) -> list[str]`, where an empty list means valid.
  - `template_should_start(start: dict, now_index: int, world: dict) -> bool`, where `world = {"facts": set[str], "knows": set[tuple[str, str]], "places": set[str], "people": set[str]}`.
  - `start_targets(start: dict) -> list[str]`, returning every id named in the start (for import resolution and unreachable checks).

- [ ] **Step 1: Write the failing tests**

```python
import mythras_engine as eng

def test_offsets():
    a = eng.parse_time_key('d5/dusk')
    assert eng.resolve_offset('+0/night', a) == eng.parse_time_key('d5/night')
    assert eng.resolve_offset('+2/day', a) == eng.parse_time_key('d7/day')
    assert eng.resolve_offset('+1', a) == eng.parse_time_key('d6/dusk')
    assert eng.resolve_offset('+0/dawn', a) == a          # before the anchor: clamped
    for bad in ('2/day', '+x', '+1/noon', '-1/day', ''):
        with pytest.raises(ValueError):
            eng.parse_offset(bad)

def test_start_validation():
    assert eng.start_errors({'at': 'd3/day'}) == []
    assert eng.start_errors({'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f1'}}]}) == []
    assert eng.start_errors({'needs': {'any': [{'contact': 'l1'}, {'contact': 'c2'}]}}) == []
    assert eng.start_errors({}) and eng.start_errors({'at': 'd1/day', 'needs': [{'fact': 'f'}]})
    assert eng.start_errors({'needs': [{'smell': 'x'}]})
    assert eng.start_errors({'needs': {'any': [{'fact': 'f'}]}})       # any: only over contact
    assert eng.start_errors({'at': 'tomorrow'})
    assert sorted(eng.start_targets({'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f2'}}]})) == ['c1', 'f1', 'f2']

def test_should_start():
    W = dict(facts=set(), knows=set(), places=set(), people=set())
    now = eng.parse_time_key('d4/day')
    assert eng.template_should_start({'at': 'd4/day'}, now, W)
    assert not eng.template_should_start({'at': 'd4/dusk'}, now, W)
    both = {'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f1'}}]}
    assert not eng.template_should_start(both, now, {**W, 'facts': {'f1'}})
    assert eng.template_should_start(both, now, {**W, 'facts': {'f1'}, 'knows': {('c1', 'f1')}})
    door = {'needs': {'any': [{'contact': 'stairs'}, {'contact': 'hesk'}]}}
    assert eng.template_should_start(door, now, {**W, 'people': {'hesk'}})
    assert not eng.template_should_start(door, now, W)
```

- [ ] **Step 2: Run and see them fail.** Run `uv run -q --with pytest pytest -q tests/test_templates.py`. Expected: AttributeError on `resolve_offset`.
- [ ] **Step 3: Implement the five functions.** `resolve_offset` computes `day = anchor_day + N` at the given watch (the anchor's watch when none is given) and returns `max(result, anchor_index)`. A `contact` id is met if it is in `places` or `people`.
- [ ] **Step 4: Run and see them pass.**
- [ ] **Step 5: Commit.** `git commit -m "feat(engine): pure offset and template-start logic"`

---

### Task 2: Schema and package I/O

**Files:**
- Modify: `skills/mythras-gm/schema.tql` (near `myth-agenda`, ~line 409)
- Modify: `skills/mythras-gm/campaign_io.py`: `_read_tree` (~line 755), import (~line 930), export (~line 395), the README counts/table (~line 600)
- Test: `tests/test_templates.py`

**Interfaces:**
- Consumes: `start_errors`, `start_targets`, `parse_offset` (Task 1).
- Produces:
  - Package file `adventures/<slug>.md` with frontmatter `id, title, summary, status, start, started_at, agendas, cast, places, plan, created_at`, and the body as `content`.
  - Beat and agenda frontmatter gain an optional `template`. A beat's `when` may be an offset.
  - DB: a template entity with `name`, `description` (summary), `content`, status, start-json, optional `myth-time-index`, membership, and part links to agendas, beats, characters, locations and lore.

- [ ] **Step 1: Write the failing tests (TypeDB)**

```python
def test_package_round_trip(throwaway_database, tmp_path):
    # Build a package with: a location L, a character C, an agenda A (template: T),
    # a beat B1 (template: T, when: "+1/night", agenda: A), a beat B2 (template: T,
    # trigger: "clock>=2", agenda: A), and adventures/t.md with
    # start: {needs: {any: [{contact: L}]}}, agendas: [A], cast: [C], places: [L].
    ...  # write files with campaign_io._emit_frontmatter
    cid = call('import-campaign', path=str(pkg))['id']
    t = call('get-template', campaign=cid, id=T)
    assert t['status'] == 'waiting' and t['agendas'][0]['status'] == 'dormant'
    assert t['beats'][0]['offset'] == '+1/night' and t['beats'][0]['when'] is None
    out = tmp_path / 'out'; call('export-campaign', campaign=cid, out=str(out))
    meta = campaign_io._parse_md(next((out / 'adventures').glob('*.md')))
    assert meta['start'] == {'needs': {'any': [{'contact': L}]}}
    assert 'Adventures' in (out / 'README.md').read_text()

def test_import_refuses_unresolved_start(throwaway_database, tmp_path):
    # Same package, but contact: "myth-loc-nowhere" -> import fails, message names it.
    call('import-campaign', path=str(pkg), ok=False)

def test_round_trip_after_start(throwaway_database, tmp_path):
    # import, start-template --at d2/day, export, re-import into a fresh campaign:
    # status running, B1 when == "d3/night", offset "+1/night" kept.
```

(Match the argument names to the existing `export-campaign` and `import-campaign` parsers. Where a package-building helper already exists, use it from `tests/test_portability.py`.)

- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Add the schema.** Add the entity, the two attributes, `myth-beat-offset`, and the relation from Global Constraints. Then add `plays myth-adventure-template-part:part` to `myth-agenda`, `myth-beat`, `myth-character`, `myth-location` and `myth-lore`.
- [ ] **Step 4: Import.**
  - Read the `adventures` records.
  - Validate each start with `start_errors`, and check every `start_targets` id exists in the tree. On failure, call `gm.fail` naming the template and the id.
  - A tagged beat whose `when` starts with `+` stores `myth-beat-offset` and no `myth-beat-when` or time index.
  - Agendas tagged to a `waiting` template import as `dormant` whatever their file says.
  - Insert the template, then the part links: tagged agendas and beats, plus `cast`, `places` and `plan`.
- [ ] **Step 5: Export.**
  - Write `adventures/<slug>.md`, adding `template` to agenda and beat frontmatter and `offset` to beats.
  - Write `when` as the offset only when no absolute `when` exists.
  - Add Adventures to the README counts and folder table.
  - Guard every new type with `declared()`.
- [ ] **Step 6: Run the new tests and the full suite.** Expect them to pass and the existing count to be unchanged.
- [ ] **Step 7: Commit.** `git commit -m "feat(io): adventure templates in schema and package"`

---

### Task 3: Starting, ticking and spending

**Files:**
- Create: `skills/mythras-gm/template_tools.py` (an `install(ns)` and `add_parsers(sub)`, as in `adventure_tools.py`)
- Modify:
  - `skills/mythras-gm/mythras_gm.py`: import and install next to `adventure_tools` (~line 81); call into `_cascade` (~line 3875); add the `tick` output (~line 3640).
- Test: `tests/test_templates.py`

**Interfaces:**
- Consumes: Task 1 functions; Task 2 schema.
- Produces:
  - `ns['_campaign_templates'](driver, cid) -> list[dict]`. Each dict has `id, title, status, start, started_at, agendas, beats, cast, places, plan`, and the list is `[]` when the type is undeclared.
  - `ns['_start_template'](driver, cid, tid, anchor_index) -> dict`, with keys `id, started_at, clamped: [beat ids]`.
  - `ns['_template_world'](driver, cid) -> dict`, the world dict from Task 1.
  - The command `start-template --campaign C --id T [--at KEY]`.
  - New keys on `tick` output: `started_templates`, `spent_templates`, `unreachable_templates`, each a list of `{id, title}`, with `when` added for started ones.

- [ ] **Step 1: Write the failing tests (TypeDB).** Reuse Task 2's package builder.

```python
def test_pinned_start_fires_offscreen(...):
    # at: d2/day. tick to d1/night: nothing started. tick to d2/day: started_templates==[T].
    # tick to d3/night: B1 in due_beats and offscreen (no PC at L).

def test_waiting_never_fires(...):
    # start needs contact. tick to d40/day: B1 pending, not due; agenda dormant.

def test_contact_start_and_clamp(...):
    # PC moves to L at d5/dusk; tick -> started, anchor d5/dusk; a beat at "+0/dawn"
    # comes back clamped and due in the same tick.

def test_start_refuses_twice(...):
    call('start-template', campaign=c, id=T, at='d2/day')
    call('start-template', campaign=c, id=T, ok=False)

def test_clock_beat_works_after_start(...):
    # advance-agenda A by 2 -> B2 due.

def test_spent_when_agendas_final(...):
    # set-agenda-status A thwarted; tick -> spent_templates == [T]; get-template status spent.

def test_unreachable_reported(...):
    # contact target is a character; mark them dead (or retire the fact for a fact start);
    # tick -> unreachable_templates == [T]; template stays waiting.

def test_no_templates_is_quiet(world):
    assert call('tick', campaign=world['campaign'], to='d24/day')['started_templates'] == []
```

- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement `_start_template`.**
  - Refuse unless the status is `waiting`.
  - For each part beat with an offset, set `myth-time-index` = `resolve_offset` and `myth-beat-when` = `format_time_key`, and record the clamped ones.
  - Set each part agenda that is `dormant` and has no `myth-agenda-requires` to `active`.
  - Set the status to `running` and the template's `myth-time-index`.
  - Log a `template-start` game event with visibility `gm`.
- [ ] **Step 4: Implement `_template_world`.** Established facts, `(knower, fact)` edges, PC places from `_pc_presence`, and the characters located at those places.
- [ ] **Step 5: Hook into `_cascade`.** Ahead of the knowledge-gated activations:
  - start each waiting template whose start is met (anchor = now);
  - mark running templates `spent` when every part agenda is `achieved|thwarted|abandoned`;
  - report waiting templates whose start targets are dead characters, missing entities or retired facts as unreachable.

  Return the three lists in the settle dict, and have `tick` add them to its output.
- [ ] **Step 6: Run the tests and the full suite.**
- [ ] **Step 7: Commit.** `git commit -m "feat(world): templates start on date or trigger and run on the clock"`

---

### Task 4: Taking a template up

**Files:**
- Modify: `skills/mythras-gm/adventure_tools.py`: the `add_adventure` parser and body (~line 180, ~line 330); in `update_adventure` the `prepared` branch (~line 245); `summary` (~line 125)
- Test: `tests/test_adventures.py`

**Interfaces:**
- Consumes: `_campaign_templates`, `_start_template` (Task 3).
- Produces:
  - `add-adventure --from-template T`, which needs no title or pitch and creates an adventure record with `template: T` and `status: chosen`.
  - On a template that has ended, the storyline's `summary` gives `adventure.template_spent: true` and guidance to conclude it.

- [ ] **Step 1: Write the failing tests.**

```python
def test_take_up_template(world, ...):
    a = call('add-adventure', campaign=c, pc=w['a'], from_template=T)
    assert a['status'] == 'chosen' and a['title'] == 'The Drowned Trade'
    assert call('get-template', campaign=c, id=T)['status'] == 'running'   # waiting -> started now
    b = call('add-adventure', campaign=c, pc=w['b'], from_template=T)       # second storyline shares it
    assert b['status'] == 'chosen'
    rows = call('list-adventures', campaign=c, pc=w['a'])['adventures']
    assert rows[0]['plan'] == PLAN_LORE_IDS

def test_take_up_spent_refuses(...):
    call('add-adventure', campaign=c, pc=w['a'], from_template=T, ok=False)

def test_prepared_lists_template_history(...):
    # fire B1 (fire-beat) first; prepare the adventure -> result['template_history'] has B1.

def test_spent_template_flags_active_adventure(...):
    # an active adventure from T; agenda thwarted; tick -> get-context adventure.template_spent is True.
```

- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
  - `--from-template` takes the title from the template's name, the pitch from its summary, and `plan` from its plan ids. It stores `template`.
  - It starts the template at the storyline's now if it's waiting, and refuses if it's spent.
  - `prepared` with a template adds `template_history`: that template's played and narrated beats, with `when`.
  - In `summary`, when the active adventure's template is spent, add `template_spent: True` and the guidance "Resolved in the world: conclude with --outcome saying what it settled."

  The spec says an active adventure on a template that has ended should conclude automatically. I've used a flag here instead: the outcome is the GM's to write, and concluding needs one. That's recorded as a deviation.
- [ ] **Step 4: Run the tests and the full suite.**
- [ ] **Step 5: Commit.** `git commit -m "feat(adventures): take up a template as a storyline's adventure"`

---

### Task 5: Read commands, forecast, docs and release

**Files:**
- Modify: `skills/mythras-gm/template_tools.py` (adds `list-templates` and `get-template`)
- Modify: `mythras_gm.py`, `cmd_forecast` (~line 3497) and `cmd_get_context` (~line 5434)
- Modify:
  - `skills/mythras-gm/STORYLINES.md`: a new section, "Adventure templates", after "Sagas and adventures";
  - `skills/mythras-gm/BRAINSTORMING.md`: pitch order;
  - `skills/mythras-gm/USAGE.md`: the command list;
  - `.claude-plugin/plugin.json`: version `1.1.0`.
- Test: `tests/test_templates.py`, `tests/test_command_contract.py` (existing contract checks apply to the new commands)

**Interfaces:**
- Produces:
  - `list-templates [--status S] [--near PC]`, returning `{templates: [{id, title, status, start, started_at}]}`. `--near` keeps those whose places or cast include the PC's location or the people there.
  - `get-template --id T`, the full record with its agendas and beats.
  - `forecast` and `get-context` carry `templates`: running templates near the PC, and waiting ones whose `contact` start names a place or person near the PC.

- [ ] **Step 1: Write the failing tests.** `list-templates --status waiting` returns T; `--near` with the PC at L returns T and with the PC elsewhere returns none; `forecast --pc` includes T under `templates`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement the commands and the context fields.**
- [ ] **Step 4: Write the docs.**
  - **STORYLINES.md** explains what a template is, `adventures/` frontmatter with an example, starts, touching and taking up, spent, and the vocabulary: saga > adventure > acts > situations, with "scenario" as the published name for a template.
  - **BRAINSTORMING.md** says to pitch waiting and running templates near the player first, and to invent only when none fits.
  - **USAGE.md** lists the four new commands and the new flag.
- [ ] **Step 5: Run the full suite.** Expect everything to pass, including `test_command_contract`.
- [ ] **Step 6: Commit and release.** Commit the docs and the version bump, then open the PR, merge it, and `git tag -a v1.1.0` and push the tag.
