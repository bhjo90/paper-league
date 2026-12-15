"""Publication dates at the precision supplied by the source."""

import calendar
import datetime
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from league import atomic_write
from paper_context import open_pdf

MONTHS = {name: i for i, name in enumerate(calendar.month_name) if i}
MONTH = "|".join(MONTHS)
with Path(__file__).with_name("bibliography.json").open(encoding="utf-8") as records:
    VERIFIED = {url: {"sourceUrl": url, **entry} for url, entry in json.load(records).items()}


def verified_publication(paper, work=None):
    url = (paper.get("url") or "").strip().split("#")[0].rstrip("/").lower()
    url = re.sub(r"^https?://(?:dx\.)?doi\.org/", "https://doi.org/", url)
    doi = (work or {}).get("doi") or ""
    return VERIFIED.get(url) or VERIFIED.get("https://doi.org/" + doi.lower())


def date_parts(parts):
    if not isinstance(parts, list) or not 1 <= len(parts) <= 3 or not all(type(n) is int for n in parts):
        return ""
    try:
        value = datetime.date(*(parts + [1]*(3-len(parts))))
    except ValueError:
        return ""
    return value.isoformat()[:(4,7,10)[len(parts)-1]]


def crossref_date(doi, cache):
    file = cache/"dates"/(hashlib.sha256(doi.lower().encode()).hexdigest()+".json")
    saved = None
    try:
        saved = json.loads(file.read_text(encoding="utf-8"))
        if time.time()-file.stat().st_mtime < 30*86400:
            return saved
    except (OSError,ValueError):
        pass
    try:
        url = "https://api.crossref.org/works/"+quote(doi,safe="/")
        with urlopen(Request(url,headers={"User-Agent":"PaperLeague/1.0"}), timeout=6) as response:
            record = json.load(response)["message"]
        result = {}
        fields = [(record.get("event",{}).get("start"), "학회 시작일"),
                  (record.get("published-online"), "온라인 출판일"), (record.get("published"), "출판일"),
                  (record.get("published-print"), "출판일")]
        for raw,label in fields:
            date = date_parts(((raw or {}).get("date-parts") or [[]])[0])
            if date:
                result = dict(date=date,source="Crossref · "+label)
                break
    except HTTPError as exc:
        if exc.code != 404:
            return saved or {}
        result = {}
    except (OSError, ValueError, KeyError):
        return saved or {}
    atomic_write(file,json.dumps(result).encode())
    return result


def imprint(text):
    journal = re.search(r"Published in [^\n]+\((\d{1,2})/(\d{4})\)",text,re.I)
    if journal:
        return date_parts([int(journal[2]),int(journal[1])]), "PDF · 저널 출판월"
    conference = re.search(r"("+MONTH+r")\s+(\d{1,2})\s*[–-]\s*\d{1,2},\s*(\d{4})\s*©",text)
    if conference:
        return date_parts([int(conference[3]),MONTHS[conference[1]],int(conference[2])]), "PDF · 학회 시작일"
    proc = re.search(r"(?:Proc\.|Proceedings of)[^\n]*?\b("+MONTH+r")\s+((?:19|20)\d{2})\b",text)
    if proc:
        return date_parts([int(proc[2]),MONTHS[proc[1]]]), "PDF · 학회 발표월"
    venue = re.search(r"\b(?:ICASSP|INTERSPEECH|WASPAA|NeurIPS|ROCLING)\s+((?:19|20)\d{2})\b",text,re.I)
    if venue:
        return venue[1], "PDF · 학회 발표연도"
    return "", ""


def publication_date(paper, work, data_dir):
    verified = verified_publication(paper, work)
    if verified:
        return dict(date=verified["date"], source="서지 출처 · " + verified["dateLabel"])
    work = work or {}
    doi = work.get("doi") or re.sub(r"^https?://(?:dx\.)?doi\.org/", "",paper.get("url",""),flags=re.I)
    record = {}
    if re.fullmatch(r"10\.\d{4,9}/\S+",doi,re.I) and not doi.lower().startswith("10.48550/arxiv."):
        record = crossref_date(doi,data_dir/"scholar")
    if len(record.get("date","")) < 7 and paper.get("pdf"):
        try:
            with open_pdf(data_dir/"pdf"/(paper["pdf"]+".pdf")) as doc:
                printed, source = imprint(doc[0].get_text())
            if printed and (not record or (printed.startswith(record["date"]) and len(printed)>len(record["date"]))):
                record = dict(date=printed,source=source)
        except (OSError, ValueError, RuntimeError):
            pass
    if not record and work.get("year"):
        year = date_parts([work["year"]])
        if year:
            record = dict(date=year,source="OpenAlex · 출판연도")
    return record


def time_axis(nodes):
    dates = {n["id"]:n["publication"].get("date","") for n in nodes}
    years = sorted({int(d[:4]) for d in dates.values() if d})
    starts = {}
    for i,year in enumerate(years):
        starts[year] = 0 if i == 0 else starts[years[i-1]] + 1 + .2*(year-years[i-1]-1)
    for n in nodes:
        date = dates[n["id"]]
        if date:
            parts = list(map(int,date.split("-")))
            day = datetime.date(*(parts + [1]*(3-len(parts))))
            fraction = (day-datetime.date(day.year,1,1)).days / (366 if calendar.isleap(day.year) else 365)
            n["time"] = starts[day.year]+fraction
        else:
            n["time"] = None
    return [{"year":y,"position":starts[y]} for y in years]
