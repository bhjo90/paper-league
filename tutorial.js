'use strict';
/* The getting-started guide: screenshots in the reader's language, install tabs, copy buttons and the contents list. */

// Screenshots exist in both languages; i18n.js has chosen one by now.
for (const img of document.querySelectorAll('img[data-shot]')) img.src = `assets/tutorial/${LANG}/${img.dataset.shot}.webp`;

// Install steps per operating system. The first visit opens the reader's own system.
const tabs = [...document.querySelectorAll('.os-tabs [role=tab]')];
function pick(os) {
  for (const tab of tabs) {
    const on = tab.dataset.os === os;
    tab.setAttribute('aria-selected', String(on));
    tab.tabIndex = on ? 0 : -1;
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !on;
  }
  // The step every system shares goes on counting after the chosen system's own steps.
  const steps = document.querySelectorAll('#os-' + os + ' .steps > li').length;
  document.querySelector('.after-tabs').style.counterReset = 'step ' + steps;
}
const platform = (navigator.userAgentData?.platform || navigator.platform || '') + ' ' + navigator.userAgent;
pick(/win/i.test(platform) ? 'windows' : /linux|x11/i.test(platform) && !/android/i.test(platform) ? 'linux' : 'mac');
tabs.forEach((tab, i) => {
  tab.onclick = () => pick(tab.dataset.os);
  tab.onkeydown = event => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const next = tabs[(i + step + tabs.length) % tabs.length];
    pick(next.dataset.os);
    next.focus();
  };
});

// A copy button on every command block.
for (const pre of document.querySelectorAll('pre.cmd')) {
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'copy';
  copy.textContent = t('복사', 'Copy');
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(pre.querySelector('code').textContent);
      copy.textContent = t('복사됨', 'Copied');
    } catch {
      copy.textContent = t('직접 선택해 복사하세요', 'Select and copy it');
    }
    setTimeout(() => { copy.textContent = t('복사', 'Copy'); }, 1600);
  };
  pre.append(copy);
}

// Mark the section being read in the contents list.
const links = new Map([...document.querySelectorAll('.guide-toc a')].map(a => [a.hash.slice(1), a]));
const visible = new Set();
const watcher = new IntersectionObserver(entries => {
  for (const entry of entries) entry.isIntersecting ? visible.add(entry.target.id) : visible.delete(entry.target.id);
  // The last section whose top has reached the upper part of the window is the one being read.
  const current = [...links.keys()].filter(id => visible.has(id)).pop();
  if (current) for (const [id, a] of links) a.setAttribute('aria-current', String(id === current));
}, { rootMargin: '0px 0px -60% 0px' });
for (const id of links.keys()) watcher.observe(document.getElementById(id));
