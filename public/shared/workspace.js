// Only the private design workspace crosses devices. Community activity,
// credentials, provider choices and unsubmitted chat stay outside snapshots.
import catalog from '../box/items.json' with {type:'json'};
import {designers, products} from '../make/kit.js';
import {defaults} from '../make/edits.js';
import {unpack} from '../make/recipe-code.js';
import {sketchURL} from '../make/art.js';

const items=new Map(catalog.map(({id,name,src})=>[id,{id,name,src}]));
const prefix='speedwell.';
const workspaceKey=/^speedwell\.(?:bag\.(?:v1|ref)|album\.v1|passport\.[a-z0-9_-]+|desk\.[\w.-]+|archive\.[\w.-]+|pick\.v1)$/;
const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const text=value=>typeof value==='string';

function check(valid){
  if(!valid)throw Object.assign(new Error('Invalid workspace'),{code:'invalid_workspace'});
}

function basket(list){
  check(Array.isArray(list)&&list.length<=items.size);
  return list.map(item=>{
    check(items.has(item?.id));
    return items.get(item.id);
  });
}

// Board animations insert SVG markup built from these values. Reject unknown
// fields and validate primitive types before any restored drawing is rendered.
function checkDrawing(drawing){
  check(object(drawing)&&text(drawing.kind)&&Object.hasOwn(products,drawing.kind));
  const spec=defaults[drawing.kind];
  check(object(drawing.options));
  for(const [key,value] of Object.entries(drawing.options)){
    check(Object.hasOwn(spec,key));
    const type=typeof spec[key];
    if(type==='number')check(Number.isFinite(value)&&Math.abs(value)<1000);
    else if(type==='boolean')check(typeof value==='boolean');
    else check((key==='bloom'&&value===null)||(text(value)&&/^#[a-f\d]{6}$/i.test(value)));
  }
  drawing.options={...spec,...drawing.options};
}

function checkTurns(lines){
  check(Array.isArray(lines));
  for(const line of lines){
    check(['assistant','user'].includes(line?.role)&&text(line.text));
    check(line.meta==null||text(line.meta));
    check(line.check==null||text(line.check));
    check(!line.ids||(Array.isArray(line.ids)&&line.ids.every(Number.isInteger)));
    check(!line.view||(Number.isInteger(line.view.id)&&['sketch','photo','model'].includes(line.view.p)));
  }
}

function checkDraft(draft){
  check(object(draft)&&text(draft.agent)&&Object.hasOwn(designers,draft.agent)&&Array.isArray(draft.sheets));
  draft.basket=basket(draft.basket);
  for(const field of ['brief','briefMode','briefSource','wish','ref','keepsake']){
    check(draft[field]==null||text(draft[field]));
  }
  if(draft.briefIdeas)check(Array.isArray(draft.briefIdeas)&&draft.briefIdeas.every(id=>text(id)&&Object.hasOwn(products,id)));
  checkTurns(draft.lines);
  if(draft.tale){
    checkTurns(draft.tale.turns);
    check(draft.tale.turns.length&&['recall','direction','memory','place','intact'].includes(draft.tale.step));
  }
  for(const [i,sheet] of draft.sheets.entries()){
    checkDrawing(sheet);
    check(sheet.id===i&&Number.isInteger(sheet.version)&&object(sheet.changes));
    check(!sheet.agent||(text(sheet.agent)&&Object.hasOwn(designers,sheet.agent)));
    check(sheet.summary==null||text(sheet.summary));
    check(!sheet.sharedStock||(Array.isArray(sheet.sharedStock)&&sheet.sharedStock.every(id=>items.has(id))));
    check([sheet.x,sheet.y].every(Number.isFinite));
  }
  check(object(draft.camera)&&[draft.camera.x,draft.camera.y,draft.camera.z].every(Number.isFinite));
  check(draft.active==null||(Number.isInteger(draft.active)&&draft.sheets[draft.active]));
  delete draft.unsent;
  delete draft.unsentBrief;
}

function cleanValue(key,raw){
  check(text(raw));
  if(key==='bag.ref'){
    check(/^[a-zA-Z0-9_-]{0,32}$/.test(raw));
    return raw;
  }
  const value=JSON.parse(raw);
  if(key==='bag.v1')return JSON.stringify(basket(value));
  if(key==='album.v1')check(Array.isArray(value)&&value.every(id=>items.has(id)));
  else if(key.startsWith('passport.')){
    check(items.has(key.slice('passport.'.length))&&object(value));
    check(value.note==null||text(value.note));
    check(value.use==null||text(value.use));
    check(value.added==null||text(value.added));
    check(value.grams==null||(Number.isFinite(value.grams)&&value.grams>0));
  }else if(key==='desk.style')check(text(value));
  else if(key==='desk.now')check(text(value)&&value.startsWith('speedwell.desk.'));
  else if(key.startsWith('desk.'))checkDraft(value);
  else if(key==='pick.v1'){
    checkDrawing(value);
    value.basket=basket(value.basket);
    check(!value.edited||(Array.isArray(value.edited)&&value.edited.every(text)));
    check(!value.changes||(Array.isArray(value.changes)&&value.changes.every(text)));
    delete value.sketch;
  }else if(key.startsWith('archive.')){
    check(object(value)&&key==='archive.'+value.kind+'.'+value.code&&unpack(value.kind,value.code));
  }
  return JSON.stringify(value);
}

function checkedSnapshot(data){
  check(object(data));
  const snapshot={};
  for(const [key,raw] of Object.entries(data)){
    check(workspaceKey.test(key));
    try{snapshot[key]=cleanValue(key.slice(prefix.length),raw)}
    catch{check(false)}
  }
  return snapshot;
}

function readLocal(store){
  const data={};
  for(const key of Object.keys(store)){
    if(workspaceKey.test(key))data[key]=store.getItem(key);
  }
  return data;
}

export function hasLocalWork(store=sessionStorage){
  return Object.keys(store).some(key=>workspaceKey.test(key)&&
    !['speedwell.desk.style','speedwell.desk.now','speedwell.bag.ref'].includes(key)&&
    store.getItem(key)!=='[]');
}

export function snapshotWorkspace(store=sessionStorage){
  return checkedSnapshot(readLocal(store));
}

// Keep a rollback copy in memory so quota errors cannot leave a half-applied
// account snapshot mixed with the previous tab's private records.
export function replaceWorkspace(data,store=sessionStorage){
  const clean=checkedSnapshot(data);
  // Re-create the selected preview from checked parameters. An uploaded SVG
  // never becomes part of a restored page, even when the server sent one.
  const key='speedwell.pick.v1';
  if(clean[key]){
    const pick=JSON.parse(clean[key]);
    clean[key]=JSON.stringify({...pick,sketch:sketchURL(pick)});
  }
  const previous=readLocal(store);
  function replace(entries){
    for(const key of Object.keys(store))if(workspaceKey.test(key))store.removeItem(key);
    for(const [key,value] of Object.entries(entries))store.setItem(key,value);
  }
  try{replace(clean)}
  catch(error){
    replace(previous);
    throw error;
  }
}
