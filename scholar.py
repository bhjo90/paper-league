"""Resolve public scholarly metadata, rank candidates and explain graph edges."""

import concurrent.futures
import datetime
import hashlib
import json
import math
import os
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from i18n import pair, t
from league import Invalid, atomic_write

ARXIV = r"(?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-z0-9.\-]+/[0-9]{7})(?:v[0-9]+)?"
WORK = r"W[0-9]+"
IEEE = r"10\.1109/[a-zA-Z0-9._()/:;-]+"
FIELDS = ("id,display_name,doi,ids,publication_year,cited_by_count,citation_normalized_percentile,primary_location,"
          "locations,abstract_inverted_index,referenced_works,related_works,topics,keywords,type,study_designs,"
          "reviewed_by_count,is_retracted,is_paratext,authorships")
STOP = set("a an and as at by for from in into is it of on or the to with using new study studies based approach method research analysis".split())


def words(text):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())


def same_title(a, b):
    return bool(a and b and "".join(words(a)) == "".join(words(b)))


def work_id(url):
    wid = (url or "").rsplit("/", 1)[-1]
    return wid if re.fullmatch(WORK, wid) else ""


def slim(w):
    loc = w.get("primary_location") or {}
    source = loc.get("source") or {}
    abstract = sorted((pos, word) for word, positions in (w.get("abstract_inverted_index") or {}).items() for pos in positions)
    arxiv = ""
    urls = [(w.get("ids") or {}).get("arxiv", ""), w.get("doi") or ""]
    for item in w.get("locations") or []:
        urls.extend([item.get("landing_page_url") or "", item.get("pdf_url") or ""])
    for url in urls:
        match = re.search(r"(?:arxiv\.org/(?:abs|pdf)/|10\.48550/arxiv\.)(" + ARXIV + r")(?:\.pdf)?(?:$|[?#])", url or "", re.I)
        if match:
            arxiv = match[1]
            break
    def names(field):
        return [x["display_name"] for x in w.get(field) or [] if x.get("display_name")]
    affiliations = []
    for author in w.get("authorships") or []:
        institutions = [i["display_name"] for i in author.get("institutions") or [] if i.get("display_name")]
        affiliations.extend(institutions or author.get("raw_affiliation_strings") or [])
    return dict(id=work_id(w["id"]), title=w.get("display_name") or "", doi=(w.get("doi") or "").removeprefix("https://doi.org/"),
                arxiv=arxiv, year=w.get("publication_year"), citations=w.get("cited_by_count") or 0,
                percentile=(w.get("citation_normalized_percentile") or {}).get("value"),
                venue=source.get("display_name") or loc.get("raw_source_name") or "", venueType=source.get("type"), version=loc.get("version"),
                affiliations=list(dict.fromkeys(name.strip() for name in affiliations if name and name.strip())),
                reviews=w.get("reviewed_by_count") or 0, designs=names("study_designs"), topics=names("topics"),
                keywords=names("keywords"), abstract=" ".join(word for _, word in abstract)[:4500],
                refs=[work_id(x) for x in w.get("referenced_works") or []], related=[work_id(x) for x in w.get("related_works") or []],
                author=next(((a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []), ""),
                excluded=bool(w.get("is_retracted") or w.get("is_paratext")))


def shared(a, b, key):
    right = set(b[key])
    return [x for x in a[key] if x in right]


def relevance(a, b):
    keywords = shared(a, b, "keywords")
    topics = shared(a, b, "topics")
    terms_a, terms_b = [set(words(w["title"])) - STOP for w in (a, b)]
    overlap = len(terms_a & terms_b) / max(1, min(len(terms_a), len(terms_b)))
    direct = a["id"] in b["refs"] or b["id"] in a["refs"]
    related = b["id"] in a["related"] or a["id"] in b["related"]
    score = min(1, .30 * direct + .22 * related + .20 * bool(topics) + min(.30, .10 * len(keywords)) + .32 * overlap)
    labels = keywords[:2] or topics[:1] or sorted(terms_a & terms_b)[:2]
    reasons = []
    if direct:
        reasons.append(t("직접 인용 관계", "Direct citation"))
    if labels:
        reasons.append(t("공통 주제 ", "Shared topics: ") + ", ".join(labels))
    if related:
        reasons.append(t("OpenAlex 관련 연구", "Related work in OpenAlex"))
    return score, reasons


def merit(w):
    # Only observable scholarly signals. A published venue alone does not establish peer review.
    published = w["version"] == "publishedVersion" and w["venueType"] in ("journal", "conference")
    publication = 6 if w["reviews"] else 4 if published else 0
    abstract = w["abstract"].lower()
    method = bool(w["designs"]) or bool(re.search(r"\b(method|experiment|dataset|cohort|protocol|model|theorem|algorithm|survey|framework)\w*\b", abstract))
    evaluation = bool(re.search(r"\b(compar|baseline|evaluat|benchmark|ablation|experiment|proof|validat|confidence interval|meta-analysis)\w*\b", abstract))
    quantitative = bool(re.search(r"\d+(?:\.\d+)?\s*(?:%|db\b|participants|samples|datasets)", abstract))
    points = publication + 7 * method + 5 * evaluation + 2 * quantitative
    notes = []
    if publication:
        notes.append(t("심사 기록 확인", "review record found") if w["reviews"]
                     else t("학술지·학회 출판본 확인", "published in a journal or at a conference"))
    if method:
        notes.append(t("연구 설계·방법 기술", "describes the study design or method"))
    if evaluation:
        notes.append(t("검증·비교 기술", "describes validation or comparison"))
    if quantitative:
        notes.append(t("정량 결과 기술", "reports quantitative results"))
    if not w["reviews"]:
        notes.append(t("개별 심사 기록 미확인", "no review record of its own found"))
    if not abstract:
        notes.append(t("초록 미제공", "no abstract available"))
    return points, ", ".join(notes)


def rank(seeds, candidates):
    ranked = []
    for w in candidates:
        matches = sorted(((relevance(s, w), s) for s in seeds), key=lambda pair: pair[0][0], reverse=True)
        if not matches or not matches[0][0][0] or w["excluded"]:
            continue
        closest, seed = matches[0]
        # The strongest match anchors the recommendation; the remaining reading history also contributes.
        rel = round(50 * (.8 * closest[0] + .2 * sum(m[0][0] for m in matches) / len(matches)), 1)
        percentile = w["percentile"]
        if isinstance(percentile, (float, int)):
            cite = round(30 * min(1, max(0, percentile)), 1)
            cite_note = t(f"분야·연도 보정 인용 백분위 {percentile * 100:.0f}",
                          f"citation percentile {percentile * 100:.0f}, normalized by field and year")
        else:
            age = max(1, datetime.date.today().year - (w["year"] or datetime.date.today().year) + 1)
            cite = round(30 * min(1, math.log1p(w["citations"] / age) / math.log(51)), 1)
            cite_note = t("분야 백분위 미제공 · 연평균 인용으로 추정", "no field percentile · estimated from citations per year")
        quality, quality_note = merit(w)
        ranked.append(dict(id=w["id"], title=w["title"], doi=w["doi"], arxiv=w["arxiv"], year=w["year"], venue=w["venue"],
                           author=w["author"], citations=w["citations"], relevance=rel, influence=cite, merit=quality,
                           total=round(rel+cite+quality, 1), source=seed["title"], reason=" · ".join(closest[1]),
                           citationNote=cite_note, qualityNote=quality_note))
    return sorted(ranked, key=lambda w: (-w["total"], -w["relevance"], w["id"]))


class Catalog:
    def __init__(self, directory):
        self.directory = Path(directory)

    def fetch(self, path="", **params):
        params["select"] = FIELDS
        query = urlencode(params)
        key = hashlib.sha256((path + "?" + query).encode()).hexdigest()
        cache = self.directory / "queries" / (key + ".json")
        old = None
        try:
            old = json.loads(cache.read_text(encoding="utf-8"))
            if time.time() - cache.stat().st_mtime < 86400 and all("affiliations" in w for w in old):
                return old
        except (OSError, ValueError):
            pass
        token = os.environ.get("OPENALEX_API_KEY")
        if token:
            query += "&api_key=" + quote(token, safe="")
        url = "https://api.openalex.org/works" + path + "?" + query
        try:
            with urlopen(Request(url, headers={"User-Agent": "PaperLeague/1.0"}), timeout=15) as response:
                raw = json.load(response)
            records = [slim(w) for w in (raw["results"] if "results" in raw else [raw])]
        except (OSError, ValueError, KeyError) as exc:
            if old is not None:
                return old
            raise Invalid(t("OpenAlex 서지정보를 불러오지 못했습니다. 연결 또는 조회 한도를 확인하고 다시 시도해 주세요.",
                            "Could not load bibliographic data from OpenAlex. Check the connection or the query limit, then try again.")) from exc
        atomic_write(cache, json.dumps(records, ensure_ascii=False).encode())
        for w in records:
            if w["id"]:
                atomic_write(self.directory / "works" / (w["id"]+".json"), json.dumps(w, ensure_ascii=False).encode())
        return records

    def known(self, wid):
        if not re.fullmatch(WORK, wid):
            raise Invalid(t("논문 식별자를 확인해 주세요.", "Check the paper identifier."))
        try:
            saved = json.loads((self.directory / "works" / (wid + ".json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return self.fetch("/" + wid)[0]
        if "affiliations" in saved:
            return saved
        try:
            return self.fetch("/" + wid)[0]
        except Invalid:
            return saved

    def resolve(self, paper):
        if paper.get("recommendedWork"):
            return self.known(paper["recommendedWork"])
        doi = re.fullmatch(r"https?://(?:dx\.)?doi\.org/(10\.[^?#\s]+)", paper["url"], re.I)
        if doi:
            hits = self.fetch(filter="doi:" + doi[1], per_page=1)
            if hits:
                return hits[0]
        hits = self.fetch(search=paper["title"], per_page=5)
        exact = [w for w in hits if same_title(w["title"], paper["title"])]
        if len(exact) == 1:
            return exact[0]
        # A title shared by a preprint and its published version can refer to the same arXiv work.
        if exact and exact[0]["arxiv"] and all(w["arxiv"] == exact[0]["arxiv"] for w in exact):
            return max(exact, key=lambda w: w["citations"])
        return None

    def recommend(self, seeds, papers, identified=()):
        if not seeds:
            return [], []
        ids = list(dict.fromkeys(i for s in seeds for i in s["related"] + s["refs"][:40] if i))
        queries = [dict(filter="openalex_id:" + "|".join(ids[i:i+40]), per_page=40) for i in range(0, len(ids), 40)]
        queries.extend(dict(filter="cites:"+s["id"], sort="cited_by_count:desc", per_page=15) for s in seeds)
        pool, warnings = {}, []
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            for job in [executor.submit(self.fetch, **q) for q in queries]:
                try:
                    pool.update((w["id"], w) for w in job.result())
                except Invalid as exc:
                    warnings.append(t(*pair(exc)))  # Raised in a pool thread, which has no request language.
        seen_titles = {"".join(words(p["title"])) for p in papers}
        known = list(identified) or seeds
        seen_ids = {p.get("recommendedWork") for p in papers} | {s["id"] for s in known}
        seen_dois = {p["url"].lower().removeprefix("https://doi.org/") for p in papers}
        seen_dois.update(w["doi"].lower() for w in known if w["doi"])
        seen_arxiv = {re.sub(r"v\d+$", "", s["arxiv"]) for s in known if s["arxiv"]}
        result = []
        for w in rank(seeds, pool.values()):
            title = "".join(words(w["title"]))
            arxiv = re.sub(r"v\d+$", "", w["arxiv"])
            if w["id"] in seen_ids or title in seen_titles or (w["doi"] and w["doi"].lower() in seen_dois) or (arxiv and arxiv in seen_arxiv):
                continue
            result.append(w)
            seen_titles.add(title)
            seen_dois.add(w["doi"].lower())
            seen_arxiv.add(arxiv)
            if len(result) == 3:
                break
        return result, list(dict.fromkeys(warnings))
