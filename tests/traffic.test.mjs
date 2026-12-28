import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {webcrypto} from 'node:crypto';
import vm from 'node:vm';
const script = readFileSync(new URL('../dist/traffic.js', import.meta.url),'utf8');

function browser({path='/en/projects/kurocat', referrer='', privacy={}, retry=false, denied=false, english=false}={}) {
  const events = [], handlers = {}, timers = [], window = {crypto:webcrypto};
  if (english) window.ATLAS_I18N = {t:(_zh,en)=>en};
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
  return {window,events,timers,visit:window.ATLAS_TRAFFIC.page,click(selector,path='/a/b'){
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
test('only actual package, source and repository clicks notify the account, without link or tracking data',()=>{
  const b=browser({privacy:{globalPrivacyControl:true}});
  const calls=[];
  b.window.ATLAS_ACCOUNT={afterProjectAction:(...args)=>calls.push(args)};
  b.click('[data-download]'); b.click('.project-actions','/a/b/releases'); b.click('.other');
  assert.equal(calls.length,0);
  for (const link of ['.package-link','.source-download','.project-actions','.card-foot','.guide-evidence','.release-from'])
    b.click(link);
  assert.deepEqual(calls,[[],[],[],[],[],[]]);
  assert.deepEqual(b.events,[]);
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

test('site accounts count distinct people separately from current Stars and period signups',async()=>{
  for (const english of [false,true]) {
    const {window}=browser({path:'/manage#updates',english});
    const output={querySelector:()=>null,setAttribute(){},replaceChildren(){this.innerHTML=''}};
    let click;
    const root={isConnected:true,querySelector:selector=>selector==='[data-report]'?output:{},
      querySelectorAll:()=>[],addEventListener:(_event,handler)=>{click=handler}};
    const accounts={members:16,starredMembers:5,githubLinked:2,stars:12,undated:0};
    window.ATLAS_CATALOG={request:async route=>({
      startedAt:'2026-12-15T10:00:00',from:'2026-12-17',to:'2026-12-17',
      daily:[],sources:[],totals:{visitors:0},accounts:{...accounts,registrations:route.endsWith('=7')?3:0}
    })};
    window.ATLAS_TRAFFIC.mount(root);
    for(const signups of [3,0]){
      if(!signups)click({target:{closest:()=>({dataset:{days:'1'}})}});
      await new Promise(resolve=>setImmediate(resolve));
      for(const [label,count] of [[english?'Users who starred':'点过 Star 的人数',5],
        [english?'Linked to GitHub':'已绑定 GitHub',2],[english?'Current Stars':'当前 Star 总数',12],
        [english?'New signups':'新增注册',signups]]){
        assert.ok(output.innerHTML.includes('<span>'+label+'</span><strong class="">'+count+'</strong>'),label);
      }
      assert.match(output.innerHTML,english?/All dates/:/不受日期筛选影响/);
    }
  }
});

const settle = () => new Promise(resolve=>setImmediate(resolve));
function dashboard(english=false, origins=null) {
  const {window} = browser({path:'/manage#updates',english});
  const events={}, pending=[], controls=[];
  const chart={innerHTML:'',querySelector:()=>null,getBoundingClientRect:()=>({bottom:0})};
  const output={innerHTML:'', setAttribute(){},replaceChildren(){this.innerHTML='';},querySelectorAll:()=>[],
    querySelector:q=>q==='#traffic-timeline'?chart:q==='.signup-locations'?origins:null};
  const refresh={},status={};
  const root={isConnected:true, querySelectorAll:()=>controls,addEventListener:(name,handler)=>{events[name]=handler;},
    querySelector:q=>q==='[data-report]'?output:q==='[data-refresh]'?refresh:status};
  window.ATLAS_CATALOG={request:(path,options)=>new Promise((resolve,reject)=>pending.push({path,options,resolve,reject}))};
  window.ATLAS_TRAFFIC.mount(root);
  const click=dataset=>events.click({target:{closest:()=>dataset===refresh?refresh:{dataset}}});
  return {output, pending, status, chart, click, refresh:()=>click(refresh), select:value=>events.change({target:{value,matches:()=>true}})};
}
function sample(){
  const one='2026-12-16',two='2026-12-17';
  const old={members:10,starredMembers:3,githubLinked:2,stars:8};
  const latest={...old,members:13,stars:7};
  const morning={visitors:103,engaged:35,registrations:1,newStars:1,views:200,projects:35,downloads:8,repositories:7};
  const afternoon={returning:3,trackedVisitors:12,visitors:120,engaged:92,registrations:2,newStars:0,views:215,projects:110,downloads:0,repositories:8};
  return {startedAt:one+'T11:00:00+08:00',asOf:two+'T16:28:42+08:00',days:7,from:'2026-12-11',to:two,
    returnStartedAt:two+'T16:02:00+08:00',hourlyStartedAt:one+'T23:22:00+08:00',accountStartedAt:two+'T15:20:00+08:00',
    accounts:{...latest,registrations:6,undated:1},totals:{...afternoon,engaged:100,newStars:1},sources:[],
    daily:[{...morning,date:one,engaged:37,registrations:3,newStars:null,closing:null},
      {...afternoon,date:two,engaged:98,registrations:3,newStars:1,closing:latest}],
    hourly:[{...morning,date:one,hour:23,registrations:undefined,newStars:undefined},
      {...morning,...old,date:two,hour:15},{...afternoon,...latest,date:two,hour:16}]};
}
test('the timeline changes metrics, opens days and separates new, historical and current Star measures',async()=>{
  for(const english of [false,true]){
    const d=dashboard(english);
    d.pending.shift().resolve(sample());
    await settle();
    assert.equal(d.output.innerHTML.match(/data-metric="/g)?.length,13);
    assert.match(d.output.innerHTML,/data-metric="engaged"\s+aria-pressed="true"/);
    assert.match(d.output.innerHTML,english?/Peak 98 · 2026-12-17/:/最高 98 人 · 2026-12-17/);
    d.click({drill:'2026-12-17'});
    assert.match(d.chart.innerHTML,english?/Peak 92 · 16:00–17:00/:/最高 92 人 · 16:00–17:00/);
    assert.equal(d.chart.innerHTML.match(/data-point="/g)?.length,24);
    assert.equal(d.chart.innerHTML.match(/class="timeline-gap"/g)?.length,22);
    d.select('2026-12-16');
    assert.match(d.chart.innerHTML, /23:00–24:00/);
    d.click({metric:'registrations'});
    assert.match(d.chart.innerHTML, /2026-12-17" selected/);
    assert.match(d.chart.innerHTML,english?/Peak 2 · 16:00–17:00/:/最高 2 人 · 16:00–17:00/);
    for(const metric of ['visitors','projects','views','downloads','repositories','members','githubLinked','newStars','stars','starredMembers']){
      d.click({metric});
      assert.doesNotMatch(d.chart.innerHTML,/undefined|NaN|Infinity/);
      if(english) assert.doesNotMatch(d.chart.innerHTML,/\p{Script=Han}/u);
      if(metric==='newStars'){
        assert.match(d.chart.innerHTML,/15:00–16:00 · 1/);
        assert.match(d.chart.innerHTML,/16:00–17:00 · 0/);
      }
      if(metric==='stars')assert.match(d.chart.innerHTML,/15:00–16:00 · 8/);
      if(metric==='starredMembers')assert.match(d.chart.innerHTML,/16:00–17:00 · 3/);
    }
    d.click({unit:'day'});
    assert.match(d.chart.innerHTML,/2026-12-17 · 3/);
    assert.match(d.chart.innerHTML,/2026-12-16 · (未统计|No data)/);
    assert.equal(d.pending.length,0);
  }
});
test('range switches ignore stale responses, retain choices and clear private results on lost access',async()=>{
  const d=dashboard();
  d.pending.shift().resolve(sample());
  await settle();
  d.click({metric:'newStars'});
  d.click({days:'30'});d.click({days:'1'});
  assert.equal(d.pending[1].path,'/api/discovery/traffic?days=1');
  const value=sample();
  d.pending.pop().resolve({...value,days:1,from:value.to,daily:value.daily.slice(-1)});
  await settle();
  assert.match(d.output.innerHTML,/data-unit="hour" aria-pressed="true"/);
  assert.match(d.output.innerHTML,/新增 Star 时间线/);
  const current=d.output.innerHTML;
  d.pending.pop().resolve(sample());
  await settle();
  assert.equal(d.output.innerHTML,current);
  d.refresh();
  d.pending.pop().reject({status:503,code:'traffic_unavailable'});
  await settle();
  assert.equal(d.output.innerHTML,current);
  assert.match(d.status.textContent,/存储空间和权限/);
  d.refresh();
  d.pending.pop().reject({status:403});
  await settle();
  assert.equal(d.output.innerHTML,'');
  assert.match(d.status.textContent,/重新登录管理后台/);
});

test('return rate uses only measured visitors and shows the ratio by day and hour',async()=>{
  for (const english of [false,true]) {
    const d=dashboard(english), report=sample();
    d.pending.shift().resolve(report);
    await settle();
    assert.match(d.output.innerHTML,/data-metric="returning"[\s\S]*?25%[\s\S]*?3 \/ 12/);
    d.click({metric:'returning'});
    assert.match(d.chart.innerHTML,/2026-12-17 · 25% \(3 \/ 12\)/);
    assert.match(d.chart.innerHTML,/2026-12-16 · (未统计|No data)/);
    d.click({drill:'2026-12-17'});
    assert.match(d.chart.innerHTML,/16:00–17:00 · 25% \(3 \/ 12\)/);
    assert.doesNotMatch(d.chart.innerHTML,/NaN|undefined|Infinity/);
    const none=dashboard(english);
    const empty=sample();
    for (const r of [empty.totals,...empty.hourly,...empty.daily])Object.assign(r,{trackedVisitors:0,returning:0});
    none.pending.shift().resolve(empty);
    await settle();
    none.click({metric:'returning'});
    assert.match(none.chart.innerHTML,english?/No tracked visitors/:/暂无可计算回访率/);
    assert.doesNotMatch(none.chart.innerHTML,/NaN|undefined|Infinity/);
  }
});

test('regional search referrals use coarse engine IDs, never raw URLs, blogs or lookalikes',()=>{
  for (const [host,engine] of [['search.yahoo.co.jp','yahoo_jp'],['search.naver.com','naver'],
    ['m.search.naver.com','naver'],['search.daum.net','daum'],['www.google.co.jp','google'],
    ['www.google.es','google'],['www.google.com.mx','google'],['www.google.com.ar','google'],
    ['google.cl','google'],['es.search.yahoo.com','yahoo'],['mx.search.yahoo.com','yahoo'],
    ['www.google.co.kr','google'],['cn.bing.com','bing'],['www.baidu.com','baidu'],
    ['blog.naver.com',null],['search.yahoo.co.jp.example.com',null],['search.naver.com.evil.org',null]]){
    const b=browser({referrer:'https://'+host+'/?q=private-text'});
    b.visit('discover',false);
    const e=b.events[0];
    assert.equal(e.data.source,engine?'search':'other',host);
    assert.equal(e.data.engine,engine??undefined,host);
    assert.ok(!e.body.includes(host) && !e.body.includes('private-text'));
  }
});

test('signup IPs require a detail request, disappear on collapse and ignore late responses',async()=>{
  const handlers={},status={},body={replaceChildren(){this.innerHTML=''},querySelector(){return null}};
  const panel={open:true,isConnected:true,querySelector:q=>q==='[data-origin-body]'?body:status,
    addEventListener:(name,fn)=>{handlers[name]=fn}};
  const d=dashboard(false,panel);
  d.pending.shift().resolve(sample());
  await settle();
  assert.equal(d.pending.length,0);
  handlers.toggle();
  const summary={total:4,unrecorded:3,countries:[{country:'Japan',count:1,github:1,backfilled:1}]};
  const page={...summary,records:[{name:'<tag>',member:1,created:'2026-12-19 01:02:03',
    source:'login',ip:'192.0.2.1',country:'Japan',city:'Tokyo',method:'github'}],page:1,pages:1};
  const show=n=>handlers.click({target:{closest:()=>({dataset:{originPage:String(n)}})}});
  assert.equal(d.pending[0].path,'/api/discovery/registrations');
  d.pending.shift().resolve(summary);
  await settle();
  assert.match(body.innerHTML,/登录补录 1 个，待补录 3/);
  show(1);
  assert.equal(d.pending[0].path,'/api/discovery/registrations?page=1');
  d.pending.shift().resolve(page);
  await settle();
  assert.match(body.innerHTML,/192\.0\.2\.1/);
  assert.match(body.innerHTML,/&lt;tag&gt;/);
  assert.match(body.innerHTML,/注册 IP（登录补录）/);
  assert.match(body.innerHTML,/其中补录/);
  show(0);
  assert.doesNotMatch(body.innerHTML,/192\.0\.2\.1/);
  show(1);
  panel.open=false;
  handlers.toggle();
  d.pending.shift().resolve(page);
  await settle();
  assert.equal(body.innerHTML,'');
  panel.open=true;
  handlers.toggle();
  d.pending.shift().reject({status:403});
  await settle();
  assert.match(status.textContent,/重新登录管理后台/);
  assert.equal(body.innerHTML,'');
});

test('only the owner report checks GitSteam Stars, preserves counts on errors and discards late responses',async()=>{
  for (const english of [false,true]) {
    const handlers={},status={},body={replaceChildren(){this.innerHTML=''},querySelector(){return null}};
    const panel={open:true,isConnected:true,querySelector:q=>q==='[data-origin-body]'?body:status,
      addEventListener:(name,fn)=>{handlers[name]=fn}};
    const d=dashboard(english,panel);
    const show=n=>handlers.click({target:{closest:()=>({dataset:{originPage:String(n)}})}});
    const locations={total:5,unrecorded:1,starCheck:{state:'due',checkedAt:null},
      countries:[{country:'Japan',count:4,github:2,linked:3,starred:null,backfilled:1}]};
    const verified={...locations,starCheck:{state:'fresh',checkedAt:'2026-12-28T12:25:00+08:00'},
      countries:[{...locations.countries[0],starred:2}]};
    d.pending.shift().resolve(sample());
    await settle();
    assert.equal(d.pending.length,0);
    handlers.toggle();
    d.pending.shift().resolve(structuredClone(locations));
    await settle();
    assert.match(body.innerHTML,english?/3 unverified/:/待核实 3 人/);
    assert.equal(d.pending[0].path,'/api/discovery/registrations/stars');
    assert.deepEqual(JSON.parse(d.pending[0].options.body),{});
    assert.equal(d.pending[0].options.method,'POST');
    d.pending.shift().resolve(verified);
    await settle();
    assert.match(body.innerHTML,english?/Starred\?/:/是否点 Star/);
    assert.match(body.innerHTML.replace(/<[^>]*>/g,''),english?/2 starred 1 not starred 1 unlinked/:/已点 Star 2 人 未点 Star 1 人 未绑定 GitHub 1 人/);
    assert.match(body.innerHTML,/12:25/);
    show(1);
    d.pending.shift().resolve({...verified,records:['yes','no','unlinked','unknown'].map((gitsteamStar,i)=>
      ({gitsteamStar,member:i,name:'test',country:'Japan',created:'2026-12-19',method:'local'}))});
    await settle();
    assert.match(body.innerHTML,english?/GitHub not linked/:/未绑定 GitHub/);
    assert.match(body.innerHTML,english?/Unverified/:/待核实/);
    assert.match(body.innerHTML,english?/Not starred/:/未点 Star/);
    assert.match(body.innerHTML,english?/>Starred<|>Starred\?/:/>已点 Star</);
    show(0);
    await settle();
    assert.match(body.innerHTML,/12:25/);
    assert.equal(d.pending.length,0);
    for(const late of [false,true]){
      panel.open=false;handlers.toggle();panel.open=true;handlers.toggle();
      d.pending.shift().resolve(structuredClone(locations));await settle();
      if (late) {panel.open=false;handlers.toggle();}
      d.pending.shift().reject({status:503});await settle();
      if(late) assert.equal(body.innerHTML,'');
      else {
        assert.match(body.innerHTML,/Japan/);
        assert.match(body.innerHTML,english?/Reopen this section later/:/稍后重新展开注册地区/);
      }
    }
  }
});

test('Star reminder outcomes use distinct confirmed Stars over displays, independent of site Stars and clicks',async()=>{
  for(const english of [false,true]){
    const view=dashboard(english), data=sample();
    const row={total:164, pending:162, unconfirmed:2, skipped:0, shown:0, clicked:0, starred:0, checkedAt:null};
    view.pending.shift().resolve({...data,starReminder:row});
    await settle();
    assert.match(view.output.innerHTML,english?/No confirmed displays/:/还没有确认显示的弹窗/);
    assert.match(view.output.innerHTML,english?/2 unconfirmed/:/显示未确认 2 人/);
    assert.match(view.output.innerHTML,/<dd>—<\/dd>/);
    view.refresh();
    view.pending.shift().resolve({...data,starReminder:{...row,shown:8,clicked:5,starred:3,pending:153,
      skipped:1,delayed:true,checkedAt:'2026-12-17T12:30:02+08:00'}});
    await settle();
    assert.match(view.output.innerHTML,/<dd>37.5%<\/dd>/);
    assert.match(view.output.innerHTML,english?/verification is delayed/:/核对延迟/);
    assert.ok(view.output.innerHTML.includes('2026-12-17 12:30'));
    assert.match(view.output.innerHTML,english?/1 skipped/:/已点星跳过 1 人/);
  }
});
