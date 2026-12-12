# Adventure templates: prepared adventures that live in the world

**Status:** design, agreed in conversation 2026-11-28, awaiting approval of this document
**Repo:** mythras-gm · affects `schema.tql`, `mythras_engine.py`, `mythras_gm.py`,
`campaign_io.py`, `STORYLINES.md`, `BRAINSTORMING.md`
**Campaign side:** `purewater-campaign-v2` gains `adventures/` (a second plan, after this one)

## Intent

Today every adventure is pitched to one player and exists only inside that
player's storyline. A good prepared adventure (a villain, a cast, a timetable,
the SCENARIO.md preparation) dies with the storyline it was written for. The
old Purewater preparation shows the cost: Glass Hounds, The Long Shore and the
Midnight Exchange are lore files written to Nimras or Hrill, dated to a game
that no longer exists.

A **template** is a prepared adventure stored in the campaign as a thing of
its own. It belongs to no player and is written in relative time. It has a
**start**, and once started it runs on the clock like every other agenda in
the world, whether or not anybody is there. Any player who lands in its place
at its time can touch it, and a player can take it up as their adventure. It
reuses the campaign's people, fills the world with more of them, and is the
first thing the GM reaches for when pitching.

## Goals

- A template groups agendas, beats, cast, places and its SCENARIO.md plan under one id.
- Its times are relative to its start; starting it fixes them.
- A start is either a **date** (pinned) or a **trigger** (a fact, a piece of
  knowledge, or a PC making contact with a place or person).
- Once started, it runs on the clock and resolves offscreen if nobody plays it.
- A player touches a running template without adopting it; adopting it makes it
  their adventure through the existing adventure lifecycle.
- Templates round-trip through the campaign package.

## Non-goals

- A library of templates shared across campaigns. A template's people and places
  belong to its campaign.
- Changing the one-active-adventure rule.
- Generating templates automatically.
- Building the full compound-trigger design (2026-09-13). This reuses its
  condition words for starts only.

## Anti-goals (would be a failure even if it works)

- **A ring of convenience.** A template does not start because a player happened
  to be nearby unless its start says exactly that. Nothing is backdated.
- **A world that waits.** A started template never pauses for the player.
- **Silent death.** A template whose start can never be met must be reported,
  not left quietly dormant forever.
- **Two copies of one template.** One running instance per campaign.

## Approaches considered

1. **Template as a new engine object end to end.** It would have its own record
   type and its own clocks, and new commands for everything. That's the most robust
   option, but it duplicates the agenda and beat machinery the world already runs on.
2. **Reuse agendas and the story model (chosen).** Template agendas and beats are
   ordinary agendas and beats, tagged with the template and held dormant. A thin
   template record carries the start and the plan. Starting it converts relative times
   to real ones and wakes the agendas, and from then on the existing clock, staging,
   cascade and fixed-history code does the work.
3. **Lore files only, instantiated by hand.** This needs no machinery, but a trigger
   depends on the GM remembering it. It's how the old preparation went stale.

Gully chose 2.

## Decided in conversation

- **Start (option C).** It's written in relative time, and the campaign either pins it to a
  date or leaves it on a trigger. Once started it runs regardless.
- **Touching.** A player who touches it can see it and act in it. It stays the world's business until a
  player takes it up, in downtime or by setting their current adventure aside.
  The clock does not reset when they take it up; they join it where it is.
- **Reuse.** Templates reuse existing characters freely. New people need one want
  and one edge to the existing world (canon rule 13).

## Proposed, not yet confirmed (the builder may proceed on these)

- **Spent.** When all of a template's agendas reach a final status, the template is
  `spent` in that campaign. The source file is unchanged and can seed another
  campaign.
- **Two players.** If a second player takes up a running template, both storylines
  hold adventure records that point at the same template. They share one outline,
  as a party does.
- **Pitching.** BRAINSTORMING.md puts waiting and running templates near the player
  first; inventing is the fallback.
- **Vocabulary.** saga (per storyline) > adventure (what a storyline is playing; it may
  come from a template or be improvised) > acts > situations. "Scenario" is the
  published name for a template: *And Then the Dragons Came* is a template pinned to
  d-3.

## The model

### Package format

The new folder `adventures/<slug>.md` holds frontmatter plus the SCENARIO.md plan as body:

```yaml
id: "myth-template-drowned-trade"
title: "The Drowned Trade"
summary: "A Tide Lord sells the low water's dead to the Movement."
status: "waiting"                 # waiting | running | spent
start:                            # exactly one of `at` or `needs`
  at: null                        # "d5/day" pins it
  needs:                          # ANDed, as in the 2026-09-13 grammar
    any:                          # `any:` allowed only over `contact`
      - contact: the-shoals-stairs
      - contact: hesk-marrow
started_at: null                  # written when it starts
agendas: ["myth-agenda-stane-..."]
cast: ["myth-char-..."]
places: ["myth-loc-..."]
plan: ["myth-lore-..."]           # SCENARIO.md preparation, if kept as lore
```

