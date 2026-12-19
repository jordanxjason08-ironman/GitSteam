(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.ATLAS_SEARCH = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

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
      [[project.watch, project.learn, ...(project.steps || [])].join(' '), 48],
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

  return {normalize, rank, search: (projects, input) => rank(projects, input).map(hit => hit.project)};
});
