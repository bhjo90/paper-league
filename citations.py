"""Directed library citations from indexed references and attached bibliographies."""

import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass

from paper_context import open_pdf
from scholar import words
from body_citations import cited_sentences, sentence_candidates

HEADING = re.compile(r"^[ \t]*(?:(?:\d+|[IVXLCDM]+)[. \t]+)?(?:references|bibliography|참고\s*문헌)[ \t]*$", re.I | re.M)
AFTER_REFS = re.compile(r"^(?:(?i:appendi(?:x|ces)\b[^\n]*|supplementary materials?|author biographies|"
                        r"acknowledg(?:e)?ments)[ \t]*$|[A-Z][ \t]*\n(?=[A-Z][a-z]))", re.M)


NUMBERED = re.compile(r"^\s*(?:\[\s*\d+\s*\]|\d{1,3}[.)](?=\s))")


@dataclass
class Line:
    page: int
    block: int
    box: tuple
    text: str
    boxes: tuple = ()


def page_lines(page):
    import pymupdf
    rows = []
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for index, block in enumerate(page.get_text("rawdict", flags=flags)["blocks"]):
        previous = None
        for line in block.get("lines", []):
            chars, boxes = [], []
            for span in line["spans"]:
                for char in span["chars"]:
                    normalized = unicodedata.normalize("NFKC", char["c"])
                    chars.append(normalized)
                    boxes.extend([char["bbox"]] * len(normalized))
            raw = "".join(chars)
            text = raw.strip()
            if not text:
                continue
            boxes = tuple(boxes[len(raw)-len(raw.lstrip()):len(raw.rstrip())])
            x, y, r, b = line["bbox"]
            # Typeset links and author names can be separate fragments on the same baseline.
            if previous and abs(previous.box[1]-y) < 2 and -1 <= x-previous.box[2] < 3*(b-y):
                previous.text += " " + text
                previous.boxes += (None,) + boxes
                previous.box = (previous.box[0], min(previous.box[1], y), r, max(previous.box[3], b))
            else:
                previous = Line(page.number+1, index, (x,y,r,b), text, boxes)
                rows.append(previous)
    return rows


def document_sections(path):
    body, references = [], []
    section = "body"
    with open_pdf(path) as doc:
        margins = set()
        for page in doc:
            lines = page_lines(page)
            margin_text = {line.text for line in lines if line.box[3] < page.cropbox.height*.09
                           or line.box[1] > page.cropbox.height*.92}
            lines = [line for line in lines if not ((line.text.isdecimal() or line.text in margins)
                     and not HEADING.fullmatch(line.text) and
                     (line.box[3] < page.cropbox.height*.09 or line.box[1] > page.cropbox.height*.92))]
            margins.update(margin_text)
            text = "\n".join(line.text for line in lines)
            heading = HEADING.search(text) if section == "body" else None
            start = heading.end() if heading else 0
            in_refs = section == "references" or heading is not None
            end = AFTER_REFS.search(text, start) if in_refs else None
            pos = 0
            for line in lines:
                if in_refs and start <= pos and (not end or pos < end.start()):
                    references.append(line)
                elif not heading or pos < heading.start() or (end and pos >= end.start()):
                    body.append(line)
                pos += len(line.text) + 1
            if end:
                section = "appendix"
            elif in_refs:
                section = "references"
    return body, references


def searchable_lines(rows):
    offsets, parts, size = [], [], 0
    for index, line in enumerate(rows):
        text = line.text.casefold()
        following = rows[index+1].text if index+1 < len(rows) else ""
        if re.search(r"\w[-\u00ad]$", text) and re.match(r"\w", following):
            part = text[:-1]
        else:
            part = text + "\n"
        offsets.append(size)
        parts.append(part)
        size += len(part)
    return "".join(parts), offsets


def entry_lines(rows, first, last):
    # Numbered bibliographies have explicit boundaries, including across columns and pages.
    numbered = [i for i,row in enumerate(rows) if NUMBERED.match(row.text)]
    marker = bisect_right(numbered, first) - 1
    if marker >= 0 and first-numbered[marker] < 35:
        start = numbered[marker]
        stop = numbered[marker+1] if marker+1 < len(numbered) else len(rows)
        if last < stop and stop-start <= 35:
            return rows[start:stop]

    def boundary(i):
        a, b = rows[i-1], rows[i]
        h = max(1, b.box[3]-b.box[1])
        if a.page != b.page or b.box[1] < a.box[1]-h or abs(a.box[0]-b.box[0]) > 5*h:
            # A continuation can wrap into the next column or page at the hanging indent.
            nearby = rows[max(0,i-10):i+12]
            starts = [r for r in nearby if r.page == b.page and .42*h < b.box[0]-r.box[0] < 1.7*h]
            return len(starts) < 2
        return (b.box[0] < a.box[0]-.42*h or b.box[1]-a.box[3] > .55*h
                or (a.block != b.block and abs(a.box[0]-b.box[0]) < .3*h))

    left, right = first, last
    while left and not boundary(left):
        left -= 1
    while right+1 < len(rows) and not boundary(right+1):
        right += 1
    # A flat text block can contain several unnumbered entries with no paragraph breaks.
    # Keep the exact match if there is no layout evidence for expanding to whole entries.
    indistinct = (left == 0 and right == len(rows)-1 and
                  all(r.page == rows[first].page and r.block == rows[first].block for r in rows))
    if indistinct or right-left > max(20, last-first+8):
        return rows[first:last+1]
    return rows[left:right+1]


