import {api} from './api.js';
import {replaceWorkspace,snapshotWorkspace} from './workspace.js';

// Consent and the revision we edited belong to a tab. The account signal is
// shared so an old tab cannot upload its owner's drafts after a user switch.
const metaKey='popona.workspace.sync';
const accountKey='popona.workspace.owner';
let pending=null;
let debounce;
let pageOwner=syncInfo().ownerId;
let stale=false;

// A cached editor can still receive pagehide after a sign-out in another tab.
// Its in-memory draft must never be written back to the new session.
export const workspaceActive=()=>!stale;

export function syncInfo(){
  try{return JSON.parse(sessionStorage.getItem(metaKey))||{}}
  catch{return {}}
}

function update(meta){
  sessionStorage.setItem(metaKey,JSON.stringify(meta));
  window.dispatchEvent(new Event('popona-sync'));
}

function forget(){
  clearTimeout(debounce);
  replaceWorkspace({});
  sessionStorage.removeItem(metaKey);
}

export function setOwner(user){
  const meta=syncInfo(),previous=meta.ownerId;
  if(!previous&&!user)return;
  if(previous&&previous!==user?.id)forget();
  pageOwner=user?.id;
  if(user&&previous!==user.id)update({ownerId:user.id,enabled:false,dirty:false});
  if(user&&previous===user.id&&meta.error==='unauthorized'){
    update({...meta,enabled:false,error:null});
  }
  try{localStorage.setItem(accountKey,String(user?.id||''))}catch{}
}

export function sessionExpired(){
  const meta=syncInfo();
  if(!meta.ownerId)return;
  clearTimeout(debounce);
  update({...meta,enabled:false,error:'unauthorized'});
}

function invalidateOtherTabs(){
  const owner=syncInfo().ownerId;
  if(pageOwner!==owner){
    stale=true;
    location.replace('/mine/');
    return;
  }
  let current;
  try{current=localStorage.getItem(accountKey)}catch{return}
  if(owner&&current!==null&&current!==String(owner)){
    stale=true;
    forget();
    location.replace('/mine/');
  }
}

export function restoreBackup(remote){
  const {ownerId,version,updatedAt}=remote;
  if(stale||!ownerId||ownerId!==syncInfo().ownerId)throw Object.assign(new Error(),{code:'owner_changed'});
  replaceWorkspace(remote.data);
  update({ownerId,version,updatedAt,enabled:true,dirty:false});
}

export function pauseSync(){
  update({...syncInfo(),enabled:false,paused:true,error:null});
  clearTimeout(debounce);
}

export function workspaceChanged(){
  const meta=syncInfo();
  if(stale||!meta.ownerId)return;
  try{update({...meta,dirty:true})}catch{return}
  if(meta.enabled&&!meta.error)schedule();
}

function schedule(){
  clearTimeout(debounce);
  debounce=setTimeout(()=>saveBackup().catch(()=>{}),1100);
}

// Avoid restoring or logging out while the server is acknowledging an edit.
export async function syncIdle(action){
  clearTimeout(debounce);
  if(pending)await pending.catch(()=>{});
  try{return await action()}
  finally{
    const {enabled,dirty,error}=syncInfo();
    if(enabled&&dirty&&!error)schedule();
  }
}

function sameData(a,b){
  return Object.keys(a).length===Object.keys(b).length&&
    Object.entries(a).every(([key,value])=>value===b[key]);
}

export function saveBackup(version){
  if(pending)return pending;
  const current=syncInfo();
  if(stale||!current.ownerId)return;
  const manual=version!==undefined;
  if(!manual&&(!current.enabled||!current.dirty||current.error))return;
  clearTimeout(debounce);
  const {ownerId}=current;
  pending=(async()=>{
    try{
      const data=snapshotWorkspace();
      let remote;
      try{
        remote=await api('/api/workspace',{
          method:'PUT',body:{ownerId,version:version??current.version,data}
        });
      }catch(error){
        // Navigation may have interrupted the response after an earlier PUT
        // committed. Only acknowledge an identical snapshot in that case.
        if(error.code!=='conflict')throw error;
        remote=await api('/api/workspace');
        if(ownerId!==remote.ownerId||!sameData(data,remote.data))throw error;
      }
      const latest=syncInfo();
      if(stale||latest.ownerId!==ownerId||remote.ownerId!==ownerId)return;
      const changed=!sameData(data,snapshotWorkspace());
      const enabled=manual||latest.enabled;
      update({ownerId,enabled,dirty:changed,version:remote.version,updatedAt:remote.updatedAt});
      if(changed&&enabled)schedule();
      return remote;
    }catch(error){
      if(syncInfo().ownerId===ownerId){
        update({...syncInfo(),dirty:true,error:error.code||'offline'});
      }
      throw error;
    }
  })().finally(()=>{pending=null});
  return pending;
}

if(globalThis.window===globalThis){
  invalidateOtherTabs();
  window.addEventListener('storage',event=>{
    if(event.key===accountKey)invalidateOtherTabs();
  });
  window.addEventListener('pageshow',invalidateOtherTabs);
  function retry(){
    const current=syncInfo();
    if(current.enabled&&current.dirty&&(!current.error||current.error==='offline')){
      if(current.error)update({...current,error:null});
      schedule();
    }
  }
  window.addEventListener('online',retry);
  // A tab navigation can interrupt the debounce. The dirty bit survives until
  // the server acknowledges the exact private snapshot in this tab.
  retry();
}
