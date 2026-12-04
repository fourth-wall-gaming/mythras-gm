"""The rules index: rulesets, the chunker, and hybrid search over a ruleset.

A ruleset is a named list of books (rulesets/<id>.yaml, shipped; or
<rules-home>/rulesets/<id>.yaml, owned). Every book is cut into one chunk per
section, and each ruleset gets its own embedded Qdrant folder under the rules
home, searched by keyword (BM25) and by meaning (a small dense model) at once.

Owned books are the reason for most of the shape here. Their text may live on
the owner's machine and nowhere else, so everything derived from it -- the
extracted pages, the index -- is written under the rules home, and writing is
refused anywhere inside the plugin or any git work tree. Nothing derived from
an owned book is ever summarised or stored beyond that: the skeleton a CF game
reads is the CFI one, borrowed.

No server, no API key: Qdrant runs in embedded local mode, and the embedding
models are fastembed's ONNX builds, cached under the rules home.
"""
import glob
import hashlib
import json
import os
import re
import time
import uuid

import yaml

SKILL_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SKILL_DIR))
SHIPPED_RULESETS = os.path.join(SKILL_DIR, "rulesets")

# Bump when chunk boundaries or ids change: a stale index is rebuilt, never
# searched, because its ids would no longer match what get-passage cuts.
CHUNKER_VERSION = 1
MAX_CHUNK_CHARS = 2400
SNIPPET_CHARS = 300

DENSE_MODEL = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL = "Qdrant/bm25"
COLLECTION = "rules"

LEGACY_SYSTEMS = {"classic-fantasy": "cfi", "mythras": "mythras-imperative"}
DEFAULT_RULESET = "mythras-imperative"

# SRD files that are site furniture, not rules.
SKIP_FILES = {"_sidebar", "_navbar", "howto", "changelog", "sample", "readme", "style_guide"}


class RulesetError(Exception):
    pass


class RulesHomeError(Exception):
    pass


class IndexMissing(Exception):
    pass


class IndexLocked(Exception):
    pass


# --------------------------------------------------------------------------
# The rules home and rulesets
# --------------------------------------------------------------------------

def rules_home():
    return os.getenv("MYTHRAS_RULES_HOME") or os.path.expanduser("~/.claude/mythras-gm/rules")


def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def guard_target(path):
    """Refuse to write derived rules data inside the plugin or a git work tree.

    This is the licensing line made physical: an owned book's text, or an index
    built from it, can only reach git or a plugin release by being written
    inside one, so neither is allowed to happen by accident.
    """
    if _inside(path, PROJECT_ROOT):
        raise RulesHomeError(f"refusing to write rules data inside the plugin: {path}")
    probe = os.path.realpath(path)
    while True:
        if os.path.exists(os.path.join(probe, ".git")):
            raise RulesHomeError(
                f"refusing to write rules data inside a git work tree ({probe}): {path}. "
                "Set MYTHRAS_RULES_HOME to a directory outside any repository.")
        parent = os.path.dirname(probe)
        if parent == probe:
            return
        probe = parent


def _owned_dir():
    return os.path.join(rules_home(), "rulesets")