def reference_pattern(paper, work, unique_title):
    parts = words(paper["title"])
    patterns = []
    if unique_title and len(parts) >= 3 and sum(map(len, parts)) >= 18:
        # Accept punctuation, line wrapping and PDF ligatures, but require the full title.
        patterns.append(r"(?<!\w)" + r"[\W_]*".join(map(re.escape, parts)) + r"(?!\w)(?=\s*(?:[,.;”\"’)\]]|$))")
    doi = (work or {}).get("doi") or re.sub(r"^https?://(?:dx\.)?doi\.org/", "", paper.get("url", ""), flags=re.I)
    if re.fullmatch(r"10\.\d{4,9}/\S+", doi, re.I):
        patterns.append(r"(?<!\w)" + re.escape(doi.casefold()) + r"(?=$|[\s,;)\]]|\.(?!\w))")
    return re.compile("|".join(patterns)) if patterns else None


def library_citations(papers, metadata, pdf_dir):
    titles = Counter(tuple(words(p["title"])) for p in papers)
    patterns = {p["id"]: reference_pattern(p, metadata.get(p["id"]), titles[tuple(words(p["title"]))] == 1)
                for p in papers}
    nodes, edges = [], []
    for p in papers:
        pid = p["id"]
        work = metadata.get(pid) or {}
        indexed = set(work.get("refs", []))
        body, rows = [], []
        if p.get("pdf"):
            try:
                body, rows = document_sections(pdf_dir / (p["pdf"] + ".pdf"))
            except (OSError, ValueError, RuntimeError):
                pass  # The file may still be syncing. Indexed references are independent.
        text, offsets = searchable_lines(rows)
        candidates = None
        nodes.append(dict(id=pid, title=p["title"], bibliography=bool(rows), indexed=bool(indexed)))
        for target, pattern in patterns.items():
            if target == pid:
                continue
            in_index = (metadata.get(target) or {}).get("id") in indexed
            match = pattern.search(text) if pattern else None
            if in_index or match:
                edge = dict(source=pid, target=target, page=None, openAlex=in_index)
                if match:
                    first = bisect_right(offsets, match.start())-1
                    last = bisect_right(offsets, match.end()-1)-1
                    entry = entry_lines(rows, first, last)
                    edge["page"] = entry[0].page
                    edge["anchor"] = dict(pdf=p["pdf"], lines=[[r.page, *(round(n, 2) for n in r.box)] for r in entry])
                    if candidates is None:
                        candidates = sentence_candidates(body)
                    edge["mentions"] = cited_sentences(candidates, entry, rows, metadata.get(target) or {}, p["pdf"], entry_lines)
                edges.append(edge)
    return dict(nodes=nodes, edges=edges)


def reference_view(path, anchor):
    """Fit the first part of the entry using PDF destination coordinates."""
    import pymupdf
    with open_pdf(path) as doc:
        number, *first = anchor["lines"][0]
        page = doc[number-1]
        # Extracted boxes are in unrotated crop coordinates even for rotated PDF pages.
        page.set_rotation(0)
        area = pymupdf.Rect(first)
        for line in anchor["lines"][1:]:
            if line[0] == number:
                area |= pymupdf.Rect(line[1:])
        area = (area + (-32, -52, 32, 52)) & page.rect
        area = area * ~page.transformation_matrix
        return f"page={number}&zoom=FitR," + ",".join(f"{v:.2f}" for v in area)


def highlighted_pdf(path, anchor):
    """Produce a reading copy with one annotation per page of the selected entry."""
    import pymupdf
    from itertools import groupby
    with open_pdf(path) as doc:
        for number, lines in groupby(anchor["lines"], key=lambda line: line[0]):
            page = doc[number-1]
            rects = [pymupdf.Rect(line[1:]) for line in lines]
            mark = page.add_highlight_annot([r.quad for r in rects])
            mark.set_colors(stroke=(1, .83, .15))
            mark.set_opacity(.55)
            mark.update()
        return doc.tobytes()
