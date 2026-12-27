import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = file => readFileSync(new URL('../dist/' + file, import.meta.url), 'utf8');
const i18n = {lang:'en', t:(_zh, en) => en};
const settle = () => new Promise(resolve => setImmediate(resolve));
const guest = {user:null, favorites:[]};

class Element extends EventTarget {
  value = '';
  setAttribute(key, value) { this[key] = value; }
  removeAttribute(key) { delete this[key]; }
  toggleAttribute() {}
  querySelectorAll() { return []; }
  focus() { this.focused = true; }
  close() { this.open = false; this.dispatchEvent(new Event('close')); }
  showModal() { this.open = true; }
}

async function client(session = guest) {
  const document = new Element(), window = new Element(), nodes = new Map(), responses = [], messages = [];
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  const dialog = get('account-dialog');
  dialog.querySelector = selector => selector === '[data-language]' ? get('language') : null;
  dialog.querySelectorAll = selector => selector.includes('select') ? [get('select')] : [];
  document.getElementById = get;
  document.querySelector = () => null;
  window.ATLAS_I18N = i18n;
  window.ATLAS_DISCOVERY = {notify:text => messages.push(text)};
  const fetch = async path => {
    const response = responses.shift();
    if (!response) throw new Error('Offline');
    const {status = 200, data, action} = response;
    assert.equal(path, '/api/account/' + action);
    return {ok:status < 400, status, json:async () => data};
  };
  vm.runInNewContext(source('account.js'), {window, document, fetch, setTimeout, clearTimeout, AbortController, Event});
  if (session) responses.push({action:'session',data:session});
  document.dispatchEvent(new Event('DOMContentLoaded'));
  await settle();
  return {account:window.ATLAS_ACCOUNT, get, messages, responses,
    click:id => get(id).dispatchEvent(new Event('click')),
    submit:() => get('account-form').dispatchEvent(new Event('submit',{cancelable:true}))};
}

test('English sign-up validates the display name, contact and password, and disables language switching during a request', async () => {
  const {get, account, click, submit, responses} = await client();
  assert.equal(account.dialogMode, 'login');
  assert.equal(get('account-title').textContent, 'Sign in');
  assert.equal(get('account-guest').textContent, 'Keep browsing');
  click('account-switch');
  assert.equal(account.dialogMode, 'register');
  assert.equal(get('language').hidden, false);
  assert.equal(get('account-title').textContent, 'Sign up');
  submit();
  assert.match(get('account-error').textContent, /Enter your display name/);
  assert.equal(get('account-name')['aria-invalid'], 'true');
  get('account-name').value = 'TestUser';
  submit();
  assert.match(get('account-error').textContent, /Enter your phone number or email/);
  assert.equal(get('account-contact')['aria-invalid'], 'true');
  get('account-contact').value = '+1 (202) 555-0100';
  get('account-pass').value = randomUUID().slice(0,7);
  submit();
  assert.match(get('account-error').textContent, /password.*8 to 128/);
  get('account-pass').value = get('account-confirm').value = randomUUID();
  responses.push({action:'register', status:429, data:{error:{code:'rate_limited',message:'请求过于频繁'}}});
  submit();
  assert.equal(get('select').disabled, true);
  assert.equal(account.dialogMode, null);
  await settle();
  assert.equal(get('select').disabled, false);
  assert.equal(account.dialogMode, 'register');
  assert.match(get('account-error').textContent, /sign-up attempts.*in an hour/);
});

test('English login errors hide raw server text, retain request references and distinguish a lost session', async () => {
  const {get,submit,responses} = await client();
  const error = get('account-error');
  get('account-contact').value = 'TestUser@example.com';
  get('account-pass').value = randomUUID();
  for (const code of ['invalid_credentials','unrecognized_error']) {
    responses.push({action:'login',status:401,data:{error:{code,message:'服务器消息',action:'请重试',requestId:'abc123'}}});
    submit();
    await settle();
    assert.doesNotMatch(error.textContent, /\p{Script=Han}/u);
    assert.match(error.textContent, /abc123/);
    assert.match(error.textContent, code === 'invalid_credentials' ? /phone number or email.*password/ : /Refresh.*account/);
  }
  responses.push({action:'login',data:{user:'TestUser',accountKey:'test-account',context:'example',favorites:[]}}, {action:'session',data:guest});
  submit();
  await settle();
  assert.match(error.textContent, /Allow cookies.*sign in again/);
});

