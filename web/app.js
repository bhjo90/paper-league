'use strict';
const $ = id => document.getElementById(id);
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
  arena: '승급 아레나',
  ranks: '등급표',
  library: '내 서재',
  graph: '인용 그래프',
  recall: '회상 훈련',
  challenges: '도전 과제',
  shop: '보상 상점'
};
const shopSections = {all: '전체', skin: '테마', decor: '배경', pet: '펫', trophy: '상패', owned: '내 보관함'};
let shopFilter = 'all';
const button = (action, text, id = '', style = '') => `<button type="button" class="button ${style}" data-do="${action}" data-id="${esc(id)}">${esc(text)}</button>`;
const empty = text => `<p class="empty">${esc(text)}</p>`;
const displayDate = t => new Date(t).toLocaleDateString('ko-KR', {
  month: 'long',
  day: 'numeric'
});
const displayStamp = t => new Date(t).toLocaleString('ko-KR', {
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
const readerLink = p => `<a class="button" href="${readerBase}/reader.html?paper=${p.id}">논문 읽기</a>`;
const memoButton = p => `<button type="button" class="paper-memo" data-do="memo" data-id="${p.id}" title="한 줄 메모 편집">${esc(p.memo || '＋ 한 줄 메모')}</button>`;
const studyLink = p => `<a class="button primary" href="${readerBase}/study.html?paper=${p.id}">논술 평가</a>`;
const currentPaper = () => findPaper(selected);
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
  if (n < 60) return Math.floor(n) + '초';
  return (n >= 3600 ? Math.floor(n / 3600) + '시간 ' : '') + Math.floor(n % 3600 / 60) + '분';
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
  if (p.assessment) return '논술 평가 · ' + p.assessmentBest + '/30 XP';
  return p.full !== null ? '기여 기록 완료' : p.partial ? '이어 읽는 중' : '읽기 대기'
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
  showToast('+' + (s.xp - old.xp) + ' XP  ·  +' + (s.coins - old.coins) + ' 코인');
  if (promoted) {
    clearTimeout(confettiTimer);
    $('new-rank').textContent = s.rank + ' 승급';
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
    throw Error('로컬 앱에 연결할 수 없습니다. 실행 창을 확인해 주세요.')
  }
  const body = await res.json();
  if (!res.ok) throw Error(body.error || '작업을 완료하지 못했습니다.');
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
    if (!err.message.includes('연결할 수 없')) throw err;
    s = await post('/api/action', payload);
  }
  ++version;
  state = s;
  render();
  announce(old, s);
  return id;
}
async function refresh() {
  if (busy) return;
  const token = version;
  try {
    const fresh = await request('/api/state');
    if (token !== version || busy) return;
    state = fresh;
    render()
  } catch (err) {
    $('sync-warning').hidden = false;
    $('sync-warning').textContent = err.message
  }
}

function seasonStatus() {
  return Date.now() < state.seasonStart ? '시즌 준비 기간' : Date.now() < state.seasonEnd ? '시즌 진행 중' : '시즌 종료'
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
  $('sound').textContent = sound ? '♪ 효과음 켜짐' : '효과음 꺼짐';
  $('sound').setAttribute('aria-pressed', String(sound));
  const due = state.papers.filter(isDue).length;
  $('due-dot').textContent = due;
  $('due-dot').hidden = due === 0;
  $('sync-warning').hidden = !state.warnings;
  if (state.warnings) $('sync-warning').textContent = '동기화 중이거나 확인이 필요한 기록 ' + state.warnings + '개가 있습니다. 원본 파일은 기록 폴더에 보관됩니다.';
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
  if (!next) return {remaining: 0, percent: 100, caption: '최고 계급 달성'};
  const remaining = next[0] - state.xp;
  const percent = 100 * (state.xp - state.rankFloor) / (next[0] - state.rankFloor);
  return {remaining, percent, caption: next[1] + '까지 ' + remaining.toLocaleString('ko-KR') + ' XP'};
}

