import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = name => fs.readFileSync(new URL('../dist/' + name, import.meta.url), 'utf8');
const scripts = Object.fromEntries(['catalog.js', 'updates.js', 'app.js'].map(name => [name, source(name)]));
const settle = () => new Promise(resolve => setImmediate(resolve));

class Events {
  listeners = new Map();
  addEventListener(type, listener, options = {}) {
    const list = this.listeners.get(type) || [];
    list.push({listener, once: options.once});
    this.listeners.set(type, list);
  }
  dispatchEvent(event) {
    event.target ||= this;
    for (const entry of [...this.listeners.get(event.type) || []]) {
      entry.listener(event);
      if (entry.once) this.listeners.set(event.type, this.listeners.get(event.type).filter(item => item !== entry));
    }
    return true;
  }
}

// A small DOM fixture for routing and input lifetime only. It deliberately
// replaces child nodes on innerHTML writes, so a settings remount loses identity.
// Layout, real media playback and browser parsing belong to the browser checks.
class Element extends Events {
  constructor(tagName = 'div', attributes = {}) {
    super();
    this.tagName = tagName;
    this.attributes = attributes;
    this.id = attributes.id || '';
    this.value = attributes.value || '';
    this.style = {};
    this.dataset = Object.fromEntries(Object.entries(attributes).filter(([name]) => name.startsWith('data-'))
      .map(([name, value]) => [name.slice(5).replace(/-([a-z])/g, (_, char) => char.toUpperCase()), value]));
    this.isConnected = true;
    this.children = [];
    this.htmlWrites = 0;
    this.textContent = '';
    this.classList = {add() {}, remove() {}, toggle() {}};
  }
  set innerHTML(value) {
    for (const child of this.descendants()) child.isConnected = false;
    this.markup = value;
    this.htmlWrites++;
    this.children = [];
    const stack = [this], voidTags = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr']);
    for (const match of value.matchAll(/<(\/?)([a-z][a-z0-9-]*)\b([^>]*)>/gi)) {
      const tag = match[2].toLowerCase();
      if (match[1]) {
        const index = stack.findLastIndex(node => node !== this && node.tagName === tag);
        if (index !== -1) stack.length = index;
        continue;
      }
      const attributes = {};
      for (const item of match[3].matchAll(/([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g)) {
        attributes[item[1]] = item[2] ?? item[3] ?? item[4] ?? '';
      }
      const child = new Element(tag, attributes);
      child.parentElement = stack.at(-1);
      child.parentElement.children.push(child);
      if (!voidTags.has(tag) && !match[3].trimEnd().endsWith('/')) stack.push(child);
    }
  }
  get innerHTML() { return this.markup || ''; }
  *descendants() {
    for (const child of this.children) { yield child; yield* child.descendants(); }
  }
  matches(selector) {
    if (selector.startsWith('#')) return this.id === selector.slice(1);
    if (selector.startsWith('.')) return (this.attributes.class || '').split(/\s+/).includes(selector.slice(1));
    const attribute = selector.match(/^\[([^=\]]+)(?:="([^"]*)")?\]$/);
    if (attribute) return Object.hasOwn(this.attributes, attribute[1]) &&
      (attribute[2] === undefined || this.attributes[attribute[1]] === attribute[2]);
    return this.tagName === selector;
  }
  querySelectorAll(selector) {
    return [...this.descendants()].filter(node => selector.split(',').some(part => node.matches(part.trim())));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  closest(selector) { return this.matches(selector) ? this : this.parentElement?.closest(selector) || null; }
  setAttribute(name, value) { this.attributes[name] = value; }
  removeAttribute(name) { delete this.attributes[name]; }
  focus() { this.focused = true; }
}

const project = (id, name) => ({id, name, subtitle: name + ' 的具体用途', tags: [], steps: [],
  watch: '', learn: '', media: [], liveDemos: [], sources: [],
  repo: 'https://github.com/studio/' + id, readme: 'https://github.com/studio/' + id});
const seed = () => project('seed', 'Seed project');
const added = () => project('gh-202', 'Discovered project');
const catalog = (projects = [seed()], catalogVersion = 1) => ({projects, repositories: {}, catalogVersion,
  checkedAt: '2026-12-11T00:00:00Z'});
const status = changes => ({settings: {cadence: 'weekly', threshold: 70, maxRepos: 8},
  activeJob: null, lastJob: null, lastRunAt: null, nextRunAt: '2026-12-18T00:00:00Z',
  catalogVersion: 1, modelConfigured: false, ...changes});

function harness({hash = '#gh-202', updates = false, app = true, mobile = false} = {}) {
  const document = new Element('document');
  document.body = new Element('body');
  document.children.push(document.body);
  for (const id of ['project-content', 'project-nav', 'visit-progress', 'announcer', 'lightbox',
    'project-search', 'nav-empty', 'menu-toggle', 'close-menu', 'nav-backdrop', 'sidebar',
    'main', 'overview-button', 'lightbox-close', 'lightbox-canvas', 'catalog-summary', 'update-indicator']) {
    document.body.children.push(new Element('div', {id}));
  }
  document.visibilityState = 'visible';
  const window = new Events();
  window.ATLAS_PROJECTS = [seed()];
  window.ATLAS_REPOSITORY_SNAPSHOT = {repositories: {}};
  window.matchMedia = () => ({matches: mobile, addEventListener() {}});
  window.scrollTo = () => {};
  const viewed = [];
  window.ATLAS_DISCOVERY = {init() {}, onProject(item) { viewed.push(item.id); },
    render(node, route) { if (route === 'updates') window.ATLAS_UPDATES.render(node); }};
  const pending = [], requests = [], timers = new Map(), storage = new Map();
  let timerId = 0;
  const context = vm.createContext({window, document, location: new URL('http://localhost/manage' + hash), scrollY: 0,
    URL, Intl, AbortController, TypeError,
    CustomEvent: class { constructor(type, options = {}) { this.type = type; Object.assign(this, options); } },
    localStorage: {getItem(key) { return storage.get(key) ?? null; }, setItem(key, value) { storage.set(key, value); }},
    setTimeout(callback, delay) { timers.set(++timerId, {callback, delay}); return timerId; },
    clearTimeout(id) { timers.delete(id); },
    fetch(path, options) {
      requests.push({path, options});
      return new Promise(resolve => pending.push({path, resolve}));
    }
  });
  vm.runInContext(scripts['catalog.js'], context, {filename: 'dist/catalog.js'});
  if (updates) vm.runInContext(scripts['updates.js'], context, {filename: 'dist/updates.js'});
  if (app) vm.runInContext(scripts['app.js'], context, {filename: 'dist/app.js'});
  document.dispatchEvent({type: 'DOMContentLoaded'});
  return {window, document, context, pending, requests, viewed, storage,
    main: document.querySelector('#project-content'),
    async respond(path, body, code = 200) {
      const index = pending.findIndex(item => item.path === path);
      assert.notEqual(index, -1, 'expected pending request: ' + path);
      const [{resolve}] = pending.splice(index, 1);
      resolve({ok: code >= 200 && code < 300, status: code, async json() { return body; }});
      await settle();
    },
    async tickPoll() {
      const entry = [...timers.entries()].find(([, timer]) => [2500, 60000].includes(timer.delay));
      assert.ok(entry, 'an idle or active status poll must be scheduled');
      timers.delete(entry[0]);
      entry[1].callback();
      await settle();
    }
  };
}

test('public polling uses only catalog version and refreshes without management data', async () => {
  const fixture = harness({hash:'#discover', updates:true});
  await fixture.respond('/api/catalog',catalog());
  await fixture.respond('/api/discovery/status',{catalogVersion:1});
  assert.equal(fixture.pending.length,0);
  await fixture.tickPoll();
  await fixture.respond('/api/discovery/status',{catalogVersion:2});
  await fixture.respond('/api/catalog',catalog([seed(),added()],2));
  assert.equal(fixture.window.ATLAS_PROJECTS.length,2);
  assert.equal(fixture.window.ATLAS_CATALOG.state.status,null);
  assert.ok(fixture.requests.every(r=>['/api/catalog','/api/discovery/status'].includes(r.path)));
});

async function mountedUpdates() {
  const fixture = harness({hash: '#updates', updates: true});
  await fixture.respond('/api/catalog', catalog());
  await fixture.respond('/api/discovery/management', status());
  await fixture.respond('/api/discovery/candidates', {items: []});
  const fields = ['cadence', 'threshold', 'maxRepos', 'repositories'].map(name =>
    fixture.main.querySelector('[name="' + name + '"]'));
  assert.ok(fields.every(Boolean), 'update settings and repository controls are mounted');
  fields[0].value = 'monthly';
  fields[1].value = '83';
  fields[2].value = '5';
  fields[3].value = 'studio/not-yet-submitted';
  return {...fixture, fields, writes: fixture.main.htmlWrites};
}

test('official file suggestions distinguish phones, desktops, universal builds and ZIP files', () => {
  const {device, packagesFor} = harness({app:false}).window.ATLAS_CATALOG;
  assert.equal(device({platform:'MacIntel',maxTouchPoints:5}).system,'iOS');
  assert.equal(device({platform:'Linux armv8l',userAgent:'Android 15'}).system,'Android');
  assert.equal(device({platform:'MacIntel'}).system,'macOS');
  assert.equal(device({platform:'Win32',userAgent:'Win64; x64'}).arch,'x64');
  assert.equal(device({platform:'Linux',userAgent:'CrOS'}).system,'');
  const files = [
    {system:'macOS',arch:'x64',format:'ZIP'}, {system:'macOS',arch:'通用',format:'DMG'},
    {system:'Windows',arch:'ARM64',format:'EXE'}, {system:'Windows',arch:'x64',format:'ZIP'},
    {system:'Windows',arch:'x64',format:'EXE'}, {system:'Linux',arch:'x64',format:'APPIMAGE'}
  ];
  assert.equal(packagesFor(files,'macOS','')[0], files[1]);
  assert.equal(packagesFor(files,'Windows','x64')[0], files[4]);
  assert.equal(packagesFor(files,'Windows','ARM64')[0], files[2]);
  assert.equal(packagesFor(files,'iOS','').length, 0);
});

function assertDraftPreserved(fixture) {
  assert.equal(fixture.main.htmlWrites, fixture.writes, 'catalog refresh must not rebuild the update page');
  ['cadence', 'threshold', 'maxRepos', 'repositories'].forEach((name, index) => {
    assert.equal(fixture.main.querySelector('[name="' + name + '"]'), fixture.fields[index], name + ' node identity');
    assert.equal(fixture.fields[index].isConnected, true, name + ' stays mounted');
  });
  assert.deepEqual(fixture.fields.map(field => field.value), ['monthly', '83', '5', 'studio/not-yet-submitted']);
}

function clickSidebar(fixture, href, options = {}) {
  const link = new Element('a');
  link.href = new URL(href, fixture.context.location).href;
  const icon = new Element('svg');
  icon.parentElement = link;
  const event = {type: 'click', target: icon, button: 0, defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true; }, ...options};
  fixture.document.querySelector('#sidebar').dispatchEvent(event);
  return event.defaultPrevented;
}

test('reselecting latest closes the mobile drawer, restores content and goes to top without a hashchange', () => {
  const fixture = harness({hash:'#latest', mobile:true});
  const {document, window, main} = fixture;
  const toggle = document.querySelector('#menu-toggle');
  toggle.dispatchEvent({type:'click'});
  assert.equal(document.querySelector('#main').inert, true);
  let top;
  window.scrollTo = options => { top = options.top; };
  assert.equal(clickSidebar(fixture,'#latest'), true);
  assert.equal(toggle.attributes['aria-expanded'], 'false');
  assert.equal(document.querySelector('#main').inert, false);
  assert.equal(document.body.style.overflow, '');
  assert.equal(document.querySelector('#nav-backdrop').hidden, true);
  assert.equal(main.focused, true);
  assert.equal(top, 0);
});

test('reselecting a management link preserves drafts, other URLs and modified clicks remain native', async () => {
  const fixture = await mountedUpdates();
  let scrolls = 0;
  fixture.window.scrollTo = () => { scrolls++; };
  fixture.context.scrollY = 400;
  assert.equal(clickSidebar(fixture, '/manage#updates'), true);
  assert.equal(clickSidebar(fixture, '#charts'), false);
  assert.equal(clickSidebar(fixture, '/#updates'), false);
  assert.equal(clickSidebar(fixture, '#updates', {metaKey:true}), false);
  assert.equal(clickSidebar(fixture, '#updates', {button:1}), false);
  assert.equal(scrolls, 1);
  assertDraftPreserved(fixture);
});

test('a cold gh-* deep link waits for the catalog and opens its exact project after arrival', async () => {
  const fixture = harness();
  assert.equal(fixture.context.location.hash, '#gh-202');
  assert.match(fixture.main.innerHTML, /正在读取.*项目/);
  assert.match(fixture.main.innerHTML, /aria-busy="true"/);
  assert.deepEqual(fixture.viewed, [], 'a pending deep link must not render or remember a seed');
  const array = fixture.window.ATLAS_PROJECTS;
  await fixture.respond('/api/catalog', catalog([seed(), added()], 2));
  assert.equal(fixture.window.ATLAS_PROJECTS, array, 'viewer and discovery retain the shared array');
  assert.equal(fixture.context.location.hash, '#gh-202');
  assert.deepEqual(fixture.viewed, ['gh-202']);
  assert.match(fixture.document.title, /^Discovered project/);
  assert.match(fixture.main.innerHTML, /<h1[^>]*>Discovered project<\/h1>/);
  assert.equal(fixture.window.ATLAS_CATALOG.state.ready, true);
});

test('catalog failure retains the deep link, gives a concrete retry, and never substitutes a seed', async () => {
  const fixture = harness();
  const reason = '本机目录暂时无法读取，请检查后台后重试。';
  await fixture.respond('/api/catalog', {error: {code: 'catalog_unavailable', message: reason,
    action: '保留项目地址，重新读取目录。', requestId: 'fixture-request'}}, 503);
  assert.equal(fixture.context.location.hash, '#gh-202');
  assert.deepEqual(fixture.viewed, []);
  assert.match(fixture.main.innerHTML, /暂时无法读取这个项目/);
  assert.ok(fixture.main.innerHTML.includes(reason));
  assert.doesNotMatch(fixture.main.innerHTML, /<h1[^>]*>Seed project<\/h1>/);
  const retry = fixture.main.querySelector('[data-catalog-retry]');
  assert.ok(retry, 'a visible retry control must be present after catalog failure');
  fixture.main.dispatchEvent({type: 'click', target: retry});
  assert.equal(fixture.context.location.hash, '#gh-202');
  assert.match(fixture.main.innerHTML, /aria-busy="true"/);
  await fixture.respond('/api/catalog', catalog([seed(), added()], 2));
  assert.deepEqual(fixture.viewed, ['gh-202']);
  assert.equal(fixture.window.ATLAS_CATALOG.state.catalogError, null);
});

test('a completed job between two null-active polls refreshes the catalog without replacing input drafts', async () => {
  const fixture = await mountedUpdates();
  await fixture.tickPoll();
  await fixture.respond('/api/discovery/management', status({lastRunAt: '2026-12-11T00:01:00Z', catalogVersion: 2,
    lastJob: {id: 'finished-between-polls', state: 'completed', phase: 'completed', done: 1, total: 1,
      counts: {processed: 1, published: 1}, errors: []}}));
  await fixture.respond('/api/catalog', catalog([seed(), added()], 2));
  await fixture.respond('/api/discovery/candidates', {items: []});
  assert.ok(fixture.window.ATLAS_PROJECTS.some(item => item.id === 'gh-202'));
  assert.match(fixture.main.querySelector('#discovery-progress').innerHTML, /更新完成/);
  assertDraftPreserved(fixture);
});

test('catalogVersion changes refresh the catalog even when activeJob and lastRunAt do not change', async () => {
  const fixture = await mountedUpdates();
  await fixture.tickPoll();
  await fixture.respond('/api/discovery/management', status({catalogVersion: 2}));
  await fixture.respond('/api/catalog', catalog([seed(), added()], 2));
  await fixture.respond('/api/discovery/candidates', {items: []});
  assert.ok(fixture.window.ATLAS_PROJECTS.some(item => item.id === 'gh-202'));
  assertDraftPreserved(fixture);
});

test('a failed post-completion catalog refresh is retried on the next idle poll and keeps drafts', async () => {
  const fixture = await mountedUpdates();
  const finished = status({lastRunAt: '2026-12-11T00:01:00Z', catalogVersion: 2});
  await fixture.tickPoll();
  await fixture.respond('/api/discovery/management', finished);
  await fixture.respond('/api/catalog', {error: {code: 'catalog_unavailable',
    message: '目录读取未完成，已保留当前内容。', action: '请稍后重试。'}}, 503);
  assertDraftPreserved(fixture);
  assert.deepEqual(fixture.window.ATLAS_PROJECTS.map(item => item.id), ['seed']);
  await fixture.tickPoll();
  await fixture.respond('/api/discovery/management', finished);
  await fixture.respond('/api/catalog', catalog([seed(), added()], 2));
  await fixture.respond('/api/discovery/candidates', {items: []});
  assert.ok(fixture.window.ATLAS_PROJECTS.some(item => item.id === 'gh-202'));
  assertDraftPreserved(fixture);
});

test('a fresh catalog request waits for an in-flight response and then reads the newer catalog', async () => {
  const fixture = harness({app: false});
  const api = fixture.window.ATLAS_CATALOG;
  const fresh = api.refresh(true);
  await fixture.respond('/api/catalog', catalog());
  assert.equal(fixture.pending.filter(item => item.path === '/api/catalog').length, 1,
    'an explicit fresh read must not reuse the stale in-flight payload');
  await fixture.respond('/api/catalog', catalog([seed(), added()], 2));
  const result = await fresh;
  assert.equal(result.catalogVersion, 2);
  assert.ok(result.projects.some(item => item.id === 'gh-202'));
});

test('repository guide opens in place, escapes excerpts and keeps the original accessible', async () => {
  const fixture = harness();
  const item = {...added(), origin:'github-discovery', watch:'把一段声音变成音符',
    steps:['选择示例曲', '用 <button> 播放'], guide:{mode:'readme',features:['跟随播放位置高亮'],
      requirements:['需要支持音频的浏览器'], originals:{steps:['Pick a demo song']}}};
  await fixture.respond('/api/catalog',catalog([seed(),item]));
  for (const text of ['把一段声音变成音符','选择示例曲','跟随播放位置高亮','需要支持音频的浏览器',
    'Pick a demo song','用 &lt;button&gt; 播放','自动摘自官方 README'])
    assert.ok(fixture.main.innerHTML.includes(text), text);
  assert.doesNotMatch(fixture.main.innerHTML,/玩法笔记待整理|用 <button> 播放|借鉴思路待整理/);
});
