import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';
import {briefDocument,readBrief,recordBrief,bindDraftBrief} from '../public/make/brief.js';
import {defaults} from '../public/make/edits.js';
import {designers} from '../public/make/kit.js';

const read=path=>readFileSync(new URL('../public/'+path,import.meta.url),'utf8');
const catalog=JSON.parse(read('box/items.json'));
const basket=catalog.filter(item=>['phone','denim'].includes(item.id));
const plan={stage:'概念提案',goal:'随身袋',concept:'把明线留在外面。',style:'牛仔布配棉带。',
 materials:'另备棉带。',structure:'外片可以替换。',budget:'先试用原有布袋。',safety:'核对接合处。',
 nextStep:'先用纸片试大小。',question:'想装多大的书？'};
const packet=(designBrief=plan,kind='')=>({mode:'local',designerId:'weave',briefKind:kind,
 reply:'我们可以先做纸样。',ideas:kind?[kind]:[],edit:'',check:'试拿。',designBrief});
const sheet=(id,kind,version)=>({id,kind,version,agent:'weave',changes:{},options:defaults[kind]});

test('Only bounded text fields enter a brief, and all six designers can use it',()=>{
 assert.equal(readBrief({concept:['malformed'],goal:'x'}),null);
 const checked=readBrief({...plan,stage:'unknown',private:'no',question:'',goal:'🪡'.repeat(200)});
 assert.equal(checked.stage,'概念提案');
 assert.equal([...checked.goal].length,120);
 assert(!('private' in checked||'question' in checked));
 for(const [agent,[name]] of Object.entries(designers)){
   const state={agent,phase:'studio',sheets:[],lines:[],unsent:'do not copy'};
   recordBrief(state,{...packet(),designerId:agent});
   const doc=briefDocument(state,basket);
   assert.match(doc.author,new RegExp(name));
   for(const value of Object.values(plan))assert(doc.text.includes(value));
   assert(!doc.text.includes(state.unsent));
 }
});

test('Switching versions or materials cannot reuse the wrong brief',()=>{
 const [one,two,other]=[sheet(0,'denim',1),sheet(1,'denim',2),sheet(2,'frame',1)];
 const state={phase:'studio',agent:'weave',sheets:[one,two,other],active:0,lines:[]};
 recordBrief(state,packet({...plan,goal:'灯罩原稿'},'denim'));
 bindDraftBrief(state,one);
 recordBrief(state,packet({...plan,stage:'改稿推敲',goal:'改用深蓝色'},'denim'));
 bindDraftBrief(state,two);
 assert.match(briefDocument(state,basket).text,/织光匣 v1[^]*灯罩原稿/);
 state.active=1;
 assert.match(briefDocument(state,basket).text,/织光匣 v2[^]*改用深蓝色/);
 state.active=2;
 assert.match(briefDocument(state,basket).text,/手机屏相框 v1/);
 assert.doesNotMatch(briefDocument(state,basket).text,/深蓝色|灯罩原稿/);
 state.active=0;
 one.sharedStock=['panel'];
 const refreshed=briefDocument(state,[...basket,{id:'panel',name:'灯片'}]);
 assert.match(refreshed.author,/浏览器整理/);
 assert.doesNotMatch(refreshed.text,/灯罩原稿/);
 state.agent='sen';
 assert.doesNotMatch(briefDocument(state,basket).text,/灯罩原稿/);
});

