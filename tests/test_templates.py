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


# ---------------------------------------------------------------------------
# The database: starting, ticking and spending
# ---------------------------------------------------------------------------

def imported(tmp_path, start, **kw):
    ids = write_package(tmp_path / "pkg", start, **kw)
    return call("import-campaign", path=str(tmp_path / "pkg"))["id"], ids


def due_ids(t):
    return [b["id"] for b in t["due_beats"]]


@pytest.fixture
def db(throwaway_database):
    if throwaway_database is None:
        pytest.skip("TypeDB required")


def test_pinned_start_fires_offscreen(db, tmp_path):
    c, ids = imported(tmp_path, {"at": "d2/day"})
    assert call("tick", campaign=c, to="d1/night")["started_templates"] == []
    t = call("tick", campaign=c, to="d2/day")
    assert [s["id"] for s in t["started_templates"]] == [ids["tpl"]]
    assert beat(c, ids["b1"])["when"] == "d3/night"
    assert call("get-agenda", campaign=c, id=ids["agenda"])["agenda"]["status"] == "active"
    t = call("tick", campaign=c, to="d3/night")
    assert ids["b1"] in due_ids(t) and ids["b1"] in t["offscreen"]


def test_waiting_never_fires(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": [{"contact": "LOC"}]})
    t = call("tick", campaign=c, to="d40/day")
    assert t["started_templates"] == [] and ids["b1"] not in due_ids(t)
    assert beat(c, ids["b1"])["status"] == "pending"
    assert call("get-agenda", campaign=c, id=ids["agenda"])["agenda"]["status"] == "dormant"


def test_contact_start_and_clamp(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": {"any": [{"contact": "LOC"}]}}, beat_when="+0/dawn")
    call("tick", campaign=c, to="d5/dusk")
    call("move-character", id=ids["pc"], location=ids["loc"])
    t = call("tick", campaign=c, to="d5/dusk")
    assert [s["id"] for s in t["started_templates"]] == [ids["tpl"]]
    assert t["started_templates"][0]["clamped"] == [ids["b1"]]
    assert ids["b1"] in t["onscreen"]           # never backdated: it fires now, and they are there


def test_start_refuses_twice(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": [{"contact": "LOC"}]})
    s = call("start-template", campaign=c, id=ids["tpl"], at="d2/day")
    assert s["started_at"] == "d2/day" and s["woken_agendas"] == [ids["agenda"]]
    call("start-template", campaign=c, id=ids["tpl"], ok=False)
    call("tick", campaign=c, to="d3/day")
    assert beat(c, ids["b1"])["when"] == "d3/night"   # a second tick does not restart it


def test_clock_beat_works_after_start(db, tmp_path):
    c, ids = imported(tmp_path, {"at": "d0/day"})
    call("tick", campaign=c, to="d0/day")
    call("advance-agenda", id=ids["agenda"], by=2)
    assert ids["b2"] in due_ids(call("tick", campaign=c, to="d0/dusk"))


def test_spent_when_agendas_final(db, tmp_path):
    c, ids = imported(tmp_path, {"at": "d0/day"})
    call("tick", campaign=c, to="d0/day")
    call("set-agenda-status", id=ids["agenda"], status="thwarted")
    t = call("tick", campaign=c, to="d0/dusk")
    assert [s["id"] for s in t["spent_templates"]] == [ids["tpl"]]
    assert call("tick", campaign=c, to="d0/night")["spent_templates"] == []   # once


def test_unreachable_reported(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": [{"contact": "CHAR"}]})
    call("update-character", id=ids["char"], status="dead")
    t = call("tick", campaign=c, to="d1/day")
    assert t["unreachable_templates"][0]["cannot_happen"] == [ids["char"]]
    assert t["started_templates"] == []


def test_no_templates_is_quiet(db):
    c = call("create-campaign", name="No templates")["id"]
    t = call("tick", campaign=c, to="d1/day")
    assert t["started_templates"] == [] and t["unreachable_templates"] == []


# ---------------------------------------------------------------------------
# Reading templates, and finding the ones near a player
# ---------------------------------------------------------------------------

def test_list_and_get_templates(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": [{"contact": "LOC"}]})
    rows = call("list-templates", campaign=c, status="waiting")["templates"]
    assert [r["id"] for r in rows] == [ids["tpl"]] and rows[0]["start"] == {"needs": [{"contact": ids["loc"]}]}
    assert call("list-templates", campaign=c, status="running")["templates"] == []
    assert call("list-templates", campaign=c, near=ids["pc"])["templates"] == []
    call("move-character", id=ids["pc"], location=ids["loc"])
    assert [r["id"] for r in call("list-templates", campaign=c, near=ids["pc"])["templates"]] == [ids["tpl"]]
    t = call("get-template", campaign=c, id=ids["tpl"])
    assert t["status"] == "waiting" and t["agendas"][0]["id"] == ids["agenda"]
    assert {b["id"] for b in t["beats"]} == {ids["b1"], ids["b2"]}
    assert t["cast"][0]["name"] == "Hesk Marrow" and "SCENARIO.md" in t["preparation"]
    call("get-template", campaign=c, id="myth-template-nothing", ok=False)


def test_forecast_and_context_carry_nearby_templates(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": [{"contact": "LOC"}]})
    assert call("forecast", campaign=c)["templates"] == []
    call("move-character", id=ids["pc"], location=ids["loc"])
    near = call("forecast", campaign=c)["templates"]
    assert [t["id"] for t in near] == [ids["tpl"]] and near[0]["status"] == "waiting"
    ctx = call("get-context", campaign=c, compact=True)
    assert [t["id"] for t in ctx["templates"]] == [ids["tpl"]]


# ---------------------------------------------------------------------------
# Final review: findings reproduced before they were fixed
# ---------------------------------------------------------------------------

def test_pinned_template_keeps_its_date_after_a_jump(db, tmp_path):
    """Jumping past the pin starts it AT the pin: the timetable must not slide."""
    c, ids = imported(tmp_path, {"at": "d2/day"})
    t = call("tick", campaign=c, to="d10/day")
    assert t["started_templates"][0]["when"] == "d2/day"
    assert beat(c, ids["b1"])["when"] == "d3/night" and ids["b1"] in due_ids(t)


def test_gated_agenda_stays_asleep_while_its_template_waits(db, tmp_path):
    c_pkg = tmp_path / "pkg"
    ids = write_package(c_pkg, {"needs": [{"contact": "LOC"}]})
    fid = ids["agenda"].replace("agenda", "fact")
    (c_pkg / "facts").mkdir()
    (c_pkg / "facts" / "f.md").write_text(campaign_io._emit_frontmatter(
        {"id": fid, "title": "The trade is possible", "status": "established"}) + "\n")
    (c_pkg / "knowledge.json").write_text(json.dumps(
        {"knows": [{"knower": ids["char"], "fact": fid}],
         "agenda_requires": [{"agenda": ids["agenda"], "fact": fid}]}))
    c = call("import-campaign", path=str(c_pkg))["id"]
    call("tick", campaign=c, to="d1/day")
    assert call("get-agenda", campaign=c, id=ids["agenda"])["agenda"]["status"] == "dormant"


def test_a_storyline_behind_the_others_does_not_start_shared_templates(db, tmp_path):
    c, ids = imported(tmp_path, {"needs": [{"contact": "LOC"}]})
    stats = '{"STR": 11, "CON": 12, "SIZ": 11, "DEX": 12, "INT": 14, "POW": 15, "CHA": 12}'
    lead = call("create-character", campaign=c, name="Leader", type="pc", species="humanoid",
                stats=stats)["id"]
    call("tick", campaign=c, to="d10/day")
    call("create-storyline", campaign=c, name="Ahead", pcs=lead, at="d10/day", scene="a", session=1)
    call("create-storyline", campaign=c, name="Behind", pcs=ids["pc"], at="d3/day", scene="b", session=1)
    call("move-character", campaign=c, pc=ids["pc"], id=ids["pc"], location=ids["loc"])
    t = call("tick", campaign=c, pc=ids["pc"], to="d3/dusk")
    assert t["started_templates"] == []
    assert call("list-templates", campaign=c, status="waiting")["templates"]


def test_absolute_beat_in_a_triggered_template_is_refused(db, tmp_path):
    write_package(tmp_path / "pkg", {"needs": [{"contact": "LOC"}]}, beat_when="d3/night")
    err = call("import-campaign", path=str(tmp_path / "pkg"), ok=False)["error"]
    assert "relative" in err
