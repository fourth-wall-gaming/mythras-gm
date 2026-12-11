"""The index and hybrid search.

The fast tests use the stub embedder (MYTHRAS_EMBEDDER=stub): it is a bag of
words, so it proves the plumbing -- manifest, scoping, staleness, the lock --
without a 200 MB model download. The golden searches need the real models and
run only with MYTHRAS_SLOW_TESTS=1; they are the ones that say whether a GM
asking in plain words finds the rule.
"""
import json
import os

import pytest

import rules_index as ri

slow = pytest.mark.skipif(not os.getenv("MYTHRAS_SLOW_TESTS"),
                          reason="set MYTHRAS_SLOW_TESTS=1 to run the real-model searches")


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "rules-home"
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(h))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    return h


def owned(home, rid, pages, skeleton=None):
    """A tiny owned ruleset with one extracted book."""
    src = home / "sources" / f"{rid}-book"
    src.mkdir(parents=True)
    for n, text in pages.items():
        (src / f"page-{n:04d}.md").write_text(text)
    (home / "rulesets").mkdir(parents=True, exist_ok=True)
    y = f"id: {rid}\ntitle: {rid}\nlicence: owned\n"
    if skeleton:
        y += f"skeleton: {skeleton}\n"
    y += f"books:\n  - id: {rid}-book\n    title: Book\n    source: {src}\n"
    (home / "rulesets" / f"{rid}.yaml").write_text(y)


def test_build_writes_a_manifest(home):
    m = ri.build_index("cfi")
    disk = json.load(open(home / "index" / "cfi" / "manifest.json"))
    assert disk["chunks"] == m["chunks"] > 500
    assert disk["chunker_version"] == ri.CHUNKER_VERSION
    assert disk["dense_model"] == "stub" and [b["id"] for b in disk["books"]] == ["cfi-srd"]


def test_keyword_search_finds_turn_undead(home):
    hits = ri.search("turning undead", "cfi", limit=5)
    assert hits and any("Turn" in h["citation"] for h in hits)
    h = hits[0]
    assert set(h) >= {"id", "citation", "score", "snippet"}
    assert len(h["snippet"]) <= ri.SNIPPET_CHARS + 1
    assert h["citation"].startswith("Classic Fantasy Imperative SRD")


def test_search_is_scoped_to_one_ruleset(home):
    owned(home, "toy", {1: "# Toy Rules\n\n## Turning Undead\n\nToy clerics turn undead by shouting.\n"})
    ri.build_index("toy")
    toy = ri.search("turning undead", "toy", limit=10)
    assert toy and all(h["id"].startswith("toy-book/") for h in toy)
    cfi = ri.search("turning undead", "cfi", limit=10)
    assert all(h["id"].startswith(("cfi-srd/", "skeleton/cfi/")) for h in cfi)


def test_a_shipped_index_builds_itself_on_first_search(home):
    assert not (home / "index" / "mythras-imperative").exists()
    assert ri.search("initiative", "mythras-imperative")
    assert (home / "index" / "mythras-imperative" / "manifest.json").exists()


def test_a_stale_index_is_rebuilt_not_searched(home):
    ri.build_index("cfi")
    mpath = home / "index" / "cfi" / "manifest.json"
    m = json.load(open(mpath))
    m["chunker_version"] = -1
    mpath.write_text(json.dumps(m))
    ri.search("fireball", "cfi")
    assert json.load(open(mpath))["chunker_version"] == ri.CHUNKER_VERSION


def test_an_unbuilt_owned_ruleset_says_how_to_build_it(home):
    owned(home, "toy", {1: "# Toy\n\n## A\n\ntext\n"})
    with pytest.raises(ri.IndexMissing) as e:
        ri.search("anything", "toy")
    assert "build-index --ruleset toy" in str(e.value)


def test_owned_chunks_carry_their_page(home):
    owned(home, "toy", {
        1: "# Toy Rules\n\n## Intro\n\nHello.\n",
        2: "more intro\n\n## Druids\n\nDruids commune with oaks.\n",
        3: "## Rangers\n\nRangers track.\n"})
    ri.build_index("toy")
    hits = ri.search("druids oaks", "toy", limit=1)
    assert hits[0]["page"] == 2 and "p. 2" in hits[0]["citation"]
    assert ri.get_passage(hits[0]["id"], "toy")["page"] == 2


def test_get_passage_returns_the_whole_section(home):
    hits = ri.search("know alignment", "cfi", limit=10)
    ka = [h for h in hits if "Know Alignment" in h["citation"]][0]
    p = ri.get_passage(ka["id"], "cfi")
    assert "Very Strong" in p["text"] and p["citation"] == ka["citation"]


def test_get_passage_on_a_missing_id_is_an_error(home):
    with pytest.raises(ri.RulesetError):
        ri.get_passage("cfi-srd/nope/never", "cfi")


def test_a_held_index_reports_the_lock(home, monkeypatch):
    ri.build_index("cfi")
    held = ri._open_client(str(home / "index" / "cfi"))
    try:
        monkeypatch.setattr(ri, "LOCK_WAIT_SECONDS", 0.3)
        with pytest.raises(ri.IndexLocked):
            ri._hybrid_search("fireball", "cfi")
    finally:
        held.close()


# --- the keyword fallback ----------------------------------------------------

