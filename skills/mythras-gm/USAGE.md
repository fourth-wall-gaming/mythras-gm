# Mythras GM — Complete Reference

Full command reference for the Mythras GM skill. See SKILL.md for quick start.

```bash
uv run -q --project "$GM" python "$GM/mythras_gm.py" <command> [args]
```

`$GM` is the engine directory — the session-start hook's ready line names it
absolutely; see **CLI** in `SKILL.md` for the fallback.

## Session Startup (ALWAYS do this first)

1. `list-campaigns` — find the campaign (or `create-campaign` for a new one;
   published campaigns such as
   [veilwrack-campaign](https://github.com/fourth-wall-gaming/veilwrack-campaign)
   load with `import-campaign --path <clone> --new-ids`).
2. `get-context --campaign <id> --compact` — returns campaign scene/date, PC
   **combat cards** (live state: HP per location, fatigue, luck, AP, damage
   mod, combat styles, passions, characteristics — no skills dict, equipment,
   spells, or prose), NPC roster, locations, factions, active encounters, and
   the last 5 journal events. **This is your save file. Read it before
   narrating.** Drop `--compact` only when you actually need full sheets + the
   lore index. Pull full worldbuilding text on demand with `get-lore --id
   <lore-id>`; never show the player entries with visibility `gm`.
3. **Do not preload the rules.** The CLI resolves every roll deterministically,
   so the rules prose is rarely needed. When a beat needs a rule the engine
   doesn't fully encode, search the campaign's ruleset (`get-skeleton` once,
   then `search-rules` / `get-passage`; see **Rules** below) or the curated graph:
   - `list-rules` — the lean index (id/title/domain/topic/kind) for orientation;
     add `--facets` for the tag lists (heavier) or `--category <domain>` to narrow.
   - `query-rules --facet dim=value [--facet ...] [--match any|all] [--linked]`
     — the live fetch. **`any` (the default) returns rules matching at least
     one facet, ranked by how many they hit; `all` returns only rules carrying
     every facet asked for.** An unknown dimension or value is an error that
     names the valid ones, rather than an empty result that reads like "no
     such rule".
   - `sync-arc --file <arc.md> [--dry-run]` — reconcile the campaign's beats
     to an arc document. **The document is the source of truth and the beats
     are a projection of it**: an arc is a story, has to be rewritable in one
     pass, and holding it as twenty separate rows means the connective tissue
     lives nowhere. Entries are created or updated, entries you delete are
     cancelled (never deleted — something may point at them), and anything
     already `played` or `narrated` is left alone, because the past is not the
     arc's to rewrite. Resolved ids are written back into the file so the next
     sync matches on identity rather than on a title somebody has reworded.
   - `brief --id <npc|place>` — how to play a person, or a place. For a
     location it returns the **staging notes**: what it does to a scene, as
     opposed to where it is. Read it before describing somewhere for the first
     time, the same way you read an NPC before they speak.
   - `list-locations [--campaign <id>]` — the gazetteer index, and which places
     have staging notes. A place without them is an encyclopedia entry: it says
     where, not how to play there, and the command reports the debt so it gets
     filled.
   - `update-location --id <id> --staging-notes "<card>"` — write the card.
     **SENSE** (noise and smell before sight) · **SHAPE** (ways in and out, what
     the space does to a fight or a conversation) · **LIVES** (who is always
     here) · **HANDS** (what is to hand) · **COSTS** (what being here takes) ·
     **TURNS** (what this place becomes under pressure) · **KEY** (the one image
     that is only this place).
   - `list-facets [--dim <d>]` — the facet vocabulary, so a query can be
     composed without guessing at spellings.
   - `get-rule --id <domain>/<slug> [--linked]` — one specific piece.
4. **`tick --campaign <id> --to "<time key>"`** before each new scene — advance
   the world clock and see what the NPCs did while the party was elsewhere.
   (See **Living World** below.)
5. Setting knowledge lives in the campaign's **lore entries** — browse with
   `list-lore`, read with `get-lore`; never show the player entries with
   visibility `gm`.
6. Recap the situation to the player in 2-4 sentences, then play.

## Rules: rulesets, the skeleton, and the index

**Every campaign names a ruleset**, and every rules lookup is scoped to it.

| Ruleset | Books | Where it comes from |
|---|---|---|
| `mythras-imperative` | the Mythras Imperative SRD | shipped (ORC, `vendor/mythras-srd`); the default |
| `cfi` | the Classic Fantasy Imperative SRD | shipped (ORC, `vendor/cfi-srd`); Purewater's |
| `mythras`, `cf`, ... | the owner's own PDFs | built locally by `ingest-book`; never shipped |

Set it with `create-campaign --ruleset cfi` or `update-campaign --ruleset cfi`
(`--system mythras|classic-fantasy` still works and maps onto these), and carry
it in a package as `ruleset: "cfi"` in `campaign.yaml`. `get-campaign` shows it.

**Three layers, smallest first:**

1. **The skeleton** -- `get-skeleton`. Load once at session start. About thirty
   entries: each part of the rules in a line or two, the engine command that
   already resolves it, and where the detail lives. Skeletons are written by hand
   from the ORC SRDs only (`rulesets/<id>.skeleton.md`); an owned ruleset names
   the one it borrows (`skeleton: cfi`), and its pointers become searches of the
   owner's books, so nothing derived from an owned book is ever stored.
2. **The index** -- the full text of every book in the ruleset, one chunk per
   section, searched by keyword (BM25) and meaning (a small local model) at once:
   - `search-rules "can I add DEX to sling damage"` -- five cited snippets.
   - `get-passage --id <id>` -- the whole section.
   - `browse-rules` -- the index by where its rules apply: with no `--facet`,
     every facet and its section count; with `--facet phase=combat-round`
     (repeatable, all must match), those sections' headings, pages and ids.
     `search-rules --facet ...` narrows a search the same way. Every section
     carries `chapter=<slug>`; the rest come from `<ruleset>.facets.yaml` (below).
   - `list-rulesets` / `build-index --ruleset <id> [--rebuild]` -- state and
     upkeep. A shipped index builds itself on first search (about a minute, and
     a one-time ~200 MB model download); a stale one rebuilds itself.
   - Without that download (offline, or no onnxruntime wheel for the platform)
     or with the index open in another process, `search-rules` falls back to
     keyword search over the same sections, needs no index, and reports
     `"mode": "keyword"`. `MYTHRAS_RULES_SEARCH=keyword` forces the fallback.
3. **The curated graph** -- skeleton entries and our own pieces
   (`rules/magic/powers/*`, house rules), faceted in TypeDB:
   `query-rules --facet effect=impale --facet condition=flying`,
   `get-rule --id magic/powers/berserk`, `list-facets`, `list-rules --ruleset cfi`.
   `load-rules --ruleset <id>` rebuilds it (init-db does both shipped rulesets).

The hand-written Mythras pieces and generated CFI magic pieces of v1.2 were
retired in v1.3.0; their ids (`magic/cfi/spell-fireball`,
`magic/power-life-support`, ...) still answer through `get-rule`, with the SRD
passage that replaced them (`rulesets/retired-aliases.json`).

**Facet dimensions:** `phase action effect weapon trigger body severity
condition magic-system stat kind`; `list-facets` gives the values. A misspelt
dim or value is an error that names the valid ones.

### Owned books: the ingestion protocol

If you own the full rules -- Mythras, Classic Fantasy, a companion -- you can
index them on your own machine. The text never leaves it: the extracted pages
and the index live under the **rules home** (`~/.claude/mythras-gm/rules/`, or
`$MYTHRAS_RULES_HOME`), and building is refused anywhere inside the plugin or a
git work tree.

```bash
uv sync --project $GM --extra ingest           # once: pypdf, pdfplumber, cryptography
gm ingest-book --pdf "~/Books/Classic_Fantasy.pdf" --book-id classic-fantasy \
   --title "Classic Fantasy" --ruleset cf --skeleton cfi --check   # look first
gm ingest-book --pdf ... --book-id classic-fantasy --title "Classic Fantasy" \
   --ruleset cf --skeleton cfi                  # extract, add to the ruleset, build
gm ingest-book --pdf "~/Books/Mythras.pdf" --book-id mythras-core \
   --title "Mythras" --ruleset cf               # a second book in the same ruleset
gm update-campaign --ruleset cf                 # play with it
```

`--check` prints the section tree and chunk counts and writes no index: read it
to see the headings came out right before you build. Results from an owned book
cite the page. A campaign package that names a ruleset this machine has not
built still imports, with a warning, and rules search says how to build it.

Where the PDF's bookmarks nest, they set each heading's depth, so chapters come
out as chapters even when a contents page is set in bigger type; a flat outline
leaves depth to type size.

**Facets for an owned book.** Write `<rules-home>/rulesets/<ruleset>.facets.yaml`
beside the ruleset definition. It maps chapter titles and heading patterns to
tags, and names headings only, never text, so it stays with the book on your
machine. Editing it makes the index stale, and the next search rebuilds it.

```yaml
chapters:                                  # every section of the chapter
  - {title: Combat, facets: [phase=combat-round]}
headings:                                  # regex on the slugged heading
  - {match: knockback, facets: [condition=knockback]}
  - {match: "^(?P<name>flight|telepathy)$", chapter: powers,
     facets: ["power={name}", action=use-power]}
```

### A sheet per ruleset

The same person can differ by ruleset -- Gardwen is a cleric in `cfi` and a
druid in `cf`. Put the second sheet beside the first as
`characters/pcs/gardwen.cf.json` (a complete sheet, same id). Import loads the
sheet matching the campaign's ruleset, and export writes it back to the file it
came from. Only characters who actually differ need a second sheet.

## GM Operating Rules

**These have moved to [`TABLE.md`](TABLE.md)**, together with the voice spec, the
turn-shape rules and the mechanics-formatting convention. Conduct used to be
split across this file, the repo's `CLAUDE.md` and a stale agent spec, and the
three had drifted into disagreement.

`TABLE.md` is conduct. This file is the command reference. Read `TABLE.md` before
you narrate anything.

## Mechanical Cheat Sheet

| Situation | Command |
|---|---|
| Plain skill check | `roll-skill --id <char> --skill Perception --difficulty hard` |
| Augment with passion | add `--augment "Loyalty to the Wardens"` |
| Contest (stealth vs perception) | `roll-opposed --id-a X --skill-a Stealth --id-b Y --skill-b Perception` |
| Raw dice | `roll --dice 2d6+3` |
| Start a fight | `start-encounter` → `add-combatant` (each) → `roll-initiative` |
| An attack | `resolve-attack --encounter E --attacker A --defender B --weapon Wingspear --defense parry` |
| New round | `next-round` (resets Action Points) |
| Fight status | `get-encounter` (live HP per location, AP, initiative order) |
| Out-of-combat damage (falls, fire) | `apply-damage --id X --location Chest --damage 6 --ignore-armor` |
| Spawn a monster | `spawn --template <tmpl-id> --name "Stillwight A" --campaign C` |
| Advance world time | `tick --campaign C --to "d-2/dawn"` |
| Who wants what | `list-agendas --campaign C --compact` |
| What happens next | `list-beats --campaign C --pending` |
| Resolve a due beat | `fire-beat --id B --outcome played\|narrated --campaign C --log` |
| Bend a stale beat | `revise-beat --id B --when "d-1/dusk" --at <loc>` |
| Browse worldbuilding | `list-lore --campaign C [--category magic-system] [--visibility player]` |
| Read a lore entry | `get-lore --id <lore-id>` (full rich text + linked entities) |
| Record new canon | `add-lore --campaign C --title T --category culture --narrative "..."` |
| Import sheets (Roll20 JSON) | `import-characters --file chars.json --campaign C [--type npc]` |
| Export sheets (Roll20 JSON) | `export-characters --campaign C [--type pc] --output out.json` |
| Publish a campaign (DB → files) | `export-campaign --campaign C --output dir/` |
| Load a published campaign | `import-campaign --path dir/ [--name N] [--new-ids]` |

**Attacks come in two shapes.**

`attack-roll` + `resolve-effects` is the pair to use whenever a PC is involved,
because the rules put the choice of special effects in the winner's hands and
they must be chosen *before* damage is rolled:

| | |
|---|---|
| `attack-roll --encounter E --attacker A --defender B [--weapon W] [--style S] --defense parry\|evade\|none [--parry-weapon X] [--prone]` | Rolls the exchange. **No damage, no hit locations written.** Freezes the dice on the encounter and returns `available_effects`, already filtered by side, critical/fumble requirements and weapon traits. |
| `resolve-effects --encounter E [--effect <id> ...] [--location Head]` | Validates the selection against the frozen roll, applies the effects in rules order, then rolls damage and settles the wound. Clears the frozen record. |

Effect ids are the same strings as the `effect=` facets in the rules graph, so
`query-rules --facet effect=impale` always finds the piece. An unknown id is
**rejected with a suggestion** rather than silently ignored — `bypass-armour`
tells you it meant `bypass-armor`.

Contested effects (Trip, Disarm, Bleed, Stun Location, Grip, Blind Opponent)
return as `followups` carrying the opposed roll to make. They are never resolved
silently: the loser's choice of resisting skill is a player decision.

`resolve-attack` still does the whole thing in one call — differential, damage,
hit location, parry reduction, armour, wound and AP — and chooses no effects.
Use it for NPC-versus-NPC, where nobody is being asked anything.

Wound levels from the CLI: `minor` (narrate pain), `serious` (1d3 turns no
attacking; opposed Endurance vs the attack roll or limb useless /
unconscious), `major` (incapacitated; death clock). Run those follow-up
Endurance contests with `roll-opposed` or `roll-skill`.

## Character Creation (collaborative)

Walk the player through it conversationally, then persist once:

1. Concept + setting frame (species/culture options come from the
   campaign's lore entries).
2. Characteristics: `--roll` (3d6/2d6+6; avian mods auto-applied only when
   `--species avian`, which is not the default) or
   `--stats` for point-build/assigned. SRD "Dice Roll High" option: roll one
   **extra** die and discard the lowest (3d6 → 4d6 drop lowest;
   2d6+6 → 3d6 drop lowest, +6) — not "roll twice, keep higher".
3. Skills: base values are auto-computed from characteristics; add culture +
   career + bonus allocations (100/100/150 points, or the Skill Pyramid:
   50/40×2/30×3/20×4/10×5) and pass the final values via `--skills`.
4. Combat style (name it evocatively), equipment, armor, up to 3 passions
   (+40/+30/+20 over base).
   **Weapons in `--equipment` MUST be structured objects, not plain
   strings** — `resolve-attack` looks weapons up by `name` and crashes on
   bare strings. Required keys: `name`, `damage`, `size` (S/M/L/H/E):

   ```json
   [{"name": "Wingspear", "damage": "1d8+1", "size": "L"},
    {"name": "Target shield", "damage": "1d3+1", "size": "L"},
    "Warden flight harness", "rations (3 days)"]
   ```

   Non-weapon gear may stay as plain strings.
5. `create-character --campaign <id> --name ... --narrative "<backstory>"`.

## Living World (agendas, clocks, beats)

The simulation layer: what the world is doing while the PCs are somewhere else.
It exists so the story is driven by what NPCs *want* rather than by a fixed
sequence of scenes, and so player action visibly changes the board.

### The model

- **Agenda** — a goal held by a character or faction, with a progress clock.
  *"Santo means to bind a demon into a courtesan and prove himself to his
  father."* `clock 0/6`, `priority 5`.
- **Beat** — the next concrete thing that agenda produces if nobody interferes,
  scheduled against world time (`--when "d-3/night"`) or a clock threshold
  (`--trigger "clock>=4"`). A beat carries a place and a cast.
- **Front** — there is no separate entity; a **faction** is the front. Give the
  faction the agendas and the NPCs inside it their own, sometimes conflicting.

### The world clock

Time keys are `d<day>/<watch>` — day signed and usually counting down to a fixed
event (`d-3` is three days before, `d0` the day itself), watch one of
`dawn | day | dusk | night`. They sort chronologically, which is all `tick`
needs. `tick` refuses to move backwards unless you pass `--rewind`.

### The loop

```bash
# 1. What is in motion?
list-agendas --campaign C --compact

# 2. Move time; find out what came due and whether the PCs can see it
tick --campaign C --to "d-3/night" --set-date "The night before the tourney"

# 3. Beats flagged onscreen -> play them as scenes, then
fire-beat --id B --outcome played --campaign C --log \
          --summary "..." --narrative "..." --advance 2

# 4. Beats flagged offscreen -> they happen anyway; record them as
#    discoverable facts, not as things the PCs witnessed
fire-beat --id B --outcome narrated --campaign C --log --type gm-note \
          --summary "Nus was killed and his body displayed at the Reach"

# 5. When play earns it, move a clock
advance-agenda --id A --by 2 --campaign C --note "The Baron doubled the guard"
```

**Staging is not a GM choice.** A due beat comes back `onscreen` only when a PC
is at its location or named in its cast (read from `myth-presence`), otherwise
`offscreen`. Move the party and the same beat changes character: the attack the
PCs interrupt is the attack they hear about the next morning.

**Outcomes:** `played` (PCs were there), `narrated` (happened off-camera),
`preempted` (PCs stopped it before it fired), `rewritten` (superseded — pair
with `revise-beat`), `cancelled` (no longer possible).

### Adapting as you go

The clocks are there to keep the world honest, not to hold the story on rails.
When play makes a plan stale, change the plan:

- `revise-beat --id B --when ... --at ... --cast ... --onscreen-if ...` — move
  it, restage it, recast it.
- `add-agenda` mid-session when PC action creates a new interest (someone robbed
  now wants restitution; an ally made now has a stake).
- `set-agenda-status --status thwarted` when the players genuinely beat it, and
  let the holder react with a new agenda rather than quietly re-running the old.

The test of a good beat is that it would happen without the PCs. If it only
makes sense when they are watching, it is a scene, not a beat.

## Facts and Knowledge (who knows what)

The state model. **Ground truth lives in exactly one place; everything else is
a query into it.** There is no per-character state store -- a character's
knowledge is a filtered read of the campaign's fact graph, which is what makes
it reconcilable by construction.

### The model

- **`myth-fact`** -- one proposition ("Santo carved Emmeralda at the Sylph's
  Embrace"). It has a **status** (`not-yet-true` -> `established` ->
  `superseded`), a **truth** (`true | false | partial`), and the world-clock
  index at which it became true. Facts are owned by the beat that produces
  them, so the campaign ships with its future already enumerated but not yet
  real.
- **`myth-knows`** -- the edge from a character or faction to a fact, carrying
  **certainty** (`knows | believes | suspects | wrong`), **source**
  (`witnessed | told | deduced | rumor`) and **since** (when they learned it).

Status and truth are independent on purpose. `truth: false` is how you model
the rumour that drives a manhunt -- a proposition that is not true, that people
nonetheless act on.

### The loop

```bash
# what can this character legitimately act on right now?
character-view --campaign C --id <pc> --compact

# a beat fires -> its facts become real -> the people present learn them
establish-fact --id F --when "d-3/night"
learn --knower <pc> --fact F --certainty knows --source witnessed --at "d-3/night"

# who could betray this?
who-knows --campaign C --fact F

# reconcile everything against everything
check-consistency --campaign C
```

`check-consistency` reports:

| Problem | Meaning |
|---|---|
| `knows-unestablished` | someone knows a thing that has not happened yet |
| `knew-too-early` | learned before the fact became true |
| `dangling-knowledge` | edge points at a fact that no longer exists |
| `overdue-fact` | scheduled in the past but never established |

### Knowledge-gated agendas

```bash
require-fact --agenda <a> --fact <f>
```

A **dormant** agenda whose holder knows all its required facts is activated
automatically by `tick`, which reports it in `activated_agendas`. This is how
"the Baron acts the moment he learns he has another son" stops being a note in
a file and becomes a computed consequence of what the players let him see.

### What is a fact, and what is not

**If two characters could act differently depending on whether they know it,
it is a fact. Otherwise it is colour.** A campaign this size wants roughly
20-40 facts, not 500. Weather is not a fact. Who owns the knife is.

Character prose describes **character** -- temperament, skill, history. It must
never assert situation: a sheet that says "he attempted the ritual and fled"
cannot be reconciled against a clock, and will be wrong the moment play
diverges.

## Consequence (when events rewrite intentions)

Facts change what people want. When an agenda dies, the beats it was going to
produce must die with it, and the futures those beats promised must be retired
-- otherwise the graph keeps believing in a night that can no longer happen.

```bash
add-consequence --fact <f> --agenda <a> --effect abandon
add-consequence --fact <f> --agenda <a> --effect stall --amount 2
```

Effects: `thwart` `abandon` `complete` `activate` (status) and `stall`
`advance` (clock). Consequences fire at the **moment a fact is established**,
because `stall`/`advance` are not idempotent.

Note this is the opposite gate from `require-fact`:

| | gated on | example |
|---|---|---|
| `require-fact` | the holder **knowing** | Blau wants revenge once he *learns* Santo is dead |
| `add-consequence` | the fact being **true** | Santo's own agenda ends whether anyone knows or not |

### The cascade

`establish-fact --campaign C`, `fire-beat --campaign C` and every `tick` run it;
`cascade --campaign C` runs it alone.

```
fact established
  -> consequences change agendas          thwart / abandon / stall / advance
  -> knowledge-gated agendas activate
  -> dead agendas cancel their pending beats        <- futures rewritten
  -> facts no live beat can establish are superseded
```

Everything but the consequence step is convergent, so it is safe to re-run.

**`fire-beat` now settles its own facts.** `--outcome played|narrated`
establishes the beat's not-yet-true facts at the current world clock;
`preempted|cancelled|rewritten` supersedes them. Pass `--witnesses id,id` and
those characters learn what they saw. `--no-facts` opts out.

**`supersede-fact --id F --by G`** retires a fact and records what replaced it,
so a corrected belief keeps its history -- the people who learned the old one
still believe it, which is the point.

Two more checks in `check-consistency`: `orphaned-future` (a not-yet-true fact
no live beat will ever establish) and `beat-on-dead-agenda`.

### Intentions are discoverable

A fact can take an **agenda** as its subject, so *"Hanzo means to win the
Tourney with a possessed champion"* is itself a fact people can learn, believe,
or be wrong about. That is most of what the party actually plays for. Use
`--truth partial` for a belief that is right but incomplete.
## Running a Classic Fantasy Imperative Campaign

Classic Fantasy Imperative (CFI) is a second rule system supported alongside
the standard Mythras Imperative rules. CFI adds four classes (Cleric, Fighter,
Magic-User, Rogue), a 0–5 rank progression, a two-axis Alignment system, class
Oaths, arcane and divine magic disciplines, and a large spell library. The CLI
plumbing is complete; this section covers the GM-facing workflow.

### System Setup (one-time per campaign)

1. Create the campaign with the CFI ruleset:
   ```bash
   create-campaign --name "Dungeon of the Iron God" --ruleset cfi
   ```
2. Build the CFI index (idempotent; the first search does it anyway):
   ```bash
   build-index --ruleset cfi    # optional: the first search builds it
   ```
   The whole CFI SRD is in the `cfi` index -- classes, races, alignment,
   equipment, combat, magic, every spell, the monsters -- one chunk per
   section, cited by chapter and section. `get-skeleton --ruleset cfi` is the
   map of it.
3. During play, query CFI rules with `--ruleset cfi`:
   ```bash
   search-rules "cleric rank 1 abilities"
   get-skeleton
   search-rules "fireball"
   get-passage --id cfi-srd/0010-spells/spell-descriptions/fireball
   ```

### CFI Character Creation

Walk the player through all eight steps conversationally, then persist once.
When in doubt about a specific number (racial modifier, spell count, Rank
threshold), `search-rules` rather than stating values from memory.

**Step 1 — Concept and race.** Agree on race (Human, Dwarf, Elf, Gnome,
Half-Elf, Half-Orc, or Halfling) and class (Cleric, Fighter, Magic-User,
Rogue). Humans additionally choose a Culture (Barbarian, Civilized, or
Nomadic). For the full racial dice ranges and averages:
```bash
search-rules "racial characteristics table"
```

**Step 2 — Characteristics.** Use `--roll` for random generation or `--stats`
to pass a pre-built set. Human characteristics are straight 3d6 except SIZ
(2d6+6) and INT (2d6+6). Racial mods are applied by the GM during the
conversational build; only the final values go into `--stats`.

**Step 3 — Attributes.** Derived automatically from characteristics (action
points, damage modifier, initiative bonus, hit points per location, magic
points, movement, luck points). Humans gain +1 Luck Point. For the full
derivation formulae:
```bash
search-rules "damage modifier"
search-rules "luck points"
```

**Step 4–6 — Skills (race + class + bonus points).** CFI skill allocation is
three pools applied in sequence:

| Pool | Points | Source |
|------|--------|--------|
| Race/Culture | 100 | racial Standard + Professional bonuses |
| Class | 100 | class Standard + Professional bonuses (max 3 Professional skills) |
| Bonus | 100 | player's free allocation (max +10 per skill at Rank 1) |

Add all three pools to the characteristic-derived base values, then pass the
final totals in `--skills`. For the class skill lists:
```bash
search-rules "cleric class"   # or fighter / magic-user / rogue
search-rules "class abilities by rank"
```

**Step 7 — Rank.** A new character starts at Rank 0 unless they already meet
the Rank 1 threshold (any 5 class skills at 40%+). Most starting characters
qualify for Rank 1 after applying all three skill pools. Rank determines class
Abilities, HP/Luck/Action Point bonuses, and (for casters) spells in memory.
For the full threshold table:
```bash
search-rules "rank structure"
```

**Step 8 — Alignment, Oath, and Passions.** Each character has two Alignment
codes (Ethical: Lawful/Neutral/Chaotic; Moral: Good/Neutral/Evil), each
starting at INT + POW + 30. Clerics must additionally take a Clerical Oath
(30% + INT + POW) sworn to their religious order. Store both Alignment codes
and the Oath as passions in `--passions`:
```json
{
  "Lawful (Honorable, Disciplined)": 55,
  "Good (Charitable, Merciful)": 55,
  "Oath to the Order of the Golden Sun": 62
}
```
For Alignment rules and Oath mechanics:
```bash
search-rules "alignment system"
search-rules "oaths"
```

**Persisting class metadata (extras-json).** The `create-character` command
builds the mechanical sheet (characteristics, derived attributes, skills,
equipment, combat styles). Class, rank, and alignment are CFI-specific
metadata that ride in the character's `extras-json` bag. Pass them via a
complete character JSON sheet with `import-characters`, where any key not
consumed by the standard schema lands in `extras` automatically:

```json
{
  "name": "Sister Aelindra",
  "stats": {"STR": 11, "CON": 12, "SIZ": 10, "DEX": 11, "INT": 13, "POW": 12, "CHA": 14},
  "class": "cleric",
  "rank": 1,
  "rank_title": "Initiate",
  "alignment_ethical": "Lawful",
  "alignment_moral": "Good",
  "skills": {
    "Combat Skill (Cleric)": 46,
    "First Aid": 42,
    "Influence": 48,
    "Insight": 44,
    "Locale": 43,
    "Sing": 41,
    "Willpower": 47,
    "Channel": 45,
    "Devotion (Order of the Golden Sun)": 45,
    "Lore (Religion)": 42,
    "Healing": 40,
    "Oratory": 43
  },
  "passions": {
    "Lawful (Honorable, Disciplined)": 55,
    "Good (Charitable, Merciful)": 55,
    "Oath to the Order of the Golden Sun": 55
  },
  "combat_styles": [
    {"name": "Cleric (mace and shield)", "value": 46,
     "weapons": [
       {"name": "Mace", "damage": "1d8", "size": "M"},
       {"name": "Medium shield", "damage": "1d4", "size": "L"}
     ]}
  ],
  "equipment": ["chainmail", "holy symbol", "rations (3 days)"],
  "hit_locations": [
    {"name": "Right Leg",  "range": "01-03", "ap": 5, "hp": 5},
    {"name": "Left Leg",   "range": "04-06", "ap": 5, "hp": 5},
    {"name": "Abdomen",    "range": "07-09", "ap": 5, "hp": 6},
    {"name": "Chest",      "range": "10-12", "ap": 5, "hp": 7},
    {"name": "Right Arm",  "range": "13-15", "ap": 5, "hp": 4},
    {"name": "Left Arm",   "range": "16-18", "ap": 5, "hp": 4},
    {"name": "Head",       "range": "19-20", "ap": 5, "hp": 5}
  ],
  "notes": "Human (Civilized) Cleric, Rank 1 Initiate, Order of the Golden Sun"
}
```

```bash
import-characters --file sister-aelindra.json --campaign <id>
```

The keys `class`, `rank`, `rank_title`, `alignment_ethical`, and
`alignment_moral` are not part of the consumed schema so they land verbatim in
`myth-extras-json` and are visible on `get-character --id <id>`.

> **`--species` is a body plan, not a CFI race.** `create-character --species`
> only accepts the engine's body archetypes (`humanoid`, `avian`,
> `winged-quadruped`). Every CFI race (human, dwarf, elf, gnome, halfling,
> half-orc, half-elf) is a `humanoid` for hit-location/body purposes — pass
> `--species humanoid` and apply the race's characteristic modifiers yourself
> via `--stats` (see `search-rules "<race> special rules"`), recording the chosen
> race in the sheet's `notes`/`extras`. The `import-characters` sheet above
> sidesteps this by providing `stats` and `hit_locations` directly.

After import, record a Rank 1 Ability chosen at creation (e.g. Powerful
Concentration) as an `add-lore` entry or in the character's narrative so it
isn't lost between sessions.

### CFI Magic

**Two disciplines, same core engine.** Arcane and Divine both use Magic Points
and the standard casting rules (time, cost, opposed resistance). They differ in
how spells are learned and accessed. For the full casting procedures:
```bash
search-rules "learning new arcane spells"
search-rules "learning new divine spells"
```

**Arcane (Magic-Users).** Spells live in a personal spell book. The caster
uses Arcane Casting as their casting skill. Arcane casters CANNOT cast in
armor. At character creation they know a handful of spells (exact count from
their INT and Arcane Knowledge — see the Magic-User class write-up); on each
new Rank they gain 3 additional spells for free. Extra spells require research
(EXP rolls + study time) or copying from scrolls/books via Read Magic.
```bash
search-rules "learning arcane spells"
```

**Divine (Clerics).** Spells are granted through prayer. Clerics know ALL
spells of their current Rank or lower automatically upon reaching that Rank —
no research, EXP rolls, or spell book. They cast via their Channel skill (and
Devotion for sustained effects). Armor does NOT hinder divine casting.
```bash
search-rules "learning divine spells"
```

**Spells in memory.** Both disciplines require memorization before casting.
After 8 hours rest, the caster spends 15 minutes per spell (study for Arcane,
prayer for Divine) up to their Rank's memory limit. The limit is specified in
each class's Rank Table (formula: INT/4 round down, plus a per-rank cumulative
bonus). Casting does NOT expunge a spell from memory; it can be recast as long
as MP remain.
```bash
search-rules "memorizing spells"
```

