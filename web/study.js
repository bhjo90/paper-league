'use strict';
const $ = id => document.getElementById(id);
const pid = new URLSearchParams(location.search).get('paper');
const criteria = [t('핵심 주장과 방법', 'Main claims and method'), t('실험·논거의 해석', 'Reading of the experiments and arguments'), t('한계와 적용 범위', 'Limitations and scope')];
let paper, model = '', effort = '', busy = false, recBusy = false, choosing = false, jobTimer;
const make = (tag, text, cls) => {const n=document.createElement(tag); n.textContent=text; if(cls)n.className=cls; return n;};
const link = (text, url) => {const a=make('a', text, 'button'); a.href=url; return a;};
async function request(url, data) {
  const res = await fetch(url, data ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)} : {});
  const obj = await res.json();
  if (!res.ok) throw Error(obj.error || t('요청을 완료하지 못했습니다.', 'The request could not be completed.'));
  return obj;
}
const post = (kind, data={}) => request('/api/study/'+kind, {paper:pid,...data});
const draftKey = () => 'paper-league.essay.'+pid+'.'+paper.pdf;
function controls() {
  $('grade').disabled = busy || !paper?.quiz || !$('essay').value.trim();
  $('generate').disabled = busy || !paper?.pdf;
  $('essay').readOnly = busy;
  $('refresh').disabled = recBusy || choosing;
}
function render() {
  $('title').textContent=paper.title;
  document.title=paper.title+t(' · 논술 평가', ' · Essay assessment');
  $('reader-link').href='/reader.html?paper='+pid;
  $('reader-link').hidden=false;
  $('generate').hidden=Boolean(paper.quiz) || !paper.pdf;
  $('questions').replaceChildren(...(paper.quiz?.questions||[]).map(q=>make('li',q)));
  const box=$('result'); box.replaceChildren();
  const a=paper.assessment;
  if(a){
    box.append(make('h3',a.score+t(' / 30점', ' / 30 points')),make('p',t('이번 적립 +'+a.gain+' XP · 이 논술의 최고점 '+paper.assessmentBest+' XP', 'Earned this time +'+a.gain+' XP · best for this essay '+paper.assessmentBest+' XP')));
    criteria.forEach((name,i)=>box.append(make('strong',name+' · '+a.scores[i]+'/10'),make('p',a.reasons[i])));
    if(a.followup)box.append(make('p',t('꼬리질문 · '+a.followup+' 답안을 보완한 뒤 다시 제출할 수 있습니다.', 'Follow-up question · '+a.followup+' You can revise your essay and submit it again.'),'followup'));
  }
  $('next').hidden=paper.full===null;
  controls();
}
async function quiz() {
  if(busy || !paper?.pdf || paper.quiz) return;
  busy=true;controls();$('quiz-status').textContent=t('Codex가 PDF에서 이해도 질문을 만들고 있습니다…', 'Codex is writing comprehension questions from the PDF...');
  try {paper=await post('questions',{pdf:paper.pdf,model,effort}); $('quiz-status').textContent='';}
  catch(e){$('quiz-status').textContent=e.message;}
  finally{busy=false;render();}
}
$('generate').onclick=quiz;
$('essay').oninput=()=>{try{localStorage.setItem(draftKey(),$('essay').value);}catch{} controls();};
$('grade').onclick=async()=>{
  if($('grade').disabled)return;
  busy=true;controls();$('grade-status').textContent=t('Codex가 원문과 답안을 대조하고 있습니다…', 'Codex is checking your essay against the paper...');
  try {
    const state=await request('/api/state');
    const active=state.sessions.find(s=>s.id===state.active && s.paper===pid);
    paper=await post('grade',{pdf:paper.pdf,quiz:paper.quiz.id,essay:$('essay').value,model,effort,stopSession:active?.id});
    $('grade-status').textContent=t('채점 결과를 저장했습니다.', 'Saved the grading result.');
    if(paper.full!==null) recommendations();
  } catch(e){$('grade-status').textContent=e.message;}
  finally{busy=false;render();}
};
function jobs(items) {
  const box=$('downloads'); box.replaceChildren();clearTimeout(jobTimer);
  if(!items.length)return;
  box.append(make('h3',t('선택한 논문', 'Selected papers')));
  for(const job of items){
    const row=make('p',job.title+' · '+job.message);
    if(job.status==='done' || job.status==='manual')
      row.append(link(job.status==='done'?t('논문 읽기', 'Read paper'):t('PDF 첨부', 'Attach PDF'),'/reader.html?paper='+job.paper));
    if(job.status==='failed' || (job.status==='waiting' && job.route!=='ieee')){
      const b=make('button',t('다시 가져오기', 'Fetch again'),'button'); b.onclick=()=>select(job.work); row.append(b);
    }
    box.append(row);
  }
  if(items.some(j=>j.status==='waiting')) jobTimer=setTimeout(async()=>{
    try{jobs(await request('/api/study/jobs'));}catch(e){$('next-status').textContent=e.message;}
  },8000);
}
async function select(work) {
  if(choosing)return;
  choosing=true;controls();$('next-status').textContent=t('선택한 논문의 원문을 확인하고 있습니다…', 'Looking for the full text of the selected paper...');
  try {jobs(await post('select',{work}));}
  catch(e){$('next-status').textContent=e.message;return;}
  finally{choosing=false;controls();}
  await recommendations();
}
function showNext(data) {
  $('basis').textContent=t('추천 기준 · ', 'Based on · ')+data.seeds.join(' / ');
  $('next-status').textContent=data.warnings.join(' ') || (data.items.length?'':t('현재 확인 가능한 새 추천이 없습니다.', 'No new recommendations are available right now.'));
  const box=$('candidates');box.replaceChildren();
  for(const w of data.items){
    const card=make('article','','candidate');
    const title=make('button',w.title,'paper-choice');title.onclick=()=>select(w.id);
    const detail=make('details','');
    detail.append(make('summary',t('점수 근거 · ', 'Score breakdown · ')+w.total+'/100'),
      make('p',t('연관성 ', 'Relevance ')+w.relevance+'/50 · '+w.source+' — '+w.reason),
      make('p',t('인용 영향력 '+w.influence+'/30 · '+w.citations+'회', 'Citation impact '+w.influence+'/30 · '+plural(w.citations, 'citation'))+' · '+w.citationNote),
      make('p',t('학술적 완성도 추정 ', 'Estimated scholarly quality ')+w.merit+'/20 · '+w.qualityNote));
    const source=make('a',t('OpenAlex 서지정보 ↗', 'OpenAlex record ↗'));source.href='https://openalex.org/'+w.id;source.target='_blank';source.rel='noopener';
    const action=make('button',w.arxiv?t('arXiv PDF 가져오기', 'Fetch arXiv PDF'):w.doi.toLowerCase().startsWith('10.1109/')?t('구독 기기에 IEEE PDF 요청', 'Request the IEEE PDF from the machine with publisher access'):t('서재에 추가 · arXiv 확인', 'Add to library · check arXiv'),'button');
    action.onclick=()=>select(w.id);
    card.append(title,make('small',[w.author,w.year,w.venue].filter(Boolean).join(' · ')),make('p',w.reason),detail,source,action);box.append(card);
  }
  const graph=$('graph');graph.replaceChildren();
  if(data.graph.url) graph.append(link(t('Obsidian 연결 그래프 열기', 'Open the Obsidian link graph'),data.graph.url),make('small',t(data.graph.notes+'편 · 연결 '+data.graph.edges+'개', plural(data.graph.notes, 'paper')+' · '+plural(data.graph.edges, 'link'))));
  else if(data.graph.error) graph.append(make('small',data.graph.error));
  jobs(data.jobs);
}
async function recommendations(){
  if(recBusy)return;
  recBusy=true;controls();$('next-status').textContent=t('최근 완료한 논문과 인용·주제 관계를 확인하고 있습니다…', 'Checking citation and topic links with the papers you finished recently...');
  try{showNext(await post('recommend'));}catch(e){$('next-status').textContent=e.message;}
  finally{recBusy=false;controls();}
}
$('refresh').onclick=recommendations;
async function init(){
  if(!/^[a-f0-9]{32}$/.test(pid||''))throw Error(t('서재에서 논문을 선택해 주세요.', 'Choose a paper from your library.'));
  const data=await request('/api/study/'+pid);paper=data.paper;
  let pref, draft;try{pref=JSON.parse(localStorage.getItem('paper-league.reader.model-settings'));draft=localStorage.getItem(draftKey());}catch{}
  const m=data.models.find(x=>x.id===pref?.model)||data.models[0];
  if(m){model=m.id;effort=m.id===pref?.model&&m.efforts.includes(pref?.effort)?pref.effort:m.defaultEffort;}
  $('grader').textContent=['Codex',m?.name,effort].filter(Boolean).join(' · ');
  $('essay').value=draft??paper.assessment?.essay??paper.note??'';
  render();
  if(!paper.pdf)$('quiz-status').textContent=t('PDF와 Codex 열기에서 원문을 첨부해 주세요.', 'Attach the PDF from “Open PDF and Codex”.');
  if(paper.full!==null) {recommendations();if(location.hash==='#next')$('next').scrollIntoView();}
  if(location.hash!=='#next') await quiz();
}
init().catch(e=>{$('quiz-status').textContent=e.message;});
