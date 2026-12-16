"""Paper League's local, replayable reading journal. Python 3.9+."""

import calendar
import json
import os
import re
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from i18n import pair, t


DAY = 86_400_000
SEASON_START = calendar.timegm((2027, 1, 1, 0, 0, 0)) * 1000 - 9 * 3_600_000
SEASON_END = calendar.timegm((2027, 7, 1, 0, 0, 0)) * 1000 - 9 * 3_600_000
# Twelve tiers of three divisions and one top rank. The names are scientists of the acoustics and
# signal-processing lineage, none living, in order of birth, so the ladder ranks no one above another.
TIERS = [
    ("피타고라스", "Pythagoras"), ("메르센", "Mersenne"), ("뉴턴", "Newton"), ("베르누이", "Bernoulli"),
    ("오일러", "Euler"), ("푸리에", "Fourier"), ("가우스", "Gauss"), ("헬름홀츠", "Helmholtz"),
    ("레일리", "Rayleigh"), ("나이퀴스트", "Nyquist"), ("위너", "Wiener"), ("콜모고로프", "Kolmogorov"),
    ("섀넌", "Shannon"),
]
RANK_XP = [
    0, 30, 60, 90, 120, 150, 180, 220, 260, 300, 340, 390,
    440, 490, 540, 610, 680, 750, 820, 910, 1000, 1090, 1180, 1290,
    1400, 1510, 1620, 1750, 1880, 2010, 2140, 2300, 2470, 2670, 2900, 3175,
    3500,
]
# Paper League cumulative XP, Korean display name, English display name.
RANKS = [
    (xp, *(f"{name} {division}" for name in TIERS[i // 3]))
    for i, xp in enumerate(RANK_XP[:-1]) for division in [("III", "II", "I")[i % 3]]
] + [(RANK_XP[-1], *TIERS[-1])]
def cosmetic(name, slot, price, description):
    """A shop item. The name and the description are (Korean, English); snapshot() picks one."""
    return dict(name=name, type=slot, price=price, description=description)


SHOP = {
    "midnight": cosmetic(("미드나이트", "Midnight"), "skin", 0, ("남색 아레나와 은빛 진행 바", "A navy arena with a silver progress bar")),
    "aurora": cosmetic(("오로라", "Aurora"), "skin", 6, ("짙은 청록 위로 번지는 민트빛", "Mint light spreading over deep teal")),
    "amethyst": cosmetic(("자수정", "Amethyst"), "skin", 12, ("자줏빛 아레나와 라일락색 버튼", "A purple arena with lilac buttons")),
    "terracotta": cosmetic(("테라코타", "Terracotta"), "skin", 8, ("구리빛 아레나와 따뜻한 종이색 서재", "A copper arena and a library the colour of warm paper")),
    "glacier": cosmetic(("빙하 관측소", "Glacier Station"), "skin", 14, ("짙은 바다색과 서늘한 빙하빛", "Deep sea blue with cool glacier light")),
    "sakura": cosmetic(("벚꽃 서재", "Cherry Blossom Library"), "skin", 18, ("자두색 아레나와 연분홍 서재", "A plum arena with a pale pink library")),
    "grid": cosmetic(("연구 노트", "Lab Notebook"), "decor", 2, ("페이지와 휘장 뒤에 깔리는 모눈종이", "Graph paper behind the page and the badge")),
    "stars": cosmetic(("별빛 관측소", "Starlight Observatory"), "decor", 6, ("크기가 다른 별이 흩어진 밤하늘 무늬", "A night sky scattered with stars of different sizes")),
    "tide": cosmetic(("잔물결", "Ripples"), "decor", 9, ("물 위에 번지는 반원 모양의 물결", "Half-circle ripples spreading across water")),
    "linen": cosmetic(("제본소의 리넨", "Bookbinder's Linen"), "decor", 12, ("책 표지처럼 촘촘한 사선 직조 무늬", "A tight diagonal weave like a book cover")),
    "orbit": cosmetic(("궤도 지도", "Orbit Chart"), "decor", 20, ("여러 겹의 타원으로 그린 천체 궤도", "Celestial orbits drawn as nested ellipses")),
    "owl": cosmetic(("서가 올빼미", "Bookshelf Owl"), "pet", 3, ("읽기를 시작하면 곁에서 날갯짓해요.", "Flaps its wings beside you when you start reading.")),
    "fox": cosmetic(("책갈피 여우", "Bookmark Fox"), "pet", 6, ("주황빛 꼬리로 읽던 자리를 지켜요.", "Keeps your place with its orange tail.")),
    "penguin": cosmetic(("극지 펭귄", "Polar Penguin"), "pet", 8, ("타이머가 돌면 발걸음이 가벼워져요.", "Steps lightly while the timer runs.")),
    "rabbit": cosmetic(("달토끼", "Moon Rabbit"), "pet", 10, ("읽는 동안 책상에서 사뿐사뿐 뛰어요.", "Hops softly on the desk while you read.")),
    "turtle": cosmetic(("이끼 거북", "Moss Turtle"), "pet", 12, ("한 문장씩 읽는 속도에 발을 맞춰요.", "Keeps pace with you, one sentence at a time.")),
    "cat": cosmetic(("자정의 고양이", "Midnight Cat"), "pet", 16, ("책상 한쪽에서 다음 장을 기다려요.", "Waits at the edge of the desk for the next page.")),
    "otter": cosmetic(("조약돌 수달", "Pebble Otter"), "pet", 22, ("작은 발견을 조약돌처럼 품고 있어요.", "Holds small discoveries like pebbles.")),
    "dragon": cosmetic(("서고의 용", "Archive Dragon"), "pet", 36, ("읽기가 시작되면 초록 비늘을 들썩여요.", "Ruffles its green scales when reading begins.")),
    "quill": cosmetic(("첫 문장의 깃펜", "Quill of the First Sentence"), "trophy", 4, ("계급 카드에 올리는 첫 번째 기념패", "The first trophy to place on your rank card")),
    "compass": cosmetic(("탐구자의 나침반", "Explorer's Compass"), "trophy", 8, ("새 연구 방향을 기념하는 황동 나침반", "A brass compass that marks a new research direction")),
    "laurel": cosmetic(("연구자의 월계관", "Researcher's Laurel"), "trophy", 15, ("짙은 녹색 월계수를 새긴 기념패", "A trophy engraved with dark green laurel")),
    "scope": cosmetic(("갈릴레이의 망원경", "Galileo's Telescope"), "trophy", 18, ("멀리 내다본 발견을 위한 관측 기념패", "An observer's trophy for a far-sighted discovery")),
    "crystal": cosmetic(("통찰의 결정", "Crystal of Insight"), "trophy", 24, ("계급 카드에서 빛나는 푸른 보석", "A blue gem that shines on your rank card")),
    "crown": cosmetic(("시즌의 왕관", "Season Crown"), "trophy", 48, ("붉은 보석을 올린 금빛 왕관", "A golden crown set with a red gem")),
}


class Invalid(ValueError):
    pass


def required(value, label, limit=4000, optional=False):
    ko, en = pair(label)
    if not isinstance(value, str) or len(value) > limit:
        raise Invalid(t(f"{ko} 입력을 확인해 주세요. 최대 {limit}자입니다.", f"Check {en}. The limit is {limit} characters."))
    value = value.strip()
    if not value and not optional:
        raise Invalid(t(f"{ko} 항목을 입력해 주세요.", f"Enter {en}."))
    return value


def uid(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise Invalid(t("기록 번호가 올바르지 않습니다.", "That record id is not valid."))
    return value


def settings(path):
    """The optional choices in settings.json of a library's data directory."""
    try:
        chosen = json.loads((Path(path) / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return chosen if isinstance(chosen, dict) else {}


def now_ms():
    return time.time_ns() // 1_000_000


def atomic_write(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".partial", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


# The rule Codex names papers by for the citation graph. Labels read under an earlier rule are dropped and read again.
LABEL_RULE = 2


def title_name(title):
    """The name a title opens with, as in "HuBERT: Self-Supervised ..." or "DASB - Discrete ...", if it is short."""
    parts = re.split(r":\s| [-–—] ", title, maxsplit=1)
    return parts[0].strip() if len(parts) == 2 and len(parts[0].strip()) <= 30 else ""


def localized(paper):
    """A paper as a response shows it: the memo and the graph label in the request's language, as they are when they have no English.
    A title that opens with a name gives the label; Codex names the others."""
    return dict(paper, memo=t(paper["memo"], paper["memoEn"] or paper["memo"]),
                label=title_name(paper["title"]) or t(paper["label"], paper["labelEn"] or paper["label"]))


class Season:
    def __init__(self):
        self.papers = {}
        self.sessions = {}
        self.active = None
        self.links = {}
        self.questions = {}
        self.xp = self.coins = self.season_xp = 0
        self.owned = {"midnight"}
        self.equipped = {"skin": "midnight", "trophy": None, "decor": None, "pet": None}

    def reward(self, xp, coins, at):
        self.xp += xp
        self.coins += coins
        if SEASON_START <= at < SEASON_END:
            self.season_xp += xp

    def stop(self, sid, at):
        session = self.sessions.get(sid)
        if session and session["end"] is None:
            session["end"] = max(session["start"], at)
            session["seconds"] = (session["end"] - session["start"]) // 1000
            if self.active == sid:
                self.active = None

    def apply(self, event):
        kind, d, eid, at = (event[k] for k in ("kind", "data", "id", "at"))
        if kind in {"paper", "paper_edit"}:
            title = required(d.get("title"), t("논문 제목", "the paper title"), 350)
            url = required(d.get("url", ""), t("링크", "the link"), 2048, True)
            if url.startswith("10."):
                url = "https://doi.org/" + url
            if url and (
                urlsplit(url).scheme not in ("https", "http")
                or not urlsplit(url).netloc
            ):
                raise Invalid(t("논문 링크는 https:// 주소나 DOI로 입력해 주세요.", "Enter the paper link as an https:// address or a DOI."))
            pdf = d.get("pdf", "")
            if not isinstance(pdf, str) or (
                pdf and not re.fullmatch("[0-9a-f]{64}", pdf)
            ):
                raise Invalid(t("PDF 정보를 확인해 주세요.", "Check the PDF information."))
            if kind == "paper_edit":
                p = self.papers.get(uid(d.get("paper")))
                if not p:
                    raise Invalid(t("수정할 논문을 찾을 수 없습니다.", "The paper to edit was not found."))
                if p["pdf"] != pdf:
                    p.update(quiz=None, assessment=None)
                    if p["memoSource"] == "auto":
                        p.update(memo="", memoEn="", memoSource=None)
                if p["pdf"] != pdf or p["title"] != title:
                    p.update(label="", labelEn="")  # Read again from the new title or PDF.
                p.update(title=title, url=url, pdf=pdf)
                return
            self.papers[eid] = dict(
                id=eid,
                title=title,
                url=url,
                pdf=pdf,
                added=at,
                updated=at,
                note="",
                memo="",
                memoEn="",
                memoSource=None,
                label="",
                labelEn="",
                evidence="",
                excerpt="",
                rating=0,
                partial=False,
                full=None,
                first=None,
                recall=None,
                reviewed=None,
                ai=None,
                quiz=None,
                assessment=None,
                assessmentBest=0,
                recommendedWork=None,
            )
            return
        if kind in {"buy", "equip", "unequip"}:
            item = d.get("item")
            if item not in SHOP:
                raise Invalid(t("선택한 보상을 찾을 수 없습니다.", "That reward was not found."))
            if kind == "buy" and item not in self.owned:
                cost = SHOP[item]["price"]
                if cost > self.coins:
                    raise Invalid(t("보유 코인이 부족합니다.", "You do not have enough coins."))
                self.coins -= cost
                self.owned.add(item)
            elif kind in {"equip", "unequip"}:
                if item not in self.owned:
                    raise Invalid(t("먼저 보상을 획득해 주세요.", "Get this reward first."))
                slot = SHOP[item]["type"]
                if kind == "equip":
                    self.equipped[slot] = item
                elif self.equipped[slot] == item:
                    self.equipped[slot] = "midnight" if slot == "skin" else None
            return
        if kind in {"pause", "correct"}:
            sid = uid(d.get("session"))
            if sid not in self.sessions:
                raise Invalid(t("읽기 구간을 찾을 수 없습니다.", "That reading session was not found."))
            if kind == "pause":
                self.stop(sid, at)
            else:
                seconds = d.get("seconds")
                if type(seconds) is not int or seconds < 0 or seconds > 366 * 86400:
                    raise Invalid(t("실제 읽은 시간을 초 단위로 확인해 주세요.", "Check the time you actually read, in seconds."))
                if self.sessions[sid]["end"] is None:
                    raise Invalid(t("타이머를 멈춘 뒤 시간을 수정해 주세요.", "Stop the timer before you correct the time."))
                self.sessions[sid]["seconds"] = seconds
                self.sessions[sid]["corrected"] = True
            return
        pid = uid(d.get("paper"))
        p = self.papers.get(pid)
        if not p:
            raise Invalid(t("먼저 서재에서 논문을 선택해 주세요.", "Choose a paper in the library first."))
        if kind == "paper_memo":
            p["memo"] = required(d.get("memo"), t("한 줄 메모", "the one-line memo"), 100, True)
            p["memoSource"] = "manual"  # Saving an empty memo is also a reader decision.
            p["memoEn"] = ""  # Shown as it is in both languages; one written in Korean gets an English line later.
            return
        if kind == "paper_memo_auto":
            # Check again during replay: edits and PDF replacements can arrive through Dropbox.
            if p["pdf"] and p["pdf"] == d.get("pdf") and p["memoSource"] is None:
                memo = required(d.get("memo"), t("자동 한 줄 메모", "the automatic one-line memo"), 100)
                # Events saved before memos had an English line carry no memoEn.
                english = required(d.get("memoEn", ""), t("자동 영어 메모", "the automatic English memo"), 160, True)
                if len(memo.splitlines()) != 1 or len(english.splitlines()) > 1:
                    raise Invalid(t("자동 메모는 한 줄로 작성해 주세요.", "An automatic memo must be a single line."))
                p.update(memo=memo, memoEn=english, memoSource="auto")
            return
        if kind == "paper_memo_en":
            # The English line for a memo that has none: an automatic memo saved before memos had one, or a
            # memo the reader wrote in Korean. The event names the memo it translates, so it is ignored once
            # that memo has been edited or replaced.
            if p["memoSource"] and p["pdf"] == d.get("pdf") and p["memo"] == d.get("memo") and not p["memoEn"]:
                english = required(d.get("memoEn"), t("자동 영어 메모", "the automatic English memo"), 160)
                if len(english.splitlines()) != 1:
                    raise Invalid(t("자동 메모는 한 줄로 작성해 주세요.", "An automatic memo must be a single line."))
                p["memoEn"] = english
            return
        if kind == "paper_label_auto":
            # The short name of a citation graph node. The event names the title and the PDF it was read from,
            # so a result that arrives after either has changed is ignored.
            if (p["pdf"] and p["pdf"] == d.get("pdf") and p["title"] == d.get("title") and not p["labelEn"]
                    and d.get("rule") == LABEL_RULE):
                label = required(d.get("label"), t("그래프 이름", "the graph label"), 30)
                english = required(d.get("labelEn"), t("영어 그래프 이름", "the English graph label"), 30)
                if len(label.splitlines()) != 1 or len(english.splitlines()) != 1:
                    raise Invalid(t("그래프 이름은 한 줄로 작성해 주세요.", "A graph label must be a single line."))
                p.update(label=label, labelEn=english)
            return
        if kind == "paper_attach":
            pdf = d.get("pdf")
            if not isinstance(pdf, str) or not re.fullmatch("[0-9a-f]{64}", pdf):
                raise Invalid(t("PDF 정보를 확인해 주세요.", "Check the PDF information."))
            if p["pdf"] and p["pdf"] != pdf:
                raise Invalid(t("이미 PDF가 첨부되었습니다. 읽기 화면을 새로 열어 주세요.", "A PDF is already attached. Reopen the reading screen."))
            p["pdf"] = pdf
            return
        if kind == "recommended_work":
            work = required(d.get("work"), t("논문 ID", "the paper ID"), 32)
            if not re.fullmatch(r"W[0-9]+", work):
                raise Invalid(t("추천 논문 ID를 확인해 주세요.", "Check the recommended paper's ID."))
            p["recommendedWork"] = work
            return
        if kind == "study_questions":
            if not p["pdf"] or d.get("pdf") != p["pdf"]:
                raise Invalid(t("출제한 PDF가 변경되었습니다.", "The PDF these questions were written for has changed."))
            questions = d.get("questions")
            if not isinstance(questions, list) or len(questions) != 3:
                raise Invalid(t("세 개의 이해도 질문이 필요합니다.", "Three comprehension questions are needed."))
            if not p["quiz"]:
                p["quiz"] = dict(id=eid, questions=[required(q, t("질문", "the question"), 800) for q in questions])
            return
        if kind == "study_grade":
            if not p["quiz"] or d.get("quiz") != p["quiz"]["id"]:
                raise Invalid(t("현재 논문 질문을 다시 열어 주세요.", "Reopen this paper's questions."))
            essay = required(d.get("essay"), t("논술 답안", "the essay answer"), 12000)
            scores = d.get("scores")
            if not isinstance(scores, list) or len(scores) != 3 or any(type(n) is not int or not 0 <= n <= 10 for n in scores):
                raise Invalid(t("평가 점수는 항목별 0~10점입니다.", "Each criterion is scored from 0 to 10."))
            reasons = d.get("reasons")
            if not isinstance(reasons, list) or len(reasons) != 3:
                raise Invalid(t("항목별 채점 이유가 필요합니다.", "A reason is needed for each criterion's score."))
            reasons = [required(reason, t("채점 이유", "the scoring reason"), 1500) for reason in reasons]
            follow = required(d.get("followup", ""), t("꼬리질문", "the follow-up question"), 800, True)
            asked = (p["assessment"] or {}).get("asked", "")
            score = sum(scores)
            gain = max(0, score - p["assessmentBest"])
            self.reward(gain, 0, at)
            p["assessmentBest"] = max(score, p["assessmentBest"])
            p["assessment"] = dict(essay=essay, scores=scores, reasons=reasons, score=score, gain=gain,
                                   asked=asked or follow, followup="" if asked else follow, at=at)
            if score > 0 and p["full"] is None:
                p["full"] = at
                p["first"] = dict(note=essay, evidence="")
                p.update(note=essay, partial=True)
            p["updated"] = at
            sid = d.get("stopSession")
            if sid and sid == self.active and self.sessions[sid]["paper"] == pid:
                self.stop(sid, at)
            return
        if kind == "start":
            if self.active and self.sessions[self.active]["paper"] == pid:
                return
            if self.active:
                self.stop(self.active, at)
            self.sessions[eid] = dict(
                id=eid, paper=pid, start=at, end=None, seconds=0, corrected=False
            )
            self.active = eid
        elif kind in {"partial", "full"}:
            note = required(d.get("note"), t("핵심 아이디어", "the key idea"), 4000)
            evidence = required(
                d.get("evidence", ""), t("원문 근거", "the evidence from the paper"), 600, kind == "partial"
            )
            excerpt = required(d.get("excerpt", ""), t("원문 발췌", "the excerpt from the paper"), 12000, True)
            rating = d.get("rating", 0)
            if type(rating) is not int or not 0 <= rating <= 5:
                raise Invalid(t("별점은 0~5 사이여야 합니다.", "The rating must be between 0 and 5."))
            if kind == "full" and p["full"] is None:
                self.reward(25 if p["partial"] else 30, 5 if p["partial"] else 6, at)
                p["full"] = at
                p["first"] = {"note": note, "evidence": evidence}
            elif kind == "partial" and not p["partial"] and p["full"] is None:
                self.reward(5, 1, at)
            p.update(
                note=note,
                evidence=evidence,
                excerpt=excerpt,
                rating=rating,
                partial=True,
                updated=at,
            )
            sid = d.get("stopSession")
            if sid and sid == self.active and self.sessions[sid]["paper"] == pid:
                self.stop(sid, at)
        elif kind == "recall_answer":
            if p["full"] is None or at < p["full"] + 3 * DAY:
                raise Invalid(t("기여 기록을 마친 뒤 72시간이 지나면 열립니다.", "This opens 72 hours after you finish recording the contribution."))
            answer = required(d.get("answer"), t("떠올린 기여", "the contribution you recalled"), 4000)
            if p["recall"] is None:
                p["recall"] = {
                    "answer": answer,
                    "at": at,
                    "original": p["first"]["note"],
                    "evidence": p["first"]["evidence"],
                }
        elif kind == "recall_done":
            if not p["recall"]:
                raise Invalid(t("기억나는 기여를 먼저 적어 주세요.", "Write the contribution you remember first."))
            if p["reviewed"] is None:
                p["reviewed"] = at
                self.reward(20, 4, at)
        elif kind == "link":
            other = uid(d.get("other"))
            if pid == other or other not in self.papers:
                raise Invalid(t("서로 다른 논문 두 편을 선택해 주세요.", "Choose two different papers."))
            note = required(d.get("note"), t("두 논문의 관계", "the relation between the two papers"), 1500)
            key = "|".join(sorted((pid, other)))
            if key not in self.links:
                self.reward(15, 3, at)
            self.links[key] = dict(a=pid, b=other, note=note, at=at)
        elif kind == "question":
            note = required(d.get("note"), t("연구 질문", "the research question"), 1500)
            key = pid + "|" + " ".join(note.casefold().split())
            if key not in self.questions:
                self.questions[key] = dict(paper=pid, note=note, at=at)
                if len(self.questions) <= 3:
                    self.reward(10, 2, at)
        elif kind == "ai":
            result = required(d.get("text"), t("AI 피드백", "the AI feedback"), 12000)
            snapshot = {
                k: required(d.get(k), k, n)
                for k, n in (("note", 4000), ("excerpt", 12000))
            }
            p["ai"] = dict(text=result, at=at, **snapshot)
        else:
            raise Invalid(t("알 수 없는 동작입니다.", "Unknown action."))

    def snapshot(self):
        rank = max(i for i, (threshold, _, _) in enumerate(RANKS) if self.xp >= threshold)
        return dict(
            papers=[localized(p) for p in self.papers.values()],
            sessions=list(self.sessions.values()),
            links=list(self.links.values()),
            questions=list(self.questions.values()),
            active=self.active,
            xp=self.xp,
            coins=self.coins,
            seasonXP=self.season_xp,
            rank=t(*RANKS[rank][1:]),
            rankIndex=rank,
            rankFloor=RANKS[rank][0],
            nextRank=(RANKS[rank + 1][0], t(*RANKS[rank + 1][1:])) if rank + 1 < len(RANKS) else None,
            rankLadder=[
                {"xp": threshold, "name": t(name, english), "english": english,
                 "badge": "assets/ranks/" + english.lower().replace(" ", "-") + ".svg"}
                for threshold, name, english in RANKS
            ],
            owned=sorted(self.owned),
            **self.equipped,
            shop={key: dict(item, name=t(*item["name"]), description=t(*item["description"])) for key, item in SHOP.items()},
            seasonStart=SEASON_START,
            seasonEnd=SEASON_END,
        )


class Journal:
    """Each action gets its own file, so independently synced devices can merge."""

    def __init__(self, path):
        self.path = Path(path)
        self.directory = self.path / "events"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.cache = {}

    def load(self):
        events = {}
        warnings = 0
        for path in sorted(self.directory.glob("*.json")):
            stat = path.stat()
            signature = (stat.st_mtime_ns, stat.st_size)
            try:
                cached = self.cache.get(path)
                if not cached or cached[0] != signature:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    uid(data["id"])
                    if (
                        data["v"] != 1
                        or type(data["order"]) is not int
                        or type(data["at"]) is not int
                        or not isinstance(data["data"], dict)
                    ):
                        raise Invalid(t("지원하지 않는 기록", "Unsupported record"))
                    self.cache[path] = (signature, data)
                event = self.cache[path][1]
                events.setdefault(event["id"], event)
            except (ValueError, KeyError, TypeError, OSError):
                warnings += 1
        s = Season()
        for event in sorted(events.values(), key=lambda e: (e["order"], e["id"])):
            try:
                s.apply(event)
            except (ValueError, KeyError, TypeError):
                warnings += 1
        return s, events, warnings

    def state(self):
        with self.lock:
            s, _, warnings = self.load()
            return dict(s.snapshot(), warnings=warnings)

    def commit(self, eid, kind, data, at=None):
        uid(eid)
        if not isinstance(kind, str) or not isinstance(data, dict):
            raise Invalid(t("저장할 기록을 확인해 주세요.", "Check the record to save."))
        with self.lock:
            s, events, warnings = self.load()
            if eid in events:
                if (events[eid]["kind"], events[eid]["data"]) != (kind, data):
                    raise Invalid(t("다른 작업에서 이미 사용한 기록 번호입니다.", "Another action already used this record id."))
            else:
                at = now_ms() if at is None else at
                order = max(
                    at * 1000, max((e["order"] for e in events.values()), default=0) + 1
                )
                event = dict(v=1, id=eid, kind=kind, data=data, order=order, at=at)
                s.apply(event)
                encoded = json.dumps(
                    event, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
                atomic_write(self.directory / (eid + ".json"), encoded)
            return dict(s.snapshot(), warnings=warnings)
