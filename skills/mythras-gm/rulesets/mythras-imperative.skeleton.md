# Mythras Imperative: the skeleton

The bare bones of the rules and where the detail lives. Loaded once a session
by `get-skeleton`. Written by hand from the vendored ORC SRD
(`vendor/mythras-srd`); every `more:` pin is tested against the index. A ruleset
that borrows this skeleton (the full Mythras rules) runs each topic as a search
of its own books instead, so nothing here is drawn from an owned book.

## Skill rolls
Roll d100 under the skill. A tenth of the skill or less is a critical, 99-00 a fumble; 01-05 always succeeds and 96-00 always fails.
engine: roll-skill --id --skill [--difficulty]
more: how skills work -> mythras-srd/0003-skills/how-skills-work ; criticals and fumbles -> mythras-srd/0003-skills/how-skills-work/criticals-and-fumbles ; automatic successes -> mythras-srd/0003-skills/how-skills-work/automatic-successes
facets: phase=skill-check, kind=procedure

## Difficulty grades
Very Easy doubles the skill, Easy adds half, Hard takes a third off, Formidable halves, Herculean leaves a fifth. The hardest grade that applies wins.
engine: roll-skill --difficulty
more: modifying skills -> mythras-srd/0003-skills/how-skills-work/modifying-skills
facets: phase=skill-check, kind=table

## Opposed and differential rolls
Opposed: the better success level wins, ties to the higher successful roll. Differential: the difference in success levels counts, as in combat. Over 100%, the highest skill's excess comes off everyone's skill, its own included.
engine: roll-opposed
more: opposed rolls -> mythras-srd/0003-skills/skill-rules-for-different-circumstances-and-situations/opposed-rolls ; differential rolls -> mythras-srd/0003-skills/skill-rules-for-different-circumstances-and-situations/differential-rolls ; skills over 100 -> mythras-srd/0003-skills/skill-rules-for-different-circumstances-and-situations/opposed-skills-over-100 ; reattempting -> mythras-srd/0003-skills/skill-rules-for-different-circumstances-and-situations/reattempting-skills
facets: phase=opposed, trigger=differential, kind=procedure

## Standard and professional skills
Standard skills everyone has, from two characteristics; professional skills only if trained. Combat Style is a standard skill; Magic is professional.
engine: none, read the sheet
more: standard skills -> mythras-srd/0002-characters/step-4-skills/standard-skills ; professional skills -> mythras-srd/0003-skills/professional-skills ; combat style skill -> mythras-srd/0003-skills/standard-skills/combat-style-str-dex ; how good are you -> mythras-srd/0003-skills/skill-rules-for-different-circumstances-and-situations/so-just-how-good-are-you
facets: phase=skill-check, kind=reference-list

## Characteristics and attributes
Seven characteristics (STR CON SIZ DEX INT POW CHA) set the attributes: Action Points (2 for everyone), Damage Modifier, Experience Modifier, Healing Rate, Hit Points per location, Initiative, Luck, Magic Points, Movement.
engine: create-character derives them
more: characteristics -> mythras-srd/0002-characters/step-2-characteristics ; attributes -> mythras-srd/0002-characters/step-3-attributes ; damage modifier -> mythras-srd/0002-characters/step-3-attributes/damage-modifier ; hit points -> mythras-srd/0002-characters/step-3-attributes/hit-points ; action points -> mythras-srd/0002-characters/step-3-attributes/action-points
facets: phase=chargen, stat=damage-modifier, stat=hit-points, stat=action-points, stat=initiative, kind=formula

## Character creation
Concept, characteristics, attributes, skills, culture, career, bonus points, passions, equipment. Heroic options raise starting power.
engine: create-character
more: creation steps -> mythras-srd/0002-characters ; culture -> mythras-srd/0002-characters/step-5-culture ; career -> mythras-srd/0002-characters/step-6-career ; bonus skill points -> mythras-srd/0002-characters/step-7-bonus-skill-points ; experienced characters -> mythras-srd/0002-characters/step-7-bonus-skill-points/creating-experienced-characters
facets: phase=chargen, kind=procedure

## Passions
Loves, hates, loyalties as percentages. A passion can augment a related roll, and deepens or wanes with play.
engine: roll-skill on the passion
more: passions -> mythras-srd/0002-characters/step-8-passions ; using passions -> mythras-srd/0002-characters/step-8-passions/using-passions ; deepening and waning -> mythras-srd/0002-characters/step-8-passions/deepening-and-waning
facets: phase=skill-check, kind=procedure

