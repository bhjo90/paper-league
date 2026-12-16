'use strict';
const el = id => document.getElementById(id);
const uid = () => crypto.randomUUID().replace(/-/g, '');
const params = new URLSearchParams(location.search);
const pid = params.get('paper') || '';
const pageParam = params.get('page');
const requestedPage = /^[1-9]\d*$/.test(pageParam) ? Number(pageParam) : 1;
const referenceId = params.get('ref') || '';
const mentionId = params.get('mention');
let state, activeChat, loading = false, poll;
const settingsKey = 'paper-league.reader.model-settings';
let preferred;
try { preferred = JSON.parse(localStorage.getItem(settingsKey)); } catch {}

function fillEfforts(model, effort) {
  const select = el('effort');
  const levels = model?.efforts || [];
  select.replaceChildren(...levels.map(level => new Option(
    level === model.defaultEffort ? level + t(' (기본)', ' (default)') : level, level)));
  if (!levels.length) select.add(new Option(t('모델 기본값', 'Model default'), ''));
  if (levels.includes(effort)) select.value = effort;
  else if (levels.includes(model?.defaultEffort)) select.value = model.defaultEffort;
}
function fillModels(models) {
  const select = el('model');
  select.replaceChildren(...models.map(m => new Option(m.name, m.id)));
  if (!models.length) select.add(new Option(t('Codex 기본값', 'Codex default'), ''));
  const model = models.find(m => m.id === preferred?.model) || models[0];
  select.value = model?.id || '';
  fillEfforts(model, model?.id === preferred?.model ? preferred?.effort : '');
}
function saveSettings() {
  preferred = {model:el('model').value, effort:el('effort').value};
  try { localStorage.setItem(settingsKey, JSON.stringify(preferred)); } catch {}
}
el('model').onchange = () => {
  const model = state.models.find(m => m.id === el('model').value);
  fillEfforts(model, '');
  saveSettings();
  controls();
};
el('effort').onchange = saveSettings;

async function api(url, options) {
  const res = await fetch(url, options);
  const body = await res.json();
  if (!res.ok) throw Error(body.error || t('로컬 앱에 연결할 수 없습니다.', 'Cannot reach the local app.'));
  return body;
}
const post = (url, body) => api(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});

