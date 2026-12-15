import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from league import Journal
from paper_memo import PaperMemos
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

    def save(self, kind, **fields):
        self.journal.commit(uuid4().hex, kind, dict(paper=self.pid, **fields))

    @patch("paper_memo.codex_turn")
    def test_late_pdf_then_replacement_and_restart(self, turn):
        self.worker.fill_pending()
        self.save("paper_attach", pdf=self.pdf)
        self.worker.fill_pending()
        turn.assert_not_called()
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        turn.return_value = (None, json.dumps({"memo": "첫 줄\n다음 줄"}))
        self.worker.fill_pending()
        self.assertEqual(self.reader.paper(self.pid)["memo"], "첫 줄 다음 줄")
        PaperMemos(self.reader).fill_pending()
        turn.assert_called_once()
        self.save("paper_edit", title="Second", pdf="b" * 64)
        self.save("paper_memo_auto", pdf=self.pdf, memo="늦게 도착한 결과")
        self.assertIsNone(self.reader.paper(self.pid)["memoSource"])
        (self.pdfdir / ("b" * 64 + ".pdf")).touch()
        turn.return_value = (None, json.dumps({"memo": "새 PDF에서 읽은 내용"}))
        self.worker.fill_pending()
        self.assertEqual(Journal(self.journal.path).state()["papers"][0]["memo"], "새 PDF에서 읽은 내용")

    @patch("paper_memo.codex_turn")
    def test_edit_and_deliberate_clear_win_over_inflight_and_synced_results(self, turn):
        self.save("paper_attach", pdf=self.pdf)
        (self.pdfdir / (self.pdf + ".pdf")).touch()

        def edit_during_generation(*args, **kwargs):
            self.save("paper_memo", memo="직접 작성한 내용")
            return None, json.dumps({"memo": "자동 작성한 내용"})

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
            (None, json.dumps({"memo": "가" * 101})),
            (None, json.dumps({"memo": "가" * 100})),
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
