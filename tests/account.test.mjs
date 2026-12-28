import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {randomUUID,webcrypto} from 'node:crypto';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../dist/account.js',import.meta.url),'utf8');
const settle = () => new Promise(resolve => setImmediate(resolve));
const guest = {user:null, favorites:[]};
const member = {user:'TestUser',accountKey:'test-account',context:'test-only-context',favorites:['cat']};
const email = 'test+atlas@example.com';

const unlinkedAccount = {...member,githubEnabled:true,githubSyncAvailable:true};
const linkedAccount = {...member,githubEnabled:true,github:{login:'tester',only:false,syncAvailable:true,connected:false,synced:[]}};
const syncingAccount = {...linkedAccount,github:{...linkedAccount.github,connected:true,syncUntil:Math.floor(Date.now()/1000)+3600}};
const callback = {pathname:'/api/account/github/callback',search:'?state=sample&code=sample'};

function client({pathname='/', storage=new Map(), local=new Map(), blocked=false, occupied='', english=false, search='', clock={}}={}) {
  class Node extends EventTarget {
    value = '';
    setAttribute() {}
    removeAttribute() {}
    toggleAttribute() {}
    querySelectorAll() { return []; }
    focus() { document.activeElement=this; }
    close() { this.open=false; this.dispatchEvent(new Event('close')); }
    showModal() { this.open=true; }
  }
  const nodes = new Map(), document = new Node(), window = new Node(), requests = [], messages = [];
  const element = id => {
    if (!nodes.has(id)) nodes.set(id,new Node());
    return nodes.get(id);
  };
  document.getElementById = element;
  document.querySelector = selector => {
    if (selector==='main a') return element('back');
    if (blocked && selector.includes('dialog[open]')) return {};
    return occupied && selector.includes(occupied) ? {} : null;
  };
  if (english) window.ATLAS_I18N = {lang:'en',t:(_zh,en)=>en};
  const location = window.location = {pathname,search,hash:'#saved',assign(url){this.next=url;},replace(url){this.next=url;}};
  const history = {replaceState(_state,_title,path){location.cleaned=path;}};
  const browserStorage = map => ({getItem:key=>map.get(key)??null,setItem:(key,value)=>map.set(key,String(value)),removeItem:key=>map.delete(key)});
  const sessionStorage = window.sessionStorage = browserStorage(storage);
  const localStorage = window.localStorage = browserStorage(local);
  window.ATLAS_DISCOVERY = {notify: text => messages.push(text)};
  const fetch = (path,options) => new Promise((resolve,reject) => requests.push({path,options,resolve,reject}));
  // A long-lived Star authorization timer must not keep the test process alive.
  vm.runInNewContext(source,{window,document,fetch,setTimeout:(fn,ms)=>setTimeout(fn,ms).unref(),clearTimeout,
    AbortController,Event,sessionStorage,localStorage,location,history,URLSearchParams,...clock});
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
  c.element('account-contact').value=' ' + email + ' ';
  c.element('account-pass').value=randomUUID();
  c.submit();
  assert.deepEqual(JSON.parse(c.requests[0].options.body), {contact:email,password:c.element('account-pass').value});
  await c.reply('login',member);
  await c.reply('session',member);
  assert.equal(c.element('register-entry').hidden,true);
  assert.equal(c.element('account-label').textContent,member.user);
  assert.equal(c.element('account-contact').value,'');
  assert.equal(c.account.accountKey,member.accountKey);
});

test('registration accepts eight characters and rejects seven before sending a request',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('account-entry');
  c.click('account-switch');
  c.element('account-name').value=member.user;
  c.element('account-contact').value='+86 139 0000 0000';
  c.element('account-pass').value=c.element('account-confirm').value=randomUUID().slice(0,7);
  c.submit();
  assert.equal(c.requests.length,0);
  assert.match(c.element('account-error').textContent,/8 至 128.*调整长度/);
  c.element('account-pass').value=c.element('account-confirm').value=randomUUID().slice(0,8);
  c.submit();
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{username:member.user,contact:'+86 139 0000 0000',password:c.element('account-pass').value});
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
  c.element('account-contact').value=email;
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

test('a previous session opens the one-time update and can be dismissed or switched to normal sign-in',async()=>{
  const c=client(), old={...guest,needsContact:true};
  await c.reply('session',old);
  assert.equal(c.account.dialogMode,'migrate');
  assert.match(c.element('account-note').textContent,/核对.*下次.*原密码.*Star/);
  assert.equal(c.element('account-name-label').textContent,'原用户名');
  assert.equal(c.element('account-pass-label').textContent,'原密码');
  assert.equal(c.element('account-name').autocomplete,'username');
  assert.equal(c.element('account-contact').autocomplete,'off');
  assert.equal(c.element('account-confirm-row').hidden,true);
  assert.equal(c.element('account-guest').hidden,false);
  c.click('account-switch');
  assert.equal(c.account.dialogMode,'login');
  assert.equal(c.element('account-name-row').hidden,true);
  assert.equal(c.element('account-contact').autocomplete,'username');
  assert.match(c.element('account-note').textContent,/90 天/);
  c.click('account-guest');
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',old);
  assert.equal(c.account.dialogMode,null);
  c.click('account-entry');
  assert.equal(c.account.dialogMode,'login');
});

test('an old username cannot sign in and is carried over only on explicit migration',async()=>{
  const storage=new Map(), c=client({storage});
  await c.reply('session',guest);
  const input=c.element('account-contact');
  input.value=member.user;
  c.element('account-pass').value=randomUUID();
  c.submit();
  assert.equal(c.requests.length,0);
  assert.match(c.element('account-error').textContent,/请用手机号或邮箱登录.*以前用用户名登录/);
  c.click('account-migrate');
  assert.equal(c.element('account-name').value,member.user);
  assert.equal(input.value,'');
  const password=randomUUID();
  c.element('account-pass').value=password;
  c.submit();
  assert.match(c.element('account-error').textContent,/请填写手机号或邮箱/);
  assert.equal(c.requests.length,0);
  input.value=email;
  c.submit();
  c.submit();
  assert.equal(c.requests.length,1);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{username:member.user,password,contact:email});
  await c.reply('migrate',member);
  assert.equal(c.account.user,null);
  await c.reply('session',member);
  assert.equal(c.account.user,member.user);
  assert.equal(c.element('account-name').value,'');
  assert.equal(input.value,'');
  assert.equal(c.element('account-pass').value,'');
  assert.equal([...storage.values()].some(value=>value.includes(email)),false);
  assert.equal(c.requests.length,0);
});

test('a migration interrupted by the network keeps the form and checks the session without replay', async()=>{
  const c=client();
  await c.reply('session',{...guest,needsContact:true});
  c.element('account-name').value=member.user;
  c.element('account-contact').value='0086 139-0000-0000';
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('migrate',null);
  assert.match(c.element('account-error').textContent,/无法确认.*网络.*刷新/);
  await c.reply('session',guest);
  assert.equal(c.account.dialogMode,'migrate');
  assert.equal(c.element('account-contact').value,'0086 139-0000-0000');
  assert.equal(c.requests.length,0);
});

