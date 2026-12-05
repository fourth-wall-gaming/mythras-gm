"""Write a small, real PDF for the ingest tests: Helvetica text at chosen sizes,
one list of (size, line) per page, optional bookmarks. No dependencies -- the
suite must never need an owned book, and a hand-built PDF is the honest
stand-in: it has a text layer, font sizes and an outline like the real ones."""


def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path, pages, outline=None):
    """pages: [[(font_size, text), ...], ...]; outline: [(title, page_no), ...]."""
    objs = []                      # index i -> bytes of object i+1

    def add(body):
        objs.append(body)
        return len(objs)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    pages_id = add(b"")            # placeholder, filled below
    page_ids = []
    for lines in pages:
        y, ops = 760, []
        for size, text in lines:
            ops.append(f"BT /F1 {size} Tf 50 {y} Td ({_esc(text)}) Tj ET")
            y -= int(size * 1.6)
        stream = "\n".join(ops).encode("latin-1")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(add(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
            % (pages_id, font, content)))
    kids = " ".join(f"{p} 0 R" for p in page_ids).encode()
    objs[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))

    outlines_ref = b""
    if outline:
        root_ol = add(b"")
        items = []
        for title, pno in outline:
            items.append(add(b""))
        for i, (title, pno) in enumerate(outline):
            parts = [b"/Title (%s)" % _esc(title).encode("latin-1"),
                     b"/Parent %d 0 R" % root_ol,
                     b"/Dest [%d 0 R /Fit]" % page_ids[pno - 1]]
            if i > 0:
                parts.append(b"/Prev %d 0 R" % items[i - 1])
            if i < len(items) - 1:
                parts.append(b"/Next %d 0 R" % items[i + 1])
            objs[items[i] - 1] = b"<< " + b" ".join(parts) + b" >>"
        objs[root_ol - 1] = b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>" % (
            items[0], items[-1], len(items))
        outlines_ref = b" /Outlines %d 0 R /PageMode /UseOutlines" % root_ol
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R%s >>" % (pages_id, outlines_ref))

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1, catalog, xref)
    with open(path, "wb") as f:
        f.write(bytes(out))
