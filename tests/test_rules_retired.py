"""The retired curated entries, and the graph that replaced them.

v1.3.0 retired the hand-written Mythras entries and the generated CFI magic
entries: the full SRDs are in the rules index, and the curated graph now holds
the skeletons and our own pieces. Old ids are cited on sheets and in
spell_registry.json, so each must still answer.
"""
import json
import os

import pytest

import mythras_gm as gm
import rules_index as ri
from test_storylines import call

ALIASES = json.load(open(os.path.join(ri.SHIPPED_RULESETS, "retired-aliases.json")))["aliases"]
RULES_DIR = os.path.join(ri.SKILL_DIR, "rules")


def test_every_alias_lands_on_a_real_passage_or_a_kept_rule():
    kept = set()
    import campaign_io
    for root, _, fs in os.walk(RULES_DIR):
        for f in fs:
            kept.add(campaign_io._parse_md(os.path.join(root, f))[0]["id"])
    ids = {r: set(ri._chunks_by_id(ri.load_ruleset(r))) for r in ("cfi", "mythras-imperative")}
    for old, t in ALIASES.items():
        if "rule" in t:
            assert t["rule"] in kept, old
        else:
            assert t["id"] in ids[t["ruleset"]], (old, t)


def test_no_retired_id_is_still_a_file():
    import campaign_io
    for root, _, fs in os.walk(RULES_DIR):
        for f in fs:
            assert campaign_io._parse_md(os.path.join(root, f))[0]["id"] not in ALIASES


def test_ids_cited_on_purewater_sheets_still_answer():
    for old in ("magic/power-life-support", "magic/power-heightened-sense",
                "magic/cfi/spell-fireball", "magic/cfi/spell-magic-missile"):
        r = call("get-rule", id=old)
        assert r["retired"] and r["rule"]["content"], old
    assert "Fireball" in call("get-rule", id="magic/cfi/spell-fireball")["rule"]["name"]


def test_every_spell_registry_rule_answers():
    reg = json.load(open(os.path.join(ri.SKILL_DIR, "spell_registry.json")))["spells"]
    for name, s in reg.items():
        rule = s.get("rule")
        if rule and not rule.startswith("magic/powers/"):
            assert rule in ALIASES, f"{name}: {rule}"


def test_kept_pieces_are_ours():
    import campaign_io
    for root, _, fs in os.walk(RULES_DIR):
        for f in fs:
            meta = campaign_io._parse_md(os.path.join(root, f))[0]
            assert meta.get("licence") == "ours", meta["id"]


@pytest.fixture
def graph(throwaway_database):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    call("load-rules", ruleset="mythras-imperative")
    call("load-rules", ruleset="cfi")


def test_query_rules_finds_skeleton_entries(graph):
    r = call("query-rules", facet="effect=impale", ruleset="cfi")
    assert "skeleton/cfi/special-effects" in [x["id"] for x in r["rules"]]


def test_list_rules_by_ruleset(graph):
    ids = [r["id"] for r in call("list-rules", ruleset="cfi")["rules"]]
    assert "skeleton/cfi/classes-and-ranks" in ids and "magic/powers/berserk" in ids
    assert not any(i.startswith("skeleton/mythras-imperative/") for i in ids)


def test_legacy_system_flag_still_filters(graph):
    ids = [r["id"] for r in call("list-rules", system="classic-fantasy")["rules"]]
    assert "skeleton/cfi/classes-and-ranks" in ids


def test_a_retired_pointer_follows_to_the_power(graph):
    r = call("get-rule", id="magic/binding-school")
    assert r["rule"]["id"] == "magic/powers/the-binding"


def test_an_unknown_rule_suggests_search(graph):
    r = call("get-rule", ok=False, id="magic/never-was")
    assert "search-rules" in r["error"]
