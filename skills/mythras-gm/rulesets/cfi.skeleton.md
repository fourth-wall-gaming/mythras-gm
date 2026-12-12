# Classic Fantasy Imperative: the skeleton

The bare bones of the rules and where the detail lives. Loaded once a session
by `get-skeleton`. Written by hand from the vendored ORC SRD
(`vendor/cfi-srd`); every `more:` pin is tested against the index. A ruleset
that borrows this skeleton (full Classic Fantasy) runs each topic as a search
of its own books instead, so nothing here is drawn from an owned book.

## Skill rolls
Roll d100 under the skill. A tenth of the skill or less is a critical, 99-00 a fumble; 01-05 always succeeds and 96-00 always fails.
engine: roll-skill --id --skill [--difficulty]
more: how skills work -> cfi-srd/0005-skills/how-skills-work ; criticals and fumbles -> cfi-srd/0005-skills/how-skills-work/criticals-and-fumbles ; automatic success and failure -> cfi-srd/0005-skills/how-skills-work/automatic-successes
facets: phase=skill-check, kind=procedure

## Difficulty grades
Very Easy doubles the skill, Easy adds half, Hard takes a third off, Formidable halves, Herculean leaves a fifth. The hardest grade that applies wins; they do not stack.
engine: roll-skill --difficulty
more: difficulty grade table -> cfi-srd/0005-skills/how-skills-work/modifying-skills/difficulty-grade-table ; modifying skills -> cfi-srd/0005-skills/how-skills-work/modifying-skills
facets: phase=skill-check, kind=table

## Opposed and differential rolls
Opposed: both roll, the better success level wins, ties go to the higher roll that succeeded. Differential: the difference in success levels is what counts (combat uses this for special effects). Over 100%, the highest skill's excess comes off everyone's skill, its own included.
engine: roll-opposed
more: opposed rolls -> cfi-srd/0005-skills/skill-rules-for-different-circumstances-and-situations/opposed-rolls ; differential rolls -> cfi-srd/0005-skills/skill-rules-for-different-circumstances-and-situations/differential-rolls ; skills over 100 -> cfi-srd/0005-skills/skill-rules-for-different-circumstances-and-situations/opposed-skills-over-100 ; reattempting -> cfi-srd/0005-skills/skill-rules-for-different-circumstances-and-situations/reattempting-skills
facets: phase=opposed, trigger=differential, kind=procedure

## Standard and professional skills
Standard skills everyone has, from two characteristics; professional skills only if trained. Casting, Channel and Devotion are the magic skills.
engine: none, read the sheet
more: standard skills -> cfi-srd/0001-characters/step-4-skills/standard-skills-table ; professional skills -> cfi-srd/0005-skills/professional-skills ; arcane casting -> cfi-srd/0005-skills/professional-skills/arcane-casting-int-pow ; channel -> cfi-srd/0005-skills/professional-skills/channel-int-cha ; devotion -> cfi-srd/0005-skills/professional-skills/devotion-pow-cha
facets: phase=skill-check, kind=reference-list

## Characteristics and attributes
Seven characteristics (STR CON SIZ DEX INT POW CHA) set the attributes: Action Points, Damage Modifier, Experience Modifier, Healing Rate, Initiative, Luck, Magic Points, Movement and Hit Points per location.
engine: create-character derives them
more: characteristics -> cfi-srd/0001-characters/step-2-characteristics ; damage modifier -> cfi-srd/0001-characters/step-3-attributes/damage-modifier/damage-modifier-table ; hit points per location -> cfi-srd/0001-characters/step-3-attributes/hit-points/hit-points-per-location-table ; healing rate -> cfi-srd/0001-characters/step-3-attributes/healing-rate/healing-rate-table ; initiative -> cfi-srd/0001-characters/step-3-attributes/initiative ; movement -> cfi-srd/0001-characters/step-3-attributes/movement-rate
facets: phase=chargen, stat=damage-modifier, stat=hit-points, stat=initiative, kind=formula

## Character creation
Concept, characteristics, attributes, skills, race and culture, class, bonus points. Race and class each give skill quick-picks or a point buy.
engine: create-character
more: creation steps -> cfi-srd/0001-characters ; race and culture -> cfi-srd/0001-characters/step-5-race-culture ; class step -> cfi-srd/0001-characters/step-6-class ; bonus skill points -> cfi-srd/0001-characters/step-7-bonus-skill-points ; experienced characters -> cfi-srd/0001-characters/step-7-bonus-skill-points/creating-experienced-characters
facets: phase=chargen, kind=procedure

