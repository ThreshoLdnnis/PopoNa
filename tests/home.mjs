import test from 'node:test';
import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';
import {galleryItems, galleryLink} from '../public/shared/journey.js';

const read = path => readFileSync(new URL('../public/'+path, import.meta.url), 'utf8');

test('首页切换示例时，物品、画廊和直接设计入口始终一致', async t => {
  const dom=new JSDOM(read('index.html'), {url:'https://demo.test/'});
  t.after(()=>dom.window.close());
  const {document,Image,location}=dom.window;
  Object.assign(globalThis,{document,Image,location,matchMedia:()=>({matches:true})});
  const {subjects}=await import('../public/home.js');
  const get=key=>document.querySelector('.'+key);
  const seen=new Set();
  for (const [name,id] of subjects) {
    const item=id==='jeans'?'denim':id;
    const row=galleryItems.find(sample=>sample.item===item);
    assert.equal(get('noun').textContent,name);
    assert.equal(get('question').href,new URL(galleryLink(row),location.origin).href);
    assert.equal(new URL(get('design-now').href).searchParams.get('item'),item);
    assert.match(get('design-now').getAttribute('aria-label'),new RegExp(name));
    assert.equal(get('photo').querySelectorAll('img:not([hidden])').length,1);
    assert.equal(get('photo').querySelector('img:not([hidden])').src,location.origin+'/box/objects/'+item+'.webp');
    seen.add(item);
    get('next').click();
  }
  assert.deepEqual(seen,new Set(galleryItems.map(r=>r.item)));
  assert.equal(get('noun').textContent,subjects[0][0]);
  get('previous').click();
  assert.equal(get('noun').textContent,subjects.at(-1)[0]);
  get('turn').click();
  assert.equal(get('noun').textContent,subjects[0][0]);
});

test('导览保留图片来源，三个作品都指向可用的装配模型', () => {
  const dom=new JSDOM(read('credits.html'), {url:'https://demo.test/credits.html'});
  const doc=dom.window.document;
  const works=[...doc.querySelectorAll('.specimen')].map(a=>new URL(a.href).searchParams.get('kind'));
  assert.ok(new Set(works).size>=3);
  assert.ok(works.every(kind=>galleryItems.some(row=>row.kind===kind)));
  const links=[...doc.querySelectorAll('#credits li > a')].map(a=>a.href);
  for(const source of JSON.parse(read('objects/credits.json'))){
    if (existsSync(new URL('../public/objects/'+source.id+'.webp',import.meta.url))) {
      assert.ok(links.includes(new URL(source.page).href),source.id);
    }
  }
  assert.ok(doc.querySelector('#credits a[href="/box/credits.html"]'));
  dom.window.close();
});
