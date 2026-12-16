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

function discovery(projects) {
  const state = {ready:false, catalogVersion:null};
  const window = {ATLAS_PROJECTS:projects, ATLAS_CATALOG:{state}};
  const document = {body:{classList:{remove(){}}},querySelectorAll:()=>[],querySelector:()=>null};
  vm.runInNewContext(source, {window, document, URL});
  const node = {querySelector:()=>null};
  const render = route => {
    window.ATLAS_DISCOVERY.render(node,route);
    return node.innerHTML;
  };
  return {render, state, document, openingMedia:window.ATLAS_DISCOVERY.openingMedia,originals:window.ATLAS_DISCOVERY.originals};
}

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

test('first visit keeps the chosen film during loading, then opens that exact demo from live data', () => {
  const projects = [cat];
  const {render, state, openingMedia} = discovery(projects);
  const early = render();
  assert.match(early, /aria-busy="true"[^>]*data-feature="candela"/);
  assert.match(early, /vibe-puppet\/main\/docs\/media\/candela\.jpg/);
  assert.doesNotMatch(early, /data-save=|项演示|KuroCat/);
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