## Races and cultures
Humans (barbarian, civilized, nomadic, primitive) and the demi-humans: dwarf, elf, gnome, half-elf, half-orc, halfling. Each has skills, alignment leanings and special rules such as darkvision.
engine: none
more: human cultures -> cfi-srd/0002-culture-and-races/humans ; demi-human races -> cfi-srd/0002-culture-and-races/demi-human-races ; racial characteristics -> cfi-srd/0001-characters/step-2-characteristics/calculating-characteristics/racial-characteristics-table ; dwarf special rules -> cfi-srd/0002-culture-and-races/demi-human-races/dwarf/special-rules
facets: phase=chargen, kind=reference-list

## Classes and ranks
A class is a guild or order with a rank pyramid, 0 to 5. Five class skills at 40% make Rank 1. Each rank unlocks a list of ranked abilities, with one free pick, and adds HP, Luck and AP by the rank table.
engine: none, so read the sheet and look the ability up
more: class abilities by rank -> cfi-srd/0003-classes/cleric/rank-structure/ranked-abilities ; class rank structure -> cfi-srd/0003-classes/class-rank-structure ; increasing in rank -> cfi-srd/0003-classes/increasing-in-rank ; class abilities and rank note -> cfi-srd/0001-characters/step-6-class/class-skill-point-buy/a-note-on-class-abilities-and-rank
facets: phase=chargen, kind=reference

## Cleric
Divine caster: Channel and Devotion, a cleric spell list, Turn Undead. Rank 1 picks include Weapon Precision and Holy Smite.
engine: none
more: cleric class -> cfi-srd/0003-classes/cleric ; cleric rank table -> cfi-srd/0003-classes/cleric/rank-structure/cleric-rank-table ; cleric rank 1 abilities -> cfi-srd/0003-classes/cleric/rank-structure/rank-1 ; turning undead -> cfi-srd/0003-classes/cleric/turning-undead ; cleric spell list -> cfi-srd/0010-spells/cleric-spell-list
facets: magic-system=cleric, kind=reference

## Fighter, Rogue, Magic-User
The other three classes: fighting styles and weapon mastery, thieves' skills and backstab, and arcane casting from a spell book.
engine: none
more: fighter -> cfi-srd/0003-classes/fighter ; rogue -> cfi-srd/0003-classes/rogue ; magic-user -> cfi-srd/0003-classes/magic-user-mage ; mage spell list -> cfi-srd/0010-spells/mage-spell-list
facets: magic-system=mage, kind=reference

## Alignment and passions
Alignment is an Ethical Code (law-chaos) and a Moral Code (good-evil), each a percentage like a passion. Passions can augment a roll, and deepen or wane with play.
engine: roll-skill on the passion
more: alignment -> cfi-srd/0004-alignment-and-passions/alignment ; passions -> cfi-srd/0004-alignment-and-passions/passions ; using alignment and passions -> cfi-srd/0004-alignment-and-passions/using-alignment-and-passions ; deepening and waning -> cfi-srd/0004-alignment-and-passions/deepening-and-waning
facets: phase=skill-check, kind=procedure

## Game time
Combat rounds of five seconds; exploration, skill and narrative time for everything else; short rests restore some abilities.
engine: tick
more: combat rounds -> cfi-srd/0007-game-system/game-time/combat-rounds ; exploration rounds -> cfi-srd/0007-game-system/game-time/exploration-rounds ; short rests -> cfi-srd/0007-game-system/game-time/short-rests
facets: phase=combat-round, kind=reference

## Combat round and initiative
Initiative (d10 plus the attribute) sets the order each round. Everyone acts in turn, spending Action Points: 2 to start, more by rank.
engine: start-encounter, roll-initiative, next-round
more: running combat -> cfi-srd/0008-combat/running-combat ; initiative -> cfi-srd/0008-combat/running-combat/initiative ; actions in combat -> cfi-srd/0008-combat/running-combat/actions-in-combat ; action points -> cfi-srd/0001-characters/step-3-attributes/action-points
facets: phase=combat-round, stat=action-points, stat=initiative, kind=procedure