**Recording known spells.** CFI reuses the two existing Mythras magic slots:
put CFI divine spells under `theism_spells` and CFI arcane spells under
`sorcery_spells` in the character JSON sheet passed to `import-characters`:

```json
{
  "name": "Sister Aelindra",
  ...
  "theism_spells": ["Avert", "Might", "Calm",
                    "Bless", "Cure Minor Wounds", "Remove Fear"]
}
```

For arcane casters use `"sorcery_spells"` in the import sheet. After import,
the values appear on `get-character` as `theism_spells` / `sorcery_spells`,
stored in `myth-spells-json` under the `theism` / `sorcery` keys respectively.
CFI deliberately reuses those two Mythras magic slots for its divine/arcane
disciplines so that combat-card and Roll20 read-back continue to work.

**Looking up a spell in play.** Fetch one spell by ID or query by facet — do
not load the full list into context:
```bash
search-rules "cure minor wounds"
search-rules "magic missile"
search-rules "cleric spell list"
```

**Turn Undead (Cleric).** Opposed test: Channel vs. highest Willpower undead
in area. Usable once per Short Rest at Rank 1. Use `roll-opposed` for the
resolution, then narrate the result according to the turning outcome table:
```bash
search-rules "cleric rank 1 abilities"
```

## Worldbuilding During Play

