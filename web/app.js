'use strict';
const $ = id => document.getElementById(id);
// A published showcase is this page with a library frozen into files: it shows, and nothing can be changed.
const SHOWCASE = document.documentElement.hasAttribute('data-showcase');
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [ch]));
const uid = () => crypto.randomUUID().replace(/-/g, '');
const DAY = 86400000;
const pages = {
  arena: t('승급 아레나', 'Arena'),
  ranks: t('등급표', 'Ranks'),
  library: t('내 서재', 'Library'),
  graph: t('인용 그래프', 'Citation graph'),
  recall: t('회상 훈련', 'Recall'),
  challenges: t('도전 과제', 'Challenges'),
  shop: t('보상 상점', 'Shop')
};
// The tabs that record or spend something stay in the app.
if (SHOWCASE) for (const id of ['recall', 'challenges', 'shop']) delete pages[id];
const shopSections = {all: t('전체', 'All'), skin: t('테마', 'Theme'), decor: t('배경', 'Background'), pet: t('펫', 'Pet'), trophy: t('상패', 'Trophy'), owned: t('내 보관함', 'Owned')};
let shopFilter = 'all';
const button = (action, text, id = '', style = '') => `<button type="button" class="button ${style}" data-do="${action}" data-id="${esc(id)}">${esc(text)}</button>`;
const empty = text => `<p class="empty">${esc(text)}</p>`;
const displayDate = t => new Date(t).toLocaleDateString(LOCALE, {
  month: 'long',
  day: 'numeric'
});
const displayStamp = t => new Date(t).toLocaleString(LOCALE, {
  month: 'short',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit'
});
const formField = (name, label, html) => `<label class="field" for="${name}">${label}${html}</label>`;
const textarea = (id, label, value = '', max = 4000) => formField(id, label, `<textarea id="${id}" maxlength="${max}" rows="3">${esc(value)}</textarea>`);
const input = (id, label, value = '', max = 600) => formField(id, label, `<input id="${id}" value="${esc(value)}" maxlength="${max}">`);
const findPaper = id => state.papers.find(p => p.id === id);
let readerBase = '';
const readerLink = p => `<a class="button" href="${readerBase}/reader.html?paper=${p.id}">${t('논문 읽기', 'Read paper')}</a>`;
const memoButton = p => SHOWCASE ? (p.memo ? `<p class="paper-memo">${esc(p.memo)}</p>` : '') : `<button type="button" class="paper-memo" data-do="memo" data-id="${p.id}" title="${t('한 줄 메모 편집', 'Edit one-line memo')}">${esc(p.memo || t('＋ 한 줄 메모', '+ One-line memo'))}</button>`;
const studyLink = p => `<a class="button primary" href="${readerBase}/study.html?paper=${p.id}">${t('논술 평가', 'Essay assessment')}</a>`;
const currentPaper = () => findPaper(selected);
const paperLink = p => p.url ? `<a class="button" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${t('원문 링크 ↗', 'Link to paper ↗')}</a>` : '';
// A showcase carries a count in place of the sessions themselves.
const sessionCount = p => p.sessionCount ?? sessions(p.id).length;
const readLocal = (k, fallback) => {
  try {
    return JSON.parse(localStorage.getItem('paper-league.' + k)) ?? fallback
  } catch {
    return fallback
  }
};
const writeLocal = (k, v) => {
  try {
    if (v === null) localStorage.removeItem('paper-league.' + k);
    else localStorage.setItem('paper-league.' + k, JSON.stringify(v))
  } catch {}
};
let state, selected = readLocal('selected', ''),
  sound = readLocal('sound', true),
  view = 'arena',
  version = 0,
  busy = false;
let audioContext, toastTimer, confettiTimer, modalPaper = null,
  modalEpoch = 0,
  aiPending = false;

function duration(seconds) {
  const n = Math.max(0, Math.floor(seconds)),
    h = Math.floor(n / 3600),
    m = Math.floor(n / 60) % 60;
  return (h ? h + ':' : '') + [m, n % 60].map(v => String(v).padStart(2, '0')).join(':');
}

function humanTime(n) {
  if (n < 60) return Math.floor(n) + t('초', ' s');
  return (n >= 3600 ? Math.floor(n / 3600) + t('시간 ', ' h ') : '') + Math.floor(n % 3600 / 60) + t('분', ' min');
}

function elapsed(s, now = Date.now()) {
  return s.end === null ? Math.max(0, Math.floor((now - s.start) / 1000)) : s.seconds
}

function sessions(pid) {
  return state.sessions.filter(s => s.paper === pid).sort((a, b) => b.start - a.start)
}

function totalTime(pid) {
  return sessions(pid).reduce((n, s) => n + elapsed(s), 0)
}

function active() {
  return state.sessions.find(s => s.id === state.active)
}

function isDue(p) {
  return p.full !== null && Date.now() >= p.full + 3 * DAY && p.reviewed === null
}

function progress(p) {
  if (p.essayDone) return t('논술 평가 완료', 'Essay assessed');
  if (p.assessment) return t('논술 평가 · ', 'Essay assessment · ') + p.assessmentBest + '/30 XP';
  return p.full !== null ? t('기여 기록 완료', 'Contribution recorded') : p.partial ? t('이어 읽는 중', 'Reading in progress') : t('읽기 대기', 'Not started')
}

function draftKey(id) {
  return 'draft.' + id
}

function showToast(message) {
  $('toast').textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('toast').textContent = '', 3800)
}

function fail(error) {
  const text = error?.message || String(error);
  if ($('modal').open && $('form-error')) {
    $('form-error').hidden = false;
    $('form-error').textContent = text
  } else showToast(text);
}

function ring(promoted = false) {
  if (!sound) return;
  try {
    const C = window.AudioContext || window.webkitAudioContext;
    if (!C) return;
    audioContext ||= new C();
    audioContext.resume().catch(() => {});
    const tones = promoted ? [392, 494, 587, 784] : [523, 659];
    tones.forEach((f, i) => {
      const t = audioContext.currentTime + .02 + i * .09,
        o = audioContext.createOscillator(),
        gain = audioContext.createGain();
      o.type = 'sine';
      o.frequency.value = f;
      gain.gain.setValueAtTime(.0001, t);
      gain.gain.exponentialRampToValueAtTime(.075, t + .014);
      gain.gain.exponentialRampToValueAtTime(.0001, t + .33);
      o.connect(gain);
      gain.connect(audioContext.destination);
      o.start(t);
      o.stop(t + .35);
    });
  } catch {}
}

