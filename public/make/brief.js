import {designers,products} from './kit.js';
import {element,button,img,title} from './board.js';
import {describe} from '../work/catalog.js';

const labels={
 goal:'用途与限制', concept:'设计方向', style:'外观与手感', materials:'材料准备',
 structure:'结构与工艺', budget:'预算取舍', safety:'安全与核验', nextStep:'下一步', question:'待确认'
};
const stages=['需求澄清','概念提案','改稿推敲','落地核验'];

// Only the current private workspace keeps the brief. Never serialize an entire
// response, an unsubmitted thought or the assigned designer's internal prompt.
export function readBrief(data){
 if(!data||typeof data!=='object'||Array.isArray(data))return null;
 const fields={};
 for(const key of Object.keys(labels)){
   const value=data[key];
   if(typeof value==='string'&&value.trim())fields[key]=[...value.trim()].slice(0,120).join('');
 }
 if(!fields.concept||!fields.goal)return null;
 return {stage:stages.includes(data.stage)?data.stage:'概念提案',...fields};
}
export function recordBrief(state,reply,selected){
 state.designBrief=readBrief(reply?.designBrief);
 const kind=reply?.briefKind??reply?.ideas?.[0]??selected?.kind;
 state.briefBy=state.designBrief?{designer:state.agent,mode:reply.mode,kind:Object.hasOwn(products,kind)?kind:''}:null;
}
export function latestBrief(state){
 return state.briefBy?.designer===state.agent?readBrief(state.designBrief):null;
}
const stockKey=sheet=>[...(sheet.sharedStock||[])].sort().join(',');
export function bindDraftBrief(state,sheet){
 const fields=latestBrief(state);
 if(!sheet||!fields||sheet.kind!==state.briefBy.kind)return;
 state.briefBy.sheet=sheet.id;
 sheet.proposal={...state.briefBy,fields,stock:stockKey(sheet)};
}
export function briefSheet(state){
 if(state.phase==='counter'&&(state.brief||state.tale))return null;
 return state.sheets[state.active]||state.sheets[state.briefBy?.sheet];
}

// Older services and local shortcuts can still make a useful record from the
// selected drawing's real parts list, or the inspiration the user is reading.
function browserBrief(state,basket,note,sheet){
 const turns=state.tale?.turns||state.lines;
 const reply=state.brief||turns.findLast(turn=>turn.role==='assistant')?.text;
 const request=turns.findLast(turn=>turn.role==='user')?.text;
 const counter=state.phase==='counter'&&(!!state.brief||!!state.tale);
 const goal=counter&&state.wish||request;
 const question=counter&&(state.briefSource||reply?.match(/[^。！？]*？/g)?.at(-1));
 if(sheet){
   const d=describe(sheet.kind,{...sheet,basket,changes:Object.values(sheet.changes)});
   const missing=d.supplies.filter(p=>!p.brought).map(p=>p.short);
   return {
     stage:sheet.version>1?'改稿推敲':'概念提案',
     goal:d.to,concept:d.intro,structure:d.retained.map(p=>p.short+'，'+p.now).join('。'),
     materials:missing.length?'另备'+missing.join('、')+'。':'清单已选齐，打样前仍需试配。',
     safety:d.note,nextStep:d.steps[0]
   };
 }
 if(!counter&&note)return {stage:'概念提案',goal:goal||note.piece,concept:note.title+' · '+note.text,
   materials:'另备'+note.needs+'。',nextStep:note.first,safety:note.check};
 const candidates=counter?state.briefIdeas:state.sheets.map(s=>s.kind);
 const names=[...new Set(candidates||[])].map(k=>products[k]?.name).filter(Boolean);
 return {
   stage:counter?'需求澄清':'概念提案',goal,
   concept:reply,question:question!==reply&&question,
   nextStep:names.length?'比较'+names.join('、')+'，选一个方向继续。':null
 };
}

export function briefDocument(state,basket,note){
 const sheet=briefSheet(state);
 const source=sheet?sheet.proposal:state.briefBy;
 const sameDraft=sheet&&source?.designer===state.agent&&source.sheet===sheet.id&&
   source.kind===sheet.kind&&source.stock===stockKey(sheet);
 const fromService=sheet?sameDraft&&readBrief(source.fields):latestBrief(state);
 const fields=fromService||browserBrief(state,basket,note,sheet);
 const name=designers[fromService?state.agent:sheet?.agent||state.agent][0];
 const author=name+' · '+(fromService?source.mode==='model'?'AI 对话':'设计师规则':'浏览器整理');
 const items=[['已选材料',basket.map(item=>item.name).join('、')]];
 if(sheet){
   items.unshift(['对应画稿',title(sheet)]);
   const details=Object.values(sheet.changes).filter(item=>typeof item==='string').join('，');
   if(details)items.push(['本稿细节',details]);
 }
 for(const [key,label] of Object.entries(labels)){
   if(fields[key])items.push([label,fields[key],key]);
 }
 const text=['婆婆纳 PopoNa · 设计简报',fields.stage+'　'+author,'',
   ...items.map(([label,value])=>label+'　'+value)].join('\n');
 return {stage:fields.stage,author,items,text};
}

export function showBrief({stage,author,items,text},onRefine){
 const dialog=document.querySelector('#designBrief');
 const get=id=>dialog.querySelector('#'+id);
 const manual=get('briefManual'),status=get('briefStatus'),copy=get('copyBrief');
 get('briefStage').textContent=stage;
 get('briefAuthor').textContent=author;
 get('briefFields').replaceChildren(...items.map(([label,value,key])=>{
   const row=element('div',null,key);
   row.append(element('dt',label),element('dd',value));
   return row;
 }));
 status.textContent='';
 manual.hidden=true;manual.value='';
 copy.disabled=false;
 copy.onclick=async function copyText(){
   copy.disabled=true;
   try{
     await dialog.ownerDocument.defaultView.navigator.clipboard.writeText(text);
     if(!dialog.open||copy.onclick!==copyText)return;
     status.textContent='已复制完整简报。';
     manual.hidden=true;
   }catch{
     if(!dialog.open||copy.onclick!==copyText)return;
     status.textContent='浏览器无法直接复制，请手动复制下方选中的文字。';
     manual.value=text;
     manual.hidden=false;manual.focus();manual.select();
   }finally{if(copy.onclick===copyText)copy.disabled=false}
 };
 get('refineBrief').onclick=()=>{dialog.close();onRefine()};
 dialog.showModal();
 get('briefContent').scrollTop=0;
}

// A conversation can be useful even if no corresponding illustration exists.
export function showTextPlan(holder,brief,basket,open,alternate){
 const article=element('article',null,'text-plan');
 const heading=element('header');
 heading.append(element('h2','设计简报'),element('span',brief.stage));
 const objects=element('div',null,'plan-stock');
 for(const item of basket.slice(0,4))objects.append(img(item.src,item.name));
 const steps=element('dl');
 for(const key of ['goal','concept','nextStep','question']){
   if(brief[key])steps.append(element('dt',labels[key]),element('dd',brief[key]));
 }
 const actions=element('footer');
 const full=button('查看完整简报',open);
 full.setAttribute('aria-haspopup','dialog');
 actions.append(full);
 if(alternate)actions.append(button('翻看灵感纸条',alternate));
 article.append(heading,objects,steps,actions);
 holder.replaceChildren(article);
 holder.hidden=false;
 holder.scrollTop=0;
}
