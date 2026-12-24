import {api} from './api.js';
import {unpack} from '../make/recipe-code.js';
import {nameFor} from '../make/kit.js';

// Refresh member-specific controls and private notes after an account switch.
export function watchAccount() {
  window.addEventListener('pageshow', event => {
    if (event.persisted) location.reload();
  });
  window.addEventListener('storage', event => {
    if (event.key === 'popona.workspace.owner') location.reload();
  });
}

export function element(tag, text = '', css = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = css;
  if (tag === 'button') node.type = 'button';
  return node;
}

export function errorMessage(err) {
  if (err.status === 401) return '请先到“我的作品”登录，再回到此处刷新。';
  if (err.status === 409 || err.status === 404) return '这条记录已变化，请刷新后重试。';
  if (err.status === 400) return '请检查内容是否完整，确认后重试。';
  return '暂时无法连接，请稍后重试。';
}

export async function runAction(button, status, action) {
  if (button.disabled) return;
  button.disabled = true;
  status.textContent = '';
  try {
    await action();
  } catch (err) {
    status.textContent = errorMessage(err);
  } finally {
    button.disabled = false;
  }
}

// Reuse the same key when a request times out and the sender retries it.
export function submission(url) {
  let previous, clientId;
  return async body => {
    const text = JSON.stringify(body);
    if (text !== previous) {
      const values = crypto.getRandomValues(new Uint32Array(4));
      clientId = values.join('-');
      previous = text;
    }
    const response = await api(url, {method:'POST', body:{...body, clientId}});
    previous = undefined;
    return response;
  };
}

export function recipeLink({kind, code}, source = 'members') {
  const pick = unpack(kind, code);
  if (!pick) return element('span', '配方无法读取');
  const link = element('a', '', 'recipe-preview');
  link.href = '/work/?kind=' + kind + '&from=' + source + '#recipe~' + code;
  const image = element('img');
  image.src = pick.sketch;
  image.alt = '';
  const caption = element('span', nameFor(kind) + '　v' + pick.version + ' ↗');
  caption.append(element('small', pick.changes.join('，') || '查看用料与制作步骤'));
  link.append(image, caption);
  return link;
}

export function collection(container, url, field, render, emptyText) {
  const more = element('button', '查看更多');
  const items = element('div');
  const status = element('p', '', 'social-status');
  status.setAttribute('role', 'status');
  container.replaceChildren(items, more, status);
  more.hidden = true;
  let next;
  let generation = 0;
  async function load(append = false) {
    const current = ++generation;
    const suffix = append && next ? '?before=' + next : '';
    const data = await api(url + suffix);
    if (current !== generation) return;
    const rows = data[field].map(render);
    if (append) items.append(...rows);
    else items.replaceChildren(...rows);
    next = data.next;
    more.hidden = !next;
    status.textContent = items.childElementCount ? '' : emptyText;
    return data;
  }
  more.onclick = () => runAction(more, status, () => load(true));
  return load;
}
