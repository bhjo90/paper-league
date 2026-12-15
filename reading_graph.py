"""Publish Paper League's notes and typed connections in an existing Obsidian vault."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

from i18n import t
from league import Invalid, atomic_write

BEGIN = "<!-- Paper League: start -->"
END = "<!-- Paper League: end -->"


def research_vault(name):
    """The Obsidian vault on this machine with the name settings.json gives as obsidianVault."""
    if os.environ.get("PAPER_LEAGUE_VAULT"):
        vault = Path(os.environ["PAPER_LEAGUE_VAULT"]).expanduser()
        if (vault / ".obsidian").is_dir():
            return vault
    if sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/obsidian"
    else:
        base = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "obsidian"
    try:
        entries = json.loads((base / "obsidian.json").read_text(encoding="utf-8"))["vaults"]
        for entry in entries.values():
            vault = Path(entry["path"])
            if vault.name == name and (vault / ".obsidian").is_dir():
                return vault
    except (OSError, ValueError, KeyError):
        pass
    raise Invalid(t(f"이 기기에서 {name} 보관함을 찾지 못했습니다. Obsidian에서 보관함을 연 뒤 다시 동기화해 주세요.",
                    f"The vault {name} was not found on this device. Open it in Obsidian, then sync again."))


def write_changed(path, text):
    data = text.encode("utf-8")
    if not path.exists() or path.read_bytes() != data:
        atomic_write(path, data)


def export_graph(vault, papers, metadata, citations, dated_nodes=(), area="Paper League"):
    folder = vault / area
    folder.mkdir(exist_ok=True)
    canvas = folder / t("논문 연결.canvas", "Paper links.canvas")
    existing = json.loads(canvas.read_text(encoding="utf-8")) if canvas.exists() else {"nodes": [], "edges": []}
    paths, links, edges = {}, {}, []
    by_id = {p["id"]: p for p in papers}
    dated = {n["id"]:n for n in dated_nodes}
    latest = max((n["time"] for n in dated_nodes if n["time"] is not None), default=0)
    for pid, p in by_id.items():
        safe = re.sub(r'[\x00-\x1f<>:"/\\|?*#^\[\]]+', ' ', p["title"]).strip(" .")[:90] or t("논문", "Paper")
        prior = next(folder.glob("*--" + pid + ".md"), None)
        paths[pid] = prior or folder / (safe + "--" + pid + ".md")
        links[pid] = []

    for citation in citations:
        a, b = citation["source"], citation["target"]
        source_time = dated.get(a,{}).get("time")
        target_time = dated.get(b,{}).get("time")
        backwards = source_time is not None and target_time is not None and source_time > target_time
        digest = hashlib.sha256(f"cite/{a}/{b}".encode()).hexdigest()[:20]
        edges.append(dict(id="pl-edge-"+digest, fromNode="pl-"+a, toNode="pl-"+b,
                          fromSide="left" if backwards else "right", toSide="right" if backwards else "left",
                          fromEnd="none", toEnd="arrow", color="5", label=t("인용", "cites")))
        title = by_id[b]["title"].replace("|", " ").replace("]", " ").replace("\n", " ")
        links[a].append(t("- 인용 · ", "- Cites · ") + f"[[{area}/{paths[b].stem}|{title}]]")
    previous = {n["id"]: n for n in existing["nodes"]}
    nodes = [n for n in existing["nodes"] if not n["id"].startswith("pl-")]
    for index, (pid, p) in enumerate(by_id.items()):
        w = metadata.get(pid)
        status = t("상태 · 읽기 완료", "Status · read") if p["full"] is not None else t("상태 · 읽기 예정", "Status · to read")
        block = [BEGIN, f"# {p['title']}", "", status]
        if pid in dated:
            info = dated[pid]["publication"]
            block.append(t("발표 시점 · ", "Published · ") + (f"{info['date']} ({info['source']})" if info else t("날짜 미상", "date unknown")))
        if w:
            block.extend(["", t("[OpenAlex 서지정보]", "[OpenAlex record]") + f"(https://openalex.org/{w['id']})"])
            if w["doi"]:
                block.append(t("[출판본 DOI]", "[DOI of the published version]") + f"(https://doi.org/{w['doi']})")
            if w["arxiv"]:
                block.append(f"[arXiv](https://arxiv.org/abs/{w['arxiv']})")
        else:
            block.append(t("\n서지정보 확인 대기", "\nBibliographic record not found yet"))
        if links[pid]:
            block.extend(["", t("## 연결된 논문", "## Linked papers"), "", *links[pid]])
        block.append(END)
        path = paths[pid]
        content = "\n".join(block)
        if path.exists():
            before, marker, rest = path.read_text(encoding="utf-8").partition(BEGIN)
            _, closing, after = rest.partition(END)
            if not marker or not closing:
                raise Invalid(t(f"사용자가 편집한 노트의 자동 갱신 구역을 확인해 주세요 · {path.name}",
                                f"Check the automatically updated section of this note you edited · {path.name}"))
            text = before + content + after
        else:
            text = "---\naliases: [" + json.dumps(p["title"], ensure_ascii=False) + "]\n---\n\n" + content + "\n"
        write_changed(path, text)
        node_id = "pl-" + pid
        n = previous.get(node_id, dict(id=node_id, type="file", x=index % 3 * 480, y=index // 3 * 340, width=380, height=240))
        if pid in dated:
            when = dated[pid]["time"]
            n = dict(n, x=round(480*(when if when is not None else latest+1.5)))
            while any(n["x"] < a["x"]+a.get("width",380)+30 and a["x"] < n["x"]+n["width"]+30
                      and n["y"] < a["y"]+a.get("height",240)+30 and a["y"] < n["y"]+n["height"]+30
                      for a in nodes if a.get("type") != "group"):
                n["y"] += 320
        elif node_id not in previous:
            occupied = {(item.get("x"), item.get("y")) for item in [*previous.values(), *nodes]}
            while (n["x"], n["y"]) in occupied:
                n["y"] += 340
        nodes.append(dict(n, file=path.relative_to(vault).as_posix()))
    living = {n["id"] for n in nodes}
    custom = [e for e in existing["edges"] if not e["id"].startswith("pl-edge-")
              and e["fromNode"] in living and e["toNode"] in living]
    write_changed(canvas, json.dumps(dict(existing, nodes=nodes, edges=custom + edges), ensure_ascii=False, indent=2) + "\n")
    uri = "obsidian://open?" + urlencode(dict(vault=vault.name, file=canvas.relative_to(vault).as_posix()), quote_via=quote)
    return dict(url=uri, notes=len(papers), edges=len(edges))
