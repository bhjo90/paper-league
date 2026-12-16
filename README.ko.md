# Paper League · 승급 아레나

[English](README.md)

Paper League는 논문 읽기를 계급이 오르는 시즌으로 바꿔 주는 앱입니다. 내 컴퓨터에서 도는 작은 웹 앱으로, 읽은 시간을 재고, 논문의 기여를 내 말로 적고, PDF를 읽은 AI 튜터에게 질문을 받고 채점을 받습니다. 단계마다 XP가 쌓이고, XP가 쌓이면 피타고라스에서 섀넌까지 과학자 이름이 붙은 37개 계급을 올라갑니다.

**전시판 보기:** [bhjo90.github.io/paper-league](https://bhjo90.github.io/paper-league/?lang=ko)는 서재 하나를 보기만 할 수 있게 올려 둔 페이지입니다. 읽은 논문, 논문끼리의 인용 관계, 지금 계급을 볼 수 있습니다.

**처음이라면** [사용 안내](https://bhjo90.github.io/paper-league/tutorial.html?lang=ko)에서 설치, AI 튜터 연결, 첫 논문 읽기를 화면과 함께 따라가 보세요.

![전시판의 아레나 화면](docs/arena.png)

## 하는 일

- **읽기 타이머.** 논문마다 시작, 일시정지, 이어 읽기를 합니다. 시간은 논문별, 시즌별로 쌓이고 지난 구간은 고칠 수 있습니다.
- **논술 평가.** 튜터가 첨부한 PDF를 읽고 핵심 주장, 근거, 한계를 묻는 질문 세 개를 냅니다. 답안은 항목마다 점수를 받습니다. 최고점이 오른 만큼만 XP가 쌓이므로 다시 읽고 답을 고쳐 쓰는 보람이 있습니다.
- **튜터와 함께 읽기.** 왼쪽에 PDF, 오른쪽에 그 논문에 대한 대화가 있습니다. 답변에는 쪽 번호가 붙고, 쪽 번호를 누르면 PDF가 그 쪽으로 이동합니다.
- **인용 그래프.** 서재의 논문을 발표 시점 순으로 놓고, 한 논문이 다른 논문을 인용하면 화살표로 잇습니다. 인용은 각 PDF의 참고문헌과 OpenAlex에서 찾습니다. 노드에는 제목 앞머리의 이름(`HuBERT: …`의 HuBERT)을 적고, 그런 이름이 없으면 Codex가 PDF에서 읽은 메서드 이름이나 제목을 줄인 짧은 구를 적습니다.
- **다음 논문 추천.** 최근에 끝낸 논문들의 인용·참고문헌에서 후보를 모아 연관성, 인용 영향력, 완성도 추정으로 세 편을 고릅니다.
- **회상 훈련.** 논문을 끝내고 사흘 뒤, 처음 적은 기록을 보여 주기 전에 무슨 논문이었는지 먼저 적게 합니다.
- **계급과 보상.** 12개 티어가 각각 세 단계로 나뉘고 그 위에 최고 계급이 하나 있습니다. 코인으로 테마, 배경, 책상 펫, 상패를 삽니다.
- **한국어와 영어.** 버튼 하나로 앱 전체가 바뀌고, 튜터가 묻고 답하는 언어도 함께 바뀝니다.

## 직접 설치해 쓰기

Python 3.9 이상과 웹 브라우저가 필요합니다. 튜터 기능(질문, 채점, 한 줄 메모, 읽기 화면의 대화)은 같은 컴퓨터에 로그인된 [Codex CLI](https://github.com/openai/codex)를 씁니다. 나머지 기능은 Codex 없이도 됩니다.

```bash
git clone https://github.com/bhjo90/paper-league.git
```

- **macOS:** `run-mac.command`를 엽니다.
- **Windows:** `run-windows.cmd`를 엽니다.
- **Linux:** `bash run-mac.command`

처음 실행하면 홈 폴더 아래(`~/.paper-league/venv`, Windows는 `%LOCALAPPDATA%\PaperLeague\venv`)에 앱 전용 Python 환경을 만들고 `requirements.txt`의 패키지를 설치한 뒤 브라우저에서 앱을 엽니다. 앱을 쓰는 동안 실행 창은 열어 둡니다. Mac에서는 `install-autostart-mac.command`를 한 번 열면 로그인할 때마다 앱이 자동으로 시작됩니다.

시작하려면 **논문 등록**을 눌러 제목을 적고, PDF가 있으면 첨부합니다. 링크나 DOI를 적으면 앱이 발표처와 발표 시점을 찾아옵니다.

## 서재는 내 컴퓨터에 남습니다

추가한 것은 모두 앱 옆의 `data/` 폴더에 들어갑니다. 동작 하나가 `data/events` 아래 작은 파일 하나가 되고, PDF는 `data/pdf`에 들어갑니다. git은 이 폴더를 추적하지 않습니다. 튜터에게 보내는 내용과, OpenAlex·Crossref·arXiv에서 조회하는 제목·DOI 말고는 아무것도 컴퓨터 밖으로 나가지 않습니다.

두 컴퓨터에서 서재 하나를 쓰려면 앱 폴더를 Dropbox 같은 동기화 폴더에 두거나, `--data <폴더>`로 동기화 폴더를 가리키게 해서 실행합니다. 동작마다 파일이 따로라서, 두 컴퓨터가 모두 오프라인이었더라도 동기화되면 깔끔하게 합쳐집니다.

## 내 전시판 올리기

위의 전시판은 앱의 첫 화면에 서재의 공개 가능한 내용을 파일로 담아 둔 것입니다. 내 전시판을 올리려면 GitHub에서 이 저장소를 포크하고, 포크를 내려받아 앱의 내 서재 탭에서 **전시판 갱신**을 누릅니다. 앱이 올라갈 내용을 먼저 보여 준 뒤 포크의 `gh-pages` 가지로 올립니다. GitHub의 포크 설정에서 Pages가 그 가지를 내보내도록 정하면 됩니다.

올라가는 것: 논문의 제목, 링크, 발표처, 발표 시점, 소속, 한 줄 메모, 논문 사이의 인용 관계, 논문별 읽기 시간 합계, 계급과 XP. 컴퓨터에 남는 것: PDF, 원문 발췌, 논문마다 적은 기록, 논술 답안과 점수, 튜터와의 대화, 읽은 시각.

## 선택 기능

- **Obsidian.** `data/settings.json`에 `{"obsidianVault": "<보관함 이름>"}`을 적으면 그 보관함에 인용 그래프 Canvas와 논문별 노트를 만들어 둡니다. `obsidianFolder`로 보관함 안의 폴더 이름을 정하고(기본값 `Paper League`), `"obsidianLanguage": "en"`을 적으면 노트를 한국어 대신 영어로 씁니다.
- **구독이 필요한 논문.** 실행 가능한 `~/.paper-league/fetch-ieee.sh`가 있는 컴퓨터에서는 서재가 기다리는 IEEE 논문에 대해 앱이 이 스크립트를 부릅니다. 형식은 `fetch-ieee.sh <폴더> <tsv>`이고, TSV의 각 줄은 `<키>\t<DOI>`이며, 스크립트는 `<폴더>/<키>.pdf`를 남겨야 합니다. Paper League에는 이런 스크립트가 들어 있지 않습니다. 소속 기관의 구독을 어떻게 쓸지는 그 기관의 이용 조건 안에서 각자 마련합니다.

## 계급

사다리는 음정 이론에서 정보이론까지 이어지는 사람들을 따라갑니다. 출생 순으로 놓았으므로 누가 누구보다 위라는 뜻은 없고, 모두 고인입니다. 휘장은 그 과학자가 남긴 일을 그립니다.

| 티어 | 휘장 그림 | 진입 XP |
| --- | --- | --- |
| 피타고라스 | 직각삼각형 | 0 |
| 메르센 | 진동하는 현 | 90 |
| 뉴턴 | 빛을 가르는 프리즘 | 180 |
| 베르누이 | 한 현에 겹친 두 진동 모드 | 300 |
| 오일러 | 단위원 | 440 |
| 푸리에 | 사인파 셋으로 만든 사각파 | 610 |
| 가우스 | 종 모양 곡선 | 820 |
| 헬름홀츠 | 공명기 | 1,090 |
| 레일리 | 한 점에서 퍼지는 파동 | 1,400 |
| 나이퀴스트 | 사인파와 그 표본 | 1,750 |
| 위너 | 잡음에서 되찾은 신호 | 2,140 |
| 콜모고로프 | 난류의 에너지 전달 | 2,670 |
| 섀넌 | 이진 대칭 채널 | 3,500 |

마지막 티어를 뺀 모든 티어는 III, II, I 세 단계로 나뉩니다.

## 개발

```bash
python -m pip install -r requirements.txt
python -B -m unittest discover        # 시험
python -B tools/make_rank_badges.py   # 휘장 그림을 고친 뒤 다시 그리기
python -B arena.py --data /tmp/league --no-browser --port 48799
```

서버는 Python 표준 라이브러리와 PyMuPDF만 쓰고, 화면은 빌드 단계가 없는 HTML·CSS·JavaScript입니다. `arena.py`가 화면과 JSON API를 내보내고, `league.py`가 기록을 재생해 현재 상태를 만들며, `showcase.py`가 전시판을 만듭니다.

## 출처와 라이선스

Paper League는 [MIT 라이선스](LICENSE)로 공개합니다.

- 펫과 상패 그림은 Twitter와 기여자들의 [Twemoji](https://github.com/twitter/twemoji/tree/v14.0.2) v14.0.2이며 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)입니다.
- 읽기 화면은 Mozilla의 [PDF.js](https://github.com/mozilla/pdf.js) 6.5.438(Apache License 2.0)을 씁니다. `web/vendor/README.md`를 참고하세요.
- 서지정보는 [OpenAlex](https://openalex.org), [Crossref](https://www.crossref.org), [arXiv](https://arxiv.org)에서 가져옵니다.
