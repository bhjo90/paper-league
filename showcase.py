"""Build the read-only showcase of a library and publish it to the repository's gh-pages branch.

The showcase is the app's own front page with its data frozen into files. It is public, so the export
copies only the fields named here; anything else in the journal stays on this computer.
"""

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import i18n
from i18n import t
from league import DAY, Invalid, atomic_write, required

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
LANGUAGES = ("ko", "en")
# Paper fields that go out as they are. Dates are rounded to the day below.
PUBLIC = ("id", "title", "url", "added", "updated", "memo", "memoSource", "label", "partial", "full", "bibliography")
# Every other paper field is replaced by the value a paper has before anything is written about it,
# so the page renders without the essay, the excerpt, the scores or the PDF.
BLANK = dict(pdf="", note="", evidence="", excerpt="", rating=None, first=None, recall=None,
             reviewed=None, ai=None, quiz=None, assessment=None, assessmentBest=0, recommendedWork=None, memoEn="", labelEn="")
STATE = ("xp", "seasonXP", "rank", "rankIndex", "rankFloor", "nextRank", "rankLadder", "skin", "trophy", "decor",
         "pet", "seasonStart", "seasonEnd")


def day(ms):
    return None if ms is None else ms // DAY * DAY


def public_state(state):
    """Keep the library, the rank and reading-time totals; drop what the owner wrote and when they read."""
    papers = []
    for paper in state["papers"]:
        unknown = set(paper) - set(PUBLIC) - set(BLANK)
        if unknown:
            # A new paper field must be sorted into PUBLIC or BLANK before anything is published.
            raise Invalid("showcase.py does not know whether these paper fields are public: " + ", ".join(sorted(unknown)))
        row = dict(BLANK, **{key: paper[key] for key in PUBLIC})
        # That the essay was assessed is shown; the answer and its score are not.
        row.update(added=day(row["added"]), updated=day(row["updated"]), full=day(row["full"]),
                   essayDone=bool(paper["assessment"] and paper["assessmentBest"] > 0))
        papers.append(row)
    # One closed session per paper and season side carries the totals without the times of day.
    sessions, counts = {}, {}
    for session in state["sessions"]:
        if session["end"] is None:
            continue
        inside = state["seasonStart"] <= session["start"] < state["seasonEnd"]
        key = (session["paper"], inside)
        sessions[key] = sessions.get(key, 0) + session["seconds"]
        counts[session["paper"]] = counts.get(session["paper"], 0) + 1
    for paper in papers:
        paper["sessionCount"] = counts.get(paper["id"], 0)
    equipped = {state[slot] for slot in ("skin", "trophy", "decor", "pet")} - {None}
    return dict(
        {key: state[key] for key in STATE},
        papers=papers,
        sessions=[dict(id=f"{paper}-{int(inside)}", paper=paper, start=state["seasonStart"] if inside else 0,
                       end=state["seasonStart"] if inside else 0, seconds=seconds, corrected=False)
                  for (paper, inside), seconds in sorted(sessions.items())],
        shop={key: state["shop"][key] for key in sorted(equipped)},
        links=[], questions=[], active=None, coins=0, owned=sorted(equipped), warnings=0,
    )


def public_citations(network):
    """Keep who cites whom and on which page; drop the sentences quoted from the papers."""
    edges = [dict(source=edge["source"], target=edge["target"], page=edge.get("page"), openAlex=edge.get("openAlex", False),
                  mentions=[dict(id=mention["id"], text="", page=mention["page"]) for mention in edge.get("mentions", [])])
             for edge in network["edges"]]
    return dict(nodes=network["nodes"], edges=edges, axis=network["axis"], obsidian="")


def export(journal, discovery, owner, source=""):
    """Return {file name: JSON-ready data} for both languages."""
    files, previous = {}, i18n.lang()
    try:
        for language in LANGUAGES:
            i18n.use(language)
            state = public_state(discovery.with_bibliography(journal.state()))
            state["showcase"] = dict(owner=owner, source=source, updated=time.strftime("%Y-%m-%d"))
            files[f"data/state.{language}.json"] = state
            files[f"data/citations.{language}.json"] = public_citations(discovery.localized_graph()[0]["network"])
    finally:
        i18n.use(previous)
    return files


