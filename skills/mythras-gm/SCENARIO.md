# SCENARIO.md — from selected premise to playable adventure

Reusable method agreed with the player during the Glass Hounds review,
23 October 2026. Apply to new adventures, replacements and other game systems.
This is preparation guidance, not a script or a requirement for player approval.
Use it after pitch selection; use its questions to improve pitches beforehand.

Workflow: live starting position → diverse seeds → public pitches → player
selection → brief preference interview → cast and opposing plans → knowledge and evidence → act development
→ playable situations → model and verify → play and revise → conclude → downtime.

Each step has a place in the save: the stages of an adventure record
(`add-adventure`, `update-adventure`) and the storyline's saga line, described
in [STORYLINES.md](STORYLINES.md#sagas-and-adventures). The adventure answers to
the saga line. Before preparing dates another storyline has already played,
run `fixed-history`; what it shows is fixed.

Read alongside [BRAINSTORMING.md](BRAINSTORMING.md) and
[CONSEQUENCES.md](CONSEQUENCES.md). The first governs
selection; the second governs attempts, dependencies, clocks and consequences.
Player preferences and the selected genre determine the experience being built.

## After selection: interview the player before deep preparation

A selected premise does not establish the desired style of play. Briefly ask
what would make this adventure fun before designing its deeper cast and events.
Ask these four in conversation, skipping anything already answered:

1. What do you want more of: fights, sneaking, talking, mystery, scares?
2. How dark should it get, and how funny?
3. How closely should I follow the scenario, and how much should I go where you go?
4. Do you know this story already? If so, what may I change?

A quick pick-up game gets the first two. Keep the answers in the player's own
words with `set-player-wants --text "..."`. They stay with the storyline and come
back on every load, so the next adventure starts from them and only asks what is
different this time.

Establish the desired mix of combat, intrigue/social play, exploration, mystery,
magic or the current system's signature activities. These can overlap; ask which
should dominate and which should appear occasionally. Ask about tone, danger,
personal relationships or favourite capabilities only where they remain unclear.
An example is: “For this premise, would you enjoy mostly magical investigation
and infiltration, frequent fights, political intrigue, or exploring strange places?”
Accept free-form answers and changes as play develops.

Write a short player-experience brief and use it to choose protagonist hooks,
antagonist methods, locations, act turns and playable situations. Audit the plan
against it: a magic-heavy adventure needs repeated consequential opportunities
to cast, investigate, disguise, counter and experiment, not merely magical enemies
in otherwise mundane fights. Occasional combat means fewer purposeful battles,
not a compulsory fight at each lead. Respect actual powers and resources; never
force a particular spell or make mundane ingenuity invalid. Preserve credible
danger without confusing player preference with guaranteed safety or victory.

Glass Hounds example: first arrival in a new city; freelance fantasy-agent tone;
magic-heavy with many opportunities for spellcasting, a little fighting, active
adversaries and a meaningful former-teacher relationship. These preferences are
specific to that adventure, not defaults imposed on all future games.

## How to run this

Each adventure gets one page of about 150 words, written before the first scene.
Talk over the tone, the humor and the hero's question with the player. **Clues**
and **Pressure** stay with you. Save it with `update-adventure --run-page-file
PAGE.md`. It loads with every `get-context`, `forecast` and `tick`, so it
survives a long session. The engine refuses more than 300 words.

- **About:** what the story is about, in a sentence.
- **Dwell on:** what description should keep returning to.
- **Humor:** how much, and where it comes from.
- **Clues:** who holds them, and how little each person knows.
- **Pressure:** who comes after the heroes if left alone.
- **The hero's question:** what this story asks of this character. Take it from
  the saga line and the Passions, and agree it with the player.

Write leanings, and leave room for the exception. What the player wants is kept
beside the page, so it is not repeated there. A made-up example:

```
**About:** a lighthouse keeper's family who have been lying to the village to
keep it safe.
**Dwell on:** light and what it falls on; hands at work; what people stop
saying when a stranger walks in.
**Humor:** dry, and mostly from the grandmother. It thins out after dark.
**Clues:** the grandmother knows the whole story and will bargain for it. The
son knows the lamp was out on one night. The village knows only that a boat
was lost.
**Pressure:** the salvage captain wants the wreck and has given the village
three days. After that the captain's crew come up the hill.
**The hero's question:** when is a lie a kindness?
```

A campaign's lasting tone belongs in its own `TABLE-ADDENDUM.md`; this page is
for one adventure.

## 1. State the experience and dramatic problem

Record what the player wants to DO: hunt, investigate, explore, fight, infiltrate,
command, negotiate, survive. Name the PC's personal objective, relevant existing
relationships and starting knowledge. Preserve earned history and approved
character choices. Separate rejected GM invention from unresolved play.

Write the central conflict in plain language: who wants what, who opposes them,
why now, why it matters to this PC, and what becomes worse without effective
intervention. A topic or setting detail alone is not an adventure.

Choose an opening that serves the experience. An outsider investigation needs
room to navigate a new place, follow evidence, judge contacts and discover the
danger. Starting beside the quarry and showing the monster immediately spends
those discoveries. An action opening is appropriate when it serves the chosen
experience; it is not an automatic cure for slow play.

### A motive worth killing for, if pushed

Identify the concrete thing being fought over and why someone values it enough
to kill for it if pushed: a person, freedom, a dangerous secret, a fortune,
a livelihood, a claim to power, or an invention that changes who can hurt whom.
Name who values it, what they stand to gain or lose, and the point at which they
would choose violence. “Someone wants the scroll” is incomplete until the scroll's
use and the cost of losing it are clear. A technical puzzle, disputed credit or
routine administrative inconvenience needs a convincing connection to such stakes.

This tests the strength of motivation; it does not require a murder, a death in
every act, or opponents who all fight to the death. A captain who will pay for
an abduction yet surrender to avoid being killed has coherent limits. Match the
threshold to the agreed genre; a deliberately nonlethal game uses an equally
consequential commitment rather than adding unwanted lethal violence.

Glass Hounds: the manuscript can sever the bindings that make a valuable hunting
pack work. Rennic is carrying it and helping its maker stop the conversion. Senn
therefore has a specific reason to recover the book and silence or capture the
man who threatens her sale; living-caster hunters put magicians' freedom and lives
at stake. Nimras is pursuing his former teacher, so the commission and their
relationship give him a personal reason to act. None of this makes the fellowship
secretly evil or predetermines Rennic's death.

## 1b. The thriller standard

The measure of a prepared situation is not whether it is consequential. It is
**whether it would hold an audience.** Good thrillers are frightening, and that
is the product the player is buying.

Four things make a scene tense, and they are all preparable:

**Open in motion.** Never on a quiet post, a journey, a wait or an arrival.
Start at the moment something is already wrong, already close, already moving.
*"Nothing is happening"* is not an opening, and a scene whose honest summary is
*"he waits for five hours"* has no first line worth writing. Find the moment
forty minutes later and start there.

**Suspense, not surprise.** Fear comes from the audience knowing something is
coming and not knowing when or how it lands — not from an ambush they could not
see. So give warning that is *visible and early*, and then let the player decide
how to meet it. A threat the player watched approach and chose to stand in front
of is frightening; the same threat sprung on them is merely an event. This is
also why warning routes are required: they are not fairness machinery, they are
the mechanism of dread.

**Keep it physically close.** Danger reported is information. Danger in the room,
at a stated distance, closing, is a scene. Prepare distances, exits and how long
each takes, so proximity can be narrated exactly rather than vaguely.

**Spend no words on dead time.** Procedure, travel and waiting compress to one
sentence or to nothing. The length belongs where the risk is.

The test, before running a prepared situation: **what is the first line, and is
something already wrong in it?** If the honest answer is no, you are starting in
the wrong place in your own scene.

## 2. Build an adversary who drives events

For an adversarial adventure, identify the principal antagonist. Give them a
concrete objective, motive, methods, resources, knowledge and next operation.
Explain why they oppose this person or group specifically. Name intended victims
and what the opponent will actually do to them if successful. Write the causal
chain: **objective → motive → next operation → specific opposition to the PC
or someone they care about → credible threatened harm**. Include the opponent's
response to a discovered infiltrator, interrupted operation or lost asset.

Personalise the conflict through the PC's chosen objective, capabilities and
relationships. Passions can deepen it without imposing a contradiction on the
character or making every antagonist cancel the PC's best ability. One capable
antagonist can combine political, commercial and physical danger; do not require
two villains or a sympathetic villain when the premise does not need them.

Give the adversary an organisation the PC can encounter: lieutenants, local
blades, informants, specialists, patrons or buyers with distinct jobs. Assign
quantities, locations, payments and limits. A captured follower, lost weapon,
exposed route or defeated leader must remove real capacity. No endless thugs,
omniscient surveillance or hidden replacement boss to cancel a victory.

A worthy antagonist can be dangerous through intelligence, competence, influence,
force or ruthlessness. They need not be secretly right or equally sympathetic.
They may bargain, flee or surrender without losing responsibility for their acts.
For a non-adversarial genre, define the active hazard or competing interests with
the same causal clarity instead of adding an unrelated villain.

## 3. Give the cast independent intentions

For each consequential person record:

- Role, relationship to the PC, distinctive voice and relevant capabilities.
- What they want, why, what they owe, and where these conflict.
- What they are doing now, their next concrete attempt and fallback.
- Finite resources, dependencies, acceptable bargains and surrender conditions.
- What they know, suspect, misunderstand and do not know.

Develop personal stakes through observable history and present behaviour. A
teacher's precautions, an old promise, an abandoned tool or a request can give
danger meaning. The player owns their character's feelings, conclusions and
choices. An important NPC is not merely a quest dispenser or the source of every
solution. Give the PC consequential work no one else is performing for them.

## 4. Map knowledge and evidence explicitly

Separate world truth, each character's knowledge, their interpretation, and
future intended outcomes. For every actionable secret, state who knows it,
how they learned it, what evidence exists, and how another person could learn it.
Record ignorance as carefully as knowledge: knowing a name is not knowing a
hideout; a handler seeing the PC is not the captain receiving that report.

Give important discoveries multiple independent routes through people, objects,
places and enemy activity. Failed checks change cost, time or exposure without
erasing every route. Obvious observations need no roll. Evidence must enable
action rather than require an endless chain of explanatory conversations.

Ask what each discovery changes: the PC's understanding, target, danger, allies,
available approach or leverage. A revelation should have consequences. Do not
force a twist in every act or declare a prescribed belief the PC must adopt.

## 5. Shape acts around changes in the conflict

Prepare a possible three-act development, adapted to genre:

- Act I: establish the immediate objective, relationships and active opposition.
  Provide a substantial achievable objective and evidence opening the wider
  conflict. Preserve desired exploration or pursuit before spending its reveal.
- Act II: discoveries expose purpose and dependencies. Opponents respond to
  actual information and losses. Offer several physical objectives, conflicting
  relationships, danger, preparation and recovery. Identify a meaningful change
  of understanding or control, not merely a bigger enemy.
- Act III: create decisive opportunities from surviving assets and earlier
  choices. Define what can be seized, prevented, defended, exposed or settled,
  the competing intentions, and concrete possible endings.

For each act state its dramatic purpose, available player objectives, likely
unopposed development, warnings, turning conditions and outcome range. Acts are
opportunities, not appointments. Early success can shorten, replace or finish an
act. No prescribed capture, betrayal, death, speech or compensating tragedy.

### Start Act I at a playable point

Before opening play, write the arrival or current position, immediate objective,
commission and its authority limits, practical landing or base, first contact,
and an actionable lead. Establish what the PC already knows and what they must
discover. Put the first consequential action within reach: choose a route, inspect
a room, approach a contact, follow a trail or deal with an obstacle.

For a newcomer, let finding their way and deciding whom to trust introduce the
city. A reliable contact can provide an address and useful help. Avoid dropping
them beside the quarry with the central monster already on display when the
player chose pursuit and discovery. An action opening remains appropriate if
that is the desired experience. Never rewind another character's live campaign
to make an opening convenient.

Glass Hounds gives a worked possible progression, not a fixed sequence:

| Act | Player objective and discovery | Active threat and possible turn |
|---|---|---|
| I — Find the teacher | Arrive in Purewater; reach Vey; follow Rennic's lodging and workshop contacts; find him and hear why he retained the book | Paid searchers are pursuing the same man; evidence and demonstrations can reveal the glass hunters. Finding Rennic changes the question from where he is to what should be done about the hunt |
| II — Expose and interrupt the hunt | Test the hounds, reach Kest, obtain evidence and choose infiltration, official help, negotiation or direct action | Senn's finite company can use force and attempt capture if it has the means and information. Exposure, lost controllers or surrendered opponents materially change the conflict |
| III — Settle what remains | Prevent any still-possible sale or capture; settle the teacher's return and manuscript custody | Confront only operations that still have people, instruments and access. An early surrender and successful referral may settle the threat without a buyer duel or export interception |

The relationship belongs throughout: the teacher has his own goal and knowledge,
old professional habits provide usable clues, and an actual promise to return
must remain available to fulfil. Never turn affection into immunity or an NPC
promise into a new compulsory mission after its conditions have been met.

## 6. Write playable situations

Turn intentions into encounters and missions: a search of a missing person's
room, a watched contact, an attempted ambush, a dangerous crossing, a workshop
raid, a captive extraction, a convoy interception or a negotiated surrender.
Choose situations appropriate to this premise rather than repeating that list.

Each card needs:

| Field | Required content |
|---|---|
| Dramatic function | What it reveals or changes; act it may serve |
| Actor and objective | Who attempts what, and why |
| Prerequisites | Actual information, access, people and resources required |
| Place | Entrances, exits, distances, cover, hazards and usable objects |
| Timing | Earliest attempt, dependencies, duration and actual deadline |
| Warning and entrances | How the PC encounters or discovers it, with alternatives |
| Opposition | Prepared capabilities, tactics, willingness to injure and limits |
| Player opportunity | Something consequential to accomplish by chosen approaches |
| Resolution | Relevant mechanics and success, partial, failure and retreat outcomes |
| Consequences | Assets changed, knowledge transmitted and successors altered |

These are situations a PC can walk into, interrupt, avoid, prepare for or change.
Do not write their actions or successful NPC outcomes in advance. Give physical
objectives and varied activities; a cast list, briefing sequence or abstract
progress clock cannot substitute for encounters.

## 7. Make peril real and playable

Enemies act for their goals and can win. They can attack, ambush, restrain,
injure, capture or kill when their methods and circumstances warrant it. The PC
can be hurt, defeated or forced to retreat. No predetermined harm does not mean
guaranteed safety or passive opposition.

Match threats to the party's capabilities while allowing credible overwhelming
forces where players have ways to discover, avoid, divide or prepare against
them. State relevant warning, counterplay and escape possibilities. Adjudicate
honestly with the current system. Resource loss, injury and recovery change
later opportunities. Let effective preparation and victories buy real safety.

## 8. Persist in the game's actual model

Use the current game's approved tools and schema. The portable mapping is:

| Design element | Persistent representation |
|---|---|
| Cast and capabilities | Character records and mechanical sheets |
| Personality and intentions | Character score, current activity and agenda |
| Truth and evidence | Fact/proposition records with provenance |
| Knowledge and belief | Per-character edges with source, certainty and time |
| Organisation and resources | Factions, relationships and finite asset inventory |
| Spaces | Locations, staging cards and tactical connections |
| Planned situations | Conditional operations/beats, prerequisites and branches |
| Development | Act outline and dependencies; clocks for earned progress |
| Actual play | Journal, state changes and established outcomes |

For Mythras use TypeDB through the CLI: characters and scores/doing, facts and
learn edges, agendas, locations, beats, GM lore and arc. Planned outcomes remain
not-yet-true; future facts are never learned in advance. Keep proposals outside
the live clock until selected. Do not copy Mythras terminology or mechanics into
another system where its model differs.

On a rebuild, checkpoint the save, retire obsolete events and facts, clear
obsolete knowledge links, reconcile locations/resources and replace the scene.
Read projections back: a superseded flag alone may not remove an old assertion
from a character's view. Preserve the audit. OOC review advances no game time.

## 9. Readiness check and ongoing revision

Before opening play, verify the live starting state, cast, knowledge boundaries,
actionable leads, act development, playable situation cards, mechanical sheets,
finite resources and first meaningful player action. Test refusal, authorities,
negotiation, allies, early antagonist defeat and out-of-order investigation.
Resolve contradictory dependencies and read saved records back. Do not say an
adventure is ready merely because prose exists or a database accepts writes.
Only then `update-adventure --status active`. An adventure without a run page
gets a reminder; a published one is refused.

### Published and written scenarios: a required gate

A scenario taken from a text (a published book, the player's own manuscript) is
loaded into the save **before the first scene**. Record the text with
`--source` on `add-adventure` or `update-adventure`. The engine then refuses
`--status active` until all of this is in the save:

1. **Cast.** Every printed stat block: characteristics, skills, passions,
   powers, combat styles. `create-character` with characteristics alone gives a
   default sheet, and a default sheet is an unloaded one.
2. **Actor notes** for each of them, from the author's own guidance on how that
   person is to be played.
3. **Agendas** for everybody who wants something, with a clock and a holder.
4. **The timeline** as dated beats, including the first day of play.
5. **Facts and knowledge:** what is true, what is wrongly believed, who knows it.
   Planned outcomes stay not-yet-true.
6. **Acts** in the arc file and a Games Master plan in lore. Mark there whatever
   you added that the text does not say.
7. **The run page**, with all six lines ("How to run this", above).
8. **The read-back.** Open the text beside `get-character`, `list-agendas`,
   `forecast` and `list-facts`, compare them record by record, and write what
   you compared in `update-adventure --read-back`.

`check-readiness --id ADVENTURE` lists the gaps by name. It sees missing
records and default sheets; it cannot see a number copied wrongly, which is
what the read-back is for. If a gap turns up in play, stop and load it. Never
estimate a value the text prints.

**End adventures.** When the dramatic question is answered, conclude the
adventure with its outcome, even if loose threads remain. They become
material for pitches, not a reason to widen the adventure as you play.
With the player, look at which Passions moved and how the hero answered the
adventure's question. Play downtime, ask whether the saga line still holds, then
pitch again.

When asked for a GM evaluation, show the entire design including secrets and
weaknesses. Otherwise keep discoveries for play; do not require a spoiler review
or extra approval. After sessions reconcile actual outcomes and ask what worked
or dragged. Revise the situation instead of defending a failed premise.
