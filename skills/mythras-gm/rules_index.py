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
import collections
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
CHUNKER_VERSION = 2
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
    files = sorted(glob.glob(os.path.join(book["source"], "page-*.md")))
    if not files:
        raise RulesetError(f"book '{book['id']}' has no extracted pages under {book['source']}")
    pages = [(int(re.search(r"page-(\d+)", p).group(1)), open(p, encoding="utf-8").read())
             for p in files]
    manifest = os.path.join(book["source"], "manifest.json")
    title = book.get("title") or book["id"]
    if os.path.isfile(manifest):
        title = json.load(open(manifest)).get("title", title)
    return chunk_page_texts(pages, book["id"], title, ruleset_id, licence)


def chunk_page_texts(pages, book_id, title, ruleset_id, licence):
    """Chunk [(page_no, markdown)] -- the same cut whether the pages are on disk
    or still in memory (ingest-book --check)."""
    joined = []
    for n, md in pages:
        joined.append(f"⁣PAGE {n}⁣")
        joined.append(md)
    text = "\n".join(joined)
    book = {"id": book_id}
    # Chapters are top-level headings; a book with none is one chapter.
    out, chapter, buf = [], (slugify(title), title), []

    def emit():
        if buf:
            out.extend(_page_chunks("\n".join(buf), book["id"], chapter, ruleset_id, licence))

    page_line = None
    for line in text.split("\n"):
        if _PAGE_MARK.search(line):
            page_line = line
        m = _HEADING.match(line)
        if m and len(m.group(1)) == 1:
            emit()
            t = _clean_heading(m.group(2))
            # The new chapter starts on the page in force, not on page 1.
            chapter, buf = (slugify(t), t), ([page_line] if page_line else [])
        buf.append(line)
    emit()
    # Chapter ids must stay unique if two chapters share a title.
    seen = collections.Counter()
    for c in out:
        seen[c["id"]] += 1
        if seen[c["id"]] > 1:
            c["id"] = f"{c['id']}~{seen[c['id']]}"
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
    return apply_facets(chunks, load_facet_rules(rs), facet_rules_path(rs))


# --------------------------------------------------------------------------
# Facets: where in play a rule applies
# --------------------------------------------------------------------------
#
# <id>.facets.yaml sits beside the ruleset definition (owned or shipped) and
# maps chapter titles and heading patterns to tags such as phase=chargen or
# condition=knockback. It names headings and never quotes text, so an owner can
# write one for a book they own; it stays in the rules home with the book.
#
#   chapters:                     # every section of a chapter, by its title
#     - {title: Combat, facets: [phase=combat-round]}
#   headings:                     # regex on the slugged deepest heading
#     - {match: knockback, facets: [condition=knockback]}
#     - {match: "^(?P<name>flight|telepathy)$", chapter: powers,
#        facets: ["power={name}"]}  # named groups fill the facet; chapter limits it
#
# Every chunk also gets chapter=<slug>, file or no file.

def facet_rules_path(rs):
    base = _owned_dir() if rs.get("origin") == "owned" else SHIPPED_RULESETS
    return os.path.join(base, f"{rs['id']}.facets.yaml")


def load_facet_rules(rs):
    p = facet_rules_path(rs)
    if not os.path.isfile(p):
        return {}
    try:
        return _read_yaml(p)
    except yaml.YAMLError as exc:
        raise RulesetError(f"{os.path.basename(p)} is not valid YAML: {exc}") from exc


def apply_facets(chunks, rules, source="facet rules"):
    name = os.path.basename(source)
    chapters = {}
    for r in rules.get("chapters") or []:
        chapters.setdefault(slugify(str(r["title"])), []).extend(r.get("facets") or [])
    headings = []
    for r in rules.get("headings") or []:
        try:
            pat = re.compile(str(r["match"]))
        except (re.error, KeyError) as exc:
            raise RulesetError(f"{name}: bad heading rule {r!r}: {exc}") from exc
        headings.append((pat, slugify(str(r["chapter"])) if r.get("chapter") else None,
                         list(r.get("facets") or [])))
    for c in chunks:
        ch = slugify(c.get("chapter") or "")
        tags = [f"chapter={ch}"] + chapters.get(ch, [])
        head = slugify((c.get("section_path") or [""])[-1])
        for pat, only, facets in headings:
            if only and only != ch:
                continue
            m = pat.search(head)
            if m:
                groups = {k: v for k, v in m.groupdict().items() if v}
                try:
                    tags += [f.format(**groups) for f in facets]
                except (KeyError, IndexError) as exc:
                    raise RulesetError(f"{name}: facet {facets!r} names a group "
                                       f"its pattern {pat.pattern!r} lacks") from exc
        c["facets"] = list(dict.fromkeys(tags))
    return chunks