function ranksPage() {
  const ladder = state.rankLadder;
  if (!ladder) {
    $('rank-summary').textContent = '최신 등급표를 불러오려면 앱 실행 창을 종료하고 다시 실행해 주세요.';
    $('rank-rows').replaceChildren();
    $('locate-rank').disabled = true;
    return;
  }
  const index = state.rankIndex;
  const current = ladder[index];
  const next = ladder[index + 1];
  const progress = rankProgress();
  const number = n => n.toLocaleString('ko-KR');
  $('rank-summary').innerHTML = `
    <div class="ladder-current">
      <span>현재 계급 · ${index + 1} / ${ladder.length}단계</span>
      <div class="current-badge"><img src="${esc(current.badge)}" alt=""><div>
        <h2>${esc(current.name)}</h2><small lang="en">${esc(current.english)}</small></div></div>
    </div>
    <div class="ladder-metric"><span>내 누적 점수</span><strong>${number(state.xp)} XP</strong></div>
    <div class="ladder-metric"><span>${next ? '다음 승급까지' : '승급 현황'}</span>
      <strong>${next ? number(progress.remaining) + ' XP' : '최고 계급 달성'}</strong>
      ${next ? `<small>${esc(next.name)} · 누적 ${number(next.xp)} XP에서 승급</small>` : ''}
    </div>
    <div class="rank-track ladder-track" role="progressbar" aria-label="현재 계급 진행률"
         aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(progress.percent)}">
      <i style="width:${progress.percent}%"></i>
    </div>`;
  $('rank-rows').innerHTML = ladder.map((rank, i) => {
    const isCurrent = i === index;
    const label = isCurrent ? '현재' : i === index + 1 ? '다음' : '';
    return `<tr ${isCurrent ? 'id="current-rank-row" aria-current="step"' : ''}>
      <td>${i + 1}</td>
      <th scope="row"><div class="ladder-rung"><img src="${esc(rank.badge)}" loading="lazy" width="100" height="50" alt=""><div>
        ${esc(rank.name)} ${label ? `<span class="tag">${label}</span>` : ''}
        <small lang="en">${esc(rank.english)}</small></div></div></th>
      <td>${number(rank.xp)}</td><td>${i <= index ? '달성' : number(rank.xp - state.xp)}</td>
    </tr>`;
  }).join('');
  $('locate-rank').disabled = false;
}

