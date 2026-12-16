import json
import re
import tempfile
import unittest
import uuid
from pathlib import Path

import i18n
import showcase
from league import DAY, SEASON_START, Invalid, Journal


def new_id():
    return uuid.uuid4().hex


class Library:
    """Stands in for Discovery: no network, one citation with a quoted sentence."""

    def __init__(self, source, target):
        self.network = dict(
            nodes=[dict(id=source, title="A"), dict(id=target, title="B")],
            edges=[dict(source=source, target=target, page=7, openAlex=True, anchor=dict(pdf="f" * 64),
                        mentions=[dict(id="m1", text="a sentence copied from the paper", page=2, rect=[1, 2, 3, 4])])],
            axis=[])

    def with_bibliography(self, state):
        for paper in state["papers"]:
            paper["bibliography"] = dict(venue="ICASSP", date="2026-05")
        return state

    def localized_graph(self):
        return dict(network=self.network), {}, []


class ShowcaseTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.use, "ko")
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.journal = Journal(Path(self.scratch.name) / "data")
        self.paper, self.other, session = new_id(), new_id(), new_id()
        at = SEASON_START + 5 * 3_600_000
        self.journal.commit(self.paper, "paper", {"title": "읽은 논문", "url": "https://doi.org/10.1/x"}, at)
        self.journal.commit(self.other, "paper", {"title": "다른 논문"}, at)
        self.journal.commit(session, "start", {"paper": self.paper}, at)
        self.journal.commit(new_id(), "pause", {"session": session}, at + 600_000)
        self.journal.commit(new_id(), "full", {"paper": self.paper, "note": "나만 볼 기여 기록", "evidence": "그림 1",
                                               "excerpt": "원문에서 옮긴 긴 발췌"}, at + 700_000)
        self.journal.commit(new_id(), "paper_memo", {"paper": self.paper, "memo": "공개할 한 줄 메모"}, at + 800_000)
        self.library = Library(self.paper, self.other)

    def test_only_public_facts_leave_the_journal(self):
        state = self.journal.state()
        public = showcase.public_state(self.library.with_bibliography(state))
        text = json.dumps(public, ensure_ascii=False)
        for private in ("나만 볼 기여 기록", "그림 1", "원문에서 옮긴 긴 발췌"):
            self.assertNotIn(private, text)
        paper = next(p for p in public["papers"] if p["id"] == self.paper)
        self.assertEqual((paper["title"], paper["memo"], paper["url"]), ("읽은 논문", "공개할 한 줄 메모", "https://doi.org/10.1/x"))
        self.assertEqual((paper["note"], paper["excerpt"], paper["first"], paper["sessionCount"]), ("", "", None, 1))
        self.assertEqual((paper["essayDone"], paper["assessment"], paper["assessmentBest"]), (False, None, 0))
        # Days, not moments: when a paper was added or finished, and no time of day for any reading.
        self.assertEqual((paper["added"] % DAY, paper["full"] % DAY), (0, 0))
        self.assertEqual([(s["paper"], s["seconds"], s["start"]) for s in public["sessions"]],
                         [(self.paper, 600, SEASON_START)])
        self.assertEqual((public["xp"], public["coins"], public["active"]), (state["xp"], 0, None))
        self.assertEqual(set(public["shop"]), {"midnight"})

    def test_a_paper_field_nobody_classified_blocks_publishing(self):
        state = self.library.with_bibliography(self.journal.state())
        state["papers"][0]["diary"] = "새로 생긴 항목"
        with self.assertRaises(Invalid):
            showcase.public_state(state)

    def test_citations_keep_pages_and_drop_quoted_sentences(self):
        edge = showcase.public_citations(self.library.network)["edges"][0]
        self.assertEqual((edge["page"], edge["mentions"]), (7, [dict(id="m1", text="", page=2)]))
        self.assertNotIn("anchor", edge)

    def test_build_writes_a_marked_page_and_both_languages(self):
        out = Path(self.scratch.name) / "site"
        out.mkdir()
        showcase.build(self.journal, self.library, "A. Reader", out)
        self.assertIn("<html data-showcase ", (out / "index.html").read_text(encoding="utf-8"))
        for name in ("app.js", "i18n.js", "style.css", ".nojekyll", "assets/ranks/shannon.svg",
                     "tutorial.html", "tutorial.js", "tutorial.css", "assets/tutorial/en/arena.webp"):
            self.assertTrue((out / name).is_file(), name)
        self.assertFalse((out / "reader.html").exists())
        korean = json.loads((out / "data/state.ko.json").read_text(encoding="utf-8"))
        english = json.loads((out / "data/state.en.json").read_text(encoding="utf-8"))
        self.assertEqual((korean["rank"], english["rank"]), ("피타고라스 II", "Pythagoras II"))
        self.assertEqual(english["showcase"]["owner"], "A. Reader")
        self.assertTrue((out / "data/citations.en.json").is_file())
        self.assertEqual(i18n.lang(), "ko")

    def test_guide_has_every_screenshot_in_both_languages(self):
        html = (showcase.WEB / "tutorial.html").read_text(encoding="utf-8")
        shots = re.findall(r'data-shot="([a-z0-9-]+)"', html)
        self.assertGreater(len(shots), 3)
        for language in showcase.LANGUAGES:
            for shot in shots:
                self.assertTrue((showcase.WEB / "assets" / "tutorial" / language / (shot + ".webp")).is_file(), (language, shot))

    def test_pages_address_of_a_github_remote(self):
        self.assertEqual(showcase.github("https://github.com/Someone/paper-league.git"),
                         ("https://github.com/Someone/paper-league", "https://someone.github.io/paper-league/"))
        self.assertEqual(showcase.github("git@github.com:someone/paper-league.git")[1], "https://someone.github.io/paper-league/")
        self.assertIsNone(showcase.github("https://example.org/someone/paper-league.git"))


if __name__ == "__main__":
    unittest.main()