def _has_facets(c, facets):
    return not facets or set(facets) <= set(c.get("facets") or [])


def browse_facets(ruleset_id, facets=None, limit=50):
    """With no facets, every facet in the ruleset and how many sections carry
    it. With facets, the sections that carry all of them: heading, page and id,
    never text -- get-passage reads it. Needs no index."""
    rs = load_ruleset(ruleset_id)
    sections = {}
    for c in _chunks_by_id(rs).values():
        sections.setdefault(c["id"].split("#")[0], c)
    if not facets:
        counts = collections.Counter(f for c in sections.values() for f in c.get("facets") or [])
        return {"ruleset": rs["id"], "facets": dict(sorted(counts.items()))}
    titles = _titles(rs)
    hits = [c for c in sections.values() if _has_facets(c, facets)]
    hits.sort(key=lambda c: (c.get("page") or 0, c["id"]))
    return {"ruleset": rs["id"], "facets_wanted": list(facets), "total": len(hits),
            "sections": [{"id": cid, "citation": citation(c, titles), "page": c.get("page"),
                          "facets": c.get("facets") or []}
                         for cid, c in ((c["id"].split("#")[0], c) for c in hits[:limit])]}


# --------------------------------------------------------------------------
# Embedders
# --------------------------------------------------------------------------

class StubEmbedder:
    """A deterministic bag of words, for tests: no download, no model."""
    name = "stub"
    sparse_name = "stub-bm25"
    dim = 256

    @staticmethod
    def _tokens(text):
        return re.findall(r"[a-z0-9]+", text.lower())

    def _dense(self, text):
        v = [0.0] * self.dim
        for t in self._tokens(text):
            v[int(hashlib.md5(t.encode()).hexdigest(), 16) % self.dim] += 1.0
        n = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / n for x in v]

    def _sparse(self, text):
        counts = {}
        for t in self._tokens(text):
            i = int(hashlib.md5(t.encode()).hexdigest()[:7], 16)
            counts[i] = counts.get(i, 0.0) + 1.0
        return sorted(counts), [counts[i] for i in sorted(counts)]

    def dense(self, texts):
        return [self._dense(t) for t in texts]

    def dense_query(self, q):
        return self._dense(q)

    def sparse(self, texts):
        return [self._sparse(t) for t in texts]

    def sparse_query(self, q):
        return self._sparse(q)


class FastEmbedder:
    """fastembed's ONNX models, cached under the rules home so nothing lands in
    the plugin. The first build downloads them (about 200 MB, once)."""
    name = DENSE_MODEL
    sparse_name = SPARSE_MODEL

    def __init__(self):
        try:
            from fastembed import SparseTextEmbedding, TextEmbedding
        except ImportError as exc:      # pragma: no cover - dependency is declared
            raise RulesetError(f"fastembed is not installed: {exc}") from exc
        cache = os.path.join(rules_home(), "models")
        guard_target(cache)
        os.makedirs(cache, exist_ok=True)
        self._d = TextEmbedding(DENSE_MODEL, cache_dir=cache)
        self._s = SparseTextEmbedding(SPARSE_MODEL, cache_dir=cache)
        self.dim = len(next(iter(self._d.query_embed("probe"))))

    def dense(self, texts):
        return [v.tolist() for v in self._d.embed(texts, batch_size=64)]

    def dense_query(self, q):
        return next(iter(self._d.query_embed(q))).tolist()

    def sparse(self, texts):
        return [(e.indices.tolist(), e.values.tolist()) for e in self._s.embed(texts, batch_size=64)]

    def sparse_query(self, q):
        e = next(iter(self._s.query_embed(q)))
        return e.indices.tolist(), e.values.tolist()


_EMBEDDER = {}


def get_embedder():
    kind = os.getenv("MYTHRAS_EMBEDDER", "fastembed")
    key = (kind, rules_home())
    if key not in _EMBEDDER:
        _EMBEDDER[key] = StubEmbedder() if kind == "stub" else FastEmbedder()
    return _EMBEDDER[key]


