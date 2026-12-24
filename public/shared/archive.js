import {workspaceActive,workspaceChanged} from './cloud.js';

// 访客按标签页存档。开启同步后，私有存档与社区发布仍是两个独立的动作。
const prefix='speedwell.archive.';
export function localRecipe(kind,code){
  try{return JSON.parse(sessionStorage.getItem(prefix+kind+'.'+code))}catch{return null}
}
export function storeRecipe(kind,code,share=false,pick){
  if(!code||!workspaceActive())return false;
  try{
    const key=prefix+kind+'.'+code;
    const old=localRecipe(kind,code);
    const workspace=pick?.workspace||old?.workspace;
    const keepsake=pick?.workspace?pick.keepsake:old?.keepsake;
    const value=JSON.stringify({kind,code,share:share||!!old?.share,workspace,keepsake});
    if(sessionStorage.getItem(key)!==value){
      sessionStorage.setItem(key,value);
      workspaceChanged();
    }
    return true;
  }catch{return false}
}
export function sessionEntries(prefix){
  const entries=[];
  try{
    for(const key of Object.keys(sessionStorage)){
      if(!key.startsWith(prefix))continue;
      try{entries.push(JSON.parse(sessionStorage.getItem(key)))}catch{}
    }
  }catch{}
  return entries;
}
export const recipes=()=>sessionEntries(prefix).filter(row=>typeof row?.code==='string').reverse();
