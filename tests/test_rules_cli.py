"""The rules-index commands: list-rulesets, build-index, search-rules,
get-passage, get-skeleton. JSON in the engine's usual shape."""
import pytest

import mythras_gm as gm
from test_storylines import call


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(tmp_path / "rules-home"))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    monkeypatch.delenv("MYTHRAS_CAMPAIGN", raising=False)
    monkeypatch.setattr(gm, "DEFAULT_CAMPAIGN", None)
    return tmp_path / "rules-home"


def test_list_rulesets_reports_index_state():
    r = call("list-rulesets")
    by = {x["id"]: x for x in r["rulesets"]}
    assert by["cfi"]["index"]["state"] == "missing"
    assert by["cfi"]["origin"] == "shipped" and by["cfi"]["books"] == ["cfi-srd"]


def test_build_index_then_list_shows_it_current():
    m = call("build-index", ruleset="cfi")
    assert m["manifest"]["chunks"] > 500
    by = {x["id"]: x for x in call("list-rulesets")["rulesets"]}
    assert by["cfi"]["index"]["state"] == "current"


def test_search_rules_returns_cited_snippets():
    r = call("search-rules", query="turn undead", ruleset="cfi", limit=3)
    assert r["ruleset"] == "cfi" and len(r["results"]) == 3
    assert all("citation" in x and "snippet" in x for x in r["results"])


def test_search_rules_accepts_the_legacy_system_name():
    assert call("search-rules", query="turn undead", ruleset="classic-fantasy")["ruleset"] == "cfi"


def test_search_rules_without_a_campaign_uses_the_default(monkeypatch):
    monkeypatch.setattr(gm, "_campaign_ruleset", lambda: None)
    r = call("search-rules", query="initiative")
    assert r["ruleset"] == "mythras-imperative" and r["ruleset_from"] == "default"


def test_search_rules_follows_the_campaign(monkeypatch):
    monkeypatch.setattr(gm, "_campaign_ruleset", lambda: "classic-fantasy")
    r = call("search-rules", query="initiative")
    assert r["ruleset"] == "cfi" and r["ruleset_from"] == "campaign"


def test_get_passage_round_trip():
    hit = call("search-rules", query="know alignment", ruleset="cfi", limit=5)["results"]
    ka = [h for h in hit if "Know Alignment" in h["citation"]][0]
    p = call("get-passage", id=ka["id"], ruleset="cfi")["passage"]
    assert "Very Strong" in p["text"]


def test_an_unbuilt_owned_ruleset_fails_with_the_build_command(home):
    (home / "rulesets").mkdir(parents=True)
    src = home / "sources" / "b"
    src.mkdir(parents=True)
    (src / "page-0001.md").write_text("# B\n\n## S\n\ntext\n")
    (home / "rulesets" / "toy.yaml").write_text(
        f"id: toy\nlicence: owned\nbooks:\n  - id: b\n    source: {src}\n")
    r = call("search-rules", ok=False, query="x", ruleset="toy")
    assert "build-index --ruleset toy" in r["error"]


def test_an_unknown_ruleset_fails_listing_the_known_ones():
    r = call("search-rules", ok=False, query="x", ruleset="nope")
    assert "cfi" in r["error"]