function announce(old, s) {
  if (!old || s.xp <= old.xp) return;
  const promoted = s.rankIndex > old.rankIndex;
  ring(promoted);
  showToast('+' + (s.xp - old.xp) + ' XP  ·  +' + t((s.coins - old.coins) + ' 코인', plural(s.coins - old.coins, 'coin')));
  if (promoted) {
    clearTimeout(confettiTimer);
    $('new-rank').textContent = t(s.rank + ' 승급', 'Promoted to ' + s.rank);
    $('promotion-badge').src = s.rankLadder[s.rankIndex].badge;
    $('celebrate').hidden = false;
    confettiTimer = setTimeout(() => $('celebrate').hidden = true, 2300)
  }
}
async function request(url, options) {
  let res;
  try {
    res = await fetch(url, options)
  } catch {
    throw Error(t('로컬 앱에 연결할 수 없습니다. 실행 창을 확인해 주세요.', 'Cannot reach the local app. Check the window it runs in.'))
  }
  const body = await res.json();
  if (!res.ok) throw Error(body.error || t('작업을 완료하지 못했습니다.', 'The action could not be completed.'));
  return body;
}
const post = (url, data) => request(url, {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json'
  },
  body: JSON.stringify(data)
});
async function commit(kind, data, id = uid()) {
  if (SHOWCASE) return;
  const payload = {
    kind,
    data,
    id
  };
  const old = state;
  ++version;
  let s;
  try {
    s = await post('/api/action', payload)
  } catch (err) {
    if (!err.message.includes(t('연결할 수 없', 'Cannot reach'))) throw err;
    s = await post('/api/action', payload);
  }
  ++version;
  state = s;
  render();
  announce(old, s);
  return id;
}
async function refresh() {
  if (busy || SHOWCASE && state) return;
  const token = version;
  try {
    const fresh = await request(SHOWCASE ? 'data/state.' + LANG + '.json' : '/api/state');
    if (token !== version || busy) return;
    state = fresh;
    render()
  } catch (err) {
    $('sync-warning').hidden = false;
    $('sync-warning').textContent = err.message
  }
}

function seasonStatus() {
  return Date.now() < state.seasonStart ? t('시즌 준비 기간', 'Preseason') : Date.now() < state.seasonEnd ? t('시즌 진행 중', 'Season in progress') : t('시즌 종료', 'Season ended')
}

