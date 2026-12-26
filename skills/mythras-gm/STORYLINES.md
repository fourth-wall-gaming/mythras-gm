# Independent storyline clocks

A campaign contains one world and one canonical history, but several protagonists
can be played at different dates. A **storyline** owns a clock, scene, session,
arc and PC membership. PCs travelling together use one storyline. The campaign's
numeric time is only a monotonic high-water mark; switching protagonists never
advances their rest, spells, rent, knowledge or local deadlines.

## Start or resume

```bash
# Campaign inferred from MYTHRAS_CAMPAIGN or the only campaign.
gm list-storylines --campaign C
gm get-context --campaign C --pc PC_ID --compact
gm get-context --campaign C --storyline Nimras --compact
gm tick --campaign C --pc PC_ID --minutes 15
gm tick --campaign C --storyline Nimras --to d8/dusk
gm set-scene --campaign C --pc PC_ID --scene 'At the workshop'
```

`gm` above abbreviates `uv run -q --project "$GM" python "$GM/mythras_gm.py"`.
You can instead set `MYTHRAS_STORYLINE` to a name or ID. Explicit `--pc` overrides
that environment default; explicit `--storyline` and `--pc` together must agree.
A command without either selector refuses ambiguous play state once a campaign
has storylines. `--storyline world` explicitly selects shared administration.
Legacy campaigns with no storylines continue to work without new flags.

`world_clock` is the selected local clock; `world_high_water` is the furthest
shared date. `storyline.minute_in_watch` provides sub-watch duration tracking.
A watch remains the engine's six-hour unit. `tick --to` preserves the minute
offset if staying within the same watch; use `--minutes` for elapsed time.

Never use `tick --rewind` merely to switch protagonists. Local corrections are
explicit; the high-water mark never rewinds through a local correction.

## Create, group, and migrate

```bash
gm create-storyline --campaign C --name Nimras --pcs PC_ID \
  --at d8/day --minute 13 --session 8 --scene 'In the Lullwater' \
  --arc-file /absolute/path/to/nimras-arc.md
gm update-storyline --campaign C --id STORY_ID --scene 'Corrected pointer'
gm assign-storyline --campaign C --id PARTY_STORY_ID --pcs PC_ID,OTHER_PC
```

A PC belongs to one storyline. Joining a different party requires matching
local dates **and minutes**; the command refuses to invent catch-up, rest,
wages, travel or encounters. The old empty storyline may remain as an archival
scene pointer. Use `split-storyline` to give selected party members a new
clock at the same timestamp; pre-split journal history follows them. Joining
retains their prior journal history without transferring character knowledge.

Migration is deliberate, not guessed from the shared clock. Checkpoint first,
read each PC's last scene and date, then create their storylines. Load the schema
with `load-schema` before using this feature on an older database. Do not import
or clone a live campaign to obtain separate clocks.

Existing operations/events can be assigned without duplication:

```bash
gm assign-storyline-record --campaign C --ids EVENT_ID,AGENDA_ID,BEAT_ID \
  --to STORY_ID
gm assign-storyline-record --campaign C --id EVENT_ID --to STORY_ID --when d8/day
```

Unowned operations are shared world operations. Ownership does not make facts
private: established truths remain shared, but each knower needs an earned,
dated knowledge edge. Legacy journal entries lacking game dates are retained
only for their own PC's storyline history; undated NPC-only/offscreen entries
are hidden from local context until their actual date is backfilled. Real-world
write time is never used to guess a fictional date.

## Sagas and adventures

Every storyline, including a lone PC's, is played as a **saga** made of
**adventures**. Give a new PC a storyline at the first session.

- **Saga line.** One sentence, agreed with the player, saying what this
  protagonist's story is about. Every adventure answers to it. `set-saga`
  replaces it and keeps the earlier lines.
- **Adventure.** The unit of play, moving through
  `proposed -> chosen -> prepared -> active -> concluded` (or `abandoned`;
  an unchosen pitch is `declined`). Only one is active per storyline. Activating
  loads its outline as the storyline's arc. Concluding needs an `--outcome`,
  keeps the outline as it stood at the end, and clears the arc. Between
  adventures the storyline is in **downtime**: pitch the next one, and do not
  improvise a plot into the gap.