function arena() {
  $('rank').textContent = state.rank;
  $('season-tag').textContent = seasonStatus();
  const climb = rankProgress();
  $('next-rank').textContent = climb.caption;
  $('xp').textContent = state.xp.toLocaleString() + ' 누적 XP';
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
    $('reading-pet').innerHTML = itemIcon(state.pet) + `<div><strong>${esc(state.shop[state.pet].name)}</strong><small>${reading ? '함께 읽는 중' : '책상에서 기다리는 중'}</small></div>`;
  }
  const p = currentPaper(),
    el = $('reading');
  if (!p) {
    el.innerHTML = '<div class="empty hero"><span class="eyebrow">첫 읽기</span><h2>어떤 논문으로 시작할까요?</h2><p>제목 한 줄이면 서재에 담을 수 있습니다. 읽다 멈춘 자리와 그때 떠올린 생각을 남겨 보세요.</p>' + button('add', '첫 논문 등록', '', 'primary') + '</div>'
  } else {
    const opts = state.papers.map(q => `<option value="${q.id}" ${q.id===selected?'selected':''}>${esc(q.title)}</option>`).join('');
    const note = p.note || '10분을 읽고 오늘 알게 된 점을 한 줄 남겨 보세요.';
    const running = active()?.paper === p.id,
      other = active() && !running;
    el.innerHTML = `<div class="read-head"><span class="eyebrow">오늘의 읽기</span><select id="paper-select" aria-label="읽을 논문 전환">${opts}</select></div><h2>${esc(p.title)}</h2>${memoButton(p)}<div><span class="tag">${progress(p)}</span> ${p.rating?' <span class="small">내 별점 '+p.rating+'/5</span>':''}</div>
    <div class="timer"><div class="digits"><div><span>${running?'이번 읽기':'최근 읽기'}</span><strong id="session-time">00:00</strong></div><div><span>이 논문 누적</span><b id="paper-time">00:00</b></div></div><div class="timer-actions">${button(running?'pause':'start',running?'Ⅱ 일시정지':sessions(p.id).length?'▶ 이어서 읽기':'▶ 읽기 시작',p.id,'primary')}</div></div>
    ${other?`<p class="notice">진행 중 · ${esc(findPaper(active().paper)?.title)}. 이 논문을 시작하면 이전 타이머가 멈춥니다.</p>`:''}
    <span class="note-label">내가 파악한 핵심 기여</span><p class="draft-summary">${esc(note.length>200?note.slice(0,200)+'…':note)}</p>
    <div class="actions">${studyLink(p)}${p.full!==null?`<a class="button" href="${readerBase}/study.html?paper=${p.id}#next">다음 논문 추천</a>`:''}${button('history','읽기 시간 내역',p.id)}${(p.evidence||p.ai||p.excerpt)?button('note','이전 기여 기록',p.id,'ghost'):''}</div>
    <div class="read-actions">${readerLink(p)}${p.url?`<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">원문 링크 ↗</a>`:''}<button class="link-button" data-do="research" data-id="${p.id}">논문 연결 · 연구 질문</button><button class="link-button" data-do="metadata" data-id="${p.id}">논문 정보 수정</button></div>`;
    updateClock();
  }
  const recent = [...state.papers].sort((a, b) => Math.max(b.updated, sessions(b.id)[0]?.start || 0) - Math.max(a.updated, sessions(a.id)[0]?.start || 0)).slice(0, 3);
  $('recent-list').innerHTML = recent.map(q => `<button class="shelf-row" data-do="choose" data-id="${q.id}"><strong>${esc(q.title)}</strong><small>${humanTime(totalTime(q.id))} ↗</small></button>`).join('') || empty('첫 논문을 등록하면 이곳에서 바로 이어 읽을 수 있습니다.');
  const within = t => t !== null && t >= state.seasonStart && t < state.seasonEnd;
  const secs = state.sessions.filter(s => within(s.start)).reduce((n, s) => n + elapsed(s), 0);
  $('season-stats').innerHTML = '<div class="stats">' + [
    [state.papers.filter(p => within(p.full)).length + '편', '기여 기록'],
    [humanTime(secs), '읽은 시간'],
    [state.seasonXP, '시즌 XP']
  ].map(([v, l]) => `<div><b>${v}</b><span>${l}</span></div>`).join('') + '</div>';
}

function updateClock() {
  const el = $('session-time'),
    p = currentPaper();
  if (!p || !el) return;
  const s = sessions(p.id)[0];
  el.textContent = duration(s ? elapsed(s) : 0);
  $('paper-time').textContent = duration(totalTime(p.id))
}