## Game time
Combat rounds of five seconds; skill time and narrative time for everything else.
engine: tick
more: game time -> mythras-srd/0004-game-system/game-time ; combat rounds -> mythras-srd/0004-game-system/game-time/combat-rounds ; narrative time -> mythras-srd/0004-game-system/game-time/narrative-time
facets: phase=combat-round, kind=reference

## Combat styles
A combat style is one skill covering a group of weapons, often with a trait (mounted fighting, formation and so on).
engine: none, read the sheet
more: combat styles -> mythras-srd/0005-combat/combat-styles ; style traits -> mythras-srd/0005-combat/combat-styles/combat-style-traits-table
facets: weapon=melee, kind=reference

## Combat round and initiative
Initiative sets the order. Each round everyone spends 2 Action Points on attacks, parries, evades and other actions.
engine: start-encounter, roll-initiative, next-round
more: running combat -> mythras-srd/0005-combat/running-combat ; initiative -> mythras-srd/0005-combat/combat-rounds-and-initiative/initiative ; actions in combat -> mythras-srd/0005-combat/combat-rounds-and-initiative/actions-in-combat
facets: phase=combat-round, stat=action-points, stat=initiative, kind=procedure

## Combat actions
Proactive actions (attack, brace, charge, cast, delay, move, outmanoeuvre and more), reactive actions (parry, evade, counter-magic, interrupt), free actions.
engine: attack-roll, resolve-attack
more: proactive actions -> mythras-srd/0005-combat/combat-actions/proactive-actions ; reactive actions -> mythras-srd/0005-combat/combat-actions/reactive-actions ; free actions -> mythras-srd/0005-combat/combat-actions/free-actions
facets: phase=combat-round, action=attack, action=parry, action=evade, action=charge, action=brace, action=cast, action=delay, action=move, action=outmaneuver, action=interrupt, action=counter-spell, action=take-cover, action=ready-weapon, action=regain-footing, action=struggle, action=change-range, action=assess, action=ward-location, action=use-luck, kind=reference-list

## Attacks, parries and damage
Attacker and defender roll differentially. A parry stops damage by comparing weapon sizes; armour subtracts its points from the rest; fumbles hand the other side effects.
engine: resolve-attack, apply-damage
more: attacks and parries -> mythras-srd/0005-combat/how-combat-works/attacks-and-parries ; weapon size -> mythras-srd/0005-combat/how-combat-works/weapon-size ; damage reduction -> mythras-srd/0005-combat/how-combat-works/damage-reduction ; armor -> mythras-srd/0005-combat/how-combat-works/armor ; fumbles -> mythras-srd/0005-combat/how-combat-works/unsuccessful-rolls-and-fumbles
facets: phase=attack, phase=defense, phase=damage, weapon=melee, weapon=size-s, weapon=size-m, weapon=size-l, weapon=impaling, weapon=bludgeoning, weapon=cutting, kind=procedure

## Special effects
Whoever wins the differential picks one effect per success level of difference. Some need a critical, some a fumble by the other side, some a weapon type.
engine: resolve-effects
more: special effects -> mythras-srd/0005-combat/special-effects ; special effects table -> mythras-srd/0005-combat/special-effects/special-effects-table ; bleed -> mythras-srd/0005-combat/special-effects/special-effect-descriptions/bleed ; impale -> mythras-srd/0005-combat/special-effects/special-effect-descriptions/impale ; stun location -> mythras-srd/0005-combat/special-effects/special-effect-descriptions/stun-location
facets: phase=attack, phase=defense, kind=special-effect, trigger=differential, trigger=attacker-critical, trigger=defender-critical, trigger=opponent-fumble, trigger=attacker-fumble, trigger=defender-fumble, effect=impale, effect=sunder, effect=disarm, effect=choose-location, effect=maximize-damage, effect=bypass-armor, effect=grip, effect=damage-weapon, effect=bleed, effect=bash, effect=stun-location, effect=arise, effect=blind-opponent, effect=enhance-parry, effect=force-failure, effect=prepare-counter, effect=scar-foe, effect=select-target, effect=slip-free, effect=withdraw, effect=circumvent-parry, effect=trip