def _read_yaml(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_ruleset(ruleset_id):
    """The ruleset definition, owned first, then shipped. Sources resolve to
    absolute paths: shipped ones against the plugin root, owned ones as given."""
    rid = (ruleset_id or "").strip().lower()
    for base, origin in ((_owned_dir(), "owned"), (SHIPPED_RULESETS, "shipped")):
        p = os.path.join(base, f"{rid}.yaml")
        if os.path.isfile(p):
            rs = _read_yaml(p)
            rs.setdefault("id", rid)
            rs["origin"] = origin
            rs.setdefault("licence", "owned" if origin == "owned" else "orc")
            books = []
            for b in rs.get("books") or []:
                b = dict(b)
                src = b.get("source", "")
                if not os.path.isabs(src):
                    src = os.path.join(PROJECT_ROOT if origin == "shipped" else rules_home(), src)
                b["source"] = src
                b.setdefault("kind", "pages" if origin == "owned" else "markdown")
                books.append(b)
            rs["books"] = books
            return rs
    known = ", ".join(r["id"] for r in list_rulesets()) or "none"
    raise RulesetError(f"No ruleset '{rid}'. Known rulesets: {known}")


def list_rulesets():
    seen, out = set(), []
    for base in (_owned_dir(), SHIPPED_RULESETS):
        for p in sorted(glob.glob(os.path.join(base, "*.yaml"))):
            rid = os.path.basename(p)[:-5]
            if rid in seen:
                continue
            seen.add(rid)
            rs = load_ruleset(rid)
            out.append(rs)
    return out


def canonical_ruleset(value):
    """A ruleset id from whatever a campaign or a caller carries.

    `mythras` and `classic-fantasy` are the old --system values. `mythras` is
    also the id of the owned full-rules ruleset, so it means that when the
    owner has built one, and the shipped Imperative rules otherwise.
    """
    v = (value or "").strip().lower()
    if not v:
        return DEFAULT_RULESET
    if v in LEGACY_SYSTEMS:
        if os.path.isfile(os.path.join(_owned_dir(), f"{v}.yaml")):
            return v
        return LEGACY_SYSTEMS[v]
    return v


# --------------------------------------------------------------------------
# The chunker
# --------------------------------------------------------------------------

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")


def slugify(text):
    t = text.replace("\\", "").lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "section"


def _clean(text):
    text = _LINK.sub(r"\1", text)
    text = text.replace("\\(", "(").replace("\\)", ")").replace("\\*", "*").replace("\\_", "_")
    text = re.sub(r"<br\s*/?>", " / ", text)
    text = re.sub(r"<a [^>]*></a>|</?a[^>]*>", "", text)
    return text


def _clean_heading(text):
    return _clean(text).replace("**", "").strip()


def _blocks(body):
    """Paragraph blocks; a table or a list is one block however long."""
    blocks, cur, kind = [], [], None
    for line in body.split("\n"):
        k = "table" if line.lstrip().startswith("|") else (
            "list" if re.match(r"\s*([-*+]|\d+\.)\s", line) else "text")
        if not line.strip():
            if cur and kind != "list":
                blocks.append("\n".join(cur)); cur, kind = [], None
            continue
        if cur and kind == "table" and k != "table":
            blocks.append("\n".join(cur)); cur = []
        if cur and k == "table" and kind != "table":
            blocks.append("\n".join(cur)); cur = []
        cur.append(line)
        kind = k
    if cur:
        blocks.append("\n".join(cur))
    return [b for b in blocks if b.strip()]


def _split(body):
    """Pack blocks into parts of at most MAX_CHUNK_CHARS; a single oversize
    block (a long table) stays whole."""
    parts, cur = [], ""
    for b in _blocks(body):
        if cur and len(cur) + len(b) + 2 > MAX_CHUNK_CHARS:
            parts.append(cur); cur = b
        else:
            cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        parts.append(cur)
    return parts


def chunk_markdown(text, book, chapter_slug, chapter_title, ruleset, licence, page=None):
    """One chunk per section: the text under a heading up to the next heading
    of any level, with the full heading path kept as context."""
    stack = []          # [(level, title, slug)]
    sections = []       # (path_titles, path_slugs, body_lines)
    body = []

    def flush():
        if body and "\n".join(body).strip():
            sections.append(([t for _, t, _ in stack], [s for _, _, s in stack], list(body)))

    for line in _clean(text).split("\n"):
        m = _HEADING.match(line)
        if m:
            flush()
            body = []
            level, title = len(m.group(1)), _clean_heading(m.group(2))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title, slugify(title)))
            continue
        body.append(line)
    flush()

    chunks, used = [], set()
    for titles, slugs, lines in sections:
        # The chapter heading itself is the root; it is not repeated in the id.
        if titles and titles[0] == chapter_title:
            path_titles, id_slugs = titles, slugs[1:]
        else:
            path_titles, id_slugs = [chapter_title] + titles, slugs
        base = "/".join([book, chapter_slug] + id_slugs)
        cid, n = base, 2
        while cid in used:
            cid, n = f"{base}-{n}", n + 1
        used.add(cid)
        for i, part in enumerate(_split("\n".join(lines))):
            chunks.append({
                "id": cid if i == 0 else f"{cid}#{i + 1}",
                "ruleset": ruleset, "book": book, "chapter": chapter_title,
                "section_path": path_titles or [chapter_title], "page": page,
                "licence": licence, "kind": "source", "text": part.strip(),
            })
    return chunks