## Combat actions
Proactive actions (attack, charge, cast, ready, move and so on), reactive actions (parry, evade, counter-spell, interrupt) and free actions (speak, drop an item, use luck).
engine: attack-roll, resolve-attack
more: proactive actions -> cfi-srd/0008-combat/combat-actions/proactive-actions ; reactive actions -> cfi-srd/0008-combat/combat-actions/reactive-actions ; free actions -> cfi-srd/0008-combat/combat-actions/free-actions ; parry -> cfi-srd/0008-combat/combat-actions/reactive-actions/parry ; evade -> cfi-srd/0008-combat/combat-actions/reactive-actions/evade
facets: phase=combat-round, action=attack, action=parry, action=evade, action=charge, action=cast, action=move, action=interrupt, action=counter-spell, kind=reference-list

## Attacks, parries and damage
Attacker and defender roll differentially. A parry stops damage by comparing weapon sizes; armour takes its points off what is left. A fumble or failed attack can hand the defender effects.
engine: resolve-attack, apply-damage
more: attacks and parries -> cfi-srd/0008-combat/how-combat-works/attacks-and-parries ; weapon size -> cfi-srd/0008-combat/how-combat-works/weapon-size ; damage reduction -> cfi-srd/0008-combat/how-combat-works/damage-reduction ; armor -> cfi-srd/0008-combat/how-combat-works/armor ; fumbles -> cfi-srd/0008-combat/how-combat-works/unsuccessful-rolls-and-fumbles
facets: phase=attack, phase=defense, phase=damage, weapon=melee, weapon=size-s, weapon=size-m, weapon=size-l, kind=procedure

## Special effects
Whoever wins the differential picks one effect per success level of difference: bleed, impale, trip, disarm, choose location and the rest. Some need a critical; some only work with certain weapons.
engine: resolve-effects
more: special effects -> cfi-srd/0008-combat/special-effects ; special effects table -> cfi-srd/0008-combat/special-effects/special-effects-table ; bleed -> cfi-srd/0008-combat/special-effects/special-effect-descriptions/bleed ; impale -> cfi-srd/0008-combat/special-effects/special-effect-descriptions/impale ; trip opponent -> cfi-srd/0008-combat/special-effects/special-effect-descriptions/trip-opponent
facets: phase=attack, phase=defense, kind=special-effect, trigger=differential, trigger=attacker-critical, trigger=defender-critical, trigger=attacker-fumble, trigger=defender-fumble, effect=impale, effect=sunder, effect=disarm, effect=choose-location, effect=maximize-damage, effect=bypass-armor, effect=grip, effect=damage-weapon, effect=bleed, effect=bash, effect=stun-location, effect=arise, effect=blind-opponent, effect=enhance-parry, effect=force-failure, effect=prepare-counter, effect=scar-foe, effect=select-target, effect=slip-free, effect=withdraw, effect=circumvent-parry, effect=trip

## Close combat situations
Engagement, charging, cover, evading, knockback, outmanoeuvring several foes, surprise and the situational modifiers table.
engine: none, so pick the difficulty
more: close combat -> cfi-srd/0008-combat/close-combat ; situational modifiers -> cfi-srd/0008-combat/close-combat/situational-modifiers/close-combat-situational-modifiers ; charging -> cfi-srd/0008-combat/close-combat/charging ; surprise -> cfi-srd/0008-combat/close-combat/surprise ; outmaneuvering -> cfi-srd/0008-combat/close-combat/outmaneuvering ; knockback -> cfi-srd/0008-combat/close-combat/knockback
facets: phase=attack, condition=charging, condition=surprised, condition=engaged, condition=cover, condition=knockback, condition=prone, action=outmaneuver, kind=modifier

## Ranged combat
Range bands, aiming, firing into a crowd, and their own modifiers table.
engine: attack-roll
more: ranged combat -> cfi-srd/0008-combat/ranged-combat ; ranged modifiers -> cfi-srd/0008-combat/ranged-combat/situational-modifiers/ranged-combat-situational-modifiers ; aiming -> cfi-srd/0008-combat/ranged-combat/aiming ; firing into a crowd -> cfi-srd/0008-combat/ranged-combat/firing-into-a-crowd
facets: weapon=ranged, weapon=thrown, action=aim, kind=modifier