const titleOrder = new Intl.Collator('ko', {numeric: true, sensitivity: 'base'});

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
  if (!info) return '<p class="small">서지정보 확인 중…</p>';
  const [year, month, day] = (info.date || '').split('-');
  const date = year ? year + '년' + (month ? ' ' + Number(month) + '월' : '') + (day ? ' ' + Number(day) + '일' : '') : '미확인';
  const venue = info.sourceUrl && info.venue
    ? `<a href="${esc(info.sourceUrl)}" target="_blank" rel="noopener noreferrer">${esc(info.venue)} ↗</a>` : esc(info.venue || '미확인');
  return `<dl class="paper-publication">
    <div><dt>${esc(info.dateLabel || '발표 시점')}</dt><dd>${esc(date)}</dd></div>
    <div><dt>발표처</dt><dd>${venue}</dd></div>
    <div class="paper-affiliations"><dt>저자 소속</dt><dd>${esc(info.affiliations?.join(' · ') || '미확인')}${info.affiliationNote ? `<small>${esc(info.affiliationNote)}</small>` : ''}</dd></div>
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
  if (values.includes('')) options.push('미확인');
  const unchanged = options.length + 1 === select.length &&
    options.every((value, i) => select.options[i + 1].value === value);
  if (unchanged) return;
  const previous = select.value;
  select.replaceChildren(select.options[0], ...options.map(value =>
    new Option(isYear && value !== '미확인' ? value + '년' : value, value)));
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
    (!year.value || (entry.year || '미확인') === year.value) &&
    (!venue.value || (entry.venue || '미확인') === venue.value) &&
    matchesLibrarySearch(entry.paper, q)).map(entry => entry.paper);
  if (order !== 'added') papers.sort((a, b) => compareLibraryPapers(a, b, order));
  const filtered = Boolean($('search').value || year.value || venue.value);
  const count = filtered ? `전체 ${entries.length}편 중 ${papers.length}편` : `전체 ${entries.length}편`;
  if ($('library-count').textContent !== count) $('library-count').textContent = count;
  $('library-clear').hidden = !filtered;
  $('library-list').innerHTML = papers.map(p => `<article class="item row-end">
    <div><span class="tag">${progress(p)}</span><h3>${esc(p.title)}</h3>${memoButton(p)}
      ${publicationDetails(p.bibliography)}
      <p class="small">${humanTime(totalTime(p.id))} 읽음 · ${sessions(p.id).length}회${p.rating?' · 별점 '+p.rating+'/5':''}</p></div>
    <div class="actions">${readerLink(p)}${studyLink(p)}${button('choose','이어 읽기',p.id)}${button('history','시간 내역',p.id)}</div>
  </article>`).join('') || empty(filtered ? '조건에 맞는 논문이 없습니다.' : '아직 등록한 논문이 없습니다.');
}

function recallPage() {
  const papers = state.papers.filter(p => p.full !== null).sort((a, b) => (a.reviewed !== null) - (b.reviewed !== null) || a.full - b.full);
  $('recall-list').innerHTML = papers.map(p => {
    const due = p.full + 3 * DAY,
      ready = isDue(p),
      done = p.reviewed !== null;
    return `<article class="item row-end"><div><span class="tag">${done?'회상 완료':ready?'도전 가능':'준비 중'}</span><h3>${esc(p.title)}</h3><p class="small">${done?displayDate(p.reviewed)+' 대조 완료':displayStamp(due)+'부터 · +20 XP'}</p></div>${done||ready?button('recall',done?'내 답 보기':p.recall?'대조 이어가기':'회상 도전',p.id,done?'':'primary'):''}</article>`;
  }).join('') || empty('핵심 기여와 근거를 기록한 첫 논문이 이곳에 표시됩니다.');
}

function challenges() {
  const full = state.papers.filter(p => p.full !== null).length,
    review = state.papers.filter(p => p.reviewed !== null).length;
  const goals = [
    ['첫 기여', '논문의 새로움과 원문 근거를 기록하기', full, 1],
    ['기억의 메달', '3일 뒤 회상하고 원문 기록과 대조하기', review, 1],
    ['연결의 상패', '두 논문을 비교한 메모 직접 남기기', state.links.length, 3],
    ['질문 수집가', '직접 확인해 보고 싶은 질문 남기기', state.questions.length, 3],
    ['열 편의 서가', '논문 열 편의 기여와 근거 기록하기', full, 10]
  ];
  $('achievements').innerHTML = '<div class="achievement-grid">' + goals.map(([name, desc, n, goal]) => `<article class="achievement"><small>${n>=goal?'◆ 획득 완료':'◇ 도전 중'}</small><h3>${name}</h3><p class="small">${desc}</p><progress value="${Math.min(n,goal)}" max="${goal}"></progress><small>${Math.min(n,goal)} / ${goal}</small></article>`).join('') + '</div>';
  $('question-goal').textContent = state.questions.length + '개 기록 · 첫 목표 3개';
  $('questions').innerHTML = [...state.questions].reverse().map(q => `<article class="item"><h3>${esc(q.note)}</h3><p class="small">${esc(findPaper(q.paper)?.title)}</p></article>`).join('') || empty('아레나에서 논문을 고른 뒤 ‘논문 연결 · 연구 질문’으로 첫 질문을 남겨 보세요.');
  $('links').innerHTML = state.links.length ? '<h3>직접 남긴 비교 메모</h3>' + [...state.links].reverse().map(l => `<article class="item"><h3>${esc(findPaper(l.a)?.title)} ↔ ${esc(findPaper(l.b)?.title)}</h3><p>${esc(l.note)}</p></article>`).join('') : '';
}

function itemIcon(key) {
  return `<img class="item-icon" src="/assets/items/${esc(key)}.png" alt="">`;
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
    const label = permanent ? '기본 테마' : worn ? '장착 해제' : own ? '장착하기' : locked ? short + ' 코인 부족' : '구매하기';
    return `<article class="shop-card" data-item="${key}">
      <button class="preview-cover" type="button" data-do="preview" data-id="${key}" aria-label="${esc(item.name)} 미리보기">
        ${shopCover(key, item)}<span class="preview-label">미리보기 ↗</span></button>
      <div class="card-meta"><small>${shopSections[item.type]}</small>${worn ? '<b>장착 중</b>' : own ? '<b>보유 중</b>' : ''}</div>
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
  openModal(item.name + ' 미리보기', item.description,
    `<div class="outfit-preview" data-skin="${outfit.skin}" data-decor="${outfit.decor || ''}">
      <img class="preview-rank" src="${esc(badge)}" alt="${esc(state.rank)}">
      <div class="preview-accessories">${outfit.pet ? itemIcon(outfit.pet) : ''}${outfit.trophy ? itemIcon(outfit.trophy) : ''}</div>
    </div><p class="outfit-caption">${esc(caption)}</p>` + button('close', '상점으로 돌아가기'));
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
  openModal(p ? '논문 정보 수정' : '논문 등록', p ? '제목과 원문 링크를 수정하거나 PDF를 추가할 수 있습니다.' : '제목만 입력하면 바로 읽기를 시작할 수 있습니다.',
    input('add-title', '논문 제목', p?.title || '', 350) + input('add-url', 'DOI 또는 원문 링크 <span class="hint">· 선택</span>', p?.url || '', 2048) +
    formField('add-pdf', 'PDF 보관 <span class="hint">· 선택, 최대 100 MB</span>', '<input type="file" id="add-pdf" accept="application/pdf,.pdf">') +
    '<div class="actions">' + button(p ? 'update-paper' : 'create', p ? '변경 저장' : '서재에 등록', p?.id || '', 'primary') + '</div>');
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
  }, (_, i) => `<option value="${i}" ${n.rating===i?'selected':''}>${i?i+' / 5':'미평가'}</option>`).join('');
  openModal('기여와 근거', p.title,
    textarea('note', '기존 방법에서 무엇을 바꿨나요?', n.note) + input('evidence', '원문 근거 <span class="hint">· 그림, 표 또는 쪽 번호</span>', n.evidence) +
    formField('rating', '내 흥미도', `<select id="rating">${rating}</select>`) +
    `<details id="ai-box" ${n.excerpt||p.ai?'open':''}><summary>원문 발췌와 AI 피드백</summary>${textarea('excerpt','내 해석과 대조할 원문 발췌',n.excerpt,12000)}
    <p class="notice">검토를 누르면 이 기기의 Codex CLI가 논문 제목, 내가 쓴 기여, 선택한 발췌를 AI에 보냅니다.</p><div class="actions">${button('ai','AI로 검토',p.id)}${button('copy-prompt','검토 요청 복사',p.id,'ghost')}</div><p id="ai-status" class="small" role="status"></p>
    <div id="ai-result" class="feedback" ${p.ai?'':'hidden'}>${p.ai?esc(p.ai.text):''}</div></details>
    <div class="actions">${button('save-full',p.full!==null?'수정 저장':'기여·근거 완료 · +'+(p.partial?25:30)+' XP',p.id,'primary')}${p.full===null?button('save-partial',p.partial?'한 줄 수정':'한 줄만 저장 · +5 XP',p.id):''}</div>`, p.id);
  const saveDraft = () => writeLocal(draftKey(p.id), noteData());
  for (const id of ['note', 'evidence', 'rating', 'excerpt']) $(id).addEventListener('input', saveDraft);
  if (p.ai && (p.ai.note !== n.note || p.ai.excerpt !== n.excerpt)) $('ai-status').textContent = '이전 기여와 발췌를 기준으로 받은 피드백입니다.';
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
  const list = sessions(p.id).map(s => `<div class="session-row"><div><strong>${duration(elapsed(s))}</strong><br><small>${displayStamp(s.start)}${s.corrected?' · 수정됨':''}${s.end===null?' · 진행 중':''}</small></div>${button(s.end===null?'pause':'edit-time',s.end===null?'멈추기':'시간 수정',s.end===null?p.id:s.id,'smallbtn')}</div>`).join('');
  openModal('읽기 시간 내역', p.title + ' · 누적 ' + humanTime(totalTime(p.id)), list || empty('아직 기록된 읽기 시간이 없습니다.'), p.id);
}

