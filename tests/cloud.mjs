import test from 'node:test';
import assert from 'node:assert/strict';
import catalog from '../public/box/items.json' with {type:'json'};
import {addDrawing} from '../public/make/board.js';
import {snapshot} from '../public/make/recipe-code.js';
import {hasLocalWork,replaceWorkspace,snapshotWorkspace} from '../public/shared/workspace.js';
import {
  pauseSync, restoreBackup, saveBackup, sessionExpired, setOwner, syncInfo, workspaceChanged
} from '../public/shared/cloud.js';

class Tab {
  getItem(key){return this[key]??null}
  setItem(key,value){this[key]=String(value)}
  removeItem(key){delete this[key]}
}
const bag='speedwell.bag.v1',draft='speedwell.desk.denim',passport='speedwell.passport.denim';

function original(){
  const basket=[{id:'denim',name:'其他来源',src:'https://example.invalid'}];
  const state={agent:'weave',camera:{x:0,y:0,z:1},active:0,sheets:[],basket,
    lines:[{role:'user',text:'我想保留明线'},{role:'assistant',text:'先看看口袋。',check:'检查布料是否破损',ids:[0]}],
    unsent:'还没发出',unsentBrief:'输入中'};
  const sheet=addDrawing(state,'denim');
  const pick={...sheet,basket,changes:[],designer:'Tess',sketch:'generated'};
  const code=snapshot('denim',pick);
  return Object.assign(new Tab(),{
    [bag]:JSON.stringify(basket),[draft]:JSON.stringify(state),[passport]:JSON.stringify({note:'纪念',grams:9}),
    'speedwell.bag.ref':'J2','speedwell.desk.now':JSON.stringify(draft),
    'speedwell.desk.style':'"stage"','speedwell.pick.v1':JSON.stringify(pick),
    'speedwell.album.v1':'["bear"]',
    ['speedwell.archive.denim.'+code]:JSON.stringify({kind:'denim',code,share:false}),
    'speedwell.network':'model','speedwell.collection.favorite.J2':'1',unrelated:'local only'
  });
}

test('保留护照、草图、设计师复核提示和秘方，排除未发送输入、凭证和无关偏好',()=>{
  const source=original();
  const saved=snapshotWorkspace(source);
  assert.equal(Object.keys(saved).length,9);
  const restored=new Tab();
  replaceWorkspace(saved,restored);
  assert.deepEqual(snapshotWorkspace(restored),saved);
  assert.equal(hasLocalWork(restored),true);
  const entry=JSON.parse(restored[draft]);
  assert.equal(entry.basket[0].src,catalog.find(i=>i.id==='denim').src);
  assert.equal(entry.lines[1].check,'检查布料是否破损');
  assert.equal(restored[passport],source[passport]);
  assert.equal(restored['speedwell.network'],undefined);
  assert.equal(restored['speedwell.collection.favorite.J2'],undefined);
  assert.equal(restored.unrelated,undefined);
  assert.equal(entry.unsent,undefined);
  assert.equal(entry.unsentBrief,undefined);
  assert.equal(JSON.parse(source[draft]).unsent,'还没发出');
  assert.equal(JSON.parse(saved['speedwell.pick.v1']).sketch,undefined);
  assert.match(JSON.parse(restored['speedwell.pick.v1']).sketch,/^data:image\/svg\+xml/);
});

test('遇到无法识别的目录项、非法草图或越界存储键，保留原始工作区',()=>{
  const local=original(),before={...local};
  const state=JSON.parse(local[draft]);
  state.sheets[0].options.shell='"><image src="untrusted">';
  for(const invalid of [
    {[draft]:JSON.stringify(state)}, {[bag]:'[{"id":"unknown"}]'},
    {'popona.workspace.sync':'{}'}, {'speedwell.archive.denim.p1.fake':'{}'},
    {'speedwell.bag.ref':'<wrong>'}
  ]){
    assert.throws(()=>replaceWorkspace(invalid,local),{code:'invalid_workspace'});
    assert.deepEqual({...local},before);
  }
});

test('浏览器空间不足时撤销整次恢复',()=>{
  class Full extends Tab {
    setItem(key,value){
      if(key===passport)throw new Error('quota');
      super.setItem(key,value);
    }
  }
  const local=Object.assign(new Full(),{[bag]:'[]',unrelated:'keep'});
  assert.throws(()=>replaceWorkspace(snapshotWorkspace(original()),local),/quota/);
  assert.deepEqual({...local},{[bag]:'[]',unrelated:'keep'});
});

test('同步要用户选择，冲突不覆盖，超时可恢复，跨账号和退出时隔离私有数据',async t=>{
  const local=globalThis.sessionStorage=original();
  globalThis.localStorage=new Tab();
  globalThis.window=new EventTarget();
  t.after(()=>{
    delete globalThis.window;
    delete globalThis.sessionStorage;
    delete globalThis.localStorage;
  });
  let remote={ownerId:2,version:0,data:{}};
  let writes=0,offline=false;
  t.mock.method(globalThis,'fetch',async(path,opts)=>{
    if(offline)throw new Error('offline');
    if(path==='/api/status')return Response.json({csrf:'token'});
    assert.equal(path,'/api/workspace');
    if(opts.method==='PUT'){
      const {version,ownerId,data}=JSON.parse(opts.body);
      assert.equal(ownerId,remote.ownerId);
      writes++;
      if(version!==remote.version)return Response.json({error:'conflict'},{status:409});
      remote={ownerId,version:version+1,data,updatedAt:13};
    }
    return Response.json(remote);
  });
  workspaceChanged();
  await saveBackup();
  setOwner({id:2});
  workspaceChanged();
  await saveBackup();
  assert.equal(writes,0);
  await saveBackup(0);
  assert.equal(writes,1);
  assert.equal(syncInfo().enabled,true);
  assert.equal(syncInfo().dirty,false);
  // An interrupted response can leave the same snapshot one revision ahead.
  remote.version++;
  workspaceChanged();
  await saveBackup();
  assert.equal(syncInfo().version,2);
  remote.version++;
  local[passport]='{"note":"本地更改"}';
  workspaceChanged();
  await assert.rejects(saveBackup(),{code:'conflict'});
  assert.equal(syncInfo().dirty,true);
  assert.equal(syncInfo().error,'conflict');
  assert.equal(JSON.parse(local[passport]).note,'本地更改');
  assert.throws(()=>restoreBackup({...remote,ownerId:3}),{code:'owner_changed'});
  restoreBackup(remote);
  assert.equal(syncInfo().version,3);
  assert.equal(syncInfo().dirty,false);
  assert.equal(JSON.parse(local[passport]).note,'纪念');
  offline=true;
  workspaceChanged();
  await assert.rejects(saveBackup(),{code:'offline'});
  assert.equal(syncInfo().error,'offline');
  offline=false;
  await saveBackup(3);
  assert.equal(syncInfo().version,4);
  pauseSync();
  workspaceChanged();
  await saveBackup();
  assert.equal(remote.version,4);
  sessionExpired();
  assert.equal(syncInfo().error,'unauthorized');
  assert.ok(hasLocalWork(local));
  setOwner({id:2});
  assert.equal(syncInfo().error,null);
  assert.ok(hasLocalWork(local));
  setOwner({id:3});
  assert.equal(hasLocalWork(local),false);
  assert.equal(syncInfo().enabled,false);
  local[passport]='{"note":"新账号"}';
  setOwner(null);
  assert.equal(hasLocalWork(local),false);
  assert.equal(local.unrelated,'local only');
  assert.deepEqual(syncInfo(),{});
});