test('English returning users can add a contact once, correct errors and switch to normal sign-in', async()=>{
  const {get, account, click, submit, responses}=await client({...guest,needsContact:true});
  assert.equal(account.dialogMode,'migrate');
  assert.equal(get('language').hidden,false);
  assert.match(get('account-note').textContent,/phone number or email.*password and stars/);
  get('account-name').value='TestUser';
  get('account-contact').value='member@example.org';
  get('account-pass').value=randomUUID();
  for (const [code,expected] of [['unavailable_contact',/another phone number or email/],['invalid_credentials',/original username.*already added/]]) {
    responses.push({action:'migrate',status:400,data:{error:{code,field:'contact',message:'服务器返回内容'}}});
    submit();
    await settle();
    assert.match(get('account-error').textContent,expected);
    assert.equal(get('account-contact')['aria-invalid'],'true');
    assert.equal(get('account-contact').value,'member@example.org');
  }
  click('account-switch');
  assert.equal(account.dialogMode,'login');
  assert.equal(get('account-contact').value,'member@example.org');
  assert.equal(get('account-pass').value,'');
});

test('Guest and offline star prompts keep the action in English and hide the dialog language switch', async () => {
  for (const session of [guest, null]) {
    const {get,account,click} = await client(session);
    if (session) click('account-guest');
    account.promptStar(get('button'), 'example', 'My project', () => assert.fail('unexpected save'));
    await settle();
    assert.equal(get('language').hidden, true);
    assert.equal(account.dialogMode, null);
    assert.equal(get('account-submit').textContent, 'Sign in and star');
    assert.match(get('account-note').textContent, session ? /My project.*any device/ : /haven’t changed.*connection/);
    assert.match(get('account-guest').textContent, session ? /browser only/ : /Check sign-in status/);
  }
});

test('English admin view distinguishes permissions, job failures and candidate request errors', async () => {
  const document = new Element(), root = new Element(), progress = new Element(), message = new Element(), list = new Element();
  const location = new URL('https://gitsteam.51winwin.com/#updates');
  const window = {ATLAS_I18N:i18n, ATLAS_CATALOG:{
    state:{}, status:async () => ({lastJob:{state:'failed',phase:'failed',errors:[
      {repo:'demo/sample',code:'github_rate_limit',message:'额度已用尽',requestId:'job123'}]}}),
    request:async () => { throw Object.assign(new Error('请返回管理后台'), {status:403,code:'management_required',requestId:'admin123'}); }
  }};
  document.querySelector = () => null;
  root.isConnected = true;
  root.querySelector = key => ({'[data-updates-root]':root, '#discovery-progress':progress,
    '#updates-message':message, '#candidate-list':list})[key];
  vm.runInNewContext(source('updates.js'), {window,document,location,URL,setTimeout(){},clearTimeout(){}});
  window.ATLAS_UPDATES.render(root);
  assert.match(root.innerHTML, /Admin access required.*#discover/);
  assert.doesNotMatch(root.innerHTML, /manage#updates|data-updates-root/);
  location.pathname = '/manage';
  window.ATLAS_ACCOUNT = {ready:true, user:'Jason',showManagement:false};
  window.ATLAS_UPDATES.render(root);
  assert.doesNotMatch(root.innerHTML, /manage#updates|data-updates-root/);
  window.ATLAS_ACCOUNT = {ready:true,user:null,showManagement:true};
  window.ATLAS_UPDATES.render(root);
  assert.doesNotMatch(root.innerHTML, /data-updates-root/);
  window.ATLAS_ACCOUNT.user = 'Jason';
  window.ATLAS_UPDATES.render(root);
  await settle();
  assert.doesNotMatch(root.innerHTML + progress.innerHTML + list.innerHTML + message.textContent, /\p{Script=Han}/u);
  assert.match(progress.innerHTML, /Update failed.*demo\/sample.*GitHub.*job123/);
  assert.match(message.textContent, /Sign in with the linked site owner account.*admin123/);
  let rechecked = 0;
  window.ATLAS_ACCOUNT.refresh = () => { rechecked++; };
  window.ATLAS_CATALOG.status = window.ATLAS_CATALOG.request;
  window.ATLAS_CATALOG.state.status = {settings:{threshold:81}};
  window.ATLAS_UPDATES.start();
  await settle();
  assert.equal(rechecked, 1);
  assert.equal(window.ATLAS_CATALOG.state.status, null);
  assert.match(root.innerHTML, /Admin access required/);
  assert.doesNotMatch(root.innerHTML, /data-updates-root/);
});
