import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';

const read = file => readFileSync(new URL('../public/box/'+file,import.meta.url),'utf8');
const items = JSON.parse(read('items.json'));
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const next = () => new Promise(resolve=>setImmediate(resolve));
const key = (node,key,isComposing=false) => node.dispatchEvent(new window.KeyboardEvent('keydown',{key,isComposing,bubbles:true,cancelable:true}));
const type = (node,value) => {
  node.value=value;
  node.dispatchEvent(new window.Event('input',{bubbles:true}));
};
async function loadBox(t) {
  const dom = new JSDOM(read('index.html'),{url:'https://demo.test/box/'});
  const {window} = dom;
  t.after(()=>window.close());
  const {document,location,history,sessionStorage,Image,MutationObserver,getComputedStyle} = window;
  const media = {matches:false};
  Object.assign(globalThis, {window,document,location,history,sessionStorage,Image,MutationObserver,getComputedStyle,
    ResizeObserver:class{observe(){}}, requestAnimationFrame:()=>1, cancelAnimationFrame(){}, matchMedia:()=>media,
    fetch:async src=>{ assert.equal(src,'items.json'); return {json:async()=>items}; }
  });
  // 真实 Matter，统一用方形轮廓来测试交互。真实图片及物理运动由 box-physics.mjs 覆盖。
  new Function(read('vendor/matter.min.js')).call(window);
  Object.defineProperties($('#shelf'),{clientWidth:{value:352},clientHeight:{value:400}});
  window.HTMLImageElement.prototype.decode=async function(){
    Object.defineProperties(this,{naturalWidth:{value:16},naturalHeight:{value:16}});
  };
  window.HTMLCanvasElement.prototype.getContext=()=>({
    drawImage(){}, getImageData:()=>({data:new Uint8Array(16*16*4).fill(255)})
  });
  window.HTMLElement.prototype.animate=()=>({cancel(){},finished:Promise.resolve()});
  window.HTMLDialogElement.prototype.showModal=function(){this.open=true;this.querySelector('button').focus()};
  window.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new window.Event('close'))};
  await import('../public/box/box.js?finder');
  await next();
  assert.equal($('#order').disabled,false);
  const visits=[];
  dom.reconfigure({windowTop:{location:{assign:url=>visits.push(new URL(url))}}});
  return {visits,media};
}

test('百宝箱查找、护照选物和进入设计室共用同一篮材料', async t=>{
  const {visits,media}=await loadBox(t);
  const field=$('#findObject');
  const ids=()=>JSON.parse(sessionStorage.getItem('speedwell.bag.v1')||'[]').map(it=>it.id);
  const target=()=>new URL($('#proceed').href);
  await t.test('搜不到时可以清除，输入法选词不会提前打开护照',()=>{
    field.focus();
    type(field,'  网球 ');
    assert.equal($$('[data-found]').length,0,'相册物件尚未加入');
    assert.match($('#matches').textContent,/没找到/);
    $('#clearFind').click();
    assert.equal(document.activeElement,field);
    assert.equal($('#shelf').inert,false);
    type(field,'牛仔');
    assert.equal($('#shelf').inert,true);
    assert.equal($('[data-found]').dataset.found,'denim');
    key(field,'Enter',true);
    assert.equal($('#passport').open,false);
    key(field,'Enter');
    assert.equal($('#passName').textContent,'旧牛仔裤');
    assert.deepEqual(ids(),[]);
    $('#passSelect').click();
    assert.equal(document.activeElement,$('[data-found=denim]'));
    assert.equal($('[data-found=denim]').getAttribute('aria-pressed'),'true');
    assert.deepEqual(ids(),['denim']);
  });
  await t.test('已选物品补写故事后，两个入口都只带护照编号，辅料随选随撤',()=>{
    $('[data-found=denim]').click();
    type($('#myNote'),'第一次实习穿的牛仔裤');
    $('#closePass').click();
    assert.equal(target().search,'?from=box&passport=denim');
    assert.equal($('[data-place=make]').href,target().href);
    $('#materials [data-item=clip]').click();
    assert.deepEqual(ids(),['denim','clip']);
    assert.equal($('#basket [data-item=clip] span').textContent,'灯头卡扣');
    $('#basket [data-item=clip]').click();
    assert.deepEqual(ids(),['denim']);
    assert.equal(document.activeElement,$('#basket [data-item=denim]'));
  });
  await t.test('多个结果可用方向键浏览，Esc 返回。货架只占一个 Tab 停靠点',()=>{
    type(field,'旧');
    const [first,second]=$$('[data-found]');
    first.getBoundingClientRect=()=>({left:10,top:20,width:64,height:80});
    second.getBoundingClientRect=()=>({left:100,top:20,width:64,height:80});
    key(field,'ArrowDown');
    assert.equal(document.activeElement,first);
    key(first,'ArrowRight');
    assert.equal(document.activeElement,second);
    assert.equal(first.tabIndex,-1);
    key(second,'Escape');
    assert.equal(field.value,'');
    assert.equal($('#matches').hidden,true);
    assert.equal(document.activeElement,field);
    $('#order').click();
    assert.equal($$('[data-shelf][tabindex="0"]').length,1);
    const denim=$('[data-shelf=denim]');
    denim.focus();
    assert.equal($('[data-shelf][tabindex="0"]'),denim);
    assert.equal(denim.getAttribute('aria-pressed'),'true');
    assert.equal($('#shelf .tag').textContent,'旧牛仔裤');
    $('#basket [data-item=denim]').click();
    assert.equal(target().searchParams.has('passport'),false);
    assert.equal(denim.getAttribute('aria-pressed'),'false');
  });
  await t.test('从相册添加后可直接搜索，护照按钮带齐已选物品并指定当前故事',async()=>{
    media.matches=true;
    $('#album-open').click();
    $('[data-photo=ball]').click();
    await next();
    $('#closePass').click();
    type(field,'网球');
    $('[data-found=ball]').click();
    $('#passSelect').click();
    type(field,'铅笔');
    $('[data-found=pencil]').click();
    assert.match($('#passDesign').textContent,/2 件/);
    $('#passDesign').click();
    assert.deepEqual(ids(),['ball','pencil']);
    assert.equal(visits.at(-1).search,'?from=box&passport=pencil');
    assert.equal($('#passport').open,false);
  });
});
