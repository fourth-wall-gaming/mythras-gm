"""Ingest a rulebook PDF the user owns into their own rules home.

The protocol: extract each page's text with its font sizes, find the headings
(bigger type, short lines, and the PDF's bookmarks where it has them), write one
markdown file per page under <rules-home>/sources/<book-id>/, add the book to an
owned ruleset, and build that ruleset's index. `--check` stops after the
headings, so the owner can see the section tree came out right first.

Nothing here writes outside the rules home, and the rules home refuses to sit
inside the plugin or any git work tree (rules_index.guard_target): the text of a
book somebody owns stays on their machine.

Extraction is pypdf rather than kreuzberg. Kreuzberg's per-page text carries no
headings, and its whole-document markdown drops some headings and the page
each section starts on; a ruling without a page is a ruling nobody can check.
Most commercial PDFs are encrypted with an empty user password and permit
extraction; pypdf opens those with "" (and needs `cryptography` for AES).
"""
import collections
import json
import os
import re
import shutil
import time

import yaml

import rules_index as ri

HEADING_RATIO = 1.15          # a line this much bigger than body type is a heading
MAX_HEADING_CHARS = 90
REPEAT_FRACTION = 0.3         # a line on this share of pages is a running header


def _need_pypdf():
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ri.RulesetError(
            "ingest-book needs the optional `ingest` dependencies: "
            "uv sync --project <engine> --extra ingest") from exc
    return PdfReader


def extract_pdf(path):
    """[(page_no, [(size, text), ...]), ...] -- one entry per visual line."""
    PdfReader = _need_pypdf()
    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ri.RulesetError(f"{path} is encrypted with a password; open it and save an "
                              "unlocked copy you own, then ingest that")
    pages = []
    for n, page in enumerate(reader.pages, 1):
        spans = []          # (y, size, text)

        def visit(text, cm, tm, font_dict, font_size, spans=spans):
            if not text or not text.strip():
                return
            scale = abs(tm[3] * cm[3]) or abs(tm[0] * cm[0]) or 1.0
            y = tm[5] * cm[3] + cm[5]
            spans.append((round(y, 1), round(font_size * scale, 1), text))

        page.extract_text(visitor_text=visit)
        lines, cur_y, cur = [], None, []
        for y, size, text in spans:
            for part in text.split("\n"):
                if cur and (cur_y is None or abs(y - cur_y) > 1.5):
                    lines.append(cur)
                    cur = []
                if part.strip():
                    cur.append((size, part))
                cur_y = y
        if cur:
            lines.append(cur)
        merged = []
        for spans_ in lines:
            text = re.sub(r"\s+", " ", "".join(t for _, t in spans_)).strip()
            if text:
                size = max(s for s, _ in spans_)
                merged.append((size, text))
        pages.append((n, merged))
    outline = _outline(reader)
    return {"pages": pages, "outline": outline}


def _outline(reader):
    out = []

    def walk(items, depth):
        for it in items:
            if isinstance(it, list):
                walk(it, depth + 1)
                continue
            try:
                out.append((depth, str(it.title).strip(), reader.get_destination_page_number(it) + 1))
            except Exception:
                continue
    try:
        walk(reader.outline or [], 0)
    except Exception:
        pass
    return out


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def pages_to_markdown(extracted):
    """[(page_no, markdown)] with headings as #-lines, running headers and
    bare page numbers dropped, and paragraphs separated by blank lines."""
    pages, outline = extracted["pages"], extracted["outline"]
    weight = collections.Counter()
    for _, lines in pages:
        for size, text in lines:
            weight[size] += len(text)
    body = weight.most_common(1)[0][0] if weight else 10.0
    heading_sizes = sorted({s for _, ls in pages for s, t in ls
                            if s >= body * HEADING_RATIO}, reverse=True)
    level_of = {s: min(i + 1, 4) for i, s in enumerate(heading_sizes)}

    # Running headers and footers: the same text at the same size near the top
    # or bottom of several pages (a chapter's running head recurs only within
    # the chapter, so a whole-book fraction would miss it). Keyed by size too,
    # so the chapter's own title page -- same words, display type -- survives.
    edge = collections.Counter()
    for _, lines in pages:
        for size, t in {(s, _norm(t)) for s, t in lines[:3] + lines[-3:]}:
            edge[(size, t)] += 1
    repeated = {k for k, c in edge.items() if c >= 3}

    marks = collections.defaultdict(list)
    for depth, title, pno in outline:
        marks[pno].append((depth, title))

    out = []
    for pno, lines in pages:
        md, prev_text, drop_cap = [], None, ""
        found = set()
        last_heading = None              # (index in md, size) of a heading with no body yet
        for size, text in lines:
            nt = _norm(text)
            if not nt or re.fullmatch(r"\d{1,4}", nt) or (size, nt) in repeated:
                continue
            if size in level_of and len(re.sub(r"[^A-Za-z]", "", text)) <= 1:
                drop_cap = text.strip()   # an initial: it belongs to the next word
                continue
            if drop_cap:
                text, drop_cap = drop_cap + text, ""
            if size in level_of and len(text) <= MAX_HEADING_CHARS and re.search(r"[A-Za-z]", text):
                if last_heading and last_heading[1] == size:
                    # A heading set on two lines is one heading.
                    i = last_heading[0]
                    md[i] = md[i] + " " + text
                    found.add(_norm(md[i].lstrip("# ")))
                    continue
                md += ["", "#" * level_of[size] + " " + text, ""]
                last_heading = (len(md) - 2, size)
                found.add(nt)
                prev_text = None
                continue
            last_heading = None
            if prev_text and re.search(r"[.!?:]$", prev_text) and text[:1].isupper():
                md.append("")
            md.append(text)
            prev_text = text
        # A bookmark the type-size pass missed still opens a section here.
        missing = [(d, t) for d, t in marks.get(pno, []) if _norm(t) not in found]
        head = []
        for depth, title in missing:
            head += ["#" * min(depth + 2, 4) + " " + title, ""]
        out.append((pno, "\n".join(head + md).strip() + "\n"))
    return out