Existing `agendas/` and `beats/` files gain one optional key, `template: <id>`.
A tagged beat's `when` may be **relative**, written `+N/watch` (`+0/night`,
`+2/day`). An untagged beat keeps its absolute `when`, and a beat in a pinned
template may use either.

Start condition kinds: `fact` (established), `knows` ({who, fact}),
`contact` (a PC's recorded location is the place, or a PC is with the person).
Slugs or ids, resolved at import. An unknown kind or an unresolved slug is a
hard import error that names what is valid.

### Storage

- A new entity, `myth-template`, a sub of `alh-note`. It owns its id, name and summary,
  the new attributes `myth-template-status`, `myth-template-start-json` and
  `myth-time-index` (the start, once started), and campaign membership.
- A relation `myth-template-part` (template, element) links it to its agendas,
  beats, cast, places and plan lore.
- On `myth-beat`, a new attribute `myth-beat-offset` (a string, `+N/watch`), present only
  while the template is waiting.
- Tagged agendas import as `dormant`; tagged relative beats import as `pending` with
  no `myth-time-index`, which already keeps them out of every time-ordered query.

All additive, applied to live databases with a `define`.

### Starting

`gm start-template --campaign C --id T [--at d5/day]`, plus an automatic start in
`tick`:

1. Fix the anchor: `--at`, the pinned `at`, or now.
2. For every tagged beat with an offset, set `time_index` = anchor day + N at that
   watch. If the result falls before the anchor, clamp it to the anchor. It fires at
   once and is reported.
3. Set the tagged agendas to `active`, unless they are gated by `requires`, which
   still apply.
4. Set the status to `running`, write `started_at`, and log a `template-start` event
   (GM only).

`tick` (through `_cascade`) starts any waiting template whose `at` has been reached
or whose `needs` are met, and reports it as `started_templates`. The function stays
pure, as `template_should_start(template, now, world)` in `mythras_engine.py`.

`tick` also reports `unreachable_templates`: waiting templates whose `contact`
target no longer exists or whose `fact` has been retired.

### Touching and taking up

- **Touching** needs nothing new. Running template beats stage onscreen or offscreen
  from presence, as all beats do.
- **Taking up** is `gm add-adventure --pc P --from-template T`. It creates the
  adventure titled after the template, with `plan` from the template, and status
  `chosen`. Activation follows the existing rules: one active per storyline, and the
  outline becomes the arc. If the template is still waiting, taking it up starts it
  now. If it's spent, the command refuses.
- **Fixed history.** `update-adventure --status prepared` already checks the outline's
  dates against other storylines, and it now also lists the template's own
  already-fired beats.

### Finishing

When every tagged agenda is achieved, thwarted or abandoned, `_cascade` marks the
template `spent`. It also concludes, with outcome "resolved in the world", any
adventure record still active on it in a storyline that never played its final
act. The GM writes the real outcome with `update-adventure`.

### Commands

`list-templates [--status S] [--near PC]`, `get-template`, `start-template`,
`add-adventure --from-template`. `get-context` and `forecast` carry the
running templates near each PC.

### Package I/O

`campaign_io` reads and writes `adventures/`, the `template` key and relative
`when`. The README's counts table gains Adventures.

## Testing

- Pure unit tests:
  - `template_should_start` covers each condition kind, `any:` and pinned dates;
  - offset to time_index conversion covers clamping and the watch boundaries.
- Integration (TypeDB): import, then `tick` past a pinned date, then the beats
  get real times and fire offscreen. Also contact-start, take-up before start
  (it starts), take-up of a spent template (it refuses), spent detection, and
  export round-trip equality.
- An unresolved start slug fails the import, naming the slug.

## Order of work

1. Engine (this spec): schema, pure functions, commands, I/O, docs. Release
   mythras-gm.
2. Purewater (its own plan): convert *And Then the Dragons Came* into a pinned
   template, then each *Afterwards* adventure and each old preparation file into
   a waiting template, re-cast for the restart, with Halla, Hrill and Nimras as
   NPCs. This is where the coherence review happens. The output is one table of
   templates (start, villain, cast, places) with every overlap and conflict
   marked, such as Sergeant Lysa Bell and Ashwick shared by The Bones and the Road
   Beyond the Banners. Each template's start is a content choice, so it is
   proposed to Gully, never decided unasked.

## Left to the builder

- Command output shapes, following the existing JSON style.
- Whether `myth-template-part` is one relation with roles or several.
- Exact offset grammar edge cases beyond `+N/watch`.
