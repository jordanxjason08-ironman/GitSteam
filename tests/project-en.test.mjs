import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const scope = vm.createContext({window: {}});
vm.runInContext(read('dist/projects.js'), scope);
vm.runInContext(read('dist/project-en.js'), scope);
const localize = scope.window.ATLAS_PROJECT_EN;
const reviewed = JSON.parse(read('src/project-guides.json'));
const visible = value => JSON.stringify(value, (key, item) => key === 'searchZh' ? undefined : item);
const han = /\p{Script=Han}/u;

test('English covers the offline seed without moving projects, changing media URLs or losing Chinese search terms', () => {
  const source = scope.window.ATLAS_PROJECTS;
  const projects = structuredClone(source);
  const items = [...projects];
  assert.equal(localize(projects), projects);
  for (const [index, project] of projects.entries()) {
    const original = source[index];
    assert.equal(project, items[index]);
    for (const field of ['id', 'name', 'repo', 'readme', 'featuredId']) assert.equal(project[field], original[field]);
    assert.ok(project.searchZh.includes(original.subtitle));
    assert.equal(project.steps.length, original.steps.length);
    assert.ok(project.watch && project.learn && project.subtitle);
    assert.ok(!han.test(visible(project)), project.id);
    for (const key of ['media', 'sources', 'liveDemos']) {
      assert.equal(project[key].length, original[key].length);
      for (const [i, item] of project[key].entries()) {
        const sourceItem = original[key][i];
        for (const field of ['id', 'url', 'sourceUrl', 'poster', 'embedUrl']) assert.equal(item[field], sourceItem[field]);
        assert.ok(item.title && !['Official media', 'Project source', 'Open demo'].includes(item.title), project.id);
        if (key === 'media') assert.ok(item.searchZh.includes(sourceItem.title));
      }
    }
  }
  const once = JSON.stringify(projects);
  localize(projects);
  assert.equal(JSON.stringify(projects), once);
});

test('the reviewed English project guides match the same repositories and keep original descriptions', () => {
  for (const [id, record] of Object.entries(reviewed.projects)) {
    const {repository, subtitle, watch, steps, learn, entry} = record;
    const guide = {mode: 'edited', reviewedAt: record.reviewedAt || reviewed.reviewedAt, entry: structuredClone(entry),
      features: structuredClone(record.features), requirements: structuredClone(record.requirements)};
    const project = {id, repo: 'https://github.com/' + repository, subtitle, watch, steps, learn, guide,
      subtitleOriginal: 'Repository description', tags: ['创作工具', 'creative-coding']};
    localize([project]);
    assert.ok(!han.test(visible(project)), id);
    assert.ok(project.subtitle !== project.subtitleOriginal && project.watch && project.learn, id);
    assert.equal(project.subtitleOriginal, 'Repository description');
    assert.equal(project.steps.length, steps.length, id);
    assert.ok(project.searchZh.includes(watch));
    assert.equal(project.tags.join('|'), 'Creative tools|creative-coding');
    if (entry) {
      assert.equal(guide.entry.url, entry.url);
      assert.ok(guide.entry.title && guide.entry.title !== 'Open project', id);
    }
  }
});

test('a refreshed README restores the upstream excerpts and media titles instead of reusing the old guide', () => {
  const id = 'gh-repo-1422602820';
  const project = {
    id, repo: 'https://github.com/' + reviewed.projects[id].repository, subtitle: '演奏和弦', subtitleOriginal: 'Play a chord',
    watch: '音乐工作台', steps: ['先创建一个文件'], localization: {language: 'zh-CN', pending: 2},
    guide: {mode: 'readme', features: ['录音'], requirements: ['键盘'],
      originals: {watch: 'Music studio', steps: ['Create a file first.'], features: ['Record'], requirements: ['Keyboard']}},
    media: [{title: '示例和弦', titleOriginal: 'A sample chord', displayNote: '官方展示图片'}]
  };
  localize([project]);
  assert.ok(!han.test(visible(project)));
  assert.equal(project.subtitle, 'Play a chord');
  assert.equal(project.watch, 'Music studio');
  assert.equal(project.steps[0], 'Create a file first.');
  assert.equal(project.guide.features[0], 'Record');
  assert.equal(project.guide.requirements[0], 'Keyboard');
  assert.equal(project.guide.originals, undefined);
  assert.equal(project.subtitleOriginal, undefined);
  assert.equal(project.media[0].title, 'A sample chord');
  assert.equal(project.media[0].titleOriginal, undefined);
  assert.match(project.media[0].searchZh, /示例和弦/);
  assert.match(project.searchZh, /录音/);
  assert.equal(project.localization.pending, 0);
});

test('untranslated material stays available as source text without fabricated instructions', () => {
  const project = {id: 'new', subtitle: '剪辑助手', steps: [], watch: '管理素材', guide: {mode: 'readme', features: ['Trim clips', '生成字幕']},
    media: [{title: '加入轨道'}]};
  localize([project]);
  assert.match(project.subtitle, /No English description/);
  assert.equal(project.subtitleOriginal, '剪辑助手');
  assert.equal(project.steps.length, 0);
  assert.equal(project.watch, '');
  assert.equal(project.guide.originals.watch, '管理素材');
  assert.equal(project.media[0].titleOriginal, '加入轨道');
  localize([project]);
  assert.equal(project.guide.features.join(''), 'Trim clips');
  assert.equal(project.guide.originals.features.join(''), '生成字幕');
});

test('candidate evidence retains score, counts, missing documentation and license status', () => {
  const evaluation = {score: 48, decision: 'candidate', reasons: [
    '受众相关度 28/35：创意编程、动画交互。',
    '演示资料 7/25：0 项官方媒体，1 个官方入口。',
    '说明完整度 11/15：README 7086 字，缺少使用说明，有示例或功能说明。',
    '维护情况 0/10：缺少最近代码更新时间。',
    '许可证 0/8：没有明确的可识别许可证。',
    '社区使用 2/7：累计 25 Star，仅作为辅助依据。'
  ], weaknesses: ['未确认许可证，先保留候选，使用前请查看仓库授权说明。']};
  localize([{id: 'candidate', subtitle: 'A new project', evaluation}]);
  assert.equal(evaluation.score, 48);
  assert.equal(evaluation.decision, 'candidate');
  assert.ok(!han.test(visible(evaluation)));
  assert.match(evaluation.reasons[0], /28\/35.*creative coding/);
  assert.match(evaluation.reasons[1], /0 official media items, 1 official link$/);
  assert.match(evaluation.reasons[2], /7086 characters, no usage instructions, examples/);
  assert.match(evaluation.reasons[3], /last code update unknown/);
  assert.match(evaluation.reasons[4], /no recognizable license/);
  assert.match(evaluation.reasons[5], /25 GitHub stars/);
  assert.match(evaluation.weaknesses[0], /Check the repository license/);
});