def _sections(chunks):
    seen, out = set(), []
    for c in chunks:
        key = tuple(c["section_path"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"path": list(c["section_path"]), "page": c["page"], "id": c["id"]})
    return out


def _write_ruleset(rid, book, skeleton):
    """Create or update the owned ruleset definition, adding the book."""
    rdir = os.path.join(ri.rules_home(), "rulesets")
    ri.guard_target(rdir)
    path = os.path.join(rdir, f"{rid}.yaml")
    if os.path.isfile(path):
        rs = yaml.safe_load(open(path)) or {}
    else:
        if not skeleton:
            raise ri.RulesetError(
                f"'{rid}' is a new ruleset: name the ORC skeleton it borrows with "
                f"--skeleton cfi or --skeleton mythras-imperative")
        rs = {"id": rid, "title": rid, "licence": "owned", "books": []}
    if skeleton:
        ri.parse_skeleton(skeleton)          # must be a shipped one
        rs["skeleton"] = skeleton
    rs["licence"] = "owned"
    books = [b for b in rs.get("books") or [] if b.get("id") != book["id"]]
    books.append(book)
    rs["books"] = books
    os.makedirs(rdir, exist_ok=True)
    with open(path, "w") as f:
        f.write("# Owned ruleset, written by ingest-book. Local only: never commit or share.\n")
        yaml.safe_dump(rs, f, sort_keys=False)
    return path


def ingest_book(pdf, book_id, title, ruleset, skeleton=None, check=False):
    rid = ruleset.strip().lower()
    book_id = ri.slugify(book_id)
    home = ri.rules_home()
    src = os.path.join(home, "sources", book_id)
    ri.guard_target(src)
    ri.guard_target(ri.index_dir(rid))
    if not check and not skeleton and not os.path.isfile(os.path.join(home, "rulesets", f"{rid}.yaml")):
        raise ri.RulesetError(
            f"'{rid}' is a new ruleset: name the ORC skeleton it borrows with "
            f"--skeleton cfi or --skeleton mythras-imperative")
    pages = pages_to_markdown(extract_pdf(pdf))
    chunks = ri.chunk_page_texts(pages, book_id, title, rid, "owned")
    summary = {"ruleset": rid, "book": book_id, "pages": len(pages),
               "chunks": len(chunks), "sections": _sections(chunks)}
    if check:
        return {"check": True, **summary}

    tmp = src + ".writing"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for n, md in pages:
        with open(os.path.join(tmp, f"page-{n:04d}.md"), "w", encoding="utf-8") as f:
            f.write(md)
    with open(os.path.join(tmp, "manifest.json"), "w") as f:
        json.dump({"book": book_id, "title": title, "pdf": os.path.basename(pdf),
                   "pages": len(pages), "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%S")},
                  f, indent=2)
    shutil.rmtree(src, ignore_errors=True)
    os.replace(tmp, src)
    path = _write_ruleset(rid, {"id": book_id, "title": title, "source": src, "kind": "pages"},
                          skeleton)
    manifest = ri.build_index(rid, rebuild=True)
    return {"check": False, **summary, "ruleset_file": path, "index": manifest}
