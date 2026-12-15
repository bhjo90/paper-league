import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from league import DAY, SEASON_END, SEASON_START, Invalid, Journal, Season


def new_id():
    return uuid.uuid4().hex


class ReadingJournalTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.journal = Journal(Path(self.scratch.name) / "first")
        self.paper = new_id()
        self.journal.commit(self.paper, "paper", {"title": "테스트 논문"}, SEASON_START)
        self.note = {"paper": self.paper, "note": "원래 기여", "evidence": "그림 1"}

    def save(self, kind, data, at=SEASON_START + 1000):
        return self.journal.commit(new_id(), kind, data, at)

    def test_rank_ladder_and_every_promotion_boundary(self):
        season = Season()
        ladder = season.snapshot()["rankLadder"]
        self.assertEqual(len(ladder), 37)
        self.assertEqual((ladder[0]["xp"], ladder[0]["english"]), (0, "Pythagoras III"))
        self.assertEqual((ladder[-1]["xp"], ladder[-1]["english"]), (3500, "Shannon"))
        self.assertEqual(len({r["english"] for r in ladder}), len(ladder))
        for i, rung in enumerate(ladder):
            with self.subTest(stage=i+1):
                if i:
                    self.assertGreater(rung["xp"], ladder[i-1]["xp"])
                    season.xp = rung["xp"] - 1
                    before = season.snapshot()
                    self.assertEqual(before["rankIndex"], i-1)
                    self.assertEqual(before["nextRank"], (rung["xp"], rung["name"]))
                season.xp = rung["xp"]
                at = season.snapshot()
                self.assertEqual((at["rankIndex"], at["rank"], at["rankFloor"]),
                                 (i, rung["name"], rung["xp"]))
        season.xp += 500
        self.assertIsNone(season.snapshot()["nextRank"])
        self.assertEqual(season.snapshot()["rankIndex"], 36)

    def test_existing_paper_rewards_drive_rank_after_reopening(self):
        self.save("partial", self.note)
        partial = self.journal.state()
        self.assertEqual((partial["rank"], partial["xp"], partial["nextRank"]), ("피타고라스 III", 5, (30, "피타고라스 II")))
        self.save("full", self.note)
        full = Journal(self.journal.path).state()
        self.assertEqual((full["rank"], full["xp"], full["nextRank"]), ("피타고라스 II", 30, (60, "피타고라스 I")))

    def test_shop_slots_costs_and_replay(self):
        self.save("full", self.note)
        with self.assertRaises(Invalid):
            self.save("equip", {"item": "owl"})
        for key in ("owl", "grid"):
            self.save("buy", {"item": key})
            self.save("buy", {"item": key})
            self.save("equip", {"item": key})
        s = Journal(self.journal.path).state()
        self.assertEqual((s["pet"], s["decor"], s["skin"], s["coins"], s["xp"]),
                         ("owl", "grid", "midnight", 1, 30))
        with self.assertRaises(Invalid):
            self.save("buy", {"item": "dragon"})
        s = self.save("unequip", {"item": "owl"})
        self.assertEqual((s["pet"], s["decor"], s["coins"]), (None, "grid", 1))
        self.assertIn("owl", s["owned"])
        self.assertEqual(self.save("equip", {"item": "owl"})["pet"], "owl")

    def test_bundled_art_for_all_ranks_pets_and_trophies(self):
        web = Path(__file__).resolve().parent / "web"
        s = self.journal.state()
        files = [web / r["badge"].lstrip("/") for r in s["rankLadder"]]
        files.extend(web / "assets" / "items" / (key + ".png")
                     for key, item in s["shop"].items() if item["type"] in {"pet", "trophy"})
        payloads = [path.read_bytes() for path in files]
        self.assertEqual(len(set(payloads)), len(files))
        self.assertTrue(all(data.startswith(b"<svg " if path.suffix == ".svg" else b"\x89PNG\r\n\x1a\n")
                            for path, data in zip(files, payloads)))

    def test_timing_switch_pause_and_retroactive_correction(self):
        other, first, second = new_id(), new_id(), new_id()
        self.journal.commit(other, "paper", {"title": "다른 논문"}, SEASON_START)
        self.journal.commit(first, "start", {"paper": self.paper}, SEASON_START)
        self.journal.commit(second, "start", {"paper": other}, SEASON_START + 42000)
        self.save("pause", {"session": first}, SEASON_START + 50000)
        self.save("correct", {"session": first, "seconds": 15}, SEASON_START + 51000)
        s = self.save(
            "full",
            {**self.note, "paper": other, "stopSession": second},
            SEASON_START + 60000,
        )
        self.assertIsNone(s["active"])
        self.assertEqual([v["seconds"] for v in s["sessions"]], [15, 18])
        self.assertTrue(s["sessions"][0]["corrected"])

    def test_first_note_recall_boundary_edits_and_duplicate_rewards(self):
        self.save("partial", self.note)
        when = SEASON_START + 2000
        event = new_id()
        self.journal.commit(event, "full", self.note, when)
        self.journal.commit(event, "full", self.note, when)
        revised = self.save(
            "full", {**self.note, "note": "나중에 수정한 기여"}, when + 1
        )
        self.assertEqual((revised["xp"], revised["coins"]), (30, 6))
        ans = {"paper": self.paper, "answer": "기억에서 떠올린 답"}
        with self.assertRaises(Invalid):
            self.save("recall_answer", ans, when + 3 * DAY - 1)
        with self.assertRaises(Invalid):
            self.save("recall_done", {"paper": self.paper}, when + 3 * DAY)
        s = self.save("recall_answer", ans, when + 3 * DAY)
        self.assertEqual(s["papers"][0]["recall"]["original"], "원래 기여")
        self.save("recall_done", {"paper": self.paper}, when + 3 * DAY)
        s = self.save("recall_done", {"paper": self.paper}, when + 3 * DAY + 20)
        self.assertEqual((s["xp"], s["coins"]), (50, 10))

    def test_independent_offline_files_converge_and_coins_cannot_go_negative(self):
        self.save("full", self.note)
        second = Journal(Path(self.scratch.name) / "second")
        shutil.copytree(self.journal.directory, second.directory, dirs_exist_ok=True)
        self.save("buy", {"item": "aurora"})
        second.commit(new_id(), "buy", {"item": "aurora"}, SEASON_START + 1100)
        second.commit(
            new_id(),
            "question",
            {"paper": self.paper, "note": "같은 조건에서도 재현되나?"},
            SEASON_START + 1200,
        )
        self.save(
            "paper_edit",
            {"paper": self.paper, "title": "수정한 제목", "url": "10.0000/example"},
        )
        shutil.copytree(second.directory, self.journal.directory, dirs_exist_ok=True)
        shutil.copytree(self.journal.directory, second.directory, dirs_exist_ok=True)
        self.assertEqual(self.journal.state(), second.state())
        s = second.state()
        self.assertEqual((s["xp"], s["coins"], s["warnings"]), (40, 2, 0))
        self.assertEqual(s["papers"][0]["url"], "https://doi.org/10.0000/example")
        self.assertIn("aurora", s["owned"])
        with self.assertRaises(Invalid):
            self.save("buy", {"item": "laurel"})

    def test_links_questions_and_season_boundary(self):
        other = new_id()
        self.journal.commit(other, "paper", {"title": "연결 대상"}, SEASON_START)
        self.save(
            "link", {"paper": self.paper, "other": other, "note": "성능 지표가 같다."}
        )
        self.save(
            "link", {"paper": other, "other": self.paper, "note": "같은 평가 지표"}
        )
        for i in range(4):
            self.save(
                "question", {"paper": self.paper, "note": f"질문 {i}"}, SEASON_END - 1
            )
        s = self.save("full", self.note, SEASON_END)
        self.assertEqual(
            (s["xp"], s["seasonXP"], len(s["questions"]), len(s["links"])),
            (75, 45, 4, 1),
        )

    def test_retry_and_transient_incomplete_sync(self):
        raw = next(self.journal.directory.glob("*.json")).read_bytes()
        duplicate = self.journal.directory / "Dropbox conflict.json"
        duplicate.write_bytes(raw)
        self.assertEqual(len(self.journal.state()["papers"]), 1)
        transient = self.journal.directory / "arriving.json"
        transient.write_bytes(b"{")
        self.assertEqual(self.journal.state()["warnings"], 1)
        event = json.loads(raw)
        event["id"] = new_id()
        event["data"] = {"title": "늦게 도착한 파일"}
        transient.write_text(json.dumps(event), encoding="utf-8")
        s = self.journal.state()
        self.assertEqual((s["warnings"], len(s["papers"])), (0, 2))


if __name__ == "__main__":
    unittest.main()
