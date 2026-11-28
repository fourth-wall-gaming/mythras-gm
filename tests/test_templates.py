"""Adventure templates: prepared adventures that start on a date or a trigger
and then run on the world clock. Pure logic first, then the database."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "mythras-gm"))
import mythras_engine as eng  # noqa: E402


def test_offsets():
    a = eng.parse_time_key('d5/dusk')
    assert eng.resolve_offset('+0/night', a) == eng.parse_time_key('d5/night')
    assert eng.resolve_offset('+2/day', a) == eng.parse_time_key('d7/day')
    assert eng.resolve_offset('+1', a) == eng.parse_time_key('d6/dusk')
    assert eng.resolve_offset('+0/dawn', a) == a          # before the anchor: clamped
    assert eng.parse_offset('+3/night') == (3, 'night')
    assert eng.parse_offset('+1') == (1, None)
    for bad in ('2/day', '+x', '+1/noon', '-1/day', ''):
        with pytest.raises(ValueError):
            eng.parse_offset(bad)


def test_start_validation():
    assert eng.start_errors({'at': 'd3/day'}) == []
    assert eng.start_errors({'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f1'}}]}) == []
    assert eng.start_errors({'needs': {'any': [{'contact': 'l1'}, {'contact': 'c2'}]}}) == []
    assert eng.start_errors({})
    assert eng.start_errors({'at': 'd1/day', 'needs': [{'fact': 'f'}]})
    assert eng.start_errors({'needs': [{'smell': 'x'}]})
    assert eng.start_errors({'needs': {'any': [{'fact': 'f'}]}})       # any: only over contact
    assert eng.start_errors({'needs': []})
    assert eng.start_errors({'at': 'tomorrow'})
    assert sorted(eng.start_targets(
        {'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f2'}}]})) == ['c1', 'f1', 'f2']
    assert eng.start_targets({'at': 'd3/day'}) == []


def test_should_start():
    W = dict(facts=set(), knows=set(), places=set(), people=set())
    now = eng.parse_time_key('d4/day')
    assert eng.template_should_start({'at': 'd4/day'}, now, W)
    assert not eng.template_should_start({'at': 'd4/dusk'}, now, W)
    both = {'needs': [{'fact': 'f1'}, {'knows': {'who': 'c1', 'fact': 'f1'}}]}
    assert not eng.template_should_start(both, now, {**W, 'facts': {'f1'}})
    assert eng.template_should_start(both, now, {**W, 'facts': {'f1'}, 'knows': {('c1', 'f1')}})
    door = {'needs': {'any': [{'contact': 'stairs'}, {'contact': 'hesk'}]}}
    assert eng.template_should_start(door, now, {**W, 'people': {'hesk'}})
    assert eng.template_should_start(door, now, {**W, 'places': {'stairs'}})
    assert not eng.template_should_start(door, now, W)


# ---------------------------------------------------------------------------
# The database: package I/O
# ---------------------------------------------------------------------------
import json  # noqa: E402
import uuid  # noqa: E402

import campaign_io  # noqa: E402
from test_storylines import call  # noqa: E402


def write_package(root, start, status="waiting", started_at=None, beat_when="+1/night"):
    """A minimal campaign with one template: a dock, a smuggler, her agenda and two beats."""
    u = uuid.uuid4().hex[:8]
    ids = dict(camp=f"myth-campaign-t{u}", loc=f"myth-loc-dock{u}", far=f"myth-loc-far{u}",
               char=f"myth-char-hesk{u}", pc=f"myth-char-pc{u}", agenda=f"myth-agenda-trade{u}",
               b1=f"myth-beat-boats{u}", b2=f"myth-beat-clock{u}", lore=f"myth-lore-plan{u}",
               tpl=f"myth-template-trade{u}")
    start = json.loads(json.dumps(start).replace("LOC", ids["loc"]).replace("CHAR", ids["char"]))

    def md(rel, meta, body=""):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(campaign_io._emit_frontmatter(meta) + "\n\n" + body)

    root.mkdir(parents=True, exist_ok=True)
    (root / "campaign.yaml").write_text(f'id: "{ids["camp"]}"\nname: "Template test {u}"\ntime_index: 64\n')
    md("locations/dock.md", {"id": ids["loc"], "name": "The Shoals stairs"})
    md("locations/far.md", {"id": ids["far"], "name": "Somewhere else"})
    for key, name, kind in (("char", "Hesk Marrow", "npc"), ("pc", "A player", "pc")):
        p = root / "characters" / f"{key}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"id": ids[key], "name": name, "type": kind,
                                 "location": ids["loc"] if key == "char" else ids["far"]}))
    md("lore/plan.md", {"id": ids["lore"], "title": "The Drowned Trade: preparation",
                        "category": "scenario", "visibility": "gm"}, "Acts and situations.")
    md("agendas/trade.md", {"id": ids["agenda"], "title": "Sell the drowned", "status": "active",
                            "clock_size": 4, "clock_filled": 0, "holder": ids["char"],
                            "template": ids["tpl"]})
    md("beats/boats.md", {"id": ids["b1"], "title": "The black boats go out", "when": beat_when,
                          "agenda": ids["agenda"], "place": ids["loc"], "template": ids["tpl"]})
    md("beats/clock.md", {"id": ids["b2"], "title": "A body on the stairs", "trigger": "clock>=2",
                          "agenda": ids["agenda"], "place": ids["loc"], "template": ids["tpl"]})
    md("adventures/the-drowned-trade.md",
       {"id": ids["tpl"], "title": "The Drowned Trade", "summary": "The low water's dead are sold.",
        "status": status, "start": start, "started_at": started_at, "agendas": [ids["agenda"]],
        "cast": [ids["char"]], "places": [ids["loc"]], "plan": [ids["lore"]]},
       "# The Drowned Trade\n\nPrepared per SCENARIO.md.")
    return ids


def beat(c, bid):
    return next(b for b in call("list-beats", campaign=c)["beats"] if b["id"] == bid)


def test_package_round_trip(throwaway_database, tmp_path):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    ids = write_package(tmp_path / "pkg", {"needs": {"any": [{"contact": "LOC"}]}})
    c = call("import-campaign", path=str(tmp_path / "pkg"))["id"]
    assert call("get-agenda", campaign=c, id=ids["agenda"])["agenda"]["status"] == "dormant"
    b1 = beat(c, ids["b1"])
    assert b1["offset"] == "+1/night" and b1["when"] is None and b1["time_index"] is None
    out = tmp_path / "out"
    call("export-campaign", campaign=c, output=str(out))
    meta, body = campaign_io._parse_md(next((out / "adventures").glob("*.md")))
    assert meta["start"] == {"needs": {"any": [{"contact": ids["loc"]}]}}
    assert meta["status"] == "waiting" and meta["plan"] == [ids["lore"]]
    assert meta["cast"] == [ids["char"]] and meta["places"] == [ids["loc"]]
    assert "Prepared per SCENARIO.md" in body
    bmeta, _ = campaign_io._parse_md(next(p for p in (out / "beats").glob("*.md")
                                          if "boats" in p.name))
    assert bmeta["template"] == ids["tpl"] and bmeta["when"] == "+1/night"
    ameta, _ = campaign_io._parse_md(next((out / "agendas").glob("*.md")))
    assert ameta["template"] == ids["tpl"]
    assert "Adventure templates" in (out / "README.md").read_text()


def test_import_refuses_unresolved_start(throwaway_database, tmp_path):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    write_package(tmp_path / "pkg", {"needs": [{"contact": "myth-loc-nowhere"}]})
    err = call("import-campaign", path=str(tmp_path / "pkg"), ok=False)
    assert "myth-loc-nowhere" in err["error"]
    write_package(tmp_path / "pkg2", {"needs": [{"smell": "x"}]})
    assert "smell" in call("import-campaign", path=str(tmp_path / "pkg2"), ok=False)["error"]


def test_round_trip_of_a_running_template(throwaway_database, tmp_path):
    """An export taken after the start keeps both the real time and the offset."""
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    ids = write_package(tmp_path / "pkg", {"at": "d2/day"}, status="running",
                        started_at="d2/day", beat_when="d3/night")
    # A running export carries `offset` beside the absolute `when`.
    p = tmp_path / "pkg" / "beats" / "boats.md"
    meta, body = campaign_io._parse_md(p)
    p.write_text(campaign_io._emit_frontmatter({**meta, "offset": "+1/night"}) + "\n\n" + body)
    c = call("import-campaign", path=str(tmp_path / "pkg"))["id"]
    assert call("get-agenda", campaign=c, id=ids["agenda"])["agenda"]["status"] == "active"
    b1 = beat(c, ids["b1"])
    assert b1["when"] == "d3/night" and b1["offset"] == "+1/night"
    out = tmp_path / "out"
    call("export-campaign", campaign=c, output=str(out))
    meta, _ = campaign_io._parse_md(next((out / "adventures").glob("*.md")))
    assert meta["status"] == "running" and meta["started_at"] == "d2/day"
