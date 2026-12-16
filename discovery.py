"""Next-paper recommendations, user-selected downloads and Obsidian synchronization."""

import concurrent.futures
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid4, uuid5

from i18n import lang, pair, t, use
from league import Invalid, atomic_write, settings, uid
from citations import library_citations
from publication import localized_nodes, localized_record, publication_date, time_axis, verified_publication
from paper_context import open_pdf
from reading_graph import export_graph, research_vault
from scholar import ARXIV, IEEE, WORK, Catalog, same_title, words


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path, value):
    atomic_write(path, json.dumps(value, ensure_ascii=False).encode("utf-8"))


def arxiv_lookup(title):
    params = urlencode({"search_query": 'ti:"' + title.replace('"', ' ') + '"', "max_results": 3})
    with urlopen("https://export.arxiv.org/api/query?" + params, timeout=15) as response:
        root = ET.fromstring(response.read(1_000_000))
    for entry in root.findall("{*}entry"):
        if same_title(entry.findtext("{*}title"), title):
            match = re.fullmatch(r"https?://arxiv\.org/abs/(" + ARXIV + ")", entry.findtext("{*}id") or "")
            if match:
                return match[1]
    return ""


def arxiv_pdf(aid):
    if not re.fullmatch(ARXIV, aid):
        raise Invalid(t("arXiv 식별자를 확인해 주세요.", "Check the arXiv identifier."))
    with urlopen(Request("https://arxiv.org/pdf/" + aid, headers={"User-Agent": "PaperLeague/1.0"}), timeout=60) as response:
        data = response.read(100 * 1024 * 1024 + 1)
    if len(data) > 100 * 1024 * 1024 or not data.startswith(b"%PDF-"):
        raise Invalid(t("arXiv가 100 MB 이하의 유효한 PDF를 반환하지 않았습니다.", "arXiv did not return a valid PDF of 100 MB or less."))
    return data


