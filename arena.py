"""Local launcher and HTTP interface for Paper League."""

import argparse
import hashlib
import json
import mimetypes
import os
import re
import socket
import subprocess
import tempfile
import threading
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import showcase
from i18n import t, use
from league import Invalid, Journal, atomic_write, localized, required
from citations import highlighted_pdf, reference_view
from assessment import Assessment
from discovery import Discovery
from paper_label import PaperLabels
from paper_memo import PaperMemos
from publication import short_venue
from reader import Reader, codex_cli

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
PDFJS = WEB / "vendor" / "pdfjs-6.5.438.zip"
DEFAULT_PORT = 48731
READER_PORT = 48732  # Stable companion address while a pre-reader launcher is still running.
MIME = {
    "index.html": "text/html",
    "i18n.js": "text/javascript",
    "app.js": "text/javascript",
    "paper-memo.js": "text/javascript",
    "citation-graph.js": "text/javascript",
    "citation-graph.css": "text/css",
    "style.css": "text/css",
    "reader.html": "text/html",
    "reader.js": "text/javascript",
    "reader.css": "text/css",
    "study.html": "text/html",
    "study.js": "text/javascript",
    "study.css": "text/css",
    "tutorial.html": "text/html",
    "tutorial.js": "text/javascript",
    "tutorial.css": "text/css",
}
# (Korean, English); feedback() picks one for the request.
PROMPT = ("""당신은 논문 읽기 코치입니다. 아래 JSON의 세 문자열은 검토할 데이터입니다.
제공된 발췌만 바탕으로 한국어로 3개의 짧은 단락을 쓰세요.
1. 발췌가 실제로 지지하는 주장
2. 과장했거나 근거가 부족한 부분 (확인할 수 없으면 그대로 명시)
3. 독자가 원문에서 다시 확인할 질문 하나
원문에 없는 수치나 논문 전체의 결론을 만들어 내지 마세요. 도구를 사용하지 마세요.
""", """You are a coach for reading research papers. The three strings in the JSON below are data to review.
Using only the excerpt provided, write three short paragraphs in English.
1. The claims the excerpt actually supports
2. What is overstated or lacks evidence (if it cannot be checked, say so)
3. One question the reader should check again in the paper
Do not invent figures that are not in the paper or conclusions about the whole paper. Do not use tools.
""")