test('invalid email and phone forms stop before the request and explain the field to fix',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.element('account-pass').value=randomUUID();
  for (const contact of ['user@site','a..b@example.com','user@site.1','a@-host.com','a@b@c.co','+86 12000000000','+01234567890','123','+1123456789012345']) {
    c.element('account-contact').value=contact;
    c.submit();
    assert.equal(c.requests.length,0);
    assert.match(c.element('account-error').textContent,contact.includes('@') ? /邮箱格式不正确.*name@example.com/ : /11 位大陆手机号.*区号/);
  }
});

test('phone-shaped nicknames cannot expose a number on signup but remain valid as original usernames',async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('account-switch');
  assert.equal(c.element('account-name').autocomplete,'nickname');
  assert.equal(c.element('account-contact').autocomplete,'username');
  c.element('account-contact').value=email;
  c.element('account-pass').value=c.element('account-confirm').value=randomUUID();
  for (const number of ['13900000000','139-0000-0000','0012025550100']) {
    c.element('account-name').value=number;
    c.submit();
    assert.equal(c.requests.length,0);
    assert.match(c.element('account-error').textContent,/请勿用手机号做昵称.*换一个昵称/);
  }
  c.click('account-switch');
  c.click('account-migrate');
  c.element('account-name').value='13900000000';
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('migrate',member);
  await c.reply('session',member);
  assert.equal(c.account.user,member.user);
});

test('a namesake in a different session cannot receive a pending Star', async()=>{
  const c=client();
  await c.reply('session',guest);
  c.click('account-guest');
  c.account.promptStar(c.element('star'),'dog','Dog',assert.fail);
  c.element('account-contact').value=email;
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('login',member);
  await c.reply('session',{...member,accountKey:'different',context:'other',favorites:[]});
  assert.equal(c.account.accountKey,'different');
  assert.match(c.element('account-error').textContent,/登录状态已变化.*确认当前账号/);
  assert.equal(c.requests.length,0);
  assert.equal(c.account.favorites.length,0);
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
  const linked=syncingAccount;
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
  assert.match(c.element('github-note').textContent,/登录不会开启 Star 同步/);
  c.click('account-github');
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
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
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{password:c.element('account-pass').value});
  await c.reply('github/start',{error:{message:'本站密码不正确。',field:'password',action:'请核对后重试。'}},400);
  assert.equal(c.element('account-error').textContent,'本站密码不正确。请核对后重试。');
});

function assertSyncNotice(c,english){
  const note=c.element('github-note');
  assert.ok(!note.hidden);
  assert.match(note.textContent,/public_repo/);
  const terms=english?[/sync/i,/GitHub/,/90 days/,/read and write/i]:[/Star/,/同步到 GitHub 原仓库/,/90 天/,/公开仓库.*代码.*读写|读写.*公开仓库.*代码/];
  for(const term of terms)assert.match(note.textContent,term);
}

function assertGithubInvite(c,english=false){
  assert.equal(c.element('account-dialog').open,true);
  assert.equal(c.element('account-title').textContent,english?'Link your GitHub account':'关联 GitHub 账号');
  assert.equal(c.element('account-form').hidden,true);
  assert.equal(c.element('account-submit').hidden,true);
  for(const id of ['github-options','account-github','github-note','account-switch'])assert.ok(!c.element(id).hidden,id);
  assert.equal(c.element('github-label').textContent,english?'Sign in with GitHub':'使用 GitHub 登录');
  assert.equal(c.element('account-switch').textContent,english?'Not now':'暂时不用');
  assertSyncNotice(c,english);
  assert.equal(c.requests.length,0);
}

test('GitHub invitation is optional, localized and remembered per account across sessions, even for namesakes',async()=>{
  for(const english of [false,true]){
    const local=new Map(), c=client({local,english});
    await c.reply('session',unlinkedAccount);
    assertGithubInvite(c,english);
    c.click(english?'account-close':'account-switch');
    assert.equal(c.element('account-dialog').open,false);
    assert.equal(c.account.user,member.user);
    assert.equal(c.requests.length,0);
    c.window.dispatchEvent(new Event('online'));
    await c.reply('session',unlinkedAccount);
    assert.equal(c.element('account-dialog').open,false);
    const next=client({local,english:!english});
    await next.reply('session',{...unlinkedAccount,context:'new-session'});
    assert.ok(!next.element('account-dialog').open);
    const namesake=client({local,english});
    await namesake.reply('session',{...unlinkedAccount,accountKey:'other-account',context:'other-session'});
    assertGithubInvite(namesake,english);
    assert.doesNotMatch(JSON.stringify([...local]),/TestUser|test-only-context|other-session/);
  }
});

test('invitation requires the local password and recovers before requesting combined authorization',async()=>{
  const c=client();
  await c.reply('session',unlinkedAccount);
  assertGithubInvite(c);
  c.click('account-github');
  assert.equal(c.element('account-title').textContent,'关联 GitHub');
  assert.equal(c.element('account-form').hidden,false);
  assert.equal(c.element('account-submit').hidden,false);
  assert.equal(c.element('github-options').hidden,true);
  assert.match(c.element('account-note').textContent,/同步/);
  c.submit();
  assert.match(c.element('account-error').textContent,/填写密码/);
  assert.equal(c.requests.length,0);
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('github/start',{error:{code:'wrong_password',field:'password',message:'本站密码不正确。',action:'请核对后重试。'}},400);
  assert.match(c.element('account-error').textContent,/本站密码不正确.*核对后重试/);
  assert.equal(c.account.accountKey,member.accountKey);
  const password=randomUUID();
  c.element('account-pass').value=password;
  c.submit();
  c.submit();
  assert.equal(c.requests.length,1);
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{password,withStarSync:true});
  const url='https://github.com/login/oauth/authorize?state=sample';
  await c.reply('github/start',{url});
  assert.equal(c.window.location.next,url);
  assert.equal(c.requests.length,0);
});

test('GitHub login and manual linking disclose Star sync before requesting it in one authorization',async()=>{
  for(const english of [false,true])for(const signed of [false,true]){
    const c=client({english});
    await c.reply('session',signed?unlinkedAccount:{...guest,githubEnabled:true,githubSyncAvailable:true});
    if(signed){
      c.click('account-switch');
      c.click('account-entry');
      assert.equal(c.element('account-title').textContent,member.user);
    }else assert.equal(c.account.dialogMode,'login');
    assertSyncNotice(c,english);
    assert.equal(c.requests.length,0);
    c.click('account-github');
    const password=randomUUID();
    if(signed){
      assert.equal(c.element('account-title').textContent,english?'Link GitHub':'关联 GitHub');
      assert.equal(c.element('github-options').hidden,true);
      assert.match(c.element('account-note').textContent,english?/sync/i:/同步/);
      assert.equal(c.requests.length,0);
      c.element('account-pass').value=password;
      c.submit();
    }
    assert.equal(c.requests.length,1);
    assert.deepEqual(JSON.parse(c.requests[0].options.body),signed?{password,withStarSync:true}:{withStarSync:true});
    await c.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
    assert.equal(c.requests.length,0);
  }
});

