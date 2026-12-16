'use strict';
/* Interface language. Loaded before every other script; switching languages reloads the page. */
const LANG = (() => {
  const known = value => value === 'ko' || value === 'en' ? value : '';
  let saved = '';
  try { saved = known(JSON.parse(localStorage.getItem('paper-league.lang'))); } catch {}
  const asked = known(new URLSearchParams(location.search).get('lang'));
  if (asked && asked !== saved) try { localStorage.setItem('paper-league.lang', JSON.stringify(asked)); } catch {}
  return asked || saved || (navigator.language.toLowerCase().startsWith('ko') ? 'ko' : 'en');
})();
const LOCALE = LANG === 'ko' ? 'ko-KR' : 'en-US';
// The server reads this cookie to choose the language of the text it sends.
document.cookie = 'paper_league_lang=' + LANG + '; path=/; max-age=31536000; SameSite=Lax';
document.documentElement.lang = LANG;

const t = (ko, en) => LANG === 'ko' ? ko : en;
// An English count with its noun: plural(1, 'paper') is "1 paper", plural(3, 'paper') is "3 papers".
const plural = (n, noun) => n + ' ' + noun + (n === 1 ? '' : 's');

function setLang(lang) {
  try { localStorage.setItem('paper-league.lang', JSON.stringify(lang)); } catch {}
  const url = new URL(location.href);
  if (!url.searchParams.has('lang')) return location.reload();
  // A ?lang= left in the address would override the choice just saved.
  url.searchParams.delete('lang');
  location.replace(url);
}

// The markup is Korean. data-en holds the English text of an element, data-en-<attribute> that of an attribute.
function localize(root = document) {
  if (LANG === 'ko') return;
  for (const el of root.querySelectorAll('[data-en]')) el.textContent = el.dataset.en;
  for (const name of ['placeholder', 'title', 'aria-label', 'alt']) {
    for (const el of root.querySelectorAll('[data-en-' + name + ']')) el.setAttribute(name, el.getAttribute('data-en-' + name));
  }
}

// This script is deferred, so the page is parsed by now and the scripts after it start from localized markup.
localize();
{
  const other = LANG === 'ko' ? 'en' : 'ko';
  const toggle = document.getElementById('lang-switch');
  toggle.lang = other;
  toggle.onclick = () => setLang(other);
}