## Close combat situations
Engagement, charging, cover, evading, knockback, leaping attacks, outmanoeuvring, surprise, sweep attacks, situational modifiers.
engine: none, so pick the difficulty
more: close combat -> mythras-srd/0005-combat/close-combat ; situational modifiers -> mythras-srd/0005-combat/close-combat/situational-modifiers ; charging -> mythras-srd/0005-combat/close-combat/charging ; surprise -> mythras-srd/0005-combat/close-combat/surprise ; knockback -> mythras-srd/0005-combat/close-combat/knockback
facets: phase=attack, condition=charging, condition=surprised, condition=engaged, condition=cover, condition=knockback, condition=prone, condition=mounted, kind=modifier

## Ranged combat and firearms
Range, aiming, firing into a crowd, automatic and dual firearms, shields against gunfire.
engine: attack-roll
more: ranged combat -> mythras-srd/0005-combat/ranged-combat ; ranged modifiers -> mythras-srd/0005-combat/ranged-combat/situational-modifiers ; aiming -> mythras-srd/0005-combat/ranged-combat/aiming ; firearms -> mythras-srd/0005-combat/firearms ; automatic fire -> mythras-srd/0005-combat/ranged-combat/automatic-fire
facets: weapon=ranged, weapon=thrown, weapon=firearm, action=aim, kind=modifier

## Arms and armour
Sample weapons (melee and ranged), shields and armour.
engine: none
more: arms and armor -> mythras-srd/0005-combat/arms-and-armor ; armor table -> mythras-srd/0005-combat/arms-and-armor/sample-armor-table ; shields -> mythras-srd/0005-combat/arms-and-armor/sample-shield-table ; melee weapons -> mythras-srd/0005-combat/arms-and-armor/sample-melee-weapons ; ranged weapons -> mythras-srd/0005-combat/arms-and-armor/sample-ranged-weapons
facets: weapon=melee, weapon=ranged, weapon=shield, kind=table

## Movement
Movement rate and situational rates.
engine: none
more: movement -> mythras-srd/0005-combat/movement ; situational movement -> mythras-srd/0005-combat/movement/situational-movement-rates
facets: phase=movement, stat=movement, kind=reference

## Hit locations and wounds
d20 picks the location. Damage to 0 HP is a Serious Wound; down to minus the location's HP is a Major Wound. Blood loss and heroic last actions follow.
engine: apply-damage
more: hit locations -> mythras-srd/0004-game-system/hit-locations/humanoid-hit-locations ; damage and wound levels -> mythras-srd/0004-game-system/damage-and-wound-levels ; serious wound -> mythras-srd/0004-game-system/damage-and-wound-levels/serious-wound ; major wound -> mythras-srd/0004-game-system/damage-and-wound-levels/major-wound ; blood loss -> mythras-srd/0004-game-system/damage-and-wound-levels/blood-loss
facets: phase=wound, phase=damage, severity=minor, severity=serious, severity=major, severity=blood-loss, body=head, body=chest, body=abdomen, body=arm, body=leg, kind=table

## Healing
Natural healing by Healing Rate; First Aid and Healing skills.
engine: heal
more: healing from injury -> mythras-srd/0004-game-system/healing-from-injury ; healing rate -> mythras-srd/0002-characters/step-3-attributes/healing-rate ; first aid -> mythras-srd/0003-skills/standard-skills/first-aid-dex-int
facets: phase=recovery, stat=healing-rate, kind=procedure

## Luck points
Spend one to re-roll (cheat fate), make a desperate effort, or mitigate damage. They refresh each session.
engine: update-character --luck
more: luck points -> mythras-srd/0004-game-system/luck-points ; using luck points -> mythras-srd/0004-game-system/luck-points/using-luck-points ; mitigate damage -> mythras-srd/0004-game-system/luck-points/mitigate-damage ; luck attribute -> mythras-srd/0002-characters/step-3-attributes/luck-points
facets: stat=luck-points, action=use-luck, kind=procedure

## Fatigue
Levels from Fresh down; Endurance rolls against strenuous effort; rest to recover.
engine: update-character
more: fatigue -> mythras-srd/0004-game-system/fatigue ; recovering -> mythras-srd/0004-game-system/fatigue/recovering-from-fatigue
facets: condition=fatigued, phase=hazard, kind=table

