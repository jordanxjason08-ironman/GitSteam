import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const scripts = ['catalog.js','app.js'].map(name => readFileSync(new URL('../dist/' + name,import.meta.url),'utf8'));
const discovery=readFileSync(new URL('../dist/discovery.js',import.meta.url),'utf8');
const project = id => ({id, name:'Example', subtitle:'项目简介', tags:[], steps:[], sources:[], liveDemos:[],
  repo:'https://github.com/studio/' + id, readme:'https://github.com/studio/' + id,
  media:[{id:'photo',kind:'image',url:'https://example.org/photo.jpg',title:'花园'}]});

function viewer(english = true,{hash='#new',mobile=true,connection={},account,sessionStorage}={}) {
  const nodes = new Map(), requests = [], images=[];
  const get = name => {
    if (!nodes.has(name)) nodes.set(name, new Node());
    return nodes.get(name);
  };
  class Node extends EventTarget {
    value = '';
    dataset = {};
    classList = {toggle(){},remove(){}};
    style = {};
    isConnected = true;
    setAttribute() {}
    removeAttribute(name) { delete this[name]; }
    remove() { this.isConnected=false; }
    replaceChildren(...children) { this.children=children; }
    showModal() { this.open = true; }
    focus() {}
    querySelectorAll() { return []; }
    querySelector(selector) { return selector.startsWith('#download-dialog') ? null : get(selector); }
  }
  const document = new Node(), window = new Node();
  document.body = new Node();
  document.body.append = node => nodes.set(node.id,node);
  document.createElement = tag => {
    const node=new Node();
    if(tag==='img')images.push(node);
    return node;
  };
  // Keep stage identity and image events separate across next/previous clicks.
  const stage=get('#stage'),stageIds=['#stage-image','#stage-poster','#main-video','#stage-thumb'];
  Object.defineProperty(stage,'innerHTML',{
    get(){return this.html;},
    set(html){
      this.html=html;
      for(const selector of stageIds){
        nodes.get(selector)?.remove();
        nodes.delete(selector);
        const element=html.split('id="'+selector.slice(1)+'"')[1];
        if(element)get(selector).src=element.match(/src="([^"]+)"/)?.[1];
      }
    }
  });
  document.querySelector=selector=>stageIds.includes(selector)?nodes.get(selector):Node.prototype.querySelector.call(document,selector);
  window.navigator={platform:'MacIntel',connection};
  window.ATLAS_ACCOUNT=account;
  window.matchMedia=query=>({matches:mobile&&query.includes('max-width')});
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
  const context = vm.createContext({window,document,fetch,AbortController,TypeError,URL,scrollY:0,location:{hash},
    navigator:window.navigator,setTimeout,clearTimeout,sessionStorage,CustomEvent:class extends Event {}});
  vm.runInContext(discovery,context);
  const {previews,originals}=window.ATLAS_DISCOVERY;
  window.ATLAS_DISCOVERY={previews,originals,init(){},onProject(){}};
  for (const script of scripts) vm.runInContext(script,context);
  const main=get('#project-content');
  const clickStage=stage=>{
    main.closest=selector=>selector==='[data-stage]'?{dataset:{stage}}:null;
    main.dispatchEvent(new Event('click'));
  };
  return {get,window,requests,main,images,clickStage,refresh:window.ATLAS_CATALOG.refresh};
}

test('two members with the same display name never share tab history',()=>{
  const account={user:'SharedName',accountKey:'first',ready:true};
  const store=new Map();
  const sessionStorage={getItem:key=>store.get(key), setItem:(key,value)=>store.set(key,value)};
  const {window}=viewer(true,{account,sessionStorage,hash:'#seed'});
  assert.deepEqual([...window.ATLAS_VIEWS()],['seed']);
  assert.equal(JSON.parse(store.get('atlas-tab-views')).owner,'first');
  account.accountKey='second';
  window.dispatchEvent(new Event('atlas:account'));
  assert.deepEqual([...window.ATLAS_VIEWS()],[]);
});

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