## Movement
Movement rate per round, climbing, swimming, jumping and terrain.
engine: none
more: movement -> cfi-srd/0008-combat/movement ; situational movement -> cfi-srd/0008-combat/movement/situational-movement-rates ; terrain -> cfi-srd/0008-combat/movement/effects-of-terrain-on-movement
facets: phase=movement, stat=movement, kind=reference

## Hit locations and wounds
d20 picks the location. Damage to 0 HP is a Serious Wound; down to minus the location's HP is a Major Wound, with Endurance rolls against falling unconscious or worse. Blood loss kills slowly.
engine: apply-damage
more: hit locations -> cfi-srd/0007-game-system/hit-locations/humanoid-hit-locations ; damage and wound levels -> cfi-srd/0007-game-system/hit-locations/damage-and-wound-levels ; serious wound -> cfi-srd/0007-game-system/hit-locations/damage-and-wound-levels/serious-wound ; major wound -> cfi-srd/0007-game-system/hit-locations/damage-and-wound-levels/major-wound ; blood loss -> cfi-srd/0007-game-system/hit-locations/blood-loss
facets: phase=wound, phase=damage, severity=minor, severity=serious, severity=major, severity=blood-loss, body=head, body=chest, body=abdomen, body=arm, body=leg, kind=table

## Healing
Natural healing by Healing Rate; First Aid and Healing skills; magical healing.
engine: heal
more: healing from injury -> cfi-srd/0007-game-system/healing-from-injury ; magical healing -> cfi-srd/0007-game-system/healing-from-injury/magical-healing ; first aid -> cfi-srd/0005-skills/standard-skills/first-aid-dex-int
facets: phase=recovery, stat=healing-rate, kind=procedure

## Luck points
Spend one to re-roll (cheat fate), to make a desperate effort, or to mitigate damage. They refresh each session; humans get one more, and every rank adds one.
engine: update-character --luck
more: luck points -> cfi-srd/0007-game-system/luck-points ; using luck points -> cfi-srd/0007-game-system/luck-points/using-luck-points ; mitigate damage -> cfi-srd/0007-game-system/luck-points/mitigate-damage ; luck table -> cfi-srd/0001-characters/step-3-attributes/luck-points/luck-points-table
facets: stat=luck-points, action=use-luck, kind=procedure

## Fatigue
Levels from Fresh to Dead; Endurance rolls against strenuous effort; rest to recover.
engine: update-character
more: fatigue -> cfi-srd/0007-game-system/fatigue ; fatigue levels -> cfi-srd/0007-game-system/fatigue/fatigue-levels-table ; recovering -> cfi-srd/0007-game-system/fatigue/recovering-from-fatigue
facets: condition=fatigued, phase=hazard, kind=table

## Hazards
Falling, asphyxiation, fire, aging and traps.
engine: roll, apply-damage
more: falling -> cfi-srd/0007-game-system/falling ; asphyxiation -> cfi-srd/0007-game-system/asphyxiation ; fires -> cfi-srd/0007-game-system/fires ; traps -> cfi-srd/0007-game-system/traps ; aging -> cfi-srd/0007-game-system/aging
facets: phase=hazard, condition=falling, condition=asphyxiating, condition=burning, condition=underwater, kind=reference

## Magic points
POW worth of magic points. A full night's rest refills them; running out has consequences.
engine: update-character --magic-current
more: magical energy -> cfi-srd/0009-magic/magical-energy ; recovery -> cfi-srd/0009-magic/magical-energy/magic-points-use-recovery ; running out -> cfi-srd/0009-magic/magical-energy/running-out-of-magic-points
facets: stat=magic-points, phase=casting, kind=procedure

## Spellcasting
Memorise spells after 8 hours' sleep; cast with Arcane Casting or Channel; cost in MP by intensity, reduced by caster rank. Armour, engagement and interruption get in the way.
engine: roll-skill on the casting skill
more: memorizing spells -> cfi-srd/0009-magic/memorizing-spells ; casting requirements -> cfi-srd/0009-magic/spell-casting-requirements ; casting cost -> cfi-srd/0009-magic/casting-cost ; cost reduction by rank -> cfi-srd/0009-magic/casting-cost/casting-cost-reduction-and-caster-rank/magic-point-reduction-matrix ; casting in armor -> cfi-srd/0009-magic/spell-casting-requirements/casting-in-armor ; resisting magic -> cfi-srd/0009-magic/resisting-magic
facets: phase=casting, action=cast, magic-system=cleric, magic-system=mage, kind=procedure

