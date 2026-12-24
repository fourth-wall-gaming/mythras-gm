"""Heading levels from a nested outline.

What Destined does: its "Contents" page is set in the biggest display type and
its chapter titles in a smaller one, so type size alone made every chapter a
section of "Contents". A book whose bookmarks nest says how deep each heading
is; type size only places the headings it leaves out.

These work on the extracted form (pages of (size, text) lines plus the outline)
because that is what pages_to_markdown reads; extract_pdf already flattens a
nested outline to (depth, title, page).
"""
import pytest

pytest.importorskip("pypdf")

import pdf_ingest as pi  # noqa: E402
import rules_index as ri  # noqa: E402

_n = iter(range(1000))


def body():
    """A body line, different each time: repeated lines read as running heads."""
    return (10, f"Body text number {next(_n)}, long enough to set the body type size here.")

PAGES = [
    (1, [(40, "Contents"), body()]),
    (2, [(30, "Hero Creation"), body(), (20, "Step 1: Power Level"), body(),
         (14, "A Sidebar Heading"), body()]),
    (3, [(30, "Combat"), body(), (20, "Knockback"), body()]),
    (4, [body(), body()]),
]
OUTLINE = [(0, "Contents", 1), (0, "Hero Creation", 2), (1, "Step 1: Power Level", 2),
           (0, "Combat", 3), (1, "Knockback", 3), (0, "Welcome to the City", 4),
           (1, "Basketball Star, Gymnast, Mountain Climber, Rodeo Rider, Surfer, Tennis "
               "Pro, Wrestler and many more besides", 4)]


def md(outline=OUTLINE):
    return dict(pi.pages_to_markdown({"pages": PAGES, "outline": outline}))


def heads(text):
    return [line for line in text.splitlines() if line.startswith("#")]


def test_bookmarked_headings_take_the_outline_depth():
    pages = md()
    assert heads(pages[1]) == ["# Contents"]
    assert heads(pages[2])[:2] == ["# Hero Creation", "## Step 1: Power Level"]
    assert heads(pages[3]) == ["# Combat", "## Knockback"]


def test_an_unbookmarked_heading_nests_under_the_last_bookmark():
    # Below "## Step 1"; type size may push it deeper still, never shallower.
    level, title = heads(md()[2])[2].split(" ", 1)
    assert title == "A Sidebar Heading" and len(level) >= 3


def test_a_bookmark_with_no_heading_on_its_page_opens_a_chapter():
    assert heads(md()[4]) == ["# Welcome to the City"]


def test_a_bookmark_too_long_to_be_a_heading_is_not_inserted():
    assert "Basketball" not in md()[4]


def test_chapters_are_no_longer_sections_of_contents():
    chunks = ri.chunk_page_texts(sorted(md().items()), "toy", "Toy", "toy", "owned")
    paths = {tuple(c["section_path"]) for c in chunks}
    assert ("Combat", "Knockback") in paths
    assert not any(p[0] == "Contents" and len(p) > 1 for p in paths)
    assert any(c["id"] == "toy/combat/knockback" for c in chunks)


def test_a_flat_outline_keeps_type_size_levels():
    flat = [(0, "Hero Creation", 2), (0, "Combat", 3)]
    assert heads(md(flat)[2])[0] == "## Hero Creation"