test('The desk follows text-only turns, offline failures, older responses, copy and reset',async t=>{
 const {window}=new JSDOM(read('make/index.html'),{url:'https://example.test/make/?item=denim'});
 t.after(()=>window.close());
 const {document,location,history,sessionStorage,Image,Option}=window;
 const $=selector=>document.querySelector(selector);
 const current=()=>JSON.parse(sessionStorage.getItem(JSON.parse(sessionStorage.getItem('speedwell.desk.now'))));
 const timers=t.mock.timers;
 timers.enable({apis:['setTimeout','setInterval']});
 const calls=[];
 let response=packet(),copied='';
 Object.assign(globalThis,{window,document,location,history,sessionStorage,Image,Option,
   matchMedia:()=>({matches:false,addEventListener(){}}),ResizeObserver:class{observe(){}},
   fetch:async(path,opts)=>{
     if(path==='/box/items.json')return Response.json(catalog);
     if(path==='/api/status')return Response.json({csrf:'test',ready:true});
     assert.equal(path,'/api/design');
     calls.push(JSON.parse(opts.body));
     if(!response)throw Error('offline');
     return Response.json(response);
   }});
 window.HTMLElement.prototype.animate=()=>({});
 window.HTMLDialogElement.prototype.showModal=function(){this.open=true};
 window.HTMLDialogElement.prototype.close=function(){this.open=false};
 window.scrollTo=()=>{};
 Object.defineProperties($('#field'),{clientWidth:{value:970},clientHeight:{value:630}});
 const flush=()=>new Promise(resolve=>setImmediate(resolve));
 async function send(selector,text){
   const input=$(selector);
   input.value=text;input.dispatchEvent(new window.Event('input'));
   input.form.dispatchEvent(new window.Event('submit',{cancelable:true}));
   await flush();timers.tick(3000);await flush();timers.tick(3000);await flush();
 }
 await import('../public/make/desk.js?brief-test');
 await flush();
 assert($('#brief .open-brief').hidden);
 await send('#idea','我想做个随身袋。');
 assert.equal(calls[0].localOnly,true);
 assert.match($('#empty .text-plan').textContent,/随身袋/);
 assert.equal(current().sheets.length,0);
 $('#chat .open-brief').click();
 assert($('#designBrief').open);
 assert.equal($('#briefAuthor').textContent,'Tess · 设计师规则');
 $('#copyBrief').click();await flush();
 assert.equal($('#briefManual').hidden,false);
 assert($('#briefManual').value.includes(plan.question));
 $('#refineBrief').click();
 assert.equal(document.activeElement,$('#words'));
 response=packet({...plan,concept:'<img src=x>加宽提手。',question:'',budget:'控制在 80 元内。'});
 await send('#words','提手加宽，预算 80 元。');
 assert(calls.at(-1).history.some(line=>line.role==='assistant'&&line.text.includes('随身袋')));
 assert(!calls.at(-1).history.some(line=>line.role==='user'&&line.text.includes('简报目标')));
 $('#chat .open-brief').click();
 assert(!$('#briefFields img'));
 assert.match($('#briefFields').textContent,/<img src=x>加宽提手/);
 assert(!$('#briefFields .question'));
 window.navigator.clipboard={async writeText(text){copied=text}};
 $('#copyBrief').click();await flush();
 assert.match(copied,/80 元内/);
 assert(!copied.includes(plan.question));
 assert.match($('#briefStatus').textContent,/已复制/);
 $('#refineBrief').click();
 response=null;
 await send('#words','能用旧棉带吗？');
 assert.equal(current().sheets.length,0);
 assert.match(current().designBrief.budget,/80/);
 assert.match($('#log').textContent,/上一版简报已保留/);
 $('#new').click();$('#startOver').click();
 assert.equal($('#brief .open-brief').hidden,true);
 assert(!current().designBrief);
 response=packet({...plan,goal:'口袋灯罩'},'denim');
 await send('#idea','做个口袋灯罩。');
 assert.equal($('#brief .open-brief').hidden,false);
 $('#brief .open-brief').click();
 assert.match($('#briefFields').textContent,/口袋灯罩/);
 $('#refineBrief').click();
 $('#begin').click();timers.tick(3000);await flush();
 assert.equal(current().sheets[0].proposal.fields.goal,'口袋灯罩');
 response={...packet({...plan,goal:'新的暖色灯罩'},'denim'),edit:'光暖一点'};
 await send('#words','光暖一点');
 assert.equal(current().sheets.length,2);
 $('#chat .open-brief').click();
 assert.match($('#briefFields').textContent,/织光匣 v2[^]*新的暖色灯罩/);
 $('#refineBrief').click();
 $('#plane .sheet[data-id="0"]').click();
 $('#chat .open-brief').click();
 assert.match($('#briefFields').textContent,/织光匣 v1[^]*口袋灯罩/);
 $('#refineBrief').click();
 $('#new').click();$('#startOver').click();
 response=packet(plan,'denim');delete response.designBrief;delete response.briefKind;
 await send('#idea','做个灯罩。');
 $('#brief .open-brief').click();
 assert.match($('#briefAuthor').textContent,/浏览器整理/);
 assert.doesNotMatch($('#briefFields').textContent,/口袋灯罩|随身袋/);
});