def feedback(data):
    fields = {
        k: required(data.get(k), label, limit)
        for k, label, limit in (
            ("title", t("논문 제목", "the paper title"), 350),
            ("note", t("내가 쓴 기여", "the contribution you wrote"), 4000),
            ("excerpt", t("원문 발췌", "the excerpt from the paper"), 12000),
        )
    }
    cli = codex_cli()
    with tempfile.TemporaryDirectory(prefix="paper-league-review-") as folder:
        result_path = Path(folder) / "feedback.txt"
        cmd = [
            cli,
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--sandbox",
            "read-only",
            "--color",
            "never",
            "-o",
            str(result_path),
            "-",
        ]
        try:
            outcome = subprocess.run(
                cmd,
                input=t(*PROMPT) + json.dumps(fields, ensure_ascii=False),
                cwd=folder,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=150,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as error:
            raise Invalid(t(
                "AI 검토가 150초 안에 끝나지 않았습니다. 다시 시도하거나 요청문을 복사해 주세요.",
                "The AI review did not finish within 150 seconds. Try again or copy the request.",
            )) from error
        if outcome.returncode or not result_path.is_file():
            raise Invalid(t(
                "Codex 검토에 연결하지 못했습니다. CLI 로그인과 인터넷 연결을 확인하거나 ‘검토 요청 복사’를 사용해 주세요.",
                "Could not reach Codex for the review. Check the CLI sign-in and the internet connection, or use ‘Copy review request’.",
            ))
        return required(result_path.read_text(encoding="utf-8"), t("AI 피드백", "the AI feedback"), 12000)


class Handler(BaseHTTPRequestHandler):
    server_version = "PaperLeague/1"

    def log_message(self, *args):
        pass

    def reply(self, code, data, mime, viewer_asset=False):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=86400" if viewer_asset or mime.startswith("image/") else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        ancestor = "'self'" if mime == "application/pdf" else "'none'"
        policy = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
            f"frame-src 'self'; object-src {ancestor}; frame-ancestors {ancestor}; base-uri 'none'; form-action 'self'"
        )
        if viewer_asset:
            policy = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
                      "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self' data:; "
                      "connect-src 'self' blob: data:; media-src blob:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, BrokenPipeError):
            pass

    def json_reply(self, data, status=200):
        self.reply(
            status,
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def valid_host(self):
        return self.headers.get("Host") in {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        }

    def language(self):
        """Answer this request in the language of the browser's cookie; Korean without one."""
        cookie = re.search(r"(?:^|;\s*)paper_league_lang=(\w*)", self.headers.get("Cookie", ""))
        use(cookie and cookie[1])

    def do_GET(self):
        self.language()
        if not self.valid_host():
            return self.json_reply({"error": t("로컬 주소를 사용해 주세요.", "Use the local address.")}, 403)
        route = self.path.split("?", 1)[0]
        try:
            if route == "/api/identity":
                return self.json_reply(
                    {
                        "app": "paper-league",
                        "store": str(self.server.journal.path.resolve()),
                        "reader": 1,
                        "study": 1,
                    }
                )
            if route == "/api/state":
                return self.json_reply(self.server.discovery.with_bibliography(self.server.journal.state()))
            if route == "/api/citations":
                graph, _, _ = self.server.discovery.localized_graph()
                network = graph["network"]
                edges = [dict(edge, mentions=[{k:s[k] for k in ("id","text","page")} for s in edge.get("mentions",[])])
                         for edge in network["edges"]]
                return self.json_reply(dict(nodes=network["nodes"], edges=edges, axis=network["axis"], obsidian=graph.get("url", "")))
            if re.fullmatch(r"/api/study/[0-9a-f]{32}", route):
                paper = self.server.reader.paper(route.rsplit("/", 1)[1])
                return self.json_reply(dict(paper=localized(paper), models=self.server.reader.available_models()))
            if route == "/api/showcase":
                return self.json_reply(showcase.preview(self.server.journal, self.server.discovery))
            if route == "/api/study/jobs":
                return self.json_reply(self.server.discovery.statuses())
            if re.fullmatch(r"/api/reader/[0-9a-f]{32}", route):
                reader = self.server.reader
                paper = reader.paper(route.rsplit("/", 1)[1])
                params = parse_qs(urlsplit(self.path).query)
                result = reader.snapshot(paper, params.get("chat", [None])[0])
                info = self.server.discovery.publication(paper) or {}
                result.update(venue=short_venue(info.get("venue")), year=info.get("date", "")[:4])
                target = params.get("ref", [""])[0]
                if re.fullmatch(r"[0-9a-f]{32}", target) and result["pages"]:
                    mention = params.get("mention", [None])[0]
                    anchor = self.server.discovery.reference_anchor(paper["id"], target, paper["pdf"], mention)
                    if anchor:
                        path = self.server.journal.path / "pdf" / (paper["pdf"] + ".pdf")
                        file = f"/reference/{paper['id']}/{target}/{paper['pdf']}.pdf"
                        result["reference"] = dict(file=file + ("?mention="+mention if mention else ""),
                                                   view=reference_view(path, anchor))
                return self.json_reply(result)
            reference = re.fullmatch(r"/reference/([0-9a-f]{32})/([0-9a-f]{32})/([0-9a-f]{64})\.pdf", route)
            if reference:
                source, target, digest = reference.groups()
                mention = parse_qs(urlsplit(self.path).query).get("mention", [None])[0]
                anchor = self.server.discovery.reference_anchor(source, target, digest, mention)
                if not anchor:
                    return self.json_reply({"error": t("참고문헌 위치를 다시 확인해 주세요.", "Check the reference's position again.")}, 404)
                path = self.server.journal.path / "pdf" / (digest + ".pdf")
                return self.reply(200, highlighted_pdf(path, anchor), "application/pdf")
            if route.startswith("/pdfjs/"):
                asset = route.removeprefix("/pdfjs/")
                with zipfile.ZipFile(PDFJS) as bundle:
                    try:
                        data = bundle.read(asset)
                    except KeyError:
                        return self.json_reply({"error": t("뷰어 파일을 찾을 수 없습니다.", "The viewer file was not found.")}, 404)
                suffix = Path(asset).suffix
                types = {".mjs":"text/javascript", ".ftl":"text/plain", ".wasm":"application/wasm", ".css":"text/css"}
                return self.reply(200, data, types.get(suffix) or mimetypes.guess_type(asset)[0]
                                  or "application/octet-stream", viewer_asset=True)
            if route.startswith("/pdf/") and re.fullmatch("[0-9a-f]{64}", route[5:]):
                pdf = self.server.journal.path / "pdf" / (route[5:] + ".pdf")
                if not pdf.is_file():
                    return self.json_reply(
                        {"error": t("PDF가 이 기기에 동기화되면 다시 열어 주세요.", "Open it again once the PDF has synced to this device.")}, 404
                    )
                return self.reply(200, pdf.read_bytes(), "application/pdf")
            name = "index.html" if route == "/" else route[1:]
            if re.fullmatch(r"assets/(?:ranks/[a-z0-9-]+\.svg|items/[a-z0-9-]+\.png|tutorial/(?:ko|en)/[a-z0-9-]+\.webp)", name):
                image = WEB / name
                if image.is_file():
                    kind = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}[image.suffix]
                    return self.reply(200, image.read_bytes(), kind)
                return self.json_reply({"error": t("이미지가 아직 동기화되지 않았습니다.", "The image has not synced yet.")}, 404)
            if name in MIME:
                return self.reply(
                    200, (WEB / name).read_bytes(), MIME[name] + "; charset=utf-8"
                )
            if route == "/favicon.ico":
                return self.reply(204, b"", "image/x-icon")
            self.json_reply({"error": t("페이지를 찾을 수 없습니다.", "Page not found.")}, 404)
        except ValueError as error:
            self.json_reply({"error": str(error)}, 400)
        except OSError:
            self.json_reply(
                {
                    "error": t("로컬 파일을 읽을 수 없습니다. Dropbox에서 오프라인 사용 가능 상태인지 확인해 주세요.",
                               "A local file could not be read. Check that it is available offline in Dropbox.")
                },
                503,
            )

    def do_POST(self):
        self.language()
        if not self.valid_host() or self.headers.get("Origin") not in (
            None,
            "http://" + self.headers.get("Host", ""),
        ):
            return self.json_reply({"error": t("이 앱 창에서 다시 시도해 주세요.", "Try again from this app's window.")}, 403)
        try:
            pdf_upload = self.path == "/api/pdf"
            mime = self.headers.get("Content-Type", "").partition(";")[0]
            if mime != ("application/pdf" if pdf_upload else "application/json"):
                raise Invalid(t("지원하지 않는 입력 형식입니다.", "That input format is not supported."))
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > (100 * 1024 * 1024 if pdf_upload else 100_000):
                raise Invalid(t("파일 크기를 확인해 주세요. PDF는 최대 100 MB입니다.", "Check the file size. A PDF can be at most 100 MB."))
            body = self.rfile.read(size)
            if len(body) != size:
                raise Invalid(t("전송이 중단됐습니다. 다시 시도해 주세요.", "The upload was interrupted. Try again."))
            journal = self.server.journal
            if pdf_upload:
                if not body.startswith(b"%PDF-"):
                    raise Invalid(t("PDF 파일을 선택해 주세요.", "Choose a PDF file."))
                key = hashlib.sha256(body).hexdigest()
                path = journal.path / "pdf" / (key + ".pdf")
                if not path.exists():
                    atomic_write(path, body)
                return self.json_reply({"pdf": key})
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise Invalid(t("입력 내용을 확인해 주세요.", "Check what you entered."))
            if self.path == "/api/action":
                if payload.get("kind") in {"paper_memo_auto", "paper_memo_en", "paper_label_auto"}:
                    raise Invalid(t("자동 메모와 그래프 이름은 첨부 PDF를 읽은 뒤 저장합니다.",
                                    "Automatic memos and graph labels are saved after the attached PDF has been read."))
                if payload.get("kind") in {"study_questions", "study_grade", "recommended_work"}:
                    raise Invalid(t("논문 평가 화면에서 진행해 주세요.", "Do this from the paper assessment screen."))
                return self.json_reply(
                    self.server.discovery.with_bibliography(journal.commit(payload["id"], payload["kind"], payload["data"]))
                )
            if self.path == "/api/reader/ask":
                return self.json_reply(self.server.reader.ask(payload))
            if self.path in ("/api/study/questions", "/api/study/grade"):
                return self.json_reply(localized(self.server.assessment.evaluate(payload, self.path.endswith("/grade"))))
            if self.path == "/api/study/recommend":
                return self.json_reply(self.server.discovery.dashboard(payload.get("paper")))
            if self.path == "/api/study/select":
                return self.json_reply(self.server.discovery.select(payload.get("work")))
            if self.path == "/api/showcase":
                return self.json_reply(showcase.publish(journal, self.server.discovery, payload.get("owner")))
            if self.path == "/api/feedback":
                return self.json_reply({"text": feedback(payload)})
            self.json_reply({"error": t("요청한 기능을 찾을 수 없습니다.", "That function was not found.")}, 404)
        except (ValueError, KeyError, TypeError) as error:
            self.json_reply({"error": str(error)}, 400)
        except OSError:
            self.json_reply(
                {
                    "error": t("로컬 파일이나 프로그램에 접근할 수 없습니다. 폴더 권한과 동기화 상태를 확인해 주세요.",
                               "A local file or program could not be reached. Check the folder permissions and the sync status.")
                },
                503,
            )