## Hazards
Falling, asphyxiation, fire, disease and poison, damaging objects.
engine: roll, apply-damage
more: falling -> mythras-srd/0004-game-system/falling ; asphyxiation -> mythras-srd/0004-game-system/asphyxiation ; fires -> mythras-srd/0004-game-system/fires ; disease and poison -> mythras-srd/0004-game-system/disease-and-poison ; inanimate objects -> mythras-srd/0004-game-system/inanimate-objects
facets: phase=hazard, condition=falling, condition=asphyxiating, condition=burning, condition=poisoned, condition=diseased, condition=underwater, kind=reference

## Magic and power points
A pool equal to POW: Magic Points for magicians, Power Points for superheroes. It recovers by Healing Rate per hour of rest.
engine: update-character --magic-current
more: how powers work -> mythras-srd/0007-magic/how-powers-work ; magicians -> mythras-srd/0007-magic/beginning-powers-and-learning-new-ones/magicians ; superheroes -> mythras-srd/0007-magic/beginning-powers-and-learning-new-ones/superheroes
facets: stat=magic-points, stat=power-points, phase=casting, kind=procedure

## Magic
Cast with the Magic skill. Critical costs nothing; success costs 1 MP; failure costs 1 MP and fails; fumble costs 1d3. Spells are small and limited by INT.
engine: roll-skill on Magic
more: magic -> mythras-srd/0007-magic/magic ; casting spells -> mythras-srd/0007-magic/how-powers-work/casting-spells ; limits to capacity -> mythras-srd/0007-magic/magic/limits-to-magic-capacity ; magic traits -> mythras-srd/0007-magic/magic/magic-traits ; duration -> mythras-srd/0007-magic/magic/duration-of-spells
facets: phase=casting, action=cast, magic-system=magic, kind=procedure

## Spell descriptions
The Imperative spell list: Alarm, Befuddle, Bladesharp, Heal, Sleep and the rest. Look up the spell by name.
engine: none
more: spells -> mythras-srd/0007-magic/magic/spells ; heal -> mythras-srd/0007-magic/spell-descriptions/heal ; sleep -> mythras-srd/0007-magic/spell-descriptions/sleep ; befuddle -> mythras-srd/0007-magic/spell-descriptions/befuddle
facets: phase=casting, magic-system=magic, kind=reference-list

## Superpowers
Core powers are free and always on or at will; Boosts cost Power Points; up to two Limits buy extra Boosts or powers.
engine: none, read the sheet
more: superpowers -> mythras-srd/0007-magic/superpowers ; using superpowers -> mythras-srd/0007-magic/how-powers-work/using-superpowers ; heightened sense -> mythras-srd/0007-magic/powers-descriptions/heightened-sense ; life support -> mythras-srd/0007-magic/powers-descriptions/life-support ; limits -> mythras-srd/0007-magic/limits/vulnerability
facets: magic-system=superpowers, stat=power-points, kind=reference-list

## Improvement
Experience Rolls at story breaks: roll d100 plus INT against the skill; beat it to gain more. Also passions and new skills.
engine: award-experience, improve-skill
more: experience rolls -> mythras-srd/0004-game-system/character-improvement/experience-rolls ; increasing skills -> mythras-srd/0004-game-system/character-improvement/increasing-existing-skills ; increasing passions -> mythras-srd/0004-game-system/character-improvement/increasing-passions ; learning new skills -> mythras-srd/0004-game-system/character-improvement/learning-new-skills
facets: phase=downtime, stat=experience, kind=procedure

## Vehicles
Vehicle statistics, weapons, handling and manoeuvres, sample vehicles.
engine: none
more: vehicles -> mythras-srd/0006-vehicles ; statistics -> mythras-srd/0006-vehicles/statistics ; handling -> mythras-srd/0006-vehicles/handling-and-maneuvers ; sample vehicles -> mythras-srd/0006-vehicles/sample-vehicles
facets: kind=reference

## Creatures
Sample creatures and the creature abilities list (breathe flame, flying, grappler and the rest).
engine: add-template, spawn
more: creatures -> mythras-srd/0008-creatures ; sample creatures -> mythras-srd/0008-creatures/sample-creatures ; creature abilities -> mythras-srd/0008-creatures/creature-abilities ; dragon -> mythras-srd/0008-creatures/sample-creatures/dragon
facets: condition=flying, body=wing, body=avian, kind=reference-list

## Beyond this map
The active ruleset may add magic systems, careers, cultures, creatures and rules this map does not list. Before ruling on anything not here, search the active ruleset.
engine: search-rules
more: search the active ruleset first -> mythras-srd/0002-characters
facets: kind=reference