```bash
gm set-saga --pc PC --line 'A tired knight looks for a crown worth serving.'
gm add-adventure --pc PC --title 'The Long Shore' --pitch '...'   # one per pitch
gm update-adventure --pc PC --id 'The Long Shore' --status chosen
gm update-adventure --pc PC --id 'The Long Shore' --status prepared \
  --arc-file /abs/long-shore-arc.md --plan LORE_ID
gm update-adventure --pc PC --id 'The Long Shore' --status active
gm update-adventure --pc PC --id 'The Long Shore' --status concluded \
  --outcome 'Supplies crossed; Garr Hew is still loose.'
gm list-adventures --pc PC [--full]
```

`get-context`, `forecast` and `tick` carry `saga` and `adventure` next to the
arc, so the story's purpose stays in context. For a game already in progress,
`add-adventure --status concluded --started D --ended D --outcome ...` backfills
finished adventures, and `--status active --started D` adopts the one being
played, keeping the arc already loaded. An adventure with a `--source` (a
published or written text) cannot be adopted that way: it goes `active` only
when `check-readiness` is clear and `--read-back` is recorded (SCENARIO.md
section 9). Splitting a party copies its saga and
adventures to both halves.

## Adventure templates

A **template** is a prepared adventure that belongs to no storyline: a villain
and their agenda, a cast, places, beats and the SCENARIO.md preparation, kept
in the campaign and written in time relative to its **start**. It is how a
world is populated with things that can happen, and the first thing to pitch.

The words: a **saga** is one storyline's story; an **adventure** is what a
storyline is playing, taken up from a template or prepared for it alone; it
runs in **acts** made of **situations**. A **scenario**, in a published book,
is a template: *And Then the Dragons Came* is one pinned to d-3.

In the package, `adventures/<slug>.md` holds the template; its agendas and
beats are ordinary files carrying `template: <id>`, and a beat's `when` may be
an offset, `+N/watch`:

```yaml
id: "myth-template-drowned-trade"
title: "The Drowned Trade"
status: "waiting"                       # waiting | running | spent
start: {"needs": {"any": [{"contact": "myth-loc-..."}, {"contact": "myth-char-..."}]}}
agendas: ["myth-agenda-..."]
cast: ["myth-char-..."]
places: ["myth-loc-..."]
plan: ["myth-lore-..."]
```

- **The start** is either `at` (a time key: the campaign pins it) or `needs`:
  `fact` (true in the world), `knows` (`{who, fact}`) and `contact` (a played
  PC is at the place or with the person). Conditions are ANDed; `any:` is
  allowed only over `contact`. Ids must resolve, or the import refuses.
- **Waiting**, its agendas are dormant and its beats have no time, so nothing
  in it fires. **Starting** it (`tick` when the start is met, or
  `start-template`) gives each beat its real time from the anchor and wakes
  the agendas not gated on knowledge. A beat whose time would fall before the
  anchor fires at once; nothing is backdated. From then on it runs on the
  clock like any agenda, onscreen or offscreen, whether anybody is there.
- **Touching** a running template needs nothing: a player in its place and
  time sees it and acts in it, and what they do is canon. It stays the
  world's business.
- **Taking it up**: `add-adventure --from-template T` makes it this
  storyline's adventure, `chosen`, with the template's plan; a waiting one
  starts now and a running one is joined where it stands. A second storyline
  taking it up shares it. Prepare and activate it as any adventure; preparing
  lists the template's beats that have already played.
- **Spent**: when all its agendas are achieved, thwarted or abandoned, `tick`
  marks it spent, and an adventure still active on it says so in
  `get-context`: conclude it with the outcome. The package file can seed
  another campaign.
- `tick` reports `unreachable_templates` whose start can no longer be met (the
  person is dead, the fact retired). Rewrite the start or let it go; do not
  leave it waiting forever. Choosing a start is a content decision: propose
  it, do not set it unasked.

