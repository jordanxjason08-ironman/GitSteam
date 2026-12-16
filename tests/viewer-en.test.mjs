import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const scripts = ['catalog.js','app.js'].map(name => readFileSync(new URL('../dist/' + name,import.meta.url),'utf8'));
const project = id => ({id, name:'Example', subtitle:'项目简介', tags:[], steps:[], sources:[], liveDemos:[],
  repo:'https://github.com/studio/' + id, readme:'https://github.com/studio/' + id,
  media:[{id:'photo',kind:'image',url:'https://example.org/photo.jpg',title:'花园'}]});

function viewer(english = true) {
  const nodes = new Map(), requests = [];
  const get = name => {
    if (!nodes.has(name)) nodes.set(name, new Node());
    return nodes.get(name);
  };
  class Node extends EventTarget {
    value = '';
    dataset = {};
    classList = {toggle(){},remove(){}};
    style = {};
    setAttribute() {}
    showModal() { this.open = true; }
    querySelectorAll() { return []; }
    querySelector(selector) { return selector.startsWith('#download-dialog') ? null : get(selector); }
  }
  const document = new Node(), window = new Node();
  document.body = new Node();
  document.body.append = node => nodes.set(node.id,node);
  document.createElement = () => new Node();
  window.scrollTo = () => {};
  if (english) window.ATLAS_I18N = {lang:'en', t:(_,en) => en};
  window.ATLAS_REPOSITORY_SNAPSHOT = {repositories:{}};
  window.ATLAS_PROJECTS = [project('seed')];
  window.ATLAS_PROJECT_EN = projects => {
    for (const p of projects) {
      p.subtitle = 'A <garden> project';
      p.media[0].searchZh = p.media[0].title;
      p.media[0].title = 'Garden';
    }
  };
  const fetch = async (path,options) => {
    requests.push({path,options});
    const body = window.payload;
    if (body instanceof Error) throw body;
    return {ok:!body.error, status:body.error ? 503 : 200, json:async()=>body};
  };
  const context = vm.createContext({window,document,fetch,AbortController,TypeError,URL,scrollY:0,location:{hash:'#new'},
    navigator:{platform:'MacIntel'},setTimeout,clearTimeout,CustomEvent:class extends Event {}});
  for (const script of scripts) vm.runInContext(script,context);
  return {get,window,requests,main:get('#project-content'),refresh:window.ATLAS_CATALOG.refresh};
}

test('a late catalog localizes a deep link, preserves Chinese media search and keeps release metadata intact',async()=>{
  const {get,window,main,refresh,requests} = viewer();
  assert.match(main.innerHTML,/Loading project details/);
  window.payload = {projects:[project('seed'),project('new')],repositories:{}};
  await refresh();
  assert.equal(requests[0].options.headers['Accept-Language'],'en');
  assert.equal(get('#catalog-summary').textContent,'GitSteam · 2 projects');
  assert.match(main.innerHTML,/A &lt;garden&gt; project/);
  assert.doesNotMatch(main.innerHTML + get('#stage').innerHTML + get('#media-grid').innerHTML,/\p{Script=Han}/u);
  const search = get('#media-search');
  search.value = '花园';
  search.dispatchEvent(new Event('input'));
  assert.match(get('#media-grid').innerHTML,/Garden/);
  search.value = 'ocean';
  search.dispatchEvent(new Event('input'));
  assert.match(get('#gallery-empty').innerHTML,/No matching titles.*clear the search/);

  window.payload = {repo:'studio/new',tag:'v1',packages:[{system:'macOS',arch:'通用',format:'DMG',name:'Example.dmg',size:2000}]};
  main.closest = selector => selector === '[data-download]';
  main.dispatchEvent(new Event('click'));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests[1].path,'/api/catalog?downloads=new');
  assert.match(get('download-dialog').innerHTML,/No sign-in required/);
  assert.match(get('.release-files').innerHTML,/Universal.*studio\/new\/releases\/download\/v1\/Example.dmg.*Download for macOS/);
  assert.equal(window.payload.packages[0].arch,'通用');
});

test('catalog failures keep the previous projects and render actionable errors in the selected language',async()=>{
  for (const english of [true,false]) {
    const {window,main,refresh,requests} = viewer(english);
    const seed = window.ATLAS_PROJECTS[0];
    window.payload = {error:{message:'目录不可用，请稍后重试。',requestId:'id-123'}};
    await assert.rejects(refresh());
    assert.equal(requests[0].options.headers['Accept-Language'],english ? 'en' : 'zh-CN');
    assert.match(main.innerHTML,english ? /catalog is unavailable.*id-123.*Reload catalog/ : /目录不可用.*id-123.*重新读取目录/);
    window.payload = {projects:[project('seed'),project('seed')],repositories:{}};
    await assert.rejects(refresh(),english ? /duplicate projects.*Reload the catalog/ : /重复的项目.*重新更新/);
    assert.equal(window.payload.projects[0].subtitle,'项目简介');
    assert.equal(window.ATLAS_PROJECTS[0],seed);
    window.payload = {projects:[project('seed'),project('new')],repositories:{}};
    await refresh();
    assert.match(main.innerHTML,english ? /A &lt;garden&gt; project/ : /项目简介/);
  }
});

test('public catalog retries give network guidance without sending visitors to management',async()=>{
  const {window,main,refresh} = viewer();
  window.payload = Object.assign(new Error('timeout'),{name:'AbortError'});
  await assert.rejects(refresh(),/catalog timed out.*unchanged.*reloading the catalog/);
  window.payload = new TypeError('offline');
  await assert.rejects(refresh(),/reach the catalog.*unchanged.*Check your connection and reload/);
  assert.match(main.innerHTML,/data-catalog-retry>Reload catalog/);
  assert.equal(window.ATLAS_CATALOG.state.online,false);
});
