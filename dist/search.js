(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.ATLAS_SEARCH = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  // Each route pairs a way of using the project with its verified platforms.
  // A web demo does not imply a native build, and a screenshot is not a demo.
  const online = ['online','web'], desktop = ['install','windows','mac','linux'];
  const setup = ['setup'], code = ['code'], hardware = ['hardware'], reading = ['reading','web'];
  const profiles = {
    kurocat: [['companion'],online,[...desktop,'android']],
    'g1-racer': [['robotics','games'],online],
    'aora-bot': [['companion','agents'],online],
    clawra: [['companion','images'],setup],
    stackchan: [['robotics','companion'],hardware],
    mirofish: [['agents','learning'],setup],
    anatomy: [['learning','animation'],online],
    aetherviz: [['learning','modeling'],setup],
    openmaic: [['learning','agents'],online,setup],
    cowart: [['images','productivity'],online],
    'image-blaster': [['images','modeling'],setup],
    'camera-to-blender': [['modeling'],setup],
    earshot: [['music'],online,code],
    'geo-sleuth': [['agents','learning'],setup],
    'joyai-echo': [['animation','music'],setup],
    ruview: [['robotics'],hardware,setup],
    'gh-repo-1491146784': [['animation','companion'],setup],
    'gh-repo-1163370881': [['images','animation'],online,code],
    'gh-repo-258967860': [['images'],online],
    'gh-repo-763195774': [['games','coding'],online,code],
    'gh-repo-1116340113': [['coding','animation'],['code','mac','ios','windows','linux','android','web']],
    'gh-repo-1325479147': [['music','animation','modeling'],desktop],
    'gh-repo-86194218': [['images','animation','coding'],online,code],
    'gh-repo-451809672': [['images','coding','animation'],code],
    'gh-repo-1188214809': [['music','coding'],online,code],
    'gh-repo-1226875602': [['agents','productivity'],setup],
    'gh-repo-887923487': [['coding','productivity'],online,code],
    'gh-repo-122222767': [['coding','images','animation'],code],
    'gh-repo-361553015': [['games','modeling'],['code','web']],
    'gh-repo-1122612880': [['games','coding'],code],
    'gh-repo-510787453': [['coding','learning'],online,code],
    'gh-repo-1477426819': [['modeling','animation','agents'],code],
    'gh-repo-1422602820': [['music','coding'],online,['install','windows','mac']],
    'gh-repo-1443860362': [['resources','learning'],reading],
    'gh-repo-13586541': [['music','animation'],desktop],
    'gh-repo-723118257': [['images','animation'],online],
    'gh-repo-1382388131': [['games','learning']],
    'gh-repo-1276131924': [['images','animation','productivity'],online,['install','mac','ios']],
    'gh-repo-8424040': [['coding','learning','images'],online,['code','web']],
    'gh-repo-1497050842': [['agents','productivity'],desktop],
    'gh-repo-868544226': [['music','animation'],online],
    'gh-repo-1099326996': [['images','coding'],code],
    'gh-repo-1249530755': [['agents','animation'],setup],
    'gh-repo-81895167': [['images','coding'],online,['code','web']],
    'gh-repo-1497162284': [['images','modeling'],online],
    'gh-repo-1245060445': [['animation','coding','music'],['code','mac','ios']],
    'gh-repo-1498647252': [['resources','productivity'],online,setup],
    'gh-repo-1444262544': [['resources','animation','coding'],reading],
    'gh-repo-16519400': [['music','coding'],code],
    'gh-repo-1497566839': [['agents','productivity'],setup],
    'gh-repo-1453991718': [['coding','animation'],online,code],
    'gh-repo-1415614792': [['animation','music'],desktop],
    'gh-repo-1502028518': [['modeling','games'],online],
    'gh-repo-1391835152': [['resources','animation','agents'],reading]
  };
  const topics = {
    companion: ['desktop-pet','virtual-pet','ai-companion'],
    images: ['2d-graphics','graphic-design','image-generation','image-editing','generative-art'],
    animation: ['animation','motion-graphics','video-editing','video-generation','visual-effects'],
    music: ['audio','music','audio-visual','audio-reactive','algorave','sound-design'],
    modeling: ['3d','3d-modeling','threejs','blender'],
    games: ['game-engine','game-development','gamedev','2d-game','game'],
    productivity: ['productivity','automation'], agents: ['ai-agent','ai-agents','agentic-ai','agent-skills','mcp'],
    learning: ['education','learning','tutorial'], robotics: ['robotics','hardware','robot'],
    coding: ['creative-coding','live-coding','developer-tools'], resources: ['awesome','awesome-list']
  };
  function classify(project) {
    if (Object.hasOwn(profiles,project.id)) {
      const [uses,...routes] = profiles[project.id];
      return {uses, routes};
    }
    // New additions use explicit topics until reviewed. Do not infer installability from links.
    const tags = new Set((project.tags || []).map(tag=>String(tag).toLowerCase()));
    const uses = Object.keys(topics).filter(key=>topics[key].some(tag=>tags.has(tag)));
    const fallback = {companions:'companion',learning:'learning',agents:'agents'};
    if (!uses.length) uses.push(Object.hasOwn(fallback,project.category)?fallback[project.category]:'other');
    return {uses,routes:[]};
  }
  function matchesFilters({uses,routes}, {purpose,method,platform}) {
    if (purpose.size && !uses.some(key=>purpose.has(key))) return false;
    if (!method.size && !platform.size) return true;
    return routes.some(([how,...devices])=>
      (!method.size || method.has(how)) && (!platform.size || devices.some(device=>platform.has(device))));
  }

  const groups = [
    ['桌宠', 'mascota de escritorio', 'mascota virtual', 'gato de escritorio', 'gatito', 'デスクトップマスコット', 'デスクトップペット', '猫', '데스크톱펫', '데스크탑펫', '고양이', '桌面宠物', '电子宠物', '桌面小猫', 'desktop pet', 'virtual pet', 'kurocat'],
    ['ai陪伴', 'compañero de IA', 'compañera virtual', 'AIパートナー', 'AIキャラクター', 'AI친구', 'AI동반자', 'ai伴侣', '虚拟伴侣', 'ai恋人', 'ai女友', '聊天伴侣', 'girlfriend', 'clawra', 'aora bot'],
    ['画布', 'lienzo infinito', 'pizarra virtual', 'pizarrón', 'キャンバス', 'ホワイトボード', '캔버스', '화이트보드', '画板', '白板', '无限画布', 'canvas', 'whiteboard', 'cowart'],
    ['生图', 'generador de imágenes', 'texto a imagen', '画像生成', '生成AI', '이미지생성', '文生图', '图片生成', '图像生成', 'image generation', 'image generator', 'image blaster'],
    ['音效', 'efectos de sonido', 'generador de sonidos', '効果音', 'サウンド', '효과음', '사운드', '声音生成', '生成声音', '音效创作', 'sound effects', 'sound generation', 'earshot'],
    ['语音', 'texto a voz', 'síntesis de voz', '音声合成', '読み上げ', '음성합성', '说话', '配音', '声音克隆', 'text to speech', 'tts', 'joyai echo'],
    ['动捕', 'captura de movimiento', 'foto a 3d', 'celular a blender', 'móvil a blender', 'モーションキャプチャ', '모션캡처', '动作捕捉', '动作采集', 'motion capture', 'mocap', 'camera to blender'],
    ['原理演示', 'modelo interactivo', 'simulador de física', '体験学習', '仕組み', '원리', '체험학습', '交互学习', '交互原理', '原理图解', '物理演示', 'anatomy', 'aetherviz'],
    ['课堂', 'aula virtual', 'aula interactiva', 'educación', '授業', '教育', '수업', '교육', '上课', '教学', '教师', '互动课堂', 'education', 'openmaic'],
    ['多智能体', 'multiagente', 'agentes de IA', 'マルチエージェント', '다중에이전트', '多agent', '多角色模拟', '群体模拟', '舆论模拟', 'multi agent', 'mirofish'],
    ['机器人', 'robótica', 'robot de escritorio', 'ロボット', '로봇', '桌面机器人', '硬件', 'robot', 'robotics', 'stackchan', 'g1 racer'],
    ['空间感知', 'detección por wifi', '空間センシング', '공간감지', '人体感知', 'wifi感知', 'wifi sensing', 'ruview'],
    ['地理', 'geolocalización', 'ubicación de fotos', '撮影場所', '地理', '촬영장소', '猜位置', '地点识别', 'geolocation', 'geo sleuth'],
    ['开源', 'código abierto', 'software libre', 'オープンソース', '오픈소스', 'open source']
  ];
  const normalize = value => String(value || '').normalize('NFKC').normalize('NFKD')
    .replace(/\p{M}/gu, '').toLocaleLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const compact = value => normalize(value).replace(/\s+/g, '');
  const aliases = groups.map(group => group.map(normalize));

  function distance(a, b, limit) {
    if (Math.abs(a.length - b.length) > limit) return limit + 1;
    let previous = Array.from({length: b.length + 1}, (_, index) => index);
    for (let i = 1; i <= a.length; i++) {
      const current = [i];
      for (let j = 1; j <= b.length; j++) {
        current[j] = Math.min(current[j - 1] + 1, previous[j] + 1,
          previous[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      }
      if (Math.min.apply(null, current) > limit) return limit + 1;
      previous = current;
    }
    return previous[b.length];
  }

  function fields(project) {
    const values = [
      [project.name, 100],
      [project.id, 90],
      [Array.isArray(project.tags) ? project.tags.join(' ') : '', 78],
      [project.subtitle, 76],
      [project.subtitleOriginal, 74],
      [project.searchZh, 58],
      [Array.isArray(project.searchTerms) ? project.searchTerms.join(' ') : '', 75],
      [[project.overview, project.watch, project.learn, ...(project.steps || [])].join(' '), 48],
      [[...(project.guide?.features || []), ...(project.guide?.requirements || [])].join(' '), 48],
      [Object.values(project.guide?.originals || {}).flat().join(' '), 46],
      [project.category, 45]
    ].map(([text, weight]) => ({text: normalize(text), weight}));
    const base = values.map(value => value.text).join(' ');
    const extra = aliases.filter(group => group.some(word =>
      word.length > 1 && compact(base).includes(compact(word)))).flat();
    values.push({text: extra.join(' '), weight: 65});
    return values;
  }

  function termMatch(term, values) {
    const needle = compact(term);
    let best = {score: 0, match: 'keyword'};
    for (const value of values) {
      if (value.text.includes(term) || compact(value.text).includes(needle)) {
        if (value.weight > best.score) best = {score: value.weight, match: 'keyword'};
      }
    }
    if (best.score) return best;
    if (!/^[a-z0-9]{4,24}$/.test(needle)) return best;
    for (const value of values.filter(value => value.weight >= 65)) {
      for (const word of value.text.split(/\s+/)) {
        if (!/^[a-z0-9]{4,24}$/.test(word)) continue;
        const limit = Math.max(word.length, needle.length) >= 6 ? 2 : 1;
        const edits = distance(needle, word, limit);
        if (edits > limit || 1 - edits / Math.max(word.length, needle.length) < 0.70) continue;
        const score = Math.round(value.weight * (edits === 1 ? 0.72 : 0.53));
        if (score > best.score) best = {score, match: 'typo'};
      }
    }
    return best;
  }

  function rank(projects, input) {
    const query = normalize(String(input || '').slice(0, 160));
    if (!query) return projects.map(project => ({project, score: 0, match: 'all'}));
    const terms = query.split(/\s+/).filter(Boolean);
    const entireAlias = aliases.find(group => group.some(word => compact(word) === compact(query)));
    return projects.map((project, index) => {
      const values = fields(project);
      const name = compact(project.name);
      if (name && name === compact(query)) return {project, score: 150, match: 'exact', index};
      let matches;
      if (entireAlias) {
        const alternatives = entireAlias.map(term => termMatch(term, values));
        matches = [alternatives.sort((a, b) => b.score - a.score)[0]];
      } else {
        matches = terms.map(term => termMatch(term, values));
      }
      if (matches.some(match => !match.score)) return null;
      const score = matches.reduce((sum, match) => sum + match.score, 0) / matches.length;
      return {project, score, match: matches.some(match => match.match === 'typo') ? 'typo' : 'keyword', index};
    }).filter(Boolean).sort((a, b) => b.score - a.score || a.index - b.index);
  }

  return {normalize, classify, matchesFilters, rank, search: (projects, input) => rank(projects, input).map(hit => hit.project)};
});
