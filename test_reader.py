import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from league import Invalid, Journal
from reader import Reader


class ReaderConversationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.journal = Journal(root / "library")
        self.reader = Reader(self.journal, root / "reader")
        catalog = patch("reader.model_catalog", return_value=[
            dict(id="one", name="One", efforts=["low", "medium"], defaultEffort="low"),
            dict(id="two", name="Two", efforts=["high"], defaultEffort="high"),
        ])
        catalog.start()
        self.addCleanup(catalog.stop)
        self.paper, self.chat = uuid4().hex, uuid4().hex
        self.pdf = "a" * 64
        self.journal.commit(self.paper, "paper", {"title": "One", "pdf": self.pdf})

    def ask(self, question, **changes):
        data = dict(id=uuid4().hex, paper=self.paper, pdf=self.pdf, chat=self.chat, question=question)
        return self.reader.ask(dict(data, **changes))

    @patch("reader.codex_turn")
    def test_retry_resume_and_reopen(self, model):
        model.return_value = (str(uuid4()), "[PDF 2쪽]")
        turn = uuid4().hex
        self.ask("first", id=turn)
        self.ask("first", id=turn)
        self.assertEqual(model.call_count, 1)
        self.reader = Reader(self.journal, self.reader.folder)
        state = self.ask("follow-up")
        self.assertEqual(model.call_args.args[-2], model.return_value[0])
        self.assertEqual([t["question"] for t in state["turns"]], ["first", "follow-up"])
        self.ask("other question", chat=uuid4().hex)
        self.assertIsNone(model.call_args.args[-2])
        self.assertEqual(len(self.reader.snapshot(self.reader.paper(self.paper), self.chat)["turns"]), 2)

    @patch("reader.codex_turn", return_value=(str(uuid4()), "answer"))
    def test_paper_and_pdf_isolation(self, model):
        self.ask("first")
        other = uuid4().hex
        self.journal.commit(other, "paper", {"title": "Two", "pdf": self.pdf})
        with self.assertRaises(Invalid):
            self.ask("wrong paper", paper=other)
        new_pdf = "b" * 64
        self.journal.commit(uuid4().hex, "paper_edit", dict(paper=self.paper, title="One", pdf=new_pdf))
        self.assertFalse(self.reader.snapshot(self.reader.paper(self.paper), self.chat)["turns"])
        with self.assertRaises(Invalid):
            self.ask("stale PDF")
        with self.assertRaises(Invalid):
            self.ask("wrong chat", pdf=new_pdf)
        self.assertEqual(model.call_count, 1)

    @patch("reader.codex_turn")
    def test_failure_can_be_retried_and_busy_chat_is_serial(self, model):
        def overlap(*args, **kwargs):
            with self.assertRaisesRegex(Invalid, "앞선 질문"):
                self.ask("too soon")
            raise Invalid("연결 실패")
        model.side_effect = overlap
        self.assertEqual(self.ask("one")["turns"][0]["error"], "연결 실패")
        model.side_effect = None
        model.return_value = (str(uuid4()), "success")
        self.assertEqual(self.ask("retry")["turns"][-1]["answer"], "success")

    @patch("reader.codex_turn", return_value=(str(uuid4()), "answer"))
    def test_switch_model_on_resume_and_validate_effort(self, run):
        turn = uuid4().hex
        self.ask("first", id=turn, model="one", effort="medium")
        with self.assertRaises(Invalid):
            self.ask("first", id=turn, model="two", effort="high")
        for model, effort in [("two", "medium"), ("unknown", "high"), ("", "high")]:
            with self.assertRaises(Invalid):
                self.ask("invalid selection", model=model, effort=effort)
        state = self.ask("second", model="two", effort="high")
        self.assertEqual([c.kwargs for c in run.call_args_list], [
            dict(model="one", effort="medium"), dict(model="two", effort="high")])
        self.assertEqual(run.call_args.args[-2], run.return_value[0])
        self.assertEqual([(t["model"], t["effort"]) for t in state["turns"]], [("one", "medium"), ("two", "high")])

    def test_preexisting_turns_survive_settings_migration(self):
        folder = self.reader.folder / "old"
        folder.mkdir()
        with closing(sqlite3.connect(folder / "reader.sqlite3")) as db, db:
            db.execute("CREATE TABLE turns (seq INTEGER PRIMARY KEY, id TEXT UNIQUE, chat TEXT, question TEXT, started REAL, answer TEXT, error TEXT)")
            db.execute("INSERT INTO turns(chat,question,answer) VALUES('chat','first','old answer')")
        updated = Reader(self.journal, folder)
        with updated.database() as db:
            row = db.execute("SELECT answer,model,effort FROM turns").fetchone()
        self.assertEqual(tuple(row), ("old answer", "", ""))
