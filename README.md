# Paper League

[한국어](README.ko.md)

Paper League turns reading research papers into a ranked season. It runs on your own computer as a small web app: you time your reading, write what the paper contributes in your own words, and an AI tutor that has read the PDF questions and grades your understanding. Each step earns XP, and XP moves you up a ladder of 37 ranks named after scientists, from Pythagoras to Shannon.

**See it live:** [bhjo90.github.io/paper-league](https://bhjo90.github.io/paper-league/?lang=en) is a read-only showcase of one library: the papers, how they cite each other, and the current rank.

**New here?** The [getting-started guide](https://bhjo90.github.io/paper-league/tutorial.html?lang=en) walks you through installation, connecting the AI tutor and your first paper, with screenshots.

![The Arena page of the showcase](docs/arena.png)

## What it does

- **Reading timer.** Start, pause and resume per paper. The time adds up per paper and per season, and you can correct a past session.
- **Essay assessment.** The tutor reads the attached PDF, asks three questions about the paper's claim, its evidence and its limits, and scores your answer on each. Only an improvement over your best score earns XP, so rewriting an answer after rereading is worth it.
- **Reader with a tutor.** The PDF on the left, a conversation about it on the right. Answers point to pages, and a page reference jumps the PDF there.
- **Citation graph.** Your library laid out by publication date, with an arrow wherever one paper in it cites another. The app finds these in each PDF's reference list and in OpenAlex. Each node carries the name its title opens with (HuBERT for `HuBERT: …`), or else the name of the method the paper proposes or a short phrase cut from its title, which Codex reads from the PDF.
- **What to read next.** Three suggestions drawn from the citations and references of the papers you finished last, ranked by relevance, citation impact and how complete the work looks.
- **Recall.** Three days after you finish a paper, the app asks you to write down what it was about before showing you what you wrote the first time.
- **Ranks and rewards.** Twelve tiers of three divisions and one top rank. Coins buy themes, backgrounds, desk pets and trophies.
- **Korean and English.** One button switches the whole app, including the language the tutor asks and answers in.

## Run your own

You need Python 3.9 or later and a web browser. The tutor features (questions, grading, one-line memos, the reader's conversation) use the [Codex CLI](https://github.com/openai/codex) signed in on the same computer; everything else works without it.

```bash
git clone https://github.com/bhjo90/paper-league.git
```

- **macOS:** open `run-mac.command`.
- **Windows:** open `run-windows.cmd`.
- **Linux:** `bash run-mac.command`

The first start builds the app's own Python environment in your home folder (`~/.paper-league/venv`, or `%LOCALAPPDATA%\PaperLeague\venv` on Windows), installs what `requirements.txt` lists, and opens the app in your browser. Leave the launcher window open while you use the app. On a Mac, `install-autostart-mac.command` makes the app start at login.

To begin, choose **Add paper**, give a title, and attach the PDF if you have it. A link or a DOI lets the app look up where and when the paper was published.

## Your library stays with you

Everything you add lives in the `data/` folder beside the app: one small file per action under `data/events`, your PDFs under `data/pdf`. Git ignores this folder, and nothing in it leaves your computer except what you send to the tutor and the titles and DOIs the app looks up in OpenAlex, Crossref and arXiv.

To use one library from two computers, keep the app folder in a synced folder such as Dropbox, or start the app with `--data <folder>` pointing at one. Each action is its own file, so two computers that were both offline merge cleanly once they sync.

## Publish your own showcase

The live page above is the app's own front page with a library's public facts frozen into files. To publish yours, fork this repository on GitHub, clone your fork, and choose **Publish showcase** on the app's Library tab. The app shows what will go out, then pushes a `gh-pages` branch to your fork. In the fork's settings on GitHub, set Pages to serve that branch.

What goes out: each paper's title, link, venue, date and affiliations, your one-line memos, which papers cite which, total reading time per paper, and your rank and XP. What stays on your computer: PDFs, excerpts, what you wrote about each paper, your essay answers and scores, your conversations with the tutor, and the times of day you read.

## Optional pieces

- **Obsidian.** Put `{"obsidianVault": "<vault name>"}` in `data/settings.json` and the app keeps a canvas of the citation graph and one note per paper in that vault. `obsidianFolder` names the folder inside it (default `Paper League`), and `"obsidianLanguage": "en"` writes the notes in English instead of Korean.
- **Papers behind a subscription.** If a machine has an executable `~/.paper-league/fetch-ieee.sh`, the app on that machine calls it for IEEE papers the library is waiting for: `fetch-ieee.sh <folder> <tsv>`, where each line of the TSV is `<key>\t<DOI>` and the script is expected to leave `<folder>/<key>.pdf`. No such script ships with Paper League; how you reach your institution's subscription is yours to arrange within its terms.

## The ranks

The ladder follows the people whose work runs from the first theory of musical intervals to information theory. They are in order of birth, so the ladder ranks no one above another, and none of them is living. Each badge draws something its scientist is known for.

| Tier | Badge shows | XP to enter |
| --- | --- | --- |
| Pythagoras | a right triangle | 0 |
| Mersenne | a vibrating string | 90 |
| Newton | a prism splitting light | 180 |
| Bernoulli | two modes of one string, superposed | 300 |
| Euler | the unit circle | 440 |
| Fourier | a square wave built from three sines | 610 |
| Gauss | the bell curve | 820 |
| Helmholtz | a resonator | 1,090 |
| Rayleigh | waves spreading from a point | 1,400 |
| Nyquist | a sine wave and its samples | 1,750 |
| Wiener | a signal recovered from noise | 2,140 |
| Kolmogorov | a turbulent cascade | 2,670 |
| Shannon | the binary symmetric channel | 3,500 |

Each tier but the last has divisions III, II and I.

## Development

```bash
python -m pip install -r requirements.txt
python -B -m unittest discover        # the test suite
python -B tools/make_rank_badges.py   # redraw the rank badges after editing an emblem
python -B arena.py --data /tmp/league --no-browser --port 48799
```

The server is the Python standard library plus PyMuPDF; the front end is plain HTML, CSS and JavaScript with no build step. `arena.py` serves the pages and the JSON API, `league.py` replays the journal into the current state, and `showcase.py` builds the static site.

## Credits and license

Paper League is released under the [MIT License](LICENSE).

- Pet and trophy images are from [Twemoji](https://github.com/twitter/twemoji/tree/v14.0.2) v14.0.2 by Twitter and contributors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- The reader embeds [PDF.js](https://github.com/mozilla/pdf.js) 6.5.438 by Mozilla, Apache License 2.0. See `web/vendor/README.md`.
- Bibliographic data comes from [OpenAlex](https://openalex.org), [Crossref](https://www.crossref.org) and [arXiv](https://arxiv.org).
