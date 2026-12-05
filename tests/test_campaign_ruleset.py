"""A campaign names its ruleset, and a character can have a sheet per ruleset.

Gardwen is a cleric in Classic Fantasy Imperative and a druid in full Classic
Fantasy: the same person, two sheets. `gardwen.cf.json` sits beside
`gardwen.json`, and import picks the one that matches the campaign.
"""
import json

import pytest

import campaign_io
from test_storylines import call
from test_templates import write_package


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    h = tmp_path / "rules-home"
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(h))
    return h


def owned_cf(home):
    (home / "rulesets").mkdir(parents=True, exist_ok=True)
    (home / "rulesets" / "cf.yaml").write_text("id: cf\nlicence: owned\nskeleton: cfi\nbooks: []\n")


def set_manifest(pkg, **kv):
    lines = [l for l in (pkg / "campaign.yaml").read_text().splitlines()
             if l.split(":")[0] not in kv]
    lines += [f"{k}: {json.dumps(v)}" for k, v in kv.items()]
    (pkg / "campaign.yaml").write_text("\n".join(lines) + "\n")


def add_sheet(pkg, slug, name, cls, suffix=""):
    d = pkg / "characters" / "pcs"
    d.mkdir(parents=True, exist_ok=True)
    rec = {"id": "myth-char-gardwen01", "name": name, "type": "pc",
           "description": cls, "skills": {"Devotion": 87}}
    (d / f"{slug}{suffix}.json").write_text(json.dumps(rec))


# --- reading the tree (no database) ------------------------------------------

def test_variant_sheet_is_chosen_for_its_ruleset(tmp_path, home):
    owned_cf(home)
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cf")
    add_sheet(pkg, "gardwen", "Gardwen", "cleric")
    add_sheet(pkg, "gardwen", "Gardwen", "druid", ".cf")
    chars = [c for c in campaign_io._read_tree(str(pkg))["characters"] if c["name"] == "Gardwen"]
    assert len(chars) == 1 and chars[0]["description"] == "druid"
    assert chars[0]["extras"]["_sheet_ruleset"] == "cf"


def test_default_sheet_when_no_variant_matches(tmp_path, home):
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cfi")
    add_sheet(pkg, "gardwen", "Gardwen", "cleric")
    add_sheet(pkg, "gardwen", "Gardwen", "druid", ".cf")
    chars = [c for c in campaign_io._read_tree(str(pkg))["characters"] if c["name"] == "Gardwen"]
    assert len(chars) == 1 and chars[0]["description"] == "cleric"
    assert "_sheet_ruleset" not in (chars[0].get("extras") or {})


def test_a_variant_without_a_default_is_not_imported_elsewhere(tmp_path, home):
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cfi")
    add_sheet(pkg, "oakfriend", "Oakfriend", "druid", ".cf")
    names = [c["name"] for c in campaign_io._read_tree(str(pkg))["characters"]]
    assert "Oakfriend" not in names


# --- through the database ----------------------------------------------------

def db(throwaway_database):
    if throwaway_database is None:
        pytest.skip("TypeDB required")


def test_ruleset_round_trips(throwaway_database, tmp_path):
    db(throwaway_database)
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cfi")
    c = call("import-campaign", path=str(pkg))["id"]
    assert call("get-campaign", campaign=c)["campaign"]["ruleset"] == "cfi"
    out = tmp_path / "out"
    call("export-campaign", campaign=c, output=str(out))
    assert 'ruleset: "cfi"' in (out / "campaign.yaml").read_text()


def test_missing_ruleset_defaults(throwaway_database, tmp_path):
    db(throwaway_database)
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    c = call("import-campaign", path=str(pkg))["id"]
    assert call("get-campaign", campaign=c)["campaign"]["ruleset"] == "mythras-imperative"


def test_legacy_system_key_maps(throwaway_database, tmp_path):
    db(throwaway_database)
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, system="classic-fantasy")
    c = call("import-campaign", path=str(pkg))["id"]
    assert call("get-campaign", campaign=c)["campaign"]["ruleset"] == "cfi"


def test_unknown_ruleset_imports_with_a_warning(throwaway_database, tmp_path):
    db(throwaway_database)
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cf")
    r = call("import-campaign", path=str(pkg))
    assert "cf" in " ".join(r.get("warnings", []))
    assert call("get-campaign", campaign=r["id"])["campaign"]["ruleset"] == "cf"


def test_variant_sheet_is_written_back_to_its_file(throwaway_database, tmp_path, home):
    db(throwaway_database)
    owned_cf(home)
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cf")
    add_sheet(pkg, "gardwen", "Gardwen", "cleric")
    add_sheet(pkg, "gardwen", "Gardwen", "druid", ".cf")
    c = call("import-campaign", path=str(pkg))["id"]
    out = tmp_path / "out"
    call("export-campaign", campaign=c, output=str(out))
    assert (out / "characters" / "pcs" / "gardwen.cf.json").exists()
    assert not (out / "characters" / "pcs" / "gardwen.json").exists()
    sheet = json.loads((out / "characters" / "pcs" / "gardwen.cf.json").read_text())
    assert sheet["description"] == "druid"


def test_an_export_carries_nothing_from_the_rules_home(throwaway_database, tmp_path, home):
    """Owned text lives in the rules home and nowhere else: an export of a
    campaign on an owned ruleset names the ruleset and carries none of it."""
    db(throwaway_database)
    owned_cf(home)
    src = home / "sources" / "secret-book"
    src.mkdir(parents=True)
    (src / "page-0001.md").write_text("# Owned\n\nOWNED-TEXT-MARKER\n")
    pkg = tmp_path / "pkg"
    write_package(pkg, {"at": "d1/day"})
    set_manifest(pkg, ruleset="cf")
    c = call("import-campaign", path=str(pkg))["id"]
    out = tmp_path / "out"
    call("export-campaign", campaign=c, output=str(out))
    for f in out.rglob("*"):
        if f.is_file():
            text = f.read_text(errors="ignore")
            assert "OWNED-TEXT-MARKER" not in text and str(home) not in text, f


def test_create_and_update_campaign_take_a_ruleset(throwaway_database):
    db(throwaway_database)
    c = call("create-campaign", name="Ruleset test", ruleset="cfi")["id"]
    assert call("get-campaign", campaign=c)["campaign"]["ruleset"] == "cfi"
    call("update-campaign", campaign=c, system="mythras")
    assert call("get-campaign", campaign=c)["campaign"]["ruleset"] == "mythras-imperative"
    r = call("update-campaign", ok=False, campaign=c, ruleset="nope")
    assert "Known rulesets" in r["error"]
