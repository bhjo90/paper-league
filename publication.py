"""Publication dates at the precision supplied by the source."""

import calendar
import datetime
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from i18n import pair, t
from league import atomic_write
from paper_context import open_pdf

MONTHS = {name: i for i, name in enumerate(calendar.month_name) if i}
MONTH = "|".join(MONTHS)
with Path(__file__).with_name("bibliography.json").open(encoding="utf-8") as records:
    VERIFIED = {url: {"sourceUrl": url, **entry} for url, entry in json.load(records).items()}


def date_label(code):
    """What a date is the date of. Records and caches store the code, so one cache serves both languages."""
    labels = {
        "conference-start": t("학회 시작일", "Conference start"),
        "online": t("온라인 출판일", "Published online"),
        "published": t("출판일", "Published"),
        "journal-issue": t("저널 게재월", "Journal issue"),
        "journal-month": t("저널 출판월", "Journal publication month"),
        "conference-month": t("학회 발표월", "Conference month"),
        "conference-year": t("학회 발표연도", "Conference year"),
        "proceedings-year": t("논문집 발행연도", "Proceedings year"),
        "oral": t("구두 발표일", "Oral presentation"),
        "poster": t("포스터 발표일", "Poster presentation"),
        "year": t("출판연도", "Publication year"),
    }
    # A Crossref date cached before the codes holds the Korean label itself.
    return labels.get(code) or next((label for label in labels.values() if pair(label)[0] == code), code)


def localized_date(record):
    """A publication_date() record with its source worded in the request's language."""
    if not record:
        return record
    origin, _, code = record["source"].partition(" · ")
    if origin == "verified":
        origin = t("서지 출처", "Verified record")
    return dict(record, source=origin + " · " + date_label(code))


def localized_nodes(nodes):
    return [dict(node, publication=localized_date(node["publication"])) for node in nodes]


def localized_record(record):
    """A bibliography record with its date label, venue and note in the request's language."""
    if not record:
        return record
    shown = dict(record, dateLabel=date_label(record["dateLabel"]))
    for key in ("venue", "affiliationNote"):
        # bibliography.json writes text that differs by language as {"ko": …, "en": …}; a cache keeps text from t().
        if key in record:
            shown[key] = t(record[key]["ko"], record[key]["en"]) if isinstance(record[key], dict) else t(*pair(record[key]))
    return shown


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
        fields = [(record.get("event",{}).get("start"), "conference-start"),
                  (record.get("published-online"), "online"), (record.get("published"), "published"),
                  (record.get("published-print"), "published")]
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
        return date_parts([int(journal[2]),int(journal[1])]), "PDF · journal-month"
    conference = re.search(r"("+MONTH+r")\s+(\d{1,2})\s*[–-]\s*\d{1,2},\s*(\d{4})\s*©",text)
    if conference:
        return date_parts([int(conference[3]),MONTHS[conference[1]],int(conference[2])]), "PDF · conference-start"
    proc = re.search(r"(?:Proc\.|Proceedings of)[^\n]*?\b("+MONTH+r")\s+((?:19|20)\d{2})\b",text)
    if proc:
        return date_parts([int(proc[2]),MONTHS[proc[1]]]), "PDF · conference-month"
    venue = re.search(r"\b(?:ICASSP|INTERSPEECH|WASPAA|NeurIPS|ROCLING)\s+((?:19|20)\d{2})\b",text,re.I)
    if venue:
        return venue[1], "PDF · conference-year"
    return "", ""


def publication_date(paper, work, data_dir):
    verified = verified_publication(paper, work)
    if verified:
        return dict(date=verified["date"], source="verified · " + verified["dateLabel"])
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
            record = dict(date=year,source="OpenAlex · year")
    return record


# Venues whose records spell out a name that researchers write short.
SHORT_VENUES = (
    (r"\bICASSP\b|Acoustics,? Speech,? and Signal Processing", "ICASSP"),
    (r"\bWASPAA\b|Applications of Signal Processing to Audio and Acoustics", "WASPAA"),
    (r"\bNeurIPS\b|Neural Information Processing Systems", "NeurIPS"),
    (r"International Conference on Machine Learning", "ICML"),
    (r"Computer Vision and Pattern Recognition", "CVPR"),
    (r"\bAAAI\b", "AAAI"),
    (r"Transactions on Audio,? Speech,? and Language Processing", "IEEE/ACM TASLP"),
    (r"Transactions on Visualization and Computer Graphics", "IEEE TVCG"),
    (r"Transactions on Machine Learning Research", "TMLR"),
    (r"Journal of the Acoustical Society of America", "JASA"),
    (r"^Proceedings of the IEEE$", "Proc. IEEE"),
)


def short_venue(venue):
    """A venue as written beside a paper's title: its short name, without the year."""
    name = re.sub(r"\s+", " ", re.sub(r"\b(?:19|20)\d{2}\b|논문집|\(USB\)", "", venue or "")).strip()
    for pattern, short in SHORT_VENUES:
        if re.search(pattern, name, re.I):
            return short
    acronym = re.search(r"\(([A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*)*) *\)", name)
    return acronym[1] if acronym else re.sub(r" *\([^)]*\)", "", name).strip()


def time_axis(nodes):
    dates = {n["id"]:n["publication"].get("date","") for n in nodes}
    count = Counter(int(d[:4]) for d in dates.values() if d)
    years = sorted(count)
    # A year with more than three papers is widened by a third of a year per paper, so its papers need
    # fewer lanes. A year with none between two that have papers is a fifth of a year wide.
    widths = {year: max(1, count[year]/3) for year in years}
    starts = {}
    for i,year in enumerate(years):
        starts[year] = 0 if i == 0 else starts[years[i-1]] + widths[years[i-1]] + .2*(year-years[i-1]-1)
    for n in nodes:
        date = dates[n["id"]]
        if date:
            parts = list(map(int,date.split("-")))
            day = datetime.date(*(parts + [1]*(3-len(parts))))
            fraction = (day-datetime.date(day.year,1,1)).days / (366 if calendar.isleap(day.year) else 365)
            n["time"] = starts[day.year]+fraction*widths[day.year]
        else:
            n["time"] = None
    return [{"year":y,"position":starts[y],"width":widths[y]} for y in years]
