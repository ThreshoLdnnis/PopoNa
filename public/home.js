import {galleryItems,galleryLink} from './shared/journey.js';
// 每件旧物的横向中心、埋入底边的深度、宽度和倾角。以整堆宽度的 1% 为单位。
const objects = [
  ['cap', 4, 4, 18, 22], ['flask', 23, 3, 22, 22],
  ['tape', 35, 2, 12, -24], ['mug', 57, 4, 15, 23],
  ['disk', 69, 1, 12, -18], ['racket', 90, -1, 17, 22],
  ['clock', 18, 3, 17, -21], ['bear', 77, 1, 18, 30],
  ['phone', 28, 3, 8, 32], ['toy', 98, 0, 13, -17],
  ['cassette', 45, 1, 16, -13], ['cube', 7, 1, 13, -21],
  ['scissors', 30, 4, 19, -8], ['calculator', 90, 5, 10, 40],
  ['ball', 63, 1, 10, 12], ['glasses', 75, 4, 19, -12],
  ['pliers', 51, 4, 17, -14]
];
const pile = document.querySelector('.pile');
for (const [name,x,depth,width,tilt] of objects) {
  const img = new Image();
  img.src = 'objects/' + name + '.webp';
  img.alt = '';
  img.draggable = false;
  img.className = name;
  img.style.setProperty('--x', x+'%');
  img.style.setProperty('--base', -depth+'cqw');
  Object.assign(img.style, {width:width+'%', rotate:tilt+'deg'});
  pile.append(img);
}

// 每件旧物只出现一次，手动切换时画廊和设计室始终指向同一件。
const samples = [...galleryItems.filter(row=>row.kind==='denim'), ...galleryItems.filter(row=>row.kind!=='denim')];
export const subjects = samples.map(row=>[
  row.kind==='toy'?'旧玩具':row.kind==='denim'?'牛仔裤':row.material,
  row.kind==='denim'?'jeans':row.item,new URL(galleryLink(row),location.origin).href
]);
const hero = document.querySelector('.hero');
const counter = document.querySelector('.position');
const start = document.querySelector('.design-now');
const noun = hero.querySelector('.noun');
const photo = hero.querySelector('.photo');
const turn = hero.querySelector('.turn');
const question = hero.querySelector('.question');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const pictures = subjects.map(([,id], i) => {
  if (!i) return photo.firstElementChild;
  const img = new Image();
  img.hidden = true;
  img.alt = '';
  img.draggable = false;
  img.src = '/box/objects/' + (id==='jeans'?'denim':id) + '.webp';
  photo.append(img);
  return img;
});
let index = 0;
function display(next) {
  pictures[index].hidden = true;
  index = next;
  const [name,id,url] = subjects[index];
  hero.dataset.item = id;
  pictures[index].hidden = false;
  noun.replaceChildren(...Array.from(name, char => {
    const glyph = document.createElement('span');
    glyph.textContent = char;
    return glyph;
  }));
  question.href = url;
  const two = n => String(n).padStart(2,'0');
  counter.textContent = two(index + 1) + ' / ' + two(subjects.length);
  counter.setAttribute('aria-label', name + '，第' + (index+1) + '件，共' + subjects.length + '件');
  start.href = '/make/?item=' + encodeURIComponent(samples[index].item);
  start.setAttribute('aria-label','用它设计，带上' + name + '进入设计室');
  hero.setAttribute('aria-label', name + '能做什么？');
  question.setAttribute('aria-label', name + '能做什么？');
  turn.setAttribute('aria-label', name + '，换一件旧物');
}
function cycle(delta) {
  display((index + delta + subjects.length) % subjects.length);
  if (!reduced.matches) {
    for (const target of [noun, pictures[index]]) {
      target.getAnimations().forEach(a => a.cancel());
      target.animate([{opacity:0,translate:'0 .07em'}, {opacity:1,translate:'0 0'}],
        {duration:320,easing:'ease-out'});
    }
  }
}
turn.addEventListener('click', () => cycle(1));
document.querySelector('.previous').addEventListener('click', () => cycle(-1));
document.querySelector('.next').addEventListener('click', () => cycle(1));
display(0);

// 纸标签共用已有便签，鼠标或键盘移到栏目时说明去处。
const purpose=document.querySelector('.purpose');
const welcomeNote=[...purpose.childNodes];
const destinations={
  gallery:['逛逛画廊和社区','看旧物能变成什么'],
  box:['收好手边的旧物','挑几件一起改造'],
  make:['和设计师聊想法','一起画草图、改设计'],
  mine:['接着改上次的画稿','找收藏和制作秘方']
};
for(const link of document.querySelectorAll('nav [data-page]')){
  const [first,second]=destinations[link.dataset.page];
  const explain=()=>purpose.replaceChildren(first,document.createElement('br'),second);
  const reset=()=>purpose.replaceChildren(...welcomeNote);
  link.addEventListener('pointerenter',explain);
  link.addEventListener('focus',explain);
  link.addEventListener('pointerleave',reset);
  link.addEventListener('blur',reset);
}