// Use the arena's journal timestamps, including corrected durations for closed sessions.
let paperClock, clockSaving = false, clockRevision = 0, pendingClockRead = null;
const timerButton = el('reading-timer');
const clockLimit = 4 * 3600;
function paintClock() {
  if (!paperClock || document.hidden) return;
  const {start, recent, closedTotal, staleAt} = paperClock;
  const live = start === null ? 0 : Math.max(0, Math.floor(((staleAt ?? Date.now()) - start) / 1000));
  function show(time, track, seconds) {
    const hours = Math.floor(seconds / 3600);
    const minutes = String(Math.floor(seconds / 60) % 60).padStart(2,'0');
    const secs = String(seconds % 60).padStart(2,'0');
    const value = (hours ? hours + ':' : '') + minutes + ':' + secs;
    if (time.textContent === value) return;
    time.textContent = value;
    track.style.setProperty('--fill', (Math.min(seconds, clockLimit) / clockLimit * 100) + '%');
  }
  show(el('reading-session-time'), document.querySelector('.session-track'), start === null ? recent : live);
  show(el('reading-total-time'), document.querySelector('.total-track'), closedTotal + live);
}
function applyClock(journal) {
  const sessions = journal.sessions.filter(s => s.paper === pid).sort((a,b) => b.start - a.start);
  const active = sessions.find(s => s.id === journal.active && s.end === null);
  paperClock = {
    session:active?.id ?? null, start:active?.start ?? null,
    recent:sessions[0]?.seconds ?? 0,
    closedTotal:sessions.reduce((sum,s) => sum + (s.end === null ? 0 : s.seconds), 0)
  };
  el('reading-session-label').textContent = active || !sessions.length ? t('이번 읽기', 'This session') : t('최근 읽기', 'Last session');
  el('clock-scale').textContent = t('한 칸 10분', 'Each mark is 10 min');
  timerButton.textContent = active ? t('일시정지', 'Pause') : sessions.length ? t('이어서 읽기', 'Resume') : t('읽기 시작', 'Start reading');
  timerButton.dataset.running = String(Boolean(active));
  const paper = journal.papers.find(p => p.id === pid);
  timerButton.disabled = !paper;
  const memoButton = el('reader-memo');
  memoButton.hidden = !paper;
  if (paper) {
    memoButton.textContent = paper.memo || t('＋ 한 줄 메모', '+ One-line memo');
    memoButton.title = t('한 줄 메모 편집', 'Edit one-line memo');
    memoButton.onclick = () => openPaperMemo(paper, async memo => {
      const updated = await post('/api/action', {id:uid(), kind:'paper_memo', data:{paper:pid, memo}});
      clockRevision++;
      applyClock(updated);
    });
  }
  timerButton.title = journal.active && !active ? t('이 논문을 시작하면 다른 논문의 읽기는 일시정지됩니다.', 'Starting this paper pauses the paper you are reading now.') : '';
  paintClock();
}
async function syncClock() {
  const revision = clockRevision;
  if (document.hidden || clockSaving || pendingClockRead === revision) return;
  pendingClockRead = revision;
  try {
    const journal = await api('/api/state');
    if (revision === clockRevision) applyClock(journal);
  } catch {
    if (revision !== clockRevision) return;
    if (paperClock) paperClock.staleAt ??= Date.now();
    el('clock-scale').textContent = t('시간 동기화 대기', 'Waiting to sync the time');
    timerButton.disabled = true;
  } finally {
    if (pendingClockRead === revision) pendingClockRead = null;
  }
}
timerButton.onclick = async () => {
  if (timerButton.disabled || clockSaving) return;
  const session = paperClock.session;
  clockSaving = true;
  clockRevision++;
  timerButton.disabled = true;
  el('clock-message').textContent = '';
  try {
    const journal = await post('/api/action', {
      id:uid(), kind:session ? 'pause' : 'start', data:session ? {session} : {paper:pid}
    });
    applyClock(journal);
  } catch (err) {
    el('clock-message').textContent = err instanceof TypeError ? t('타이머 요청을 확인할 수 없습니다. 연결을 확인해 주세요.', 'The timer request could not be confirmed. Check the connection.') : err.message;
  } finally {
    clockSaving = false;
  }
  if (timerButton.disabled) syncClock();
};
if (/^[0-9a-f]{32}$/.test(pid)) {
  syncClock();
  setInterval(syncClock, 7500);
  setInterval(paintClock, 1000);
  document.addEventListener('visibilitychange', syncClock);
}
function node(tag, content, style) {
  const n = document.createElement(tag);
  n.textContent = content;
  if (style) n.className = style;
  return n;
}
function showPage(page, scrollToPaper = true) {
  if (!state?.pdf || page < 1 || page > (state.pages || 1)) return;
  // A distinct resource URL makes repeated jumps work in native PDF viewers.
  el('pdf-frame').src = '/pdf/' + state.pdf + '?at=' + page + '#page=' + page + '&navpanes=0&view=FitH';
  el('original').href = '/pdf/' + state.pdf + '#page=' + page;
  if (scrollToPaper && matchMedia('(max-width:740px)').matches) el('paper-title').scrollIntoView({block:'start'});
}
function answerText(text) {
  const p = node('p', '');
  const tokens = /(\[PDF\s*(?:p\.\s*)?(\d+)\s*쪽?\]|\*\*([^*\n]+)\*\*|`([^`\n]+)`)/gi;
  let pos = 0;
  for (const m of text.matchAll(tokens)) {
    p.append(text.slice(pos, m.index));
    if (m[2] && +m[2] > 0 && +m[2] <= state.pages) {
      const b = node('button', t('PDF ' + m[2] + '쪽', 'PDF p. ' + m[2]), 'citation');
      b.type = 'button';
      b.setAttribute('aria-label', t('원문 PDF ' + m[2] + '쪽으로 이동', 'Go to page ' + m[2] + ' of the PDF'));
      b.onclick = () => showPage(+m[2]);
      p.append(b);
    } else if (m[3]) p.append(node('strong', m[3]));
    else if (m[4]) p.append(node('code', m[4]));
    else p.append(m[0]);
    pos = m.index + m[0].length;
  }
  p.append(text.slice(pos));
  return p;
}
function draft(text) {
  el('question').value = text;
  el('question').focus();
  controls();
}
function controls() {
  const waiting = state?.turns.some(t => !t.answer && !t.error);
  const ready = Boolean(state?.pages);
  el('question').disabled = !ready || loading || waiting;
  el('send').disabled = el('question').disabled || !el('question').value.trim();
  el('new-chat').disabled = !ready || loading || !state.turns.length;
  el('history').disabled = loading;
  el('model').disabled = !state?.models?.length || loading || waiting;
  el('effort').disabled = el('model').disabled || !el('effort').value;
}
function paint(data) {
  const firstLoad = !state;
  const pdfChanged = firstLoad || state.pdf !== data.pdf;
  state = data;
  fillModels(data.models || []);
  activeChat = data.chat || uid();
  el('paper-name').textContent = data.title;
  const venue = [data.venue, data.year].filter(Boolean).join(', ');
  el('paper-venue').textContent = venue ? '(' + venue + ')' : '';
  el('paper-venue').hidden = !venue;
  el('study-link').href = '/study.html?paper=' + pid;
  el('study-link').hidden = false;
  document.title = data.title + t(' · 논문 읽기', ' · Read paper');
  el('page-count').textContent = data.pages ? t('논문 원문 · ' + data.pages + '쪽', 'Full text · ' + plural(data.pages, 'page')) : t('논문 원문', 'Full text');
  el('original').hidden = !data.pdf;
  el('pdf-frame').hidden = !data.pdf;
  el('paper-empty').hidden = Boolean(data.pdf);
  el('doc-warning').textContent = data.documentError || '';
  el('doc-warning').hidden = !data.documentError;
  if (pdfChanged && data.pdf) {
    if (firstLoad && data.reference) {
      const url = '/pdfjs/web/viewer.html?' + new URLSearchParams({file:data.reference.file}) + '#' + data.reference.view + '&pagemode=none';
      el('pdf-frame').src = url;
      el('original').href = url;
    } else {
      showPage(firstLoad && requestedPage <= data.pages ? requestedPage : 1, false);
      if (firstLoad && referenceId && !data.documentError) {
        el('doc-warning').textContent = t((mentionId ? '본문 인용 문장' : '참고문헌 항목')+'의 위치를 확인할 수 없어 PDF 쪽수로 열었습니다.', 'The '+(mentionId ? 'citing sentence' : 'reference entry')+' could not be located, so the PDF was opened at its page.');
        el('doc-warning').hidden = false;
      }
    }
  }
  const history = el('history');
  history.replaceChildren();
  if (!data.chats.some(c => c.id === activeChat)) history.add(new Option(t('새 대화', 'New chat'), activeChat));
  data.chats.forEach(c => history.add(new Option(c.label || t('새 대화', 'New chat'), c.id)));
  history.value = activeChat;
  if (data.chats.some(c => c.id === activeChat)) {
    try { localStorage.setItem('paper-league.reader.chat.' + pid, activeChat); } catch {}
  }
  el('history-bar').hidden = history.options.length < 2;
  const list = el('messages');
  list.replaceChildren();
  if (!data.turns.length) {
    const intro = node('div', '', 'chat-intro');
    intro.append(node('h3', t('무엇이 궁금한가요?', 'What would you like to know?')), node('p', data.pdf
      ? t('질문을 보내면 Codex가 첨부 논문을 읽습니다. 답변의 쪽수를 눌러 원문을 확인하세요.', 'Send a question and Codex reads the attached paper. Select a page number in the answer to check the source.')
      : t('먼저 왼쪽에서 이 논문의 PDF를 첨부해 주세요.', 'First attach the PDF of this paper on the left.')));
    if (data.pages) {
      for (const q of [t('이 논문의 핵심 기여는 무엇인가요?', 'What is the key contribution of this paper?'), t('핵심 실험의 결과를 쉽게 설명해 주세요.', 'Explain the results of the main experiment in plain terms.')]) {
        const b = node('button', q, 'suggestion');
        b.onclick = () => draft(q);
        intro.append(b);
      }
    }
    list.append(intro);
  }
  for (const item of data.turns) {
    const turn = node('article', '', 'turn');
    const modelName = data.models?.find(m => m.id === item.model)?.name || item.model;
    const answerLabel = ['Codex', modelName, item.effort].filter(Boolean).join(' · ');
    turn.append(node('h3', t('내 질문', 'My question')), node('p', item.question, 'user-text'), node('h3', answerLabel));
    if (item.answer) turn.append(answerText(item.answer));
    else if (item.error) {
      turn.append(node('p', item.error, 'inline-error'));
      const b = node('button', t('질문 다시 편집', 'Edit the question again'), 'link-button');
      b.onclick = () => draft(item.question);
      turn.append(b);
    } else turn.append(node('p', t('논문을 참고해 답변을 작성하고 있습니다…', 'Writing an answer from the paper...')));
    list.append(turn);
  }
  list.scrollTop = list.scrollHeight;
  controls();
  clearTimeout(poll);
  if (!loading && data.turns.some(t => !t.answer && !t.error)) {
    poll = setTimeout(() => loadChat(activeChat), 2000);
  }
}
async function loadChat(chat = '') {
  if (!/^[0-9a-f]{32}$/.test(pid)) {
    el('status').textContent = t('내 서재에서 논문을 선택해 주세요.', 'Choose a paper from your library.');
    return;
  }
  const selected = activeChat;
  try {
    const query = new URLSearchParams();
    if (chat) query.set('chat', chat);
    if (!state && /^[0-9a-f]{32}$/.test(referenceId)) query.set('ref', referenceId);
    if (!state && mentionId) query.set('mention', mentionId);
    const data = await api('/api/reader/' + pid + '?' + query);
    if (activeChat !== selected) return;
    el('status').textContent = '';
    paint(data);
  } catch (err) {
    el('status').textContent = err.message;
    if (state?.turns.some(t => !t.answer && !t.error)) poll = setTimeout(() => loadChat(activeChat), 4000);
  }
}
el('history').onchange = async () => {
  clearTimeout(poll);
  loading = true;
  controls();
  activeChat = el('history').value;
  el('question').value = '';
  await loadChat(activeChat);
  loading = false;
  if (state.chat !== activeChat) activeChat = state.chat;
  controls();
  if (state.turns.some(t => !t.answer && !t.error)) poll = setTimeout(() => loadChat(activeChat), 2000);
};
el('new-chat').onclick = () => {
  el('question').value = '';
  el('status').textContent = '';
  paint({...state, chat:uid(), turns:[]});
  el('question').focus();
};
el('question').oninput = controls;
el('question').onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    if (!el('send').disabled) el('composer').requestSubmit();
  }
};
el('composer').onsubmit = async event => {
  event.preventDefault();
  if (el('send').disabled) return;
  const question = el('question').value.trim();
  const payload = {paper:pid, pdf:state.pdf, chat:activeChat, id:uid(), question,
    model:el('model').value, effort:el('effort').value};
  loading = true;
  el('question').value = '';
  el('status').textContent = '';
  const saved = state;
  paint({...state, chat:activeChat, turns:[...state.turns, payload]});
  try {
    const result = await post('/api/reader/ask', payload);
    loading = false;
    paint(result);
  } catch (err) {
    loading = false;
    paint(saved);
    await loadChat(payload.chat);
    if (!state.turns.some(t => t.id === payload.id)) draft(question);
    el('status').textContent = err.message;
  }
  if (!el('question').disabled) el('question').focus({preventScroll:true});
};
el('attach').onchange = async () => {
  const file = el('attach').files[0];
  if (!file) return;
  el('attach').disabled = true;
  try {
    if (file.size > 100 * 1024 * 1024) throw Error(t('100 MB 이하의 PDF를 선택해 주세요.', 'Choose a PDF of 100 MB or less.'));
    const result = await api('/api/pdf', {method:'POST', headers:{'Content-Type':'application/pdf'}, body:file});
    await post('/api/action', {kind:'paper_attach', id:uid(), data:{paper:pid, pdf:result.pdf}});
    await loadChat();
  } catch (err) {
    el('doc-warning').textContent = err.message;
    el('doc-warning').hidden = false;
  } finally {
    el('attach').value = '';
    el('attach').disabled = false;
  }
};
let lastChat = '';
try { lastChat = localStorage.getItem('paper-league.reader.chat.' + pid) || ''; } catch {}
loadChat(/^[0-9a-f]{32}$/.test(lastChat) ? lastChat : '');
