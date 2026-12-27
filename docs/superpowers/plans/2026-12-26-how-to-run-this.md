# How to Run This Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every adventure starts from what the player asked for, carries a short page on how to run it, and is planned between scenes, with all of that riding on the save.

**Architecture:** The run page, the player's answers, the scene plan and a small agenda watch are all keys in the storyline state document that `adventure_tools.py` already owns. `summary()` puts them on `get-context`, `forecast` and `tick`. `adventure_tools.install` wraps `cmd_set_scene`, which it can do because it runs before `storyline_tools.install`. The rest is text in `TABLE.md`, `SCENARIO.md` and two skills.

**Tech Stack:** Python 3, TypeDB 3, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-12-26-how-to-run-this-design.md`

## Global Constraints

- No schema change, no change to dice, rules, the fifteen canon lines or any campaign.
- Everything here is optional to old saves: they load, tick and change scene as before.
- The run page, the opposition's plans and moved events are for the Games Master only. No player-facing command returns them.
- Directions are leanings. New doc text says "prefer" and "mostly"; it adds no new "never", except that offscreen action is not shown or hinted at.
- House style: "Games Master" and "Non-Player Character" in full; no "arithmetic"; no "Not X, it's Y".
- No owned rulebook text in the repo. Passion rules are pointed at with `search-rules`, not quoted.
- Test command: `uv run -q --with pytest pytest -q tests/` from the repo root, with TypeDB up. Tests use the throwaway database only.
- Work in the `feat/how-to-run-this` worktree. Local commits only after Gully approves this plan; no push, tag or release until told.

## Decisions made here

- **"The player wants" is stored once, with the storyline**, and shown beside the page. The page does not repeat it, so the two cannot disagree. This is how it carries to the next adventure.
- **"Lately" is three scene changes.** An agenda whose clock has the same fill through three `set-scene` calls is reported.
- **A `set-scene` without a plan drops the old plan** and returns it as `dropped_plan`, so correcting a scene's wording loses nothing.
- **The page is refused above 300 words**, because it is sent with every load.

## Review Focus

1. **A game already in play with no run page** loads and shows a reminder; nothing refuses. (Task 1)
2. **`set-scene` in a campaign with no storyline** works as today; with `--opposition` it refuses before changing the scene. (Task 3)
3. **A page with quotes, apostrophes, line breaks and dashes** comes back exactly as written, including after export and import. (Task 1)
4. **Secrets reaching the player's view:** `character-view` and `get-log` contain neither the page nor the plan. (Task 3)
5. **Two storylines in one campaign** keep separate answers and plans, and neither is told about an agenda the other owns. (Tasks 2 and 3)

---

### Task 1: The run page

**Files:**
- Modify: `skills/mythras-gm/adventure_tools.py` (`readiness`, `summary`, `add_adventure`, `update_adventure`, `list_adventures`, `add_parsers`)
- Test: `tests/test_run_page.py` (create; import `call, world` from `test_storylines` as `test_adventures.py` does)
- Modify: `tests/test_adventures.py:193-226` (the published scenario now needs a page to be clear)

**Interfaces:**
- Produces: `RUN_PAGE_LABELS = ('About', 'Dwell on', 'Humor', 'Clues', 'Pressure', "The hero's question")`; `run_page_from(path) -> str` (fails if empty or over 300 words); `run_page_gaps(a: dict) -> list[str]`; adventure key `run_page`; flag `--run-page-file` on `add-adventure` and `update-adventure`; `adventure.run_page` in the `summary()` payload.

- [ ] **Step 1: Write the failing tests**

```python
PAGE = """**About:** children who were thrown away, and who comes for them.
**Dwell on:** small kindnesses — "home", and what it costs.
**Humor:** plenty, from the kids; never at them.
**Clues:** Sarah and Edgar hold them. The hired men know a name and a place.
**Pressure:** Roman's crew, then Delphi.
**The hero's question:** can Alexandros be trusted with family?
"""

def start(w, tmp_path, page=PAGE, **kw):
    """An active original adventure for storyline a; returns (at, adventure id)."""

def test_run_page_rides_on_every_load(world, tmp_path):
    # page text is returned exactly by all three calls
    for out in (call('get-context', **at, compact=True), call('forecast', **at),
                call('tick', **at, to='d8/dusk')):
        assert out['adventure']['run_page'] == PAGE.strip()

