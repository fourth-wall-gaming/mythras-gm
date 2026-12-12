"""Rulesets, the rules home, and the chunker.

The chunker is the whole of what the index knows about a book: if a table is
split or a heading lands under the wrong parent here, every search over it is
wrong in the same way. The Know Alignment strength table is pinned because the
old generated spell entry lost it, and the Cleric's Rank 1 list because nobody
could find Weapon Precision at the table.
"""
import os
import subprocess

import pytest

import rules_index as ri


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "rules-home"
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(h))
    return h


def by_suffix(chunks, suffix):
    hits = [c for c in chunks if c["id"].endswith(suffix)]
    assert hits, f"no chunk ending {suffix}"
    return hits[0]


# --- rulesets --------------------------------------------------------------

def test_shipped_rulesets_are_listed(home):
    ids = {r["id"] for r in ri.list_rulesets()}
    assert {"mythras-imperative", "cfi"} <= ids


def test_legacy_system_values_map_to_rulesets(home):
    assert ri.canonical_ruleset("classic-fantasy") == "cfi"
    assert ri.canonical_ruleset("mythras") == "mythras-imperative"
    assert ri.canonical_ruleset(None) == "mythras-imperative"
    assert ri.canonical_ruleset("CFI ") == "cfi"


def test_an_owned_mythras_ruleset_is_not_remapped(home):
    (home / "rulesets").mkdir(parents=True)
    (home / "rulesets" / "mythras.yaml").write_text(
        "id: mythras\ntitle: Mythras\nlicence: owned\nskeleton: mythras-imperative\nbooks: []\n")
    assert ri.canonical_ruleset("mythras") == "mythras"


def test_owned_definition_wins_over_shipped(home):
    (home / "rulesets").mkdir(parents=True)
    (home / "rulesets" / "cfi.yaml").write_text(
        "id: cfi\ntitle: Mine\nlicence: owned\nbooks: []\n")
    assert ri.load_ruleset("cfi")["title"] == "Mine"


def test_unknown_ruleset_is_an_error(home):
    with pytest.raises(ri.RulesetError):
        ri.load_ruleset("no-such-thing")


# --- the rules home ---------------------------------------------------------

def test_rules_home_defaults_under_claude(monkeypatch):
    monkeypatch.delenv("MYTHRAS_RULES_HOME", raising=False)
    assert ri.rules_home() == os.path.expanduser("~/.claude/mythras-gm/rules")


def test_guard_refuses_the_plugin_tree():
    with pytest.raises(ri.RulesHomeError):
        ri.guard_target(os.path.join(ri.PROJECT_ROOT, "anything"))


def test_guard_refuses_a_git_work_tree(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    with pytest.raises(ri.RulesHomeError):
        ri.guard_target(str(tmp_path / "repo" / "deep" / "index"))


def test_guard_accepts_a_plain_directory(tmp_path):
    ri.guard_target(str(tmp_path / "plain" / "index"))


# --- the chunker ------------------------------------------------------------

def test_heading_stack_handles_skipped_levels():
    md = ("# Chapter 3: Classes\n\nIntro.\n\n#### Class Rank Structure\n\nRanks.\n\n"
          "## Cleric\n\nPriests.\n\n#### Ranked Abilities\n\n##### Rank 1:\n\n- one\n")
    chunks = ri.chunk_markdown(md, "b", "0003-classes", "Chapter 3: Classes", "r", "orc")
    paths = {c["id"]: c["section_path"] for c in chunks}
    assert paths["b/0003-classes/class-rank-structure"] == ["Chapter 3: Classes", "Class Rank Structure"]
    assert paths["b/0003-classes/cleric/ranked-abilities/rank-1"] == [
        "Chapter 3: Classes", "Cleric", "Ranked Abilities", "Rank 1:"]
    # Rank Structure did not stay on the stack once Cleric opened.
    assert "b/0003-classes/class-rank-structure/cleric" not in paths


def test_a_table_is_never_split():
    rows = "\n".join(f"| {i} | {'x' * 80} |" for i in range(80))
    md = f"# C\n\n## T\n\n| a | b |\n| - | - |\n{rows}\n\nAfter.\n"
    chunks = ri.chunk_markdown(md, "b", "c", "C", "r", "orc")
    holders = [c for c in chunks if "| 79 |" in c["text"] or "| 0 |" in c["text"]]
    assert len(holders) == 1 and "| 0 |" in holders[0]["text"] and "| 79 |" in holders[0]["text"]


def test_long_prose_splits_at_paragraphs_into_numbered_parts():
    paras = "\n\n".join("word " * 120 for _ in range(12))
    chunks = ri.chunk_markdown(f"# C\n\n## Long\n\n{paras}\n", "b", "c", "C", "r", "orc")
    parts = [c["id"] for c in chunks if c["id"].startswith("b/c/long")]
    assert parts[0] == "b/c/long" and "b/c/long#2" in parts
    assert all(len(c["text"]) <= ri.MAX_CHUNK_CHARS + 800 for c in chunks)


def test_links_are_reduced_to_their_text():
    chunks = ri.chunk_markdown("# C\n\n## S\n\nSee [Fireball](0010_Spells.md?id=fireball).\n",
                               "b", "c", "C", "r", "orc")
    assert "See Fireball." in chunks[-1]["text"]


def test_cfi_chunks_cover_the_whole_srd(home):
    chunks = ri.chunk_ruleset(ri.load_ruleset("cfi"))
    chapters = {c["chapter"] for c in chunks}
    assert len(chapters) == 12      # ten chapters and two appendices
    assert not any("sidebar" in c["id"].lower() or "changelog" in c["id"].lower() for c in chunks)
    ids = [c["id"] for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(c["ruleset"] == "cfi" and c["licence"] == "orc" and c["kind"] == "source" for c in chunks)


def test_know_alignment_keeps_its_strength_table(home):
    chunks = ri.chunk_ruleset(ri.load_ruleset("cfi"))
    ka = [c for c in chunks if c["section_path"][-1].startswith("Know Alignment")]
    assert ka and "Very Strong" in ka[0]["text"] and "01-29%" in ka[0]["text"]


def test_cleric_rank_1_lists_weapon_precision(home):
    chunks = ri.chunk_ruleset(ri.load_ruleset("cfi"))
    hit = [c for c in chunks if c["section_path"][-2:] == ["Ranked Abilities", "Rank 1:"]
           or (c["section_path"][1:2] == ["Cleric"] and c["section_path"][-1] == "Rank 1:")]
    assert any("Weapon Precision" in c["text"] for c in hit)


def test_mythras_imperative_chunks(home):
    chunks = ri.chunk_ruleset(ri.load_ruleset("mythras-imperative"))
    assert len({c["chapter"] for c in chunks}) == 7
    assert any(c["section_path"][-1] == "Initiative" for c in chunks)
