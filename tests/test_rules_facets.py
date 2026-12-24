"""Facets on a ruleset's index: where in play each rule applies.

The facet rules are a file beside the ruleset definition, <id>.facets.yaml:
chapter titles and heading patterns mapped to tags. They name headings, never
text, so an owner can write them for a book they own and they stay in the
rules home with the book. Every chunk is tagged when it is cut, and search and
browse filter on the tags.
"""
import pytest

import rules_index as ri
from test_rules_search import owned

PAGES = {
    1: "# Hero Creation\n\n## Power Points\n\nPower Points equal POW.\n\n"
       "## Optional: Quick Heroes\n\nRoll fast.\n",
    2: "# Powers\n\n## Telepathy\n\nRead minds at range.\n\n## Flight\n\nFly at speed.\n",
    3: "# Combat\n\n## Knockback\n\nA hard hit throws the target back.\n\n"
       "## Power Points\n\nSpend Power Points to boost an attack.\n",
}
RULES = """\
chapters:
  - title: Hero Creation
    facets: [phase=chargen]
  - title: Combat
    facets: [phase=combat-round]
headings:
  - match: power-points
    facets: [stat=power-points]
  - match: knockback
    facets: [condition=knockback]
  - match: ^optional
    facets: [optional=yes]
  - match: ^(?P<name>telepathy|flight)$
    chapter: powers
    facets: ["power={name}", action=use-power]
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "rules-home"
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(h))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    owned(h, "toy", PAGES, skeleton="mythras-imperative")
    (h / "rulesets" / "toy.facets.yaml").write_text(RULES)
    return h


def by_id(rid="toy"):
    return {c["id"]: c for c in ri.chunk_ruleset(ri.load_ruleset(rid))}


def test_chunks_carry_chapter_heading_and_named_group_facets(home):
    c = by_id()
    assert set(c["toy-book/combat/knockback"]["facets"]) == {
        "chapter=combat", "phase=combat-round", "condition=knockback"}
    assert "power=telepathy" in c["toy-book/powers/telepathy"]["facets"]
    assert "action=use-power" in c["toy-book/powers/flight"]["facets"]
    assert "optional=yes" in c["toy-book/hero-creation/optional-quick-heroes"]["facets"]


def test_a_chapter_restricted_rule_stays_in_its_chapter(home):
    (home / "rulesets" / "toy.facets.yaml").write_text(
        RULES + "  - match: power-points\n    chapter: combat\n    facets: [action=boost]\n")
    c = by_id()
    assert "action=boost" in c["toy-book/combat/power-points"]["facets"]
    assert "action=boost" not in c["toy-book/hero-creation/power-points"]["facets"]


def test_without_a_facet_file_only_the_chapter_is_tagged(home):
    (home / "rulesets" / "toy.facets.yaml").unlink()
    assert by_id()["toy-book/combat/knockback"]["facets"] == ["chapter=combat"]


def test_browse_counts_then_lists_sections(home):
    counts = ri.browse_facets("toy")["facets"]
    assert counts["stat=power-points"] == 2 and counts["phase=chargen"] == 2
    hits = ri.browse_facets("toy", ["stat=power-points", "phase=combat-round"])["sections"]
    assert [h["id"] for h in hits] == ["toy-book/combat/power-points"]
    assert hits[0]["citation"].endswith("Power Points (p. 3)")


def test_search_filters_on_every_facet_given(home, monkeypatch):
    ri.build_index("toy")
    for mode in ("keyword", ""):
        monkeypatch.setenv("MYTHRAS_RULES_SEARCH", mode)
        hits = ri.search("power points", "toy", limit=5, facets=["phase=combat-round"])
        assert hits[0]["id"] == "toy-book/combat/power-points", mode
        assert all("phase=combat-round" in h["facets"] for h in hits), mode


def test_editing_the_facet_file_makes_the_index_stale(home):
    ri.build_index("toy")
    assert ri.index_state("toy")[0] == "current"
    (home / "rulesets" / "toy.facets.yaml").write_text(RULES.replace("knockback]", "thrown]"))
    assert ri.index_state("toy") == ("stale", "source changed")


def test_a_bad_pattern_names_the_file(home):
    (home / "rulesets" / "toy.facets.yaml").write_text("headings:\n  - match: '('\n    facets: [x=y]\n")
    with pytest.raises(ri.RulesetError, match="toy.facets.yaml"):
        by_id()


def test_browse_rules_command(home, monkeypatch):
    import mythras_gm as gm
    from test_storylines import call
    monkeypatch.setattr(gm, "DEFAULT_CAMPAIGN", None)
    assert call("browse-rules", ruleset="toy")["facets"]["condition=knockback"] == 1
    r = call("browse-rules", ruleset="toy", facet="power=flight")
    assert [s["id"] for s in r["sections"]] == ["toy-book/powers/flight"]
    assert "text" not in r["sections"][0] and "snippet" not in r["sections"][0]


def test_search_rules_takes_a_facet(home, monkeypatch):
    import mythras_gm as gm
    from test_storylines import call
    monkeypatch.setattr(gm, "DEFAULT_CAMPAIGN", None)
    monkeypatch.setenv("MYTHRAS_RULES_SEARCH", "keyword")
    r = call("search-rules", query="power points", ruleset="toy", facet="phase=chargen")
    assert [h["id"] for h in r["results"]] == ["toy-book/hero-creation/power-points"]
    assert r["facets"] == ["phase=chargen"]
