---
name: mythras-play
description: Start or resume a session at the Mythras table — loads the conduct rules, the save file and the world clock, then recaps in voice and stops. Use when the user wants to play, continue, or sit down to a campaign.
---

# Sit down at the table

`$GM` is the engine directory — the session-start hook's ready line names it
absolutely; see **CLI** in the `mythras-gm` skill for the fallback.

Run the startup ritual in this order and do not skip a step. The point of the
ritual is that the first beat of a session is the one most likely to be in the
wrong voice, because the wrong voice feels like competence.

1. **Read `$GM/TABLE.md`, then `$GM/styles/gamesmaster.md`.** Both, in full,
   before narrating one line. About 1.2k tokens once.

2. **Select the PC/storyline when the campaign has independent clocks.** Use
   `list-storylines`, then add `--pc ID` or `--storyline NAME/ID` to all play
   calls below. Never rewind the world high-water clock to switch PCs.

   **`list-campaigns`** — find the campaign. If the id the user expects is not
   in the list, **STOP**. Do not import anything; importing a package next to a
   live save forks it.

3. **`get-context --campaign <id> --compact`** — the save file. Scene, PC combat
   cards, NPCs, factions, recent events, the saga line and the adventure in
   play. A new PC gets `create-storyline` first. With `NO SAGA LINE` or
   `between adventures`, set the saga and pitch before opening a scene (the
   `mythras-scenario` skill). With `not_ready`, **STOP**: a published scenario
   has not been loaded. Finish the gate in `$GM/SCENARIO.md` section 9 and open
   no scene until `update-adventure --status active` succeeds. With `NOT ASKED`
   and no adventure in play, interview the player before the first scene
   (`$GM/SCENARIO.md`: four questions, or two for a quick game) and
   `set-player-wants`. In a game already running, carry on and ask at the next
   adventure. Read the `run_page` and let it lead your descriptions; with
   `NO RUN PAGE`, write one. With `clocks_ahead`, run `fixed-history` before
   ticking. Then **`get-skeleton`** once: the campaign's ruleset in a page and
   a half, and where each rule's detail lives (`search-rules` / `get-passage`).

4. **`tick --campaign <id> --to "<time key>"`** if the clock has moved. Watches
   are `dawn / day / dusk / night`. Roll every beat that comes due, including
   offscreen ones — a beat is an attempt, not a script.

5. **Refresh Luck** to maximum for every PC (it replenishes per session, not per
   night) and **`log-event --type session-start`**.

6. **Recap in two to four sentences, in voice**, and then **stop**. Do not open
   with a question, a menu, or a summary of the rules. End the recap on the
   situation the player is standing in, and hand them the floor.

At every scene change, settle three things in silence: who has learned something,
what the opposition does next, and which prepared scene we are heading for. Then
`set-scene --scene ... --opposition ... --toward ...` (`$GM/TABLE.md`, "Between
scenes"). The plan needs a storyline; without one, `create-storyline` first.

Before any NPC speaks for the first time in a scene, `brief --id <npc>`. If it
returns no notes, that NPC gets one line of business and no dialogue until you
write them.
