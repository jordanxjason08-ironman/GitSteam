import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const read = file => readFileSync(new URL('../dist/' + file,import.meta.url),'utf8');
const source = read('i18n.js');
function page({region, browser='zh-CN', stored, query='', denied=false, locales=false}={}) {
  const location = new URL('https://gitsteam.51winwin.com/' + query + '#search');
  const root = {dataset:{region}};
  const select = new EventTarget();
  select.append = select.setAttribute = () => {};
  const current = {setAttribute(){}};
  const label = {append(){}};
  const document = {
    documentElement:root,
    createElement: tag => tag === 'select' ? select : current,
    querySelectorAll: q => q === '[data-language]' ? [label] : [],
    getElementById: id => id === 'global-search' ? {value:'桌宠'} : null
  };
  const saved = new Map([['gitsteam-language',stored]]);
  const check = () => { if (denied) throw Error('Storage disabled'); };
  const localStorage = {
    getItem(key){check();return saved.get(key);},
    setItem(key,value){check();saved.set(key,value);},
    removeItem(key){check();saved.delete(key);}
  };
  const history = {replaceState(state,_,href){this.state=state;location.href=href;}};
  let reloaded = false;
  location.reload = () => {reloaded=true;};
  const window = {ATLAS_ACCOUNT:{dialogMode:'register'}};
  const ctx = vm.createContext({document,window,URL,location,navigator:{language:browser},history,localStorage,Option:class{}});
  if (locales) vm.runInContext(read('locales.js'),ctx);
  vm.runInContext(source,ctx);
  return {language:root.lang,choice:select.value,ctx,location,change(value){
    select.value=value;
    select.dispatchEvent(new Event('change'));
    assert.equal(reloaded,true);
    assert.equal(history.state.gitsteamLanguage.query,'桌宠');
    assert.equal(history.state.gitsteamLanguage.dialog,'register');
    return [saved.get('gitsteam-language'),location.search,location.hash];
  }};
}

test('public region overrides browser locale, private addresses use browser locale',()=>{
  assert.equal(page({region:'zh',browser:'en-US'}).language,'zh-CN');
  assert.equal(page({region:'en'}).language,'en');
  assert.equal(page({region:'auto',browser:'zh-HK'}).language,'zh-CN');
  assert.equal(page({region:'auto',browser:'de-DE'}).language,'en');
  assert.equal(page({region:'other',browser:''}).language,'zh-CN');
});
test('explicit links are temporary, saved choice wins over region, auto clears it',()=>{
  assert.equal(page({region:'zh',stored:'en'}).language,'en');
  assert.equal(page({region:'en',stored:'zh',query:'?lang=en'}).language,'en');
  assert.equal(page({region:'zh',stored:'en',query:'?lang=auto'}).language,'zh-CN');
  assert.equal(page({region:'zh',stored:'fr',query:'?lang=unknown'}).choice,'auto');
  assert.deepEqual(page({query:'?lang=zh&ref=home'}).change('en'), ['en','?ref=home','#search']);
  assert.deepEqual(page({region:'zh',stored:'en'}).change('auto'), [undefined,'','#search']);
  assert.deepEqual(page({region:'en',denied:true}).change('zh'), [undefined,'?lang=zh','#search']);
});
test('language switch restores the contact update form without carrying over credentials',()=>{
  const {ctx}=page();
  const opened=[];
  ctx.history.state={gitsteamLanguage:{dialog:'migrate'}};
  ctx.history.replaceState=state=>{ctx.history.state=state;};
  ctx.document.getElementById=id=>({click(){opened.push(id);}});
  ctx.document.addEventListener=(name,callback)=>{if(name==='DOMContentLoaded')callback();};
  vm.runInContext(source,ctx);
  assert.deepEqual(opened,['account-entry','account-migrate']);
  assert.equal(ctx.history.state.gitsteamLanguage,undefined);
});

