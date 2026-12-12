---
id: "magic/which-book"
title: "Which magic rules govern"
category: "magic"
domain: "magic"
topic: "casting"
kind: "procedure"
summary: "Purewater runs on Classic Fantasy Imperative magic, not Mythras Imperative magic. The two are in the graph together and they disagree."
facets: {"phase": ["casting"], "kind": ["procedure"], "action": ["cast"], "magic-system": ["cleric", "mage", "magic"], "licence": ["ours"]}
links: ["skeleton/mythras-imperative/magic", "skeleton/cfi/spellcasting", "skeleton/mythras-imperative/spell-descriptions", "skeleton/cfi/spell-traits-and-descriptions"]
licence: "ours"
system: "cfi"
---

**Read this before ruling on any casting.** The two books do not agree, so
landing on the wrong one produces a ruling that reads exactly like a correct
one. Since v1.3.0 every campaign names a ruleset and `search-rules` searches
only that one; Purewater's is `cfi`. The table is still worth having when a
note or an old sheet was written against the other book.

| | Mythras Imperative (ruleset `mythras-imperative`) | Classic Fantasy Imperative (ruleset `cfi`) |
|---|---|---|
| casting skill | Magic (POW+CHA) | **Channel (INT+CHA)** for divine, **Arcane Casting (INT+POW)** for arcane |
| intensity | every spell is Intensity 1 | **1 to skill/10**, chosen at casting; Magnitude is always the maximum |
| cost | 0 / 1 / 1 / 1d3 by success level | **per the spell's own Cost line**, halved on a critical, nothing on a failure |
| failure | 1 MP spent | **no MP spent** — or force it, paying in full and losing the spell from memory |
| fumble | 1d3 MP | **half cost, and the spell is expunged** |
| spell list | twenty-four (`search-rules --ruleset mythras-imperative`) | a hundred and forty-three (`search-rules --ruleset cfi`) |

**Classic Fantasy Imperative governs.** The Mythras Imperative magic rules are
kept because the rest of Mythras Imperative — combat, skills, the game system —
is the chassis underneath, and because the Veilwrack campaign on this engine
does use them.

Where both books name the same spell — Light, Sleep, Calm, Chill, Darkness,
Heal, Knock — **they are not the same spell**, and the one in play is the one
in the `cfi` ruleset.

## Piety is Devotion

Gardwen and Nerissa both cast on a **Piety** skill, and the first pass through
these books concluded it was outside both of them. It is not.

CFI gives every cleric two professional skills: **Channel (INT+CHA)** and
**Devotion (POW+CHA)**. Piety is our name for Devotion, and the numbers confirm
it — Nerissa's own sheet reads *"Piety (Devotion) 92"*, and Gardwen's POW 18 +
CHA 14 is a Devotion base of 32 under a skill of 87. They do different jobs and
both are needed:

- **Channel** makes the spell happen, and sets its **Intensity** (skill/10).
- **Devotion** is standing with the god, and sets the spell's **Magnitude** —
  how hard it is to dispel or resist. It is also what an Exhort is rolled
  against and what falls when a cleric acts against the faith.

So there is no house rule here at all. Sheets should say **Devotion**; where one
still says Piety, it means the same thing.

## Clerics do not have a spell list

Worth stating because two sheets are built as though they do. A CFI cleric has
**access to every cleric spell of their Rank or below** and does not know spells
the way a mage knows them — they pray for them. What a sheet needs is the
**Rank** and **what is currently in memory**, not an inventory. A cleric who
wants something else on their list waits for morning.