New places, factions, and recurring NPCs the fiction generates should be
persisted the moment they matter: `add-location`, `add-faction`,
`create-character --type npc`, `join-faction`, `move-character`. Put the
rich, reusable detail in `--narrative` (stored as `content` in TypeDB) — a
future session's GM (you, with no memory of today) will rely on it.

**Lore is the deep worldbuilding layer.** Anything that isn't a specific
place/person/faction — cosmology, species anatomy, magic systems, careers,
history, religion, economy, house rules — goes in `add-lore` with a
free-form `--category` and `--visibility player|gm`. Link lore to entities
with `--about id,id` or `link-lore`. When the fiction establishes new canon
("the Ossuin never sing indoors"), capture it as lore immediately. This is
what makes the system setting-agnostic: a new campaign is just
`create-campaign` plus a body of lore entries, locations, factions, and
templates — see the
[veilwrack-campaign](https://github.com/fourth-wall-gaming/veilwrack-campaign)
repo (and its `setting/` seed scripts) for the reference pattern.

## Publishing Campaigns

`export-campaign` serializes an entire campaign to a human-readable file
tree — markdown (with frontmatter) for lore/locations/factions, JSON for
characters/templates/encounters/journal, plus a `campaign.yaml` manifest and
a generated README. Commit that directory to a GitHub repo and the campaign
is published: browsable on the web, and loadable by anyone with
`import-campaign --path <dir> --new-ids` (`--new-ids` remaps every entity id
so the campaign imports cleanly into any database; all relations — presence,
faction membership, lore links, encounter rosters, event involvement — are
rebuilt). The round trip is lossless.

**The story plan.** Put `arc: "setting/the-story.md"` in `campaign.yaml` and the
import loads that file's `# ACT` outline into the save, exactly as
`update-campaign --arc-file` would, so the arc rides on `forecast`, `tick` and
`get-context` from the first session. A path that is not in the package fails
the import before anything is written. An export writes the parsed outline back
as `arc_acts:`, because the story file does not travel with a save.

## Files

| File | Purpose |
|---|---|
| `mythras_gm.py` | CLI: persistence + resolution (JSON out) |
| `mythras_engine.py` | Pure rules engine (importable, no I/O) |
| `campaign_io.py` | Campaign publishing: export/import file trees |
| `rules/magic/powers/*.md`, `rules/*/*.md` | Our own curated pieces (powers, house rules), faceted into TypeDB by `load-rules` with the skeleton entries |
| `rulesets/*.yaml`, `rulesets/*.skeleton.md` | Shipped ruleset definitions and their ORC skeletons; `retired-aliases.json` maps v1.2 rule ids to SRD passages |
| `rules/{core-mechanics,combat,magic}.md` | Legacy monolithic references (human-readable source the pieces were distilled from) |
| `schema.tql` | TypeDB myth- namespace (incl. myth-rule graph) |

Campaign settings are published as separate repos (e.g.
[veilwrack-campaign](https://github.com/fourth-wall-gaming/veilwrack-campaign))
and loaded with `import-campaign`.

## Independent PC / party clocks

See [STORYLINES.md](STORYLINES.md) for the complete migration, grouping, temporal
knowledge, rest and effect workflow. In a campaign with multiple storylines,
select `--pc ID` or `--storyline NAME/ID` on play commands, or set
`MYTHRAS_STORYLINE`. `--storyline world` is explicit shared administration.
`create-storyline`, `list-storylines`, `update-storyline` and `assign-storyline`
manage local cursors; `assign-storyline-record` backfills existing records.
The campaign high-water date never moves an inactive PC.
`set-saga`, `set-player-wants`, `add-adventure`, `update-adventure`, `check-readiness`,
`list-adventures` and `fixed-history` hold each storyline's saga line and adventure lifecycle
(STORYLINES.md, "Sagas and adventures"). `list-templates [--status S] [--near PC]`,
`get-template`, `start-template [--at KEY]` and `add-adventure --from-template T`
handle prepared adventures that belong to no storyline; `tick` starts them,
spends them and reports `started_templates`, `spent_templates` and
`unreachable_templates` (STORYLINES.md, "Adventure templates").
`set-player-wants --text T` keeps the player's interview answers, and
`--run-page-file PAGE.md` on `add-adventure` or `update-adventure` keeps the
"How to run this" page (SCENARIO.md). `set-scene --opposition T --toward T` keeps
the plan for the next scene (TABLE.md, "Between scenes"). All three come back on
`get-context`, `forecast` and `tick`, for the Games Master only.
