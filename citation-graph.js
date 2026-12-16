/* Interactive citation graph for the library. */
window.citationGraph = (() => {
  const byId = id => document.getElementById(id);
  const svg = byId('citation-map');
  const ns = 'http://www.w3.org/2000/svg';
  let network = {nodes: [], edges: []}, nodes = new Map(), edges = [];
  // In a published showcase the graph reads a file and opens papers at their own address.
  const showcase = document.documentElement.hasAttribute('data-showcase');
  let completedPapers = new Set(), links = new Map();
  if (showcase) byId('citation-help').textContent = t('가로축은 발표 시점입니다. 서재에 논문이 없는 해의 폭은 1/5로 줄이고, 논문이 세 편을 넘는 해는 편수에 비례해 넓혔습니다. 화살표는 인용한 논문에서 인용된 논문으로 향합니다. 노드를 누르면 인용 관계를 볼 수 있고, 같은 노드를 다시 누르면 원문 링크가 열립니다.', 'The horizontal axis is publication date. Years with no paper in the library are drawn at one-fifth width, and years with more than three papers are widened in proportion to their number. Arrows point from the citing paper to the cited paper. Select a node to see what it cites and what cites it; select it again to open the paper’s link.');
  let selected = '', signature = '', fetching = false, world, gesture, dragged = false;
  let zoom = 1, pan = {x: 0, y: 0}, width = 0, height = 0, fitZoom = 1;
  // The graph is laid out for a canvas of about 1400 × 700 and scaled up to fill a larger one, so that a
  // 4K screen shows it larger instead of spreading small labels apart. room × tall is the canvas before scaling.
  let unit = 1, room = 0, tall = 0;

  function element(tag, attrs, parent) {
    const el = document.createElementNS(ns, tag);
    for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, value);
    parent.append(el);
    return el;
  }

  let timeline;
  function layout() {
    const list = [...nodes.values()];
    if (!list.length) return;
    const years = network.axis || [];
    const unknown = list.some(n => !n.publication?.date);
    const span = (years.at(-1)?.position || 0)+(years.at(-1)?.width || 1);
    const plotWidth = Math.max(260,room-(room<480 ? 100 : 135)-(unknown && years.length ? 105 : 0));
    const xAt = t => t*plotWidth/span;
    const ticks = years.map(t => ({label:String(t.year), x:xAt(t.position)}));
    const unknownX = years.length ? plotWidth+90 : 0;
    if (unknown) ticks.push({label:t('날짜 미상', 'Undated'), x:unknownX});
    for (const n of list) {
      n.x=n.time==null ? unknownX : xAt(n.time);
    }
    // Keep horizontal coordinates chronological. Use vertical lanes for nearby dates.
    // A lane is free once the previous node's label ends, so short method names share lanes.
    const lanes=[];
    list.sort((a,b)=>a.x-b.x || a.title.localeCompare(b.title));
    list.forEach((n,i)=>{
      const half=n.el.getBBox().width/2;
      const free=lane=>lanes[lane]===undefined || n.x-half-lanes[lane]>=10;
      let lane=i%3;
      if (!free(lane)) {
        lane=0;
        while (!free(lane)) lane++;
      }
      lanes[lane]=n.x+half;
      n.lane=lane;
    });
    // Spread the lanes over the height there is, up to two and a half times their usual distance.
    const gap=room<480 ? 69 : 86;
    const lastLane=Math.max(1,...list.map(n=>n.lane));
    const step=Math.min(gap*2.5,Math.max(gap,(tall-170)/lastLane));
    for (const n of list) n.y=n.lane*step;
    timeline={left:0, right:Math.max(...list.map(n=>n.x), ...ticks.map(t=>t.x)), top:-53};
    const axis=element('g',{class:'cite-axis','aria-hidden':'true'},world);
    world.prepend(axis);
    element('line',{x1:0,y1:timeline.top,x2:timeline.right,y2:timeline.top},axis);
    let previous=-Infinity;
    for (let i=0;i<ticks.length;i++) {
      const t=ticks[i];
      element('line',{x1:t.x,y1:timeline.top,x2:t.x,y2:timeline.top+6},axis);
      if (t.x-previous<42 && i<ticks.length-1) continue;
      if (i && i<ticks.length-1 && ticks[ticks.length-1].x-t.x<42) continue;
      const label=element('text',{x:t.x,y:timeline.top-8,'text-anchor':'middle'},axis);
      label.textContent=t.label;
      element('line',{class:'guide',x1:t.x,y1:timeline.top+7,x2:t.x,y2:Math.max(...list.map(n=>n.y))+38},axis);
      previous=t.x;
    }
  }

  function position() {
    for (const n of nodes.values()) n.el.setAttribute('transform', 'translate('+n.x+' '+n.y+')');
    for (const {a,b,line} of edges) {
      const x = b.x-a.x, y = b.y-a.y, d = Math.max(1, Math.hypot(x,y));
      line.setAttribute('x1', a.x+x*(a.r+2)/d); line.setAttribute('y1', a.y+y*(a.r+2)/d);
      line.setAttribute('x2', b.x-x*(b.r+4)/d); line.setAttribute('y2', b.y-y*(b.r+4)/d);
    }
  }

  function transform() {
    world?.setAttribute('transform', 'translate('+pan.x+' '+pan.y+') scale('+zoom+')');
  }

  function fit() {
    const list = [...nodes.values()];
    if (!list.length) return;
    const x = list.map(n => n.x), y = list.map(n => n.y);
    const left = Math.min(timeline.left,...x)-73, right = Math.max(timeline.right,...x)+73;
    const top = Math.min(timeline.top-26,Math.min(...y)-34), bottom = Math.max(...y)+50;
    fitZoom = Math.min(1.15*unit, width/(right-left), height/(bottom-top));
    zoom = fitZoom;
    pan = {x:width/2-(left+right)*zoom/2, y:height/2-(top+bottom)*zoom/2};
    transform();
  }

  function scale(factor, x=width/2, y=height/2) {
    const next = Math.max(fitZoom*.4, Math.min(Math.max(4, fitZoom*4), zoom*factor));
    pan = {x:x-(x-pan.x)*next/zoom, y:y-(y-pan.y)*next/zoom};
    zoom=next; transform();
  }

  function shortLabel(title) {
    const lines = [''], limit = room < 480 ? 17 : 23;
    for (const word of title.split(/\s+/)) {
      const last = lines.length-1, next = (lines[last]+' '+word).trim();
      if (next.length <= limit) lines[last] = next;
      else if (last === 0 && lines[0]) lines.push(word.length<=limit ? word : word.slice(0,limit-1)+'…');
      else { lines[last] = (lines[last] || word).slice(0,limit-1)+'…'; break; }
    }
    return lines;
  }

  function markEssayStatus(n) {
    const complete = completedPapers.has(n.id);
    n.el.toggleAttribute('data-essay-complete', complete);
    const label = n.title+' · '+(n.publication?.date || t('날짜 미상', 'Undated'))+(complete ? t(' · 논술 완료', ' · essay completed') : '');
    n.el.setAttribute('aria-label', label);
    n.el.querySelector('title').textContent = label;
  }

  function draw() {
    width = svg.clientWidth; height = svg.clientHeight;
    if (!width || !height) return;
    unit = Math.max(1, Math.min(2.5, width/1400, height/700));
    room = width/unit; tall = height/unit;
    svg.setAttribute('viewBox', '0 0 '+width+' '+height);
    svg.replaceChildren();
    const defs = element('defs', {}, svg);
    for (const id of ['plain','lit']) {
      const marker = element('marker', {id:'cite-'+id, viewBox:'0 0 8 8', refX:7, refY:4,
        markerWidth:8, markerHeight:8, markerUnits:'userSpaceOnUse', orient:'auto'}, defs);
      element('path', {d:'M0,1 L7,4 L0,7', class:'cite-arrow '+id}, marker);
    }
    world = element('g', {}, svg);
    nodes = new Map(network.nodes.map(n => [n.id,{...n, degree:0}]));
    edges = network.edges.map(e => {
      const a=nodes.get(e.source), b=nodes.get(e.target);
      a.degree++; b.degree++;
      return {...e, a, b, line:element('line', {class:'cite-edge'}, world)};
    });
    for (const n of nodes.values()) {
      n.r = 6 + Math.min(6, Math.sqrt(n.degree)*2);
      n.el = element('g', {class:'cite-node', 'data-paper':n.id, tabindex:0, role:'button'}, world);
      const date=n.publication?.date || t('날짜 미상', 'Undated');
      element('title', {}, n.el);
      markEssayStatus(n);
      element('circle', {r:20, class:'cite-hit'}, n.el);
      element('circle', {r:n.r+5, class:'cite-halo'}, n.el);
      element('circle', {r:n.r, class:'cite-dot'}, n.el);
      element('text',{class:'cite-date',y:-n.r-6,'text-anchor':'middle'},n.el).textContent=date;
      const label = element('text', {y:n.r+16, 'text-anchor':'middle'}, n.el);
      // The method the paper names, or its title cut down to a phrase; the full title is in the tooltip.
      shortLabel(n.label || n.title).forEach((line,i) => {
        element('tspan', {x:0, dy:i ? 14 : 0}, label).textContent = line;
      });
    }
    layout(); position(); fit();
    select(nodes.has(selected) ? selected : '');
  }

  function evidenceLink(edge, page, mention) {
    const query=new URLSearchParams({paper:edge.source, page, ref:edge.target});
    if (mention) query.set('mention',mention);
    const link=document.createElement('a');
    if (showcase) return document.createElement('span');
    link.href='/reader.html?'+query;
    link.target='_blank';
    link.rel='noopener';
    return link;
  }

  function select(id) {
    selected=id;
    const adjacent = new Set();
    for (const e of edges) {
      const lit = !!id && (e.source===id || e.target===id);
      if (lit) adjacent.add(e.source===id ? e.target : e.source);
      e.line.setAttribute('class', 'cite-edge'+(lit ? ' lit' : id ? ' dim' : ''));
      e.line.setAttribute('marker-end', 'url(#cite-'+(lit?'lit':'plain')+')');
    }
    for (const n of nodes.values()) {
      n.el.setAttribute('class','cite-node'+(n.id===id?' chosen':adjacent.has(n.id)?' neighbor':id?' dim':''));
      n.el.setAttribute('aria-pressed', String(n.id===id));
    }
    const detail = byId('citation-detail');
    detail.replaceChildren(); detail.hidden=!id;
    if (!id) return;
    const title = document.createElement('h3'); title.textContent = nodes.get(id).title;
    detail.append(title);
    const publication=nodes.get(id).publication;
    const date=document.createElement('small');
    date.textContent=publication?.date ? publication.date+' · '+publication.source : t('발표일 확인 대기', 'Publication date not checked yet');
    detail.append(date);
    for (const outgoing of [true,false]) {
      const group=edges.filter(e => (outgoing?e.source:e.target)===id);
      const heading=document.createElement('strong');
      heading.textContent=(outgoing?t('이 논문이 인용한 논문', 'Papers this one cites'):t('이 논문을 인용한 논문', 'Papers that cite this one'))+' · '+group.length+t('편', '');
      detail.append(heading);
      if (!group.length) continue;
      const list=document.createElement('ul');
      for (const e of group) {
        const li=document.createElement('li'), link=document.createElement('button');
        const other=outgoing?e.b:e.a;
        link.type='button'; link.textContent=other.title;
        link.onclick=()=>{select(other.id);nodes.get(other.id).el.focus({preventScroll:true});};
        const source=document.createElement('small');
        if (e.page) {
          const evidence=evidenceLink(e,e.page);
          evidence.textContent=t('참고문헌 · PDF '+e.page+'쪽', 'Reference list · PDF p. '+e.page);
          evidence.setAttribute('aria-label', t(e.a.title+' · PDF '+e.page+'쪽 열기 (새 탭)', 'Open '+e.a.title+' at PDF p. '+e.page+' (new tab)'));
          source.append(evidence);
        }
        if (e.openAlex) source.append(e.page ? ' · OpenAlex' : 'OpenAlex');
        li.append(link, source);
        const mentions=e.mentions || [];
        if (mentions.length && !showcase) {
          const contexts=document.createElement('details');
          contexts.className='cite-contexts';
          contexts.open=true;
          const summary=document.createElement('summary');
          summary.textContent=t('본문 인용 문장 '+mentions.length+'개', plural(mentions.length, 'citing sentence')+' in the text');
          contexts.append(summary);
          for (const m of mentions) {
            const sentence=evidenceLink(e,m.page,m.id);
            const page=document.createElement('span');
            page.textContent=t('PDF '+m.page+'쪽', 'PDF p. '+m.page);
            sentence.append(page,document.createTextNode(m.text));
            contexts.append(sentence);
          }
          li.append(contexts);
        } else if (!showcase) {
          const empty=document.createElement('small');
          empty.className='cite-contexts';
          empty.textContent=t('PDF에서 본문 인용 문장을 확인하지 못했습니다.', 'No citing sentence was found in the PDF text.');
          li.append(empty);
        }
        list.append(li);
      }
      detail.append(list);
    }
  }

  function activate(id) {
    if (id && id===selected && showcase) { if (links.get(id)) window.open(links.get(id), '_blank', 'noopener'); }
    else if (id && id===selected) location.assign('/reader.html?paper='+encodeURIComponent(id));
    else select(id);
  }
  svg.addEventListener('click', e => {
    if (!dragged) activate(e.target.closest('[data-paper]')?.dataset.paper || '');
  });
  svg.addEventListener('keydown', e => {
    if (e.key==='Escape') select('');
    const id=e.target.closest('[data-paper]')?.dataset.paper;
    if (id && (e.key==='Enter'||e.key===' ')) {
      e.preventDefault();
      if (!e.repeat) activate(id);
    }
  });
  svg.addEventListener('pointerdown', e => {
    if (e.button!==0 || !e.isPrimary) return;
    dragged=false;
    gesture={pointer:e.pointerId,id:e.target.closest('[data-paper]')?.dataset.paper,x:e.clientX,y:e.clientY};
  });
  svg.addEventListener('pointermove', e => {
    if (!gesture || gesture.pointer!==e.pointerId) return;
    const dx=e.clientX-gesture.x, dy=e.clientY-gesture.y;
    if (!dragged && Math.hypot(dx,dy)<5) return;
    dragged=true; svg.setPointerCapture(e.pointerId);
    const n=nodes.get(gesture.id);
    if (n) { n.y+=dy/zoom; position(); }
    else { pan.x+=dx; pan.y+=dy; transform(); }
    gesture.x=e.clientX; gesture.y=e.clientY;
  });
  const finish=()=>{ gesture=null; };
  window.addEventListener('pointerup', finish);
  svg.addEventListener('pointercancel', finish);
  svg.addEventListener('wheel', e => {
    e.preventDefault();
    const rect=svg.getBoundingClientRect();
    scale(Math.exp(-Math.max(-120,Math.min(120,e.deltaY))*.002),e.clientX-rect.left,e.clientY-rect.top);
  }, {passive:false});
  byId('citation-in').onclick=()=>scale(1.3);
  byId('citation-out').onclick=()=>scale(1/1.3);
  byId('citation-fit').onclick=()=>{fit();select('');};
  new ResizeObserver(() => {
    if (signature && svg.clientWidth && (svg.clientWidth!==width || svg.clientHeight!==height)) draw();
  }).observe(svg);

  async function show(papers) {
    completedPapers = new Set(papers.filter(p => p.essayDone || p.assessment && p.assessmentBest > 0).map(p => p.id));
    links = new Map(papers.map(p => [p.id, p.url]));
    for (const n of nodes.values()) {
      if (n.el.hasAttribute('data-essay-complete') !== completedPapers.has(n.id)) markEssayStatus(n);
    }
    if (fetching) return;
    fetching=true;
    try {
      const response=await fetch(showcase ? 'data/citations.'+LANG+'.json' : '/api/citations');
      if (!response.ok) throw Error();
      const data=await response.json(), version=JSON.stringify([data.nodes,data.edges]);
      const unchecked=data.nodes.filter(n=>!n.bibliography && !n.indexed).length;
      byId('citation-count').textContent=data.nodes.length
        ? t('서재 '+data.nodes.length+'편 · 직접 인용 '+data.edges.length+'건'+(unchecked?' · 참고문헌 확인 대기 '+unchecked+'편':''),
            plural(data.nodes.length, 'paper')+' in the library · '+plural(data.edges.length, 'direct citation')+(unchecked?' · '+unchecked+' awaiting a reference check':''))
        : t('논문을 등록하면 여기에 인용 그래프가 표시됩니다.', 'Add papers and their citation graph will appear here.');
      const vault=byId('citation-vault'); vault.hidden=!data.obsidian;
      if (data.obsidian) vault.href=data.obsidian;
      if (signature!==version) {network=data;signature=version;draw();}
    } catch {
      byId('citation-count').textContent=t('그래프 갱신을 기다리는 중입니다. 잠시 후 다시 확인합니다.', 'Waiting for the graph to update. It will be checked again shortly.');
    } finally {fetching=false;}
  }
  return {show};
})();