class Discovery:
    def __init__(self, journal, vault=research_vault):
        self.journal = journal
        self.catalog = Catalog(journal.path / "scholar")
        self.jobs = journal.path / "imports"
        self.vault = vault
        self.lock = threading.RLock()
        self.graph_lock = threading.Lock()
        self.graph_key = None
        self.graph_result = None
        self.graph_expires = 0
        self.bibliography = {}

    @staticmethod
    def bibliography_key(paper):
        return (paper["id"], paper["title"], paper["url"], paper["recommendedWork"], paper["pdf"])

    def with_bibliography(self, state):
        for paper in state["papers"]:
            paper["bibliography"] = self.publication(paper)
        return state

    def publication(self, paper):
        # Serve the latest completed lookup without blocking a timer or a journal write on the network.
        return localized_record(self.bibliography.get(self.bibliography_key(paper)) or verified_publication(paper))

    def sync_graph(self):
        """The graph kept between requests. It holds no text in one language: label codes, and t() text
        that localized_graph() and with_bibliography() word again for each request."""
        with self.graph_lock:
            papers = self.journal.state()["papers"]
            pdf_dir = self.journal.path / "pdf"
            chosen = settings(self.journal.path)
            key = [chosen] + [(self.bibliography_key(p), p["full"],
                               bool(p["pdf"] and (pdf_dir / (p["pdf"] + ".pdf")).is_file())) for p in papers]
            if key == self.graph_key and time.monotonic() < self.graph_expires:
                return self.graph_result
            metadata, warnings = self.resolve_library(papers)
            network = library_citations(papers, metadata, pdf_dir)
            bibliography = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                dates = [pool.submit(publication_date, p, metadata.get(p["id"]), self.journal.path) for p in papers]
                for paper, node, future in zip(papers, network["nodes"], dates):
                    date = node["publication"] = future.result()
                    work = metadata.get(paper["id"]) or {}
                    bibliography[self.bibliography_key(paper)] = verified_publication(paper, work) or dict(
                        date=date.get("date", ""), dateLabel=date.get("source", "").split(" · ")[-1],
                        venue=work.get("venue") or (t("arXiv (프리프린트)", "arXiv (preprint)")
                                                    if (work.get("doi") or "").lower().startswith("10.48550/arxiv.") else ""),
                        affiliations=work.get("affiliations", []),
                        sourceUrl=("https://openalex.org/" + work["id"]) if work.get("id") else "")
            self.bibliography = bibliography
            network["axis"] = time_axis(network["nodes"])
            export = {}
            if chosen.get("obsidianVault"):
                asked = lang()
                use(chosen.get("obsidianLanguage"))  # The notes keep one language, whichever thread refreshes the graph.
                try:
                    export = export_graph(self.vault(chosen["obsidianVault"]), papers, metadata, network["edges"],
                                          localized_nodes(network["nodes"]), str(chosen.get("obsidianFolder") or "Paper League"))
                except (OSError, KeyError, ValueError) as exc:
                    export = dict(error=t(*pair(exc)))
                finally:
                    use(asked)
            self.graph_key = key
            self.graph_result = (dict(export, network=network), metadata, warnings)
            self.graph_expires = time.monotonic() + (600 if warnings or "error" in export else 86400)
            return self.graph_result

    def localized_graph(self):
        """sync_graph() as a response shows it, in the request's language."""
        graph, metadata, warnings = self.sync_graph()
        # Labels are read from the journal on each request: they arrive one by one, long after the graph is cached.
        labels = {p["id"]: p["label"] for p in self.journal.state()["papers"]}
        nodes = [dict(node, label=labels.get(node["id"], "")) for node in localized_nodes(graph["network"]["nodes"])]
        shown = dict(graph, network=dict(graph["network"], nodes=nodes))
        if "error" in graph:
            shown["error"] = t(*pair(graph["error"]))
        return shown, metadata, [t(*pair(warning)) for warning in warnings]

    def resolve_library(self, papers):
        metadata, warnings = {}, []
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            futures = {p["id"]:pool.submit(self.catalog.resolve, p) for p in papers}
            for p in papers:
                try:
                    metadata[p["id"]] = futures[p["id"]].result()
                except Invalid as exc:
                    warnings.append(t(*pair(exc)))
        return metadata, warnings

    def reference_anchor(self, paper, target, digest, mention=None):
        graph, _, _ = self.sync_graph()
        for edge in graph["network"]["edges"]:
            anchor = edge.get("anchor")
            if edge["source"] == paper and edge["target"] == target and anchor and anchor["pdf"] == digest:
                if mention is None:
                    return anchor
                return next((s["anchor"] for s in edge.get("mentions",[]) if s["id"] == mention), None)
        return None

    def graph_worker(self):
        while True:
            try:
                self.sync_graph()
            except (OSError, KeyError, ValueError) as exc:
                logging.warning("Citation graph refresh is waiting: %s", pair(exc)[1])
            time.sleep(30)

    def dashboard(self, pid):
        papers = self.journal.state()["papers"]
        if not any(p["id"] == uid(pid) and p["full"] is not None for p in papers):
            raise Invalid(t("논문 평가를 완료하면 다음 논문을 추천합니다.", "Finish this paper's assessment to get the next recommendation."))
        graph, metadata, warnings = self.localized_graph()
        recent = sorted((p for p in papers if p["full"] is not None), key=lambda p: (p["full"], p["id"]), reverse=True)[:5]
        warnings = warnings + [t(f"‘{p['title']}’의 서지정보를 식별하지 못했습니다.", f"Could not identify the bibliographic record of ‘{p['title']}’.")
                               for p in recent if not metadata.get(p["id"])]
        seeds = [metadata[p["id"]] for p in recent if metadata.get(p["id"])]
        items, errors = self.catalog.recommend(seeds, papers, [w for w in metadata.values() if w])
        # Resolve an incoming click against the saved candidate, even if another tab refreshed.
        for item in items:
            write_json(self.catalog.directory / "recommended" / (item["id"]+".json"),
                       {key: item[key] for key in ("id", "title", "doi", "arxiv")})  # The notes are worded for this request only.
        return dict(items=items, seeds=[s["title"] for s in seeds], graph=graph,
                    warnings=list(dict.fromkeys(warnings + errors)), jobs=self.statuses())

    def statuses(self):
        records = []
        for path in sorted(self.jobs.glob("*/request.json"), key=lambda p:p.stat().st_mtime, reverse=True):
            job = read_json(path)
            if not job:
                continue
            result = read_json(path.with_name("result.json"), {})
            if result.get("attempt") != job["attempt"]:
                status, message = "waiting", (t("구독 기기에서 처리 대기", "Waiting for the machine with publisher access")
                                              if job["route"] == "ieee" else t("PDF 가져오기 대기", "Waiting to fetch the PDF"))
            else:
                # A result saved before messages had an English line is shown as it is.
                status, message = result["status"], t(result["message"], result.get("messageEn") or result["message"])
            records.append(dict(paper=job["paper"], title=job["title"], work=job["work"], route=job["route"],
                                status=status, message=message))
        return records

    def select(self, wid):
        if not isinstance(wid, str) or not re.fullmatch(WORK, wid):
            raise Invalid(t("추천 논문을 다시 선택해 주세요.", "Choose the recommended paper again."))
        item = read_json(self.catalog.directory / "recommended" / (wid+".json"))
        if not item:
            raise Invalid(t("추천 목록을 다시 열어 주세요.", "Reopen the recommendations."))
        with self.lock:
            papers = self.journal.state()["papers"]
            p = next((p for p in papers if p["recommendedWork"] == wid or same_title(p["title"], item["title"])), None)
            pid = p["id"] if p else uuid5(NAMESPACE_URL, "https://openalex.org/"+wid).hex
            if not p:
                url = "https://doi.org/"+item["doi"] if item["doi"] else "https://openalex.org/"+wid
                self.journal.commit(pid, "paper", dict(title=item["title"], url=url, pdf=""))
            if not p or p["recommendedWork"] != wid:
                self.journal.commit(uuid5(NAMESPACE_URL, "paper-league/selection/"+pid+"/"+wid).hex,
                                    "recommended_work", dict(paper=pid, work=wid))
            path = self.jobs / pid / "request.json"
            job = read_json(path)
            if job:
                result = read_json(path.with_name("result.json"), {})
                status = result.get("status") if result.get("attempt") == job["attempt"] else "waiting"
                if status == "done" or (job["route"] == "ieee" and status == "waiting"):
                    return self.statuses()
            ieee = bool(re.fullmatch(IEEE, item["doi"], re.I))
            route = "arxiv" if item["arxiv"] else "ieee" if ieee else "lookup"
            job = dict(paper=pid, work=wid, title=item["title"], doi=item["doi"], arxiv=item["arxiv"],
                       route=route, attempt=uuid4().hex)
            write_json(path, job)
            if p and p["pdf"]:
                self.finish(job, "done", t("서재 PDF 연결됨", "Linked to the PDF in the library"))
            elif route != "ieee":
                try:
                    aid = item["arxiv"] or arxiv_lookup(item["title"])
                    if not aid:
                        self.finish(job, "manual", t("일치하는 arXiv 원문이 없습니다. 서재에서 PDF를 첨부할 수 있습니다.",
                                                     "No matching paper on arXiv. You can attach a PDF in the library."))
                    else:
                        self.attach(job, arxiv_pdf(aid))
                except (OSError, ValueError, ET.ParseError) as exc:
                    self.finish(job, "failed", exc if isinstance(exc, Invalid) else t("arXiv 연결 실패 · 다시 시도해 주세요.", "Could not reach arXiv · try again."))
        return self.statuses()

    def finish(self, job, status, message):
        # The file outlives this request and syncs to other machines, so it keeps the message in both languages.
        ko, en = pair(message)
        write_json(self.jobs / uid(job["paper"]) / "result.json", dict(attempt=job["attempt"], status=status, message=ko, messageEn=en))

    def attach(self, job, data):
        if len(data) > 100 * 1024 * 1024 or not data.startswith(b"%PDF-"):
            raise Invalid(t("가져온 파일이 유효한 PDF인지 확인해 주세요.", "Check that the fetched file is a valid PDF."))
        with tempfile.TemporaryDirectory(prefix="league-check-pdf-") as folder:
            path = Path(folder) / "paper.pdf"
            path.write_bytes(data)
            converter = shutil.which("pdftotext", path=os.pathsep.join([os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin"]))
            if sys.platform == "darwin" and converter:
                result = subprocess.run([converter, "-f", "1", "-l", "1", "-enc", "UTF-8", str(path), "-"],
                                        capture_output=True, timeout=25)
                page = result.stdout.decode("utf-8", errors="replace")
            else:
                with open_pdf(path) as document:
                    page = document[0].get_text("text")
            if "".join(words(job["title"])) not in "".join(words(page)):
                raise Invalid(t("PDF 첫 쪽에서 추천 논문 제목을 확인할 수 없어 첨부를 보류했습니다.",
                                "The recommended paper's title was not found on the first page of the PDF, so it was not attached."))
        key = hashlib.sha256(data).hexdigest()
        target = self.journal.path / "pdf" / (key + ".pdf")
        if not target.exists():
            atomic_write(target, data)
        self.journal.commit(uuid5(NAMESPACE_URL, "paper-league/attach/"+job["paper"]+"/"+key).hex,
                            "paper_attach", dict(paper=job["paper"], pdf=key))
        self.finish(job, "done", t("원문 제목 확인 · PDF 연결 완료", "Title confirmed · PDF attached"))

    def process_ieee(self, job, script):
        doi = job["doi"]
        if not isinstance(doi, str) or not re.fullmatch(IEEE, doi, re.I):
            raise Invalid(t("유효한 IEEE DOI가 필요합니다.", "A valid IEEE DOI is needed."))
        with tempfile.TemporaryDirectory(prefix="league-ieee-") as folder:
            temp = Path(folder)
            key = uid(job["paper"])
            tsv = temp / "selected.tsv"
            tsv.write_text(key+"\t"+doi+"\n", encoding="utf-8")
            env = dict(os.environ)
            env["PATH"] = os.pathsep.join([str(Path.home()/".local/bin"), "/opt/homebrew/bin", "/usr/local/bin", env.get("PATH", "")])
            result = subprocess.run(["/bin/bash", str(script), str(temp), str(tsv)], cwd=temp, env=env,
                                    capture_output=True, timeout=180)
            pdf = temp / (key+".pdf")
            if result.returncode or not pdf.is_file():
                raise Invalid(t("구독 기기에서 IEEE 원문을 받지 못했습니다. 그 기기의 브라우저와 기관 구독 연결을 확인해 주세요.",
                                "The machine with publisher access could not download the IEEE paper. "
                                "Check its browser and its connection to the institutional subscription."))
            self.attach(job, pdf.read_bytes())

    def ieee_worker(self):
        """Download waiting IEEE papers on a machine that has its own script for reaching the publisher."""
        script = Path.home() / ".paper-league" / "fetch-ieee.sh"
        if os.name == "nt" or not script.is_file():
            return
        import fcntl
        # One consumer per machine even when launchers on multiple ports coexist.
        with script.with_name("ieee-worker.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            write_json(self.jobs / "worker.json", dict(started=int(time.time()), worker="fetch-ieee"))
            while True:
                try:
                    for entry in self.statuses():
                        if entry["route"] != "ieee" or entry["status"] != "waiting":
                            continue
                        job = read_json(self.jobs / uid(entry["paper"]) / "request.json")
                        papers = self.journal.state()["papers"]
                        if not any(p["id"] == entry["paper"] and p["recommendedWork"] == job["work"] for p in papers):
                            continue  # Dropbox may deliver the job before its journal events.
                        try:
                            self.process_ieee(job, script)
                        except (OSError, ValueError, subprocess.SubprocessError) as e:
                            self.finish(job, "failed", e if isinstance(e, Invalid) else t(
                                "구독 기기 다운로드 실패 · 다시 시도해 주세요.", "Download on the machine with publisher access failed · try again."))
                        time.sleep(8)
                except (OSError, ValueError, KeyError):
                    pass  # Incomplete Dropbox files can finish syncing on the next pass.
                time.sleep(10)
