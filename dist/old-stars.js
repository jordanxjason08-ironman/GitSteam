(async () => {
  'use strict';
  const t = globalThis.ATLAS_I18N?.t || (zh => zh);
  const note = document.getElementById('old-note');
  const list = document.getElementById('old-projects');
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem('atlas-favorites-v2') || '[]');
    if (!Array.isArray(saved)) return;
  } catch {
    note.textContent = t('无法读取本机 Star。请允许本站使用浏览器存储后刷新，原记录未更改。', 'Could not read local Stars. Allow browser storage and refresh. Your Stars are unchanged.');
    return;
  }
  const ids = [...new Set(saved.filter(id => typeof id === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(id)))];
  if (!ids.length) {
    note.textContent = t('这个浏览器里没有旧网址的本机 Star。用账号保存的项目，登录新网址后就能看到。', 'No Stars from the old site were found in this browser. Sign in to GitSteam for Stars saved to your account.');
    return;
  }
  note.textContent = t('打开项目后，在新网址再点一次 Star 即可保存。这里的记录会保留。', 'Open a project and star it again on GitSteam. Your Stars here will be kept.');
  const links = new Map();
  for (const id of ids) {
    const item = document.createElement('li');
    const link = document.createElement('a');
    link.href = 'https://gitsteam.51winwin.com/#' + id;
    link.textContent = id;
    item.append(link);
    list.append(item);
    links.set(id,link);
  }
  try {
    const response = await fetch('/api/catalog',{credentials:'omit',signal:AbortSignal.timeout(5000)});
    if (!response.ok) return;
    for (const {id,name} of (await response.json()).projects) {
      if (links.has(id)) links.get(id).textContent = name;
    }
  } catch { /* Project IDs remain usable when the public directory is unavailable. */ }
})();
