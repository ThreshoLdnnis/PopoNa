import {api,session} from '../shared/api.js';
import {element,runAction,collection,recipeLink,submission,watchAccount} from '../shared/social.js';

const posts = '/api/community/posts';
const section = document.querySelector('#live');
let user;

function thread(post, details, summary) {
  const url = posts+'/'+post.id+'/comments';
  const area = element('div','','thread');
  const messages = element('div');
  const status = element('p','','social-status');
  status.setAttribute('role','status');
  area.append(messages,status);
  details.append(area);
  const loadComments = collection(messages,url,'comments',comment=>{
    const line = element('p',comment.text,'message');
    line.prepend(element('small',comment.author));
    if (comment.mine) {
      const button = element('button','删除');
      button.onclick = () => runAction(button,status,async()=>{
        await api('/api/community/comments/'+comment.id+'/delete',{method:'POST',body:{}});
        await reloadComments();
      });
      line.append(button);
    }
    return line;
  },'暂无评论');
  async function reloadComments() {
    const result = await loadComments();
    if (result) summary.textContent = '评论（'+result.total+'）';
  }
  const refresh = element('button','刷新评论');
  refresh.onclick = () => runAction(refresh,status,reloadComments);
  area.append(refresh);
  if (user) {
    const form = element('form');
    const input = element('input');
    input.placeholder = '写公开评论…';
    input.setAttribute('aria-label','写公开评论');
    input.required = true;
    input.maxLength = 240;
    const send = element('button','发送');
    send.type = 'submit';
    const submit = submission(url);
    form.onsubmit = event => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text) return;
      runAction(send,status,async()=>{
        await submit({text});
        input.value = '';
        await reloadComments();
      });
    };
    form.append(input,send);
    area.prepend(form);
  }
  runAction(refresh,status,reloadComments);
}

function postCard(post) {
  const card = element('article','','submission');
  const comments = element('details');
  const summary = element('summary','评论（'+post.comments+'）');
  comments.append(summary);
  comments.ontoggle = () => {
    if (comments.open && comments.childElementCount === 1) thread(post,comments,summary);
  };
  card.append(element('small',post.author),recipeLink(post),comments);
  if (post.mine) {
    const remove = element('button','撤回发布');
    const status = element('p','','social-status');
    status.setAttribute('role','status');
    remove.onclick = () => runAction(remove,status,async()=>{
      if (!confirm('撤回后这条公开作品和它的评论都会移除。确定撤回吗？')) return;
      await api(posts+'/'+post.id+'/withdraw',{method:'POST',body:{}});
      await reloadPosts();
    });
    card.append(remove,status);
  }
  return card;
}

const reloadPosts = collection(document.querySelector('#memberPosts'),posts,'posts',postCard,'还没有公开作品。');
async function showMembers(){
  user = await session();
  try { await reloadPosts(); }
  catch { return; } // The static gallery also runs without an API.
  document.querySelector('#memberHelp').hidden = Boolean(user);
  document.querySelector('#members').open = true;
  section.hidden = false;
  if (location.hash === '#live') section.scrollIntoView();
}
showMembers();
watchAccount();
