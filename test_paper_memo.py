import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import i18n
from league import Journal
from paper_memo import ENGLISH, PaperMemos
from reader import Reader


class AutomaticMemoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.journal = Journal(root / "library")
        self.reader = Reader(self.journal, root / "reader")
        self.worker = PaperMemos(self.reader)
        self.pid = uuid4().hex
        self.pdf = "a" * 64
        self.journal.commit(self.pid, "paper", {"title": "First"})
        self.pdfdir = self.journal.path / "pdf"
        self.pdfdir.mkdir()
        self.addCleanup(i18n.use, "ko")

    def save(self, kind, **fields):
        self.journal.commit(uuid4().hex, kind, dict(paper=self.pid, **fields))

    @patch("paper_memo.codex_turn")
    def test_late_pdf_then_replacement_and_restart(self, turn):
        self.worker.fill_pending()
        self.save("paper_attach", pdf=self.pdf)
        self.worker.fill_pending()
        turn.assert_not_called()
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        turn.return_value = (None, json.dumps({"memo": "첫 줄\n다음 줄", "memoEn": "First line\nnext line"}))
        self.worker.fill_pending()
        self.assertEqual(self.reader.paper(self.pid)["memo"], "첫 줄 다음 줄")
        self.assertEqual(self.reader.paper(self.pid)["memoEn"], "First line next line")
        PaperMemos(self.reader).fill_pending()
        turn.assert_called_once()
        self.save("paper_edit", title="Second", pdf="b" * 64)
        self.save("paper_memo_auto", pdf=self.pdf, memo="늦게 도착한 결과")
        self.assertIsNone(self.reader.paper(self.pid)["memoSource"])
        (self.pdfdir / ("b" * 64 + ".pdf")).touch()
        turn.return_value = (None, json.dumps({"memo": "새 PDF에서 읽은 내용", "memoEn": "Read from the new PDF"}))
        self.worker.fill_pending()
        self.assertEqual(Journal(self.journal.path).state()["papers"][0]["memo"], "새 PDF에서 읽은 내용")

    @patch("paper_memo.codex_turn")
    def test_edit_and_deliberate_clear_win_over_inflight_and_synced_results(self, turn):
        self.save("paper_attach", pdf=self.pdf)
        (self.pdfdir / (self.pdf + ".pdf")).touch()

        def edit_during_generation(*args, **kwargs):
            self.save("paper_memo", memo="직접 작성한 내용")
            return None, json.dumps({"memo": "자동 작성한 내용", "memoEn": "Written automatically"})

        turn.side_effect = edit_during_generation
        self.worker.fill_pending()
        self.assertEqual(self.reader.paper(self.pid)["memo"], "직접 작성한 내용")
        self.save("paper_memo", memo="")
        self.save("paper_edit", title="Replacement", pdf="b" * 64)
        self.save("paper_memo_auto", pdf="b" * 64, memo="다른 기기의 결과")
        p = Journal(self.journal.path).state()["papers"][0]
        self.assertEqual((p["memo"], p["memoSource"]), ("", "manual"))
        self.worker.fill_pending()
        turn.assert_called_once()

    @patch("paper_memo.time.monotonic")
    @patch("paper_memo.codex_turn")
    def test_new_paper_with_pdf_retries_invalid_output(self, turn, now):
        pid = uuid4().hex
        self.journal.commit(pid, "paper", dict(title="With PDF", pdf=self.pdf))
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        turn.side_effect = [
            (None, json.dumps({"memo": "가" * 101, "memoEn": "a"})),
            (None, json.dumps({"memo": "가" * 100, "memoEn": "a" * 160})),
        ]
        now.return_value = 1
        with self.assertLogs(level="WARNING"):
            self.worker.fill_pending()
        self.worker.fill_pending()
        turn.assert_called_once()
        self.assertIsNone(self.reader.paper(pid)["memoSource"])
        now.return_value = 62
        self.worker.fill_pending()
        self.assertEqual(self.reader.paper(pid)["memo"], "가" * 100)

    @patch("paper_memo.codex_turn")
    def test_memo_in_both_languages_and_a_handwritten_memo_as_it_is(self, turn):
        self.save("paper_attach", pdf=self.pdf)
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        turn.return_value = (None, json.dumps({"memo": "잡음에 맞춰 비트를 나눈다", "memoEn": "Allocates bits by noise"}))
        self.worker.fill_pending()
        self.assertEqual(self.journal.state()["papers"][0]["memo"], "잡음에 맞춰 비트를 나눈다")
        i18n.use("en")
        self.assertEqual(self.journal.state()["papers"][0]["memo"], "Allocates bits by noise")
        self.save("paper_memo", memo="직접 고친 메모")
        paper = Journal(self.journal.path).state()["papers"][0]
        self.assertEqual((paper["memo"], paper["memoEn"]), ("직접 고친 메모", ""))

    @patch("paper_memo.codex_turn")
    def test_memo_saved_before_english_replays_and_gets_its_english_line(self, turn):
        self.save("paper_attach", pdf=self.pdf)
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        self.save("paper_memo_auto", pdf=self.pdf, memo="예전 자동 메모")
        old = Journal(self.journal.path).state()
        self.assertEqual((old["warnings"], old["papers"][0]["memo"], old["papers"][0]["memoEn"]), (0, "예전 자동 메모", ""))
        self.save("paper_memo_en", pdf=self.pdf, memo="다른 메모", memoEn="A line for another memo")
        self.assertEqual(self.reader.paper(self.pid)["memoEn"], "")
        turn.return_value = (None, json.dumps({"memoEn": "An old\nautomatic memo"}))
        self.worker.fill_pending()
        self.worker.fill_pending()
        turn.assert_called_once()
        self.assertEqual((turn.call_args.args[-1], turn.call_args.kwargs["instructions"]), ("예전 자동 메모", ENGLISH))
        paper = Journal(self.journal.path).state()["papers"][0]
        self.assertEqual((paper["memo"], paper["memoEn"], paper["memoSource"]), ("예전 자동 메모", "An old automatic memo", "auto"))
        i18n.use("en")
        self.assertEqual(self.journal.state()["papers"][0]["memo"], "An old automatic memo")
        self.save("paper_edit", title="Replaced", pdf="b" * 64)
        self.assertEqual(self.reader.paper(self.pid)["memoEn"], "")

    @patch("paper_memo.codex_turn")
    def test_memo_written_in_korean_gets_an_english_line_and_one_in_english_does_not(self, turn):
        self.save("paper_attach", pdf=self.pdf)
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        self.save("paper_memo", memo="A memo written in English")
        self.worker.fill_pending()
        turn.assert_not_called()
        self.save("paper_memo", memo="직접 쓴 메모")
        turn.return_value = (None, json.dumps({"memoEn": "A memo written by hand"}))
        self.worker.fill_pending()
        self.worker.fill_pending()
        turn.assert_called_once()
        paper = Journal(self.journal.path).state()["papers"][0]
        self.assertEqual((paper["memo"], paper["memoEn"], paper["memoSource"]), ("직접 쓴 메모", "A memo written by hand", "manual"))
        self.save("paper_memo", memo="다시 고친 메모")
        self.assertEqual(self.reader.paper(self.pid)["memoEn"], "")