def _embedder_names():
    """The names a manifest is checked against, without loading a model."""
    if os.getenv("MYTHRAS_EMBEDDER", "fastembed") == "stub":
        return StubEmbedder.name, StubEmbedder.sparse_name
    return DENSE_MODEL, SPARSE_MODEL


# --------------------------------------------------------------------------
# The index
# --------------------------------------------------------------------------

LOCK_WAIT_SECONDS = 5.0


def index_dir(ruleset_id):
    return os.path.join(rules_home(), "index", ruleset_id)


def _open_client(path):
    """Open an embedded Qdrant folder, waiting briefly if another process holds
    it. Local mode allows one client per folder, so the rules-lookup agent and
    the GM's own CLI can collide; a short retry absorbs the ordinary case."""
    from qdrant_client import QdrantClient
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            return QdrantClient(path=path)
        except (RuntimeError, BlockingIOError) as exc:
            if "already accessed" not in str(exc) and not isinstance(exc, BlockingIOError):
                raise
            if time.monotonic() >= deadline:
                raise IndexLocked(
                    f"the rules index at {path} is open in another process; "
                    "wait for it to finish (a build or another search) and retry") from exc
            time.sleep(0.2)


def _fingerprint(rs):
    h = hashlib.sha1()
    for book in rs["books"]:
        files = (_chapter_files(book["source"]) if book["kind"] == "markdown"
                 else sorted(glob.glob(os.path.join(book["source"], "page-*.md"))))
        for p in files:
            h.update(os.path.basename(p).encode())
            h.update(open(p, "rb").read())
    for c in curated_chunks(rs):
        h.update(c["id"].encode())
        h.update(c["text"].encode())
    fr = facet_rules_path(rs)
    if os.path.isfile(fr):
        h.update(b"facets")
        h.update(open(fr, "rb").read())
    return h.hexdigest()


def _manifest(ruleset_id):
    p = os.path.join(index_dir(ruleset_id), "manifest.json")
    return json.load(open(p)) if os.path.isfile(p) else None


def _point_id(ruleset_id, chunk_id):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"mythras-rules:{ruleset_id}:{chunk_id}"))