def test_a_game_without_a_page_still_plays(world, tmp_path):
    ctx = call('get-context', **at, compact=True)      # started with page=None
    assert ctx['adventure']['run_page'].startswith('NO RUN PAGE')
    call('tick', **at, to='d8/dusk')

def test_page_size_and_emptiness(world, tmp_path):
    # 301 words refuses with '300' in the error; an empty file refuses

def test_page_survives_export(world, tmp_path):
    # export-campaign storyline='world', import new_ids=True, as test_adventures does
    assert ctx['adventure']['run_page'] == PAGE.strip()

def test_missing_page_blocks_only_published(world, tmp_path):
    # --source set: 'No run page' in check-readiness gaps
    # page without its Clues line: "Run page has no 'Clues' line" in gaps
    # no --source: prepared reply has 'run_page' reminder, and active succeeds
```

- [ ] **Step 2: Run** `uv run -q --with pytest pytest -q tests/test_run_page.py`. Expected: FAIL, unrecognised `--run-page-file`.
- [ ] **Step 3: Implement.** Label matching ignores case, `*`, `#` and leading dashes. `readiness()` gains `run_page_gaps(a)`. For adventures without `--source`, the `prepared` and `active` replies carry the same lines under `run_page`. `list-adventures --full` includes the page. Missing-page text in `summary()`: `NO RUN PAGE. Write about 150 words on how to run this (SCENARIO.md, "How to run this") and update-adventure --run-page-file.`
- [ ] **Step 4:** In `test_published_scenario_is_refused_until_loaded`, add `'No run page'` to the expected gaps and supply a page before `ready`.
- [ ] **Step 5: Run** `tests/test_run_page.py tests/test_adventures.py`. Expected: all pass.
- [ ] **Step 6: Commit** `feat(adventures): a run page that rides on every load`

### Task 2: What the player wants

**Files:**
- Modify: `skills/mythras-gm/adventure_tools.py` (`set_saga` as the model; `summary`; `update_adventure`; `list_adventures`; `add_parsers`)
- Test: `tests/test_run_page.py`

**Interfaces:**
- Consumes: Task 1's `start` helper.
- Produces: command `set-player-wants --text TEXT` (`cmd_set_player_wants`); state key `player_wants = {'text', 'set', 'history': [...]}`; top-level `player_wants` in the `summary()` payload.

- [ ] **Step 1: Write the failing tests**

```python
def test_player_wants_carries_to_the_next_adventure(world, tmp_path):
    call('set-player-wants', **at, text='More sneaking. Dark, but funny.')
    call('update-adventure', **at, id=a, status='concluded', outcome='Home.')
    assert call('get-context', **at, compact=True)['player_wants'] == 'More sneaking. Dark, but funny.'
    out = call('set-player-wants', **at, text='More talking this time.')
    assert out['previous'] == ['More sneaking. Dark, but funny.']

def test_player_wants_belongs_to_one_storyline(world):
    # set for w['a']; w['b'] context starts with 'NOT ASKED'

def test_choosing_an_adventure_asks_for_the_interview(world):
    # status='chosen' with no answers: reply['interview'] mentions 'four questions'
    # with answers: reply['interview'] contains the earlier text and 'what is different'
```

- [ ] **Step 2: Run them.** Expected: FAIL, invalid choice `set-player-wants`.
- [ ] **Step 3: Implement.** Missing text: `NOT ASKED. Ask before the next adventure starts (SCENARIO.md, the interview), then set-player-wants.` Concluding replies gain `review`: `With the player: which Passions moved, how the hero answered the question, whether the saga line still holds.`
- [ ] **Step 4: Run** `tests/test_run_page.py tests/test_adventures.py tests/test_command_contract.py tests/test_command_smoke.py`. Expected: all pass; add the command to the smoke list if that test names it missing.
- [ ] **Step 5: Commit** `feat(adventures): keep what the player asked for with their storyline`

### Task 3: Planning on `set-scene`

**Files:**
- Modify: `skills/mythras-gm/adventure_tools.py` (wrap `ns['cmd_set_scene']` in `install`; `summary`; `update_adventure` clears the plan when an adventure ends)
- Modify: `skills/mythras-gm/mythras_gm.py:6097` (two flags) and the usage line at `:11`
- Test: `tests/test_scene_plan.py` (create)

