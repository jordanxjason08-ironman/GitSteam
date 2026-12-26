import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const search = require('../dist/search.js');
const scope = {window: {}};
vm.runInNewContext(fs.readFileSync(new URL('../dist/projects.js', import.meta.url), 'utf8'), scope);
const projects = Array.from(scope.window.ATLAS_PROJECTS);
const ids = query => search.search(projects, query).map(project => project.id);

test('filter groups accept alternatives and require the platform on the same installation route', () => {
  const selected = {purpose:new Set(['companion','music']),method:new Set(['install']),platform:new Set(['windows'])};
  const matches = id => search.matchesFilters(search.classify({id}),selected);
  assert.ok(matches('kurocat'));
  assert.ok(matches('gh-repo-1422602820'));
  assert.ok(!matches('gh-repo-1497050842'));
  selected.method = new Set(['online']);
  assert.ok(!matches('kurocat'));
  selected.platform.add('web');
  assert.ok(matches('kurocat'));
  selected.purpose.clear();
  assert.ok(matches('openmaic'));
  assert.ok(!matches('mirofish'));
  assert.ok(projects.every(p=>search.classify(p).uses.length>0));
});

test('fresh listings use topic evidence without inferring downloads from official links', () => {
  const project = {id:'new',tags:['audio','animation'],liveDemos:[{url:'https://example.org/'}]};
  assert.deepEqual(search.classify(project), {uses:['animation','music'],routes:[]});
  assert.deepEqual(search.classify({id:'constructor',category:'creation'}),{uses:['other'],routes:[]});
  assert.ok(search.matchesFilters(search.classify({id:'new'}),{purpose:new Set(),method:new Set(),platform:new Set()}));
});

test('names tolerate case, full-width characters, spaces and punctuation', () => {
  for (const query of ['MIROFISH', 'Miro Fish', 'ｍｉｒｏｆｉｓｈ', 'miro-fish']) {
    assert.equal(ids(query)[0], 'mirofish', query);
  }
});
test('common spelling mistakes return the intended project first', () => {
  assert.equal(ids('kurcat')[0], 'kurocat');
  assert.equal(ids('mirofsh')[0], 'mirofish');
  assert.equal(ids('blendr')[0], 'camera-to-blender');
});
test('Chinese use cases and synonyms find concrete relevant projects', () => {
  assert.ok(ids('桌宠').includes('kurocat'));
  assert.ok(ids('生成声音').includes('earshot'));
  assert.ok(ids('动捕').includes('camera-to-blender'));
  assert.ok(ids('多智能体').includes('mirofish'));
  assert.ok(ids('无限画布').includes('cowart'));
});
test('unrelated and multi-word queries do not return everything', () => {
  assert.equal(ids('完全不存在的项目 xyzabc').length, 0);
  assert.equal(ids('mirofish keyboard toaster').length, 0);
  assert.equal(ids('supercalifragilisticexpialidocious').length, 0);
});
test('empty search preserves the supplied order and does not modify input', () => {
  assert.deepEqual(ids(''), projects.map(project => project.id));
  const original = projects.map(project => project.id);
  search.rank(projects, '桌宠');
  assert.deepEqual(projects.map(project => project.id), original);
});
test('new catalog items are searchable immediately without a fixed project list', () => {
  const item = {id: 'gh-fixture', name: 'Puppet Studio', subtitle: '交互式角色创作工具',
    tags: ['creative coding'], category: 'creation', searchTerms: ['虚拟角色'], steps: []};
  assert.equal(search.search([...projects, item], 'puppett')[0].id, item.id);
  assert.equal(search.search([...projects, item], '虚拟角色')[0].id, item.id);
});

test('Chinese display and the original English description both remain searchable', () => {
  const item = {id:'translated',name:'Puppet Studio',subtitle:'让角色跟随说话内容做出口型',
    subtitleOriginal:'An interactive character with real lip-sync',tags:[],steps:[]};
  assert.equal(search.search([item],'口型')[0].id,item.id);
  assert.equal(search.search([item],'lip-sync')[0].id,item.id);
});

test('guide features, original notes and requirements can all be searched', () => {
  const item={id:'demo',name:'Paint',tags:[],steps:[],
    guide:{features:['音符高亮'],requirements:['双声道'],originals:{features:['track cursors']}}};
  for (const term of ['音符高亮','双声道','cursors']) assert.equal(search.search([item],term)[0].id,'demo');
});