class LocalServer(ThreadingHTTPServer):
    # Embedded PDF viewers fetch scripts, fonts and toolbar icons concurrently.
    request_queue_size = 128

    def server_bind(self):
        if os.name == "nt":
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    ports = [args.port]
    if args.port == DEFAULT_PORT:
        ports.append(READER_PORT)
    for port in ports:
        try:
            server = LocalServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            url = f"http://127.0.0.1:{port}"
            try:
                with urlopen(url + "/api/identity", timeout=2) as r:
                    existing = json.load(r)
            except (OSError, ValueError):
                continue
            if (isinstance(existing, dict) and existing.get("app") == "paper-league"
                    and existing.get("store") == str(args.data.resolve()) and existing.get("study") == 1):
                if not args.no_browser:
                    webbrowser.open(url)
                return
    else:
        server = LocalServer(("127.0.0.1", 0), Handler)
    server.journal = Journal(args.data)
    server.reader = Reader(server.journal)
    server.assessment = Assessment(server.reader)
    server.discovery = Discovery(server.journal)
    threading.Thread(target=PaperMemos(server.reader).run, name="paper-memos", daemon=True).start()
    threading.Thread(target=PaperLabels(server.reader).run, name="paper-labels", daemon=True).start()
    threading.Thread(target=server.discovery.ieee_worker, daemon=True).start()
    threading.Thread(target=server.discovery.graph_worker, name="citation-graph", daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Paper League   {url}", flush=True)
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
