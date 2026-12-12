#!/usr/bin/env python3
"""Map every retired curated rule id to the SRD passage that replaces it.

The hand-written Mythras entries and the generated CFI magic entries were
retired when the full SRDs went into the rules index (v1.3.0). Their ids are
still cited -- on character sheets, in spell_registry.json, in old journals --
so `get-rule <old id>` must keep answering. This writes
skills/mythras-gm/rulesets/retired-aliases.json: old id -> {ruleset, id}.

Exact slug matches first (spells, powers, CFI magic topics); the rest by a
real hybrid search on the entry's title, which is why this needs the models.
Review the printed table before committing the output.

Usage (from the repo root, with MYTHRAS_RULES_HOME outside any git tree):
    uv run --project skills/mythras-gm python scripts/build_retired_aliases.py <rules-dir>
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "mythras-gm"))
import campaign_io  # noqa: E402
import rules_index as ri  # noqa: E402

OUT = os.path.join(ROOT, "skills", "mythras-gm", "rulesets", "retired-aliases.json")

# Entries whose nearest SRD passage a search gets wrong, settled by hand.
M = "mythras-srd/"
MANUAL = {
    "skill/bonus-skill-points": M + "0002-characters/step-7-bonus-skill-points",
    "skill/experience": M + "0004-game-system/character-improvement/experience-rolls",
    "skill/how-skills-work": M + "0003-skills/how-skills-work",
    "skill/professional-skills": M + "0003-skills/professional-skills",
    "skill/standard-skills": M + "0002-characters/step-4-skills/standard-skills",
    "vehicle/sample-vehicles": M + "0006-vehicles/sample-vehicles",
    "vehicle/traits": M + "0006-vehicles/statistics/traits",
    "vehicle/weapons": M + "0006-vehicles/weapons",
    "combat/arms-and-armor": M + "0005-combat/arms-and-armor",
    "combat/attack-resolution": M + "0005-combat/how-combat-works/attacks-and-parries",
    "combat/close-combat": M + "0005-combat/close-combat",
    "combat/firearm-rules": M + "0005-combat/firearms",
    "combat/firearms": M + "0005-combat/firearms",
    "combat/situational-modifiers": M + "0005-combat/close-combat/situational-modifiers",
    "combat/special-effects-defensive": M + "0005-combat/special-effects/special-effects-table",
    "combat/special-effects-offensive": M + "0005-combat/special-effects/special-effects-table",
    "magic/limits": M + "0007-magic/superpowers",
    "magic/spell-traits": M + "0007-magic/magic/magic-traits",
    "magic/spell-list": M + "0007-magic/magic/spells",
    "magic/cfi/spell-list": "cfi-srd/0010-spells",
    "character/chargen": M + "0002-characters",
    "character/derived-attributes": M + "0002-characters/step-3-attributes",
    "system/environment-and-objects": M + "0004-game-system/inanimate-objects",
    "system/fatigue": M + "0004-game-system/fatigue",
    "system/luck": M + "0004-game-system/luck-points",
    "system/disease-poison": M + "0004-game-system/disease-and-poison",
}
# Retired entries that were only ever pointers to one of ours.
TO_RULE = {"magic/binding-school": "magic/powers/the-binding"}
# Ours: house rules and setting overlays. Not retired.
KEEP = {"magic/scrolls", "combat/aerial-rules", "magic/which-book"}


def pieces(rules_dir):
    for root, _, files in os.walk(rules_dir):
        if os.sep + "powers" in root:
            continue          # ours; not retired
        for fn in sorted(files):
            if fn.endswith(".md"):
                meta, _ = campaign_io._parse_md(os.path.join(root, fn))
                if meta.get("id") and meta["id"] not in KEEP:
                    yield meta


def main(rules_dir):
    ids = {r: set(ri._chunks_by_id(ri.load_ruleset(r))) for r in ("cfi", "mythras-imperative")}
    out = {}
    for m in pieces(rules_dir):
        rid, slug = m["id"], m["id"].rsplit("/", 1)[-1]
        rs = "cfi" if rid.startswith("magic/cfi/") else "mythras-imperative"
        if rid in TO_RULE:
            out[rid] = {"rule": TO_RULE[rid]}
            print(f"{'rule':6} {rid:55} -> {TO_RULE[rid]}")
            continue
        target = MANUAL.get(rid)
        if not target and slug.startswith("spell-"):
            name = slug[6:]
            base = ("cfi-srd/0010-spells/spell-descriptions/" if rs == "cfi"
                    else "mythras-srd/0007-magic/spell-descriptions/")
            for cand in (name, name + "-r", name + "-x"):
                if base + cand in ids[rs]:
                    target = base + cand
                    break
        if not target and slug.startswith("power-"):
            cand = "mythras-srd/0007-magic/powers-descriptions/" + slug[6:]
            if cand in ids[rs]:
                target = cand
        if not target and rs == "cfi":
            hits = [i for i in ids[rs] if i.startswith("cfi-srd/0009-magic/") and i.endswith("/" + slug)]
            if hits:
                target = sorted(hits, key=len)[0]
        how = "slug" if target else "search"
        if not target:
            title = re.sub(r"\s*\(.*?\)", "", m.get("title", slug))
            q = f"{title}. {m.get('summary', '')}"
            hits = [h for h in ri.search(q, rs, limit=8) if h.get("kind") == "source"]
            target = hits[0]["id"] if hits else None
        out[rid] = {"ruleset": rs, "id": target}
        print(f"{how:6} {rid:55} -> {target}")
    missing = [k for k, v in out.items() if "rule" not in v and not v["id"]]
    if missing:
        sys.exit(f"no target for: {missing}")
    with open(OUT, "w") as f:
        json.dump({"_comment": "Generated by scripts/build_retired_aliases.py. Retired curated "
                               "rule id -> the SRD passage that replaced it.",
                   "aliases": dict(sorted(out.items()))}, f, indent=1)
    print(f"{len(out)} aliases -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "skills", "mythras-gm", "rules"))
