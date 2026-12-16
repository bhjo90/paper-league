'use strict';

function openPaperMemo(paper, save) {
  const dialog = document.createElement('dialog');
  dialog.setAttribute('aria-labelledby', 'memo-heading');
  dialog.innerHTML = `<form>
    <h2 id="memo-heading">${t('한 줄 메모', 'One-line memo')}</h2><p class="description"></p>
    <label class="field" for="memo-input">${t('기억할 내용 <span class="hint">· 최대 100자</span>', 'What to remember <span class="hint">· up to 100 characters</span>')}</label>
    <input id="memo-input" type="text" aria-describedby="memo-count" autocomplete="off">
    <small id="memo-count"></small><p class="inline-error" role="alert" hidden></p>
    <div class="actions"><button class="button primary" type="submit">${t('저장', 'Save')}</button>
    <button class="button" type="button">${t('취소', 'Cancel')}</button></div></form>`;
  dialog.querySelector('.description').textContent = paper.title;
  const input = dialog.querySelector('input');
  const submit = dialog.querySelector('[type="submit"]');
  const cancel = dialog.querySelector('[type="button"]');
  const error = dialog.querySelector('[role="alert"]');
  let saving = false;
  function updateCount() {
    const length = Array.from(input.value).length;
    dialog.querySelector('#memo-count').textContent = length + t(' / 100자', ' / 100');
    input.setAttribute('aria-invalid', String(length > 100));
    submit.disabled = saving || length > 100;
  }
  input.value = paper.memo || '';
  updateCount();
  input.oninput = updateCount;
  cancel.onclick = () => dialog.close();
  dialog.oncancel = event => { if (saving) event.preventDefault(); };
  dialog.onclose = () => dialog.remove();
  dialog.querySelector('form').onsubmit = async event => {
    event.preventDefault();
    if (saving || submit.disabled) return;
    saving = true;
    submit.disabled = cancel.disabled = input.disabled = true;
    error.hidden = true;
    try {
      await save(input.value.trim());
      dialog.close();
    } catch (err) {
      saving = false;
      cancel.disabled = input.disabled = false;
      updateCount();
      error.textContent = err.message;
      error.hidden = false;
      input.focus();
    }
  };
  document.body.append(dialog);
  dialog.showModal();
  input.focus();
}
