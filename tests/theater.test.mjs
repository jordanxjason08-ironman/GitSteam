import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../dist/discovery.js', import.meta.url),'utf8');
const project = (id, name, mediaId = 'cover') => ({
  id, name, subtitle: '介绍', tags: ['创作'], repo: 'https://github.com/example/demo',
  featuredId: 'cover', media: [{id:mediaId, kind:'image', url:'https://example.org/'+id+'.jpg'}]
});
const motion = project('gh-repo-1477426819','motion');
motion.media.push({id:'831b029d67c3',kind:'gif',url:'https://example.org/valley.gif'});
const puppet = project('gh-repo-1491146784','vibe-puppet');
puppet.media.push({id:'d75618b14593',kind:'image',url:'https://example.org/site.jpg'},
  {id:'7327cb1667a4',kind:'gif',url:'https://example.org/candela.gif'});
const cat = project('kurocat','KuroCat','6ead15308f97');

function discovery(projects, en = false, env = {}) {
  const state = {ready:false, catalogVersion:null};
  const window = {ATLAS_PROJECTS:projects, ATLAS_CATALOG:{state}, addEventListener(){}};
  if(en)window.ATLAS_I18N = {lang:'en', t:(_zh,english)=>english};
  const document = {body:{classList:{remove(){}}},querySelectorAll:()=>[],querySelector:()=>null};
  Object.assign(window,env);
  vm.runInNewContext(source, {window, document, URL, navigator:{platform:''},...env});
  const node = {querySelector:()=>null};
  const render = route => {
    window.ATLAS_DISCOVERY.render(node,route);
    return node.innerHTML;
  };
  const {openingMedia, originals, featuredPoster, init, previews} = window.ATLAS_DISCOVERY;
  return {render, state, document, openingMedia, originals, featuredPoster, init, previews};
}

const cached = (m,id) => ({...m,preview:'/previews/'+id.repeat(64)+'.webp',thumbnail:'/previews/'+id.repeat(64)+'-sm.webp'});

test('rising compares fresh daily gains and leaves stale or unmeasured projects out', () => {
  const checkedAt = new Date().toISOString();
  const since = new Date(Date.now()-86400000).toISOString();
  const repositories = {
    small:{stars:1200,rising:{source:'trending',gain:1092,checkedAt}},
    large:{stars:50000,rising:{source:'snapshots',gain:90,since,checkedAt}},
    old:{stars:60000,rising:{source:'trending',gain:3000,checkedAt:since}},
    flat:{stars:120000,rising:{source:'snapshots',gain:0,since,checkedAt}}
  };
  const {render,state} = discovery(Object.keys(repositories).map(key=>project(key,key+'App')),false,
    {ATLAS_REPOSITORY_SNAPSHOT:{repositories}});
  const full = render('charts/rising');
  assert.match(full,/smallApp.*GitHub Trending.*\+1,092.*largeApp.*24 h.*\+90/s);
  assert.doesNotMatch(full,/oldApp|flatApp/);
  assert.match(render('charts'),/查看完整飙升榜/);
  assert.match(render('charts/hot'),/flatApp.*oldApp.*largeApp.*smallApp/s);
  delete repositories.small.rising;
  delete repositories.large.rising;
  assert.match(render('charts/rising'),/正在读取榜单/);
  state.catalogVersion=3;
  assert.match(render('charts'),/暂时没有可核实的增长/);
  state.ready=true;
  state.catalogError=new Error();
  assert.match(render('charts/rising'),/暂时无法读取最新榜单/);
});