function render() {
  if (!state) return;
  if (!currentPaper()) selected = active()?.paper || state.papers[state.papers.length - 1]?.id || '';
  view = Object.hasOwn(pages, location.hash.slice(1)) ? location.hash.slice(1) : 'arena';
  for (const id of Object.keys(pages)) $(id).hidden = id !== view;
  for (const a of document.querySelectorAll('.tabs a')) {
    if (a.hash === '#' + view) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  $('page-title').textContent = pages[view];
  document.title = pages[view] + ' · Paper League';
  document.body.dataset.skin = state.skin;
  document.body.dataset.decor = state.decor || '';
  document.querySelector('.rank-panel').dataset.decor = state.decor || '';
  $('coins').textContent = state.coins;
  $('coin-unit').textContent = t('코인', state.coins === 1 ? 'coin' : 'coins');
  $('sound').textContent = sound ? t('♪ 효과음 켜짐', '♪ Sound on') : t('효과음 꺼짐', 'Sound off');
  $('sound').setAttribute('aria-pressed', String(sound));
  const due = state.papers.filter(isDue).length;
  $('due-dot').textContent = due;
  $('due-dot').hidden = due === 0;
  $('sync-warning').hidden = !state.warnings;
  if (state.warnings) $('sync-warning').textContent = t('동기화 중이거나 확인이 필요한 기록 ' + state.warnings + '개가 있습니다. 원본 파일은 기록 폴더에 보관됩니다.', 'Records still syncing or needing a check: ' + state.warnings + '. The original files are kept in the records folder.');
  if (view === 'arena') arena();
  else if (view === 'ranks') ranksPage();
  else if (view === 'library') library();
  else if (view === 'graph') window.citationGraph.show(state.papers);
  else if (view === 'recall') recallPage();
  else if (view === 'challenges') challenges();
  else shop();
}

function rankProgress() {
  const next = state.nextRank;
  if (!next) return {remaining: 0, percent: 100, caption: t('최고 계급 달성', 'Top rank reached')};
  const remaining = next[0] - state.xp;
  const percent = 100 * (state.xp - state.rankFloor) / (next[0] - state.rankFloor);
  return {remaining, percent, caption: t(next[1] + '까지 ' + remaining.toLocaleString(LOCALE) + ' XP', remaining.toLocaleString(LOCALE) + ' XP to ' + next[1])};
}

function ranksPage() {
  const ladder = state.rankLadder;
  if (!ladder) {
    $('rank-summary').textContent = t('최신 등급표를 불러오려면 앱 실행 창을 종료하고 다시 실행해 주세요.', 'To load the latest ranks, close the window the app runs in and start it again.');
    $('rank-rows').replaceChildren();
    $('locate-rank').disabled = true;
    return;
  }
  const index = state.rankIndex;
  const current = ladder[index];
  const next = ladder[index + 1];
  const progress = rankProgress();
  const number = n => n.toLocaleString(LOCALE);
  $('rank-summary').innerHTML = `
    <div class="ladder-current">
      <span>${t(`현재 계급 · ${index + 1} / ${ladder.length}단계`, `Current rank · step ${index + 1} of ${ladder.length}`)}</span>
      <div class="current-badge"><img src="${esc(current.badge)}" alt=""><div>
        <h2>${esc(current.name)}</h2>${current.name === current.english ? '' : `<small lang="en">${esc(current.english)}</small>`}</div></div>
    </div>
    <div class="ladder-metric"><span>${t('내 누적 점수', 'My total XP')}</span><strong>${number(state.xp)} XP</strong></div>
    <div class="ladder-metric"><span>${next ? t('다음 승급까지', 'To the next promotion') : t('승급 현황', 'Promotion status')}</span>
      <strong>${next ? number(progress.remaining) + ' XP' : t('최고 계급 달성', 'Top rank reached')}</strong>
      ${next ? `<small>${esc(next.name)} · ${t(`누적 ${number(next.xp)} XP에서 승급`, `promotion at ${number(next.xp)} total XP`)}</small>` : ''}
    </div>
    <div class="rank-track ladder-track" role="progressbar" aria-label="${t('현재 계급 진행률', 'Progress through the current rank')}"
         aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(progress.percent)}">
      <i style="width:${progress.percent}%"></i>
    </div>`;
  $('rank-rows').innerHTML = ladder.map((rank, i) => {
    const isCurrent = i === index;
    const label = isCurrent ? t('현재', 'Current') : i === index + 1 ? t('다음', 'Next') : '';
    return `<tr ${isCurrent ? 'id="current-rank-row" aria-current="step"' : ''}>
      <td>${i + 1}</td>
      <th scope="row"><div class="ladder-rung"><img src="${esc(rank.badge)}" loading="lazy" width="100" height="50" alt=""><div>
        ${esc(rank.name)} ${label ? `<span class="tag">${label}</span>` : ''}
        ${rank.name === rank.english ? '' : `<small lang="en">${esc(rank.english)}</small>`}</div></div></th>
      <td>${number(rank.xp)}</td><td>${i <= index ? t('달성', 'Reached') : number(rank.xp - state.xp)}</td>
    </tr>`;
  }).join('');
  $('locate-rank').disabled = false;
}

function arena() {
  $('rank').textContent = state.rank;
  $('season-tag').textContent = seasonStatus();
  const climb = rankProgress();
  $('next-rank').textContent = climb.caption;
  $('xp').textContent = state.xp.toLocaleString(LOCALE) + t(' 누적 XP', ' total XP');
  $('xp-fill').style.width = climb.percent + '%';
  $('xp-fill').parentNode.setAttribute('aria-valuenow', Math.round(climb.percent));
  $('equipped').textContent = [state.skin, state.decor].filter(Boolean).map(key => state.shop[key].name).join(' · ');
  const badge = state.rankLadder[state.rankIndex].badge;
  if ($('crest').getAttribute('src') !== badge) $('crest').src = badge;
  $('trophy-plaque').hidden = !state.trophy;
  if (state.trophy) $('trophy-plaque').innerHTML = itemIcon(state.trophy) + esc(state.shop[state.trophy].name);
  $('reading-pet').hidden = !state.pet;
  if (state.pet) {
    const reading = Boolean(active());
    $('reading-pet').dataset.reading = String(reading);
    $('reading-pet').innerHTML = itemIcon(state.pet) + `<div><strong>${esc(state.shop[state.pet].name)}</strong><small>${reading ? t('함께 읽는 중', 'Reading with you') : t('책상에서 기다리는 중', 'Waiting at the desk')}</small></div>`;
  }
  const p = currentPaper(),
    el = $('reading');
  if (SHOWCASE) el.innerHTML = showcaseIntro();
  else if (!p) {
    el.innerHTML = '<div class="empty hero"><span class="eyebrow">' + t('첫 읽기', 'FIRST READ') + '</span><h2>' + t('어떤 논문으로 시작할까요?', 'Which paper will you start with?') + '</h2><p>' + t('제목 한 줄이면 서재에 담을 수 있습니다. 읽다 멈춘 자리와 그때 떠올린 생각을 남겨 보세요.', 'A title is all it takes to add a paper to your library. Note where you stopped and what you were thinking.') + '</p>' + button('add', t('첫 논문 등록', 'Add your first paper'), '', 'primary') + '</div>'
  } else {
    const opts = state.papers.map(q => `<option value="${q.id}" ${q.id===selected?'selected':''}>${esc(q.title)}</option>`).join('');
    const note = p.note || t('10분을 읽고 오늘 알게 된 점을 한 줄 남겨 보세요.', 'Read for 10 minutes, then write one line about what you learned today.');
    const running = active()?.paper === p.id,
      other = active() && !running;
    el.innerHTML = `<div class="read-head"><span class="eyebrow">${t('오늘의 읽기', "TODAY'S READING")}</span><select id="paper-select" aria-label="${t('읽을 논문 전환', 'Switch paper')}">${opts}</select></div><h2>${esc(p.title)}</h2>${memoButton(p)}<div><span class="tag">${progress(p)}</span> ${p.rating?' <span class="small">'+t('내 별점 ', 'My rating ')+p.rating+'/5</span>':''}</div>
    <div class="timer"><div class="digits"><div><span>${running?t('이번 읽기', 'This session'):t('최근 읽기', 'Last session')}</span><strong id="session-time">00:00</strong></div><div><span>${t('이 논문 누적', 'Paper total')}</span><b id="paper-time">00:00</b></div></div><div class="timer-actions">${button(running?'pause':'start',running?t('Ⅱ 일시정지', 'Ⅱ Pause'):sessions(p.id).length?t('▶ 이어서 읽기', '▶ Resume'):t('▶ 읽기 시작', '▶ Start reading'),p.id,'primary')}</div></div>
    ${other?`<p class="notice">${t('진행 중', 'In progress')} · ${esc(findPaper(active().paper)?.title)}. ${t('이 논문을 시작하면 이전 타이머가 멈춥니다.', 'Starting this paper stops that timer.')}</p>`:''}
    <span class="note-label">${t('내가 파악한 핵심 기여', 'Key contribution as I understand it')}</span><p class="draft-summary">${esc(note.length>200?note.slice(0,200)+'…':note)}</p>
    <div class="actions">${studyLink(p)}${p.full!==null?`<a class="button" href="${readerBase}/study.html?paper=${p.id}#next">${t('다음 논문 추천', 'Recommended next papers')}</a>`:''}${button('history',t('읽기 시간 내역', 'Reading time log'),p.id)}${(p.evidence||p.ai||p.excerpt)?button('note',t('이전 기여 기록', 'Earlier contribution record'),p.id,'ghost'):''}</div>
    <div class="read-actions">${readerLink(p)}${p.url?`<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${t('원문 링크 ↗', 'Link to paper ↗')}</a>`:''}<button class="link-button" data-do="research" data-id="${p.id}">${t('논문 연결 · 연구 질문', 'Paper links · Research questions')}</button><button class="link-button" data-do="metadata" data-id="${p.id}">${t('논문 정보 수정', 'Edit paper details')}</button></div>`;
    updateClock();
  }
  // A showcase has no sessions to order by, so it lists the papers that have reading time.
  const recent = state.papers.filter(q => !SHOWCASE || totalTime(q.id)).sort((a, b) => Math.max(b.updated, sessions(b.id)[0]?.start || 0) - Math.max(a.updated, sessions(a.id)[0]?.start || 0)).slice(0, 3);
  $('recent-list').innerHTML = recent.map(q => `<button class="shelf-row" data-do="choose" data-id="${q.id}"><strong>${esc(q.title)}</strong><small>${humanTime(totalTime(q.id))} ↗</small></button>`).join('') || empty(t('첫 논문을 등록하면 이곳에서 바로 이어 읽을 수 있습니다.', 'Add your first paper and you can pick it up again from here.'));
  const within = t => t !== null && t >= state.seasonStart && t < state.seasonEnd;
  const secs = state.sessions.filter(s => within(s.start)).reduce((n, s) => n + elapsed(s), 0);
  $('season-stats').innerHTML = '<div class="stats">' + [
    [state.papers.filter(p => within(p.full)).length + t('편', ''), t('기여 기록', 'Contributions')],
    [humanTime(secs), t('읽은 시간', 'Time read')],
    [state.seasonXP, t('시즌 XP', 'Season XP')]
  ].map(([v, l]) => `<div><b>${v}</b><span>${l}</span></div>`).join('') + '</div>';
}

function showcaseIntro() {
  const info = state.showcase, count = state.papers.length;
  const time = humanTime(state.sessions.reduce((n, s) => n + s.seconds, 0));
  return `<div class="showcase-intro"><span class="eyebrow">${t('열람 전용 전시판', 'READ-ONLY SHOWCASE')}</span>
    <h2>${esc(t(info.owner + '의 서재', info.owner + '’s library'))}</h2>
    <p>${t('Paper League는 논문 읽기를 계급이 오르는 시즌으로 바꾸는 앱입니다. 읽은 시간을 재고, 논문의 기여를 내 말로 적고, PDF를 읽은 AI 튜터에게 채점을 받을 때마다 XP가 쌓입니다. 이 페이지는 서재 하나를 보기만 할 수 있게 올려 둔 것입니다.', 'Paper League turns reading research papers into a ranked season. Timing your reading, writing a paper’s contribution in your own words and having an AI tutor that read the PDF grade it all earn XP. This page is a read-only view of one library.')}</p>
    <p class="small">${t(`논문 ${count}편 · 읽은 시간 ${time} · ${info.updated} 갱신`, `${plural(count, 'paper')} · ${time} of reading · updated ${info.updated}`)}</p>
    <div class="actions"><a class="button primary" href="#library">${t('서재 보기', 'Browse the library')}</a><a class="button" href="#graph">${t('인용 그래프', 'Citation graph')}</a><a class="button" href="tutorial.html">${t('사용 안내', 'Guide')}</a>${info.source ? `<a class="button" href="${esc(info.source)}" target="_blank" rel="noopener noreferrer">${t('직접 설치해 쓰기 ↗', 'Run your own ↗')}</a>` : ''}</div></div>`;
}

async function showcaseDialog() {
  const info = await request('/api/showcase'), count = info.papers.length;
  const rows = info.papers.map(p => `<li><strong>${esc(p.title)}</strong>${p.memo ? `<small>${esc(p.memo)}</small>` : ''}${p.memoEn && p.memoEn !== p.memo ? `<small lang="en">${esc(p.memoEn)}</small>` : ''}</li>`).join('');
  openModal(t('전시판 갱신', 'Publish showcase'),
    info.problem || t(`아래 내용을 ${info.url} 에 올립니다. 누구나 볼 수 있는 주소입니다.`, `This goes to ${info.url}, where anyone can read it.`),
    input('showcase-owner', t('서재 주인 이름', 'Library owner’s name'), info.owner, 80) +
    `<p class="small">${t('올라가는 것: 논문의 제목·링크·발표처·발표 시점·소속, 한 줄 메모, 인용 관계, 논문별 읽기 시간 합계, 계급과 XP.', 'Published: each paper’s title, link, venue, date and affiliations, the one-line memos, which papers cite which, total reading time per paper, and your rank and XP.')}</p>
    <p class="small">${t('올라가지 않는 것: PDF, 원문 발췌, 기여 기록, 논술 답안과 점수, 튜터와의 대화, 읽은 시각.', 'Kept on this computer: PDFs, excerpts, your contribution records, essay answers and scores, conversations with the tutor, and the times you read.')}</p>
    <details class="showcase-papers" open><summary>${t(`논문 ${count}편과 한 줄 메모`, `${plural(count, 'paper')} and their one-line memos`)}</summary><ol>${rows}</ol></details>` +
    (info.published ? `<p class="small">${t('마지막 갱신 · ', 'Last published · ')}${displayStamp(info.published)}</p>` : '') +
    '<div class="actions">' + button('showcase-publish', t('확인하고 올리기', 'Publish'), '', 'primary') + '</div>');
  if (info.problem) document.querySelector('[data-do="showcase-publish"]').disabled = true;
}

function updateClock() {
  const el = $('session-time'),
    p = currentPaper();
  if (!p || !el) return;
  const s = sessions(p.id)[0];
  el.textContent = duration(s ? elapsed(s) : 0);
  $('paper-time').textContent = duration(totalTime(p.id))
}

const titleOrder = new Intl.Collator(LANG, {numeric: true, sensitivity: 'base'});

function compareLibraryPapers(a, b, order) {
  const byTitle = titleOrder.compare(a.title, b.title);
  if (order === 'title-asc') return byTitle;
  if (order === 'title-desc') return -byTitle;
  const first = a.bibliography?.date || '', second = b.bibliography?.date || '';
  if (!first || !second) return Number(!first) - Number(!second) || byTitle;
  const byDate = first.localeCompare(second);
  return (order === 'oldest' ? byDate : -byDate) || byTitle;
}

function publicationDetails(info) {
  if (!info) return '<p class="small">' + t('서지정보 확인 중…', 'Checking bibliographic details...') + '</p>';
  const [year, month, day] = (info.date || '').split('-');
  const date = year ? t(year + '년' + (month ? ' ' + Number(month) + '월' : '') + (day ? ' ' + Number(day) + '일' : ''),
    new Date(Date.UTC(year, (month || 1) - 1, day || 1)).toLocaleDateString('en-US', {timeZone: 'UTC', year: 'numeric', month: month && 'long', day: day && 'numeric'})) : t('미확인', 'Unknown');
  const venue = info.sourceUrl && info.venue
    ? `<a href="${esc(info.sourceUrl)}" target="_blank" rel="noopener noreferrer">${esc(info.venue)} ↗</a>` : esc(info.venue || t('미확인', 'Unknown'));
  return `<dl class="paper-publication">
    <div><dt>${esc(info.dateLabel || t('발표 시점', 'Published'))}</dt><dd>${esc(date)}</dd></div>
    <div><dt>${t('발표처', 'Venue')}</dt><dd>${venue}</dd></div>
    <div class="paper-affiliations"><dt>${t('저자 소속', 'Affiliations')}</dt><dd>${esc(info.affiliations?.join(' · ') || t('미확인', 'Unknown'))}${info.affiliationNote ? `<small>${esc(info.affiliationNote)}</small>` : ''}</dd></div>
  </dl>`;
}

function searchText(value) {
  return value.normalize('NFKD').replace(/\p{M}/gu, '').normalize('NFC')
    .toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

// Search variants for the institutions named in the library, including their common Korean names.
const affiliationNames = [
  ['Carnegie Mellon University', 'CMU', '카네기멜런대학교', '카네기 멜런 대학교'],
  ['Descript', '디스크립트'],
  ['Facebook', '페이스북', 'Meta', '메타'],
  ['서울대학교', '서울대', 'Seoul National University', 'SNU'],
  ['University of California Los Angeles', 'UCLA', '캘리포니아대학교 로스앤젤레스'],
  ['한국전자통신연구원', 'ETRI', 'Electronics and Telecommunications Research Institute'],
  ['University of Illinois Urbana Champaign', 'UIUC', '일리노이대학교 어배너 섐페인'],
  ['Indiana University Bloomington', '인디애나대학교 블루밍턴'],
  ['Arizona State University', 'ASU', '애리조나주립대학교'],
  ['McGill University', '맥길대학교'],
  ['Universität Tübingen', 'University of Tübingen', '튀빙겐대학교'],
  ['National Taiwan University', '국립대만대학교'],
  ['Academia Sinica', '대만 중앙연구원'],
  ['National Chiao Tung University', 'NCTU', '국립교통대학교'],
  ['Concordia University', '콘코디아대학교'],
  ['Mila', 'Quebec AI Institute', '밀라'],
  ['Avignon Université', 'Avignon University', '아비뇽대학교'],
  ['Université de Montréal', 'University of Montreal', '몬트리올대학교'],
  ['Université Laval', 'Laval University', '라발대학교']
].map(names => names.map(searchText));

function matchesLibrarySearch(paper, query) {
  if (!query || searchText(paper.title).includes(query)) return true;
  return (paper.bibliography?.affiliations || []).some(affiliation => {
    const name = searchText(affiliation);
    if (name.includes(query)) return true;
    const wholeName = ' ' + name + ' ';
    return affiliationNames.some(names => names.some(alias => wholeName.includes(' ' + alias + ' ')) &&
      names.some(alias => alias.includes(query)));
  });
}

function venueSeries(venue) {
  // Keep the year on the card, but group editions of a conference into one filter option.
  const name = (venue || '').replace(/\s+논문집$/, '')
    .replace(/^(?:19|20)\d{2}\s+|\s+(?:19|20)\d{2}(?=\)|$)/g, '').trim();
  if (/^(?:IEEE\s+)?(?:ICASSP|International Conference on Acoustics,? Speech,? and Signal Processing(?:\s*\(ICASSP\))?)$/i.test(name)) return 'IEEE ICASSP';
  return name;
}

function updateLibraryFilter(select, values) {
  const options = [...new Set(values.filter(Boolean))];
  const isYear = select.id === 'library-year';
  options.sort(isYear ? (a, b) => b.localeCompare(a) : titleOrder.compare);
  if (values.includes('')) options.push(t('미확인', 'Unknown'));
  const unchanged = options.length + 1 === select.length &&
    options.every((value, i) => select.options[i + 1].value === value);
  if (unchanged) return;
  const previous = select.value;
  select.replaceChildren(select.options[0], ...options.map(value =>
    new Option(isYear && value !== t('미확인', 'Unknown') ? value + t('년', '') : value, value)));
  select.value = options.includes(previous) ? previous : '';
}

function library() {
  const year = $('library-year'), venue = $('library-venue');
  const entries = state.papers.map(paper => ({
    paper, year: (paper.bibliography?.date || '').slice(0, 4), venue: venueSeries(paper.bibliography?.venue)
  }));
  updateLibraryFilter(year, entries.map(entry => entry.year));
  updateLibraryFilter(venue, entries.map(entry => entry.venue));
  const q = searchText($('search').value);
  const order = $('library-sort').value;
  const papers = entries.reverse().filter(entry =>
    (!year.value || (entry.year || t('미확인', 'Unknown')) === year.value) &&
    (!venue.value || (entry.venue || t('미확인', 'Unknown')) === venue.value) &&
    matchesLibrarySearch(entry.paper, q)).map(entry => entry.paper);
  if (order !== 'added') papers.sort((a, b) => compareLibraryPapers(a, b, order));
  const filtered = Boolean($('search').value || year.value || venue.value);
  const count = filtered ? t(`전체 ${entries.length}편 중 ${papers.length}편`, `${papers.length} of ${plural(entries.length, 'paper')}`) : t(`전체 ${entries.length}편`, plural(entries.length, 'paper'));
  if ($('library-count').textContent !== count) $('library-count').textContent = count;
  $('library-clear').hidden = !filtered;
  $('library-list').innerHTML = papers.map(p => `<article class="item row-end">
    <div><span class="tag">${progress(p)}</span><h3>${esc(p.title)}</h3>${memoButton(p)}
      ${publicationDetails(p.bibliography)}
      <p class="small">${t(`${humanTime(totalTime(p.id))} 읽음 · ${sessionCount(p)}회`, `${humanTime(totalTime(p.id))} read · ${plural(sessionCount(p), 'session')}`)}${p.rating?t(' · 별점 ', ' · rating ')+p.rating+'/5':''}</p></div>
    <div class="actions">${SHOWCASE ? paperLink(p) : readerLink(p) + studyLink(p) + button('choose',t('이어 읽기', 'Continue'),p.id) + button('history',t('시간 내역', 'Time log'),p.id)}</div>
  </article>`).join('') || empty(filtered ? t('조건에 맞는 논문이 없습니다.', 'No papers match these filters.') : t('아직 등록한 논문이 없습니다.', 'No papers added yet.'));
}

function recallPage() {
  const papers = state.papers.filter(p => p.full !== null).sort((a, b) => (a.reviewed !== null) - (b.reviewed !== null) || a.full - b.full);
  $('recall-list').innerHTML = papers.map(p => {
    const due = p.full + 3 * DAY,
      ready = isDue(p),
      done = p.reviewed !== null;
    return `<article class="item row-end"><div><span class="tag">${done?t('회상 완료', 'Recall done'):ready?t('도전 가능', 'Ready'):t('준비 중', 'Not due yet')}</span><h3>${esc(p.title)}</h3><p class="small">${done?t(displayDate(p.reviewed)+' 대조 완료', 'Compared on '+displayDate(p.reviewed)):t(displayStamp(due)+'부터 · +20 XP', 'From '+displayStamp(due)+' · +20 XP')}</p></div>${done||ready?button('recall',done?t('내 답 보기', 'View my answer'):p.recall?t('대조 이어가기', 'Continue comparing'):t('회상 도전', 'Try recall'),p.id,done?'':'primary'):''}</article>`;
  }).join('') || empty(t('핵심 기여와 근거를 기록한 첫 논문이 이곳에 표시됩니다.', 'The first paper whose contribution and evidence you record will appear here.'));
}

function challenges() {
  const full = state.papers.filter(p => p.full !== null).length,
    review = state.papers.filter(p => p.reviewed !== null).length;
  const goals = [
    [t('첫 기여', 'First contribution'), t('논문의 새로움과 원문 근거를 기록하기', 'Record what is new in a paper and the evidence for it'), full, 1],
    [t('기억의 메달', 'Memory medal'), t('3일 뒤 회상하고 원문 기록과 대조하기', 'Recall a paper after three days and compare with your record'), review, 1],
    [t('연결의 상패', 'Connection trophy'), t('두 논문을 비교한 메모 직접 남기기', 'Write your own note comparing two papers'), state.links.length, 3],
    [t('질문 수집가', 'Question collector'), t('직접 확인해 보고 싶은 질문 남기기', 'Write down a question you want to test yourself'), state.questions.length, 3],
    [t('열 편의 서가', 'Ten-paper shelf'), t('논문 열 편의 기여와 근거 기록하기', 'Record the contribution and evidence of ten papers'), full, 10]
  ];
  $('achievements').innerHTML = '<div class="achievement-grid">' + goals.map(([name, desc, n, goal]) => `<article class="achievement"><small>${n>=goal?t('◆ 획득 완료', '◆ Earned'):t('◇ 도전 중', '◇ In progress')}</small><h3>${name}</h3><p class="small">${desc}</p><progress value="${Math.min(n,goal)}" max="${goal}"></progress><small>${Math.min(n,goal)} / ${goal}</small></article>`).join('') + '</div>';
  $('question-goal').textContent = t(state.questions.length + '개 기록 · 첫 목표 3개', plural(state.questions.length, 'question') + ' recorded · first goal 3');
  $('questions').innerHTML = [...state.questions].reverse().map(q => `<article class="item"><h3>${esc(q.note)}</h3><p class="small">${esc(findPaper(q.paper)?.title)}</p></article>`).join('') || empty(t('아레나에서 논문을 고른 뒤 ‘논문 연결 · 연구 질문’으로 첫 질문을 남겨 보세요.', 'Pick a paper in the arena, then use “Paper links · Research questions” to write your first question.'));
  $('links').innerHTML = state.links.length ? '<h3>' + t('직접 남긴 비교 메모', 'My comparison notes') + '</h3>' + [...state.links].reverse().map(l => `<article class="item"><h3>${esc(findPaper(l.a)?.title)} ↔ ${esc(findPaper(l.b)?.title)}</h3><p>${esc(l.note)}</p></article>`).join('') : '';
}

function itemIcon(key) {
  return `<img class="item-icon" src="assets/items/${esc(key)}.png" alt="">`;
}

function shopCover(key, item) {
  if (item.type === 'skin') {
    return `<div class="shop-cover skin-sample" data-skin="${key}" aria-hidden="true">
      <div class="mini-window"><i></i><b></b><em></em></div></div>`;
  }
  if (item.type === 'decor') {
    return `<div class="shop-cover pattern-sample" data-decor="${key}" aria-hidden="true"></div>`;
  }
  return `<div class="shop-cover still-life ${item.type}" aria-hidden="true">${itemIcon(key)}</div>`;
}

function shop() {
  const entries = Object.entries(state.shop);
  const filters = $('shop-filters');
  if (!filters.childElementCount) {
    filters.innerHTML = Object.entries(shopSections).map(([key, name]) =>
      `<button type="button" data-do="shop-filter" data-id="${key}">${name}</button>`).join('');
  }
  for (const tab of filters.children) tab.setAttribute('aria-pressed', String(tab.dataset.id === shopFilter));
  const focused = document.activeElement;
  const restore = $('shop-items').contains(focused) ? focused.dataset : null;
  const visible = entries.filter(([key, item]) => shopFilter === 'all' ||
    (shopFilter === 'owned' ? state.owned.includes(key) : item.type === shopFilter));
  visible.sort((a, b) => a[1].price - b[1].price);
  $('shop-items').innerHTML = '<div class="shop-grid">' + visible.map(([key, item]) => {
    const own = state.owned.includes(key);
    const worn = state[item.type] === key;
    const short = Math.max(0, item.price - state.coins);
    const locked = !own && short > 0;
    const permanent = worn && key === 'midnight';
    const verb = worn ? 'unequip' : own ? 'equip' : 'buy';
    const label = permanent ? t('기본 테마', 'Default theme') : worn ? t('장착 해제', 'Unequip') : own ? t('장착하기', 'Equip') : locked ? t(short + ' 코인 부족', plural(short, 'coin') + ' short') : t('구매하기', 'Buy');
    return `<article class="shop-card" data-item="${key}">
      <button class="preview-cover" type="button" data-do="preview" data-id="${key}" aria-label="${esc(t(item.name + ' 미리보기', 'Preview ' + item.name))}">
        ${shopCover(key, item)}<span class="preview-label">${t('미리보기 ↗', 'Preview ↗')}</span></button>
      <div class="card-meta"><small>${shopSections[item.type]}</small>${worn ? '<b>' + t('장착 중', 'Equipped') + '</b>' : own ? '<b>' + t('보유 중', 'Owned') + '</b>' : ''}</div>
      <h3>${esc(item.name)}</h3><p class="small card-description">${esc(item.description)}</p>
      <div class="shop-buy"><span class="price"><i class="coin" aria-hidden="true"></i>${item.price}</span>
      <button type="button" class="button ${!worn&&!locked?'primary':''}" data-do="${verb}" data-id="${key}" ${permanent||locked?'disabled':''}>${label}</button></div></article>`;
  }).join('') + '</div>';
  if (restore) {
    const card = $('shop-items').querySelector(`[data-item="${CSS.escape(restore.id)}"]`);
    (card?.querySelector(`[data-do="${CSS.escape(restore.do)}"]:not(:disabled)`) ||
     card?.querySelector('.shop-buy button:not(:disabled)') || card?.querySelector('.preview-cover'))?.focus({preventScroll:true});
  }
}

function previewItem(key) {
  const item = state.shop[key];
  const outfit = {skin: state.skin, decor: state.decor, pet: state.pet, trophy: state.trophy, [item.type]: key};
  const badge = state.rankLadder[state.rankIndex].badge;
  const caption = [outfit.skin, outfit.decor, outfit.pet, outfit.trophy].filter(Boolean).map(k => state.shop[k].name).join(' · ');
  openModal(t(item.name + ' 미리보기', item.name + ' preview'), item.description,
    `<div class="outfit-preview" data-skin="${outfit.skin}" data-decor="${outfit.decor || ''}">
      <img class="preview-rank" src="${esc(badge)}" alt="${esc(state.rank)}">
      <div class="preview-accessories">${outfit.pet ? itemIcon(outfit.pet) : ''}${outfit.trophy ? itemIcon(outfit.trophy) : ''}</div>
    </div><p class="outfit-caption">${esc(caption)}</p>` + button('close', t('상점으로 돌아가기', 'Back to shop')));
}

function openModal(title, desc, body, pid = null) {
  ++modalEpoch;
  modalPaper = pid;
  $('modal-body').innerHTML = `<h2>${esc(title)}</h2><p class="description">${esc(desc)}</p>${body}<div id="form-error" class="inline-error" role="alert" hidden></div>`;
  if (!$('modal').open) $('modal').showModal();
  $('modal').scrollTop = 0;
}

function closeModal() {
  $('modal').close();
  modalPaper = null;
  ++modalEpoch
}

function addDialog(p = null) {
  openModal(p ? t('논문 정보 수정', 'Edit paper details') : t('논문 등록', 'Add paper'), p ? t('제목과 원문 링크를 수정하거나 PDF를 추가할 수 있습니다.', 'Edit the title and the link, or add a PDF.') : t('제목만 입력하면 바로 읽기를 시작할 수 있습니다.', 'Enter a title and you can start reading right away.'),
    input('add-title', t('논문 제목', 'Paper title'), p?.title || '', 350) + input('add-url', t('DOI 또는 원문 링크 <span class="hint">· 선택</span>', 'DOI or link to the paper <span class="hint">· optional</span>'), p?.url || '', 2048) +
    formField('add-pdf', t('PDF 보관 <span class="hint">· 선택, 최대 100 MB</span>', 'PDF to keep <span class="hint">· optional, up to 100 MB</span>'), '<input type="file" id="add-pdf" accept="application/pdf,.pdf">') +
    '<div class="actions">' + button(p ? 'update-paper' : 'create', p ? t('변경 저장', 'Save changes') : t('서재에 등록', 'Add to library'), p?.id || '', 'primary') + '</div>');
  $('add-title').focus();
}

function noteDialog(p) {
  const draft = readLocal(draftKey(p.id), {}),
    n = {
      ...p,
      ...draft
    };
  const rating = Array.from({
    length: 6
  }, (_, i) => `<option value="${i}" ${n.rating===i?'selected':''}>${i?i+' / 5':t('미평가', 'Not rated')}</option>`).join('');
  openModal(t('기여와 근거', 'Contribution and evidence'), p.title,
    textarea('note', t('기존 방법에서 무엇을 바꿨나요?', 'What did the paper change from earlier methods?'), n.note) + input('evidence', t('원문 근거 <span class="hint">· 그림, 표 또는 쪽 번호</span>', 'Evidence in the paper <span class="hint">· figure, table or page number</span>'), n.evidence) +
    formField('rating', t('내 흥미도', 'My interest'), `<select id="rating">${rating}</select>`) +
    `<details id="ai-box" ${n.excerpt||p.ai?'open':''}><summary>${t('원문 발췌와 AI 피드백', 'Excerpt and AI feedback')}</summary>${textarea('excerpt',t('내 해석과 대조할 원문 발췌', 'Excerpt from the paper to check my reading against'),n.excerpt,12000)}
    <p class="notice">${t('검토를 누르면 이 기기의 Codex CLI가 논문 제목, 내가 쓴 기여, 선택한 발췌를 AI에 보냅니다.', 'Review with AI sends the paper title, your contribution and the excerpt to the AI through the Codex CLI on this device.')}</p><div class="actions">${button('ai',t('AI로 검토', 'Review with AI'),p.id)}${button('copy-prompt',t('검토 요청 복사', 'Copy review request'),p.id,'ghost')}</div><p id="ai-status" class="small" role="status"></p>
    <div id="ai-result" class="feedback" ${p.ai?'':'hidden'}>${p.ai?esc(p.ai.text):''}</div></details>
    <div class="actions">${button('save-full',p.full!==null?t('수정 저장', 'Save changes'):t('기여·근거 완료 · +', 'Finish contribution and evidence · +')+(p.partial?25:30)+' XP',p.id,'primary')}${p.full===null?button('save-partial',p.partial?t('한 줄 수정', 'Update the one line'):t('한 줄만 저장 · +5 XP', 'Save one line only · +5 XP'),p.id):''}</div>`, p.id);
  const saveDraft = () => writeLocal(draftKey(p.id), noteData());
  for (const id of ['note', 'evidence', 'rating', 'excerpt']) $(id).addEventListener('input', saveDraft);
  if (p.ai && (p.ai.note !== n.note || p.ai.excerpt !== n.excerpt)) $('ai-status').textContent = t('이전 기여와 발췌를 기준으로 받은 피드백입니다.', 'This feedback was given for an earlier contribution and excerpt.');
  $('note').focus();
}

function noteData() {
  return {
    note: $('note').value.trim(),
    evidence: $('evidence').value.trim(),
    rating: Number($('rating').value),
    excerpt: $('excerpt').value.trim()
  }
}

function historyDialog(p) {
  const list = sessions(p.id).map(s => `<div class="session-row"><div><strong>${duration(elapsed(s))}</strong><br><small>${displayStamp(s.start)}${s.corrected?t(' · 수정됨', ' · edited'):''}${s.end===null?t(' · 진행 중', ' · in progress'):''}</small></div>${button(s.end===null?'pause':'edit-time',s.end===null?t('멈추기', 'Stop'):t('시간 수정', 'Edit time'),s.end===null?p.id:s.id,'smallbtn')}</div>`).join('');
  openModal(t('읽기 시간 내역', 'Reading time log'), p.title + t(' · 누적 ' + humanTime(totalTime(p.id)), ' · ' + humanTime(totalTime(p.id)) + ' in total'), list || empty(t('아직 기록된 읽기 시간이 없습니다.', 'No reading time recorded yet.')), p.id);
}

function timeDialog(s) {
  const p = findPaper(s.paper);
  openModal(t('실제 읽은 시간', 'Time actually read'), p.title + ' · ' + displayStamp(s.start),
    '<p class="description">' + t('측정한 시간이 맞으면 완료하세요. 자리를 비웠다면 아래에서 수정할 수 있습니다.', 'If the measured time is right, select Done. If you stepped away, correct it below.') + '</p><div class="pair">' +
    formField('time-min', t('분', 'Minutes'), `<input id="time-min" type="number" min="0" max="527040" value="${Math.floor(s.seconds/60)}">`) +
    formField('time-sec', t('초', 'Seconds'), `<input id="time-sec" type="number" min="0" max="59" value="${s.seconds%60}">`) + '</div><div class="actions">' + button('save-time', t('완료', 'Done'), s.id, 'primary') + '</div>', p.id);
}

function recallDialog(p) {
  if (!p.recall) {
    openModal(t('기억에서 꺼내기', 'Recall from memory'), p.title + t(' · 원문을 덮고 적어 보세요.', ' · Close the paper and write.'),
      textarea('answer', t('기존 방법에서 무엇을 바꿨고, 무엇이 근거였나요?', 'What did the paper change from earlier methods, and what was the evidence?'), readLocal('recall.' + p.id, '')) + '<div class="actions">' + button('recall-answer', t('내 답을 고정하고 대조하기', 'Lock my answer and compare'), p.id, 'primary') + '</div>', p.id);
    $('answer').addEventListener('input', () => writeLocal('recall.' + p.id, $('answer').value));
    return
  }
  openModal(t('처음 기록과 대조', 'Compare with the first record'), p.title, `<div class="compare"><div><small>${t('기억에서 꺼낸 답', 'Answer from memory')}</small><blockquote>${esc(p.recall.answer)}</blockquote></div><div><small>${t('당시 기록한 기여', 'Contribution recorded at the time')}</small><blockquote>${esc(p.recall.original)}</blockquote></div><p class="small">${t('원문 근거', 'Evidence in the paper')} · ${esc(p.recall.evidence)}</p></div><div class="actions">${p.reviewed!==null?button('close',t('확인', 'OK'),'','primary'):button('recall-done',t('대조 완료 · +20 XP', 'Finish comparing · +20 XP'),p.id,'primary')}</div>`, p.id);
}

function researchDialog(p) {
  const others = state.papers.filter(q => q.id !== p.id);
  openModal(t('논문 연결 · 연구 질문', 'Paper links · Research questions'), p.title, textarea('rq', t('직접 확인해 보고 싶은 연구 질문', 'A research question you want to test yourself'), '', 1500) + '<div class="actions">' + button('save-question', t('질문 남기기', 'Save question'), p.id, 'primary') + '</div><hr>' +
    (others.length ? formField('other', t('연결할 논문', 'Paper to link'), '<select id="other">' + others.map(q => `<option value="${q.id}">${esc(q.title)}</option>`).join('') + '</select>') + textarea('relationship', t('두 논문은 어디에서 만나거나 갈라지나요?', 'Where do the two papers meet or part ways?'), '', 1500) + '<div class="actions">' + button('save-link', t('연결 기록', 'Save link'), p.id) + '</div>' : empty(t('두 번째 논문을 등록하면 연결할 수 있습니다.', 'Add a second paper to link the two.'))), p.id);
}
async function choose(id) {
  if (!findPaper(id)) return;
  const s = active();
  if (s && s.paper !== id) {
    await commit('pause', {
      session: s.id
    });
    showToast(t('이전 논문의 읽기 시간을 저장했습니다. 시간 내역에서 수정할 수 있습니다.', 'Saved the reading time for the previous paper. You can correct it in the time log.'))
  }
  selected = id;
  writeLocal('selected', id);
  location.hash = 'arena';
  render();
}
async function aiReview(p, copy) {
  const note = $('note').value.trim(),
    excerpt = $('excerpt').value.trim();
  if (!note || !excerpt) throw Error(t('내가 쓴 핵심 기여와 대조할 원문 발췌를 입력해 주세요.', 'Enter your key contribution and an excerpt to check it against.'));
  const payload = {
    title: p.title,
    note,
    excerpt
  };
  if (copy) {
    const text = t('아래 원문 발췌만 근거로 내 기여 문장을 검토해 주세요. 지지하는 점, 과장되거나 근거가 부족한 점, 다시 확인할 질문 하나를 한국어로 답해 주세요.\n\n', 'Review my contribution statement using only the excerpt below. Answer in English with what the excerpt supports, what is overstated or lacks evidence, and one question to check again.\n\n') + JSON.stringify(payload, null, 2);
    try {
      await navigator.clipboard.writeText(text);
      showToast(t('검토 요청을 복사했습니다.', 'Copied the review request.'))
    } catch {
      $('ai-result').hidden = false;
      $('ai-result').textContent = text
    }
    return;
  }
  if (aiPending) throw Error(t('이 컴퓨터에서 이미 한 건의 AI 피드백을 기다리고 있습니다.', 'This computer is already waiting for one AI feedback request.'));
  const epoch = modalEpoch;
  aiPending = true;
  $('ai-status').textContent = t('선택한 발췌를 검토하고 있습니다…', 'Reviewing the selected excerpt...');
  const trigger = $('ai-box').querySelector('[data-do=ai]');
  trigger.disabled = true;
  try {
    const reply = await post('/api/feedback', payload);
    await commit('ai', {
      paper: p.id,
      note,
      excerpt,
      text: reply.text
    });
    if ($('modal').open && modalEpoch === epoch) {
      $('ai-result').textContent = reply.text;
      $('ai-result').hidden = false;
      $('ai-status').textContent = t('이 기여와 발췌에 대한 피드백을 저장했습니다.', 'Saved the feedback for this contribution and excerpt.')
    } else showToast(t('AI 피드백을 해당 논문에 저장했습니다.', 'Saved the AI feedback to the paper.'));
  } catch (error) {
    if (modalEpoch === epoch && $('ai-status')) $('ai-status').textContent = error.message;
    else showToast(error.message)
  } finally {
    aiPending = false;
    if (trigger.isConnected) trigger.disabled = false
  }
}
async function action(name, id, b) {
  const p = findPaper(id);
  switch (name) {
    case 'add':
      return addDialog();
    case 'metadata':
      return addDialog(p);
    case 'memo':
      return openPaperMemo(p, memo => commit('paper_memo', {paper:id, memo}));
    case 'close':
      return closeModal();
    case 'showcase':
      return showcaseDialog();
    case 'showcase-publish': {
      b.disabled = true;
      b.textContent = t('올리는 중...', 'Publishing...');
      try {
        const result = await post('/api/showcase', {owner: $('showcase-owner').value});
        closeModal();
        return showToast(t('전시판을 올렸습니다 · ', 'Showcase published · ') + result.url);
      } finally {
        b.disabled = false;
        b.textContent = t('확인하고 올리기', 'Publish');
      }
    }
    case 'update-paper':
    case 'create': {
      const title = $('add-title').value.trim(),
        url = $('add-url').value.trim(),
        file = $('add-pdf').files[0];
      if (!title) throw Error(t('논문 제목을 입력해 주세요.', 'Enter the paper title.'));
      let pdf = p?.pdf || '';
      if (file) {
        if (file.size > 100 * 1024 * 1024) throw Error(t('100 MB 이하의 PDF를 선택해 주세요.', 'Choose a PDF of 100 MB or less.'));
        const res = await request('/api/pdf', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/pdf'
          },
          body: file
        });
        pdf = res.pdf
      }
      if (name === 'update-paper') {
        await commit('paper_edit', {
          paper: id,
          title,
          url,
          pdf
        });
        closeModal();
        showToast(t('논문 정보를 수정했습니다.', 'Updated the paper details.'));
        return
      }
      const pid = await commit('paper', {
        title,
        url,
        pdf
      });
      closeModal();
      await choose(pid);
      showToast(t('논문을 서재에 담았습니다.', 'Added the paper to your library.'));
      return;
    }
    case 'choose':
      return choose(id);
    case 'start':
      await commit('start', {
        paper: id
      });
      showToast(t('읽기 시간을 측정합니다.', 'Timing your reading.'));
      return;
    case 'pause': {
      const s = active();
      if (!s || s.paper !== id) return;
      await commit('pause', {
        session: s.id
      });
      return timeDialog(state.sessions.find(row => row.id === s.id));
    }
    case 'edit-time':
      return timeDialog(state.sessions.find(s => s.id === id));
    case 'save-time': {
      const m = $('time-min'),
        s = $('time-sec');
      if (m.value === '' || s.value === '' || !m.checkValidity() || !s.checkValidity()) throw Error(t('분과 초를 확인해 주세요. 초는 0~59까지 입력할 수 있습니다.', 'Check the minutes and seconds. Seconds must be between 0 and 59.'));
      const seconds = Number(m.value) * 60 + Number(s.value),
        session = state.sessions.find(v => v.id === id);
      if (session.seconds !== seconds) await commit('correct', {
        session: id,
        seconds
      });
      closeModal();
      showToast(t('읽은 시간을 저장했습니다.', 'Saved the reading time.'));
      return;
    }
    case 'history':
      return historyDialog(p);
    case 'note':
      return noteDialog(p);
    case 'save-partial':
    case 'save-full': {
      const d = noteData(),
        s = active(),
        sid = s?.paper === id ? s.id : null,
        old = state.xp;
      await commit(name === 'save-full' ? 'full' : 'partial', {
        paper: id,
        ...d,
        stopSession: sid
      });
      writeLocal(draftKey(id), null);
      closeModal();
      if (old === state.xp) showToast(t('수정한 기록을 저장했습니다.', 'Saved your changes.'));
      if (sid) timeDialog(state.sessions.find(row => row.id === sid));
      return;
    }
    case 'copy-prompt':
      return aiReview(p, true);
    case 'ai':
      return aiReview(p, false);
    case 'research':
      return researchDialog(p);
    case 'save-question':
      await commit('question', {
        paper: id,
        note: $('rq').value
      });
      closeModal();
      return;
    case 'save-link':
      await commit('link', {
        paper: id,
        other: $('other').value,
        note: $('relationship').value
      });
      closeModal();
      return;
    case 'recall':
      return recallDialog(p);
    case 'recall-answer':
      await commit('recall_answer', {
        paper: id,
        answer: $('answer').value
      });
      writeLocal('recall.' + id, null);
      return recallDialog(findPaper(id));
    case 'recall-done':
      await commit('recall_done', {
        paper: id
      });
      closeModal();
      return;
    case 'buy':
      await commit('buy', {
        item: id
      });
      showToast(t(state.shop[id].name + ' 획득! 장착하면 아레나에 표시됩니다.', 'You got ' + state.shop[id].name + '. Equip it to show it in the arena.'));
      ring();
      return;
    case 'equip':
      await commit('equip', {
        item: id
      });
      showToast(state.shop[id].name + t(' 장착 완료', ' equipped'));
      return;
    case 'unequip':
      await commit('unequip', {item: id});
      showToast(state.shop[id].name + t(' 장착 해제', ' unequipped'));
      return;
    case 'shop-filter':
      shopFilter = id;
      return shop();
    case 'preview':
      return previewItem(id);
  }
}
document.addEventListener('click', async event => {
  const b = event.target.closest('[data-do]');
  if (!b || !state || b.disabled) return;
  const name = b.dataset.do;
  if (SHOWCASE) {
    // The one thing a row does in a showcase is open its paper.
    const url = name === 'choose' && findPaper(b.dataset.id)?.url;
    if (url) window.open(url, '_blank', 'noopener');
    return;
  }
  if (name === 'ai') {
    aiReview(findPaper(b.dataset.id), false).catch(fail);
    return
  }
  if (busy) return;
  busy = true;
  ++version;
  try {
    await action(name, b.dataset.id, b)
  } catch (error) {
    fail(error)
  } finally {
    busy = false
  }
});
document.addEventListener('change', async e => {
  if (e.target.id !== 'paper-select' || busy) return;
  busy = true;
  ++version;
  try {
    await choose(e.target.value)
  } catch (error) {
    fail(error);
    render()
  } finally {
    busy = false
  }
});
$('search').addEventListener('input', () => state && library());
for (const id of ['library-year', 'library-venue']) $(id).addEventListener('change', library);
$('library-clear').addEventListener('click', () => {
  for (const id of ['search', 'library-year', 'library-venue']) $(id).value = '';
  library();
  $('search').focus();
});
const librarySort = $('library-sort');
librarySort.value = readLocal('library-sort', 'newest');
if (!librarySort.value) librarySort.value = 'newest';
librarySort.addEventListener('change', () => {
  writeLocal('library-sort', librarySort.value);
  if (state) library();
});
$('locate-rank').addEventListener('click', () => {
  $('current-rank-row')?.scrollIntoView({block: 'center'});
});
$('sound').addEventListener('click', () => {
  sound = !sound;
  writeLocal('sound', sound);
  if (sound) ring();
  render()
});
$('modal').addEventListener('cancel', e => {
  if (busy) e.preventDefault()
});
$('modal').addEventListener('close', () => {
  if (!$('modal').open) {
    ++modalEpoch;
    modalPaper = null
  }
});
window.addEventListener('hashchange', render);
setInterval(() => {
  if (state && view === 'arena') updateClock()
}, 350);
setInterval(() => {
  if (!document.hidden && !$('modal').open) refresh()
}, 7500);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && !$('modal').open) refresh()
});
async function openArena() {
  if (location.port === '48731') {
    try {
      const identity = await request('/api/identity');
      if (identity.app === 'paper-league' && !identity.study) {
        location.replace(location.protocol + '//' + location.hostname + ':48732/' + location.search + location.hash);
        return;
      }
    } catch {}
  }
  await refresh();
}
openArena();