test('English discovery renders the offline seed, charts, topics and guest pages and keeps Chinese search',()=>{
  const {ctx} = page({region:'en'});
  const {document,window} = ctx;
  document.body = {classList:{remove(){}}};
  document.querySelector = () => null;
  window.ATLAS_CATALOG = {state:{ready:true}};
  for (const file of ['projects.js','repository-snapshot.js','project-en.js','search.js','discovery.js']) vm.runInContext(read(file),ctx);
  assert.ok(window.ATLAS_SEARCH.search(window.ATLAS_PROJECTS,'桌宠').some(p=>p.id==='kurocat'));
  const node={querySelector:()=>null};
  for (const route of ['discover','all','topics','topic/learning','latest','charts','charts/hot','charts/new','saved','search']){
    window.ATLAS_DISCOVERY.render(node,route);
    assert.ok(node.innerHTML.length>30,route);
    assert.doesNotMatch(node.innerHTML,/\p{Script=Han}|undefined/u,route);
  }
});

test('localized URLs override the region and keep the project across language changes',()=>{
  const current = page({query:'en/projects/kurocat',region:'zh',stored:'zh'});
  assert.equal(current.language,'en');
  assert.equal(current.ctx.window.ATLAS_I18N.projectLink('kurocat'),'/en/projects/kurocat');
  current.change('zh');
  assert.equal(current.location.pathname,'/zh/projects/kurocat');
  const regional = page({query:'zh/charts',region:'en'});
  regional.change('auto');
  assert.equal(regional.location.pathname,'/');
});

test('regional defaults, route precedence and format arguments survive language changes',()=>{
  const current = page({region:'ja',browser:'en',locales:true});
  assert.equal(current.language,'ja');
  assert.equal(page({region:'en',browser:'ko-KR',locales:true}).language,'ko');
  const explicit=page({region:'ja',stored:'en',locales:true,query:'ko/projects/kurocat'});
  assert.equal(explicit.language,'ko');
  const {t}=explicit.ctx.window.ATLAS_I18N;
  assert.equal(t('','', 'showing',3,7),'전체 7개 중 3개 표시');
  assert.equal(t('','', 'watchName','KuroCat'),'KuroCat 데모 보기');
  explicit.change('ja');
  assert.equal(explicit.location.pathname,'/ja/projects/kurocat');
  assert.equal(page({locales:true,region:'ko',stored:'ja'}).language,'ja');
  assert.equal(page({locales:true,query:'?lang=__proto__',region:'ko'}).language,'ko');
});

test('Japanese and Korean discovery, local search, routes and stale copy protection',()=>{
  for(const [lang,query,expected] of [['ja','デスクトップマスコット','デモを見る'],['ko','데스크톱 펫','데모 보기']]){
    const {ctx}=page({region:lang,locales:true});
    const {document,window}=ctx;
    document.body={classList:{remove(){}}};
    document.querySelector=()=>null;
    window.ATLAS_CATALOG={state:{ready:true}};
    for(const file of ['projects.js','repository-snapshot.js','project-en.js','search.js','discovery.js']) vm.runInContext(read(file),ctx);
    const locale=window.ATLAS_LOCALES[lang];
    for(const p of window.ATLAS_PROJECTS) {
      assert.equal(p.subtitle,locale.projects[p.id].subtitle);
      assert.ok(p.steps.length>0);
    }
    assert.ok(window.ATLAS_SEARCH.search(window.ATLAS_PROJECTS,query).some(p=>p.id==='kurocat'));
    const node={querySelector:()=>null};
    for (const route of ['discover','all','topics','topic/learning','latest','charts','charts/hot','saved','search']){
      window.ATLAS_DISCOVERY.render(node,route);
      assert.doesNotMatch(node.innerHTML,/undefined|\{\d+\}/);
      if(route==='discover'){
        assert.ok(node.innerHTML.includes(expected));
        assert.ok(node.innerHTML.includes('/'+lang+'/topic/companions'));
      }
    }
    const [id,note]=Object.entries(locale.projects).find(([,p])=>p.revision);
    const p={id,repo:note.repo,guide:{mode:'readme',readmeSha256:'changed'},subtitle:'New source',media:[],steps:[],tags:[]};
    window.ATLAS_LOCALIZE_PROJECTS([p]);
    assert.equal(p.subtitle,'New source');
  }
});