test('a new Star count refreshes the open detail without replacing the player and changes the hot ranking', () => {
  const handlers = {}, stats = {dataset:{project:cat.id}};
  const repositories = {
    [cat.id]:{stars:3,checkedAt:'2026-12-17T12:00:00Z'},
    [puppet.id]:{stars:30,checkedAt:'2026-12-17T12:00:00Z'}
  };
  const {document,init,render} = discovery([cat,puppet],false,{
    ATLAS_REPOSITORY_SNAPSHOT:{repositories},
    addEventListener:(name,fn)=>{handlers[name]=fn;}
  });
  const controls = {'#search-key':{}, '#saved-count':{}, '#announcer':{},
    '#global-search':{addEventListener(){}}, '.detail-stats[data-project]':stats};
  document.querySelector = key=>controls[key]||null;
  document.addEventListener = ()=>{};
  init();
  handlers['atlas:catalog-updated']();
  assert.match(stats.innerHTML,/3 GitHub Star.*2026\/12\/17/);
  assert.match(render('charts/hot'),/vibe-puppet.*KuroCat/s);
  repositories[cat.id] = {...repositories[cat.id],stars:1092,starsCheckedAt:'2026-12-27T02:35:00Z'};
  handlers['atlas:catalog-updated']();
  assert.match(stats.innerHTML,/1,092 GitHub Star.*Star 核对 2026\/12\/27/);
  assert.match(render('charts/hot'),/KuroCat.*vibe-puppet/s);
});

