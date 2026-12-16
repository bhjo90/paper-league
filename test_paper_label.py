import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import i18n
from discovery import Discovery
from league import LABEL_RULE, Journal
from paper_label import PaperLabels
from reader import Reader


class GraphLabelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.journal = Journal(root / "library")
        self.reader = Reader(self.journal, root / "reader")
        self.worker = PaperLabels(self.reader)
        self.pid = uuid4().hex
        self.pdf = "a" * 64
        self.journal.commit(self.pid, "paper", {"title": "High Fidelity Neural Audio Compression", "pdf": self.pdf})
        self.pdfdir = self.journal.path / "pdf"
        self.pdfdir.mkdir()
        (self.pdfdir / (self.pdf + ".pdf")).touch()
        self.addCleanup(i18n.use, "ko")

    def save(self, kind, **fields):
        self.journal.commit(uuid4().hex, kind, dict(paper=self.pid, **fields))

    def label(self):
        return Journal(self.journal.path).state()["papers"][0]["label"]

    @patch("paper_label.codex_turn")
    def test_label_in_both_languages_read_once_and_again_after_an_edit(self, turn):
        turn.return_value = (None, json.dumps({"label": "뉴럴 오디오 압축", "labelEn": " Neural audio\ncompression "}))
        self.worker.fill_pending()
        self.worker.fill_pending()
        turn.assert_called_once()
        self.assertEqual(self.label(), "뉴럴 오디오 압축")
        i18n.use("en")
        self.assertEqual(self.label(), "Neural audio compression")
        self.save("paper_edit", title="EnCodec paper", pdf=self.pdf)
        self.assertEqual(self.label(), "")
        # A result read from the old title, synced late from another device, does not come back.
        self.save("paper_label_auto", pdf=self.pdf, title="High Fidelity Neural Audio Compression", label="낡은", labelEn="Old", rule=LABEL_RULE)
        self.assertEqual(self.label(), "")
        turn.return_value = (None, json.dumps({"label": "EnCodec", "labelEn": "EnCodec"}))
        self.worker.fill_pending()
        self.assertEqual(self.label(), "EnCodec")
        self.assertEqual(turn.call_args.args[2], "EnCodec paper")

    @patch("paper_label.time.monotonic")
    @patch("paper_label.codex_turn")
    def test_a_paper_without_pdf_waits_and_a_long_label_is_retried(self, turn, now):
        other = uuid4().hex
        self.journal.commit(other, "paper", {"title": "Perceptual coding of digital audio"})
        turn.side_effect = [(None, json.dumps({"label": "가" * 31, "labelEn": "a"})),
                            (None, json.dumps({"label": "지각 부호화", "labelEn": "Perceptual coding"}))]
        now.return_value = 1
        with self.assertLogs(level="WARNING"):
            self.worker.fill_pending()
        self.worker.fill_pending()
        turn.assert_called_once()
        now.return_value = 62
        self.worker.fill_pending()
        self.assertEqual(self.label(), "지각 부호화")
        self.assertEqual(turn.call_count, 2)
        self.assertEqual(self.reader.paper(other)["labelEn"], "")

    @patch("paper_label.codex_turn")
    def test_a_title_that_opens_with_a_name_gives_the_label_without_codex(self, turn):
        self.save("paper_edit", title="AV-Surf: Surface-Enhanced Geometry-Aware Novel-View Acoustic Synthesis", pdf=self.pdf)
        other = uuid4().hex
        self.journal.commit(other, "paper", {"title": "DASB - Discrete Audio and Speech Benchmark"})
        self.worker.fill_pending()
        turn.assert_not_called()
        self.assertEqual([p["label"] for p in self.journal.state()["papers"]], ["AV-Surf", "DASB"])
        i18n.use("en")
        self.assertEqual(self.label(), "AV-Surf")

    def test_a_label_read_under_an_earlier_rule_is_read_again(self):
        self.save("paper_label_auto", pdf=self.pdf, title="High Fidelity Neural Audio Compression", label="낡은", labelEn="Old")
        self.assertEqual((self.label(), Journal(self.journal.path).state()["warnings"]), ("", 0))

    def test_graph_nodes_carry_the_label_of_the_request_language(self):
        self.save("paper_label_auto", pdf=self.pdf, title="High Fidelity Neural Audio Compression",
                  label="뉴럴 오디오 압축", labelEn="Neural audio compression", rule=LABEL_RULE)
        discovery = Discovery(self.journal)
        node = dict(id=self.pid, title="High Fidelity Neural Audio Compression", publication={})
        with patch.object(discovery, "sync_graph", return_value=(dict(network=dict(nodes=[node], edges=[], axis=[])), {}, [])):
            self.assertEqual(discovery.localized_graph()[0]["network"]["nodes"][0]["label"], "뉴럴 오디오 압축")
            i18n.use("en")
            self.assertEqual(discovery.localized_graph()[0]["network"]["nodes"][0]["label"], "Neural audio compression")
        self.assertNotIn("label", node)


if __name__ == "__main__":
    unittest.main()