## Learning spells
Starting spells; arcane spells from research, spell books and scrolls; divine spells granted with rank.
engine: none
more: starting spells -> cfi-srd/0009-magic/starting-spells ; learning arcane spells -> cfi-srd/0009-magic/learning-new-spells/learning-new-arcane-spells ; learning divine spells -> cfi-srd/0009-magic/learning-new-spells/learning-new-divine-spells ; spell books -> cfi-srd/0009-magic/learning-new-spells/learning-new-arcane-spells/spell-books
facets: phase=downtime, kind=procedure

## Spell traits and descriptions
Every spell lists rank, sphere, cost, area, casting time, duration, range and resist. Look up the spell by name.
engine: none
more: spell traits -> cfi-srd/0009-magic/spell-traits ; spell descriptions -> cfi-srd/0010-spells/spell-descriptions ; fireball -> cfi-srd/0010-spells/spell-descriptions/fireball ; illusions and phantasms -> cfi-srd/0009-magic/illusions-and-phantasms ; dispelling -> cfi-srd/0009-magic/dispelling-magic
facets: phase=casting, kind=reference-list

## Scrolls and magic items
Reading a scroll, defending against one; common potions and elixirs; example magic items.
engine: none
more: scrolls -> cfi-srd/0009-magic/scrolls ; scroll casting difficulty -> cfi-srd/0009-magic/scrolls/reading-a-scroll/scroll-casting-difficulty ; common magic items -> cfi-srd/0006-money-and-equipment/magic-scrolls-potions-and-elixirs-common/common-magic-items-table ; example magic items -> cfi-srd/appendix-a-monsters-and-treasures/example-basic-magic-items
facets: magic-system=mage, kind=reference

## Money and equipment
Coins and exchange rates, encumbrance, weapons (basic and martial), shields, armour, tools.
engine: none
more: exchange rates -> cfi-srd/0006-money-and-equipment/standard-exchange-rates-table ; encumbrance -> cfi-srd/0006-money-and-equipment/encumbrance ; melee weapons -> cfi-srd/0006-money-and-equipment/melee-weapons ; ranged weapons -> cfi-srd/0006-money-and-equipment/ranged-weapons ; armor table -> cfi-srd/0006-money-and-equipment/armor/armor-table ; shields -> cfi-srd/0006-money-and-equipment/melee-weapons/shields
facets: weapon=melee, weapon=ranged, weapon=shield, kind=table

## Improvement
Experience Rolls at story breaks: roll d100 plus INT against the skill; beat it to gain. Also passions, new skills and new class abilities.
engine: award-experience, improve-skill
more: experience rolls -> cfi-srd/0007-game-system/character-improvement/experience-rolls ; increasing skills -> cfi-srd/0007-game-system/character-improvement/increasing-existing-skills ; learning new class abilities -> cfi-srd/0007-game-system/character-improvement/learning-new-class-abilities ; experience modifier -> cfi-srd/0001-characters/step-3-attributes/experience-modifier
facets: phase=downtime, stat=experience, kind=procedure

## Monsters
Monster rank is a guide to danger, not a level. Example monsters and the creature abilities list (breathe flame, flying, frenzy, gaze attack and the rest).
engine: add-template, spawn
more: monster rank -> cfi-srd/appendix-a-monsters-and-treasures/notes-on-monster-rank ; example monsters -> cfi-srd/appendix-a-monsters-and-treasures/example-monsters ; creature abilities -> cfi-srd/appendix-a-monsters-and-treasures/creature-abilities ; dragon -> cfi-srd/appendix-a-monsters-and-treasures/example-monsters/red-dragon-young-adult-rank-10
facets: condition=flying, body=wing, kind=reference-list

## Beyond this map
The active ruleset may add classes, races, magic systems, spells, monsters and rules this map does not list. Before ruling on anything not here, search the active ruleset.
engine: search-rules
more: search the active ruleset first -> cfi-srd/0001-characters
facets: kind=reference