test('version selection updates the package, full assets and source together, preserving choices after a failed page', async()=>{
  const {window,get,main,requests}=viewer(true,{hash:'#seed'});
  const repo='studio/seed';
  const release=tag=>({tag,packages:[{name:tag+'.dmg',system:'macOS',arch:'通用',format:'DMG',size:5000}],
    files:[{name:tag+'.dmg',size:5000},{name:'checksums.txt',size:40}]});
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  get('#version-menu').hidden=true;
  window.payload={repo,...release('v2')};
  main.closest=selector=>selector==='[data-download]';
  main.dispatchEvent(new Event('click'));
  await settle();
  assert.match(get('.release-files').innerHTML,/releases\/download\/v2\/v2.dmg/);
  assert.equal(requests.length,1);
  window.payload={repo,releases:[release('v2'),{...release('v1'),prerelease:true}],nextPage:2};
  get('.version-switch').onclick();
  await settle();
  assert.equal(requests[1].path,'/api/catalog?downloads=seed&releasePage=1');
  assert.match(get('.version-list').innerHTML,/Pre-release/);
  const select=tag=>get('.version-list').onclick({target:{closest:()=>({dataset:{version:tag}})}});
  select('v1');
  assert.equal(get('#version-menu').hidden,true);
  assert.match(get('.version-switch strong').textContent,/v1.*Pre-release/);
  assert.match(get('.release-files').innerHTML,/releases\/download\/v1\/v1.dmg/);
  assert.doesNotMatch(get('.release-assets').innerHTML,/v2|target="_blank"/);
  assert.match(get('.release-assets').innerHTML,/releases\/download\/v1\/checksums.txt/);
  assert.equal(get('.source-download a').href,'https://github.com/studio/seed/archive/refs/tags/v1.zip');
  window.payload={error:{code:'release_unavailable',requestId:'query-2'}};
  await get('button').onclick();
  assert.match(get('.version-status').innerHTML,/selection is unchanged.*query-2/);
  assert.match(get('.version-list').innerHTML,/v1/);
  assert.match(get('.release-files').innerHTML,/v1.dmg/);
  assert.equal(requests[2].path,'/api/catalog?downloads=seed&releasePage=2');
  window.payload={repo,releases:[{tag:'pkg/v0',files:[],packages:[]}],nextPage:null};
  await get('button').onclick();
  assert.equal(requests[3].path,requests[2].path);
  select('pkg/v0');
  assert.match(get('.release-options').innerHTML,/No compatible packages/);
  assert.equal(get('.release-assets').innerHTML,'');
  assert.equal(get('.source-download a').href,'https://github.com/studio/seed/archive/refs/tags/pkg%2Fv0.zip');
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

const key='/previews/'+'a'.repeat(64);
const cached={preview:key+'.webp',thumbnail:key+'-sm.webp'};
async function openMedia(fields={},options={}){
  const app=viewer(options.english,options),item=project('new');
  Object.assign(item.media[0],cached,fields);
  item.media.push({id:'second',kind:'image',url:'https://example.org/second.png',title:'Second'});
  app.window.payload={projects:[project('seed'),item],repositories:{}};
  await app.refresh();
  return {...app,media:item.media[0]};
}

test('mobile displays a local still without requesting full size until zoom, with author links intact',async()=>{
  for(const english of [true,false]){
    const sourceUrl='https://example.org/gallery';
    const {get,images,clickStage,media}=await openMedia({sourceUrl},{english});
    const image=get('#stage-image');
    assert.equal(image.src,cached.preview);
    const thumb=get('#stage-thumb');
    assert.equal(thumb.src,cached.thumbnail);
    assert.equal(thumb.isConnected,true);
    assert.match(get('#stage').innerHTML,/fetchpriority="high"/);
    assert.ok(get('#media-grid').innerHTML.includes('src="'+cached.thumbnail+'"'));
    assert.ok(get('#media-caption').innerHTML.includes('href="'+sourceUrl+'"'));
    image.dispatchEvent(new Event('load'));
    assert.equal(thumb.isConnected,false);
    assert.equal(images.length,0);
    clickStage('zoom');
    assert.equal(images[0].src,media.url);
    assert.equal(get('#lightbox-original').href,media.url);
    assert.equal(get('#lightbox-original').textContent,english?'Open full image':'打开原图');
  }
});

test('a stalled GIF or desktop original leaves the preview visible and cannot replace a newer selection',async()=>{
  for(const mobile of [true,false]){
    const {get,images,clickStage,media}=await openMedia(mobile?{kind:'gif',url:'https://example.org/demo.gif'}:{},{mobile});
    const image=get('#stage-image');
    image.dispatchEvent(new Event('load'));
    assert.equal(images[0].src,media.url);
    assert.equal(image.src,cached.preview);
    if(mobile){
      clickStage('next');
      assert.equal(images[0].src,undefined);
      images[0].dispatchEvent(new Event('load'));
      assert.equal(image.src,cached.preview);
      assert.equal(get('#stage-image').src,'https://example.org/second.png');
    }else{
      images[0].dispatchEvent(new Event('load'));
      assert.equal(image.src,media.url);
    }
  }
  for(const connection of [{saveData:true},{effectiveType:'2g'}]){
    const {get,images}=await openMedia({kind:'gif'},{connection});
    get('#stage-image').dispatchEvent(new Event('load'));
    assert.equal(images.length,0);
  }
});

test('only valid local preview paths are used and failures fall through to the official image',async()=>{
  const invalid=await openMedia({preview:'https://example.org/other.webp',thumbnail:'/previews/../private'});
  assert.equal(invalid.get('#stage-image').src,invalid.media.url);
  assert.doesNotMatch(invalid.get('#media-grid').innerHTML,/other\.webp|private/);
  const {get,media}=await openMedia();
  const image=get('#stage-image');
  image.dispatchEvent(new Event('error'));
  assert.equal(image.src,cached.thumbnail);
  image.dispatchEvent(new Event('error'));
  assert.equal(image.src,media.url);
  image.dispatchEvent(new Event('error'));
  assert.match(get('#stage').innerHTML,/Media unavailable.*Visit source.*Reload/);
});

test('gallery retries a broken thumbnail with the cached preview before using the source',async()=>{
  const {get,window,refresh}=viewer();
  const item=project('new');
  Object.assign(item.media[0],cached);
  const thumb=get('gallery-photo');
  thumb.closest=()=>({dataset:{media:'photo'}});
  get('#media-grid').querySelectorAll=selector=>selector==='img'?[thumb]:[];
  window.payload={projects:[project('seed'),item],repositories:{}};
  await refresh();
  thumb.dispatchEvent(new Event('error'));
  assert.equal(thumb.src,cached.preview);
  thumb.dispatchEvent(new Event('error'));
  assert.equal(thumb.src,item.media[0].url);
});

test('an unavailable high resolution variant leaves the preview and zoom can open the author image',async()=>{
  const {get,media,clickStage,images}=await openMedia({fullUrl:'https://example.org/high.png'},{mobile:false});
  const image=get('#stage-image');
  image.dispatchEvent(new Event('load'));
  images[0].dispatchEvent(new Event('error'));
  assert.equal(image.src,cached.preview);
  clickStage('zoom');
  assert.equal(images[1].src,media.fullUrl);
  images[1].dispatchEvent(new Event('error'));
  assert.equal(images[1].src,media.url);
  images[1].dispatchEvent(new Event('load'));
  assert.equal(get('#lightbox-original').href,media.url);
});

test('video uses a cached poster before playback and recovers the official poster if both previews fail',async()=>{
  const {get,images,media}=await openMedia({kind:'video',url:'https://example.org/demo.mp4',poster:'https://example.org/poster.jpg'});
  assert.equal(get('#main-video').poster,cached.preview);
  assert.match(get('#stage').innerHTML,/preload="none".*demo\.mp4/);
  images[0].dispatchEvent(new Event('error'));
  images[0].dispatchEvent(new Event('error'));
  assert.equal(images[0].src,media.poster);
  images[0].dispatchEvent(new Event('load'));
  assert.equal(get('#main-video').poster,media.poster);
});

test('a late cache entry replaces only a pending seed image with the exact same source',async()=>{
  for(const changed of [false,true]){
    const {window,get,refresh}=viewer(false,{hash:'#seed'});
    const seed=project('seed');
    const original=get('#stage-image').src;
    Object.assign(seed.media[0],cached);
    if(changed)seed.media[0].url='https://example.org/different.jpg';
    window.payload={projects:[seed],repositories:{}};
    await refresh();
    assert.equal(get('#stage-image').src,changed?original:cached.preview);
    assert.equal(get('#media-grid').innerHTML.includes(cached.thumbnail),!changed);
  }
});

test('a late latest response cannot overwrite a historical selection or unsafe metadata create a download', async()=>{
  const {window,get,main}=viewer(true,{hash:'#seed'});
  const repo='studio/seed', item={tag:'v1',packages:[],files:[{name:'manual.txt',size:8}]};
  let resolveLatest;
  const latest=new Promise(resolve=>{resolveLatest=resolve;});
  const history={repo,releases:[item],nextPage:2};
  window.ATLAS_CATALOG.request=path=>path.includes('releasePage') ? history : latest;
  get('#version-menu').hidden=true;
  main.closest=selector=>selector==='[data-download]';
  main.dispatchEvent(new Event('click'));
  get('.version-switch').onclick();
  await new Promise(resolve=>setImmediate(resolve));
  get('.version-list').onclick({target:{closest:()=>({dataset:{version:'v1'}})}});
  resolveLatest({...item,repo,tag:'v2'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(get('.source-download a').href,'https://github.com/studio/seed/archive/refs/tags/v1.zip');
  assert.match(get('.release-assets').innerHTML,/v1\/manual.txt/);
  for (const changes of [{repo:'other/repo'},{releases:[{...item,tag:'../other'}]},
    {releases:[{...item,files:[{name:'https://outside.invalid/file.zip',size:88}]}]}]) {
    window.ATLAS_CATALOG.request=async()=>({...history,...changes});
    await get('button').onclick();
    assert.match(get('.version-status').innerHTML,/selection is unchanged/);
    assert.doesNotMatch(get('.release-assets').innerHTML,/outside.invalid|other\/repo/);
    assert.match(get('.version-switch strong').textContent,/v1/);
  }
});
