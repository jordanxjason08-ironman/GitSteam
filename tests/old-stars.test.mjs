import {test} from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';

const source = readFileSync(new URL('../dist/old-stars.js',import.meta.url),'utf8');
async function render(saved,offline=false){
  const links=[],note={},requests=[];
  const document={
    getElementById:id=>id==='old-note'?note:{append:item=>links.push(item.link)},
    createElement:()=>({append(link){this.link=link;}})
  };
  const localStorage={getItem(key){
    assert.equal(key,'atlas-favorites-v2');
    if(saved===null)throw new Error('blocked');
    return JSON.stringify(saved);
  }};
  async function fetch(path,options){
    requests.push([path,options.credentials]);
    if(offline)throw new Error('offline');
    return {ok:true,json:async()=>({projects:[{id:'kurocat',name:'KuroCat'}]})};
  }
  await vm.runInNewContext(source,{document,localStorage,fetch,AbortSignal});
  return {links,note:note.textContent,requests};
}
test('old host reads only local guest IDs and never sends the list or account cookies',async()=>{
  const {links,requests}=await render(['kurocat','kurocat','gh-repo-22','//bad','invalid?test=1',null]);
  assert.deepEqual(requests,[['/api/catalog','omit']]);
  assert.deepEqual(links.map(a=>[a.textContent,a.href]),[
    ['KuroCat','https://gitsteam.51winwin.com/#kurocat'],
    ['gh-repo-22','https://gitsteam.51winwin.com/#gh-repo-22']
  ]);
});
test('old guest Star links survive catalog errors and distinguish storage denial from an empty list',async()=>{
  const {links}=await render(['cat'],true);
  assert.equal(links[0].href,'https://gitsteam.51winwin.com/#cat');
  assert.match((await render(null)).note,/允许本站使用浏览器存储后刷新/);
  assert.match((await render([])).note,/没有旧网址的本机 Star/);
});