def build_index(ruleset_id, rebuild=False):
    """(Re)build one ruleset's index. Built into a sibling folder and swapped in,
    so an interrupted build never leaves a half index where search will look."""
    import shutil
    from qdrant_client import models
    rs = load_ruleset(ruleset_id)
    target = index_dir(rs["id"])
    guard_target(target)
    if not rebuild and index_state(rs["id"])[0] == "current":
        return _manifest(rs["id"])
    chunks = chunk_ruleset(rs) + curated_chunks(rs)
    emb = get_embedder()
    tmp = target + ".building"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    client = _open_client(tmp)
    try:
        client.create_collection(
            COLLECTION,
            vectors_config={"dense": models.VectorParams(size=emb.dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)})
        texts = [" > ".join(c["section_path"]) + "\n" + c["text"] for c in chunks]
        for i in range(0, len(chunks), 256):
            batch, btexts = chunks[i:i + 256], texts[i:i + 256]
            dv, sv = emb.dense(btexts), emb.sparse(btexts)
            client.upsert(COLLECTION, points=[
                models.PointStruct(
                    id=_point_id(rs["id"], c["id"]),
                    vector={"dense": d, "bm25": models.SparseVector(indices=s[0], values=s[1])},
                    payload=c)
                for c, d, s in zip(batch, dv, sv)])
    finally:
        client.close()
    manifest = {
        "ruleset": rs["id"], "title": rs.get("title"), "licence": rs.get("licence"),
        "books": [{"id": b["id"], "title": b.get("title")} for b in rs["books"]],
        "chunks": len(chunks), "dense_model": emb.name, "sparse_model": emb.sparse_name,
        "chunker_version": CHUNKER_VERSION, "source_fingerprint": _fingerprint(rs),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    with open(os.path.join(tmp, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    shutil.rmtree(target, ignore_errors=True)
    os.replace(tmp, target)
    return manifest


def index_state(ruleset_id):
    """('current' | 'stale' | 'missing', why)."""
    m = _manifest(ruleset_id)
    if not m:
        return "missing", None
    dense, sparse = _embedder_names()
    rs = load_ruleset(ruleset_id)
    if m.get("chunker_version") != CHUNKER_VERSION:
        return "stale", "chunker changed"
    if (m.get("dense_model"), m.get("sparse_model")) != (dense, sparse):
        return "stale", "embedding model changed"
    if m.get("source_fingerprint") != _fingerprint(rs):
        return "stale", "source changed"
    return "current", None


def ensure_index(ruleset_id):
    """A current index for the ruleset. A shipped one builds itself; an owned
    one that was never built says how to build it, because building it may
    mean ingesting a book first."""
    rs = load_ruleset(ruleset_id)
    state, _why = index_state(rs["id"])
    if state == "current":
        return _manifest(rs["id"])
    if state == "missing" and rs["origin"] == "owned":
        raise IndexMissing(
            f"ruleset '{rs['id']}' has no index yet. Run: "
            f"mythras_gm.py build-index --ruleset {rs['id']}  "
            "(or ingest-book to add a book to it first)")
    return build_index(rs["id"], rebuild=True)


def citation(chunk, book_titles=None):
    title = (book_titles or {}).get(chunk["book"], chunk["book"])
    s = " › ".join([title] + list(chunk["section_path"]))
    if chunk.get("page"):
        s += f" (p. {chunk['page']})"
    if chunk.get("kind") == "curated":
        s = f"[curated: {chunk.get('rule_id')}] " + s
    return s


def _titles(rs):
    return {b["id"]: b.get("title") or b["id"] for b in rs["books"]}


def _snippet(text):
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= SNIPPET_CHARS:
        return text
    return text[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "…"


def search(query, ruleset_id, limit=5, book=None, facets=None):
    """Hybrid search, or keyword search when hybrid cannot run. The hits alone;
    search_with_mode says which one answered and why."""
    return search_with_mode(query, ruleset_id, limit=limit, book=book, facets=facets)[0]


def search_with_mode(query, ruleset_id, limit=5, book=None, facets=None):
    """(hits, mode, why). Hybrid needs Qdrant, the ONNX models (downloaded once)
    and the index folder to itself. Offline on a first run, on a platform with
    no onnxruntime wheel, or with the index held by another process, the same
    question is answered by keyword over the same chunks instead -- worse at
    paraphrase, never an error. MYTHRAS_RULES_SEARCH=keyword forces it."""
    if os.getenv("MYTHRAS_RULES_SEARCH", "").lower() == "keyword":
        return (keyword_search(query, ruleset_id, limit, book, facets), "keyword",
                "MYTHRAS_RULES_SEARCH=keyword")
    try:
        return _hybrid_search(query, ruleset_id, limit, book, facets), "hybrid", None
    except (RulesetError, RulesHomeError, IndexMissing):
        raise
    except Exception as exc:            # noqa: BLE001 - any failure of the optional stack
        why = f"{type(exc).__name__}: {exc}".split("\n")[0][:200]
        return keyword_search(query, ruleset_id, limit, book, facets), "keyword", why


def _hybrid_search(query, ruleset_id, limit=5, book=None, facets=None):
    """Keyword and meaning at once: a BM25 prefetch and a dense prefetch, fused
    by reciprocal rank. Always one ruleset; never a blend of two."""
    from qdrant_client import models
    rs = load_ruleset(ruleset_id)
    ensure_index(rs["id"])
    emb = get_embedder()
    dq = emb.dense_query(query)
    si, sv = emb.sparse_query(query)
    must = []
    if book:
        must.append(models.FieldCondition(key="book", match=models.MatchValue(value=book)))
    for f in facets or []:
        # On a list field, MatchValue matches any element; one condition per facet ANDs them.
        must.append(models.FieldCondition(key="facets", match=models.MatchValue(value=f)))
    flt = models.Filter(must=must) if must else None
    depth = max(20, limit * 4)
    client = _open_client(index_dir(rs["id"]))
    try:
        res = client.query_points(
            COLLECTION,
            prefetch=[
                models.Prefetch(query=dq, using="dense", limit=depth, filter=flt),
                models.Prefetch(query=models.SparseVector(indices=si, values=sv), using="bm25",
                                limit=depth, filter=flt),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF), limit=limit, with_payload=True)
    finally:
        client.close()
    titles = _titles(rs)
    return [{"id": p.payload["id"], "citation": citation(p.payload, titles),
             "score": round(p.score, 4), "page": p.payload.get("page"),
             "kind": p.payload.get("kind"), "facets": p.payload.get("facets") or [],
             "snippet": _snippet(p.payload["text"])}
            for p in res.points]


_CHUNK_CACHE = {}


def _chunks_by_id(rs):
    key = (rs["id"], rs["origin"], _fingerprint(rs))
    if key not in _CHUNK_CACHE:
        _CHUNK_CACHE[key] = {c["id"]: c for c in chunk_ruleset(rs) + curated_chunks(rs)}
    return _CHUNK_CACHE[key]


# --------------------------------------------------------------------------
# Keyword search -- no Qdrant, no model, no network. BM25 over the chunks
# get-passage cuts, with the section path counted three times so a heading
# that names the rule outranks a passage that mentions it.
# --------------------------------------------------------------------------

_STOP = set("a an and are as at be by can do does for from how i if in is it its of on or "
            "the to what when which who with my me you your".split())
BM25_K1, BM25_B, HEADING_WEIGHT = 1.2, 0.75, 3
_KW_CACHE = {}


def _undouble(t):
    """swimm -> swim, stopp -> stop; but fall, pass, kill keep theirs."""
    return t[:-1] if len(t) > 3 and t[-1] == t[-2] and t[-1] not in "lsz" else t


def _stem(t):
    """A few suffixes off, then a final e, so grapple, grapples, grappled and
    grappling all meet at grappl. Applied to query and text alike."""
    t = _strip_suffix(t)
    return t[:-1] if len(t) > 4 and t.endswith("e") else t


def _strip_suffix(t):
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 5 and t.endswith("ing"):
        return _undouble(t[:-3])
    if len(t) > 4 and t.endswith("ed") and not t.endswith("eed"):
        return _undouble(t[:-2])
    if len(t) > 3 and t.endswith("es") and t[-3] in "sxz":
        return t[:-2]
    if len(t) > 3 and t.endswith("s") and not t.endswith(("ss", "us", "is")):
        return t[:-1]
    return t


def _terms(text):
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]


def _keyword_table(rs):
    key = (rs["id"], rs["origin"], _fingerprint(rs))
    if key not in _KW_CACHE:
        docs = []
        for c in _chunks_by_id(rs).values():
            tf = collections.Counter(_terms(c["text"]))
            for t in _terms(" ".join(c["section_path"])):
                tf[t] += HEADING_WEIGHT
            docs.append((c, tf, sum(tf.values())))
        df = collections.Counter(t for _, tf, _ in docs for t in tf)
        avg = sum(n for _, _, n in docs) / max(len(docs), 1)
        _KW_CACHE[key] = (docs, df, avg)
    return _KW_CACHE[key]


def keyword_search(query, ruleset_id, limit=5, book=None, facets=None):
    """The fallback search: same results shape as hybrid, keyword only."""
    import math
    rs = load_ruleset(ruleset_id)
    docs, df, avg = _keyword_table(rs)
    n = len(docs)
    q = set(_terms(query))
    scored = []
    for c, tf, dl in docs:
        if (book and c["book"] != book) or not _has_facets(c, facets):
            continue
        s = 0.0
        for t in q:
            f = tf.get(t)
            if f:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * f * (BM25_K1 + 1) / (f + BM25_K1 * (1 - BM25_B + BM25_B * dl / avg))
        if s > 0:
            scored.append((s, c))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    titles = _titles(rs)
    return [{"id": c["id"], "citation": citation(c, titles), "score": round(s, 4),
             "page": c.get("page"), "kind": c.get("kind"), "facets": c.get("facets") or [],
             "snippet": _snippet(c["text"])}
            for s, c in scored[:limit]]


def get_passage(chunk_id, ruleset_id):
    """One chunk in full. Cut fresh from the books -- the chunker is
    deterministic -- so this needs no index and works before the first build."""
    rs = load_ruleset(ruleset_id)
    c = _chunks_by_id(rs).get(chunk_id)
    if not c:
        raise RulesetError(f"No passage '{chunk_id}' in ruleset '{rs['id']}'")
    return {"id": c["id"], "ruleset": rs["id"], "citation": citation(c, _titles(rs)),
            "page": c.get("page"), "kind": c.get("kind"), "text": c["text"]}


def curated_chunks(rs):
    """Curated graph entries that belong in this ruleset's index. Owned
    rulesets never get any: nothing is written from an owned book."""
    if rs.get("origin") != "shipped":
        return []
    out = []
    sid = rs.get("skeleton")
    if sid == rs["id"]:
        for p in skeleton_pieces(sid):
            out.append({"id": p["id"], "ruleset": rs["id"], "book": "skeleton",
                        "chapter": "Skeleton", "section_path": ["Skeleton", p["title"]],
                        "page": None, "licence": "orc", "kind": "curated",
                        "rule_id": p["id"], "text": p["content"]})
    return out


# --------------------------------------------------------------------------
# Skeletons -- the bare bones of a ruleset and where the detail lives.
#
# Written by hand from the ORC SRDs and shipped; never read from the rules
# home, so nothing derived from an owned book can become one. An owned ruleset
# names the shipped skeleton it borrows (`skeleton: cfi`), and its topics turn
# into searches of the owner's own books.
# --------------------------------------------------------------------------

def _skeleton_file(sid):
    return os.path.join(SHIPPED_RULESETS, f"{sid}.skeleton.md")


def parse_skeleton(sid):
    p = _skeleton_file(sid)
    if not os.path.isfile(p):
        raise RulesetError(
            f"No skeleton '{sid}'. Skeletons are written from the ORC rules and "
            f"shipped: {', '.join(sorted(os.path.basename(x)[:-12] for x in glob.glob(os.path.join(SHIPPED_RULESETS, '*.skeleton.md'))))}")
    title, entries, cur = sid, [], None
    for line in open(p, encoding="utf-8").read().split("\n"):
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            cur = {"name": line[3:].strip(), "slug": slugify(line[3:]), "summary": "",
                   "engine": "", "more": [], "facets": {}}
            entries.append(cur)
        elif cur is None or not line.strip():
            continue
        elif line.startswith("engine:"):
            cur["engine"] = line[7:].strip()
        elif line.startswith("more:"):
            for part in line[5:].split(" ; "):
                topic, _, pin = part.partition("->")
                cur["more"].append((topic.strip(), pin.strip()))
        elif line.startswith("facets:"):
            for kv in line[7:].split(","):
                d, _, v = kv.strip().partition("=")
                if d and v:
                    cur["facets"].setdefault(d.strip(), []).append(v.strip())
        else:
            cur["summary"] = (cur["summary"] + " " + line.strip()).strip()
    return {"id": sid, "title": title, "entries": entries}


def resolve_skeleton(ruleset_id):
    """The skeleton as the GM reads it for this ruleset: pins when the ruleset
    is the skeleton's own, search hints into its own books when it borrows."""
    rs = load_ruleset(ruleset_id)
    sid = rs.get("skeleton")
    if not sid:
        raise RulesetError(
            f"ruleset '{rs['id']}' names no skeleton. Add `skeleton: cfi` or "
            f"`skeleton: mythras-imperative` to its YAML.")
    sk = parse_skeleton(sid)
    borrowed = sid != rs["id"]
    entries = []
    for e in sk["entries"]:
        more = []
        for topic, pin in e["more"]:
            if borrowed:
                more.append({"topic": topic,
                             "search": f'search-rules "{topic}" --ruleset {rs["id"]}'})
            else:
                more.append({"topic": topic, "id": pin})
        entries.append({"name": e["name"], "summary": e["summary"], "engine": e["engine"],
                        "more": more, "facets": e["facets"]})
    return {"ruleset": rs["id"], "skeleton": sid, "title": sk["title"],
            "borrowed": borrowed, "entries": entries}


def render_skeleton(resolved):
    """Compact text for the GM's context: one block per entry."""
    lines = [resolved["title"] + (f"  (borrowed by {resolved['ruleset']}: topics search "
                                  f"its own books)" if resolved["borrowed"] else ""), ""]
    for e in resolved["entries"]:
        lines.append(f"{e['name'].upper()}: {e['summary']}")
        lines.append(f"  engine: {e['engine']}")
        lines.append("  more: " + " ; ".join(
            f"{m['topic']} -> {m.get('id') or m['search']}" for m in e["more"]))
    return "\n".join(lines)


def skeleton_pieces(sid):
    """Skeleton entries as curated rule pieces for the TypeDB facet graph."""
    sk = parse_skeleton(sid)
    out = []
    for e in sk["entries"]:
        content = "\n".join([e["summary"], f"engine: {e['engine']}",
                             "more: " + " ; ".join(f"{t} -> {p}" for t, p in e["more"])])
        kind = (e["facets"].get("kind") or ["reference"])[0]
        out.append({"id": f"skeleton/{sid}/{e['slug']}", "title": e["name"],
                    "category": "skeleton", "domain": "skeleton", "topic": e["slug"],
                    "kind": kind, "summary": e["summary"], "content": content,
                    "facets": e["facets"], "links": [], "licence": "orc", "system": sid})
    return out
