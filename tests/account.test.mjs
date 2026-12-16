import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../dist/account.js',import.meta.url),'utf8');
const settle = () => new Promise(resolve => setImmediate(resolve));
const guest = {user:null, favorites:[]};
const member = {user:'TestUser',context:'test-only-context',favorites:['cat']};

function client({pathname='/', storage=new Map(), blocked=false}={}) {
  class Node extends EventTarget {
    value = '';
    setAttribute() {}
    removeAttribute() {}
    toggleAttribute() {}
    querySelectorAll() { return []; }
    focus() {}
    close() { this.open=false; this.dispatchEvent(new Event('close')); }
    showModal() { this.open=true; }
  }
  const nodes = new Map(), document = new Node(), window = new Node(), requests = [], messages = [];
  const element = id => {
    if (!nodes.has(id)) nodes.set(id,new Node());
    return nodes.get(id);
  };
  document.getElementById = element;
  document.querySelector = selector => blocked && selector==='dialog[open]' ? {} : null;
  window.location = {pathname};
  const sessionStorage = {getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)};
  window.ATLAS_DISCOVERY = {notify: text => messages.push(text)};
  const fetch = (path,options) => new Promise((resolve,reject) => requests.push({path,options,resolve,reject}));
  vm.runInNewContext(source,{window,document,fetch,setTimeout,clearTimeout,AbortController,Event,sessionStorage});
  document.dispatchEvent(new Event('DOMContentLoaded'));
  return {
    account:window.ATLAS_ACCOUNT,window,document,requests,messages,element,
    async reply(action,data,code=200) {
      const r=requests.shift();
      assert.equal(r.path,'/api/account/'+action);
      if (data === null) r.reject(new TypeError('offline'));
      else r.resolve({ok:code<400,status:code,json:async()=>data});
      await settle();
    },
    click(id) { element(id).dispatchEvent(new Event('click')); },
    submit() { element('account-form').dispatchEvent(new Event('submit',{cancelable:true})); }
  };
}

test('the small registration entry opens sign-up directly and disappears after sign-in',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('register-entry');
  assert.equal(c.element('account-title').textContent,'注册账号');
  assert.equal(c.element('account-form').action,'/api/account/register');
  c.click('account-switch');
  assert.equal(c.element('account-form').action,'/api/account/login');
  c.element('account-name').value=member.user;
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('login',member);
  await c.reply('session',member);
  assert.equal(c.element('register-entry').hidden,true);
  assert.equal(c.element('account-label').textContent,member.user);
});

test('registration accepts eight characters and rejects seven before sending a request',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('account-entry');
  c.click('account-switch');
  c.element('account-name').value=member.user;
  c.element('account-pass').value=c.element('account-confirm').value=randomUUID().slice(0,7);
  c.submit();
  assert.equal(c.requests.length,0);
  assert.match(c.element('account-error').textContent,/8 至 128.*调整长度/);
  c.element('account-pass').value=c.element('account-confirm').value=randomUUID().slice(0,8);
  c.submit();
  await c.reply('register',member);
  await c.reply('session',member);
  assert.equal(c.account.user,member.user);
});

test('a registration requires a usable session and never resubmits on lost cookies',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('account-entry');
  c.click('account-switch');
  c.element('account-name').value=member.user;
  c.element('account-pass').value=c.element('account-confirm').value=randomUUID();
  c.submit();
  c.submit();
  assert.equal(c.requests.length,1);
  assert.equal(c.requests[0].options.method,'POST');
  assert.equal(c.requests[0].options.headers['X-Atlas-Client'],'web');
  await c.reply('register',member);
  assert.equal(c.account.user,null);
  await c.reply('session',guest);
  assert.equal(c.account.user,null);
  assert.match(c.element('account-error').textContent,/账号已注册.*Cookie.*重新登录/);
  assert.equal(c.element('account-pass').value,'');
  assert.equal(c.requests.length,0);
  assert.equal(c.messages.length,0);
});

