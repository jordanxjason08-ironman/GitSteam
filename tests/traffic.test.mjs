import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import vm from 'node:vm';
const script = readFileSync(new URL('../dist/traffic.js', import.meta.url),'utf8');

function browser({path='/en/projects/kurocat', referrer='', privacy={}, retry=false, denied=false}={}) {
  const events = [], handlers = {}, timers = [], window = {crypto:webcrypto};
  const storage = new Map();
  const localStorage = {getItem:k=>storage.get(k),setItem(k,v){if (denied) throw Error();storage.set(k,v);}};
  const document = {referrer, addEventListener(type, handler){handlers[type] = handler;}};
  const fetch = async (url,options) => {
    events.push({url,...options, data:JSON.parse(options.body)});
    return {status: retry ? 503 : 200};
  };
  vm.runInNewContext(script, {window,document,navigator:privacy,location:new URL('https://example.org'+path),
    localStorage,sessionStorage:localStorage,fetch,crypto:webcrypto,URL,AbortController,
    setTimeout(fn,ms){ if (ms===1200) timers.push(fn); },clearTimeout(){}});
  return {events,timers,visit:window.ATLAS_TRAFFIC.page,click(selector,path='/a/b'){
    const link={matches:s=>s.includes(selector),hostname:'github.com',pathname:path};
    handlers.click({type:'click',target:{closest:()=>link}});
  }};
}
test('delayed catalog results count once, and individual browsing details stay local',()=>{
  const b=browser({referrer:'https://chatgpt.com/c/private'});
  b.visit('kurocat',false);b.visit('kurocat',true);b.visit('kurocat',true);
  b.click('.package-link');b.click('.source-download');b.click('.card-foot');
  b.visit('charts',false);
  assert.deepEqual(b.events.map(e=>e.data.kind),['view','project','download','download','repository','view']);
  assert.equal(new Set(b.events.map(e=>e.data.visitorId)).size,1);
  assert.equal(new Set(b.events.map(e=>e.data.eventId)).size,6);
  for(const e of b.events) {
    assert.equal(e.credentials,'omit');assert.equal(e.url,'/api/traffic');assert.equal(e.data.source,'ai');
    assert.deepEqual(Object.keys(e.data).sort(),['browser','device','eventId','kind','source','visitorId']);
    assert.doesNotMatch(e.body,/kurocat|private/);
  }
});
test('only coarse device and browser families are sent, including iPad desktop mode and embedded browsers',()=>{
  for (const [userAgent,device,family,touch=0] of [
    ['Windows NT 10.0 Chrome/128 Safari/537.36 Edg/128','desktop','edge'],
    ['Linux Android 14 Mobile Chrome/120 MicroMessenger/8.0.1','phone','wechat'],
    ['iPhone CriOS/120.0 Mobile Safari/605','phone','chrome'],
    ['iPhone FxiOS/121.2 Mobile Safari/605','phone','firefox'],
    ['iPad Version/17 Mobile Safari/605','tablet','safari'],
    ['Macintosh Version/18 Safari/605','tablet','safari',5],
    ['Macintosh Version/18 Safari/605','desktop','safari'],
    ['Linux Android 13 SM-X810 SamsungBrowser/24 Chrome/120','tablet','samsung'],
    ['Linux Android 13 Chrome/120 Safari/537.36','tablet','chrome'],
    ['Android 12; wv) Mobile Chrome/120','phone','webview'],
    ['X11 Linux Chrome/120 OPR/8.0','desktop','opera'],
    ['Windows NT 10.0 Chrome/120','desktop','chrome'],
    ['Unfamiliar Browser','unknown','other'],['','unknown','unknown']
  ]) {
    const b=browser({privacy:{userAgent,maxTouchPoints:touch}});
    b.visit('charts',false);
    assert.deepEqual([b.events[0].data.device,b.events[0].data.browser],[device,family],userAgent);
    if (userAgent) assert.equal(b.events[0].body.includes(userAgent),false);
  }
});
test('source categories handle domain boundaries and known search and GitHub referrals',()=>{
  for(const [host,category] of [['notgithub.com','other'],['github.com','github'],['www.google.co.uk','search'],
    ['gemini.google.com','ai'],['chat.baidu.com','ai'],['www.baidu.com','search'],
    ['chat.baidu.com.example.org','other'],['yuanbao.tencent.com','ai'],['bing.com','search'],['','direct']]){
    const b=browser({referrer:host?'https://'+host+'/':''});b.visit('charts',false);
    assert.equal(b.events[0].data.source,category);
  }
});
test('management, tracking preferences, disabled storage and obvious crawlers skip measurement',()=>{
  for(const options of [{path:'/manage#updates'},{path:'/#updates'},{privacy:{globalPrivacyControl:true}},
    {privacy:{doNotTrack:'1'}},{privacy:{userAgent:'Googlebot/2.1'}},{denied:true}]){
    const b=browser(options);b.visit('charts',false);b.click('.card-foot');
    assert.equal(b.events.length,0);
  }
});
test('a transient failure retries at most once with the original event id',async()=>{
  const b=browser({retry:true});b.visit('charts',false);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(b.timers.length,1);
  await b.timers.shift()();
  assert.equal(b.events.length,2);assert.equal(b.events[0].body,b.events[1].body);assert.equal(b.timers.length,0);
});
