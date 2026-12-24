import {api,session} from '../shared/api.js';
import {navigation} from '../shared/places.js';
import {element,runAction,collection,recipeLink,errorMessage,watchAccount} from '../shared/social.js';

document.body.prepend(navigation('mine'));
const inbox = document.querySelector('#inbox');
const url = '/api/workshop/requests';
const labels = {
  submitted:'待评估', reviewing:'工坊评估中', needs_info:'待补充',
  replied:'工坊已答复', closed:'已结束', cancelled:'已撤销'
};

function actions(row) {
  if (row.mine) {
    if (row.status === 'replied') return [['closed','确认收到，结束询样']];
    const result = [];
    if (row.status === 'needs_info') result.push(['submitted','发送补充说明']);
    if (['submitted','reviewing','needs_info'].includes(row.status)) result.push(['cancelled','撤销询样']);
    return result;
  }
  if (!['submitted','reviewing'].includes(row.status)) return [];
  const result = [['needs_info','请对方补充'],['replied','发出评估回复']];
  if (row.status === 'submitted') result.unshift(['reviewing','开始评估']);
  return result;
}

function ticket(row) {
  const article = element('article','','submission');
  article.append(element('h3','#' + row.id + '　' + labels[row.status]),recipeLink(row,'workshop'));
  const thread = element('div','','thread');
  for (const event of row.events) {
    const time = new Date(event.created.replace(' ','T')+'Z').toLocaleString('zh-CN');
    thread.append(element('small', event.author + '　' + labels[event.status] + '　' + time));
    if (event.note) thread.append(element('p',event.note,'message'));
  }
  article.append(thread);
  const transitions = actions(row);
  if (!transitions.length) return article;
  const note = element('textarea');
  note.maxLength = 1000;
  note.rows = 3;
  note.placeholder = row.mine ? '填写工坊需要的尺寸与材料信息' : '写下需要补充的信息或评估意见';
  note.setAttribute('aria-label',note.placeholder);
  if (transitions.some(([action]) => ['submitted','needs_info','replied'].includes(action))) article.append(note);
  const controls = element('div','','actions');
  const status = element('p','','social-status');
  status.setAttribute('role','status');
  for (const [action,label] of transitions) {
    const button = element('button',label);
    button.onclick = () => runAction(button,status,async()=>{
      if (action === 'cancelled' && !confirm('确定撤销这次询样吗？')) return;
      const message = ['cancelled','closed'].includes(action) ? '' : note.value.trim();
      if (!message && ['submitted','needs_info','replied'].includes(action)) {
        status.textContent='请先填写说明。';
        note.focus();
        return;
      }
      await api(url+'/'+row.id+'/status',{method:'POST',body:{status:action,version:row.version,note:message}});
      await reload();
    });
    controls.append(button);
  }
  article.append(controls,status);
  return article;
}

const reload = collection(inbox,url,'requests',ticket,'暂无询样记录。可从 DIY 秘方页选择“请工坊评估”。');
async function openInbox(){
  const user = await session();
  if (!user) return;
  document.querySelector('#login').hidden = true;
  if (user.role === 'workshop') document.querySelector('h1').textContent='工坊收件箱';
  try { await reload(); }
  catch(err){ inbox.textContent=errorMessage(err); }
}
openInbox();
watchAccount();