test('network failure on save preserves favorites, refreshes uncertain writes and never retries a POST',async()=>{
  const c=client();
  await c.reply('session',member);
  const write=c.account.save('cat',false);
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{project:'cat',saved:false});
  await c.reply('favorite',null);
  await write;
  assert.deepEqual(c.account.favorites,['cat']);
  assert.match(c.messages[0],/无法确认.*网络.*刷新/);
  assert.equal(c.requests.length,1);
  assert.equal(c.requests[0].options.method,'GET');
  await c.reply('session',{...member,favorites:[]});
  assert.equal(c.account.favorites.length,0);
  assert.equal(c.requests.length,0);
});

test('late session replies cannot undo logout, offline startup recovers when online',async()=>{
  const c=client();
  await c.reply('session',null);
  assert.ok(c.account.offline);
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',member);
  assert.equal(c.account.user,member.user);
  c.window.dispatchEvent(new Event('online'));
  const delayed=c.requests.shift();
  c.click('account-entry');
  c.submit();
  await c.reply('logout',guest);
  delayed.resolve({ok:true,json:async()=>member});
  await settle();
  assert.equal(c.account.user,null);
  assert.equal(c.account.favorites,null);
  assert.deepEqual(c.messages,['已退出登录']);
});

test('Star sends only explicit saves by an authorized user to GitHub, never removals',async()=>{
  const c=client();
  const linked={...member,githubEnabled:true,github:{login:'tester',only:false,connected:true,synced:[]}};
  await c.reply('session',linked);
  c.click('account-entry');
  assert.match(c.element('github-note').textContent,/取消只影响本站/);
  assert.equal(c.element('account-github').hidden,true);
  const save=c.account.save('dog',true);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{project:'dog'});
  await c.reply('github/star',{...linked,sync:'synced',favorites:['cat','dog']});
  assert.equal((await save).sync,'synced');
  const remove=c.account.save('dog',false);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{project:'dog',saved:false});
  await c.reply('favorite',linked);
  await remove;
});

test('GitHub sign-in is optional, account linking checks the local password and requires a GitHub URL',async()=>{
  const c=client();
  await c.reply('session',{...guest,githubEnabled:true});
  c.click('account-entry');
  assert.equal(c.element('github-options').hidden,false);
  assert.equal(c.element('github-label').textContent,'使用 GitHub 登录');
  c.click('account-github');
  await c.reply('github/start',{url:'https://example.org/'});
  assert.equal(c.element('account-error').hidden,false);
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',{...member,githubEnabled:true});
  c.click('account-entry');
  c.click('account-github');
  assert.equal(c.element('account-title').textContent,'关联 GitHub');
  c.element('account-pass').value=randomUUID();
  c.submit();
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
  await c.reply('github/start',{error:{message:'本站密码不正确。',field:'password',action:'请核对后重试。'}},400);
  assert.equal(c.element('account-error').textContent,'本站密码不正确。请核对后重试。');
});

test('expired grants keep site Star usable and GitHub-only users have no password or unlink operation',async()=>{
  const c=client();
  const ghOnly={...member,user:'@43',githubEnabled:true,github:{only:true,login:'tester',connected:false,synced:[]}};
  await c.reply('session',ghOnly);
  c.click('account-entry');
  assert.equal(c.element('account-title').textContent,'@tester');
  assert.equal(c.element('account-switch').hidden,true);
  assert.equal(c.element('github-unlink').hidden,true);
  assert.equal(c.element('github-label').textContent,'重新授权 GitHub');
  const save=c.account.save('dog',true);
  await c.reply('favorite',{...ghOnly,favorites:['cat','dog']});
  await save;
});

test('only a confirmed guest sees the initial login prompt, once per tab and never over another dialog',async()=>{
  const storage=new Map(), c=client({storage});
  assert.ok(!c.element('account-dialog').open);
  await c.reply('session',guest);
  assert.equal(c.element('account-dialog').open,true);
  assert.equal(c.element('account-guest').textContent,'先逛逛');
  c.click('account-guest');
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',guest);
  assert.equal(c.element('account-dialog').open,false);
  for (const [other,result] of [[client({storage}),guest],[client(),member],[client(),null],
    [client({pathname:'/manage'}),guest],[client({blocked:true}),guest]]) {
    await other.reply('session',result);
    assert.ok(!other.element('account-dialog').open);
  }
  const signed=client({storage});
  await signed.reply('session',member);
  const expired=client({storage});
  await expired.reply('session',guest);
  assert.equal(expired.element('account-dialog').open,true);
});

