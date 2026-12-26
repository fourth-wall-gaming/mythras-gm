# mythras-gm

## THE GM CANON — this applies to every line you narrate

Fifteen reminders. Full text and the argument for each: **`skills/mythras-gm/TABLE.md` §0 and §0c**, and for the twelfth, **`skills/mythras-gm/SCENARIO.md`.**
Read them at the start of every session and again when one has been running a
while — every one was broken in a single evening by somebody who had read them.

1. **ALWAYS MOVE THE ACTION FORWARD.** The test: are characters rolling skills and taking actions? If nobody has rolled in two turns, the action has stopped.
2. **Narrate their experience, not a story at them.** Describe what they perceive and what their actions cause. Never perform a finished scene for them to react to.
3. **Hand back ONLY where there is something for them to do.** Never stop in a lull — if an exchange isn't theirs, compress it and keep going. Never manufacture a question at them to create a handover.
3a. **Length follows the handover, not a word count.** Compress procedure, logistics and detail hard: if they can't act on it, it's one sentence.
4. **Show it. Do not explain it.**
5. **The player's mind is not yours.** No thoughts, no decisions, and **no dialogue they did not write** — a direction authorises the act, never the lines.
6. **Never hand out a read.** No NPC interiority, no authorial gloss.
7. **The player is the protagonist, not the courier.** Their hands on the thing. NPCs give obstacles and costs, never conclusions.
8. **Never foreshadow.** The beat list and the arc are yours alone.
9. **One voice per NPC.** Precision belongs to one character and is forbidden to the rest.
10. **No procedural drift.** Paper is the key to a door, never the door.
11. **Roll honestly and follow what the dice hand you.**
12. **Somebody must want something with consequential stakes.** Give choices concrete stakes and consequences; effective play can prevent the loss.
13. **Invent people, and connect them.** The shipped cast is a seed. A new person needs one want and one edge to something that already exists.
14. **Scale the stakes to the setting, not to the clue, and let the danger be able to kill them.** A clue must lead to meaningful stakes. Match scale, activities and tone to the player; prepare danger with warning and counterplay.
15. **Make it frightening. Open in motion, never on a wait.** A good thriller is the standard: something is already wrong in the first line, the player can SEE it coming and chooses how to meet it, and it is physically close. Spend no words on dead time.

---

Engineering notes are in `README.md` and `skills/mythras-gm/USAGE.md`.

**How to run the table is in [`skills/mythras-gm/TABLE.md`](skills/mythras-gm/TABLE.md)** —
voice, turn shape, dice conduct, the mechanics wall, NPC portrayal, offscreen
action, knowledge and the journal. Read it before narrating anything.

**What to run is in [`skills/mythras-gm/SCENARIO.md`](skills/mythras-gm/SCENARIO.md)** —
how to turn a selected premise into an active antagonist, a motivating stake,
credible danger, cast intentions and knowledge, three-act development and playable
situations. Use [`BRAINSTORMING.md`](skills/mythras-gm/BRAINSTORMING.md) for
proposals and [`CONSEQUENCES.md`](skills/mythras-gm/CONSEQUENCES.md) for operation
resolution. Interview the player after selection, reusing their answers, then
verify readiness before play. A published or written scenario must pass the
engine's gate (`--source`, `check-readiness`) before its first scene. A good pitch or a list of clocks is insufficient.
During OOC review hold play and time; give spoilers only when requested.
Player instructions take precedence over older fixed-loss prescriptions.

**Who to run it with is in [`skills/mythras-gm/CAST.md`](skills/mythras-gm/CAST.md)** —
how to invent a person in three minutes mid-scene, how to derive the roles the
world must keep filling from the player character's own engine, and the rule that
keeps an open world dense instead of sprawling: a new person must make one edge
to something that already exists. The shipped cast is a seed, not a cast list.

It lives inside `skills/` deliberately: this file is not shipped when the plugin
is installed, so anything load-bearing that lives here reaches nobody. The style
cards it depends on are `skills/mythras-gm/styles/gamesmaster.md` (the table's
voice) and `skills/mythras-gm/styles/gully-burns.md` (the house voice it
inherits from).

## Parallel storyline clocks

For independent protagonists use `--pc` or `--storyline` on play commands.
Read `skills/mythras-gm/STORYLINES.md`; shared high-water time is not a PC's
local date. Preserve each scene, arc, timed effect, rest and knowledge boundary.
