"""ingest-book: an owner's PDF into their own rules home, never anywhere else.

The suite never reads an owned book. It builds a three-page PDF with real font
sizes and bookmarks, which is what the heading detection actually works from.
"""
import json
import subprocess

import pytest

pytest.importorskip("pypdf")

import pdf_ingest as pi  # noqa: E402
import rules_index as ri  # noqa: E402
from pdf_fixture import make_pdf  # noqa: E402
from test_storylines import call  # noqa: E402

PAGES = [
    [(24, "Toy Rules"), (11, "An introduction paragraph about toys."),
     (16, "Druids"), (11, "Druids commune with oaks and speak to beasts."), (9, "1")],
    [(11, "Druid text continues here on page two."), (16, "Rangers"),
     (11, "Rangers track beasts across the wild."), (9, "2")],
    [(16, "Equipment"), (11, "Swords cost money."), (9, "3")],
]


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "rules-home"
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(h))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    return h


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "toy.pdf"
    make_pdf(str(p), PAGES, outline=[("Druids", 1), ("Rangers", 2), ("Equipment", 3)])
    return str(p)


def test_pages_keep_their_numbers_and_headings(pdf):
    pages = pi.pages_to_markdown(pi.extract_pdf(pdf))
    assert [n for n, _ in pages] == [1, 2, 3]
    assert "# Toy Rules" in pages[0][1]
    assert "## Druids" in pages[0][1] and "## Rangers" in pages[1][1]
    assert "## Equipment" in pages[2][1]


def test_page_numbers_in_the_footer_are_dropped(pdf):
    pages = pi.pages_to_markdown(pi.extract_pdf(pdf))
    assert not any(line.strip() == "2" for line in pages[1][1].splitlines())


def test_layout_artefacts_of_a_real_rulebook(tmp_path):
    """What the Classic Fantasy PDF actually does: a chapter running head at
    the top of every page, a drop-cap initial, and headings set on two lines."""
    p = tmp_path / "book.pdf"
    body = (11, "Body text that is long enough to set the body type size here.")
    make_pdf(str(p), [
        [(12, "3: CLASSES"), (60, "3: Classes"), (40, "C"), (11, "lerics serve the gods."), body],
        [(12, "3: CLASSES"), (24, "Step 2: Characteristics"), (24, "and Attributes"), body, body],
        [(12, "3: CLASSES"), (16, "Druid"), body, body],
        [(12, "3: CLASSES"), (16, "Rogue"), body, body],
    ])
    pages = dict(pi.pages_to_markdown(pi.extract_pdf(str(p))))
    assert "# 3: Classes" in pages[1] and pages[1].count("3: CLASSES") == 0
    assert "Clerics serve the gods." in pages[1]
    assert "## Step 2: Characteristics and Attributes" in pages[2]
    assert not any(l.startswith("#") and l.endswith(" C") for l in pages[1].splitlines())


def test_check_writes_nothing(home, pdf):
    r = pi.ingest_book(pdf, "toy-book", "Toy Rules", "toy", skeleton="cfi", check=True)
    assert r["pages"] == 3 and r["chunks"] >= 3
    assert ["Toy Rules", "Druids"] in [h["path"] for h in r["sections"]]
    assert not (home / "index").exists() and not (home / "sources").exists()


def test_ingest_builds_a_searchable_owned_ruleset(home, pdf):
    r = pi.ingest_book(pdf, "toy-book", "Toy Rules", "toy", skeleton="cfi")
    rs = ri.load_ruleset("toy")
    assert rs["origin"] == "owned" and rs["skeleton"] == "cfi"
    assert [b["id"] for b in rs["books"]] == ["toy-book"]
    assert (home / "sources" / "toy-book" / "page-0002.md").exists()
    hits = ri.search("druids oaks", "toy", limit=3)
    druid = [h for h in hits if h["citation"].endswith("Druids (p. 1)")]
    assert druid, [h["citation"] for h in hits]
    assert r["index"]["chunks"] >= 3


def test_a_second_book_joins_the_ruleset(home, pdf, tmp_path):
    pi.ingest_book(pdf, "toy-book", "Toy Rules", "toy", skeleton="cfi")
    p2 = tmp_path / "two.pdf"
    make_pdf(str(p2), [[(24, "Second Book"), (16, "Paladins"), (11, "Paladins smite.")]])
    pi.ingest_book(str(p2), "second", "Second Book", "toy")
    assert [b["id"] for b in ri.load_ruleset("toy")["books"]] == ["toy-book", "second"]
    assert ri.search("paladins smite", "toy", limit=1)[0]["id"].startswith("second/")


def test_a_new_ruleset_needs_a_skeleton(home, pdf):
    with pytest.raises(ri.RulesetError):
        pi.ingest_book(pdf, "toy-book", "Toy Rules", "toy")


def test_refuses_a_rules_home_inside_a_git_tree(tmp_path, monkeypatch, pdf):
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    monkeypatch.setenv("MYTHRAS_RULES_HOME", str(tmp_path / "repo" / "rules"))
    monkeypatch.setenv("MYTHRAS_EMBEDDER", "stub")
    with pytest.raises(ri.RulesHomeError):
        pi.ingest_book(pdf, "toy-book", "Toy Rules", "toy", skeleton="cfi")
    assert not (tmp_path / "repo" / "rules").exists()


def test_borrowed_skeleton_searches_the_owned_book(home, pdf):
    pi.ingest_book(pdf, "toy-book", "Toy Rules", "toy", skeleton="cfi")
    sk = ri.resolve_skeleton("toy")
    assert sk["borrowed"] and all("search" in m for e in sk["entries"] for m in e["more"])


def test_ingest_book_command(home, pdf):
    r = call("ingest-book", pdf=pdf, book_id="toy-book", title="Toy Rules",
             ruleset="toy", skeleton="cfi", check=True)
    assert r["check"] is True and r["pages"] == 3
    r = call("ingest-book", pdf=pdf, book_id="toy-book", title="Toy Rules",
             ruleset="toy", skeleton="cfi")
    assert r["ruleset"] == "toy" and r["index"]["chunks"] >= 3
    assert json.loads((home / "sources" / "toy-book" / "manifest.json").read_text())["pages"] == 3



def test_words_set_apart_by_kerning_keep_their_spaces():
    """Destined's body fonts are custom-encoded and set word gaps by kerning:
    the per-span visitor that reads type sizes glued "serves as a guideline"
    into one word, and keyword search found none of them. pypdf's own
    extract_text spaces the same line, so each visited line takes its spacing
    from there when the letters agree, and keeps its own when they do not."""
    lines = [(18, "Power Level"), (10, "Thecampaignservesasaguideline."),
             (10, "Text pypdf never printed.")]
    plain = "Power Level\nThe campaign serves as a guideline.\nSomething else entirely."
    assert pi._respace(lines, plain) == [
        (18, "Power Level"), (10, "The campaign serves as a guideline."),
        (10, "Text pypdf never printed.")]


def test_respacing_survives_lines_broken_in_different_places():
    """Sidebars: pdfplumber and the visitor break the same column differently,
    so a visited line is matched inside the page's letters, not line by line."""
    lines = [(10, "andthealarmmeant"), (10, "tonightwouldbeno"), (10, "quiet.")]
    plain = "and the alarm\nmeant tonight would\nbe no quiet."
    assert [t for _, t in pi._respace(lines, plain)] == [
        "and the alarm meant", "tonight would be no", "quiet."]