test('missing or disabled sync configuration keeps login and linking available without invitations or extra scope',async()=>{
  for(const config of [{},{githubSyncAvailable:false},{githubSyncAvailable:'true'}])for(const signed of [false,true]){
    const c=client();
    await c.reply('session',{...(signed?member:guest),githubEnabled:true,...config});
    if(signed){
      assert.ok(!c.element('account-dialog').open);
      c.click('account-entry');
    }
    assert.ok(!c.element('account-github').hidden);
    assert.doesNotMatch(c.element('github-note').textContent,/public_repo/);
    c.click('account-github');
    const password=randomUUID();
    if(signed){
      c.element('account-pass').value=password;
      c.submit();
    }
    assert.deepEqual(JSON.parse(c.requests[0].options.body),signed?{password}:{});
    await c.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
  }
});

test('password login invites after confirmation, legacy users who declined GitHub skip a second invitation',async()=>{
  for(const action of ['login','migrate']){
    const c=client();
    await c.reply('session',{...guest,githubEnabled:true,githubSyncAvailable:true,needsContact:action==='migrate'});
    if(action==='migrate'){
      c.click('account-close');
      assert.equal(c.account.dialogMode,'migrate');
      c.element('account-name').value=member.user;
    }
    c.element('account-contact').value=email;
    c.element('account-pass').value=randomUUID();
    c.submit();
    assert.ok(!Object.hasOwn(JSON.parse(c.requests[0].options.body),'withStarSync'));
    await c.reply(action,unlinkedAccount);
    assert.equal(c.account.user,null);
    assert.notEqual(c.element('account-title').textContent,'关联 GitHub 账号');
    await c.reply('session',unlinkedAccount);
    if(action==='migrate')assert.equal(c.element('account-dialog').open,false);
    else assertGithubInvite(c);
    assert.equal(c.element('account-pass').value,'');
    assert.equal(c.element('account-contact').value,'');
  }
});

test('registration, pending site Star and unlink complete without an immediate invitation',async()=>{
  for(const action of ['register','login','github/unlink']){
    const local=new Map(), c=client({local});
    if(action==='github/unlink'){
      await c.reply('session',{...linkedAccount,githubSyncAvailable:true});
      c.click('account-entry');
      c.click('github-unlink');
    }else{
      await c.reply('session',{...guest,githubEnabled:true,githubSyncAvailable:true});
      if(action==='register')c.click('account-switch');
      else{
        c.click('account-guest');
        c.account.promptStar(c.element('star'),'dog','Dog',assert.fail);
      }
      c.element('account-name').value=member.user;
      c.element('account-contact').value=email;
    }
    c.element('account-pass').value=c.element('account-confirm').value=randomUUID();
    c.submit();
    await c.reply(action,unlinkedAccount);
    await c.reply('session',unlinkedAccount);
    assert.equal(c.account.accountKey,member.accountKey);
    assert.equal(c.element('account-dialog').open,false);
    if(action==='login'){
      assert.deepEqual(JSON.parse(c.requests[0].options.body),{project:'dog',saved:true});
      await c.reply('favorite',{...unlinkedAccount,favorites:['cat','dog']});
      assert.ok(c.account.favorites.includes('dog'));
      assert.equal(c.element('account-dialog').open,false);
    }
    assert.equal(c.requests.length,0);
    c.window.dispatchEvent(new Event('online'));
    await c.reply('session',unlinkedAccount);
    assert.equal(c.element('account-dialog').open,false);
    if(action==='github/unlink'){
      const next=client({local});
      await next.reply('session',unlinkedAccount);
      assert.ok(!next.element('account-dialog').open);
    }
  }
});

test('invitation skips management, active tasks and existing links, and preserves guest sign-in',async()=>{
  const local=new Map();
  for(const options of [{pathname:'/manage'},{blocked:true},{occupied:'#sidebar:not([hidden])'},
    {occupied:'input:focus'},{occupied:'textarea:focus'},{hidden:true}]){
    const c=client({...options,local});
    c.document.hidden=!!options.hidden;
    await c.reply('session',unlinkedAccount);
    assert.ok(!c.element('account-dialog').open,JSON.stringify(options));
  }
  const eligible=client({local});
  await eligible.reply('session',unlinkedAccount);
  assertGithubInvite(eligible);
  for(const session of [member,{...unlinkedAccount,githubEnabled:false},linkedAccount,syncingAccount]){
    const c=client();
    await c.reply('session',{...session,githubSyncAvailable:true});
    assert.ok(!c.element('account-dialog').open);
  }
  const visitor=client();
  await visitor.reply('session',{...guest,githubEnabled:true,githubSyncAvailable:true});
  assert.equal(visitor.account.dialogMode,'login');
  assert.equal(visitor.element('account-form').hidden,false);
});

test('unavailable browser storage does not block the invitation, dismissal or later manual linking',async()=>{
  const denied=()=>{throw new Error('Storage blocked');};
  const unavailable={get:denied,set:denied};
  for(const options of [{local:unavailable},{local:{get:()=>null,set:denied}},{local:unavailable,storage:unavailable}]){
    const storage=options.storage||new Map();
    const c=client({...options,storage});
    await c.reply('session',unlinkedAccount);
    assertGithubInvite(c);
    c.click('account-switch');
    c.window.dispatchEvent(new Event('online'));
    await c.reply('session',unlinkedAccount);
    assert.equal(c.element('account-dialog').open,false);
    if(storage!==unavailable){
      const reloaded=client({...options,storage});
      await reloaded.reply('session',unlinkedAccount);
      assert.ok(!reloaded.element('account-dialog').open);
    }
    c.click('account-entry');
    assert.equal(c.element('account-submit').hidden,false);
    c.click('account-github');
    assert.equal(c.element('account-title').textContent,'关联 GitHub');
    assert.equal(c.requests.length,0);
  }
});

test('recovery offers linking only for a confirmed account and hides a stale invitation once linked elsewhere',async()=>{
  const c=client();
  await c.reply('session',null);
  assert.ok(!c.element('account-dialog').open);
  c.window.dispatchEvent(new Event('online'));
  await c.reply('session',unlinkedAccount);
  assertGithubInvite(c);
  c.document.dispatchEvent(new Event('visibilitychange'));
  await c.reply('session',{...linkedAccount,githubSyncAvailable:true});
  assert.ok(!c.element('account-dialog').open);
  assert.equal(c.account.github.login,'tester');
  assert.equal(c.account.github.connected,false);
  assert.equal(c.requests.length,0);
});

test('expired grants keep site Star usable and GitHub-only users have no password or unlink operation',async()=>{
  const c=client();
  const ghOnly={...member,user:'@43',githubEnabled:true,github:{only:true,login:'tester',syncAvailable:true,connected:false,synced:[]}};
  await c.reply('session',ghOnly);
  c.click('account-entry');
  assert.equal(c.element('account-title').textContent,'@tester');
  assert.equal(c.element('account-switch').hidden,true);
  assert.equal(c.element('github-unlink').hidden,true);
  assert.equal(c.element('github-label').textContent,'开启 GitHub Star 同步');
  const save=c.account.save('dog',true);
  await c.reply('favorite',{...ghOnly,favorites:['cat','dog']});
  await save;
});

