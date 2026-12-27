# How to run this: interview, run page, and thinking between scenes

**Status:** approved by Gully, 2026-12-26. Built on `feat/how-to-run-this`, released in v1.6.0.
**Plan:** `docs/superpowers/plans/2026-12-26-how-to-run-this.md`
**Touches:** `TABLE.md`, `SCENARIO.md`, `adventure_tools.py`, `mythras_gm.py`
(`set-scene`), the `mythras-play` and `mythras-scenario` skills, tests

## Why

*Dreams of Lost Children* was played on 2026-12-26 with its cast, agendas, dated
events and acts all in the save. It was "OK". Gully's notes:

- The descriptions did not fit what the story is about.
- There were too many extra chances to find things out. An invented enforcer
  gave up about two acts of the plot in one conversation.
- It felt like one encounter after another. The hero finished in a day, the
  events were dated to later days, and the opposition mostly stood still.
- The Games Master should ask the player at the start how they want it to go.
- Humor is good. Directions are leanings: "never say never".
- Rolls read better in code blocks.

This is for every campaign and ruleset, not for one scenario.

## What changes

### 1. The interview

`SCENARIO.md` already asks for one during preparation. The play ritual does not,
so a game can start without it. Starting an adventure will now include it, about
four questions, asked in conversation, skipping anything already answered:

1. What do you want more of: fights, sneaking, talking, mystery, scares?
2. How dark should it get, and how funny?
3. How closely should I follow the scenario, and how much should I go where you go?
4. Do you know this story already? If so, what may I change?

The answers are kept with the player's storyline, so the next adventure starts
from them and only asks what is different this time.

### 2. The run page

Each adventure gets one page of about 150 words, "How to run this":

- **About:** what the story is about, in a sentence.
- **Dwell on:** what description should keep returning to.
- **Humor:** how much, and where it comes from.
- **Clues:** who holds them, and how little each person knows.
- **Pressure:** who comes after the heroes if left alone.
- **The hero's question:** what this story asks of this character.
- **The player wants:** the interview, in their words.

It is written as leanings. It loads with every `get-context`, `forecast` and
`tick`, beside the acts, so it survives a long session being summarized. The
readiness check lists a missing page as a gap, which stops a published scenario
from starting without one. Other adventures get a reminder.

A campaign's lasting tone stays in its own `TABLE-ADDENDUM.md`.

### 3. Thinking between scenes

When a scene ends, and before the next is narrated, the Games Master settles
three things in silence:

1. Who has learned something, and what do they now believe?
2. What does the opposition do next? At least one of them acts.
3. Which prepared scene are we heading for, and should its date move up?

`set-scene` takes the answers as `--opposition` and `--toward`, saves them for
the Games Master only, and returns them on the next load. If they are left out
it still works, and it replies with the agendas that have not moved lately and
the next prepared events. The answers are a plan and may be dropped when the
player does something better.

### 4. Keeping the plans and the hero's arc current

At the end of *Dreams of Lost Children*, 17 of 27 prepared events were still
pending. Roman, Vasily, Forrester and Fernandez had not advanced one step on
their agendas. Nothing had touched the hero's Passions or the saga line since
they were written. The records existed and were not being used.

| When | What is looked at again |
|---|---|
| Every scene change | The opposition's next move, agendas that moved, dates to bring forward |
| The end of an act, or when an act's question is answered early | The remaining acts and events: keep, move, rewrite or cancel |
| When a choice sets two of the hero's Passions against each other | That choice is recorded, and the ruleset's Passion rules are applied |
| The end of a session or adventure | Passions, the hero's question, the saga line, with the player |

**The hero's arc is a question, never a destination.** The run page gains a
line, **The hero's question**, taken from the saga line and the Passions and
agreed with the player. The Games Master's job is to prepare situations that
ask it. The player answers by what they do, and nobody writes down the answer
in advance.

Major Non-Player Characters get the same check at the end of an act: has what
happened changed what they want?

`set-scene` carries the first row. For the second, it says when every event left
in the current act is finished or the hero has gone past it. The last two are
rules in `TABLE.md` and a step when an adventure is concluded.

A Passion that moves is shown to the player at once:

    Passion   Look after my own   69 → 71

### 5. Clues and invented people (`TABLE.md`)

- Prefer the clues the scenario has, held by the people it gives them to.
- Decide how little a person knows before anybody questions them. A great roll
  gets all of that, and no more.
- Invented people mostly add trouble or texture. If one is about to open a new
  way through the plot, use somebody from the scenario instead.
- If the hero runs ahead of the timetable, bring events forward.

### 6. Rolls in code blocks

`TABLE.md` §3 already asks for this, and the last game drifted into italic
notes at the end. Single rolls will use a fenced block too, so there is one
form. The block sits between the attempt and what comes of it:

    Alexandros   Deceit   (102) → 82   success, higher
    Nurse        Insight   (40) →  7   success

The world still has the last word, no numbers go in the prose, and a test checks
that the documents show only this form.

## Approaches considered

| | Good | Bad |
|---|---|---|
| Rules in `TABLE.md` only | Quickest | We have rules there already that were read and then forgotten |
| **Rules, plus the save carries the page and the plan (recommended)** | They come back on every load, and a missing one is noticed | A small engine change |
| The engine refuses to change scene without a plan | Cannot be skipped | Gets in the way of play, and invites filler answers |

## Not doing

- No fixed list of tones or genres.
- No long questionnaire.
- No change to dice, rules or any campaign's canon.
- No database schema change: adventures are already kept as storyline state.

## How we will know it works

- Tests: the page and the player's answers save, load and survive export and
  import; the readiness gap; `set-scene` with and without a plan; old saves load.
- At the table: play one short adventure and ask Gully whether it felt planned.

## Decided by Gully, 2026-12-26

- **Changes to the hero's Passions are shown as they happen**, in the code block
  with the rolls.
- **Offscreen action stays offscreen.** The opposition's plans, moved events and
  the run page are never shown or hinted at. The player sees them only when they
  arrive in the story, or on asking out of character.

## Settled by default, open to correction

- A quick pick-up game gets two questions: what you want more of, and how dark or
  funny it should be.
