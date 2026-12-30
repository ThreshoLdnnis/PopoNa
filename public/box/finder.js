// 箱中物件会移动，也会在整理和旋转屏幕后重排。按一下方向键时，
// 按当下的屏幕位置找邻居，Tab 可以直接走到选物篮。
const directions = new Map([['ArrowLeft',[-1,0]],['ArrowRight',[1,0]],['ArrowUp',[0,-1]],['ArrowDown',[0,1]]]);
function centre(node) {
  const r = node.getBoundingClientRect();
  return [r.left + r.width/2, r.top + r.height/2];
}
function browse(group) {
  group.addEventListener('focusin', event => {
    if (!event.target.matches('button')) return;
    for (const button of group.querySelectorAll('button')) button.tabIndex = button===event.target ? 0 : -1;
  });
  group.addEventListener('keydown', event => {
    const direction = directions.get(event.key);
    if (!direction || !event.target.matches('button') || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    const [x,y] = centre(event.target), [dx,dy] = direction;
    let next, best = Infinity;
    for (const button of group.querySelectorAll('button')) {
      const [a,b] = centre(button);
      const forward = dx*(a-x) + dy*(b-y);
      if (forward < 1) continue;
      const side = Math.abs(dx*(b-y) - dy*(a-x));
      const distance = Math.hypot(forward,side) + side*2;
      if (distance < best) { best = distance; next = button; }
    }
    next?.focus();
  });
}

export function mountFinder(room, items, bag, openPassport) {
  const input = room.querySelector('#findObject'), clear = room.querySelector('#clearFind');
  const shelf = room.querySelector('#shelf'), list = room.querySelector('#matches');
  const live = room.querySelector('#live');
  const available = new Map(items.filter(item=>!item.reserved).map(item=>[item.id,item]));
  browse(shelf);
  browse(list);
  function render() {
    const query = input.value.trim().toLowerCase();
    clear.hidden = !input.value;
    shelf.inert = Boolean(query);
    list.hidden = !query;
    room.classList.toggle('searching', Boolean(query));
    list.replaceChildren();
    if (!query) {
      live.textContent = '已回到百宝箱';
      return;
    }
    const found = [...available.values()].filter(item=>item.name.includes(query) || item.id.includes(query));
    live.textContent = found.length ? '找到 '+found.length+' 件旧物' : '没找到这件旧物，换个名字试试。';
    if (!found.length) {
      const empty = document.createElement('p');
      empty.textContent = live.textContent;
      list.append(empty);
    }
    for (const item of found) {
      const button = document.createElement('button');
      button.tabIndex = list.childElementCount ? -1 : 0;
      button.dataset.found = item.id;
      button.setAttribute('aria-haspopup','dialog');
      button.setAttribute('aria-pressed',String(bag.has(item.id)));
      const image = new Image();
      image.src = item.src;
      image.alt = '';
      button.append(image,item.name);
      button.onclick = () => openPassport(item,button);
      list.append(button);
    }
    list.scrollTop = 0;
  }
  function reset() {
    if (!input.value) return;
    input.value = '';
    render();
  }
  input.disabled = false;
  input.oninput = render;
  clear.onclick = () => { reset(); input.focus(); };
  room.querySelector('.box-frame').addEventListener('keydown', event => {
    if (event.isComposing || !input.value) return;
    if (event.key==='Escape') {
      event.preventDefault();
      clear.click();
    } else if (event.target===input && ['ArrowDown','Enter'].includes(event.key)) {
      event.preventDefault();
      const first = list.querySelector('button');
      if (event.key==='Enter' && list.childElementCount===1) first?.click();
      else first?.focus();
    }
  });
  room.querySelector('#order').addEventListener('click',reset);
  room.querySelector('#album-open').addEventListener('click',reset);
  return item => available.set(item.id,item);
}