test('guest Star stays local only by choice, and closing discards the pending action',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('account-close');
  let saves=0;
  const prompt=()=>c.account.promptStar(c.element('star'),'dog','Dog',()=>saves++);
  prompt();
  assert.match(c.element('account-note').textContent,/Dog/);
  c.click('account-close');
  assert.equal(saves,0);
  prompt();
  c.click('account-guest');
  assert.equal(saves,1);
  c.click('account-entry');
  assert.equal(c.element('account-submit').textContent,'登录');
  c.click('account-guest');
  assert.equal(saves,1);
  assert.equal(c.requests.length,0);
});

test('login or registration adds just the requested site Star once, after session verification',async()=>{
  for(const [action,project] of [['login','dog'],['register','dog'],['login','cat']]){
    const c=client();
    await c.reply('session',guest);
    c.click('account-guest');
    c.account.promptStar(c.element('star'),project,project,assert.fail);
    if(action==='register')c.click('account-switch');
    c.element('account-name').value=member.user;
    c.element('account-pass').value=c.element('account-confirm').value=randomUUID();
    c.submit();
    c.submit();
    await c.reply(action,member);
    assert.equal(c.requests.length,1);
    await c.reply('session',member);
    if(project==='dog'){
      assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
      assert.deepEqual(JSON.parse(c.requests[0].options.body),{project,saved:true});
      await c.reply('favorite',{...member,favorites:['cat','dog']});
    }
    assert.equal(c.requests.length,0);
    assert.ok(c.account.favorites.includes(project));
    assert.equal(c.element('account-dialog').open,false);
  }
});

test('offline Star rechecks the session, without saving into a recovered account or clearing input',async()=>{
  const c=client();
  await c.reply('session',null);
  c.account.promptStar(c.element('star'),'cat','Cat',assert.fail);
  assert.equal(c.element('account-dialog').open,true);
  c.element('account-name').value='Example';
  await c.reply('session',null);
  assert.match(c.element('account-note').textContent,/Star 未更改.*检查网络/);
  assert.equal(c.element('account-guest').textContent,'重新检查登录状态');
  c.click('account-guest');
  c.click('account-guest');
  await c.reply('session',guest);
  assert.equal(c.element('account-name').value,'Example');
  assert.equal(c.element('account-guest').textContent,'只存到当前浏览器');
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',member);
  assert.equal(c.element('account-dialog').open,false);
  assert.equal(c.requests.length,0);
});

test('session expiry opens login, while a changed account or deliberate logout never replays the write', async()=>{
  for(const current of [guest,{...member,user:'Second',context:'second-test-context'}]){
    const c=client();
    await c.reply('session',member);
    const saving=c.account.save('cat',false);
    await c.reply('favorite',{error:{code:'session_expired'}},401);
    await saving;
    await c.reply('session',current);
    assert.equal(!!c.element('account-dialog').open,!current.user);
    if(!current.user)assert.match(c.element('account-note').textContent,/已过期.*重新登录/);
    assert.equal(c.requests.length,0);
  }
  const c=client();
  await c.reply('session',member);
  c.click('account-entry');
  c.submit();
  await c.reply('logout',guest);
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',guest);
  assert.equal(c.element('account-dialog').open,false);
});

test('a slow initial session cannot trap the user in a disabled login or override a failed submission',async()=>{
  const c=client(), delayed=c.requests.shift();
  c.account.promptStar(c.element('star'),'cat','Cat',assert.fail);
  c.click('account-close');
  c.click('account-entry');
  assert.equal(c.element('account-guest').disabled,false);
  c.element('account-name').value='Example';
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('login',{error:{message:'用户名或密码不正确。',action:'请重新输入。'}},401);
  delayed.resolve({ok:true,json:async()=>member});
  await c.reply('session',guest);
  assert.equal(c.account.user,null);
  assert.equal(c.element('account-name').value,'Example');
  assert.match(c.element('account-error').textContent,/用户名或密码不正确.*请重新输入/);
});
