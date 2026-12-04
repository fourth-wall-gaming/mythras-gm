"""The skeletons: a page and a half per shipped ruleset, ORC only.

Every pin must land on a real chunk -- a skeleton that points at nothing is
worse than none, because the GM trusts it. A ruleset that borrows a skeleton
gets search hints in its own books instead of pins into the SRD.
"""
import pytest

import mythras_effects as fx
import rules_index as ri
from test_storylines import call


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(tmp_path / "rules-home"))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    return tmp_path / "rules-home"


SHIPPED = ["cfi", "mythras-imperative"]


@pytest.mark.parametrize("sid", SHIPPED)
def test_every_pin_resolves_to_a_real_chunk(sid):
    ids = set(ri._chunks_by_id(ri.load_ruleset(sid)))
    sk = ri.parse_skeleton(sid)
    for e in sk["entries"]:
        for topic, pin in e["more"]:
            assert pin in ids, f"{sid}: '{e['name']}' -> {topic} -> {pin} does not exist"


@pytest.mark.parametrize("sid", SHIPPED)
def test_skeleton_size_and_shape(sid):
    entries = ri.parse_skeleton(sid)["entries"]
    assert 25 <= len(entries) <= 45
    for e in entries:
        assert e["summary"] and e["engine"] and e["more"], e["name"]
    assert entries[-1]["name"] == "Beyond this map"
    assert len({e["slug"] for e in entries}) == len(entries)


@pytest.mark.parametrize("sid", SHIPPED)
def test_special_effects_carry_every_engine_effect(sid):
    se = [e for e in ri.parse_skeleton(sid)["entries"] if e["name"] == "Special effects"][0]
    assert set(fx.BY_ID) <= set(se["facets"]["effect"])


def test_own_ruleset_resolves_to_pins():
    r = ri.resolve_skeleton("cfi")
    assert r["borrowed"] is False
    more = r["entries"][0]["more"][0]
    assert more["id"].startswith("cfi-srd/") and "search" not in more


def test_a_borrowing_ruleset_gets_search_hints(home):
    (home / "rulesets").mkdir(parents=True)
    (home / "rulesets" / "cf.yaml").write_text(
        "id: cf\nlicence: owned\nskeleton: cfi\nbooks: []\n")
    r = ri.resolve_skeleton("cf")
    assert r["borrowed"] is True and r["skeleton"] == "cfi"
    classes = [e for e in r["entries"] if e["name"] == "Classes and ranks"][0]
    m = classes["more"][0]
    assert "id" not in m and m["search"] == 'search-rules "class abilities by rank" --ruleset cf'


def test_an_owned_skeleton_file_is_never_read(home):
    """Skeletons come only from ORC rules: a skeleton.md dropped into the rules
    home is ignored, whatever it says."""
    (home / "rulesets").mkdir(parents=True)
    (home / "rulesets" / "cf.yaml").write_text("id: cf\nlicence: owned\nskeleton: cf\nbooks: []\n")
    (home / "rulesets" / "cf.skeleton.md").write_text("# x\n\n## Druids\nderived\nengine: none\nmore: d -> x\n")
    with pytest.raises(ri.RulesetError):
        ri.resolve_skeleton("cf")


def test_get_skeleton_command():
    r = call("get-skeleton", ruleset="cfi")
    assert r["ruleset"] == "cfi" and len(r["entries"]) >= 25
    assert "CLASSES AND RANKS" in r["text"] and "cfi-srd/0003-classes" in r["text"]


def test_skeleton_pieces_for_the_graph():
    pieces = ri.skeleton_pieces("cfi")
    se = [p for p in pieces if p["id"] == "skeleton/cfi/special-effects"][0]
    assert "impale" in se["facets"]["effect"] and se["system"] == "cfi"
    assert "cfi-srd/0008-combat/special-effects" in se["content"]