test('the first film uses the large local still on phones, cards use thumbnails, and original links stay intact', () => {
  const featured = {...puppet,media:puppet.media.map((m,i)=>cached(m,String(i)))};
  const next = {...motion,media:[motion.media[0],cached(motion.media[1],'a')]};
  const rest = Array.from('bcdef',id=>{const p=project(id,id);p.media[0]=cached(p.media[0],id);return p;});
  const origin = 'https://example.com';
  const {render,state,featuredPoster,openingMedia} = discovery([featured,next,...rest],false,
    {location:{origin},matchMedia:()=>({matches:true})});
  state.featuredIds = [featured.id,next.id];
  state.online = true;
  const [hero,more] = render().split('<section class="more-demos">');
  assert.ok(hero.includes('src="'+featured.media[2].preview+'"'));
  assert.match(hero,/fetchpriority="high"/);
  assert.equal(featuredPoster(featured),origin+featured.media[2].thumbnail);
  assert.equal(openingMedia(featured).url,puppet.media[2].url);
  assert.ok(more.includes(next.media[1].thumbnail));
  assert.equal((more.match(/loading="eager"/g)||[]).length,5);
  assert.match(more,/loading="lazy"[^>]*fetchpriority="low"/);
  const library=render('all');
  assert.ok(library.includes(featured.media[1].thumbnail));
  assert.doesNotMatch(library,/src="https:|candela\.gif|valley\.gif/);
});

test('preview fields accept only local cache names and cannot revive unavailable media', () => {
  const {previews}=discovery([]);
  const item=cached(cat.media[0],'e');
  assert.deepEqual([...previews(item,true)],[item.thumbnail,item.preview]);
  assert.deepEqual([...previews({...item,unavailable:true})],[]);
  for(const value of ['//other.org'+item.preview,'/previews/../x.webp',item.preview+'?v=1','javascript:void(0)']){
    assert.deepEqual([...previews({...item,preview:value,thumbnail:value})],[]);
  }
});

test('a card can use a second cached illustration when the featured original exceeds the preview limit', () => {
  const p=project('a','A');
  p.media.push(cached(project('b','B').media[0],'b'));
  const {render,state}=discovery([p]);
  state.online=true;
  assert.ok(render('all').includes(p.media[1].thumbnail));
});

test('an uncached GIF on a live grid falls back to a still without downloading the animation', () => {
  const {render,state}=discovery([motion]);
  state.online=true;
  const grid=render('all');
  assert.ok(grid.includes(motion.media[0].url));
  assert.doesNotMatch(grid,/valley\.gif/);
  state.online=false;
  assert.match(render('all'),/valley\.gif/);
});

function coverNode(p) {
  const handlers = {};
  return {dataset:{cover:p.id},parentElement:{dataset:{filmMedia:p.featuredId}},
    classList:{toggle(){}},naturalWidth:640,naturalHeight:360,isConnected:true,
    addEventListener:(name,handler)=>{handlers[name]=handler;},emit:name=>handlers[name]()};
}

test('background warming promotes up to eight existing local thumbnails at a time and stops on navigation', async () => {
  const projects=Array.from('abcdef01234',id=>{const p=project(id,id);p.media[0]=cached(p.media[0],id);return p;});
  delete projects[4].media[0].thumbnail;
  delete projects[4].media[0].preview;
  const timers=[],decoded=[];
  const {render,document}=discovery(projects,false,{
    setTimeout:fn=>timers.push(fn),navigator:{connection:{effectiveType:'3g'}}
  });
  const nodes=projects.map(p=>({...coverNode(p),parentElement:{dataset:{}},loading:'lazy',
    getAttribute:()=>p.media[0].thumbnail || p.media[0].url,decode:async()=>decoded.push(p.id)}));
  document.querySelectorAll=selector=>selector==='img[data-cover]'?nodes:[];
  render('all');
  assert.deepEqual(decoded,[]);
  timers.shift()();
  await new Promise(setImmediate);
  assert.deepEqual(decoded,[...'abcdf012']);
  nodes.forEach(node=>{node.isConnected=false;});
  timers.shift()();
  await new Promise(setImmediate);
  assert.deepEqual(decoded,[...'abcdf012']);
  assert.equal(nodes[4].loading,'lazy');
  assert.equal(timers.length,0);
});

test('a failed cached film retries its own frame and original before switching the opening demo', () => {
  const p=project('demo','Demo');
  p.media=[cached(p.media[0],'1'),cached({id:'alt',kind:'image',url:'https://example.org/other.png'},'2')];
  const {render,document,state,openingMedia}=discovery([p]);
  state.featuredIds=[p.id];
  const img=coverNode(p);
  const caption={};
  img.closest=()=>({querySelector:()=>caption});
  document.querySelectorAll=selector=>selector==='img[data-cover]'?[img]:[];
  document.querySelector=selector=>selector==='.cinema img[data-alternate]'?img:null;
  assert.ok(render().includes(p.media[0].preview));
  for(const url of [p.media[0].thumbnail,p.media[0].url,p.media[1].preview]){
    img.emit('error');
    assert.equal(img.src,url);
  }
  img.emit('load');
  assert.equal(openingMedia(p),p.media[1]);
  assert.equal(caption.textContent,p.subtitle);
});

test('a GIF waits for a visible, decoded poster and keeps it on slow networks, reduced motion or decode failure', async () => {
  const p=project('freefall','freefall');
  p.media=[cached({id:'cover',kind:'gif',url:'https://example.org/freefall.gif'},'3')];
  for (const mode of ['play','reduce','save','slow','error']){
    let visible,animated,replacement;
    class IntersectionObserver {
      constructor(handler){visible=()=>handler([{isIntersecting:true}]);}
      observe(){} disconnect(){}
    }
    const {render,document,state}=discovery([p],false,{
      IntersectionObserver, matchMedia:()=>({matches:mode==='reduce'}),
      navigator:{connection:{saveData:mode==='save',effectiveType:mode==='slow'?'3g':'4g'}}
    });
    state.featuredIds=[p.id];
    const img=coverNode(p);
    img.replaceWith=value=>{replacement=value;};
    const frame={dataset:{art:p.id,filmMedia:p.featuredId},querySelector:key=>key.includes('data-ready')?img:null};
    document.querySelectorAll=selector=>selector==='img[data-cover]'?[img]:[];
    document.querySelector=selector=>selector==='.cinema img'?img:selector.includes('data-film-media')?frame:null;
    document.createElement=()=>animated={dataset:{},decode:async()=>{if(mode==='error')throw Error('bad image');}};
    render();
    assert.equal(animated,undefined);
    img.emit('load');
    assert.equal(img.dataset.ready,'true');
    if(!['play','error'].includes(mode)){
      assert.equal(animated,undefined);
      continue;
    }
    assert.equal(animated.src,undefined);
    visible();
    assert.equal(animated.src,p.media[0].url);
    assert.equal(animated.fetchPriority,'low');
    assert.equal(replacement,undefined);
    await animated.onload();
    assert.equal(replacement,mode==='play'?animated:undefined);
  }
});

test('larger originals are scoped to verified sources and explicit author variants', () => {
  const {originals} = discovery([]);
  const url = 'https://raw.githubusercontent.com/flowith-ai/vibe-puppet/main/docs/media/candela.gif';
  assert.equal(originals({url}).video, url.replace('.gif','.mp4'));
  assert.equal(originals({url:url.replace('flowith-ai','unknown')}).video, undefined);
  const image = 'https://raw.githubusercontent.com/igr/gart/main/arts/alien/alien-letters-v1_thumb.png';
  assert.equal(originals({url:image}).image,image.replace('_thumb',''));
  assert.equal(originals({url:image,fullUrl:'javascript:fake()'}).image,image.replace('_thumb',''));
  assert.equal(originals({url:'https://example.org/small.png',fullUrl:'https://example.org/large.png'}).image,'https://example.org/large.png');
});

test('default recommendations demote missing covers at 200, keep 201 and omit archived projects', () => {
  const low = {...project('low','AtBoundary'), media:[]};
  const high = {...project('high','AboveBoundary'), media:[]};
  const poster = project('poster','WithPoster');
  poster.media = [{id:'cover',kind:'video',url:'https://example.org/v.mp4',poster:'https://example.org/p.png'}];
  const archived = {...cat,archived:true};
  const repositories = {low:{stars:200},high:{stars:201},poster:{stars:7},kurocat:{stars:901}};
  const {render,state} = discovery([low,high,poster,archived],false,{ATLAS_REPOSITORY_SNAPSHOT:{repositories}});
  state.catalogVersion = 5;
  state.featuredIds = [archived.id,poster.id];
  assert.match(render(), /<h1>WithPoster.*AboveBoundary.*AtBoundary/s);
  assert.doesNotMatch(render(), /KuroCat/);
  assert.match(render('all'), /AboveBoundary.*WithPoster.*AtBoundary.*KuroCat/s);
  assert.match(render('charts/hot'), /KuroCat.*AboveBoundary.*AtBoundary.*WithPoster/s);
  repositories.low.stars = 202;
  assert.match(render('all'), /AtBoundary.*AboveBoundary/s);
});

test('first visit waits for the live order without flashing the previous first film', () => {
  const projects = [cat];
  const {render, state, openingMedia} = discovery(projects);
  const early = render();
  assert.match(early, /aria-busy="true".*正在读取推荐项目/);
  assert.doesNotMatch(early, /data-feature=|candela|data-save=|项演示|KuroCat/);
  projects.push(motion, puppet, project('new-repo','<New & fresh>'));
  state.catalogVersion = 2;
  const loaded = render();
  assert.match(loaded, /<h1>vibe-puppet<\/h1>/);
  assert.match(loaded, /src="https:\/\/example.org\/candela.gif"/);
  assert.match(loaded, /data-reel="1"[^>]+切换到 motion/);
  assert.doesNotMatch(loaded, /查看 vibe-puppet 的演示/);
  assert.equal(openingMedia(puppet), puppet.media[2]);
  assert.match(loaded, /https:\/\/example.org\/valley.gif/);
  assert.equal(openingMedia(motion), motion.media[1]);
  assert.match(loaded, /3 项演示/);
  assert.doesNotMatch(loaded, /aria-busy|<New & fresh>/);
  assert.match(loaded, /&lt;New &amp; fresh&gt;/);
  assert.equal((loaded.match(/class="discovery-card"/g)||[]).length, 3);
  const library = render('all');
  assert.equal((library.match(/class="discovery-card"/g)||[]).length, 4);
  assert.match(library, /example.org\/site.jpg/);
  assert.doesNotMatch(library, /candela.gif/);

  // A catalog can still contain the project after its spotlight media has been removed.
  projects[2] = {...puppet, media:puppet.media.slice(0,2)};
  assert.match(render(), /<h1>motion<\/h1>/);
  assert.doesNotMatch(render(), /candela.gif/);
});

test('the five live projects keep their published order, names, covers and links', () => {
  const recent = project('gh-repo-123','freefall');
  recent.media.push({id:'official', kind:'gif', url:'https://example.org/hook.gif'});
  recent.featuredId = 'official';
  const projects = [puppet, cat, motion, recent, project('css','css-doodle'), project('extra','Extra')];
  const {render, state, featuredPoster, openingMedia} = discovery(projects);
  state.featuredIds = ['missing', recent.id, 'css', 'css', puppet.id, motion.id, cat.id, 'extra'];
  const html = render();
  const [feature, more] = html.split('<section class="more-demos">');
  assert.match(feature, /<h1>freefall<\/h1>/);
  assert.match(feature, /href="#gh-repo-123" class="hero-button"/);
  assert.equal(featuredPoster(recent), 'https://example.org/hook.gif');
  assert.ok(feature.includes(featuredPoster(recent)));
  assert.equal(openingMedia(recent), recent.media[1]);
  assert.deepEqual(Array.from(feature.matchAll(/aria-label="切换到 ([^"]+)"/g), m=>m[1]),
    ['freefall','css-doodle','vibe-puppet','motion','KuroCat']);
  assert.ok(more.indexOf('css-doodle') < more.indexOf('vibe-puppet'));
  assert.doesNotMatch(more, /freefall/);
  assert.equal((more.match(/class="discovery-card"/g)||[]).length, 5);
});

test('a new order resets the previous selection, ordinary rerenders do not', () => {
  const {render, state, document, init} = discovery([cat, puppet, motion]);
  const feature = {dataset:{feature:'cat'}, querySelectorAll:()=>[], querySelector:()=>({focus(){}})};
  const controls = {'.feature':feature,'.more-demos .recommend-grid':{querySelectorAll:()=>[]},
    '#announcer':{},'#search-key':{},'#saved-count':{},'#global-search':{addEventListener(){}}};
  document.querySelector = key=>controls[key] || null;
  let click;
  document.addEventListener = (type,handler)=>{if(type==='click') click=handler;};
  init();
  state.featuredIds = [cat.id, puppet.id, motion.id];
  assert.match(render(), /<h1>KuroCat<\/h1>/);
  click({target:{closest:()=>({dataset:{step:'1'}})}});
  assert.match(feature.innerHTML, /<h1>vibe-puppet<\/h1>/);
  state.catalogVersion = 3;
  assert.match(render(), /<h1>vibe-puppet<\/h1>/);
  state.featuredIds = [motion.id, puppet.id, cat.id];
  assert.match(render(), /<h1>motion<\/h1>/);
});

test('a missing editorial scene uses that project’s current media and summary', () => {
  const replacement = {...puppet, media:[{...puppet.media[2], unavailable:true}, puppet.media[0]],
    subtitle:'<New & updated>'};
  const {render, state, openingMedia, featuredPoster} = discovery([replacement]);
  state.featuredIds = [puppet.id];
  assert.equal(openingMedia(replacement), puppet.media[0]);
  assert.equal(featuredPoster(replacement), puppet.media[0].url);
  assert.match(render(), /&lt;New &amp; updated&gt;/);
  assert.doesNotMatch(render(), /candela|烛火|<New & updated>/);
});

test('a project with no media links to details without promising a demo', () => {
  const empty = {...project('empty','Look <here> & "there"'), media:[]};
  const {render, state, featuredPoster} = discovery([empty], true);
  state.featuredIds = ['empty'];
  assert.equal(featuredPoster(empty), '');
  const page = render();
  assert.match(page, /Look &lt;here&gt; &amp; &quot;there&quot;/);
  assert.match(page, /No preview available/);
  assert.match(page, /href="#empty" class="hero-button".*View project/);
  assert.doesNotMatch(page, /<img|Watch demo|<here>/);
});

test('offline seeds and a removed feature still yield useful navigation without stale media', () => {
  const projects = [cat];
  const {render, state, openingMedia} = discovery(projects);
  state.ready = true;
  assert.match(render(), /<h1>KuroCat<\/h1>/);
  assert.doesNotMatch(render(), /data-step=|正在读取项目|paper-valley|candela.gif/);
  projects[0] = project(motion.id,'motion');
  assert.equal(openingMedia(projects[0]), undefined);
  assert.match(render(), /查看 motion 的演示/);
  assert.doesNotMatch(render(), /data-feature=|paper-valley/);
});

test('a working alternate cover only overrides the opening demo of its own project', () => {
  const {document, openingMedia} = discovery([motion,cat]);
  document.querySelector = () => ({dataset:{cover:motion.id,alternate:motion.featuredId}});
  assert.equal(openingMedia(motion), motion.media[0]);
  assert.equal(openingMedia(cat), cat.media[0]);
});

test('My Stars separates linked accounts from active sync and offers individual sync for older Stars',()=>{
  for(const english of [false,true]){
    const github={login:'tester',connected:false,syncAvailable:false,synced:[cat.id]};
    const account={user:'tester',ready:true,favorites:[cat.id,motion.id],githubEnabled:true,github};
    const {render}=discovery([cat,motion],english,{ATLAS_ACCOUNT:account});
    const unavailable=render('saved');
    assert.match(unavailable,english?/GitHub sync is unavailable/:/暂未配置 GitHub 同步/);
    assert.doesNotMatch(unavailable,/data-star-account|data-sync=|star-receipt/);
    github.syncAvailable=true;
    const linked=render('saved');
    assert.match(linked,english?/Set up GitHub sync/:/设置 GitHub 同步/);
    assert.doesNotMatch(linked,/data-sync=|star-receipt/);
    github.connected=true;
    const enabled=render('saved');
    assert.match(enabled,/GitHub @tester/);
    assert.doesNotMatch(enabled,/data-star-account|data-sync="kurocat"/);
    assert.match(enabled,english?/Synced to GitHub/:/已同步到 GitHub/);
    assert.ok(enabled.includes('data-sync="'+motion.id+'"'));
    assert.match(enabled,english?/Sync to GitHub/:/同步到 GitHub/);
  }
});

test('a failed renewal keeps the site Star and directs users to retry only that project',async()=>{
  for(const english of [false,true]){
    let attempts=0;
    const account={user:'tester',ready:true,favorites:[],github:{connected:true,synced:[]},
      async save(id,saved){attempts++;assert.equal(id,cat.id);assert.equal(saved,true);return {sync:'retry'};}};
    const {document,init}=discovery([cat],english,{ATLAS_ACCOUNT:account,setTimeout(){},clearTimeout(){}});
    const toast={toggleAttribute(){}};
    const controls={'#announcer':{},'#search-key':{},'#saved-count':{},'#global-search':{addEventListener(){}},'#discovery-toast':toast};
    document.querySelector=key=>controls[key]||null;
    let click;
    document.addEventListener=(type,handler)=>{if(type==='click')click=handler;};
    init();
    const star={dataset:{save:cat.id},setAttribute(){},removeAttribute(){}};
    click({target:{closest:key=>key.includes('[data-save]')?star:null}});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(attempts,1);
    assert.match(toast.textContent,english?/Saved only on GitSteam.*renewed.*Retry this project from My Stars later/:/只存到本站.*暂未续期.*稍后.*我的 Star.*单独同步此项目/);
    assert.equal(controls['#announcer'].textContent,toast.textContent);
  }
});
