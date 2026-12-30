const style=document.createElement('link');
style.rel='stylesheet';
style.href='/shared/paper.css';
document.head.append(style);
const path=location.pathname;
if(path==='/'){
  // A small credit, separate from the moving pile.
  const a=document.createElement('a');
  a.className='sw-credit';a.textContent='图源';a.href='/credits.html#credits';
  const story=document.createElement('a');
  story.className='sw-credit sw-impact';
  story.textContent='认识婆婆纳 ↗';
  story.href='/credits.html';
  document.body.append(story,a);
}
if (window.self!==top) {
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape' && !event.defaultPrevented && !document.querySelector('dialog[open]') && !event.target.matches('input,textarea')) {
      if (window.parent.document.body.classList.contains('leaving')) history.back();
    }
  });
}