**Interfaces:**
- Consumes: `ns['_campaign_agendas']`, `ns['_campaign_beats']`, `ns['_campaign_arc'](driver, campaign, now)`, looked up at call time so storyline ownership applies.
- Produces: `set-scene --opposition TEXT --toward TEXT`; state keys `scene_plan = {'opposition', 'toward', 'at'}` and `agenda_watch = {agenda_id: {'filled': int, 'scenes': int}}`; top-level `scene_plan` in the `summary()` payload; pure function `act_check(arc, beats, now) -> dict | None`. Reply keys: `still`, `next_events`, `dropped_plan`, `act_finished`.

- [ ] **Step 1: Write the failing tests**

```python
def test_plan_is_saved_and_returned(world):
    call('set-scene', **at, scene='The pier', opposition='Roman sends two men.', toward='The boathouse')
    plan = call('get-context', **at, compact=True)['scene_plan']
    assert (plan['opposition'], plan['toward'], plan['at']) == ('Roman sends two men.', 'The boathouse', 'd8/day')

def test_scene_without_a_plan_says_what_is_waiting(world):
    # one agenda 'Hunt them' (clock 4) and beats at d9/day, d10/day, d11/day, d12/day; plan set first
    # three bare set-scene calls after the first
    assert out['dropped_plan']['toward'] == 'The boathouse'   # on the first bare call only
    assert [x['title'] for x in third['still']] == ['Hunt them']
    assert len(third['next_events']) == 3                     # the earliest three
    call('advance-agenda', id=ag)
    assert call('set-scene', **at, scene='x')['still'] == []

def test_no_storyline_works_as_before(throwaway_database):
    # bare set-scene: success, and no 'still' key
    # with opposition=...: ok=False, and get-campaign shows the scene unchanged

def test_plans_do_not_cross_storylines(world):
    # an agenda owned by b's storyline never appears in a's 'still'; b's context has no scene_plan

def test_plan_and_page_never_reach_the_player(world, tmp_path):
    # json.dumps of character-view and get-log for w['a'] contains neither the plan nor the page text

def test_act_check():
    act = {'act': 'I', 'title': 'THE COMMISSION', 'index_from': 32, 'index_to': 39}
    # pending beat at or after now, inside the act      -> None
    # all played, or pending with time_index < now      -> {'act': 'I', 'title': ..., 'left_over': [titles of the pending ones], 'guidance': ...}
    # act with no dated beats, or arc 'now' is None     -> None

def test_ending_an_adventure_clears_the_plan(world, tmp_path):
    # after status='concluded', 'scene_plan' not in get-context
```

- [ ] **Step 2: Run** `tests/test_scene_plan.py`. Expected: FAIL, unrecognised `--opposition`.
- [ ] **Step 3: Implement.** The storyline check for the two flags comes before the scene is written. The watch covers active agendas with a clock size above 0; a change in fill resets `scenes` to 0. `act_finished` is returned with or without a plan; its guidance is `Look again at the acts and events still to come: keep, move, rewrite or cancel. Has this changed what the major Non-Player Characters want?` `still` and `next_events` are returned only when both flags are missing. `next_events` holds pending dated beats from now on, as `{'id', 'title', 'when'}`.
- [ ] **Step 4: Run** `tests/test_scene_plan.py tests/test_storylines.py tests/test_command_contract.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat(scene): plan the opposition's next move with the scene change`

### Task 4: Passion changes the table can show

**Files:**
- Modify: `skills/mythras-gm/mythras_gm.py` (`cmd_update_character`, near `:1170`)
- Test: `tests/test_run_page.py`

**Interfaces:**
- Produces: `passion_changes: [{'passion': str, 'from': int | None, 'to': int | None}]` in the `update-character` reply, only when `--passions` changed a value. `improve-skill` already returns `from` and `to`.

- [ ] **Step 1: Write the failing test**

```python
def test_a_moved_passion_reports_both_values(world):
    call('update-character', **at, id=w['a'], passions='{"Look after my own": 69}')
    out = call('update-character', **at, id=w['a'], passions='{"Look after my own": 71}')
    assert out['passion_changes'] == [{'passion': 'Look after my own', 'from': 69, 'to': 71}]
    same = call('update-character', **at, id=w['a'], passions='{"Look after my own": 71}')
    assert 'passion_changes' not in same
```

