"""Page-addressable PDF content for the reader's Codex session."""

import base64
import json
import sys
from pathlib import Path

from i18n import t, use


def open_pdf(path):
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError(t("PDF 분석에는 PyMuPDF가 필요합니다. 앱을 실행하는 Python에 pymupdf를 설치해 주세요.",
                           "Reading PDFs needs PyMuPDF. Install pymupdf for the Python that runs the app.")) from exc
    if not path.is_file():
        raise ValueError(t("PDF가 이 PC에 동기화되면 다시 열어 주세요.", "Open it again once the PDF has synced to this computer."))
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise ValueError(t("PDF를 읽을 수 없습니다. 파일이 정상인지 확인해 주세요.", "The PDF could not be read. Check that the file is intact.")) from exc
    if doc.needs_pass or not doc.page_count:
        doc.close()
        raise ValueError(t("암호가 없고 페이지가 있는 PDF를 첨부해 주세요.", "Attach a PDF that has pages and no password."))
    return doc


def page_mark(page):
    """The label Codex copies when it cites a page; the reader links both forms."""
    return t(f"[PDF {page.number + 1}쪽]", f"[PDF p. {page.number + 1}]")


def initial_context(doc):
    # Larger documents remain available in full through the same page tools.
    chunks = []
    size = 0
    for page in doc:
        text = page.get_text("text").strip() or t("(이미지 페이지)", "(image page)")
        chunk = f"{page_mark(page)}\n{text}"
        size += len(chunk)
        if size > 100_000:
            first_page = chunks[0] if chunks else chunk
            return t("긴 논문입니다. paper_search로 관련 위치를 찾고 paper_page로 확인하세요.\n",
                     "This is a long paper. Find the relevant places with paper_search and check them with paper_page.\n") + first_page[:4000]
        chunks.append(chunk)
    return "\n\n".join(chunks)


TOOLS = [
    dict(name="paper_page", description="Read any physical PDF page, including an image for figures, equations or scans.",
         inputSchema=dict(type="object", properties=dict(page=dict(type="integer", minimum=1), image=dict(type="boolean")), required=["page"])),
    dict(name="paper_search", description="Find a literal phrase, case-insensitively, across the entire paper. Returns PDF page numbers and snippets.",
         inputSchema=dict(type="object", properties=dict(query=dict(type="string", minLength=1)), required=["query"])),
]
for tool in TOOLS:
    tool["annotations"] = dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def paper_tool(doc, name, args):
    if name == "paper_search":
        query = " ".join(args["query"].split()).casefold()
        if not query:
            raise ValueError(t("검색어를 입력해 주세요.", "Enter a search phrase."))
        hits = []
        for page in doc:
            text = " ".join(page.get_text("text").split())
            at = text.casefold().find(query)
            if at >= 0:
                hits.append(f"{page_mark(page)} {text[max(0, at-90):at+180]}")
            if len(hits) == 40:
                break
        return [dict(type="text", text="\n".join(hits) or t("일치하는 텍스트 없음", "No matching text"))]
    if name != "paper_page" or type(args.get("page")) is not int or not 1 <= args["page"] <= len(doc):
        raise ValueError(t("유효한 PDF 페이지를 선택해 주세요.", "Choose a valid PDF page."))
    page = doc[args["page"] - 1]
    text = page.get_text("text").strip()
    result = [dict(type="text", text=f"{page_mark(page)}\n{text}")]
    if args.get("image") or not text:
        import pymupdf
        scale = min(2, 1750 / max(page.rect.width, page.rect.height))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        result.append(dict(type="image", mimeType="image/png", data=base64.b64encode(pix.tobytes("png")).decode("ascii")))
    return result


def serve(path):
    # MCP over stdio. The server receives one trusted document path at launch.
    with open_pdf(path) as doc:
        for line in sys.stdin.buffer:
            msg = json.loads(line)
            if "id" not in msg:
                continue
            response = dict(jsonrpc="2.0", id=msg["id"])
            method = msg.get("method")
            if method == "initialize":
                response["result"] = dict(protocolVersion=msg["params"]["protocolVersion"],
                                          capabilities=dict(tools={}), serverInfo=dict(name="paper-reader", version="1"))
            elif method == "tools/list":
                response["result"] = dict(tools=TOOLS)
            elif method == "tools/call":
                try:
                    params = msg["params"]
                    response["result"] = dict(content=paper_tool(doc, params["name"], params.get("arguments", {})))
                except (ValueError, KeyError, TypeError, RuntimeError) as exc:
                    response["result"] = dict(isError=True, content=[dict(type="text", text=str(exc))])
            elif method == "ping":
                response["result"] = {}
            else:
                response["error"] = dict(code=-32601, message="Method not found")
            sys.stdout.buffer.write(json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    # codex_turn() passes the language of the request this server answers for.
    use(sys.argv[2] if len(sys.argv) > 2 else "ko")
    serve(Path(sys.argv[1]))