def test_a_held_index_falls_back_to_keyword(home, monkeypatch):
    ri.build_index("cfi")
    held = ri._open_client(str(home / "index" / "cfi"))
    try:
        monkeypatch.setattr(ri, "LOCK_WAIT_SECONDS", 0.3)
        hits, mode, why = ri.search_with_mode("fireball", "cfi")
    finally:
        held.close()
    assert mode == "keyword" and "IndexLocked" in why
    assert any("Fireball" in h["citation"] for h in hits)


def test_no_model_falls_back_to_keyword(home, monkeypatch):
    """Offline on the first run: the model download fails inside the embedder."""
    def offline():
        raise OSError("Could not connect to huggingface.co")
    monkeypatch.setattr(ri, "get_embedder", offline)
    hits, mode, why = ri.search_with_mode("turn undead", "cfi")
    assert mode == "keyword" and "huggingface" in why
    assert any("Turn" in h["citation"] for h in hits)
    assert not (home / "index" / "cfi").exists()


def test_no_qdrant_falls_back_to_keyword(home, monkeypatch):
    import builtins
    real = builtins.__import__

    def no_qdrant(name, *a, **k):
        if name.startswith(("qdrant_client", "fastembed")):
            raise ImportError(f"No module named '{name}'")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_qdrant)
    hits, mode, _ = ri.search_with_mode("initiative", "mythras-imperative")
    assert mode == "keyword" and hits


def test_forced_keyword_needs_no_index(home, monkeypatch):
    monkeypatch.setenv("MYTHRAS_RULES_SEARCH", "keyword")
    hits, mode, _ = ri.search_with_mode("luck points", "cfi")
    assert mode == "keyword" and not (home / "index").exists()
    h = hits[0]
    assert set(h) >= {"id", "citation", "score", "snippet"}
    assert ri.get_passage(h["id"], "cfi")["citation"] == h["citation"]


def test_keyword_search_honours_book_and_ruleset(home, monkeypatch):
    monkeypatch.setenv("MYTHRAS_RULES_SEARCH", "keyword")
    owned(home, "toy", {1: "# Toy Rules\n\n## Turning Undead\n\nToy clerics turn undead by shouting.\n"})
    toy = ri.search("turning undead", "toy", limit=10)
    assert toy and all(h["id"].startswith("toy-book/") for h in toy)
    assert ri.search("turning undead", "cfi", book="no-such-book") == []


def test_errors_that_are_the_gms_still_raise(home, monkeypatch):
    def offline():
        raise OSError("offline")
    monkeypatch.setattr(ri, "get_embedder", offline)
    with pytest.raises(ri.RulesetError):
        ri.search_with_mode("anything", "no-such-ruleset")


def test_building_refuses_a_home_inside_a_git_tree(tmp_path, monkeypatch):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(tmp_path / "repo" / "rules"))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    with pytest.raises(ri.RulesHomeError):
        ri.build_index("cfi")


# --- golden searches ----------------------------------------------------------

GOLDEN_CFI = [
    ("can I add dex to sling damage", "Weapon Precision"),
    ("cleric rank 1 abilities", "Rank 1"),
    ("turn undead", "Turn"),
    ("how much does a longsword cost", "Weapon"),
    ("know alignment strength", "Know Alignment"),
    ("fireball damage", "Fireball"),
    ("luck points", "Luck"),
    ("hit locations table", "Hit Location"),
    ("special effects bleed", "Bleed"),
    ("dwarf racial abilities", "Dwar"),
]


@slow
@pytest.mark.parametrize("query,expect", GOLDEN_CFI)
def test_golden_cfi(query, expect, tmp_path_factory, monkeypatch):
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(tmp_path_factory.getbasetemp() / "golden-home"))
    monkeypatch.delenv("MYTHRAS_EMBEDDER", raising=False)
    hits = ri.search(query, "cfi", limit=5)
    blob = " ".join(h["citation"] + " " + ri.get_passage(h["id"], "cfi")["text"][:4000] for h in hits)
    assert expect.lower() in blob.lower(), [h["citation"] for h in hits]


GOLDEN_MI = [
    ("how does initiative work", "Initiative"),
    ("luck points", "Luck"),
    ("special effects bleed", "Bleed"),
    ("hit locations table", "Hit Location"),
    ("action points per round", "Action Points"),
    ("fatigue levels", "Fatigue"),
    ("falling damage", "Falling"),
    ("parry with a shield", "Parry"),
]


@pytest.mark.parametrize("query,expect", GOLDEN_CFI)
def test_golden_cfi_keyword(query, expect, monkeypatch):
    """The fallback must still find the rule for the plain-words questions the
    hybrid goldens ask -- no model, no index, every run."""
    monkeypatch.setenv("MYTHRAS_RULES_SEARCH", "keyword")
    hits = ri.search(query, "cfi", limit=5)
    blob = " ".join(h["citation"] + " " + ri.get_passage(h["id"], "cfi")["text"][:4000] for h in hits)
    assert expect.lower() in blob.lower(), [h["citation"] for h in hits]


@pytest.mark.parametrize("query,expect", GOLDEN_MI)
def test_golden_mythras_imperative_keyword(query, expect, monkeypatch):
    monkeypatch.setenv("MYTHRAS_RULES_SEARCH", "keyword")
    hits = ri.search(query, "mythras-imperative", limit=5)
    blob = " ".join(h["citation"] + " " + ri.get_passage(h["id"], "mythras-imperative")["text"][:4000]
                    for h in hits)
    assert expect.lower() in blob.lower(), [h["citation"] for h in hits]