function timeDialog(s) {
  const p = findPaper(s.paper);
  openModal('실제 읽은 시간', p.title + ' · ' + displayStamp(s.start),
    '<p class="description">측정한 시간이 맞으면 완료하세요. 자리를 비웠다면 아래에서 수정할 수 있습니다.</p><div class="pair">' +
    formField('time-min', '분', `<input id="time-min" type="number" min="0" max="527040" value="${Math.floor(s.seconds/60)}">`) +
    formField('time-sec', '초', `<input id="time-sec" type="number" min="0" max="59" value="${s.seconds%60}">`) + '</div><div class="actions">' + button('save-time', '완료', s.id, 'primary') + '</div>', p.id);
}

function recallDialog(p) {
  if (!p.recall) {
    openModal('기억에서 꺼내기', p.title + ' · 원문을 덮고 적어 보세요.',
      textarea('answer', '기존 방법에서 무엇을 바꿨고, 무엇이 근거였나요?', readLocal('recall.' + p.id, '')) + '<div class="actions">' + button('recall-answer', '내 답을 고정하고 대조하기', p.id, 'primary') + '</div>', p.id);
    $('answer').addEventListener('input', () => writeLocal('recall.' + p.id, $('answer').value));
    return
  }
  openModal('처음 기록과 대조', p.title, `<div class="compare"><div><small>기억에서 꺼낸 답</small><blockquote>${esc(p.recall.answer)}</blockquote></div><div><small>당시 기록한 기여</small><blockquote>${esc(p.recall.original)}</blockquote></div><p class="small">원문 근거 · ${esc(p.recall.evidence)}</p></div><div class="actions">${p.reviewed!==null?button('close','확인','','primary'):button('recall-done','대조 완료 · +20 XP',p.id,'primary')}</div>`, p.id);
}