- [ ] **Step 2: Run it.** Expected: FAIL, KeyError `passion_changes`.
- [ ] **Step 3: Implement**, comparing the stored values with the merged ones. A Passion removed by the replace flag reports `to: None`.
- [ ] **Step 4: Run** `tests/test_run_page.py tests/test_cli_ergonomics.py`. Expected: all pass.
- [ ] **Step 5: Commit** `feat(character): report Passion changes`

### Task 5: The table rules, the interview and the skills

**Files:**
- Modify: `skills/mythras-gm/TABLE.md` (§0b, §3, §6, §8), `skills/mythras-gm/SCENARIO.md` (interview, a new "How to run this" section after it, §9), `skills/mythras-play/SKILL.md`, `skills/mythras-scenario/SKILL.md`, `skills/mythras-gm/USAGE.md` (new command and flags)
- Test: `tests/test_table_docs.py` (create), `tests/test_voice.py`

**Interfaces:**
- Consumes: the exact command and flag names from Tasks 1 to 4.

- [ ] **Step 1: Write the failing tests**

```python
SHIPPED = [p for p in (ROOT / 'skills').rglob('*.md')]

def test_rolls_have_one_form():
    assert [p.name for p in SHIPPED if '⟦' in p.read_text()] == []

def test_docs_name_the_real_commands():
    # '--opposition', '--toward' in TABLE.md; '--run-page-file', 'set-player-wants' in SCENARIO.md
    # 'set-player-wants' in mythras-play/SKILL.md; '--run-page-file' in mythras-scenario/SKILL.md

def test_scenario_page_labels_match_the_engine():
    # every adventure_tools.RUN_PAGE_LABELS entry appears in SCENARIO.md
```

  In `tests/test_voice.py`, add a fenced version of `test_mechanics_blocks_are_not_counted_as_prose`. Leave `MECH_BLOCK` in `scripts/voice_audit.py`, so older transcripts can still be read.

- [ ] **Step 2: Run them.** Expected: FAIL on all three; the fenced voice test passes already.
- [ ] **Step 3: `TABLE.md` §3.** One fenced form for every roll, using the spec's two-line example and the Passion line. Keep the four rules, with rule 3 restated as columns: actor, skill, (target) → roll, level. A Passion that moves is shown at once, in the same block.
- [ ] **Step 4: `TABLE.md` §0b.** Add "Between scenes" (the three questions, then `set-scene --opposition --toward`; the plan may be dropped when the player does something better) and "Keeping it current" (the spec's four-row table, `act_finished`, the hero's arc is a question the player answers by what they do).
- [ ] **Step 5: `TABLE.md` §6 and §8.** §6 gains "Clues and invented people", the spec's four points as leanings. §8 gains one line: the player sees offscreen action when it arrives in the story, or on asking out of character.
- [ ] **Step 6: `SCENARIO.md`.** Replace "usually one to three questions" with the spec's four, keeping the advice to reuse answers; two questions for a pick-up game; save with `set-player-wants`. Add "How to run this": the six labels, one line each, about 150 words, a short made-up example that spoils no shipped campaign. §9's numbered list gains the page.
- [ ] **Step 7: The two skills.** `mythras-play` step 3: with `NOT ASKED` and no adventure in play, interview before the first scene; in a game already running, carry on and ask at the next adventure. Add that a scene change goes through the three questions. `mythras-scenario` step 3 uses the four questions; step 7 writes the page; step 9 does the review with the player.
- [ ] **Step 8: Run** the full suite. Expected: all pass, including the canon and portability tests.
- [ ] **Step 9: Commit** `docs(table): interview, planning between scenes, clue discipline, one roll form`

### Task 6: Check it on real saves

**Files:** none in the repo, except the spec's status line.

- [ ] **Step 1:** Export `myth-campaign-d2e4c8d27430` to the scratchpad and import it with `--new-ids` into a throwaway database, so the live save is only read.
- [ ] **Step 2:** On the copy, run `get-context --compact`, `forecast`, and `set-scene` with and without a plan. Expected: all succeed; `player_wants` says `NOT ASKED`; `still` names real agendas after three scenes.
- [ ] **Step 3:** Run the full suite once more and read the diff against the spec, section by section.
- [ ] **Step 4:** Report to Gully with the results. Version 1.6.0 (`pyproject.toml`, `plugin.json`, `skill.yaml`), push, pull request and tag wait for their word.
- [ ] **Step 5:** After release, play one short adventure Gully has not written and ask whether it felt planned.
