import {api,session} from '../shared/api.js';
import {element,runAction,collection,submission,watchAccount} from '../shared/social.js';

const url = '/api/community/offers';
const share = document.querySelector('#newOffer');
const form = share.querySelector('form');
const submit = submission(url);
let user;

function offerCard(offer){
  const card = element('article','','submission');
  const actions = element('div','','actions');
  const status = element('p','','social-status');
  status.setAttribute('role','status');
  const labels = {open:'可预留',reserved:'已预留',complete:'已交接'};
  const recipients = offer.claimant ? ' → '+offer.claimant : '';
  card.append(element('small',offer.author+recipients+'　'+labels[offer.status]),
    element('h3',offer.title),element('p',offer.description,'message'),actions,status);
  function action(verb,label) {
    const button = element('button',label);
    button.onclick = () => runAction(button,status,async()=>{
      if (verb === 'complete' && !confirm('确认对方已收到旧物吗？')) return;
      await api(url+'/'+offer.id+'/'+verb,{method:'POST',body:{}});
      await reloadOffers();
    });
    actions.append(button);
  }
  if (user && !offer.mine && offer.status === 'open') action('claim','为我预留');
  if (offer.status === 'reserved') action('release','取消预留');
  if (offer.mine && offer.status === 'reserved') action('complete','确认交接');
  if (offer.mine && offer.status === 'open') action('withdraw','撤回分享');
  return card;
}

const reloadOffers = collection(document.querySelector('#listings'),url,'offers',offerCard,'暂时还没有可用的旧物。');
form.onsubmit = event => {
  event.preventDefault();
  const status = form.querySelector('p');
  runAction(form.querySelector('button'),status,async()=>{
    const fields = Object.fromEntries(new FormData(form));
    await submit(fields);
    form.reset();
    share.open = false;
    await reloadOffers();
  });
};
async function showExchange(){
  user = await session();
  try { await reloadOffers(); }
  catch { return; } // Static demo still offers the built-in examples.
  share.hidden = !user;
  document.querySelector('#signIn').hidden = !!user;
  document.querySelector('#exchange').hidden = false;
  if (user) for (const button of document.querySelectorAll('#offers article button')) {
    button.removeAttribute('aria-pressed');
    button.textContent = '用这个名称发起分享';
    button.onclick = () => {
      share.open = true;
      form.elements.title.value = button.closest('article').querySelector('h3').textContent;
      form.elements.description.focus();
    };
  }
}
showExchange();
watchAccount();