def _chapter_files(source):
    out = []
    for p in sorted(glob.glob(os.path.join(source, "*.md"))):
        stem = os.path.basename(p)[:-3]
        if stem.lower() in SKIP_FILES:
            continue
        out.append(p)
    return out


def _chapter_title(text, fallback):
    for line in text.split("\n"):
        m = _HEADING.match(line)
        if m and len(m.group(1)) == 1:
            return _clean_heading(m.group(2))
    return fallback


def chunk_book(book, ruleset_id, licence):
    chunks = []
    if book["kind"] == "markdown":
        for p in _chapter_files(book["source"]):
            stem = os.path.basename(p)[:-3]
            text = open(p, encoding="utf-8").read()
            title = _chapter_title(text, stem.replace("_", " "))
            chunks += chunk_markdown(text, book["id"], slugify(stem), title, ruleset_id, licence)
    else:
        chunks += _chunk_pages(book, ruleset_id, licence)
    return chunks


def _chunk_pages(book, ruleset_id, licence):
    """An extracted owned book: page-NNNN.md files carrying markdown headings.

    Sections run across pages, so the pages are joined with a marker line that
    records where each page starts, and every chunk is stamped with the page
    its text begins on."""
    pages = sorted(glob.glob(os.path.join(book["source"], "page-*.md")))
    if not pages:
        raise RulesetError(f"book '{book['id']}' has no extracted pages under {book['source']}")
    joined = []
    for p in pages:
        n = int(re.search(r"page-(\d+)", p).group(1))
        joined.append(f"⁣PAGE {n}⁣")
        joined.append(open(p, encoding="utf-8").read())
    text = "\n".join(joined)
    manifest = os.path.join(book["source"], "manifest.json")
    title = book.get("title") or book["id"]
    if os.path.isfile(manifest):
        title = json.load(open(manifest)).get("title", title)
    # Chapters are top-level headings; a book with none is one chapter.
    out, chapter, buf = [], (slugify(title), title), []

    def emit():
        if buf:
            out.extend(_page_chunks("\n".join(buf), book["id"], chapter, ruleset_id, licence))

    for line in text.split("\n"):
        m = _HEADING.match(line)
        if m and len(m.group(1)) == 1:
            emit()
            t = _clean_heading(m.group(2))
            chapter, buf = (slugify(t), t), []
            # keep the current page marker in force for the new chapter
        buf.append(line)
    emit()
    return out


_PAGE_MARK = re.compile("⁣PAGE (\\d+)⁣")


def _page_chunks(text, book_id, chapter, ruleset_id, licence):
    chunks = chunk_markdown(text, book_id, chapter[0], chapter[1], ruleset_id, licence)
    # Recover pages: walk the raw text, noting the page in force at each heading.
    page, page_at = 1, {}
    stack = []
    for line in text.split("\n"):
        pm = _PAGE_MARK.search(line)
        if pm:
            page = int(pm.group(1))
            continue
        m = _HEADING.match(line)
        if m:
            level, title = len(m.group(1)), _clean_heading(m.group(2))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            page_at.setdefault(tuple(t for _, t in stack), page)
    first = None
    for c in chunks:
        key = tuple(c["section_path"])
        alt = tuple(c["section_path"][1:])
        c["page"] = page_at.get(key) or page_at.get(alt) or first or 1
        first = first or c["page"]
        c["text"] = _PAGE_MARK.sub("", c["text"]).strip()
    return [c for c in chunks if c["text"]]


def chunk_ruleset(rs):
    chunks = []
    for book in rs["books"]:
        chunks += chunk_book(book, rs["id"], rs.get("licence", "orc"))
    return chunks
