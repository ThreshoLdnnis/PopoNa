import {navigation} from '../shared/places.js';
import {sessionEntries} from '../shared/archive.js';
import {renderRecipes,tile} from '../shared/recipe-list.js';
import {works} from '../gallery/works.js';
import {posts} from '../community/ideas.js';
import {designers,products} from '../make/kit.js';
import catalog from '../box/items.json' with {type:'json'};
import {sketchURL} from '../make/art.js';
import {mountAccount} from './account.js';

document.body.prepend(navigation('mine'));
const $=selector=>document.querySelector(selector);
function render(){
  const drafts=$('#drafts'),recipes=$('#recipes'),stars=$('#stars');
  for(const grid of [drafts,recipes,stars])grid.replaceChildren();
  renderRecipes(recipes);
  for(const state of sessionEntries('speedwell.desk.')){
    if(!Array.isArray(state?.sheets)||!Array.isArray(state.basket)||!state.basket.length)continue;
    const items=state.basket.map(item=>catalog.find(it=>it.id===item?.id));
    if(items.some(item=>!item))continue;
    const current=state.sheets[state.active]??state.sheets.at(-1);
    const query=new URLSearchParams({resume:items.map(it=>it.id).join(',')});
    if(state.example)query.set('example','1');
    if(state.ref)query.set('ref',state.ref);
    const href='/make/?'+query+'#studio';
    const names=items.map(it=>it.name).join('、');
    if(current?.options&&Object.hasOwn(products,current.kind)){
      let image;
      try{image=sketchURL(current)}catch{continue}
      drafts.append(tile(href,image,products[current.kind].name,
        names+'（'+state.sheets.length+' 张画稿）'));
    }else if((state.lines?.length||state.tale?.personal||state.brief)&&Object.hasOwn(designers,state.agent)){
      drafts.append(tile(href,items[0].src,'继续与 '+designers[state.agent][0]+' 对话',names));
    }
  }
  const entries=new Map(works.map(([name,,code])=>[code,[name,'/gallery/art/'+code+'.webp','/gallery/?show='+code]]));
  for(const post of posts){
    if(!entries.has(post.id))entries.set(post.id,[post.title,'/community/'+post.src,'/community/?post='+post.id]);
  }
  for(const [code,[name,src,url]] of entries){
    try{
      if(localStorage.getItem('speedwell.collection.favorite.'+code)==='1')stars.append(tile(url,src,name));
    }catch{break}
  }
  for(const grid of [drafts,recipes,stars])grid.parentElement.hidden=!grid.childElementCount;
  const hasWork=!!(drafts.childElementCount||recipes.childElementCount);
  $('#empty').hidden=hasWork;
  $('#notice').hidden=!hasWork||!$('#account').hidden;
}
render();
mountAccount(render);
window.addEventListener('pageshow',e=>{if(e.persisted)render()});
window.addEventListener('storage',render);