def linked(html):
    return [name for name in re.findall(r'(?:src|href)="([^"#:?]+\.(?:js|css))"', html) if "/" not in name]


def build(journal, discovery, owner, out, source=""):
    """Write the whole static site into the empty folder `out`."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    marked = html.replace("<html ", "<html data-showcase ", 1)
    if marked == html:
        raise Invalid("index.html has no <html> tag to mark.")
    # Bytes, so the files are the same on every system (write_text learned newline= only in Python 3.10).
    (out / "index.html").write_bytes(marked.encode("utf-8"))
    # The getting-started guide goes out as it is, so the showcase can point newcomers to it.
    guide = (WEB / "tutorial.html").read_text(encoding="utf-8")
    shutil.copyfile(WEB / "tutorial.html", out / "tutorial.html")
    for name in sorted(set(linked(html) + linked(guide))):
        shutil.copyfile(WEB / name, out / name)
    shutil.copytree(WEB / "assets", out / "assets")
    for name, data in export(journal, discovery, owner, source).items():
        target = out / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    (out / ".nojekyll").write_bytes(b"")  # Serve the files as they are, without the Jekyll build.


def git(*args, cwd=ROOT, timeout=30):
    try:
        result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8", errors="replace",
                                timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Invalid(t("git을 실행하지 못했습니다: ", "Could not run git: ") + str(exc)) from exc
    if result.returncode:
        raise Invalid(t("git 작업이 실패했습니다: ", "git failed: ") + (result.stderr or result.stdout).strip()[-400:])
    return result.stdout.strip()


def github(remote):
    """(repository page, GitHub Pages address) of a GitHub remote, or None for any other remote."""
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+)/([\w.-]+?)(?:\.git)?/?", remote)
    return match and (f"https://github.com/{match[1]}/{match[2]}", f"https://{match[1].lower()}.github.io/{match[2]}/")


def destination():
    """The repository's GitHub remote, its page on GitHub and the address its gh-pages branch is served at."""
    try:
        remote = git("remote", "get-url", "origin")
    except Invalid:
        remote = ""
    if not github(remote):
        raise Invalid(t("이 폴더에 GitHub 원격 저장소(origin)가 없습니다. 저장소를 GitHub에 올린 뒤 다시 시도해 주세요.",
                        "This folder has no GitHub remote named origin. Push the repository to GitHub, then try again."))
    return (remote, *github(remote))


def record(journal):
    try:
        return json.loads((journal.path / "showcase.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def preview(journal, discovery):
    """What a publish would put on the web, for the owner to read first."""
    files = export(journal, discovery, "")
    state = files["data/state.ko.json"]
    english = {paper["id"]: paper["memo"] for paper in files["data/state.en.json"]["papers"]}
    try:
        url = destination()[2]
    except Invalid as exc:
        url, problem = "", str(exc)
    else:
        problem = ""
    last = record(journal)
    return dict(
        url=url, problem=problem, owner=last.get("owner", ""), published=last.get("published"),
        papers=[dict(title=paper["title"], memo=paper["memo"], memoEn=english[paper["id"]]) for paper in state["papers"]],
    )


def publish(journal, discovery, owner):
    """Build the site and replace the gh-pages branch with it."""
    owner = required(owner, t("서재 주인 이름", "the library owner's name"), 80)
    remote, source, url = destination()
    with tempfile.TemporaryDirectory(prefix="paper-league-showcase-") as folder:
        out = Path(folder)
        build(journal, discovery, owner, out, source)
        git("init", "-q", "-b", "gh-pages", cwd=out)
        git("add", "-A", cwd=out)
        # The branch holds one commit: the site is generated, so its history carries nothing.
        git("commit", "-q", "-m", "Publish the showcase", cwd=out)
        git("push", "-q", "--force", remote, "gh-pages", cwd=out, timeout=180)
    result = dict(owner=owner, url=url, published=int(time.time() * 1000))
    atomic_write(journal.path / "showcase.json", json.dumps(result, ensure_ascii=False).encode("utf-8"))
    return result
