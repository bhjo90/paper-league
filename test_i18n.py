import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import i18n
from arena import Handler, LocalServer
from discovery import Discovery
from i18n import pair, t
from league import Invalid, Journal, required, uid
from reader import Reader


class LanguageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.journal = Journal(self.root / "library")
        self.addCleanup(i18n.use, "ko")

    def test_each_thread_has_its_own_language_and_text_keeps_both(self):
        i18n.use("en")
        seen = []
        other = threading.Thread(target=lambda: seen.append((i18n.lang(), t("가", "a"))))
        other.start()
        other.join()
        self.assertEqual(seen, [("ko", "가")])
        self.assertEqual((i18n.lang(), t("가", "a"), pair(seen[0][1])), ("en", "a", ("가", "a")))
        for unknown in ("fr", "", None):
            i18n.use(unknown)
            self.assertEqual(i18n.lang(), "ko")
        self.assertEqual((pair("plain"), pair(Invalid(t("가", "a"))), pair(KeyError("id"))),
                         (("plain", "plain"), ("가", "a"), ("'id'", "'id'")))

    def test_errors_in_the_language_of_the_request(self):
        for language, record, limit, empty in [
                ("ko", "기록 번호가 올바르지 않습니다.", "논문 제목 입력을 확인해 주세요. 최대 350자입니다.", "논문 제목 항목을 입력해 주세요."),
                ("en", "That record id is not valid.", "Check the paper title. The limit is 350 characters.", "Enter the paper title.")]:
            i18n.use(language)
            for message, action in [(record, lambda: uid("x")),
                                    (limit, lambda: self.journal.commit(uuid4().hex, "paper", {"title": "x" * 351})),
                                    (empty, lambda: self.journal.commit(uuid4().hex, "paper", {"title": " "}))]:
                with self.assertRaises(Invalid) as raised:
                    action()
                self.assertEqual(str(raised.exception), message)
        # Text saved for later carries both languages whichever one was asked for.
        try:
            required("", t("질문", "the question"))
        except Invalid as error:
            self.assertEqual(pair(error), ("질문 항목을 입력해 주세요.", "Enter the question."))

    def test_shop_and_ranks_in_english_with_the_same_shape(self):
        korean = self.journal.state()
        i18n.use("en")
        english = self.journal.state()
        self.assertEqual((korean["rank"], korean["nextRank"], korean["rankLadder"][0]["name"]),
                         ("피타고라스 III", (30, "피타고라스 II"), "피타고라스 III"))
        self.assertEqual((english["rank"], english["nextRank"], english["rankLadder"][0]["name"]),
                         ("Pythagoras III", (30, "Pythagoras II"), "Pythagoras III"))
        self.assertEqual([r["english"] for r in english["rankLadder"]], [r["english"] for r in korean["rankLadder"]])
        self.assertEqual([r["badge"] for r in english["rankLadder"]], [r["badge"] for r in korean["rankLadder"]])
        self.assertEqual(korean["shop"]["owl"], dict(name="서가 올빼미", type="pet", price=3, description="읽기를 시작하면 곁에서 날갯짓해요."))
        self.assertEqual(english["shop"]["owl"], dict(name="Bookshelf Owl", type="pet", price=3,
                                                      description="Flaps its wings beside you when you start reading."))
        for item in english["shop"].values():
            self.assertTrue((item["name"] + item["description"]).isascii())

    @patch("reader.model_catalog", return_value=[])
    def test_a_saved_reader_error_is_shown_in_either_language(self, models):
        reader = Reader(self.journal, self.root / "reader")
        paper, pdf = uuid4().hex, "a" * 64
        self.journal.commit(paper, "paper", {"title": "One", "pdf": pdf})
        ask = dict(id=uuid4().hex, paper=paper, pdf=pdf, chat=uuid4().hex, question="first")
        with patch("reader.codex_turn", side_effect=Invalid(t("시간 초과", "Timed out"))):
            self.assertEqual(reader.ask(ask)["turns"][0]["error"], "시간 초과")
        i18n.use("en")
        turn, = reader.snapshot(reader.paper(paper), ask["chat"])["turns"]
        self.assertEqual((turn["error"], "errorEn" in turn), ("Timed out", False))

    def request(self, method, path, body=None, cookie=None):
        headers = {"Cookie": cookie} if cookie else {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        return json.load(connection.getresponse())

    def test_cookie_chooses_the_language_of_each_request(self):
        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.server.journal = self.journal
        self.server.discovery = Discovery(self.journal)
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        english = self.request("GET", "/api/state", cookie="theme=dark; paper_league_lang=en")
        self.assertEqual((english["rank"], english["shop"]["midnight"]["name"]), ("Pythagoras III", "Midnight"))
        for cookie in (None, "paper_league_lang=ko", "paper_league_lang=fr", "other_paper_league_lang=en"):
            self.assertEqual(self.request("GET", "/api/state", cookie=cookie)["rank"], "피타고라스 III")
        action = dict(id=uuid4().hex, kind="paper_memo_en", data={})
        self.assertEqual(self.request("POST", "/api/action", action, "paper_league_lang=en"),
                         {"error": "Automatic memos and graph labels are saved after the attached PDF has been read."})
        self.assertEqual(self.request("POST", "/api/action", action), {"error": "자동 메모와 그래프 이름은 첨부 PDF를 읽은 뒤 저장합니다."})
        self.assertEqual(self.request("GET", "/missing", cookie="paper_league_lang=en"), {"error": "Page not found."})


if __name__ == "__main__":
    unittest.main()