function researchDialog(p) {
  const others = state.papers.filter(q => q.id !== p.id);
  openModal('논문 연결 · 연구 질문', p.title, textarea('rq', '직접 확인해 보고 싶은 연구 질문', '', 1500) + '<div class="actions">' + button('save-question', '질문 남기기', p.id, 'primary') + '</div><hr>' +
    (others.length ? formField('other', '연결할 논문', '<select id="other">' + others.map(q => `<option value="${q.id}">${esc(q.title)}</option>`).join('') + '</select>') + textarea('relationship', '두 논문은 어디에서 만나거나 갈라지나요?', '', 1500) + '<div class="actions">' + button('save-link', '연결 기록', p.id) + '</div>' : empty('두 번째 논문을 등록하면 연결할 수 있습니다.')), p.id);
}
async function choose(id) {
  if (!findPaper(id)) return;
  const s = active();
  if (s && s.paper !== id) {
    await commit('pause', {
      session: s.id
    });
    showToast('이전 논문의 읽기 시간을 저장했습니다. 시간 내역에서 수정할 수 있습니다.')
  }
  selected = id;
  writeLocal('selected', id);
  location.hash = 'arena';
  render();
}
async function aiReview(p, copy) {
  const note = $('note').value.trim(),
    excerpt = $('excerpt').value.trim();
  if (!note || !excerpt) throw Error('내가 쓴 핵심 기여와 대조할 원문 발췌를 입력해 주세요.');
  const payload = {
    title: p.title,
    note,
    excerpt
  };
  if (copy) {
    const text = '아래 원문 발췌만 근거로 내 기여 문장을 검토해 주세요. 지지하는 점, 과장되거나 근거가 부족한 점, 다시 확인할 질문 하나를 한국어로 답해 주세요.\n\n' + JSON.stringify(payload, null, 2);
    try {
      await navigator.clipboard.writeText(text);
      showToast('검토 요청을 복사했습니다.')
    } catch {
      $('ai-result').hidden = false;
      $('ai-result').textContent = text
    }
    return;
  }
  if (aiPending) throw Error('이 컴퓨터에서 이미 한 건의 AI 피드백을 기다리고 있습니다.');
  const epoch = modalEpoch;
  aiPending = true;
  $('ai-status').textContent = '선택한 발췌를 검토하고 있습니다…';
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
      $('ai-status').textContent = '이 기여와 발췌에 대한 피드백을 저장했습니다.'
    } else showToast('AI 피드백을 해당 논문에 저장했습니다.');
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
    case 'update-paper':
    case 'create': {
      const title = $('add-title').value.trim(),
        url = $('add-url').value.trim(),
        file = $('add-pdf').files[0];
      if (!title) throw Error('논문 제목을 입력해 주세요.');
      let pdf = p?.pdf || '';
      if (file) {
        if (file.size > 100 * 1024 * 1024) throw Error('100 MB 이하의 PDF를 선택해 주세요.');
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
        showToast('논문 정보를 수정했습니다.');
        return
      }
      const pid = await commit('paper', {
        title,
        url,
        pdf
      });
      closeModal();
      await choose(pid);
      showToast('논문을 서재에 담았습니다.');
      return;
    }
    case 'choose':
      return choose(id);
    case 'start':
      await commit('start', {
        paper: id
      });
      showToast('읽기 시간을 측정합니다.');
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
      if (m.value === '' || s.value === '' || !m.checkValidity() || !s.checkValidity()) throw Error('분과 초를 확인해 주세요. 초는 0~59까지 입력할 수 있습니다.');
      const seconds = Number(m.value) * 60 + Number(s.value),
        session = state.sessions.find(v => v.id === id);
      if (session.seconds !== seconds) await commit('correct', {
        session: id,
        seconds
      });
      closeModal();
      showToast('읽은 시간을 저장했습니다.');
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
      if (old === state.xp) showToast('수정한 기록을 저장했습니다.');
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
      showToast(state.shop[id].name + ' 획득! 장착하면 아레나에 표시됩니다.');
      ring();
      return;
    case 'equip':
      await commit('equip', {
        item: id
      });
      showToast(state.shop[id].name + ' 장착 완료');
      return;
    case 'unequip':
      await commit('unequip', {item: id});
      showToast(state.shop[id].name + ' 장착 해제');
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
