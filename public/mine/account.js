import {api} from '../shared/api.js';
import {pauseSync,restoreBackup,saveBackup,sessionExpired,setOwner,syncIdle,syncInfo} from '../shared/cloud.js';
import {hasLocalWork} from '../shared/workspace.js';

const errors={
  invalid_username:'用户名请使用 2–32 位中文、字母、数字、下划线或连字符。',
  invalid_password:'请输入 8–128 位密码。',
  username_taken:'这个用户名已注册，请换一个或切换到登录。',
  invalid_credentials:'用户名或密码不正确。',
  unauthorized:'登录已过期，请重新登录。',
  owner_changed:'登录账号已变化，请刷新页面后重试。',
  conflict:'另一台设备保存了新版。已暂停上传，请选择恢复新版或保留本页。',
  workspace_too_large:'作品超出账号存储上限，请先在本页导出秘方。',
  invalid_workspace:'部分存档格式异常，请先保留本页作品。',
  too_many_requests:'操作频繁，请稍后重试。',
  offline:'暂时无法连接服务器，请检查网络后重试。'
};
const message=error=>errors[error.code]||errors.offline;
const $=id=>document.getElementById(id);
const intro='护照、选材、已发送的对话、画稿和秘方会保存到个人账号。';

export function mountAccount(render){
  const auth=$('auth'), form=$('auth-form');
  let user=null,register=false,remote=null;

  function status(text,error=false){
    $('sync-status').textContent=text;
    $('account').toggleAttribute('data-error',error);
  }

  function refresh(){
    const local=syncInfo();
    $('account').hidden=false;
    $('identity').textContent=user?.username||'访客';
    $('inquiries').textContent=user?.role==='workshop'?'工坊收件箱 ↗':'工坊询样单 ↗';
    $('login').hidden=!!user;
    $('logout').hidden=!user;
    $('sync-actions').hidden=!user;
    $('notice').hidden=!!user||$('empty').hidden===false;
    if(!user){
      if(local.ownerId)status('登录已过期，作品仍在本页。请登录原账号继续同步。',true);
      else status('登录后可在其他设备继续改稿。');
      return;
    }
    $('pause').hidden=!local.enabled;
    $('restore').hidden=remote?.version===0&&!local.version;
    $('upload').textContent=local.enabled?'立即保存':'保存并同步';
    if(local.error){status(message(local),true);return}
    if(!local.enabled){status('当前仅保存在本页。开启同步后，'+intro);return}
    if(local.dirty){status('本页有改动，正在等待同步。');return}
    const date=new Date(local.updatedAt*1000);
    status('已同步至个人账号　'+date.toLocaleString('zh-CN',{hour12:false}));
  }

  function mode(value){
    register=value;
    $('auth-error').textContent='';
    $('auth-title').textContent=register?'创建账号':'登录账号';
    $('password').autocomplete=register?'new-password':'current-password';
    $('submit-auth').textContent=register?'注册并登录':'登录';
    $('switch-auth').textContent=register?'已有账号？登录':'还没有账号？注册';
    $('auth-tips').textContent=register?'用户名 2–32 位，可含中文、字母、数字、下划线和连字符。密码至少 8 位。':'登录后可以恢复个人账号里的选材、护照、对话、画稿和秘方。';
  }

  async function fetchBackup(){
    const backup=await api('/api/workspace');
    if(backup.ownerId!==user?.id)throw Object.assign(new Error(),{code:'owner_changed'});
    return backup;
  }

  async function accountChanged(next){
    setOwner(next);
    user=next;
    remote=null;
    render();
    refresh();
    if(!user)return;
    remote=await fetchBackup();
    const local=syncInfo();
    if(remote.version&&!hasLocalWork()&&!local.dirty&&!local.paused){
      restoreBackup(remote);
      render();
    }
    refresh();
    if(remote.version>(local.version||0)&&hasLocalWork()&&syncInfo().version!==remote.version){
      status('账号里有另一份存档。恢复会替换本页，保存会替换账号里的版本。',true);
    }
  }

  async function run(action){
    const controls=$('account').querySelectorAll('button');
    for(const button of controls)button.disabled=true;
    try{await syncIdle(action)}
    catch(error){
      if(error.status===401||error.code==='unauthorized'){
        user=null;
        sessionExpired();
        refresh();
      }
      status(message(error),true);
    }finally{
      for(const button of controls)button.disabled=false;
    }
  }

  $('login').onclick=()=>{mode(false);auth.showModal()};
  $('close-auth').onclick=()=>auth.close();
  $('switch-auth').onclick=()=>mode(!register);
  auth.onclose=()=>form.reset();
  form.onsubmit=async event=>{
    event.preventDefault();
    if(syncInfo().ownerId&&hasLocalWork()&&!confirm('请使用原账号登录以保留本页作品。切换到其他账号会清除本页的旧账号作品，继续吗？'))return;
    const data={username:$('username').value.trim(),password:$('password').value};
    $('auth-error').textContent='';
    for(const control of form.elements)control.disabled=true;
    try{
      const result=await api('/api/auth/'+(register?'register':'login'),{method:'POST',body:data});
      auth.close();
      await run(()=>accountChanged(result.user));
    }catch(error){
      $('auth-error').textContent=message(error);
    }finally{
      for(const control of form.elements)control.disabled=false;
    }
  };
  $('upload').onclick=()=>run(async()=>{
    const latest=await fetchBackup();
    const local=syncInfo();
    if(!hasLocalWork()&&!local.dirty&&latest.version){
      status('账号里已有作品，请点「从账号恢复」。');return;
    }
    const other=latest.version>0&&latest.version!==local.version;
    if(other&&!confirm('账号已有其他版本。用本页内容替换它，并继续同步后续修改？'))return;
    if(!other&&!local.enabled&&!confirm(intro+'之后本标签页的修改会自动同步，继续吗？'))return;
    remote=await saveBackup(latest.version);
    refresh();
  });
  $('restore').onclick=()=>run(async()=>{
    const latest=await fetchBackup();
    if(!latest.version){status('账号里还没有存档。');return}
    if(hasLocalWork()&&!confirm('用账号存档替换本标签页的选材、护照、对话、画稿和秘方，并启用自动同步？本页未上传的改动将丢失。'))return;
    restoreBackup(latest);
    remote=latest;
    render();
    refresh();
  });
  $('pause').onclick=pauseSync;
  $('logout').onclick=()=>run(async()=>{
    const local=syncInfo();
    if(!confirm((local.dirty||!local.enabled?'未同步的更改将丢失。':'')+'退出会清除本浏览器各标签页中该账号的工作区，保留账号存档。继续吗？'))return;
    await api('/api/auth/logout',{method:'POST',body:{}});
    await accountChanged(null);
  });
  window.addEventListener('popona-sync',refresh);
  async function start(){
    try{
      const info=await api('/api/status');
      if(info.storage==='browser'){
        $('notice').textContent='当前为本地存档。关闭标签页前，请保存需要的秘方。';
        return;
      }
      if(!Object.hasOwn(info,'user'))return;
      if(!info.user&&syncInfo().ownerId){
        user=null;
        sessionExpired();
        return;
      }
      await run(()=>accountChanged(info.user));
    }catch{
      if(syncInfo().ownerId){
        $('account').hidden=false;
        $('login').hidden=true;
        status('暂时无法访问账号，本页可继续使用。联网后刷新以重试。',true);
      }
    }
  }
  start();
  window.addEventListener('pageshow',event=>{if(event.persisted)start()});
}
