import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import i18n
from discovery import Discovery, write_json
from citations import highlighted_pdf, library_citations, reference_view
from league import Invalid, Journal
from reading_graph import export_graph
from publication import date_parts, imprint, localized_date, short_venue, time_axis
from scholar import rank, slim


def work(num):
    return slim({"id": f"https://openalex.org/W{num}", "display_name": f"Audio experiments {num}",
                 "topics": [{"display_name":"Audio coding"}], "keywords":[{"display_name":"Speech"},{"display_name":"Bitrate"}],
                 "citation_normalized_percentile":{"value":.8}, "cited_by_count":20})


class StudyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.j = Journal(self.root / "library")
        self.pid = uuid4().hex
        self.pdf = "1" * 64
        self.j.commit(self.pid, "paper", dict(title="Audio experiments 1", pdf=self.pdf))
        self.vault = self.root / "Notes"
        self.vault.mkdir()
        self.configure(obsidianVault="Notes")
        self.discovery = Discovery(self.j, lambda name:self.vault)
        self.addCleanup(i18n.use, "ko")

    def configure(self, **chosen):
        write_json(self.j.path / "settings.json", chosen)

    def test_new_rubric_in_addition_to_old_reward(self):
        self.j.commit(uuid4().hex, "full", dict(paper=self.pid, note="Original", evidence="Table 2"))
        quiz = uuid4().hex
        self.j.commit(quiz, "study_questions", dict(paper=self.pid, pdf=self.pdf, questions=["a","b","c"]))
        for scores, total, follow in [([7,5,5],47,"Which control?"),([8,8,8],54,"Another?"),([2,2,2],54,"")]:
            self.j.commit(uuid4().hex, "study_grade", dict(paper=self.pid, quiz=quiz, essay="Own words",
                          scores=scores, reasons=["one","two","three"], followup=follow))
            state = Journal(self.j.path).state()
            self.assertEqual(state["xp"],total)
            p = state["papers"][0]
            self.assertEqual(p["first"]["note"],"Original")
            self.assertEqual(p["assessment"]["asked"],"Which control?")
        self.assertEqual(p["assessmentBest"],24)
        self.assertEqual(p["assessment"]["gain"],0)
        self.assertEqual(p["assessment"]["followup"],"")
        with self.assertRaises(Invalid):
            self.j.commit(uuid4().hex,"study_grade",dict(paper=self.pid,quiz=quiz,essay="x",scores=[99,10,10]))

    def test_graph_only_direct_citations_and_user_edits(self):
        a, b = work(1), work(2)
        b["refs"] = [a["id"]]
        other = uuid4().hex
        papers = [dict(id=self.pid,title=a["title"],full=1),dict(id=other,title=b["title"],full=None)]
        meta = {self.pid:a,other:b}
        network = library_citations(papers,meta,self.root)
        self.assertEqual(network["edges"], [dict(source=other,target=self.pid,openAlex=True,page=None)])
        result = export_graph(self.vault,papers,meta,network["edges"])
        self.assertEqual((result["notes"],result["edges"]),(2,1))
        path = next(self.vault.rglob("*.canvas"))
        data = json.loads(path.read_text(encoding="utf8"))
        edge = next(e for e in data["edges"] if e["label"]=="인용")
        self.assertEqual((edge["fromNode"],edge["toNode"]),("pl-"+other,"pl-"+self.pid))
        note = next(self.vault.rglob("*--"+other+".md"))
        with note.open("a",encoding="utf8") as f: f.write("My own comment\n")
        data["nodes"][0]["x"] = 899
        data["edges"].append(dict(edge, id="pl-edge-old-semantic", label="주제 유사"))
        write_json(path,data)
        export_graph(self.vault,papers,meta,network["edges"])
        self.assertIn("My own comment",note.read_text(encoding="utf8"))
        updated = json.loads(path.read_text(encoding="utf8"))
        self.assertEqual(updated["nodes"][0]["x"],899)
        self.assertEqual([e["label"] for e in updated["edges"]],["인용"])

    def test_shelf_uses_verified_edition_and_enriches_new_work_in_background(self):
        dasb = uuid4().hex
        self.j.commit(dasb, "paper", dict(title="DASB", url="https://doi.org/10.48550/arXiv.2406.14294"))
        before = self.discovery.with_bibliography(self.j.state())["papers"]
        self.assertIsNone(before[0]["bibliography"])
        self.assertEqual(before[1]["bibliography"]["date"], "2026-04")
        record = slim({"id":"https://openalex.org/W1", "display_name":before[0]["title"], "publication_year":2024,
                       "primary_location":{"raw_source_name":"Example Symposium"},
                       "authorships":[{"institutions":[{"display_name":"University A"}]},
                                      {"institutions":[{"display_name":"University A"}]},
                                      {"raw_affiliation_strings":["Company B Research"]}]})
        with patch.object(self.discovery.catalog, "resolve", side_effect=lambda p: record if p["id"]==self.pid else None):
            self.discovery.sync_graph()
        state = self.discovery.with_bibliography(self.j.state())
        info = state["papers"][0]["bibliography"]
        self.assertEqual((info["date"], info["venue"], info["affiliations"]),
                         ("2024", "Example Symposium", ["University A","Company B Research"]))
        self.assertIn("TMLR", state["papers"][1]["bibliography"]["venue"])
        state["papers"][0]["title"] = "A different paper"
        self.assertIsNone(self.discovery.with_bibliography(state)["papers"][0]["bibliography"])

    def test_all_shelf_papers_and_late_pdf_without_index_or_vault(self):
        import pymupdf
        cited, body_only, appendix_only = (uuid4().hex for _ in range(3))
        for pid, title in [(cited,"A Study of Variable Bitrates"), (body_only,"Another Experiment With Audio"),
                           (appendix_only,"Three Methods for Coding")]:
            self.j.commit(pid, "paper", dict(title=title))
        with patch.object(self.discovery.catalog, "resolve", side_effect=Invalid("offline")), \
             patch.object(self.discovery, "vault", side_effect=Invalid("offline vault")):
            first = self.discovery.sync_graph()[0]
            self.assertEqual(len(first["network"]["nodes"]), 4)
            self.assertFalse(first["network"]["edges"])
            self.assertIs(self.discovery.sync_graph()[0], first)
            pdfdir = self.j.path / "pdf"
            pdfdir.mkdir()
            with pymupdf.open() as doc:
                page = doc.new_page()
                page.insert_text((40,50), "Another Experiment With Audio.\nReferences\n[1] A Study of Variable Bitrates.\nAppendix A\nThree Methods for Coding.")
                doc.save(pdfdir / (self.pdf + ".pdf"))
            result = self.discovery.sync_graph()[0]
            edge, = result["network"]["edges"]
            self.assertEqual((edge["source"],edge["target"],edge["page"],edge["openAlex"]), (self.pid,cited,1,False))
            self.assertEqual(len(edge["anchor"]["lines"]),1)

    def test_citation_item_spanning_pages_excludes_adjacent_entries(self):
        import pymupdf
        pdf = self.root / (self.pdf + ".pdf")
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((55,600), "References\n[1] Other authors. A different paper.\n[2] A. Author. An Experiment")
            page = doc.new_page()
            page.insert_text((65,60), "in Audio Coding.\nProc. Example, 2026.\n[3] More authors. Another paper.")
            doc.save(pdf)
        other = uuid4().hex
        papers = [dict(id=self.pid, title="Source", pdf=self.pdf), dict(id=other, title="An Experiment in Audio Coding")]
        edge, = library_citations(papers,{},self.root)["edges"]
        anchor = edge["anchor"]
        self.assertEqual([r[0] for r in anchor["lines"]],[1,2,2])
        self.assertTrue(reference_view(pdf,anchor).startswith("page=1&zoom=FitR,"))
        original = pdf.read_bytes()
        with pymupdf.open(stream=highlighted_pdf(pdf,anchor),filetype="pdf") as copy:
            for page, quads in zip(copy,[1,2]):
                annotation, = page.annots()
                self.assertEqual(annotation.type[1],"Highlight")
                self.assertEqual(len(annotation.vertices),4*quads)
        self.assertEqual(original,pdf.read_bytes())

    def test_body_ranges_repeated_sentences_and_exact_glyph_boxes(self):
        import pymupdf
        target = uuid4().hex
        papers = [dict(id=self.pid,title="Source",pdf=self.pdf), dict(id=target,title="Methods for Audio Evaluation")]
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((40,130), "Unrelated text. We compare methods [1]-[3]. Other results follow.")
            page.insert_text((40,180), "We compare methods [2, 7]. The result is consistent.")
            page.insert_text((40,200), "We clip values to the interval [1, 2].")
            doc.new_page().insert_text((40,100), "References\n[1] Other work.\n[2] Doe. Methods for Audio Evaluation.\n[3] Another work.")
            doc.save(self.root / (self.pdf+".pdf"))
            exact = doc[0].search_for("We compare methods [1]-[3].")[0]
        edge, = library_citations(papers,{},self.root)["edges"]
        one,two = edge["mentions"]
        self.assertEqual([one["text"],two["text"]],["We compare methods [1]-[3].","We compare methods [2, 7]."])
        self.assertNotEqual(one["id"],two["id"])
        self.assertEqual(one["anchor"]["lines"],[[1,*(round(v,2) for v in exact)]])
        self.assertEqual(edge["page"],2)

    def test_narrative_author_year_does_not_match_a_different_year(self):
        import pymupdf
        target = uuid4().hex
        papers = [dict(id=self.pid,title="Source",pdf=self.pdf),dict(id=target,title="Methods for Audio Evaluation")]
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((40,120), "Kumar et al. (2021) agree. We use another method (Kumar et al., 2020).")
            page.insert_text((40,230), "References\nRaj Kumar, Alice Smith, and Lee Park. 2020. Methods for Audio Evaluation.")
            doc.save(self.root/(self.pdf+".pdf"))
        edge, = library_citations(papers,{},self.root)["edges"]
        self.assertEqual([s["text"] for s in edge["mentions"]],["We use another method (Kumar et al., 2020)."])

    def test_timeline_preserves_precision_and_compresses_empty_years(self):
        self.assertEqual(date_parts([2026,2]), "2026-02")
        self.assertEqual(date_parts([2026,2,30]), "")
        self.assertEqual(imprint("Published in Example Journal (04/2026)")[0], "2026-04")
        dates=["2000","2010-06","2010-10-20",""]
        nodes=[dict(id=str(i),publication={"date":d}) for i,d in enumerate(dates)]
        axis=time_axis(nodes)
        self.assertEqual([t["year"] for t in axis],[2000,2010])
        self.assertAlmostEqual(axis[1]["position"],1+.2*9)
        self.assertLess(nodes[1]["time"],nodes[2]["time"])
        self.assertIsNone(nodes[3]["time"])
        # Six papers in one year make it two years wide, and the next year starts after it.
        nodes=[dict(id=str(i),publication={"date":d}) for i,d in enumerate(["2025-01-01"]*5+["2025-07-02","2026"])]
        axis=time_axis(nodes)
        self.assertEqual([(t["position"],t["width"]) for t in axis],[(0,2),(2,1)])
        self.assertAlmostEqual(nodes[5]["time"],2*182/365)

    def test_reader_title_shows_the_short_venue_without_its_year(self):
        names = {"IEEE ICASSP 2003 논문집": "ICASSP", "IEEE International Conference on Acoustics Speech and Signal Processing": "ICASSP",
                 "Proceedings of the AAAI Conference on Artificial Intelligence": "AAAI", "neural information processing systems": "NeurIPS",
                 "IEEE Conference on Local Computer Networks (LCN 2010)": "LCN", "ACM International Conference on Multimedia (ACM MM)": "ACM MM",
                 "Interspeech (USB)": "Interspeech", "arXiv (프리프린트)": "arXiv", "ROCLING 2026": "ROCLING", None: ""}
        self.assertEqual({venue: short_venue(venue) for venue in names}, names)

    def test_ranking_excludes_retracted_and_combines_three_signals(self):
        seed, low, high, withdrawn = [work(n) for n in range(4)]
        high["refs"] = [seed["id"]]
        high["abstract"] = "We evaluated a benchmark dataset with a 10% increase."
        high.update(venueType="journal",version="publishedVersion")
        low["percentile"] = .10
        withdrawn["excluded"] = True
        result = rank([seed],[low,withdrawn,high])
        self.assertEqual([r["id"] for r in result],[high["id"],low["id"]])
        r = result[0]
        self.assertEqual(r["total"],round(r["relevance"]+r["influence"]+r["merit"],1))

    def test_windows_choice_queues_one_ieee_work_and_mac_uses_its_skill(self):
        w = work(12)
        w["doi"] = "10.1109/example.12"
        write_json(self.discovery.catalog.directory/"recommended"/"W12.json",w)
        with patch.object(self.discovery, "sync_graph"):
            first = self.discovery.select("W12")
            again = self.discovery.select("W12")
        self.assertEqual(first,again)
        self.assertEqual(first[0]["route"],"ieee")
        self.assertEqual(first[0]["status"],"waiting")
        job = json.loads(next(self.discovery.jobs.glob("*/request.json")).read_text(encoding="utf8"))
        def run_skill(args, **kwargs):
            self.assertEqual(args[:2],["/bin/bash",str(Path("/local/ieee-pdf/fetch_ieee.sh"))])
            self.assertEqual(Path(args[3]).read_text(encoding="utf8"),job["paper"]+"\t"+w["doi"]+"\n")
            (Path(args[2])/(job["paper"]+".pdf")).write_bytes(b"%PDF-test")
            return type("Finished",(),dict(returncode=0))()
        with patch("discovery.subprocess.run",side_effect=run_skill), patch.object(self.discovery,"attach") as attach:
            self.discovery.process_ieee(job,Path("/local/ieee-pdf/fetch_ieee.sh"))
            attach.assert_called_once_with(job,b"%PDF-test")

    def test_obsidian_is_off_until_a_vault_is_named(self):
        (self.j.path / "settings.json").unlink()
        with patch.object(self.discovery.catalog, "resolve", return_value=None), \
             patch.object(self.discovery, "vault", side_effect=AssertionError("looked for a vault")):
            graph = self.discovery.sync_graph()[0]
        self.assertEqual(set(graph), {"network"})
        self.assertFalse(list(self.vault.iterdir()))
        with patch.object(self.discovery.catalog, "resolve", return_value=None):
            self.configure(obsidianVault="Notes")
            self.assertTrue(self.discovery.sync_graph()[0]["url"].startswith("obsidian://open?vault=Notes&file=Paper%20League%2F"))
            self.configure(obsidianVault="Notes", obsidianFolder="Reading", obsidianLanguage="en")
            i18n.use("ko")
            self.discovery.sync_graph()
        self.assertEqual(i18n.lang(), "ko")
        self.assertTrue((self.vault / "Paper League" / "논문 연결.canvas").is_file())
        self.assertTrue((self.vault / "Reading" / "Paper links.canvas").is_file())
        self.assertIn("Status · to read", next((self.vault / "Reading").glob("*.md")).read_text(encoding="utf8"))

    def test_shelf_and_graph_labels_follow_each_request_from_one_cache(self):
        waspaa, preprint = uuid4().hex, uuid4().hex
        self.j.commit(waspaa, "paper", dict(title="Verified", url="https://doi.org/10.1109/WASPAA66052.2025.11230960"))
        self.j.commit(preprint, "paper", dict(title="Preprint", url="https://doi.org/10.48550/arXiv.2501.00001"))
        record = slim({"id":"https://openalex.org/W7", "display_name":"Preprint", "publication_year":2025,
                       "doi":"https://doi.org/10.48550/arXiv.2501.00001"})
        i18n.use("en")
        with patch.object(self.discovery.catalog, "resolve", side_effect=lambda p: record if p["id"]==preprint else None):
            first = self.discovery.sync_graph()
            def shown():
                papers = {p["id"]: p["bibliography"] for p in self.discovery.with_bibliography(self.j.state())["papers"]}
                nodes = {n["id"]: n["publication"] for n in self.discovery.localized_graph()[0]["network"]["nodes"]}
                return (papers[waspaa]["dateLabel"], nodes[waspaa]["source"], papers[preprint]["dateLabel"],
                        papers[preprint]["venue"], nodes[preprint]["source"])
            self.assertEqual(shown(), ("Conference start", "Verified record · Conference start", "Publication year",
                                       "arXiv (preprint)", "OpenAlex · Publication year"))
            i18n.use("ko")
            self.assertEqual(shown(), ("학회 시작일", "서지 출처 · 학회 시작일", "출판연도", "arXiv (프리프린트)", "OpenAlex · 출판연도"))
            self.assertIs(self.discovery.sync_graph(), first)
        self.assertEqual(localized_date(dict(date="2020", source="Crossref · 온라인 출판일"))["source"], "Crossref · 온라인 출판일")
        i18n.use("en")
        self.assertEqual(localized_date(dict(date="2020", source="Crossref · 온라인 출판일"))["source"], "Crossref · Published online")
        note = self.discovery.with_bibliography(dict(papers=[dict(
            id="", title="", url="https://doi.org/10.48550/arxiv.2406.14294", recommendedWork=None, pdf="")]))["papers"][0]["bibliography"]
        self.assertTrue(note["affiliationNote"].startswith("The paper also lists Microsoft"))

    def test_import_status_is_saved_in_both_languages(self):
        w = work(13)
        write_json(self.discovery.catalog.directory/"recommended"/"W13.json",w)
        i18n.use("en")
        with patch("discovery.arxiv_lookup", return_value=""):
            self.assertIn("No matching paper on arXiv", self.discovery.select("W13")[0]["message"])
        i18n.use("ko")
        status, = self.discovery.statuses()
        self.assertEqual((status["status"], status["message"]), ("manual", "일치하는 arXiv 원문이 없습니다. 서재에서 PDF를 첨부할 수 있습니다."))
        path = next(self.discovery.jobs.glob("*/result.json"))
        write_json(path, {k: v for k, v in json.loads(path.read_text(encoding="utf8")).items() if k != "messageEn"})
        i18n.use("en")
        self.assertEqual(self.discovery.statuses()[0]["message"], status["message"])

    def test_ieee_worker_needs_this_machines_own_script(self):
        with patch("discovery.Path.home", return_value=self.root):
            self.discovery.ieee_worker()
        self.assertFalse(self.discovery.jobs.exists())