function syncFixture(seconds, english=false){
  let now=Date.UTC(2026,11,17,6,45);
  const syncUntil=now/1000+seconds;
  const timers=new Map();
  const c=client({english,clock:{
    Date:class extends Date {static now(){return now;}},
    setTimeout(fn,ms){timers.set(fn,now+ms);return fn;},
    clearTimeout(fn){timers.delete(fn);}
  }});
  const session={...syncingAccount,github:{...syncingAccount.github,syncUntil}};
  return {c,session,advance(ms,paused=false){
    now+=ms;
    if(!paused)for(const [fn,time] of [...timers])if(time<=now){timers.delete(fn);fn();}
  }};
}

test('the open profile displays the local deadline and switches off at 90 days or an earlier session end',async()=>{
  for(const [seconds,english] of [[90*86400,false],[90,true]]){
    const {c,session,advance}=syncFixture(seconds,english);
    await c.reply('session',session);
    c.click('account-entry');
    const date=new Intl.DateTimeFormat(english?'en-US':'zh-CN',{dateStyle:'medium',timeStyle:'short'});
    assert.ok(c.element('github-note').textContent.includes(date.format(session.github.syncUntil*1000)));
    assert.match(c.element('github-note').textContent,english?/local time.*this session only/:/本地时间.*仅影响本次登录/);
    let changed=0;
    c.window.addEventListener('atlas:account',()=>changed++);
    // A 90-day deadline needs several timers within the browser's signed 32-bit limit.
    let remaining=seconds*1000-1;
    while(remaining>2147483647){
      advance(2147483647);
      remaining-=2147483647;
      assert.equal(c.account.github.connected,true);
      assert.equal(changed,0);
      assert.equal(c.requests.length,0);
    }
    advance(remaining);
    assert.equal(c.account.github.connected,true);
    assert.equal(c.requests.length,0);
    advance(1);
    assert.equal(changed,1);
    assert.equal(c.account.github.connected,false);
    assert.equal(c.element('github-disconnect').hidden,true);
    assert.equal(c.element('account-github').hidden,false);
    await c.reply('session',null);
    assert.equal(c.account.github.connected,false);
    assert.equal(c.requests.length,0);
  }
});

test('a suspended tab never sends a Star to GitHub after expiry, even before its timer runs',async()=>{
  const {c,session,advance}=syncFixture(120);
  await c.reply('session',session);
  advance(121000,true);
  c.click('account-entry');
  assert.equal(c.element('github-disconnect').hidden,true);
  const save=c.account.save('dog',true);
  await c.reply('favorite',{...linkedAccount,favorites:['cat','dog']});
  await save;
  advance(1);
  assert.equal(c.requests.length,0);
});

test('an open profile updates on wake before a slow or failed session check',async()=>{
  const {c,session,advance}=syncFixture(120);
  await c.reply('session',session);
  c.click('account-entry');
  advance(121000,true);
  c.document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(c.element('github-disconnect').hidden,true);
  assert.match(c.element('github-note').textContent,/Star 同步未开启/);
  await c.reply('session',null);
  advance(1);
  assert.equal(c.requests.length,0);
});

test('turning off sync clears the expiry timer and never restarts authorization',async()=>{
  const {c,session,advance}=syncFixture(120);
  await c.reply('session',session);
  c.click('account-entry');
  c.click('github-disconnect');
  await c.reply('github/disconnect',linkedAccount);
  advance(121000);
  assert.equal(c.account.github.connected,false);
  assert.equal(c.requests.length,0);
});

test('GitHub callback verifies the session for login or opt-in, without replaying any Stars',async()=>{
  for(const session of [linkedAccount,syncingAccount]){
    const storage=new Map([['atlas-github-return','#saved']]);
    const c=client({...callback,storage});
    assert.equal(c.window.location.cleaned,callback.pathname);
    await c.reply('github/finish',session);
    await c.reply('session',session);
    assert.equal(c.window.location.next,'/#saved');
    assert.equal(storage.has('atlas-github-return'),false);
    assert.equal(c.requests.length,0);
  }
  const changed=client(callback);
  await changed.reply('github/finish',linkedAccount);
  await changed.reply('session',{...linkedAccount,context:'another-session'});
  assert.equal(changed.window.location.next,undefined);
  assert.match(changed.element('github-result').textContent,/登录状态未保留/);
});

test('a guest Star followed by GitHub login requests login only and explains how to finish the Star',async()=>{
  const c=client();
  await c.reply('session',{...guest,githubEnabled:true});
  c.click('account-close');
  c.account.promptStar(c.element('star'),'dog','Dog',()=>assert.fail('unexpected guest save'));
  assert.match(c.element('github-note').textContent,/GitHub 登录后，请再点一次 Star/);
  c.click('account-github');
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
  await c.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
  assert.equal(c.requests.length,0);
});

test('a linked account requests public_repo only when explicitly enabled and only once',async()=>{
  const c=client();
  await c.reply('session',linkedAccount);
  c.click('account-entry');
  assert.equal(c.element('account-github').hidden,false);
  assert.equal(c.element('github-disconnect').hidden,true);
  assert.equal(c.element('github-unlink').hidden,false);
  assert.match(c.element('github-note').textContent,/@tester.*未开启.*public_repo.*公开仓库代码的读写权限/);
  assert.match(c.element('github-note').textContent,/最长 90 天.*点 Star.*按需自动续期.*退出或关闭同步即停止/);
  assert.equal(c.requests.length,0);
  c.click('account-github');
  c.click('account-github');
  assert.equal(c.requests.length,1);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{sync:true});
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
  const url='https://github.com/login/oauth/authorize?scope=public_repo';
  await c.reply('github/start',{url});
  assert.equal(c.window.location.next,url);
  assert.equal(c.account.github.connected,false);
  assert.equal(c.requests.length,0);
});

test('missing sync configuration keeps site Stars and unlink available without offering OAuth',async()=>{
  const c=client();
  const unavailable={...linkedAccount,github:{...linkedAccount.github,syncAvailable:false}};
  await c.reply('session',unavailable);
  c.click('account-entry');
  assert.match(c.element('github-note').textContent,/暂未配置.*只保存在本站/);
  assert.equal(c.element('account-github').hidden,true);
  assert.equal(c.element('github-disconnect').hidden,true);
  assert.equal(c.element('github-unlink').hidden,false);
  c.click('account-github');
  assert.equal(c.requests.length,0);
  const save=c.account.save('dog',true);
  await c.reply('favorite',{...unavailable,favorites:['cat','dog']});
  await save;
});

test('turning off sync preserves login, link and Stars, and a subsequent Star stays on GitSteam',async()=>{
  const c=client({english:true});
  await c.reply('session',syncingAccount);
  c.click('account-entry');
  assert.equal(c.element('github-disconnect').hidden,false);
  assert.match(c.element('github-note').textContent,/this session only.*revoke.*GitHub/);
  c.click('github-disconnect');
  c.click('github-disconnect');
  assert.equal(c.requests.length,1);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
  await c.reply('github/disconnect',linkedAccount);
  assert.equal(c.element('github-disconnect').hidden,true);
  assert.equal(c.element('account-github').hidden,false);
  assert.match(c.element('github-note').textContent,/Linked to @tester.*off.*public_repo.*read and write access to code in public repositories/);
  assert.match(c.element('github-note').textContent,/up to 90 days.*syncs new Stars.*renews access as needed.*Signing out or turning off sync/);
  assert.equal(c.account.user,member.user);
  assert.deepEqual(c.account.favorites,['cat']);
  assert.equal(c.requests.length,0);
  const save=c.account.save('dog',true);
  await c.reply('favorite',{...linkedAccount,favorites:['cat','dog']});
  await save;
});

