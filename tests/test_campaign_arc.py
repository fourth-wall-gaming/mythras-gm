"""The story plan travels with the package: `arc:` in campaign.yaml names the
act outline, the importer loads it, and the exporter carries it back out."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "mythras-gm"))
import mythras_engine as eng  # noqa: E402
from test_storylines import call  # noqa: E402
from test_templates import write_package  # noqa: E402

STORY = """# The plan

# ACT I — `d2` · THE BOATS

**For:** the low water notices who is missing.

# ACT II — `d3 to d4` · THE STAIRS

**For:** the seller is found.
"""


def with_arc(root, arc="setting/the-story.md", write_story=True):
    if write_story:
        (root / "setting").mkdir(parents=True, exist_ok=True)
        (root / "setting" / "the-story.md").write_text(STORY)
    with open(root / "campaign.yaml", "a") as f:
        f.write(f'arc: "{arc}"\n')


def test_import_loads_the_arc_named_in_the_manifest(throwaway_database, tmp_path):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    write_package(tmp_path / "pkg", {"at": "d2/day"})
    with_arc(tmp_path / "pkg")
    c = call("import-campaign", path=str(tmp_path / "pkg"))["id"]
    arc = call("forecast", campaign=c)["arc"]
    assert [a["act"] for a in arc["acts"]] == ["I", "II"]
    assert arc["acts"][1]["index_from"] == eng.parse_time_key("d3/dawn")
    assert arc["acts"][1]["index_to"] == eng.parse_time_key("d4/night")
    assert "guidance" not in arc


def test_export_carries_the_arc_and_reimport_keeps_it(throwaway_database, tmp_path):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    write_package(tmp_path / "pkg", {"at": "d2/day"})
    with_arc(tmp_path / "pkg")
    c = call("import-campaign", path=str(tmp_path / "pkg"))["id"]
    out = tmp_path / "out"
    call("export-campaign", campaign=c, output=str(out))
    assert "arc_acts:" in (out / "campaign.yaml").read_text()
    c2 = call("import-campaign", path=str(out), new_ids=True)["id"]
    assert call("forecast", campaign=c2)["arc"]["acts"] == call("forecast", campaign=c)["arc"]["acts"]


def test_import_refuses_a_missing_arc_before_writing(throwaway_database, tmp_path):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    ids = write_package(tmp_path / "pkg", {"at": "d2/day"})
    with_arc(tmp_path / "pkg", arc="setting/nowhere.md", write_story=False)
    err = call("import-campaign", path=str(tmp_path / "pkg"), ok=False)["error"]
    assert "setting/nowhere.md" in err
    assert ids["camp"] not in [x["id"] for x in call("list-campaigns").get("campaigns", [])]


def test_a_package_without_an_arc_still_imports(throwaway_database, tmp_path):
    if throwaway_database is None:
        pytest.skip("TypeDB required")
    write_package(tmp_path / "pkg", {"at": "d2/day"})
    c = call("import-campaign", path=str(tmp_path / "pkg"))["id"]
    assert "NO ARC LOADED" in call("forecast", campaign=c)["arc"]["guidance"]
