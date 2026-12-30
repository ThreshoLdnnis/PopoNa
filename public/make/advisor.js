import {api} from '../shared/api.js';

let preference = 'rules';
try { preference = sessionStorage.getItem('speedwell.network') || 'rules'; } catch {}
let service, active, checked = 0;
export const isOnline = () => !!service && preference !== 'off';
const modelEnabled = () => isOnline() && service.ready && !service.modelLoginRequired && !service.inviteRequired && preference === 'model';
export function stop() { active?.abort(); active = null; }

function signal() {
  document.body.dataset.online = String(!!modelEnabled());
  for (const node of document.querySelectorAll('.network')) {
    node.hidden = false;
    node.textContent = modelEnabled() ? 'DeepSeek 对话' : isOnline() ? '设计师规则' : '浏览器改稿';
    node.title = '选择对话方式和查看数据使用说明';
  }
}
export async function connect(refresh = false) {
  if (!refresh && (preference === 'off' || Date.now() - checked < 40000)) {
    signal();
    return isOnline();
  }
  try {
    const status = await api('/api/status', {signal:AbortSignal.timeout(3500)});
    service = status.csrf ? status : null;
  } catch { service = null; }
  checked = Date.now();
  signal();
  return isOnline();
}

export function settings() {
  const options = [['off','仅浏览器改稿'],['rules','使用设计师规则']];
  if (service?.ready && !service.modelLoginRequired) options.push(['model','开启 DeepSeek 对话']);
  return {
    invite:!!service?.inviteRequired,
    text: '设计师规则由本站处理。仅浏览器改稿不会发送设计请求。' +
      (!service||service.storage==='browser'?'草稿保存在本标签页。':'账号同步在「我的作品」管理。') +
      (service?.ready && service.modelLoginRequired ? '登录账号后可以启用 DeepSeek。' :
        service?.ready ? '开启 DeepSeek 后，发送的文字、最近六句对话、上轮简报目标、材料名称和当前草图参数会交给模型。请勿填写个人信息。' :
        service?'当前未连接模型，六位设计师可以用各自的规则提案。':'选择「使用设计师规则」可以重新连接服务。'),
    options:options.filter(([value]) => value !== (modelEnabled() ? 'model' : isOnline() ? 'rules' : 'off')),
    async select(value,code) {
      stop();
      if(value==='model' && service?.inviteRequired){
        if(!code)throw Object.assign(new Error(),{code:'invite_invalid'});
        await api('/api/design/access',{method:'POST',body:{code}});
      }
      preference = value;
      try { sessionStorage.setItem('speedwell.network', value); } catch {}
      if (value !== 'off') await connect(true);
      signal();
      if(value==='model'&&service?.inviteRequired)throw Object.assign(new Error(),{code:'invite_invalid'});
      return modelEnabled() ? '已开启 DeepSeek 对话。' : isOnline() ? '已使用设计师规则。' : '当前使用浏览器改稿。';
    }
  };
}

export async function ask(payload) {
  stop();
  const abort = active = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 24000);
  try {
    if (!await connect() || abort.signal.aborted || !isOnline()) return null;
    const result = await api('/api/design', {
      method:'POST', body:{...payload, localOnly:!!payload.localOnly || !modelEnabled()}, signal:abort.signal
    });
    if (!['local','model'].includes(result.mode) || result.designerId !== payload.designerId ||
        typeof result.reply !== 'string' || !Array.isArray(result.ideas)) return null;
    if(['invite_required','model_login_required'].includes(result.fallback))await connect(true);
    return result;
  } catch {
    if (!abort.signal.aborted) checked = 0;
    return null;
  } finally {
    clearTimeout(timeout);
    if (active === abort) active = null;
  }
}