test('a lost disconnect response only rechecks the current session, including an open profile',async()=>{
  const c=client();
  await c.reply('session',syncingAccount);
  c.click('account-entry');
  c.click('github-disconnect');
  await c.reply('github/disconnect',null);
  assert.match(c.element('account-error').textContent,/无法确认.*检查网络/);
  await c.reply('session',linkedAccount);
  assert.equal(c.element('github-disconnect').hidden,true);
  assert.equal(c.element('account-github').hidden,false);
  assert.equal(c.requests.length,0);
});

test('failed GitHub sync grants explain the cause and recovery without redirecting or replaying',async()=>{
  for(const [code,copy] of [
    ['github_sync_scope',/public_repo.*off.*try again/],
    ['github_sync_mismatch',/off.*Switch to the GitHub account linked.*try again/],
    ['github_sync_unavailable',/isn’t available.*GitSteam Stars.*directly on GitHub/]
  ]){
    const c=client({...callback,english:true});
    await c.reply('github/finish',{error:{code,message:'服务器消息'}},403);
    assert.match(c.element('github-result').textContent,copy);
    assert.equal(c.window.location.next,undefined);
    assert.equal(c.requests.length,0);
  }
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

test('login, migration or registration adds just the requested site Star once, after session verification',async()=>{
  for(const [action,project] of [['login','dog'],['register','dog'],['migrate','dog'],['login','cat']]){
    const c=client();
    await c.reply('session',guest);
    c.click('account-guest');
    c.account.promptStar(c.element('star'),project,project,assert.fail);
    if(action==='register')c.click('account-switch');
    if(action==='migrate')c.click('account-migrate');
    c.element('account-contact').value=email;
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
  c.element('account-contact').value=email;
  await c.reply('session',null);
  assert.match(c.element('account-note').textContent,/Star 未更改.*检查网络/);
  assert.equal(c.element('account-guest').textContent,'重新检查登录状态');
  c.click('account-guest');
  c.click('account-guest');
  await c.reply('session',guest);
  assert.equal(c.element('account-contact').value,email);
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
  c.element('account-contact').value=email;
  c.element('account-pass').value=randomUUID();
  c.submit();
  await c.reply('login',{error:{message:'手机号、邮箱或密码不正确。',action:'请核对登录信息后再试。'}},401);
  delayed.resolve({ok:true,json:async()=>member});
  await c.reply('session',guest);
  assert.equal(c.account.user,null);
  assert.equal(c.element('account-contact').value,email);
  assert.match(c.element('account-error').textContent,/手机号、邮箱或密码不正确.*请核对登录信息/);
});

test('a confirmed callback asks for GitSteam only after a real grant, with no automatic Star',async()=>{
  for (const english of [false,true]) for (const session of [syncingAccount, linkedAccount]) {
    const storage=new Map(), start=client({storage,english});
    await start.reply('session',{...guest,githubEnabled:true,githubSyncAvailable:true});
    start.click('account-github');
    await start.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
    const oauth=client({...callback,storage,english});
    await oauth.reply('github/finish',session);
    await oauth.reply('session',session);
    assert.equal(oauth.window.location.next,english?'/?lang=en#saved':'/?lang=zh#saved');
    const c=client({storage,english});
    await c.reply('session',session);
    if(session.github.connected){
      assert.deepEqual(JSON.parse(c.requests[0].options.body),{afterSync:true});
      assert.ok(!c.element('account-dialog').open);
      await c.reply('star-invite',{...session,starInvite:true,starInviteDone:true});
    }
    assert.equal(c.element('account-dialog').open,true);
    assert.equal(c.element('account-form').hidden,true);
    assert.equal(c.requests.length,0);
    if (session.github.connected) {
      assert.match(c.element('account-title').textContent,english?/star GitSteam/:/愿意给 GitSteam 点个 Star/);
      assert.equal(c.element('account-note').textContent,english?'Your support keeps us going.':'您的支持是我们最大的动力');
      assert.equal(c.element('account-close').hidden,true);
      assert.equal(c.document.activeElement,c.element('account-title'));
      assert.equal(c.element('account-switch').textContent,english?'Not now':'暂时不用');
      assert.match(c.element('account-submit').textContent,/GitHub/);
      assert.equal(c.element('star-benefit').hidden,true);
      assert.equal(c.element('star-terms').hidden,true);
      c.submit();
      assert.equal(c.requests.length,1);
      assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
      await c.reply('github/support',{...session,sync:'synced'});
      assert.equal(c.element('account-dialog').open,false);
      assert.match(c.messages.at(-1),english?/GitSteam is starred on GitHub/:/GitHub.*GitSteam.*感谢支持/);
    } else {
      assert.match(c.element('account-note').textContent,english?/My Stars.*saved on GitSteam/:/我的 Star.*以前在 GitSteam/);
      assert.match(c.element('star-benefit').textContent,english?/GitHub Stars/:/GitHub 收藏/);
      assert.match(c.element('account-title').textContent,english?/Turn on/:/开启 GitHub/);
      assert.match(c.element('star-terms').textContent,/public_repo/);
      c.submit();
      assert.deepEqual(JSON.parse(c.requests[0].options.body),{sync:true});
      await c.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
    }
    const reload=client({storage,english});
    await reload.reply('session',session);
    assert.ok(!reload.element('account-dialog').open);
  }
});


const gitsteamId='gh-repo-1498647252';
async function returning(session,extra={}) {
  const c=client(extra);
  c.window.ATLAS_PROJECTS=[{id:gitsteamId}];
  await c.reply('session',session);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],session.context);
  await c.reply('star-invite',{...session,starInvite:true,starInviteDone:true});
  return c;
}
const directAccount={...syncingAccount,github:{...syncingAccount.github,only:true}};
async function usageClient(session=directAccount,invite={usageInvite:true}) {
  const timers=[];
  const c=client({clock:{setTimeout(fn,ms){if(ms===700) timers.push(fn);}}});
  c.window.ATLAS_PROJECTS=[{id:gitsteamId}];
  await c.reply('session',session);
  await c.reply('star-invite',{...session,starInviteDone:true,...invite});
  c.tick=()=>{while(timers.length) timers.shift()();};
  return c;
}
test('decline, then Star another project: one separate prompt and only an explicit yes sends support',async()=>{
  const c=await usageClient(directAccount,{starInvite:true});
  c.click('account-switch');
  assert.equal(c.requests.length,0);
  const update=c.account.save('dog',true);
  c.tick();
  assert.equal(c.requests.length,1);
  const saved={...directAccount,favorites:['cat','dog']};
  await c.reply('github/star',{...saved,sync:'synced'});
  await update;
  c.account.afterProjectAction();
  c.tick();
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
  await c.reply('star-usage',{...saved,starInvite:true});
  assert.equal(c.element('account-title').textContent,'GitSteam 帮上忙了吗？');
  assert.match(c.element('account-note').textContent,/好项目.*GitHub.*Star/);
  assert.equal(c.requests.length,0);
  c.submit();
  c.submit();
  await c.reply('github/support',{...saved,sync:'synced'});
  c.account.afterProjectAction();
  c.tick();
  assert.deepEqual(c.account.favorites,['cat','dog']);
  assert.equal(c.requests.length,0);
});
test('usage waits for the download panel and background tab, then declining does nothing else',async()=>{
  const c=await usageClient();
  let blocked=true;
  c.document.querySelector=()=>blocked?{}:null;
  c.account.afterProjectAction();
  c.tick();
  assert.equal(c.requests.length,0);
  blocked=false;
  c.document.dispatchEvent(new Event('close'));
  c.tick();
  c.document.hidden=true;
  await c.reply('star-usage',{...directAccount,starInvite:true});
  assert.ok(!c.element('account-dialog').open);
  c.document.hidden=false;
  c.document.dispatchEvent(new Event('visibilitychange'));
  await c.reply('session',directAccount);
  c.tick();
  assert.ok(c.element('account-dialog').open);
  c.click('account-switch');
  c.account.afterProjectAction();
  c.tick();
  assert.equal(c.element('account-dialog').open,false);
  assert.equal(c.requests.length,0);
});
test('usage ignores retries, removals, GitSteam itself, prior consent and ineligible sessions',async()=>{
  for (const [project,save] of [['cat',true],['cat',false],[gitsteamId,true]]) {
    const c=await usageClient();
    const done=c.account.save(project,save);
    await c.reply(save?'github/star':'favorite',{...directAccount,favorites:save?[project]:[]});
    await done;
    c.tick();
    assert.equal(c.requests.length,0);
  }
  for (const session of [linkedAccount,{...directAccount,showManagement:true},
      {...directAccount,github:{...directAccount.github,legacy:true}},{...directAccount,favorites:[gitsteamId]}]) {
    const c=await usageClient(session);
    c.account.afterProjectAction();
    c.tick();
    assert.equal(c.requests.length,0);
  }
  const first=await usageClient(directAccount,{starInvite:true});
  first.submit();
  await first.reply('github/support',{...directAccount,sync:'blocked'});
  first.account.afterProjectAction();
  first.tick();
  assert.equal(first.requests.length,0);
});
test('no-sync approval opens GitHub without a Star write, even when intent delivery fails',async()=>{
  const session={...linkedAccount,github:{...linkedAccount.github,only:true}};
  for (const initial of [true,false]){
    const c=await usageClient(session,initial?{starInvite:true}:{usageInvite:true});
    const opened=[];
    c.window.open=url=>opened.push(url);
    if (!initial) {
      c.account.afterProjectAction();
      c.tick();
      await c.reply('star-usage',{...session,starInvite:true});
    }
    c.submit();
    assert.deepEqual(opened,['https://github.com/jordanxjason08-ironman/GitSteam']);
    if (initial) {
      assert.equal(c.requests[0].options.keepalive,true);
      await c.reply('star-intent',null);
    }
    c.account.afterProjectAction();
    c.tick();
    assert.equal(c.requests.length,0);
    assert.deepEqual(c.account.favorites,['cat']);
  }
});
test('an obsolete or failed usage response never prompts the wrong account or submits a Star',async()=>{
  for (const result of [null,{...directAccount,starInvite:false},{...directAccount,context:'old',starInvite:true}]) {
    const c=await usageClient();
    c.account.afterProjectAction();
    c.tick();
    await c.reply('star-usage',result);
    assert.ok(!c.element('account-dialog').open);
    assert.equal(c.requests.length,0);
  }
});
test('an open GitSteam reminder follows the catalog total without submitting or re-claiming',async()=>{
  const session={...linkedAccount,github:{...linkedAccount.github,only:true},favorites:[gitsteamId]};
  const c=client();
  c.window.ATLAS_PROJECTS=[{id:gitsteamId}];
  const repo={fullName:'jordanxjason08-ironman/GitSteam',stars:234};
  c.window.ATLAS_REPOSITORY_SNAPSHOT={repositories:{[gitsteamId]:repo,cat:{stars:10000}}};
  await c.reply('session',session);
  await c.reply('star-invite',{...session,starInvite:true,starInviteDone:true,githubReminder:true});
  const count=()=>['support-before','support-count','support-after'].map(id=>c.element(id).textContent).join('');
  assert.equal(count(),'GitHub 上已有 234 个 Star');
  for(const n of [250,250,249,0,1001]){
    repo.stars=n;
    c.window.dispatchEvent(new Event('atlas:catalog-updated'));
    assert.equal(c.element('support-stars').hidden,false);
    assert.equal(count(),'GitHub 上已有 '+n.toLocaleString('zh-CN')+' 个 Star');
    assert.equal(c.document.activeElement,c.element('account-title'));
  }
  assert.equal(c.element('account-submit').textContent,'去 GitHub 点 Star');
  const opened=[];
  c.window.open=url=>opened.push(url);
  c.click('account-switch');
  c.window.dispatchEvent(new Event('atlas:catalog-updated'));
  assert.deepEqual(opened,[]);
  assert.equal(c.element('account-dialog').open,false);
  assert.equal(c.requests.length,0);
  c.click('account-entry');
  assert.equal(c.element('support-stars').hidden,true);
});

test('a delayed count appears only for a verified GitSteam repository and a nonnegative integer',async()=>{
  const c=await returning(syncingAccount,{english:true});
  const line=c.element('support-stars');
  assert.equal(line.hidden,true);
  const update=(stars,fullName='jordanxjason08-ironman/GitSteam')=>{
    c.window.ATLAS_REPOSITORY_SNAPSHOT={repositories:{[gitsteamId]:{fullName,stars}}};
    c.window.dispatchEvent(new Event('atlas:catalog-updated'));
  };
  for(const bad of [null,NaN,Infinity,-1,2.5,'250']) {
    update(bad);
    assert.equal(line.hidden,true);
  }
  update(1);
  assert.equal(line.hidden,false);
  assert.equal(c.element('support-after').textContent,' star on GitHub');
  update(250);
  assert.equal(c.element('support-after').textContent,' stars on GitHub');
  assert.equal(c.element('account-submit').textContent,'Yes, star on GitHub');
  update(999,'another/owner');
  assert.equal(line.hidden,true);
  c.window.ATLAS_PROJECTS=[];
  update(250);
  assert.equal(line.hidden,true);
  assert.equal(c.requests.length,0);
});

test('without sync a first invitation opens GitHub and never creates a local favorite',async()=>{
  for(const session of [member,linkedAccount]){
    const c=await returning(session);
    const opened=[];
    c.window.open=url=>opened.push(url);
    assert.equal(c.element('account-note').textContent,'您的支持是我们最大的动力');
    assert.equal(c.element('account-submit').textContent,'去 GitHub 点 Star');
    assert.equal(c.requests.length,0);
    c.submit();
    assert.deepEqual(opened,['https://github.com/jordanxjason08-ironman/GitSteam']);
    assert.equal(c.element('account-dialog').open,false);
    assert.deepEqual(c.account.favorites,session.favorites);
    assert.equal(c.requests.length,0);
  }
});
test('first invitations and follow-ups send only the GitHub support action, even on a double click',async()=>{
  for(const reminder of [false,true]){
    const session=reminder?{...syncingAccount,github:{...syncingAccount.github,only:true},favorites:[gitsteamId]}:syncingAccount;
    const c=client();
    c.window.ATLAS_PROJECTS=[{id:gitsteamId}];
    await c.reply('session',session);
    await c.reply('star-invite',{...session,starInvite:true,starInviteDone:true,githubReminder:reminder});
    assert.equal(c.element('account-submit').textContent,'愿意，在 GitHub 上点 Star');
    c.submit();c.submit();
    assert.equal(c.requests.length,1);
    assert.deepEqual(JSON.parse(c.requests[0].options.body),{});
    assert.equal(c.requests[0].options.headers['X-Atlas-Context'],session.context);
    await c.reply('github/support',{...session,sync:'synced'});
    assert.equal(c.element('account-dialog').open,false);
    assert.match(c.messages.at(-1),/GitHub.*GitSteam.*感谢支持/);
    assert.deepEqual(c.account.favorites,session.favorites);
    assert.equal(c.requests.length,0);
  }
});
test('ordinary GitSteam star buttons still save a project with or without GitHub sync',async()=>{
  for(const session of [member,syncingAccount]){
    const c=client();
    await c.reply('session',session);
    const saved=c.account.save(gitsteamId,true);
    const sync=session===syncingAccount;
    assert.deepEqual(JSON.parse(c.requests[0].options.body),sync?{project:gitsteamId}:{project:gitsteamId,saved:true});
    await c.reply(sync?'github/star':'favorite',{...session,favorites:['cat',gitsteamId]});
    await saved;
    assert.deepEqual(c.account.favorites,['cat',gitsteamId]);
  }
});
test('support errors describe GitHub without claiming a local save or sending a fallback request',async()=>{
  for(const [sync,reason] of [['retry',/授权暂时无法续期/],['expired',/同步已过期/],['blocked',/拒绝了请求/],['unknown',/无法确认点星结果/]]){
    const c=await returning(syncingAccount);
    c.submit();
    await c.reply('github/support',{...syncingAccount,sync});
    assert.match(c.messages.at(-1),reason);
    assert.doesNotMatch(c.messages.at(-1),/存到本站|我的 Star/);
    assert.deepEqual(c.account.favorites,['cat']);
    assert.equal(c.requests.length,0);
  }
});
test('an unlinked returning user declining a Star is not prompted to link on reload',async()=>{
  const storage=new Map();
  const user=await returning(unlinkedAccount,{storage});
  user.click('account-switch');
  const next=client({storage});
  next.window.ATLAS_PROJECTS=[{id:gitsteamId}];
  await next.reply('session',unlinkedAccount);
  await next.reply('star-invite',{...unlinkedAccount,starInvite:false,starInviteDone:true});
  assert.ok(!next.element('account-dialog').open);
  assert.equal(user.requests.length+next.requests.length,0);
});

test('closing, account changes, error and a missing project never give consent',async()=>{
  const c=await returning(syncingAccount);
  c.click('account-switch');
  assert.equal(c.element('account-dialog').open,false);
  c.click('account-entry');
  assert.equal(c.element('account-close').hidden,false);
  c.click('account-close');
  c.window.dispatchEvent(new Event('hashchange'));
  assert.equal(c.requests.length,0);
  const changed=client();
  changed.window.ATLAS_PROJECTS=[{id:gitsteamId}];
  await changed.reply('session',syncingAccount);
  await changed.reply('star-invite',{...syncingAccount,context:'other',starInvite:true});
  assert.ok(!changed.element('account-dialog').open);
  for(const answer of [null,{...syncingAccount,starInvite:false},{...syncingAccount,starInvite:true,favorites:[gitsteamId]}]){
    const unasked=client();
    unasked.window.ATLAS_PROJECTS=[{id:gitsteamId}];
    await unasked.reply('session',syncingAccount);
    await unasked.reply('star-invite',answer);
    assert.equal(unasked.requests.length,0);
    assert.ok(!unasked.element('account-dialog').open);
  }
  const failed=await returning(syncingAccount);
  failed.submit();
  await failed.reply('github/support',null);
  await failed.reply('session',syncingAccount);
  assert.equal(failed.requests.length,0);
  assert.ok(failed.element('account-dialog').open);
  assert.match(failed.element('account-error').textContent,/无法确认点星结果.*GitHub/);
});

test('a one-time GitHub welcome cannot follow an account switch or failed callback',async()=>{
  for (const failure of [true,false]){
    const storage=new Map(), oauth=client({...callback,storage});
    await oauth.reply('github/finish',syncingAccount);
    await oauth.reply('session',failure?guest:syncingAccount);
    const c=client({storage});
    await c.reply('session',failure?syncingAccount:{...syncingAccount,accountKey:'other'});
    assert.ok(!c.element('account-dialog').open);
    assert.equal(storage.has('gitsteam-github-welcome'),false);
  }
});

test('legacy users see GitHub first, dismissal switches to contact without submitting credentials',async()=>{
  for(const method of ['account-close','account-switch','Escape']){
    const c=client({storage:new Map([['atlas-login-prompted','1']])});
    await c.reply('session',{...guest,needsContact:true,githubEnabled:true,githubSyncAvailable:true});
    assert.equal(c.element('account-title').textContent,'关联 GitHub 账号');
    assert.equal(c.element('account-contact-row').hidden,true);
    assert.equal(c.element('account-name-row').hidden,false);
    assert.match(c.element('star-terms').textContent,/public_repo/);
    c.element('account-name').value='old_name';
    c.element('account-pass').value=randomUUID();
    if(method==='Escape'){
      assert.equal(c.element('account-dialog').dispatchEvent(new Event('cancel',{cancelable:true})),false);
    }else c.click(method);
    assert.equal(c.account.dialogMode,'migrate');
    assert.equal(c.element('account-name').value,'old_name');
    assert.equal(c.element('account-contact-row').hidden,false);
    assert.equal(c.element('account-pass').value,'');
    assert.equal(c.requests.length,0);
    c.click('account-close');
    c.window.dispatchEvent(new Event('online'));
    await c.reply('session',{...guest,needsContact:true,githubEnabled:true,githubSyncAvailable:true});
    assert.ok(!c.element('account-dialog').open);
  }
});

test('legacy linking authenticates old credentials, preserves a nickname and falls back on cancellation',async()=>{
  const storage=new Map(), c=client({storage,english:true});
  const session={...guest,githubEnabled:true,githubSyncAvailable:true};
  await c.reply('session',session);
  c.element('account-contact').value='old_name';
  c.click('account-migrate');
  assert.equal(c.element('account-name').value,'old_name');
  assert.match(c.element('account-note').textContent,/only sign-in/);
  c.submit();
  assert.match(c.element('account-error').textContent,/password/);
  const password=randomUUID();
  c.element('account-pass').value=password;
  c.submit(); c.submit();
  assert.equal(c.requests.length,1);
  assert.deepEqual(JSON.parse(c.requests[0].options.body),{username:'old_name',password,legacy:true,withStarSync:true});
  await c.reply('github/start',{error:{code:'invalid_credentials'}},401);
  assert.match(c.element('account-error').textContent,/original username and password/);
  c.submit();
  await c.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
  assert.ok(!JSON.stringify([...storage]).includes(password));
  client({...callback,storage,search:'?error=access_denied'});
  const back=client({storage});
  await back.reply('session',session);
  assert.equal(back.account.dialogMode,'migrate');
  const signed=client();
  await signed.reply('session',{...syncingAccount,github:{...syncingAccount.github,only:true,legacy:true}});
  assert.equal(signed.element('account-label').textContent,member.user);
  signed.click('account-entry');
  assert.equal(signed.element('github-unlink').hidden,true);
  assert.equal(signed.element('account-switch').hidden,true);
});

test('the management link is hidden until the server identifies the owner and disappears on a switch',async()=>{
  const c=client();
  await c.reply('session',{...member,user:'Jason'});
  assert.equal(c.element('management-entry').hidden,true);
  for (const state of [{...linkedAccount,showManagement:true},{...linkedAccount,showManagement:'true'},guest]){
    c.window.dispatchEvent(new Event('online'));
    await c.reply('session',state);
    assert.equal(c.element('management-entry').hidden,state.showManagement!==true);
  }
});

test('GitHub sign-up never submits the local form, including partial fields',async()=>{
  for (const english of [false,true]) for (const enabled of [false,true]){
    const c=client({english});
    await c.reply('session',{...guest,githubEnabled:enabled,githubSyncAvailable:enabled});
    c.click('account-switch');
    assert.equal(c.element('github-options').hidden,!enabled);
    if(!enabled)continue;
    assert.equal(c.element('github-label').textContent,english?'Sign up with GitHub':'使用 GitHub 注册');
    assertSyncNotice(c,english);
    c.element('account-contact').value=email;
    c.element('account-pass').value=randomUUID();
    c.click('account-github');
    assert.deepEqual(JSON.parse(c.requests[0].options.body),{withStarSync:true});
    await c.reply('github/start',{url:'https://github.com/login/oauth/authorize?state=sample'});
  }
});

test('feedback preserves a guest draft on network failure and reuses the same key on retry', async () => {
  const c=client({clock:{crypto:webcrypto}});
  await c.reply('session', guest);
  assert.equal(c.element('feedback-rail').hidden,false);
  c.account.composeFeedback();
  assert.equal(c.element('feedback-compose').hidden,false);
  assert.equal(c.element('feedback-address').hidden,true);
  const field=c.element('feedback-text');
  const submit=()=>c.element('feedback-form').dispatchEvent(new Event('submit',{cancelable:true}));
  submit();
  assert.equal(c.document.activeElement,field);
  assert.match(c.element('feedback-status').textContent,/写下你的建议/);
  field.value='改进搜索';
  submit();
  submit();
  assert.equal(c.requests.length,1);
  const sent=c.requests[0].options.body;
  await c.reply('feedback',null);
  assert.equal(field.value,'改进搜索');
  assert.match(c.element('feedback-status').textContent,/保留.*网络.*重试/);
  submit();
  assert.equal(c.requests[0].options.body,sent);
  await c.reply('feedback',{received:true});
  assert.equal(field.value,'');
  assert.match(c.messages.at(-1),/已收到反馈/);
});

test('owner feedback entry opens the authenticated inbox, members submit with their own context',async()=>{
  const owner=client();
  await owner.reply('session',{...linkedAccount,showManagement:true});
  assert.equal(owner.element('feedback-entry').hidden,false);
  assert.equal(owner.element('feedback-rail').hidden,true);
  const c=client({clock:{crypto:webcrypto}});
  await c.reply('session',member);
  assert.equal(c.element('feedback-entry').hidden,true);
  assert.equal(c.element('feedback-rail').hidden,false);
  c.account.composeFeedback(email);
  assert.equal(c.element('feedback-email').value,email);
  c.element('feedback-text').value='有个想法';
  c.element('feedback-form').dispatchEvent(new Event('submit',{cancelable:true}));
  assert.equal(c.requests[0].options.headers['X-Atlas-Context'],member.context);
  await c.reply('feedback',{received:true});
});

test('GitHub follow-up also reaches site-only savers and never stars on display or dismissal',async()=>{
  for (const accept of [true,false]) {
    const c=client(), opened=[];
    c.window.open=url=>opened.push(url);
    c.window.ATLAS_PROJECTS=[{id:gitsteamId}];
    const session={...linkedAccount,github:{...linkedAccount.github,only:true},favorites:[gitsteamId]};
    await c.reply('session',session);
    assert.deepEqual(JSON.parse(c.requests[0].options.body),{githubReminder:true});
    await c.reply('star-invite',{...session,starInvite:true,starInviteDone:true,githubReminder:true});
    assert.equal(c.element('account-submit').textContent,'去 GitHub 点 Star');
    assert.equal(opened.length,0);
    if (accept) c.submit();
    else c.click('account-switch');
    assert.deepEqual(opened,accept?['https://github.com/jordanxjason08-ironman/GitSteam']:[]);
    if (accept) await c.reply('star-intent',{recorded:true});
    assert.equal(c.requests.length,0);
  }
});

test('reminder analytics need an active, visible dialog and never delay a GitHub visit',async()=>{
  for (const variant of ['accept','hidden','closed','private','decline','fast']) {
    const c=client(), frames=[], opened=[];
    c.window.requestAnimationFrame=fn=>frames.push(fn);
    c.window.open=url=>opened.push(url);
    c.window.navigator={globalPrivacyControl:variant==='private'};
    c.element('account-dialog').getClientRects=()=>[{}];
    c.window.ATLAS_PROJECTS=[{id:gitsteamId}];
    const session={...linkedAccount,github:{...linkedAccount.github,only:true}};
    await c.reply('session',session);
    await c.reply('star-invite',{...session,starInvite:true,starInviteDone:true,githubReminder:true,reminderReceipt:'sample'});
    assert.equal(c.requests.length,0);
    frames.shift()();
    assert.equal(c.requests.length,0);
    if (variant==='closed') c.click('account-switch');
    if (variant==='hidden') c.document.hidden=true;
    if (variant==='fast') c.submit();
    frames.shift()();
    if (['hidden','closed','private'].includes(variant)) {
      assert.equal(c.requests.length,0);
      continue;
    }
    if (variant!=='fast') {
      const {options}=c.requests[0];
      assert.equal(options.headers['X-Atlas-Context'],member.context);
      assert.equal(options.keepalive,true);
      assert.deepEqual(JSON.parse(options.body),{receipt:'sample',event:'shown'});
      await c.reply('star-event',{recorded:true});
      if (variant==='decline') {
        c.click('account-switch');
        assert.equal(c.requests.length,0);
        continue;
      }
      c.submit();
    }
    assert.equal(opened.length,1);
    assert.equal(c.element('account-dialog').open,false);
    assert.deepEqual(JSON.parse(c.requests[0].options.body),{receipt:'sample',event:'clicked'});
    await c.reply('star-event',null);
    assert.equal(c.messages.length,0);
  }
});
