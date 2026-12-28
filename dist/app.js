(() => {
  'use strict';
  const en = window.ATLAS_I18N?.lang === 'en';
  const t = window.ATLAS_I18N?.t || ((zh) => zh);
  const englishCount = (n, noun) => `${n} ${noun}${n === 1 ? '' : 's'}`;
  const projects = Array.isArray(window.ATLAS_PROJECTS) ? window.ATLAS_PROJECTS : [];
  const $ = (selector, root = document) => root.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const paths = {
    download:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
    play:'<path d="m8 4 13 8-13 8Z"/>',
    image:'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="1.5"/><path d="m3 17 5-5 4 4 4-6 5 7"/>',
    audio:'<path d="M4 10v4m4-7v10m4-14v18m4-14v10m4-7v4"/>',
    search:'<circle cx="10.7" cy="10.7" r="6.7"/><path d="m16 16 4 4"/>',
    link:'<path d="m10 13 4-4m-6 7-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0m0 2 1-1a4 4 0 0 1 6 6l-5 5a4 4 0 0 1-6 0"/>',
    film:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 4v5m8-5v5m-7 4 6 3-6 3Z"/>',
    warning:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4h.01"/>'
  };
  const icon = (name, cls = '') => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.image}</svg>`;
  const safeUrl = value => { try { const u = new URL(value); return ['https:','http:'].includes(u.protocol) ? u.href : ''; } catch { return ''; } };
  // Keep this list in sync with the public frame-src policy. Other demos stay links.
  const frameHosts = new Set(['player.bilibili.com','www.youtube-nocookie.com','skills.wheresryan.sh',
    'ruvnet.github.io','echo-team-joy-future-academy-jd.github.io','leonxlnx.github.io']);
  function canEmbed(value) {
    try {
      const u = new URL(value);
      return u.protocol === 'https:' && !u.port && !u.username && !u.password && frameHosts.has(u.hostname);
    } catch { return false; }
  }
  const labels = en ? {all:'All', video:'Video', image:'Image', gif:'GIF', audio:'Audio'} :
    {all:'全部', video:'视频', image:'图片', gif:'动图', audio:'音频'};
  const i18n = window.ATLAS_I18N;
  if (i18n?.locale?.messages) Object.assign(labels, {
    all:t('全部','All'),video:t('视频','Video'),image:t('图片','Image'),gif:'GIF',audio:t('音频','Audio')
  });
  const filters = en ? {...labels, video:'Videos', image:'Images', gif:'GIFs'} : labels;
  const storageKey = 'creative-atlas-viewed-v1';
  const account = window.ATLAS_ACCOUNT, tabKey = 'atlas-tab-views';
  const viewOwner = () => account?.offline ? false : account?.accountKey || null;
  let visited = new Set(), owner;
  const pendingViews = new Set();
  function loadViews() {
    owner = viewOwner();
    try {
      if (owner) {
        const tab = JSON.parse(sessionStorage.getItem(tabKey) || 'null');
        visited = new Set(tab?.owner === owner ? tab.ids : []);
      } else if (account?.offline) {
        visited = new Set();
      } else {
        if (account) sessionStorage.removeItem(tabKey);
        visited = new Set(JSON.parse(localStorage.getItem(storageKey) || '[]'));
      }
    } catch { visited = new Set(); }
  }
  if (!account || account.ready) loadViews();
  window.ATLAS_VIEWS = () => [...visited].reverse();
  const state = {project: null, current: null, filter:'all', query:'', limit:24, menu:false};
  const main = $('#project-content');
  const nav = $('#project-nav');
  const announcer = $('#announcer');
  const lightbox = $('#lightbox');
  const navLinks = new Map();
  const assetKind = media => media.kind || (media.type === 'embed' ? 'video' : media.type);
  const announce = text => { announcer.textContent = text; };
  function remember(id) {
    if (account && !account.ready) { pendingViews.add(id); return; }
    visited.delete(id); visited.add(id);
    try {
      if (owner) sessionStorage.setItem(tabKey, JSON.stringify({owner,ids:[...visited]}));
      else if (!account?.offline) localStorage.setItem(storageKey, JSON.stringify([...visited]));
    } catch { /* Browsing remains available without storage. */ }
    $('#visit-progress').textContent = `${t('已浏览','Viewed')} ${projects.filter(p => visited.has(p.id)).length} / ${projects.length}`;
  }
  function renderNavigation() {
    navLinks.clear();
    nav.innerHTML = projects.map((p, i) => `<a class="nav-item" href="${esc(window.ATLAS_I18N?.projectLink?.(p.id) || '#'+p.id)}" data-project="${esc(p.id)}" data-search="${esc(`${p.name} ${p.subtitle} ${p.tags.join(' ')}`.toLowerCase())}"><span class="nav-index">${String(i+1).padStart(2,'0')}</span><span>${esc(p.name)}</span><span class="nav-visit" aria-label="${t('已浏览','Viewed')}" ${visited.has(p.id)?'':'hidden'}></span></a>`).join('');
    nav.querySelectorAll('[data-project]').forEach(link => navLinks.set(link.dataset.project, link));
    filterNavigation();
    $('#visit-progress').textContent = `${t('已浏览','Viewed')} ${projects.filter(p => visited.has(p.id)).length} / ${projects.length}`;
  }
  function updateNavigation(id) {
    navLinks.forEach((link, key) => {
      if (key === id) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');
      $('.nav-visit',link).hidden = !visited.has(key);
    });
  }
  function counts(p) {
    return p.media.reduce((acc, m) => { const kind = assetKind(m); acc.all++; acc[kind] = (acc[kind] || 0)+1; return acc; }, {all:0,video:0,image:0,gif:0,audio:0});
  }
  function filtered() {
    if (!state.project) return [];
    const q = state.query.trim().toLocaleLowerCase();
    return state.project.media.filter(m => (state.filter === 'all' || assetKind(m) === state.filter) && (!q || `${m.title} ${m.titleOriginal || ''} ${m.note || ''} ${m.searchZh || ''}`.toLocaleLowerCase().includes(q)));
  }
  let pendingOriginal;
  function cancelOriginal() {
    pendingOriginal?.removeAttribute('src');
    pendingOriginal=null;
  }
  function stopMedia() {
    cancelOriginal();
    window.ATLAS_DISCOVERY?.stopFilm?.();
    document.querySelectorAll('video,audio').forEach(m => { m.pause(); m.removeAttribute('src'); m.load(); });
    document.querySelectorAll('.stage iframe,.live-preview iframe').forEach(m => m.removeAttribute('src'));
  }
  function externalLink(url, title, cls='') { return `<a class="${cls}" href="${esc(safeUrl(url))}" target="_blank" rel="noopener noreferrer">${esc(title)}</a>`; }
  function originalParagraph(text) {
    const lang = /\p{Script=Han}/u.test(text) ? 'zh-CN' : 'en';
    return `<p lang="${lang}">${esc(text)}</p>`;
  }
  function originalText(text, label=t('查看英文原文','View original text')) {
    return text ? `<details class="translation-original"><summary>${esc(label)}</summary>${originalParagraph(text)}</details>` : '';
  }
  function guideDetails(p) {
    const guide = p.guide || {};
    const blocks = [];
    function block(title, body) {
      if (!body) return;
      const heading = blocks.length ? 'h3' : 'h2';
      blocks.push('<section><' + heading + '>' + title + '</' + heading + '><div>' + body + '</div></section>');
    }
    const paragraphs = texts => (texts || []).filter(Boolean).map(s => '<p>' + esc(s) + '</p>').join('');
    if (['edited','readme','editorial'].includes(guide.mode)) {
      block(guide.mode === 'editorial' ? t('项目看点','Overview') : t('能做什么','What it does'), paragraphs([p.watch]));
      block(t('主要功能','Key features'), paragraphs(guide.features));
      block(t('使用条件与限制','Requirements and limitations'), paragraphs(guide.requirements));
      if (p.steps?.length) {
        const items = p.steps.map(s => '<li>' + esc(s) + '</li>').join('');
        block(t('怎么上手','Getting started'), '<ol class="play-steps">' + items + '</ol>');
      }
      if (guide.mode === 'edited') block(t('可以借鉴什么','Ideas to borrow'), paragraphs([p.learn]));
    }
    if (!blocks.length) {
      const media = p.media.find(item => item.id === p.featuredId) || p.media[0];
      if (media?.title && media.title !== p.name && !/^(官方页面封面|图片|视频|演示|Website cover|Official demo|Image|Video|Demo)(\s*\d+)?$/.test(media.title))
        block(t('演示内容','Demo'), paragraphs([media.title]));
      block(t('资料范围','Available information'), '<p>' + t('目前只有仓库简介和项目资料，未能从公开说明中提取具体操作步骤。', 'Only the repository summary and project details are available. We couldn’t find setup steps in the public documentation.') + '</p>');
    }
    const originals = guide.originals;
    if (originals) {
      const texts = [originals.watch, ...(originals.features || []), ...(originals.requirements || []), ...(originals.steps || [])];
      const source = texts.filter(Boolean).map(originalParagraph).join('');
      if (source) blocks.push('<details class="translation-original"><summary>' + t('查看说明原文','View original instructions') + '</summary>' + source + '</details>');
    }
    return blocks.join('');
  }

  function projectSource(p) {
    if (p.origin !== 'github-discovery') return '';
    const g = p.guide || {};
    const edited = g.mode === 'edited' || g.mode === 'editorial';
    const extracted = g.mode === 'readme' && (p.watch || p.steps?.length || g.features?.length || g.requirements?.length);
    const label = g.mode === 'editorial' ? t('本站介绍','Site notes') : edited ? t('根据官方 README 整理','Based on the official README') : extracted ? t('自动摘自官方 README','Extracted from the official README') : t('GitHub 仓库资料','GitHub repository');
    const pending = !en && !i18n?.locale?.messages && p.localization?.pending ? ' · 部分译文准备中' : '';
    const model = !edited && p.evaluation?.mode === 'model' ? t(' · AI 辅助简介',' · AI-assisted summary') : '';
    const media = p.media.length ? '' : t(' · 暂无官方演示',' · No official demo available');
    const reviewed = g.mode === 'edited' && g.reviewedAt ? ' · ' + esc(g.reviewedAt.replace(/-/g, '/')) : '';
    return '<p class="source-note guide-source">' + externalLink(p.readme, label) + reviewed + model + pending + media + '</p>';
  }

  function projectAction(p) {
    if (p.origin === 'github-discovery') {
      const entry = p.guide?.entry;
      if (entry) return externalLink(entry.url, entry.title, 'button');
      return p.liveDemos?.length ? externalLink(p.liveDemos[0].url, t('访问项目网站','Visit website'), 'button') : '';
    }
    return p.liveDemos?.length ? externalLink(p.liveDemos[0].url, t('亲自体验','Try it'), 'button') :
      externalLink(p.readme, t('查看官方说明','Read the docs'), 'button');
  }

  function requestId(error) {
    return error.requestId ? t(' 问题编号 ',' Request ID ') + esc(error.requestId) : '';
  }

  function downloadRepo(p) {
    const repo = /^https:\/\/github\.com\/([a-z0-9-]+\/[a-z0-9_.-]+)\/?$/i.exec(p.repo)?.[1];
    return repo && !['.', '..'].includes(repo.split('/')[1]) ? repo : '';
  }

  function downloadPanel(p) {
    const repo = downloadRepo(p);
    if (!repo || $('#download-dialog')) return;
    const base = 'https://github.com/' + repo;
    const catalog = window.ATLAS_CATALOG;
    const device = catalog.device(navigator);
    const panel = document.createElement('dialog');
    panel.id = 'download-dialog';
    panel.setAttribute('aria-labelledby','download-title');
    panel.innerHTML = '<button type="button" class="icon-button download-close" aria-label="' + t('关闭下载窗口','Close download dialog') + '" autofocus>×</button>' +
      '<h2 id="download-title">' + t('下载 ','Download ') + esc(p.name) + '</h2>' +
      '<p class="release-from">' + t('来自 ','From ') + externalLink(base,repo) + ' · ' + t('无需登录','No sign-in required') +
      '<br>' + t('文件由 GitHub 提供，需能访问其下载服务。','Files are served by GitHub. Its download service must be reachable.') + '</p>' +
      '<button type="button" class="version-switch" aria-expanded="false" aria-controls="version-menu"><strong>' +
      t('最新正式版','Latest stable') + '</strong><span>' + t('所有版本','All versions') + '</span></button>' +
      '<section id="version-menu" hidden><div class="version-list"></div><div class="version-status" role="status"></div></section>' +
      '<div class="release-options"></div><div class="release-assets"></div>' +
      '<div class="source-download"><div><a href="'+base+'/archive/HEAD.zip" download>' + t('下载源码 ZIP','Source code (ZIP)') + '</a>' +
      '<p>' + t('默认分支的源代码，需按项目说明运行。','Source code for the default branch. Follow the project instructions to run it.') + '</p></div></div>' +
      '<div class="release-origin">'+externalLink(base+'/releases',t('在 GitHub 查看发布记录','View releases on GitHub'))+'</div>';
    document.body.append(panel);
    const options = $('.release-options',panel);
    const source = $('.source-download a',panel);
    $('.download-close',panel).onclick = () => panel.close();
    panel.addEventListener('click', event => {
      if (event.target !== panel) return;
      const r = panel.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) panel.close();
    });
    panel.addEventListener('close', () => panel.remove(), {once:true});
    panel.showModal();

    const picker = $('.version-switch',panel), menu = $('#version-menu',panel);
    const versions = $('.version-list',panel), status = $('.version-status',panel);
    const entries = new Map();
    let selected, latestTag, platform = device.system, nextPage = 1, busy = false, partial = false;
    const sizeText = size => size >= 1000000 ? (size/1000000).toFixed(1)+'\u00a0MB' : Math.ceil(size/1000)+'\u00a0KB';
    const fileURL = (tag,name) => base+'/releases/download/'+encodeURIComponent(tag)+'/'+encodeURIComponent(name);
    const fileLink = (tag,name,label) => '<a class="package-link" download href="'+esc(fileURL(tag,name))+'">'+esc(label)+'</a>';
    const fileCount = n => t(n+' 个文件', englishCount(n,'file'), 'releaseFileCount',n);
    const versionLabel = item => item.prerelease ? t('预发布版','Pre-release') :
      item.tag === latestTag ? t('最新正式版','Latest stable') : t('正式版','Stable');
    function validRelease(item) {
      const safeName = name => typeof name === 'string' && name.length <= 255 && name!=='.' && name!=='..' &&
        /^[\p{L}\p{N}_. @()+,=~-]+$/u.test(name);
      const file = f => f && safeName(f.name) && Number.isSafeInteger(f.size) && f.size > 0;
      return item && typeof item.tag==='string' && !item.tag.includes('..') && !item.tag.includes(' ') &&
        item.tag.length<=255 && item.tag.split('/').every(safeName) &&
        Array.isArray(item.packages) && item.packages.every(file) &&
        (item.files === undefined || (Array.isArray(item.files) && item.files.every(file)));
    }
    function expand(open) {
      menu.hidden = !open;
      picker.setAttribute('aria-expanded',String(open));
      $('.version-switch span',panel).textContent = open ? t('收起','Collapse') : t('所有版本','All versions');
    }
    function renderVersions() {
      versions.innerHTML = Array.from(entries.values(), item=>{
        const date = /^\d{4}-\d{2}-\d{2}T/.test(item.publishedAt) ? item.publishedAt.slice(0,10) : '';
        return '<button type="button" data-version="'+esc(item.tag)+'" aria-pressed="'+(selected?.tag===item.tag)+'">'+
          '<span><b>'+esc(item.tag)+'</b><small>'+[date,fileCount(item.files.length)].filter(Boolean).join(' · ')+'</small></span>'+
          '<span>'+versionLabel(item)+'</span></button>';
      }).join('');
    }
    function moreButton(copy) {
      status.innerHTML += '<button class="version-more" type="button">'+copy+'</button>';
      $('button',status).onclick = loadVersions;
    }
    async function loadVersions() {
      if (busy || !nextPage) return;
      busy = true;
      status.textContent = t('正在读取版本…','Loading versions…');
      try {
        const data = await catalog.request('/api/catalog?downloads='+encodeURIComponent(p.id)+'&releasePage='+nextPage);
        if (!panel.open) return;
        if (data.repo !== repo.toLowerCase() || !Array.isArray(data.releases) ||
            !data.releases.every(item=>validRelease(item) && Array.isArray(item.files)) ||
            !(data.nextPage===null || data.nextPage===nextPage+1)) throw new Error();
        const start = entries.size;
        for (const release of data.releases) entries.set(release.tag,release);
        nextPage = data.nextPage;
        partial ||= data.incomplete;
        renderVersions();
        status.textContent = partial ? t('部分版本未能核对，请查看作者发布记录。','Some versions could not be verified. Check the author’s releases.') :
          !entries.size && !nextPage ? t('作者尚未公开发布版本。','The author has not published any releases yet.') : '';
        if (nextPage) moreButton(t('加载更早版本','Load older versions'));
        if (start && !menu.hidden) versions.children[start]?.focus();
      } catch (error) {
        if (!panel.open) return;
        status.innerHTML = '<p>'+t('版本列表暂时不可用。已保留当前选择，请稍后重试。','Versions are unavailable. Your selection is unchanged. Try again later.')+requestId(error)+'</p>';
        moreButton(t('重新查询','Try again'));
      } finally { busy = false; }
    }
    picker.onclick = () => {
      expand(menu.hidden);
      if (menu.hidden) return;
      if (nextPage===1) loadVersions();
      else versions.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:'nearest'});
    };
    versions.onclick = event => {
      const item = entries.get(event.target.closest('[data-version]')?.dataset.version);
      if (!item) return;
      showRelease(item);
      renderVersions();
      expand(false);
      picker.focus();
    };
    panel.addEventListener('cancel',event=>{
      if (!menu.hidden) {event.preventDefault(); expand(false); picker.focus();}
    });

    function showRelease(item) {
      const {tag,packages,files:assets=[]} = item;
      source.className = '';
      $('.version-switch strong',panel).textContent = tag ? tag+' · '+versionLabel(item) : t('选择版本','Choose a version');
      if (tag) {
        source.href = base + '/archive/refs/tags/' + encodeURIComponent(tag) + '.zip';
        $('.source-download p',panel).textContent = t(tag + ' 的源代码，需按项目说明运行。', `Source code for ${tag}. Follow the project instructions to run it.`, "sourceTag", tag);
      }
      $('.release-assets',panel).innerHTML = (assets.length ? '<details'+(packages.length?'':' open')+'><summary>'+
        t('全部发布文件','All release files')+' · '+fileCount(assets.length)+'</summary><ul>'+
        assets.map(f=>'<li>'+fileLink(tag,f.name,f.name)+'<small>'+sizeText(f.size)+'</small></li>').join('')+'</ul></details>' : '') +
        (item.incomplete ? '<p>'+t('部分附件未能核对，请查看作者发布记录。','Some files could not be verified. Check the author’s releases.')+'</p>' : '');
      if (!packages.length) {
        const message = tag ? t('这个版本未找到适用的安装包。','No compatible packages found for this release. ') : t('未找到正式版。可在「所有版本」查看是否有预发布版。','No stable release found. Check All versions for pre-releases. ');
        options.innerHTML = '<p role="status">' + message + t('请参考','See the ') + externalLink(p.readme || base,t('项目说明','project instructions')) + t('运行源码。',' to run the source code.') + '</p>';
        source.className = 'button button-primary';
        selected = item;
        return;
      }
      const systems = [...new Set(packages.map(f=>f.system))].sort();
      const matched = systems.includes(platform);
      options.innerHTML = '<div class="release-systems" role="group" aria-label="' + t('选择系统','Choose a platform') + '">' +
        systems.map(os=>'<button type="button" aria-pressed="false" data-system="'+esc(os)+'">'+esc(os)+'</button>').join('') +
        '</div><div class="release-files" aria-live="polite"></div>';
      const files = $('.release-files',panel);
      function choose(os) {
        platform = os;
        options.querySelectorAll('[data-system]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.system === os)));
        const arch = os === device.system ? device.arch : '';
        const list = catalog.packagesFor(packages,os,arch);
        const row = (f, primary) => {
          const url = fileURL(tag,f.name);
          const size = sizeText(f.size);
          const chip = f.arch === '通用' ? t(os === 'macOS' ? '通用版' : '通用','Universal') :
            os === 'macOS' ? ({ARM64:t('Apple 芯片','Apple silicon'), x64:'Intel'}[f.arch] || f.arch) : f.arch;
          const kind = f.format === 'APPIMAGE' ? 'AppImage' : f.format;
          const label = [os,chip,kind,size].filter(Boolean).join(' · ');
          if (!primary) return '<li>'+fileLink(tag,f.name,label)+'<small>'+esc(f.name)+'</small></li>';
          return '<p class="package-info">'+esc(label)+'</p><small>'+esc(f.name)+'</small>' +
            '<a class="button button-primary package-link" download href="'+esc(url)+'">' +
            icon('download') + esc(t(`下载 ${os} 版`, `Download for ${os}`, "os", os)) + '</a>';
        };
        const first = list[0];
        const incompatible = arch && first.arch && first.arch !== '通用' && first.arch !== arch;
        const ambiguous = !arch && first.arch && first.arch !== '通用' && list.some(f=>f.arch && f.arch!==first.arch);
        if (incompatible || ambiguous) {
          const help = os==='macOS' ? t('请根据「关于本机」里的芯片信息选择。','Check your chip in About This Mac to choose a file.') : t('Intel 和 AMD 电脑通常选 x64，ARM 电脑选 ARM64。','Choose x64 for most Intel and AMD computers, or ARM64 for ARM devices.');
          files.innerHTML = '<p>'+(incompatible ? t('没有匹配当前处理器的文件。请核对目标设备。','No files match this processor. Check your target device before choosing a file.') : help) +
            '</p><ul>'+list.map(f=>row(f,false)).join('')+'</ul>';
        } else {
          files.innerHTML = row(first,true) + (list.length>1 ? '<details><summary>' + t(`其他文件（${list.length-1}）`, `Other files (${list.length-1})`, "otherFiles", list.length-1) + '</summary><ul>' +
            list.slice(1).map(f=>row(f,false)).join('') + '</ul></details>' : '');
        }
      }
      options.querySelectorAll('[data-system]').forEach(b=>b.onclick=()=>choose(b.dataset.system));
      if (matched) choose(platform);
      else files.textContent = platform ? t(`该版本未找到 ${platform} 安装包。请选择要下载到的系统。`, `No ${platform} package for this release. Choose another platform.`, "missingPackage", platform) : t('请选择目标系统，查看对应文件。','Choose a platform to view available files.');
      selected = item;
    }

    async function load() {
      options.innerHTML = '<p role="status">' + t('正在核对 GitHub 正式版文件…','Checking GitHub release files…') + '</p>';
      try {
        const result = await catalog.request('/api/catalog?downloads='+encodeURIComponent(p.id));
        if (!panel.open) return;
        if (result.repo !== repo.toLowerCase() || result.prerelease ||
            !(result.tag===null ? result.packages?.length===0 && !result.files : validRelease(result))) throw new Error();
        latestTag = result.tag;
        // A slow latest lookup must not replace a version the reader already chose.
        if (selected?.tag) {
          $('.version-switch strong',panel).textContent = selected.tag+' · '+versionLabel(selected);
        } else showRelease(result);
        if (entries.size) renderVersions();
      } catch (error) {
        if (!panel.open || selected?.tag) return;
        const reason = ['invalid_project','project_not_found'].includes(error.code) ? error.message :
          t('暂时无法核对最新正式版。请稍后重试，或选择「所有版本」。','Couldn’t check the latest stable release. Try again later or choose All versions.');
        options.innerHTML = '<p role="alert">' + esc(reason) + requestId(error) +
          '</p><button class="button" type="button">' + t('重新查询','Try again') + '</button>';
        $('button',options).onclick = load;
      }
    }
    load();
  }

  function projectGuide(p) {
    if (p.origin === 'github-discovery') return guideDetails(p);
    const overview = p.overview ? `<section><h2>${t('能做什么','What it does')}</h2><p>${esc(p.overview)}</p></section>` : '';
    const heading = overview ? 'h3' : 'h2';
    return `${overview}<section class="playbook-how"><${heading}>${t('怎么体验','How to try it')}</${heading}><ol class="play-steps">${p.steps.map(s=>`<li>${esc(s)}</li>`).join('')}</ol></section><section class="playbook-watch"><h3>${t('先看哪个演示','Where to start')}</h3><p class="watch-for">${esc(p.watch)}</p></section>${p.learn ? `<section class="playbook-learn"><h3>${t('可以借鉴的做法','Ideas to borrow')}</h3><p>${esc(p.learn)}</p></section>` : ''}${p.boundary?`<p class="project-boundary">${esc(p.boundary)}</p>`:''}`;
  }
  function renderProject(id) {
    const p = projects.find(item => item.id === id) || projects[0];
    if (!p) return;
    stopMedia();
    state.project = p; state.filter = 'all'; state.query = ''; state.limit = 24;
    state.current = window.ATLAS_DISCOVERY?.openingMedia?.(p) || p.media.find(m => m.id === p.featuredId) || p.media[0] || null;
    remember(p.id); updateNavigation(p.id);
    document.title = `${p.name} · GitSteam`;
    const c = counts(p);
    const playable = p.liveDemos?.find(d => d.embeddable && canEmbed(d.url));
    main.innerHTML = `<section class="project-head" aria-labelledby="project-title"><h1 id="project-title">${esc(p.name)}</h1><p class="project-subtitle">${esc(p.subtitle)}</p>${p.origin !== 'github-discovery' ? originalText(p.subtitleOriginal) : ''}<div class="head-bottom"><div class="project-tags">${p.tags.map(tag=>`<span class="project-tag">${esc(tag)}</span>`).join('')}
      ${p.media.length ? '<button type="button" class="button guide-jump" aria-controls="project-guide">' + t('看介绍','About') + ' ↓</button>' : ''}</div>
      <div class="project-actions">${externalLink(p.repo,'GitHub','button')}${projectAction(p)}
        ${downloadRepo(p) ? '<button type="button" data-download aria-haspopup="dialog" class="button button-primary">'+icon('download') + t('下载','Download') + '</button>' : ''}</div></div></section>
    <div class="viewer-grid${p.origin === 'github-discovery' ? ' with-guide' + (p.media.length ? '' : ' text-only') : ''}"><section class="screening" aria-label="${t('项目媒体播放器','Project media player')}"><div id="stage" class="stage"></div><div id="media-caption" class="media-caption"></div><p class="source-note">${esc(p.mediaIntro || t('视频、截图与动图均引用项目官方展示内容。','Videos, screenshots and GIFs come from the project’s official sources.'))}</p></section><aside class="playbook" id="project-guide" tabindex="-1" aria-label="${p.origin === 'github-discovery' ? t('项目介绍与用法','Project overview and usage') : t('体验与借鉴','How to try it and what to learn')}">${projectGuide(p)}</aside></div>
    ${p.origin === 'github-discovery' ? `<div class="guide-evidence">${projectSource(p)}${originalText(p.subtitleOriginal, p.guide?.mode === 'edited' ? t('查看仓库原简介','View original repository description') : t('查看英文原文','View original text'))}</div>` : ''}
    <section class="gallery-section" aria-label="${t('全部官方媒体','All official media')}"><div class="gallery-top"><div class="media-filters" role="toolbar" aria-label="${t('按媒体类型筛选','Filter by media type')}">${Object.entries(filters).filter(([key]) => key === 'all' || c[key]>0).map(([key,label])=>`<button class="filter-button" type="button" data-filter="${key}" aria-pressed="${key==='all'}">${label}<span class="filter-count">${c[key]}</span><span class="filter-line" aria-hidden="true"></span></button>`).join('')}</div><label class="media-search" for="media-search">${icon('search')}<input id="media-search" type="search" placeholder="${t('搜索演示标题','Search titles')}" autocomplete="off" aria-label="${t('搜索当前项目的媒体标题','Search media titles in this project')}"></label></div><div class="gallery-description"><p id="gallery-count"></p><p>${t('点击媒体切换到上方观看','Select an item to view it above')}</p></div><div id="media-grid" class="media-grid"></div><div id="gallery-empty" class="gallery-empty" hidden></div><div id="load-more-wrap" class="load-more-wrap" hidden><button id="load-more" class="button" type="button">${t('显示更多媒体','Show more')}</button></div></section>
    ${p.liveDemos?.length?`<section class="demo-section" aria-labelledby="demo-title"><h2 id="demo-title" class="section-title">${p.origin === 'github-discovery' ? t('项目相关链接','Project links') : t('继续体验','More demos')}</h2><div class="demo-links">${p.liveDemos.slice(0,8).map(d=>externalLink(d.url,d.title,'button')).join('')}</div>${p.liveDemos.length>8?`<details class="sources-section"><summary>${t(`查看其余 ${p.liveDemos.length-8} 个体验入口`, `Show ${p.liveDemos.length-8} more`, "more", p.liveDemos.length-8)}</summary><div class="demo-links">${p.liveDemos.slice(8).map(d=>externalLink(d.url,d.title,'button')).join('')}</div></details>`:''}${playable?`<details class="live-preview"><summary>${t('在本站打开互动演示：','Try the interactive demo here · ')}${esc(playable.title)}</summary><iframe data-live-src="${esc(safeUrl(playable.url))}" title="${esc(p.name)}${t(' 官方互动演示',' interactive demo')}" loading="lazy" allow="fullscreen; autoplay; gamepad" sandbox="allow-scripts allow-same-origin allow-pointer-lock"></iframe><p class="source-note">${t('若原站限制内嵌，可使用上方入口打开。','If the demo won’t load here, open it using the link above.')}</p></details>`:''}</section>`:''}
    <details class="sources-section"><summary>${t(`查看本项目的 ${p.sources.length} 个媒体来源`, `View ${englishCount(p.sources.length, 'media source')}`, "sources", p.sources.length)}</summary><ul class="sources-list">${p.sources.map(s=>`<li>${externalLink(s.url,s.title)}</li>`).join('')}</ul></details>`;
    $('#media-search').addEventListener('input', event => { state.query = event.target.value; state.limit=24; renderGallery(); });
    $('.guide-jump')?.addEventListener('click', () => {
      const target = $('#project-guide');
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'start'});
    });
    $('.live-preview')?.addEventListener('toggle',event=>{
      const iframe=$('iframe',event.currentTarget);
      if(event.currentTarget.open)iframe.src=iframe.dataset.liveSrc;else iframe.removeAttribute('src');
    });
    const from=window.history?.state?.gitsteamFrom;
    window.ATLAS_DISCOVERY?.onProject(p, from?.id===p.id && window.history.length>1 ? from.route : null);
    renderStage(); renderGallery();
    announce(t(`正在浏览 ${p.name}，共 ${p.media.length} 项官方媒体。`, `Viewing ${p.name} with ${englishCount(p.media.length, 'official media item')}.`, "viewing", p.name, p.media.length));
  }
  function stageControls() {
    return `<div class="stage-controls"><button class="stage-control" type="button" data-stage="previous" aria-label="${t('观看上一项媒体','View previous item')}" ${state.project.media.length<2?'disabled':''}>${t('上一项','Previous')}</button><button class="stage-control" type="button" data-stage="next" aria-label="${t('观看下一项媒体','View next item')}" ${state.project.media.length<2?'disabled':''}>${t('下一项','Next')}</button></div>`;
  }
  function failure(message, media) {
    const stage=$('#stage');
    if(!stage)return;
    stage.innerHTML=`<div class="stage-empty">${icon('warning')}<h3>${t('这段媒体暂时无法在这里加载','Media unavailable')}</h3><p>${esc(message)} ${t('当前项目与筛选已保留。','Your project and filters are unchanged.')}</p><div class="project-actions">${externalLink(media?.sourceUrl||state.project.readme,t('打开官方原页','Visit source'),'button button-dark')}<button class="button button-dark" type="button" data-stage="retry">${t('重新加载','Reload')}</button></div></div>${stageControls()}`;
  }
  const previews=window.ATLAS_DISCOVERY?.previews || (()=>[]);
  // The first URL is already in the markup. Try the next only if decoding fails.
  function watchImage(img,urls,ready,failed) {
    let index=0;
    const loaded=()=>{
      img.removeEventListener('error',next);
      ready?.(urls[index]);
    };
    const next=()=>{
      if(++index<urls.length)img.src=urls[index];
      else failed?.();
    };
    if(img.complete&&img.naturalWidth){loaded();return;}
    img.addEventListener('load',loaded,{once:true});
    img.addEventListener('error',next);
  }
  function setPoster(video,urls) {
    if(!urls.length)return;
    video.poster=urls[0];
    // Video elements do not emit an error for a missing poster.
    if(urls.length<2)return;
    const probe=document.createElement('img');
    probe.src=urls[0];
    watchImage(probe,urls,url=>{if(video.isConnected&&url!==urls[0])video.poster=url;});
  }
  function renderStage(fallback=false) {
    const stage=$('#stage'), caption=$('#media-caption'), m=state.current;
    if(!stage||!caption)return;
    cancelOriginal();
    stage.querySelectorAll('video,audio').forEach(el=>{el.pause();el.removeAttribute('src');el.load();});
    const kind=m?assetKind(m):'';
    stage.dataset.kind=kind;
    if(!m){
      stage.innerHTML=`<div class="stage-empty">${icon('film')}<h3>${t('从官方介绍了解玩法','Explore the project page')}</h3><p>${t('目前没有找到可直接展示的公开媒体。你可以打开官方项目，继续查看介绍和体验方式。','No public media is available here yet. Visit the project page to learn more and try it out.')}</p>${externalLink(state.project.readme,t('打开官方项目','Open project'),'button button-dark')}</div>`;
      caption.innerHTML='';return;
    }
    const variants = !fallback && window.ATLAS_DISCOVERY?.originals?.(m) || {};
    const hd = !!variants.video;
    const src=safeUrl(variants.video || variants.image || m.url), poster=safeUrl(variants.poster || m.poster || '');
    const local=previews(m), posters=[...local,poster].filter(Boolean);
    const network=window.navigator?.connection;
    const saveData=network?.saveData || /^(slow-)?2g$/.test(network?.effectiveType);
    const title=`<span class="stage-type">${hd?t('高清演示','HD demo'):labels[kind]||t('官方演示','Official demo')}</span>`;
    if(m.unavailable){
      failure(t('原始媒体地址目前已失效，可以在项目官方页面查找更新后的展示。','This media link has expired. Check the project page for an updated demo.'),m);
    }else if(m.type==='embed'){
      const preview=posters.length?`<img id="stage-poster" src="${esc(posters[0])}" fetchpriority="high" alt="${esc(m.title)}${t('的官方封面',' preview image')}">`:'';
      stage.innerHTML=`${preview}<div class="stage-tint">${canEmbed(m.embedUrl)?`<button class="stage-play" type="button" data-stage="embed">${icon('play')}${t('播放官方视频','Play official video')}</button>`:externalLink(m.url,t('在原页观看','Watch original'),'stage-play')}<p>${m.provider==='bilibili'?t('视频由哔哩哔哩提供，可在原页选择清晰度。','Open Bilibili to change the video quality.'):canEmbed(m.embedUrl)?t('由官方播放器提供内容；若无法内嵌，可打开原页观看。','If the official player doesn’t load, open the video on the source site.'):t('这项内容需要在官方页面观看。','This video is only available on the source site.')}</p></div>${title}${stageControls()}`;
      if(posters.length){
        const image=$('#stage-poster');
        watchImage(image,posters,null,()=>image.remove());
      }
    }else if(kind==='video'||hd){
      const play = hd && !window.matchMedia('(prefers-reduced-motion: reduce)').matches && !saveData ? 'muted autoplay loop' : '';
      stage.innerHTML=`<video id="main-video" controls playsinline preload="${saveData||local.length?'none':'metadata'}" ${play} aria-label="${esc(m.title)}" src="${esc(src)}"></video>${title}${stageControls()}`;
      setPoster($('#main-video'),posters);
      $('#main-video').addEventListener('error',event=>{if(event.currentTarget.isConnected&&state.current?.id===m.id)hd?renderStage(true):failure(t('原站可能暂时不可用，或浏览器不支持这段视频的格式。','The source may be offline or your browser may not support this video format.'),m);},{once:true});
    }else if(kind==='audio'){
      stage.innerHTML=`<div class="stage-audio"><div class="sound-symbol" aria-hidden="true">${'<i></i>'.repeat(9)}</div><p>${esc(m.title)}</p><audio id="main-audio" controls preload="none" aria-label="${esc(m.title)}" src="${esc(src)}"></audio></div>${title}${stageControls()}`;
      $('#main-audio').addEventListener('error',event=>{if(event.currentTarget.isConnected&&state.current?.id===m.id)failure(t('当前音频无法播放，请尝试官方音效页面。','This audio won’t play here. Try listening on the project page.'),m);},{once:true});
    }else{
      const urls=[...new Set([...local,src,safeUrl(m.url)].filter(Boolean))];
      // Reuse the decoded card while waiting for the larger view of this exact frame.
      const thumb=local.length===2 ? `<img id="stage-thumb" src="${esc(local[1])}" alt="" aria-hidden="true">` : '';
      stage.innerHTML=`<img id="stage-image" src="${esc(urls[0])}" alt="${esc(m.title)}" decoding="async" fetchpriority="high" tabindex="0" role="button" aria-label="${t('放大查看：','Enlarge ')}${esc(m.title)}">${thumb}${title}${stageControls()}`;
      const underlay=thumb && $('#stage-thumb');
      const image=$('#stage-image');
      const current=()=>image.isConnected && state.current===m && $('#stage-image')===image;
      image.dataset.original=src;
      watchImage(image,urls,url=>{
        if(underlay)underlay.remove();
        if(!local.includes(url)){image.dataset.original=url;return;}
        // Keep the preview visible if the original stalls or fails. Mobile stills
        // already have a screen-size preview, so request full size only on zoom.
        if(!current() || saveData || !src || (kind!=='gif' && url===m.preview && window.matchMedia?.('(max-width: 900px)').matches))return;
        const original=document.createElement('img');
        pendingOriginal=original;
        original.fetchPriority='low';
        original.addEventListener('load',()=>{
          if(pendingOriginal!==original)return;
          pendingOriginal=null;
          if(current())image.src=src;
        },{once:true});
        original.src=src;
      },()=>{
        if(current())failure(t('当前图片或动图无法加载，请打开原图或官方页面查看。','This image or GIF couldn’t load. Open the original or visit the project page.'),m);
      });
    }
    const index=state.project.media.findIndex(item=>item.id===m.id)+1;
    caption.innerHTML=`<div class="media-caption-main"><strong>${esc(m.title)}</strong><span>${index} / ${state.project.media.length} · ${esc(m.displayNote || (kind==='gif'?t('官方动图','Official GIF'):m.type==='embed'?t('官方播放器','Official player'):t('官方展示','Official preview')))}</span>${originalText(m.titleOriginal,t('查看原文标题','View original title'))}</div><div class="caption-actions">${hd?externalLink(src,t('打开原片','Open original video')):['image','gif'].includes(kind)?'<button type="button" data-stage="zoom">' + t('放大查看','Zoom in') + '</button>':''}${m.type==='embed'?externalLink(m.url,t('在原页观看','Watch original')):''}${externalLink(m.sourceUrl||m.url,t('查看来源','View source'))}</div>`;
  }
  function activateEmbed() {
    const m=state.current;
    if(!canEmbed(m?.embedUrl))return;
    $('#stage').innerHTML=`<iframe src="${esc(safeUrl(m.embedUrl))}" title="${esc(m.title)}" sandbox="allow-scripts allow-same-origin allow-presentation" allow="fullscreen; autoplay; encrypted-media; picture-in-picture" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>${stageControls()}`;
  }
  function galleryUrls(m) {
    const original=['image','gif'].includes(assetKind(m))?(window.ATLAS_DISCOVERY?.originals?.(m)?.poster || m.url):m.poster;
    return [...previews(m,true),safeUrl(original)].filter(Boolean);
  }
  function mediaCard(m,imageUrl) {
    const kind=assetKind(m);
    const current=state.current?.id===m.id;
    const visual=imageUrl?`<img src="${esc(imageUrl)}" alt="${esc(m.title)}" loading="lazy" decoding="async"><span class="thumb-loading" aria-hidden="true">${t('正在加载预览','Loading preview')}</span>`:icon(kind==='video'?'play':kind==='audio'?'audio':'image','thumb-symbol');
    return `<article class="media-card"><button class="media-card-button" type="button" data-media="${esc(m.id)}" aria-label="${t('观看：','View ')}${esc(m.title)}" aria-pressed="${current}"><span class="media-thumb ${kind==='video'?'is-video':kind==='audio'?'is-audio':''}">${visual}<span class="thumb-label">${labels[kind]||t('演示','Demo')}</span></span><span class="thumb-caption">${esc(m.title)}</span><span class="thumb-hint">${esc(m.displayNote || (m.type==='embed'?t('官方播放器','Official player'):kind==='audio'?t('点击试听','Listen'):kind==='gif'?t('点击查看动图','View GIF'):t('点击观看','View')))}</span></button></article>`;
  }
  function renderGallery() {
    const grid=$('#media-grid');if(!grid)return;
    const list=filtered(), shown=list.slice(0,state.limit);
    const urls=new Map(shown.map(m=>[m.id,galleryUrls(m)]));
    grid.innerHTML=shown.map(m=>mediaCard(m,urls.get(m.id)[0])).join('');
    $('#gallery-count').textContent=list.length ? t(`显示 ${shown.length} / ${list.length} 项媒体`, `Showing ${shown.length} of ${englishCount(list.length,'item')}`, "showing", shown.length, list.length) : t('没有匹配的媒体','No matching media');
    const empty=$('#gallery-empty');empty.hidden=list.length>0;
    if(!list.length) empty.innerHTML = state.query ?
      t('<strong>没有找到这个标题</strong>换一个关键词，或清空搜索后继续浏览。','<strong>No matching titles</strong>Try another keyword or clear the search.') :
      t('<strong>暂无此类公开媒体</strong>可以切换其他类型，或查看下方官方体验入口。','<strong>No media of this type</strong>Try another filter or explore the project links below.');
    $('#load-more-wrap').hidden=shown.length>=list.length;
    const more = Math.min(24,list.length-shown.length);
    $('#load-more').textContent = t(`再显示 ${more} 项媒体`, `Show ${more} more`, "more", more);
    grid.querySelectorAll('img').forEach(img=>{
      const ready=()=>img.parentElement?.querySelector('.thumb-loading')?.remove();
      const failed=()=>{
        if(!img.isConnected)return;
        ready();
        const note=document.createElement('span');note.className='thumb-broken';note.innerHTML=`${icon('image')}<span>${t('原站图片暂时不可用<br>点击后查看官方来源','Image unavailable<br>View source')}</span>`;
        img.replaceWith(note);
      };
      watchImage(img,urls.get(img.closest('[data-media]').dataset.media),ready,failed);
    });
  }
  function chooseMedia(id, scroll=false) {
    const media=state.project.media.find(m=>m.id===id);if(!media)return;
    state.current=media;renderStage();
    document.querySelectorAll('[data-media]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.media===id)));
    if(scroll)$('#stage').scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});
    announce(t(`已选择${labels[assetKind(media)]||'演示'}：${media.title}`, `Selected ${media.title}`, "selected", media.title));
  }
  function advance(direction) {
    const list=filtered();const pool=list.length?list:state.project.media;
    if(!pool.length)return;
    const index=pool.findIndex(m=>m.id===state.current?.id);
    chooseMedia(pool[(Math.max(0,index)+direction+pool.length)%pool.length].id);
  }
  function zoom() {
    const m=state.current;if(!m||!['image','gif'].includes(assetKind(m)))return;
    const canvas=$('#lightbox-canvas'),original=$('#lightbox-original');
    const image=document.createElement('img');image.id='lightbox-image';image.alt=m.title;image.hidden=true;
    const loading=document.createElement('p');loading.className='lightbox-status';loading.setAttribute('role','status');loading.textContent=t('正在加载原图…','Loading full image…');
    canvas.replaceChildren(loading,image);
    const ready=()=>{if(image.isConnected){loading.remove();image.hidden=false;}};
    const failed=()=>{
      if(!image.isConnected)return;
      canvas.innerHTML = `<div class="lightbox-status" role="status"><strong>${t('这张图片暂时无法加载','Image unavailable')}</strong><p>${t('原始图片地址可能已失效，或来源站暂时无法访问。可打开项目官方页面查看最新演示。','The image link may have expired or the site may be offline. Visit the project page for the latest demos.')}</p></div>`;
      original.href=safeUrl(m.sourceUrl||state.project.readme||state.project.repo);original.textContent=t('打开官方原页','Visit source');
    };
    const full = safeUrl($('#stage-image')?.dataset.original || m.url);
    $('#lightbox-title').textContent=m.title;original.href=full;original.textContent=t('打开原图','Open full image');
    image.src=full;
    watchImage(image,[...new Set([full,safeUrl(m.url)].filter(Boolean))],url=>{
      if(!image.isConnected)return;
      original.href=url;
      ready();
    },failed);
    if(!lightbox.open)lightbox.showModal();
  }
  function overview() {
    stopMedia();state.project=null;state.current=null;updateNavigation(null);document.title=t('全部项目 · GitSteam','All projects · GitSteam');
    main.innerHTML=`<section class="overview-heading"><h1>${t(`${projects.length}种想法，逐个看。`, `Explore ${englishCount(projects.length, 'project')}`, "explore", projects.length)}</h1><p>${t('从行为养成、角色陪伴，到互动课堂、生成世界。选一个项目，观看它的官方展示。','Explore habit trackers, virtual companions, interactive classrooms and generated worlds. Select a project to see its demos.')}</p></section><div class="overview-grid">${projects.map(p=>{
      const cover=p.media.find(m=>m.id===p.featuredId)?.poster||p.media.find(m=>assetKind(m)==='image')?.url||p.media.find(m=>assetKind(m)==='gif')?.url;
      const c=counts(p);
      return `<a class="overview-card" href="#${esc(p.id)}"><div class="overview-visual">${cover?`<img src="${esc(safeUrl(cover))}" alt="${esc(p.name)}${t('官方展示',' official preview')}" loading="lazy">`:`<span class="overview-placeholder">${esc(p.name)}</span>`}</div><h2>${esc(p.name)}</h2><p>${esc(p.subtitle)}</p><span class="overview-count">${t(`${c.all} 项媒体`, englishCount(c.all,'media item'), "mediaCount", c.all)}${p.liveDemos.length ? ' · ' + t(`${p.liveDemos.length} 个体验入口`, englishCount(p.liveDemos.length,'demo'), "demoCount", p.liveDemos.length) : ''}</span></a>`;
    }).join('')}</div>`;
    announce(t(`已打开全部${projects.length}个项目。`, `Showing all ${englishCount(projects.length,'project')}.`, "allCount", projects.length));
  }
  function setMenu(open, returnFocus=false) {
    state.menu=open;
    $('#sidebar').hidden=!open;
    $('#sidebar').classList.toggle('is-open',open);
    $('#nav-backdrop').hidden=!open;
    $('#menu-toggle').setAttribute('aria-expanded',String(open));$('#menu-toggle').setAttribute('aria-label',open?t('关闭项目菜单','Close project menu'):t('打开项目菜单','Open project menu'));
    document.body.style.overflow=open?'hidden':'';
    $('#main').inert=open;
    const rail=$('#theater-rail');
    if(rail)rail.inert=open;
    if(open){
      $('#sidebar').scrollTop=0;
      $('#close-menu').focus({preventScroll:true});
    }else if(returnFocus)$('#menu-toggle').focus();
  }
  function showPageTop() {
    const fromMenu=state.menu;
    setMenu(false);
    window.scrollTo({top:0,behavior:'instant'});
    if(fromMenu)main.focus({preventScroll:true});
  }
  function isDiscoveryRoute(id) {
    return !id || ['discover','all','charts','latest','topics','saved','history','search','updates','feedback'].includes(id) || id.startsWith('charts/') || id.startsWith('topic/');
  }
  const publicGuide = main.querySelector('.public-page');
  function pendingProject() {
    stopMedia();state.project=null;state.current=null;updateNavigation(null);
    document.body.classList.remove('is-project','is-discover');
    const waiting=!window.ATLAS_CATALOG.state.ready,error=window.ATLAS_CATALOG.state.catalogError;
    state.pendingProjectRoute=waiting;
    const title=waiting?t('正在读取项目资料','Loading project details'):error?t('暂时无法读取这个项目','Couldn’t load this project'):t('还没有收录这个项目','Project not in the catalog');
    document.title=title+' · GitSteam';
    if (publicGuide && direct?.[1] === currentRoute() && waiting) {
      main.replaceChildren(publicGuide);
      document.title = pageTitle;
      announce(title);
      return;
    }
    main.innerHTML='<section class="discovery-empty" '+(waiting?'aria-busy="true"':'')+'><h1>'+title+'</h1><p>'+
      (waiting?t('正在读取最新目录，项目地址已保留。','Loading the latest catalog. Your project link will stay open.'):error?esc(error.message)+requestId(error):t('请检查项目地址，或从已收录项目中继续浏览。','Check the project link or browse the catalog.'))+
      '</p>'+(!waiting?'<button class="button" type="button" data-catalog-retry>' + t('重新读取目录','Reload catalog') + '</button> ':'')+
      '<a class="button" href="#all">' + t('浏览已收录项目','Browse projects') + '</a></section>';
    if (publicGuide && direct?.[1] === currentRoute() && (waiting || error)) {
      main.append(publicGuide);
      document.title = pageTitle;
    }
    announce(title);
  }
  const localRoute = path => {
    const prefix = path?.split('/')[1];
    if (!(i18n?.valid?.(prefix) ?? ['zh','en'].includes(prefix))) return null;
    return path.slice(prefix.length+1).match(/^\/(?:projects\/([\w-]+)|(charts|latest|topics|topic\/[\w-]+))?$/);
  };
  const direct = localRoute(location.pathname);
  const landing = direct?.[1] || direct?.[2] || 'discover';
  const pageTitle = document.querySelector('link[rel="canonical"]') && document.title;
  const currentRoute = () => {
    const match=localRoute(location.pathname);
    return location.hash.slice(1) || match?.[1] || match?.[2] || 'discover';
  };
  // Save the clicked link's position as well as the absolute offset. A card can
  // move when the catalog refreshes or the viewport changes while reading.
  let pendingListing, renderedURL;
  function matchingLinks(href) {
    return [...main.querySelectorAll('a[href]')].filter(a=>a.getAttribute('href')===href);
  }
  function openProject(id, link) {
    const source=currentRoute(), history=window.history;
    if (!history?.pushState || !i18n?.projectLink || location.pathname==='/manage' ||
        !isDiscoveryRoute(source) || ['feedback','updates'].includes(source) ||
        !projects.some(p=>p.id===id)) return false;
    const href=i18n.projectLink(id);
    const index=link ? matchingLinks(href).indexOf(link) : -1;
    const snapshot={route:source, y:scrollY, id, index, offset:index<0?0:link.getBoundingClientRect().top,
      ...window.ATLAS_DISCOVERY.listingState()};
    try {
      history.scrollRestoration='manual';
      history.replaceState({...history.state,gitsteamListing:snapshot},'');
      history.pushState({gitsteamFrom:{route:source,id}},'',href);
    } catch { return false; }
    route();
    main.focus({preventScroll:true});
    return true;
  }
  function restoreListing() {
    const snapshot=pendingListing;
    if (!snapshot || currentRoute()!==snapshot.route) return;
    const target=snapshot.index<0 ? null : matchingLinks(i18n.projectLink(snapshot.id))[snapshot.index];
    const y=target ? scrollY + target.getBoundingClientRect().top - snapshot.offset : snapshot.y;
    window.scrollTo({top:Math.max(0,y),behavior:'instant'});
    if (window.ATLAS_CATALOG?.state.ready===false ||
        (['history','saved'].includes(snapshot.route) && account && !account.ready)) return;
    pendingListing=null;
    (target || main).focus({preventScroll:true});
  }
  function restoreTitle(id) {
    if (pageTitle && id === landing && !state.pendingProjectRoute) document.title = pageTitle;
  }
  // The server includes the FAQ only in the home document. After reloading
  // a detail, Back can restore a list inside that document instead. Restore
  // its footer before measuring the last row, or the page ends too early.
  function syncReaderGuide(snapshot) {
    let guide=$('.reader-guide');
    const home=location.pathname==='/' || /^\/[a-z]{2}\/$/.test(location.pathname);
    if (!guide && home && snapshot && window.ATLAS_LOCALES?.en?.help) {
      const texts=i18n.locale.help || window.ATLAS_LOCALES.en.help.map(key=>i18n.translate(key));
      guide=document.createElement('details');
      guide.className='reader-guide';
      guide.innerHTML='<summary>'+esc(texts[0])+'</summary><dl>'+texts.slice(1).map((s,i)=>
        i%2 ? '<dd>'+esc(s)+'</dd>' : '<dt>'+esc(s)+'</dt>').join('')+'</dl>';
      $('.site-footer')?.before(guide);
    }
    if (guide) guide.hidden=!home;
  }
  function route() {
    renderedURL=location.href;
    $('#download-dialog[open]')?.close();
    const raw=currentRoute();let id;
    try{id=decodeURIComponent(raw);}catch{id='kurocat';}
    const discoveryRoute = isDiscoveryRoute(id);
    const listing=window.history?.state?.gitsteamListing;
    pendingListing=discoveryRoute && listing?.route===id ? listing : null;
    syncReaderGuide(pendingListing);
    const composer = $('#feedback-compose');
    if (composer) composer.hidden = id !== 'feedback' || location.pathname === '/manage' || !account?.ready || account.offline;
    state.pendingProjectRoute=false;
    document.body.classList.toggle('is-discover',!id||id==='discover');
    if(discoveryRoute && window.ATLAS_DISCOVERY){stopMedia();state.project=null;state.current=null;updateNavigation(null);window.ATLAS_DISCOVERY.render(main,id||'discover',pendingListing);announce(t('已打开灵感发现页面。','Discovery page open.'));}
    else if(id==='all')overview();else if(projects.some(p=>p.id===id))renderProject(id);else pendingProject();
    if (id !== 'updates' && id !== 'feedback') window.ATLAS_TRAFFIC?.page(id, !!state.project);
    if (discoveryRoute || state.project) restoreTitle(id);
    if (pendingListing) {
      setMenu(false);
      restoreListing();
    } else showPageTop();
  }
  main.addEventListener('click',event=>{
    if(event.target.closest('[data-download]') && state.project){downloadPanel(state.project);return;}
    if(event.target.closest('[data-catalog-retry]')){window.ATLAS_CATALOG.state.ready=false;route();window.ATLAS_CATALOG.refresh().catch(()=>{});return;}
    const media=event.target.closest('[data-media]');if(media){chooseMedia(media.dataset.media,true);return;}
    const filter=event.target.closest('[data-filter]');
    if(filter){
      if (state.filter===filter.dataset.filter) return;
      state.filter=filter.dataset.filter;state.limit=24;
      if (window.ATLAS_DISCOVERY?.selectFilter) window.ATLAS_DISCOVERY.selectFilter(filter);
      else document.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b===filter)));
      const list=filtered();
      if(list.length&&!list.some(m=>m.id===state.current?.id)){state.current=list[0];renderStage();}
      renderGallery();
      announce(t(`已筛选${filters[state.filter]}，共${list.length}项。`, `${filters[state.filter]} · ${englishCount(list.length,'item')}`, "filterCount", filters[state.filter], list.length));
      return;
    }
    if(event.target.closest('#load-more')){state.limit+=24;renderGallery();return;}
    const control=event.target.closest('[data-stage]');if(control){const a=control.dataset.stage;if(a==='next')advance(1);if(a==='previous')advance(-1);if(a==='zoom')zoom();if(a==='retry')renderStage();if(a==='embed')activateEmbed();return;}
    if(event.target.id==='stage-image')zoom();
  });
  main.addEventListener('keydown',event=>{if(event.target.id==='stage-image'&&['Enter',' '].includes(event.key)){event.preventDefault();zoom();}});
  function filterNavigation() {
    const q=$('#project-search').value.toLocaleLowerCase().trim();
    const matched=q && new Set(window.ATLAS_SEARCH.search(projects,q).map(p=>p.id));
    let found=0;
    navLinks.forEach(link=>{const show=!q||matched.has(link.dataset.project);link.hidden=!show;if(show)found++;});
    $('#nav-empty').hidden=found>0;
  }
  $('#project-search').addEventListener('input',filterNavigation);
  const index=$('.project-index');
  index?.addEventListener('toggle',()=>{
    if(index.open)index.scrollIntoView({block:'nearest',behavior:'instant'});
  });
  $('#menu-toggle').addEventListener('click',()=>setMenu(!state.menu));$('#close-menu').addEventListener('click',()=>setMenu(false,true));$('#nav-backdrop').addEventListener('click',()=>setMenu(false,true));
  function reselect(event) {
    if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    const link=event.target.closest('a');
    // A repeated fragment has no hashchange. Do not remount a form or restart media.
    if(!link || (link.href!==location.href && (currentRoute()!=='discover' || link.getAttribute('href')!=='#discover')))return;
    event.preventDefault();
    const title=!state.menu && scrollY===0 && main.querySelector('h1')?.textContent;
    showPageTop();
    if(title)window.ATLAS_DISCOVERY.notify(t(`已在「${title}」顶部`, `Already at the top of ${title}`, "top", title),{pageOnly:true});
  }
  $('#sidebar').addEventListener('click',reselect);
  $('#theater-rail')?.addEventListener('click',reselect);
  $('#overview-button').addEventListener('click',reselect);
  $('#lightbox-close').addEventListener('click',()=>lightbox.close());
  lightbox.addEventListener('click',event=>{if(event.target===lightbox){const r=lightbox.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)lightbox.close();}});
  lightbox.addEventListener('close',()=>{$('#lightbox-canvas').replaceChildren();});
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&state.menu){setMenu(false,true);return;}
    if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase()==='k' &&
        !event.isComposing && !event.defaultPrevented && !state.menu && !$('dialog[open]') &&
        !event.target.closest('input,textarea,select,[contenteditable]')) {
      event.preventDefault();
      $('#global-search').focus();
    }
    if(state.menu&&event.key==='Tab'){const focusable=[...$('#sidebar').querySelectorAll('a[href],button,input,summary')].filter(x=>!x.hidden&&x.getClientRects().length);const first=focusable[0],last=focusable.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}}
  });
  // A direct link can open a bundled project before the live catalog arrives.
  // Only enrich matching sources. Preserve the selected item, filters and playback.
  function refreshPreviews() {
    const latest=projects.find(p=>p.id===state.project.id);
    if(!latest || latest===state.project)return;
    if(latest.overview && !state.project.overview && latest.repo===state.project.repo && state.project.origin!=='github-discovery'){
      state.project.overview=latest.overview;
      const guide=$('#project-guide');
      if(guide)guide.innerHTML=projectGuide(state.project);
    }
    const byId=new Map(latest.media.map(m=>[m.id,m]));
    let changed=false;
    for(const m of state.project.media){
      const fresh=byId.get(m.id);
      if(!fresh || fresh.url!==m.url || fresh.poster!==m.poster || fresh.unavailable || !previews(fresh).length)continue;
      if(m.preview===fresh.preview && m.thumbnail===fresh.thumbnail)continue;
      m.preview=fresh.preview;
      m.thumbnail=fresh.thumbnail;
      changed=true;
      if(m!==state.current)continue;
      const video=$('#main-video');
      if(video){
        if(!video.readyState)setPoster(video,[...previews(m),safeUrl(window.ATLAS_DISCOVERY?.originals?.(m)?.poster || m.poster)].filter(Boolean));
      }else if(m.type==='embed'){
        if(!$('#stage iframe') && !$('#stage-poster')?.naturalWidth)renderStage();
      }else if(['image','gif'].includes(assetKind(m)) && !$('#stage-image')?.naturalWidth)renderStage();
    }
    if(changed)renderGallery();
  }
  window.addEventListener('atlas:catalog-updated',()=>{
    const y=scrollY;renderNavigation();
    if(state.pendingProjectRoute){route();return;}
    if(state.project){updateNavigation(state.project.id);refreshPreviews();return;}
    if(location.hash==='#updates'||location.hash==='#feedback')return;
    const name=currentRoute();
    if(!isDiscoveryRoute(name)){route();return;}
    window.ATLAS_DISCOVERY.render(main,name,pendingListing);
    restoreTitle(name);
    if (pendingListing) restoreListing();
    else window.scrollTo({top:y,behavior:'instant'});
  });
  window.addEventListener('atlas:catalog-ready',()=>{
    if (state.pendingProjectRoute) route();
    else restoreListing();
  });
  // Keep legacy fragments and an offline fallback when a live page cannot be loaded.
  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link=event.target.closest('a');
    if (!link || link.origin !== location.origin || link.target || link.hasAttribute('download')) return;
    const match=localRoute(link.pathname);
    const id=match?.[1] && !link.hash ? match[1] : link.hash.slice(1);
    if (id && link.getAttribute('href')===i18n?.projectLink?.(id) && openProject(id,link)) {
      event.preventDefault();
      return;
    }
    if (link.hash) return;
    if (match && (window.ATLAS_CATALOG?.state.catalogError || navigator.onLine === false)) {
      event.preventDefault();
      location.hash=match[1] || match[2] || 'discover';
    }
  });
  window.addEventListener('popstate',()=>{
    if (renderedURL!==location.href) route();
  });
  // Changing a fragment may fire both events. Render only once.
  window.addEventListener('hashchange',()=>{
    if (renderedURL!==location.href) route();
  });
  if(!projects.length){
    main.innerHTML = `<section class="error-screen"><h1>${t('项目资料暂未加载','Project details unavailable')}</h1><p>${t('请刷新页面重新读取项目资料，若仍未恢复，请稍后再试。','Refresh the page to load project details. If they still don’t appear, try again later.')}</p><button class="button" type="button">${t('刷新页面','Refresh page')}</button></section>`;
    main.querySelector('button').addEventListener('click',()=>location.reload());
    return;
  }
  let managementVisible = account?.showManagement, accountReady = account?.ready;
  // Migrate bookmarks without bringing the traffic dashboard into the inbox.
  if (location.pathname === '/manage' && location.search && new URLSearchParams(location.search).get('feedback') === '1') {
    const link = new URL(location.href);
    link.searchParams.delete('feedback');
    link.hash = '#feedback';
    history.replaceState(null, '', link);
  }
  window.addEventListener('atlas:account',()=>{
    if (['#updates','#feedback'].includes(location.hash) &&
        (owner !== viewOwner() || managementVisible !== account?.showManagement || accountReady !== account?.ready)) {
      window.ATLAS_DISCOVERY.render(main,location.hash.slice(1));
    }
    accountReady = account?.ready;
    managementVisible = account?.showManagement;
    if (owner === viewOwner()) { restoreListing(); return; }
    loadViews();
    pendingViews.forEach(remember);
    pendingViews.clear();
    renderNavigation();
    updateNavigation(state.project?.id);
    if (location.hash === '#history') window.ATLAS_DISCOVERY.render(main,'history');
    restoreListing();
  });
  window.ATLAS_DISCOVERY?.init(openProject);
  renderNavigation();route();
})();
