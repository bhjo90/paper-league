"""Locate citation-bearing sentences while retaining their original PDF glyph geometry."""

import hashlib
import re
from bisect import bisect_right
from dataclasses import dataclass


BRACKETS = re.compile(r"\[(\s*\d+(?:\s*[,;–—−-]\s*\d+)*\s*)\](?:\s*[–—−-]\s*\[\s*(\d+)\s*\])?")
YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
ABBREVIATION = re.compile(r"(?:\b(?:et al|figs?|eqs?|sec|ref|refs|no|vol|vs|dr|prof|i\.e|e\.g)|\b[A-Z])\.$", re.I)
HEADING = re.compile(r"^(?:abstract|index terms|keywords|references|appendix(?: [A-Z])?|"
                     r"(?:[IVX]+\.|\d+(?:\.\d+)*\.?)\s+[A-Z][^.!?]{0,75})$", re.I)


@dataclass
class Sentence:
    text: str
    numbers: tuple
    lines: list
    key: str


def numeric_ranges(text):
    ranges = []
    for match in BRACKETS.finditer(text):
        prefix = text[max(0,match.start()-55):match.start()]
        if re.search(r"(?:[∈=]|\b(?:interval|array|vector|set to|clipped to|range of))\s*$",prefix,re.I):
            continue
        if match[2] and match[1].strip().isdigit():
            ranges.append((int(match[1]), int(match[2])))
        else:
            for item in re.split(r"[,;]",match[1]):
                ends = re.findall(r"\d+",item)
                if ends:
                    ranges.append((int(ends[0]), int(ends[-1])))
    return tuple(ranges)


def paragraphs(rows):
    group = []
    for row in rows:
        text = row.text
        heading = HEADING.fullmatch(text) or (text.isupper() and len(text.split()) < 10 and not BRACKETS.search(text))
        if group:
            prev = group[-1]
            height = max(1, row.box[3]-row.box[1])
            new_block = (prev.page,prev.block) != (row.page,row.block)
            # Blank space separates paragraphs, captions and table rows. A wrapped line
            # may continue across a column/page even when its block number changes.
            gap = row.box[1]-prev.box[3] if row.page == prev.page else 0
            separate = new_block and (gap > height*.75 or
                       (row.page == prev.page and abs(row.box[1]-prev.box[1]) < height*.3 and
                        abs(row.box[0]-prev.box[0]) > 5*height))
            if heading or separate:
                yield group
                group = []
        if not heading:
            group.append(row)
    if group:
        yield group


def spans(text):
    start = 0
    for end in re.finditer(r'''[.!?。！？]+(?:["”’)\]]+)?(?=\s|$)''', text):
        if end[0] == "." and ABBREVIATION.search(text[max(start,end.start()-12):end.end()]):
            continue
        yield start, end.end()
        start = end.end()
    if start < len(text):
        yield start, len(text)


def sentence_candidates(rows):
    sentences = []
    for group in paragraphs(rows):
        pieces, offsets, length = [], [], 0
        for i, row in enumerate(group):
            part = row.text
            if i+1 < len(group) and part.endswith(("-", "\u00ad")) and group[i+1].text[:1].islower():
                # Common compounds keep their printed hyphen; discretionary wraps join words.
                if not re.search(r"\b(?:self|cross|non|low|high|multi|pre|fine|bit|task|end-to)-$",part,re.I):
                    part = part[:-1]
            else:
                part += " "
            offsets.append(length)
            pieces.append(part)
            length += len(part)
        paragraph = "".join(pieces).rstrip()
        for start, stop in spans(paragraph):
            while start < stop and paragraph[start].isspace():
                start += 1
            text = paragraph[start:stop]
            numbers = numeric_ranges(text)
            if not numbers and not YEAR.search(text):
                continue
            # Table cells containing a model name and reference are not prose sentences.
            if len(re.findall(r"[^\W\d_]{2,}", text)) < 3 or not re.search(r"[.!?。！？][)”’\"\]]*$",text):
                continue
            lines = []
            for i in range(bisect_right(offsets,start)-1, bisect_right(offsets,stop-1)):
                row = group[i]
                boxes = [b for b in row.boxes[max(0,start-offsets[i]):max(0,stop-offsets[i])] if b]
                if boxes:
                    coords = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                              max(b[2] for b in boxes), max(b[3] for b in boxes)]
                    lines.append([row.page, *(round(v,2) for v in coords)])
            if lines:
                key = hashlib.sha256((repr(lines)+text).encode()).hexdigest()[:20]
                sentences.append(Sentence(text,numbers,lines,key))
    return sentences


def first_author(line):
    part = re.split(r",|\s+and\s+|\s+&\s+|\.\s+\(?(?:19|20)\d{2}",line,1)[0]
    tokens = re.findall(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*",part)
    return tokens[-1] if tokens else ""


def author_year(entry, references, work, bounds):
    first = entry[0].text
    # The bibliography's year can differ from the indexed edition's year.
    years = YEAR.findall(" ".join(row.text for row in entry))
    if not years:
        return None
    surname = first_author(first)
    if not surname:
        return None
    indexed_year = str(work.get("year") or "")
    year = next((y for y in years if y[:4] == indexed_year),years[0])
    # Repeated author/year keys in the bibliography cannot identify a unique work.
    for i, row in enumerate(references):
        if row is entry[0] or first_author(row.text).casefold() != surname.casefold():
            continue
        nearby = bounds(references,i,i)
        if nearby[0] is row and year in YEAR.findall(" ".join(r.text for r in nearby)):
            return None
    names = re.escape(surname)
    if " and " in first or " & " in first:
        second = re.search(r"(?:\band|&)\s+([^,.]+?)(?:\.\s+(?:19|20)|,|$)",first)
        if second:
            family = second[1].strip().split()[-1].rstrip(".")
            names += r"(?:\s+et\s+al\.?|\s+(?:and|&)\s+"+re.escape(family)+r")?"
        else:
            names += r"(?:\s+et\s+al\.?)?"
    else:
        names += r"(?:\s+et\s+al\.?)?"
    return re.compile(r"(?<!\w)"+names+r"\s*,?\s*\(?\s*"+re.escape(year)+r"(?!\w)",re.I)


def cited_sentences(candidates, entry, references, work, digest, bounds):
    marker = re.match(r"^\s*(?:\[\s*(\d+)\s*\]|(\d{1,3})[.)]\s)",entry[0].text)
    number = int(marker[1] or marker[2]) if marker else None
    authors = None if marker else author_year(entry,references,work,bounds)
    result = []
    for sentence in candidates:
        if (number is not None and any(lo <= number <= hi for lo,hi in sentence.numbers)
                or authors and authors.search(sentence.text)):
            result.append(dict(id=sentence.key, text=sentence.text, page=sentence.lines[0][0],
                               anchor=dict(pdf=digest, lines=sentence.lines)))
    return result