```bash
gm list-templates [--status waiting] [--near PC]
gm get-template --id T
gm start-template --id T [--at d5/day]
gm add-adventure --pc PC --from-template T
```

## Fixed history: clocks that trail other clocks

A storyline behind another one is playing dates that are already partly
written. `get-context` lists `clocks_ahead`. Before preparing an adventure or
playing into those dates:

```bash
gm fixed-history --pc PC [--through d30/night]
```

The command lists the other storylines' live events and adventures in that
window. It is for the GM only and grants no knowledge. `update-adventure
--status prepared` runs the same check over the outline's dates, and `tick`
reports `fixed_history` when it enters them. Those outcomes are canon: play
into them or reconcile them explicitly, and never contradict them silently.
When storylines will meet, let the trailing ones catch up first.

## Spells, rest and lodging

After resolving a casting, record its **already paid** effect:

```bash
gm add-timed-effect --campaign C --pc PC_ID --id PC_ID \
  --name 'Change Appearance' --minutes 15 --reserved-mp 1
gm dismiss-effect --campaign C --pc PC_ID --id PC_ID --effect EFFECT_ID
gm rest-character --campaign C --pc PC_ID --id PC_ID --hours 8 --safe
gm rest-character --campaign C --pc PC_ID --id PC_ID --kind short --hours 0.25
```

Tracking does not spend MP again. A critical free spell reserves zero points.
Effects expire only against their owner's party clock. Dismissal frees capacity
but never refunds spent MP. Rest advances that storyline's time, reports due
operations, and restores **only the specified PC**. A full safe rest needs eight
hours; a short spellbook/prayer rest restores one MP per fifteen minutes.
Ongoing effects reserve their MP under CFI. Rest never resets Luck or assumes
other party members also slept. GM approval of safe shelter is represented by
`--safe`; dangerous rest and interrupted rest need actual adjudication.

`get-character` and `get-context` include `clock_status`: effects, reserved MP,
and whether the existing prepaid lodging is still active on that local date.
No rent is silently charged, extended or refunded. Migrate legacy `active_magic`
entries before automated recovery; the rest command refuses unknown lingering
costs rather than guessing. The tracker is authoritative after migration;
legacy entries can be retained as explicitly migrated audit records.

## Temporal knowledge and shared history

- New events and operations acquire their selected storyline automatically;
  event dates, default learning dates and scene/session/arc reads use its clock.
- Fact occurrence and learning dates both bound character knowledge. Future
  facts/interpretations cannot leak through context, journals or character-view.
- Encounter views are isolated to the storyline and date.
- Mutable character state and presence written through the CLI are versioned.
  Earlier NPC edits do not overwrite that NPC's later state. Existing pre-feature
  history cannot be reconstructed from nothing: the migration retains the
  current state as a baseline; ambiguous historical changes require GM review.
- A resolved shared beat is idempotent. It cannot be fired again for a second
  outcome, payment or agenda advance. `tick` reports existing shared outcomes
  encountered by a later-reaching camera to the GM, without granting PC knowledge.
- An earlier action that contradicts already-played later history requires an
  explicit, audited reconciliation. Independent clocks are not parallel worlds.
- In an earlier camera, cascade settles its own plans without rewriting shared
  plans using another camera's future state.

Exports include `storylines.json`, temporal metadata and state histories. Import
preserves them and remaps IDs under `--new-ids`. Older exports remain readable.
Use `--storyline world` for campaign export/administration; play remains scoped.

## Continuing discipline

Keep all gameplay commands scoped. Before speaking for an NPC use `brief` and
`character-view` with the same storyline selector. Do not copy another PC's arc,
scene, rest, Luck or private discoveries into the current one. Pause all clocks
during OOC review. Do not narrate time, pay rent or refresh resources merely
because a different protagonist has advanced farther.

Split a party at its current timestamp with `split-storyline --campaign C --id SOURCE --name NEW --pcs PC_ID`. Pre-split journal history follows the new party. To join, synchronise the dates and minute offsets through play, then use `assign-storyline --campaign C --id DEST --pcs PC_ID`. No recovery or knowledge transfer is inferred.
