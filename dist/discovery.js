(() => {
  'use strict';
  const en = (window.ATLAS_I18N?.lang || 'zh') !== 'zh';
  const tr = window.ATLAS_I18N?.t || (zh => zh);
  const count = n => tr(n+' 个项目', n+(n===1?' project':' projects'), "count", n);
  const projects = window.ATLAS_PROJECTS || [], snapshot = window.ATLAS_REPOSITORY_SNAPSHOT || {};
  if (en) (window.ATLAS_LOCALIZE_PROJECTS || window.ATLAS_PROJECT_EN)?.(projects);
  const repositories = snapshot.repositories || {}, $ = q => document.querySelector(q);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const safe = value => { if(!value)return ''; try { const u = new URL(value); return ['http:','https:'].includes(u.protocol) ? u.href : ''; } catch { return ''; } };
  const paths = {
    filters:'<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="17" r="2"/>',
    discover:'<circle cx="12" cy="12" r="9.5"/><path d="M16.4 7.6 13.6 13.6 7.6 16.4 10.4 10.4Z"/>',
    bolt:'<path d="m11 2-10 12h9l-1 8 13-14h-9l1-6Z"/>',
    layers:'<path d="m2.5 7 9.5-5 9.5 5-9.5 5zM2.5 12l9.5 5 9.5-5m-19 5 9.5 5 9.5-5"/>',
    history:'<path d="M3 11a9 9 0 1 1 3 8M3 5v6h6m3-4v6l4 2"/>',
    person:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/>',
    external:'<path d="M5 19 18 6M6 6h12v12"/>',
    more:'<path d="M4 12h.01M12 12h.01M20 12h.01" stroke-width="3.1"/>',
    mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/>',
    settings:'<path d="M4 6h5m4 0h7M4 18h9m4 0h3M4 12h1m4 0h11"/><circle cx="11" cy="6" r="2"/><circle cx="7" cy="12" r="2"/><circle cx="15" cy="18" r="2"/>',
    grid:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
    rising:'<path d="m3 17 6-6 4 4 8-9m-7 0h7v7"/>',
    chart:'<path d="M5 20V10m7 10V4m7 16v-7"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    star:'<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9Z"/>',
    folder:'<path d="M3 7V5a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
    close:'<path d="m6 6 12 12M18 6 6 18"/>',
    play:'<path d="m9 5 11 7-11 7Z"/>',
    back:'<path d="M20 12H4m7-7-7 7 7 7"/>',
    chevron:'<path d="m9 6 6 6-6 6"/>',
    spark:'<path d="m12 3 2.3 6.7L21 12l-6.7 2.3L12 21l-2.3-6.7L3 12l6.7-2.3Z"/>',
    shuffle:'<path d="M3 6h3c5 0 7 12 12 12h3m-4-4 4 4-4 4M3 18h3c2 0 4-2 6-6s4-6 6-6h3m-4-4 4 4-4 4"/>',
    github:'<path d="M9 19c-4.3 1.3-4.3-2.2-6-2.7M15 22v-3.4a3 3 0 0 0-.8-2.3c2.7-.3 5.6-1.3 5.6-6a4.7 4.7 0 0 0-1.3-3.3 4.3 4.3 0 0 0-.1-3.3s-1-.3-3.4 1.3a11.7 11.7 0 0 0-6 0C6.6 3.4 5.6 3.7 5.6 3.7A4.3 4.3 0 0 0 5.5 7a4.7 4.7 0 0 0-1.3 3.3c0 4.7 2.9 5.7 5.6 6a3 3 0 0 0-.8 2.3V22"/>'
  };
  const icon = name => '<svg viewBox="0 0 24 24" aria-hidden="true">' + (paths[name] || paths.grid) + '</svg>';
  const find = id => projects.find(p => p.id === id);
  const seedOrder = ["kurocat","anatomy","mirofish","clawra","stackchan","cowart","earshot","geo-sleuth","g1-racer","joyai-echo","aora-bot","aetherviz","openmaic","image-blaster","camera-to-blender","ruview"];
  const hasCover = p => p.media?.some(m => safe(coverURL(m)));
  const coverTier = p => p.archived ? 2 : !hasCover(p) && (repositories[p.id]?.stars ?? 0) <= 200 ? 1 : 0;
  const byCover = (a,b) => coverTier(a)-coverTier(b);
  const curated = () => [...projects.filter(p=>!seedOrder.includes(p.id)).sort((a,b)=>
    (Date.parse(b.discoveredAt)||0)-(Date.parse(a.discoveredAt)||0)),...seedOrder.map(find).filter(Boolean)].sort(byCover);
  const topicData = [
    {"id":"companions","name":["AI 陪伴","AI companions"],"description":["让软件多一点性格","Software with a personality"],"ids":["kurocat","clawra","aora-bot","stackchan"],"tone":"iris"},
    {"id":"creation","name":["创作工具","Creative tools"],"description":["给创作换一种方式","New ways to make things"],"ids":["cowart","earshot","joyai-echo","image-blaster","camera-to-blender"],"tone":"peach"},
    {"id":"learning","name":["交互学习","Hands-on learning"],"description":["把知识变成小实验","Learn through experiments"],"ids":["anatomy","aetherviz","openmaic"],"tone":"blue"},
    {"id":"agents","name":["Agent 世界","AI agents"],"description":["观察智能如何协作","See how agents work together"],"ids":["mirofish","geo-sleuth","ruview","g1-racer"],"tone":"rose"}
  ];
  const topics = topicData.map(t=>({...t, name:tr(...t.name), description:tr(...t.description)}));
  const topicProjects = t => curated().filter(p=>!p.archived && (t.ids.includes(p.id)||p.category===t.id));
  const editorPicks = () => [...curated().filter(p=>p.evaluation&&p.evaluation.score>=70)
    .sort((a,b)=>b.evaluation.score-a.evaluation.score),...['anatomy','kurocat','cowart'].map(find).filter(Boolean)]
    .filter((p,i,list)=>!p.archived && list.findIndex(item=>item.id===p.id)===i).sort(byCover).slice(0,3);
  const account = window.ATLAS_ACCOUNT;
  function readSaved() {
    if (account && !account.ready) return new Set();
    if (account?.user) return new Set(account.favorites);
    try {
      const value = JSON.parse(localStorage.getItem('atlas-favorites-v2') || '[]');
      return new Set(Array.isArray(value) ? value.filter(id=>typeof id==='string') : []);
    } catch { return new Set(); }
  }
  let saved = readSaved();
  let query = '', routeName = 'discover', target;
  const stars = n => !Number.isFinite(n) ? tr('待更新',"Pending") : n >= 1000 ? (n/1000).toFixed(1).replace(/\.0$/,'')+'k' : String(n);
  const date = value => value && Number.isFinite(Date.parse(value)) ? new Intl.DateTimeFormat(tr('zh-CN','en-US'),{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(value)) : tr('待核对',"Pending");
  const shortDate = value => {
    if (window.ATLAS_I18N?.locale?.messages && Number.isFinite(Date.parse(value)))
      return new Intl.DateTimeFormat(tr('zh-CN','en-US'), {timeZone:'Asia/Shanghai',month:'numeric',day:'numeric'}).format(new Date(value));
    const formatted = date(value);
    return formatted.length === 10 ? (en ? formatted.slice(0,5) : formatted.slice(5)) : formatted;
  };
  const hot = () => [...projects].sort((a,b) => (repositories[b.id]?.stars ?? -1) - (repositories[a.id]?.stars ?? -1));
  const latest = () => [...projects].sort((a,b) => (Date.parse(repositories[b.id]?.createdAt)||0) - (Date.parse(repositories[a.id]?.createdAt)||0));
  // Editorial choices reference live catalog identities. No copies of media or repository stats.
  const features = [
    {id:'gh-repo-1491146784', key:'candela', media:'7327cb1667a4', label:tr('角色动画',"Character animation"),
      copy:tr('用一张立绘做出变身动画。烛火逐盏亮起，金色羽翼在角色身后展开。',"Animate a single portrait. Candles flicker to life one by one as golden wings unfold behind the character.")},
    {id:'gh-repo-1477426819', key:'valley', media:'831b029d67c3', label:tr('三维动画',"3D animation"),
      copy:tr('四层纸片叠出一座山谷。镜头向前移动时，近处的树梢和远处的群山错落而过。',"Four paper layers form a valley. As you move forward, treetops glide past the distant mountains.")},
    {id:'joyai-echo', key:'radio', media:'9681613904a2', label:tr('视听世界',"Sound design"),
      copy:tr('一间老屋，一台收音机。让音乐和对白跟着镜头一起，讲完一段故事。',"An old house, a radio and a story told through music and dialogue that follow the camera.")},
    {id:'gh-repo-1422602820', key:'music', media:'a04ef85a2c6b', label:tr('音乐编程',"Music coding"),
      copy:tr('放一首歌，观察它怎样把鼓点、贝斯和和弦逐行写成可以播放的代码。',"Play a song and watch the drums, bass and chords turn into playable code, line by line.")},
    {id:'kurocat', key:'cat', media:'6ead15308f97', label:tr('桌面陪伴',"Desktop pets"),
      copy:tr('敲键盘攒鱼竿，出海钓鱼，再把收获喂给桌面上的小黑猫。',"Type to earn fishing rods, head out to sea and feed your catch to the little black cat on your desktop.")}
  ];
  const coversById = new Map([
    ...features.map(f=>[f.id,f.media]),
    ['gh-repo-1491146784','d75618b14593'], ['anatomy','b576f05da526'],
    ['geo-sleuth','222c2ae51425'], ['gh-repo-451809672','5a88d1e58e49'],
    ['gh-repo-1325479147','254bc614643b'], ['aora-bot','65390dd9972e']
  ]);
  let chosenFeature, reelOrder;
  const openingMedia = p => {
    // If the projector had to switch images, open the demo the visitor actually saw.
    const alternate=$('.cinema img[data-alternate]');
    if(alternate?.dataset.cover===p.id){
      const shown=p.media.find(m=>m.id===alternate.dataset.alternate);
      if(shown)return shown;
    }
    const selection=availableFeatures().find(f=>f.id===p.id) || features.find(f=>f.id===p.id);
    return selection && p.media.find(m=>m.id===selection.media && !m.unavailable);
  };
  // Verified variants from the same author. Never rewrite arbitrary third-party hosts.
  function originals(m) {
    const url = m?.url || '';
    if (/^https:\/\/raw\.githubusercontent\.com\/flowith-ai\/vibe-puppet\/main\/docs\/media\/(candela|card)\.gif$/.test(url)) {
      return {poster:url.replace(/gif$/,'jpg'), video:url.replace(/gif$/,'mp4')};
    }
    if (url.startsWith('https://raw.githubusercontent.com/igr/gart/main/arts/')) {
      return {image:url.replace(/_thumb\.(png|jpe?g)$/i,'.$1')};
    }
    if (url==='https://raw.githubusercontent.com/brainfish-ai/motion/main/assets/demos/paper-valley.gif') {
      return {card:url.replace('assets/demos/paper-valley.gif','apps/docs/public/renders/demos/paper-valley.webp')};
    }
    return {image:safe(m?.fullUrl)};
  }
  const coverURL=m=>m?.unavailable?'':m?.poster || (['image','gif'].includes(m?.kind)?m.url:'');
  function previews(m,small=false) {
    if(!m || m.unavailable)return [];
    const large=typeof m.preview==='string' && /^\/previews\/[a-f0-9]{64}\.webp$/.test(m.preview) && m.preview;
    const thumb=typeof m.thumbnail==='string' && /^\/previews\/[a-f0-9]{64}-sm\.webp$/.test(m.thumbnail) && m.thumbnail;
    return (small?[thumb,large]:[large,thumb]).filter(Boolean);
  }
  const limitedNetwork=()=>navigator.connection?.saveData || /^(slow-)?[23]g$/.test(navigator.connection?.effectiveType);
  const prefersStill=()=>limitedNetwork() || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  // Keep the scene identity with every retry. A film and its grid card can use different frames.
  function covers(p,filmMedia,small=!filmMedia) {
    const byId=id=>id && p.media.find(m=>m.id===id);
    const live=window.ATLAS_CATALOG?.state.online;
    const choices=new Set([byId(filmMedia),byId(coversById.get(p.id)),byId(p.featuredId),
      ...(live?[]:p.media.filter(m=>m.kind==='image')),...p.media]);
    const list=new Map();
    let limit;
    // An oversized cover can still have a lightweight alternative in the same project.
    const order=small && !filmMedia && live ?
      [...choices].sort((a,b)=>Number(!!previews(b).length)-Number(!!previews(a).length)) : choices;
    for(const m of order){
      const source=safe(coverURL(m));
      if(!source)continue;
      const local=previews(m,small), variant=originals(m);
      if(!limit)limit=3+local.length;
      // Only legacy offline catalogs still show uncached GIFs on cards.
      const skipGIF=(!filmMedia && (local.length || live)) || (local.length && prefersStill());
      const urls=[...local,safe(variant.poster || variant.image || (!filmMedia && variant.card)),source];
      for(const url of urls){
        if(!url || list.has(url))continue;
        if(skipGIF && ((m.kind==='gif' && url===source && !m.poster) || /\.gif(?:[?#]|$)/i.test(url)))continue;
        list.set(url,m);
      }
      if(list.size>=limit)break;
    }
    return Array.from(list,([url,media])=>({url,media})).slice(0,limit);
  }
  let stopPreview;
  // Keep the local frame visible while an official animation loads, including on failure.
  function animatePoster(frame,poster,url) {
    if(!url || prefersStill())return;
    frame.dataset.preview='1';
    const image=document.createElement('img');
    image.alt=poster.alt;
    image.decoding='async';
    image.fetchPriority='low';
    image.onload=async()=>{
      try{await image.decode?.();}catch{return;}
      if(!poster.isConnected)return;
      image.className=poster.className;
      Object.assign(image.dataset,poster.dataset);
      poster.replaceWith(image);
    };
    const observer=new IntersectionObserver(([entry])=>{
      if(!entry.isIntersecting || !poster.isConnected)return;
      observer.disconnect();
      image.src=url;
    });
    observer.observe(frame);
    stopPreview=()=>{
      observer.disconnect();
      image.onload=null;
      image.removeAttribute('src');
      stopPreview=null;
    };
  }
  function previewFilm() {
    const frame=$('.cinema .project-art[data-film-media]');
    if(!frame || frame.dataset.preview || frame.querySelector('[data-alternate]') || !('IntersectionObserver' in window))return;
    const m=find(frame.dataset.art)?.media.find(item=>item.id===frame.dataset.filmMedia);
    // Only the two verified short clips autoplay. Other official videos can be long.
    const clip=originals(m).video || (m?.url==='https://kurocat.org/media/fishing-v519-18s.mp4' && m.url);
    const videoURL=clip || (m?.type==='video' && safe(m.url));
    if(!videoURL){
      const poster=frame.querySelector('img[data-ready=true][src^="/previews/"]');
      if(poster && m?.kind==='gif')animatePoster(frame,poster,safe(m.url));
      return;
    }
    frame.dataset.preview='1';
    const video=document.createElement('video'), toggle=document.createElement('button');
    video.muted=true;
    video.loop=true;
    video.playsInline=true;
    video.setAttribute('aria-hidden','true');
    video.className='film-preview';
    toggle.type='button';
    toggle.className='preview-toggle';
    const strip=$('.reel-strip');
    if(!strip)return;
    strip.append(toggle);
    frame.append(video);
    let active=false, paused=!clip || prefersStill();
    function update() {
      const play=paused || video.paused;
      toggle.setAttribute('aria-label',play?tr('播放大屏预览',"Play preview"):tr('暂停大屏预览',"Pause preview"));
      toggle.innerHTML=play?icon('play'):'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14M16 5v14"/></svg>';
    }
    function sync() {
      if(paused || !active || document.hidden)video.pause();
      else {
        if(!video.hasAttribute('src'))video.src=videoURL;
        video.play().catch(update);
      }
      update();
    }
    video.onplaying=()=>{video.classList.add('playing');update();};
    toggle.onclick=()=>{paused=!video.paused;sync();};
    const observer=new IntersectionObserver(([entry])=>{active=entry.isIntersecting;sync();});
    observer.observe(frame);
    document.addEventListener('visibilitychange',sync);
    stopPreview=()=>{
      observer.disconnect();
      document.removeEventListener('visibilitychange',sync);
      video.onerror=null;
      video.pause();
      video.removeAttribute('src');
      video.load();
      video.remove();
      toggle.remove();
      stopPreview=null;
    };
    video.onerror=stopPreview;
    update();
  }
  function art(p, eager=false, filmMedia=null) {
    const url=covers(p,filmMedia)[0]?.url;
    const priority=filmMedia?' fetchpriority="high"':!eager && url?.startsWith('/previews/')?' fetchpriority="low"':'';
    const marker=filmMedia?' data-film-media="'+esc(filmMedia)+'"':'';
    const fallback=filmMedia===null?p.name:tr('暂无可用封面','No preview available');
    return `<span class="project-art" data-art="${esc(p.id)}"${marker}><span class="art-fallback" aria-hidden="true">${icon('spark')}<span>${esc(fallback)}</span></span>`+
      (url?`<img src="${esc(url)}" alt="${esc(p.name)+tr(' 官方展示',' official demo')}" loading="${eager?'eager':'lazy'}" decoding="async" data-cover="${esc(p.id)}"${priority}>`:'')+'</span>';
  }
  // Warm only local thumbnails on the existing elements. Never create a second request per card.
  async function warmThumbnails(pending) {
    // Network estimates also include slow responses from remote authors.
    // Keep small local stills independent of the original animation policy.
    while(pending.length && !navigator.connection?.saveData){
      // Yield to the first paint, then let network/decode speed pace each group.
      await new Promise(resolve=>setTimeout(resolve,16));
      if(!pending[0].isConnected)return;
      await Promise.allSettled(pending.splice(0,8).map(img=>{
        if(img.complete || !img.isConnected || !img.getAttribute('src')?.startsWith('/previews/'))return;
        img.loading='eager';
        return img.decode?.();
      }));
    }
  }
  function bindCovers(root=document, still=false) {
    const pending=[];
    root.querySelectorAll('img[data-cover]').forEach(img=>{
      if(img.dataset.bound)return; img.dataset.bound='1';
      const project=find(img.dataset.cover);
      const filmMedia=img.parentElement.dataset.filmMedia;
      const list=project?covers(project,filmMedia):[];
      if(img.loading==='lazy' && list.length && list[0].url===list[0].media.thumbnail)pending.push(img);
      let attempt=0;
      const ready=()=>{
        // Keep panoramic wordmarks and very tall screens inside their frame.
        const aspect=img.naturalWidth/img.naturalHeight;
        img.classList.toggle('fit-inside',aspect>2 || aspect<.5);
        img.dataset.ready='true';
        const feature=attempt>0 && img.closest('.feature');
        if(feature){
          const alternate=list[attempt]?.media;
          if(alternate && alternate.id!==filmMedia){
            img.dataset.alternate=alternate.id;
            feature.querySelector('.film p').textContent=project.subtitle;
          }
        }
        if(!still && img.isConnected && filmMedia)previewFilm();
      };
      const retry=()=>{
        delete img.dataset.ready;
        if(++attempt<list.length){
          if(!filmMedia)img.loading='lazy';
          img.src=list[attempt].url;
        }
        else {
          img.hidden=true;
          if(!still && img.isConnected && filmMedia)previewFilm();
        }
      };
      if(img.complete && img.naturalWidth){ready();return;}
      img.addEventListener('load',ready,{once:true});
      img.addEventListener('error',retry);
    });
    void warmThumbnails(pending);
    if(!still && !$('.cinema img'))previewFilm();
  }
  function starLabel(p, liked) {
    if(liked)return tr('取消本站 Star · ',"Unstar on GitSteam · ")+p.name;
    return (account?.github?.connected?tr('Star 并同步到 GitHub · ',"Star and sync to GitHub · "):'Star · ')+p.name;
  }
  function saveButton(p, extra='') {
    const liked=saved.has(p.id);
    const label=esc(starLabel(p,liked));
    return `<button class="save-button ${extra}" data-save="${esc(p.id)}" type="button" aria-pressed="${liked}" title="${label}" aria-label="${label}">
      ${icon('star')}${extra?'<span>'+(liked?tr('已 Star',"Starred"):'Star')+'</span>':''}</button>`;
  }
  function syncOption(p) {
    const gh=account?.github;
    if(routeName!=='saved'||!gh?.connected)return '';
    return gh.synced.includes(p.id)?'<span class="star-receipt">'+tr('已同步到 GitHub','Synced to GitHub')+'</span>':
      `<button class="star-sync" data-sync="${esc(p.id)}" type="button" aria-label="${tr(`同步 ${esc(p.name)} 到 GitHub`,`Sync ${esc(p.name)} to GitHub`, "syncName", esc(p.name))}">${tr('同步到 GitHub',"Sync to GitHub")}</button>`;
  }
  const starCount=p=>`<span class="star-number" title="${esc(repositories[p.id]?.stars?.toLocaleString(tr('zh-CN','en-US'))??tr('待更新',"Pending"))} ${tr('GitHub Star','GitHub stars')}">${icon('star')}${esc(stars(repositories[p.id]?.stars))}</span>`;
  const sectionLink = name => esc(window.ATLAS_I18N?.sectionLink?.(name) || '#' + name);
  const projectLink = id => esc(window.ATLAS_I18N?.projectLink?.(id) || '#' + encodeURIComponent(id));
  function card(p,eager=false) {
    const destination=projectLink(p.id);
    const uses=window.ATLAS_SEARCH?.classify?.(p).uses || [];
    const purpose=uses.find(key=>selection.purpose.has(key)) || (p.category && uses[0]);
    const label=purpose && purpose!=='other' ? filterGroups.purpose[1][purpose] : p.tags[0];
    return `<article class="discovery-card">
      <div class="card-cover">
        <a class="cover-link" href="${destination}" aria-label="${tr(`查看 ${esc(p.name)} 的演示`,`Watch the ${esc(p.name)} demo`, "watchName", esc(p.name))}">${art(p,eager)}
          ${p.media.length?`<span class="media-total" title="${tr('项目媒体总数',"Total media items")}">${icon('layers')}${p.media.length}</span>`:''}
          <span class="cover-play">${icon('play')}</span>
        </a>${saveButton(p)}
      </div>
      <div class="card-meta"><a class="card-name" title="${esc(p.name)}" href="${destination}">${esc(p.name)}</a>${starCount(p)}</div>
      <p class="card-description" title="${esc(p.subtitle)}">${esc(p.subtitle)}</p>
      <div class="card-foot"><span>${esc(label)}</span>
        <a href="${esc(safe(p.repo))}" target="_blank" rel="noopener noreferrer" aria-label="${tr(`在 GitHub 查看 ${esc(p.name)}`,`View ${esc(p.name)} on GitHub`, "repoName", esc(p.name))}">GitHub${icon('external')}</a>
      </div>${syncOption(p)}</article>`;
  }
  const cards = (list,eager=false)=>list.map((p,i)=>card(p,eager&&i<5)).join('');
  const grid = (list,eager=false)=>'<div class="recommend-grid">'+cards(list,eager)+'</div>';
  const heading = (title,description='',tail='')=>'<div class="section-heading"><div><h2>'+esc(title)+'</h2>'+(description?'<p>'+esc(description)+'</p>':'')+'</div>'+tail+'</div>';
  const pageTitle = (title,description,action='')=>'<div class="discovery-title"><div><h1>'+esc(title)+'</h1><p>'+esc(description)+'</p></div>'+action+'</div>';
  const risingTitle = tr('飙升榜','Rising');
  const risingSummary = tr('按近一天 GitHub Star 增量排序','By daily GitHub star gain');
  function risingEmpty() {
    const state = window.ATLAS_CATALOG?.state;
    if (state?.ready===false && state.catalogVersion==null) return tr('正在读取榜单…','Loading charts…');
    if (state?.catalogError) return tr('暂时无法读取最新榜单，请稍后刷新。','Charts are unavailable. Reload the page later.');
    return tr('暂时没有可核实的增长。下次核对 Star 后会再更新。','No verified gains yet. Check back after the next star count.');
  }
  function rising() {
    const now = Date.now();
    return projects.filter(p=>{
      const signal = repositories[p.id]?.rising;
      if (!Number.isSafeInteger(signal?.gain) || signal.gain<=0) return false;
      const age = now-Date.parse(signal.checkedAt);
      return age >= -60000 && age < (signal.source==='trending' ? 24 : 12)*3600000;
    }).sort((a,b)=>repositories[b.id].rising.gain-repositories[a.id].rising.gain);
  }
  const gainLabel = p => '+'+repositories[p.id].rising.gain.toLocaleString(tr('zh-CN','en-US'));
  function gainSource(signal) {
    const at = new Intl.DateTimeFormat(tr('zh-CN','en-US'),{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',
      hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(signal.checkedAt));
    const period = signal.source==='trending' ? 'GitHub Trending'
      : Math.round((Date.parse(signal.checkedAt)-Date.parse(signal.since))/3600000)+' h';
    return '<small class="gain-source">'+esc(period+' · '+at)+'</small>';
  }
  function chartRow(p,i,mode) {
    return '<li><span class="rank-number">'+String(i+1).padStart(2,'0')+'</span><a class="rank-project" href="'+projectLink(p.id)+'">'+art(p)+'<span><strong>'+esc(p.name)+'</strong><small>'+esc(p.subtitle)+'</small></span></a><span class="rank-value">'+(mode==='new'?esc(shortDate(repositories[p.id]?.createdAt)):mode==='editor'?'':mode==='rising'?gainLabel(p):esc(stars(repositories[p.id]?.stars)))+'</span>'+saveButton(p)+'</li>';
  }
  function charts() {
    const data=[
      {title:risingTitle,subtitle:risingSummary,tone:'rose',items:rising().slice(0,3),mode:'rising',link:'#charts/rising',action:tr('查看完整飙升榜','See all rising projects'),icon:'rising'},
      {title:tr('热度榜',"Most starred"),subtitle:tr('按 GitHub 累计 Star',"By total GitHub stars"),tone:'apricot',items:hot().slice(0,3),mode:'hot',link:'#charts/hot',action:tr('查看完整热度榜',"See the full chart"),icon:'chart'},
      {title:tr('新作榜',"Newest"),subtitle:tr('按仓库创建时间',"By repository creation date"),tone:'blue',items:latest().slice(0,3),mode:'new',link:'#charts/new',action:tr('查看完整新作榜',"See all new projects"),icon:'clock'},
      {title:tr('灵感推荐',"Top picks"),subtitle:tr('看实际演示，也看能借鉴的做法',"Demos with ideas you can reuse"),tone:'iris',items:editorPicks(),mode:'editor',link:sectionLink('topics'),action:tr('探索更多创意专题',"Explore topics"),icon:'spark'}
    ];
    return '<div class="chart-grid">'+data.map(c=>'<section class="chart-card chart-'+c.tone+'"><div class="chart-title"><div><h3>'+c.title+'</h3><p>'+c.subtitle+'</p></div>'+icon(c.icon)+'</div>'+
      (c.mode==='rising'&&!c.items.length?'<p class="rising-empty">'+risingEmpty()+'</p>':'<ol>'+c.items.map((p,i)=>chartRow(p,i,c.mode)).join('')+'</ol>')+
      '<a class="chart-more" href="'+c.link+'">'+c.action+icon('chevron')+'</a></section>').join('')+'</div>';
  }
  function topicCards() {
    return '<div class="topic-grid">'+topics.map(t=>'<a class="topic-tile topic-'+t.tone+'" href="'+sectionLink('topic/'+t.id)+'"><span class="topic-mosaic">'+topicProjects(t).slice(0,3).map(p=>art(p)).join('')+'</span><strong>'+t.name+'</strong><span class="topic-description">'+t.description+'</span><span class="topic-count">'+count(topicProjects(t).length)+icon('chevron')+'</span></a>').join('')+'</div>';
  }
  const filterGroups = {
    purpose:[tr('用途','Use case'),{
      companion:tr('AI 陪伴','AI companions'), images:tr('图像设计','Graphic design'),
      animation:tr('视频动画','Video & animation'), music:tr('音乐音频','Music & audio'),
      modeling:tr('3D 创作','3D creation'), games:tr('游戏开发','Game development'),
      productivity:tr('效率工具','Productivity'), agents:tr('智能体','AI agents'),
      learning:tr('教育学习','Education'), robotics:tr('硬件机器人','Robotics & hardware'),
      coding:tr('创意编程','Creative coding'), resources:tr('资源合集','Collections'), other:tr('其他用途','Other uses')
    }],
    method:[tr('使用方式','Access'),{
      online:tr('在线体验','Try online'), install:tr('下载安装','Download & install'), setup:tr('部署配置','Setup required'),
      code:tr('编程使用','Write code'), hardware:tr('需要硬件','Hardware required'), reading:tr('浏览资料','Browse resources')
    }],
    platform:[tr('平台','Platform'),{web:tr('网页','Web'),windows:'Windows',mac:'macOS',linux:'Linux',android:'Android',ios:'iOS'}]
  };
  const selection = {purpose:new Set(),method:new Set(),platform:new Set()};
  // Keep only option IDs on this history entry, so a return from a project or
  // a language switch restores filters without sending a search term to the server.
  function rememberFilters() {
    const choices = Object.fromEntries(Object.entries(selection).map(([key,set])=>[key,[...set]]));
    try {
      window.history?.replaceState({...window.history.state,gitsteamFilters:{route:routeName,choices}},'');
    } catch { /* A disabled history API must not prevent filtering. */ }
  }
  function restoreFilters(route) {
    const previous = window.history?.state?.gitsteamFilters;
    const retain = route==='search' || (route==='all' && routeName==='search');
    if (previous?.route!==route && retain) return;
    for (const [key,set] of Object.entries(selection)) {
      set.clear();
      const values = previous?.route===route && previous.choices?.[key];
      if (Array.isArray(values)) for (const id of values) if (Object.hasOwn(filterGroups[key][1],id)) set.add(id);
    }
  }
  const hasFilters = () => Object.values(selection).some(set=>set.size);
  const matches = p => !hasFilters() || window.ATLAS_SEARCH.matchesFilters(window.ATLAS_SEARCH.classify(p),selection);
  let sourceList = [];
  const clearLabel = tr('清空筛选','Clear filters');
  function filteredGrid(list) {
    if (!list.length && hasFilters()) return '<div class="no-filter-match"><strong>'+
      tr('没有符合这些条件的项目','No projects match these filters')+'</strong><p>'+
      tr('取消一项限制，或清空筛选查看原列表。','Remove a condition or clear the filters to see the original list.')+
      '</p><button type="button" class="button" data-clear-filters>'+clearLabel+'</button></div>';
    return grid(list,true);
  }
  function filterSection(list, expanded=false) {
    sourceList = list;
    if (hasFilters() && window.history?.state?.gitsteamFilters?.route!==routeName) rememberFilters();
    const result = list.filter(matches);
    const rows = Object.entries(filterGroups).map(([group,[label,options]])=>{
      const buttons = Object.entries({'':tr('不限','Any'),...options}).map(([key,name])=>{
        if (key==='other' && !selection.purpose.has(key) && !list.some(p=>window.ATLAS_SEARCH?.classify?.(p).uses.includes(key))) return '';
        const pressed = key ? selection[group].has(key) : !selection[group].size;
        return '<button type="button" data-facet="'+group+'" data-choice="'+key+'" aria-pressed="'+pressed+'">'+esc(name)+'</button>';
      }).join('');
      return '<div class="facet-row" role="group" aria-label="'+esc(label)+'"><strong>'+esc(label)+'</strong><div>'+buttons+'</div></div>';
    }).join('');
    return '<section class="filter-library"><details class="project-filters"'+(expanded||hasFilters()?' open':'')+'>'+
      '<summary>'+icon('filters')+tr('筛选项目','Filter projects')+icon('chevron')+'</summary><div class="facet-options">'+rows+
      '</div></details><div class="filter-summary"><span role="status">'+count(result.length)+'</span>'+
      '<button data-clear-filters type="button"'+(hasFilters()?'':' hidden')+'>'+clearLabel+'</button></div>'+
      '<div class="filter-results">'+filteredGrid(result)+'</div></section>';
  }
  function changeFilters(button) {
    const group = button.dataset.facet, value = button.dataset.choice;
    const root = button.closest('.filter-library');
    if (!root) return;
    if (group) {
      const set = selection[group];
      if (!value) set.clear();
      else if (set.has(value)) set.delete(value);
      else set.add(value);
    } else Object.values(selection).forEach(set=>set.clear());
    rememberFilters();
    root.querySelectorAll('[data-facet]').forEach(el=>{
      const set=selection[el.dataset.facet], key=el.dataset.choice;
      el.setAttribute('aria-pressed',String(key?set.has(key):!set.size));
    });
    const result = sourceList.filter(matches);
    $('.filter-summary span',root).textContent=count(result.length);
    $('.filter-summary button',root).hidden=!hasFilters();
    const region=$('.filter-results',root);
    region.innerHTML=filteredGrid(result);
    bindCovers(region);
    if (!group) $('summary',root).focus();
  }
  // Move the indicator between its actual positions, including variable-width labels.
  function selectFilter(button) {
    const toolbar = button.parentElement;
    const previous = toolbar.querySelector('[aria-pressed="true"]');
    if (previous===button) return;
    const start = previous?.querySelector('.filter-line')?.getBoundingClientRect();
    previous?.setAttribute('aria-pressed','false');
    button.setAttribute('aria-pressed','true');
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (toolbar.scrollWidth>toolbar.clientWidth) {
      const bounds = toolbar.getBoundingClientRect(), tab = button.getBoundingClientRect();
      const left = Math.min(0,tab.left-bounds.left) + Math.max(0,tab.right-bounds.right);
      if (left) toolbar.scrollBy({left,behavior:reduce?'instant':'smooth'});
    }
    const line = button.querySelector('.filter-line');
    if (reduce || !start?.width || !line?.animate) return;
    const end = line.getBoundingClientRect();
    if (!end.width) return;
    const offset = start.left-end.left;
    line.animate([
      {transform:`translateX(${offset}px) scaleX(${start.width/end.width})`},
      {transform:'none'}
    ], {duration:300,easing:'cubic-bezier(.2,.85,.2,1)'});
  }
  const pad=n=>String(n).padStart(2,'0');
  function featureFor(p) {
    // Editorial copy describes a particular scene. Never reuse it for a different image.
    if(p.id==='gh-repo-1498647252' && p.media.some(m=>m.id==='ac500d3a8658' && !m.unavailable)){
      return {id:p.id,key:'gitsteam',media:'ac500d3a8658',label:tr('项目发现','Project discovery'),
        copy:tr('先看演示，再读上手指南。把想试的 GitHub 项目收藏起来，随时回来继续探索。',
          'Watch demos, read guides and star the GitHub projects you want to try next.')};
    }
    const pick=features.find(f=>f.id===p.id);
    if(pick && p.media.some(m=>m.id===pick.media && !m.unavailable))return pick;
    const preferred=p.media.find(m=>m.id===(pick?.media || coversById.get(p.id)));
    const media=safe(coverURL(preferred))?preferred:p.media.find(m=>m.id===p.featuredId && safe(coverURL(m))) ||
      p.media.find(m=>safe(coverURL(m))) ||
      p.media.find(m=>!m.unavailable && m.type==='video' && safe(m.url));
    return {id:p.id,key:'project-'+p.id,media:media?.id || '',label:p.tags[0] || 'GitHub',copy:p.subtitle};
  }
  function featuredPoster(p) {
    const url=covers(p,featureFor(p).media,true)[0]?.url || '';
    return url.startsWith('/previews/') && safe(window.location?.origin) ? new URL(url,window.location.origin).href : url;
  }
  function featuredStill(node, p) {
    const f=featureFor(p);
    node.dataset.feature=f.key;
    node.innerHTML='<div class="cinema">'+art(p,true,f.media)+'</div><div class="film"><strong>'+esc(p.name)+'</strong><p>'+esc(f.copy)+'</p></div>';
    bindCovers(node,true);
  }
  function availableFeatures() {
    const ids=window.ATLAS_CATALOG?.state.featuredIds;
    if(Array.isArray(ids)){
      const live=[...new Set(ids)].map(find).filter(p=>p && !p.archived).slice(0,5);
      if(live.length)return live.map(featureFor);
    }
    // Static sites, offline seeds, and older catalogs only have the original picks.
    return features.filter(f=>!find(f.id)?.archived && find(f.id)?.media.some(m=>m.id===f.media && !m.unavailable));
  }
  function featureView(reels, selected) {
    const p=find(selected.id);
    const name=esc(p.name);
    const href=projectLink(selected.id);
    const hasMedia=p.media.some(m=>!m.unavailable);
    const stats=hasMedia?`<span>${p.media.length}${tr(' 项演示',p.media.length===1?' demo':' demos')}</span><i></i>`:'';
    const action=hasMedia?tr('观看演示','Watch demo'):tr('查看项目','View project');
    const label=hasMedia?tr(`打开 ${name} 的演示`,`Open the ${name} demo`, "openName", name):tr(`查看 ${name}`,`View ${name}`, "viewName", name);
    const current=reels.indexOf(selected);
    const controls=reels.length>1?`
      <div class="reel-strip" role="group" aria-label="${tr('选择推荐项目',"Choose a featured project")}">
        ${reels.map((f,i)=>`<button type="button" data-reel="${i}" aria-pressed="${i===current}" aria-label="${tr(`切换到 ${esc(find(f.id).name)}`,`Show ${esc(find(f.id).name)}`, "showName", esc(find(f.id).name))}"><span></span></button>`).join('')}
      </div>
      <div class="reel-pager">
        <button type="button" data-step="-1" aria-label="${tr('上一个推荐',"Previous featured project")}">${icon('chevron')}</button>
        <span>${pad(current+1)} <i>/</i> <em>${pad(reels.length)}</em></span>
        <button type="button" data-step="1" aria-label="${tr('下一个推荐',"Next featured project")}">${icon('chevron')}</button>
      </div>`:'<div class="reel-strip"></div>';
    return `<a class="cinema" tabindex="-1" href="${href}" aria-label="${label}">${art(p,true,selected.media)}</a>
      <div class="film">
        <h1${p.name.length>12?' class="long-name" title="'+name+'"':''}>${name}</h1>
        <div class="film-meta"><span>${esc(selected.label)}</span><i></i>${stats}${starCount(p)}</div>
        <p>${esc(selected.copy)}</p>
        <div class="film-actions"><a href="${href}" class="hero-button">${icon(hasMedia?'play':'chevron')}${action}</a>${saveButton(p,'film-save')}</div>
      </div>${controls}`;
  }
  function moreDemos(reels,selected) {
    const ids=reels.map(f=>f.id);
    return [...ids.filter(id=>id!==selected?.id).map(find), ...curated().filter(p=>!p.archived && !ids.includes(p.id))].sort(byCover);
  }
  function changeReel(button) {
    const reels=availableFeatures();
    const feature=$('.feature');
    if(!feature||!reels.length)return;
    const index=reels.findIndex(f=>f.key===feature.dataset.feature);
    const step=button.dataset.step;
    const next=step ? (index+Number(step)+reels.length)%reels.length : Number(button.dataset.reel);
    if(next===index || !reels[next])return;
    const selected=reels[next];
    stopPreview?.();
    chosenFeature=selected.id;
    feature.dataset.feature=selected.key;
    feature.innerHTML=featureView(reels,selected);
    const list=$('.more-demos .recommend-grid');
    list.innerHTML=cards(moreDemos(reels,selected),true);
    bindCovers(feature);
    bindCovers(list);
    feature.querySelector(step?`[data-step="${step}"]`:`[data-reel="${next}"]`).focus({preventScroll:true});
    $('#announcer').textContent=tr(`推荐 ${next+1} / ${reels.length}，${find(selected.id).name}。${selected.copy}`,
      `Featured project ${next+1} of ${reels.length}, ${find(selected.id).name}. ${selected.copy}`, "featureStatus", next+1, reels.length, find(selected.id).name, selected.copy);
  }
  function home(restore) {
    const state=window.ATLAS_CATALOG?.state;
    if(state && !state.ready && state.catalogVersion==null && !state.featuredIds?.length){
      return `<section class="feature" aria-busy="true"><p role="status">${tr('正在读取推荐项目…','Loading featured projects…')}</p></section>`;
    }
    const reels=availableFeatures();
    const order=JSON.stringify(reels.map(f=>f.id));
    if (restore) chosenFeature=restore.feature;
    else if(reelOrder!==order)chosenFeature=undefined;
    reelOrder=order;
    const selected=reels.find(f=>f.id===chosenFeature)||reels[0];
    const feature=selected?`<section class="feature" aria-label="${tr('精选演示',"Featured demos")}" data-feature="${esc(selected.key)}">${featureView(reels,selected)}</section>`:pageTitle(tr('发现灵感',"Discover"),tr('看看这些项目能做什么。',"See what these projects can do."));
    const link=`<a class="section-link" href="#all">${icon('filters')}${tr('筛选全部项目','Filter all projects')}${icon('chevron')}</a>`;
    const locale = window.ATLAS_I18N?.locale;
    const shortcuts = locale?.messages ? '<nav class="home-topics" aria-label="'+tr('专题','topicsNav')+'">'+
      topics.map(t=>'<a href="'+sectionLink('topic/'+t.id)+'">'+esc(t.name)+'</a>').join('')+
      '<a href="'+sectionLink('charts')+'">'+tr('榜单','Charts')+icon('chevron')+'</a></nav>' : '';
    return feature+shortcuts+`<section class="more-demos">${heading(tr('更多演示',"More demos"),'',link)}${grid(moreDemos(reels,selected),true)}</section>`;
  }
  function library() {
    return pageTitle(tr('全部项目',"All projects"),tr('同一行可多选，不同行的条件同时生效。','Select several options per row. Results must match each selected row.'))+
      filterSection(curated(),true);
  }
  function ranking(mode) {
    const isNew=mode==='new', isRising=mode==='rising', list=isRising?rising():isNew?latest():hot();
    const tabs={rising:risingTitle,hot:tr('热度榜','Most starred'),new:tr('新作榜','Newest')};
    const title=isRising?risingTitle:isNew?tabs.new:tabs.hot;
    const subtitle=isRising?risingSummary:tr('在当前 '+projects.length+' 个项目中，'+(isNew?'按 GitHub 仓库创建时间排列。':'按 GitHub 累计 Star 排列。'),
      count(projects.length)+(isNew?' sorted by repository creation date.':' sorted by total GitHub stars.'), isNew?'rankNew':'rankHot', projects.length);
    const lastCheck=list.reduce((last,p)=>{
      const repo=repositories[p.id];
      const stamp=repo?.starsCheckedAt||repo?.checkedAt;
      return Date.parse(stamp)>(Date.parse(last)||0)?stamp:last;
    },snapshot.checkedAt);
    const note=isRising ? tr('只统计已收录项目。优先比较相隔约一天的 Star 数，数据不足时采用 GitHub Trending 日榜增量。时间为北京时间。',
      'Listed projects only. We compare counts about a day apart or use GitHub Trending daily gains when history is missing. Times are UTC+8.')
      : tr('最近有资料更新于 ',"Last catalog update on ")+esc(date(lastCheck))+tr(' · 各项目核对日期见详情，不代表 GitHub 全站排行或本周涨幅。'," · See each project for its last check. Rankings cover this catalog only and show totals, not weekly growth.");
    const heading=pageTitle(title,subtitle)+'<div class="ranking-tabs">'+Object.entries(tabs).map(([key,label])=>
      '<a href="#charts/'+key+'" '+(mode===key?'aria-current="page"':'')+'>'+label+'</a>').join('')+'</div><p class="snapshot-note">'+note+'</p>';
    if(isRising&&!list.length)return heading+'<p class="rising-empty">'+risingEmpty()+'</p>';
    const column=isRising?tr('Star 增量','Star gain'):isNew?tr('仓库创建时间','Created'):'GitHub Star';
    return heading+'<div class="ranking-table"><div class="ranking-table-head"><span>'+tr('排名 / 项目',"Rank / Project")+'</span><span>'+tr('创意方向',"Topic")+'</span><span>'+column+'</span><span>Star</span></div>'+
      list.map((p,i)=>{
        const repo=repositories[p.id];
        const value=isRising?gainLabel(p):isNew?esc(date(repo?.createdAt)):icon('star')+esc((repo?.stars??tr('待更新',"Pending")).toLocaleString(tr('zh-CN','en-US')));
        return '<div class="ranking-table-row"><span class="table-project"><span class="rank-number">'+String(i+1).padStart(2,'0')+'</span><a href="'+projectLink(p.id)+'">'+art(p)+
          '<span><strong>'+esc(p.name)+'</strong><small>'+esc(p.subtitle)+'</small>'+(isRising?gainSource(repo.rising):'')+'</span></a></span><span class="table-topic">'+esc(p.tags[0])+
          '</span><span class="table-value">'+value+'</span>'+saveButton(p)+'</div>';
      }).join('')+'</div>';
  }
  const empty=(title,description)=>'<div class="discovery-empty">'+icon('folder')+'<h2>'+esc(title)+'</h2><p>'+esc(description)+'</p><a class="button button-primary" href="#discover">'+tr('返回发现页',"Back to Discover")+'</a></div>';
  function activateNav(route) {
    const key=route.startsWith('charts')?'charts':route.startsWith('topic')?'topics':route;
    document.querySelectorAll('[data-main-nav]').forEach(a=>{if(a.dataset.mainNav===key)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
  }
  function listingState() {
    return {query:routeName==='search'?query:'', feature:chosenFeature,
      expanded:$('.project-filters')?.open};
  }
  function render(node,route='discover',restore) {
    stopPreview?.();
    if (route==='search' && restore) {
      query=restore.query;
      $('#global-search').value=query;
      $('#global-search-clear').hidden=!query;
    }
    if(route!=='search' && query){
      query='';
      $('#global-search').value='';
      $('#global-search-clear').hidden=true;
    }
    if (restore || route!==routeName) restoreFilters(route);
    target=node;routeName=route;activateNav(route);document.body.classList.remove('is-project');
    if(route==='updates')window.ATLAS_UPDATES.render(node);
    else if(route==='feedback')window.ATLAS_FEEDBACK.render(node);
    else if(route==='discover')node.innerHTML=home(restore);
    else if(route==='charts')node.innerHTML=pageTitle(tr('灵感排行榜',"Charts"),tr('看哪些项目最近涨得快、最受欢迎，或刚刚发布。','Explore rising, popular and newly created projects.'))+charts()+'<p class="snapshot-note">'+tr('榜单只比较 GitSteam 已收录的项目。','Charts cover projects listed on GitSteam only.')+'</p>';
    else if(route.startsWith('charts/'))node.innerHTML=ranking(route.split('/')[1]);
    else if(route==='latest')node.innerHTML=pageTitle(tr('最新项目',"Latest projects"),tr('按 GitHub 仓库创建时间排列，发现这批项目中的新面孔。',"Browse the newest GitHub repositories in this collection."))+grid(latest(),true);
    else if(route==='topics')node.innerHTML=pageTitle(tr('灵感专题',"Topics"),tr('从一个方向，找到一组可以一起思考的创意。',"Find related projects and explore different takes on the same idea."),'<a class="section-link" href="#all">'+icon('filters')+tr('筛选全部项目','Filter all projects')+'</a>')+topicCards();
    else if(route.startsWith('topic/')){const t=topics.find(t=>t.id===route.split('/')[1]);node.innerHTML=t?pageTitle(t.name,t.description)+filterSection(topicProjects(t)):empty(tr('这个专题尚未收录',"Topic unavailable"),tr('可以先从发现页选择其他专题。',"Go to Discover to explore other topics."));}
    else if(route==='saved'){
      const list=curated().filter(p=>saved.has(p.id));
      const gh=account?.github;
      const copy=gh?.connected?tr('新点的 Star 会同步到 GitHub @',"New Stars sync to GitHub @")+gh.login+tr('。取消只影响本站，已有项目可单独同步。',". Removing a Star only affects GitSteam. You can sync older Stars individually."):
        gh?.syncAvailable?tr('Star 已保存到本站。开启 GitHub 同步后，可以逐个同步已有项目。',"Your Stars are saved on GitSteam. Once sync is on, you can send older Stars to GitHub one at a time."):
        gh?tr('本站暂未配置 GitHub 同步，Star 只保存在本站账号中。',"GitHub sync is unavailable on this site. Your Stars stay on GitSteam."):
        account?.user?tr('Star 已保存在本站账号中。',"Your Stars are saved to your GitSteam account."):
        account?.offline?tr('账号服务暂时无法连接，当前显示本机 Star。',"We can’t reach the account service. Showing Stars saved in this browser."):tr('游客的 Star 只保存在当前浏览器。登录后可查看账号里的 Star。',"Guest Stars stay in this browser. Sign in to see your account’s Stars.");
      const prompt=account?.githubEnabled&&!gh?.connected&&(!gh||gh.syncAvailable)?'<button class="button" type="button" data-star-account>'+
        (gh?tr('设置 GitHub 同步',"Set up GitHub sync"):account.user?tr('关联 GitHub',"Link GitHub"):tr('登录或注册',"Sign in or sign up"))+'</button>':'';
      const legacy=window.location?.hostname==='gitsteam.51winwin.com' && account?.ready && !account.user
        ? '<a class="button" href="https://gitanidea.51winwin.com/local-stars">'+tr('查看旧网址的本机 Star',"View local Stars on the old site")+'</a>' : '';
      const githubLink=gh?'<a class="button" href="https://github.com/stars" target="_blank" rel="noopener noreferrer">'+
        tr('在 GitHub 查看以前的 Star','View older Stars on GitHub')+icon('external')+'</a>':'';
      node.innerHTML=pageTitle(tr('我的 Star',"My Stars"),copy,(prompt||legacy)+githubLink)+(list.length?grid(list,true):empty(tr('还没有 Star 的项目',"No starred projects yet"),tr('点击项目封面右上角的星标，把想继续研究的点子留在这里。',"Select the star on a project cover to save it here.")));
    }
    else if(route==='history'){
      const list=window.ATLAS_VIEWS().map(find).filter(Boolean);
      const copy=account?.user?tr('仅保留在当前标签页，退出登录后清除。',"Kept in this tab until you sign out."):tr('浏览记录只保存在当前浏览器。',"Your history stays in this browser.");
      node.innerHTML=pageTitle(tr('最近浏览',"Recently viewed"),copy)+(list.length?grid(list,true):empty(tr('还没有浏览记录',"No recent projects"),tr('先打开一个项目，之后可以从这里接着看。',"Open a project and you’ll find it here next time.")));
    }
    else if(route==='search'){const term=query.trim(),list=window.ATLAS_SEARCH.search(curated(),term);node.innerHTML=pageTitle(tr('搜索项目',"Search projects"),term?'“'+term+'”':tr('输入项目名、用途或想探索的玩法。',"Enter a project name or an idea you want to try."))+'<p class="snapshot-note">'+tr('支持用途、同义词和相近名称。例如：桌宠、生成声音、kurcat。',"Try a use, synonym or similar name, like desktop pet, sound effects or kurcat.")+'</p>'+(list.length?filterSection(list):empty(tr('没有找到“','No results for “')+term+'”',tr('试试更短的项目名，或桌宠、音效、画布等用途关键词。原有项目仍可从发现页浏览。',"Try a shorter name or a keyword like desktop pet, sound effects or canvas. You can also browse Discover.")));}
    else node.innerHTML=library();
    if (typeof restore?.expanded==='boolean' && $('.project-filters')) $('.project-filters').open=restore.expanded;
    const title=node.querySelector('h1')?.textContent || (route==='updates'?tr('内容更新',"Catalog updates"):tr('发现灵感',"Discover"));
    document.title=route==='discover'
      ? tr('GitSteam · 发现有趣的 GitHub 创意项目','GitSteam · Discover creative GitHub projects')
      : title+' · GitSteam';
    if(route!=='updates')bindCovers();
  }
  function notify(message,{pageOnly=false}={}) {
    const n=$('#discovery-toast');
    n.textContent=message;
    n.hidden=false;
    n.toggleAttribute('data-page-only',pageOnly);
    clearTimeout(notify.timer);
    notify.timer=setTimeout(()=>{n.hidden=true;},message.length>23?5200:2600);
    $('#announcer').textContent=message;
  }
  function refreshSaved() {
    $('#saved-count').textContent=String(saved.size);
    document.querySelectorAll('[data-save]').forEach(b=>{
      const p=find(b.dataset.save);
      if(!p)return;
      const liked=saved.has(p.id);
      b.setAttribute('aria-pressed',String(liked));
      b.title=starLabel(p,liked);
      b.setAttribute('aria-label',b.title);
      const label=b.querySelector('span');
      if(label)label.textContent=liked?tr('已 Star',"Starred"):'Star';
    });
  }
  function detailStats(stats,p) {
    const repo=repositories[p.id]||{};
    const checked=repo.starsCheckedAt||repo.checkedAt||snapshot.checkedAt;
    const value=Number.isFinite(repo.stars)?repo.stars.toLocaleString(tr('zh-CN','en-US')):tr('待更新',"Pending");
    stats.innerHTML='<span>'+icon('star')+esc(value)+tr(' GitHub Star',' GitHub stars')+
      '</span><span>'+esc(repo.language||p.tags[0])+'</span><span>'+tr('Star 核对 ',"Stars checked ")+esc(date(checked))+'</span>';
  }
  function onProject(p,from) {
    if (query) {
      $('#global-search').value=query='';
      $('#global-search-clear').hidden=true;
    }
    document.body.classList.add('is-project');activateNav('project');
    const head=$('.project-head'), back=document.createElement(from?'button':'a');
    back.className='project-back';
    if (from) {
      back.type='button';
      back.addEventListener('click',()=>window.history.back(),{once:true});
    } else back.href=sectionLink('discover');
    const label=from && from!=='discover' ? tr('返回列表','Back to list') : tr('返回首页','Back to Discover');
    back.innerHTML=icon('back')+esc(label);
    head.before(back);
    const stats=document.createElement('div');
    stats.className='detail-stats';
    stats.dataset.project=p.id;
    detailStats(stats,p);
    $('.project-subtitle').after(stats);
    if (p.evaluation) {
      const note=document.createElement('details');
      note.className='evaluation-note';
      const reasons=Array.isArray(p.evaluation.reasons)?p.evaluation.reasons:[];
      const reviewed=repositories[p.id]?.checkedAt;
      const reviewDate=reviewed?' · '+tr('评分日期 ',"Review date ")+esc(date(reviewed)):'';
      note.innerHTML='<summary>'+tr('收录理由 · ',"Why this project · ")+esc(p.evaluation.score)+tr(' 分'," points")+'</summary><strong>'+
        (p.evaluation.mode==='model'?tr('模型辅助筛选',"AI-assisted selection"):tr('规则筛选',"Rule-based selection"))+reviewDate+'</strong><ul>'+
        reasons.map(reason=>'<li>'+esc(String(reason).replace(/^(社区使用 [0-9]+\/7：)累计 /,'$1评分时累计 '))+'</li>').join('')+'</ul>';
      const evidence=$('.guide-evidence');
      if (evidence) evidence.append(note);
      else head.after(note);
    }
    head.querySelector('.project-actions').insertAdjacentHTML('afterbegin',saveButton(p,'detail-save'));refreshSaved();
  }
  function syncSaved() {
    saved=readSaved();
    refreshSaved();
    if(routeName==='saved'&&!document.body.classList.contains('is-project'))render(target,'saved');
  }
  async function toggleSaved(button, localOnly=false) {
    const retry=button.dataset.sync, id=retry||button.dataset.save, desired=!!retry||!saved.has(id);
    if(account?.pending)return;
    if(retry&&!account?.github?.connected){notify(tr('请先在账号中开启 GitHub Star 同步。',"Enable GitHub Star sync in your account first."));return;}
    if(localOnly && (account?.user || account?.offline || !desired))return;
    if(!desired && account?.offline){
      button.disabled=true;
      try { await account.refresh(); }
      finally { button.disabled=false; }
      notify(account.offline?tr('未取消 Star。请检查网络后再点一次星标。',"Your Star is unchanged. Check your connection and try again."):tr('已更新登录状态。请确认当前列表，再取消 Star。',"Your session changed. Check your Stars before removing one."));
      return;
    }
    if(desired && account && !account.local && !account.user && !localOnly){
      account.promptStar(button,id,find(id)?.name||id,()=>toggleSaved(button,true));
      return;
    }
    let result;
    if(account?.user){
      button.disabled=true;
      button.setAttribute('aria-busy','true');
      try { result=await account.save(id,desired); if(!result)return; }
      finally { button.disabled=false; button.removeAttribute('aria-busy'); }
    }else{
      const updated=readSaved();
      if(desired)updated.add(id);else updated.delete(id);
      try{localStorage.setItem('atlas-favorites-v2',JSON.stringify([...updated]));}
      catch{notify(tr('当前浏览器无法保存 Star，请检查存储权限后重试。',"Couldn’t save your Star. Allow browser storage and try again."));return;}
      syncSaved();
    }
    if (button.isConnected && desired && saved.has(id) && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      button.classList.add('just-saved');
      const clear = () => {
        button.classList.remove('just-saved');
        button.removeEventListener('animationend',clear);
        button.removeEventListener('animationcancel',clear);
      };
      button.addEventListener('animationend',clear);
      button.addEventListener('animationcancel',clear);
    }
    notify(desired ? starFeedback(result) :
      account?.github?tr('已取消本站 Star，GitHub 上的星不变。',"Removed from GitSteam. Your GitHub star is unchanged."):tr('已取消 Star',"Star removed"));
  }
  function starFeedback(result) {
    const feedback={
      synced:tr('已 Star · 已同步到 GitHub @',"Starred and synced to GitHub @")+(account?.github?.login||''),
      retry:tr('本次只存到本站。GitHub 授权暂未续期，请稍后到「我的 Star」单独同步此项目。',"Saved only on GitSteam. GitHub access couldn’t be renewed. Retry this project from My Stars later."),
      expired:tr('已存到本站。请在账号中重新开启 GitHub Star 同步，再到「我的 Star」同步此项目。',"Saved on GitSteam. Enable GitHub Star sync again in your account, then sync this project from My Stars."),
      blocked:tr('已存到本站。GitHub 拒绝了同步，请打开项目的 GitHub 链接，在原仓库点 Star。',"Saved on GitSteam. GitHub declined the sync. Open the project’s GitHub link to star it there."),
      unknown:tr('已存到本站。暂时无法确认 GitHub 结果，请核对原仓库后再试。',"Saved on GitSteam. Sync is unconfirmed. Check the GitHub repository before retrying.")
    };
    return feedback[result?.sync] || (account?.user?tr('已 Star · 已存到本站账号',"Starred on your GitSteam account"):tr('已 Star · 已存到当前浏览器',"Starred in this browser"));
  }
  function init(openProject) {
    window.addEventListener('hashchange',()=>{
      const notice=$('#discovery-toast[data-page-only]');
      if(notice)notice.hidden=true;
    });
    $('#search-key').textContent=/Mac|iPhone|iPad/.test(navigator.platform)?'⌘ K':'Ctrl K';
    window.addEventListener('atlas:catalog-ready',()=>{
      // Failed or offline requests do not emit catalog-updated. Only replace our own pending view.
      if(target?.querySelector('.feature[aria-busy]'))render(target,'discover');
      const emptyChart=target?.querySelector('.rising-empty');
      if(emptyChart)emptyChart.textContent=risingEmpty();
    });
    window.addEventListener('atlas:catalog-updated',()=>{
      // Refresh only the metadata, keeping the currently playing demo in place.
      const stats=$('.detail-stats[data-project]');
      const project=stats&&find(stats.dataset.project);
      if(project)detailStats(stats,project);
    });
    window.addEventListener('atlas:account',syncSaved);
    window.addEventListener('storage',event=>{if(!account?.user&&event.key==='atlas-favorites-v2')syncSaved();});
    document.querySelectorAll('[data-icon]').forEach(n=>{n.innerHTML=icon(n.dataset.icon);});refreshSaved();
    document.addEventListener('click',event=>{
      const reel=event.target.closest('[data-reel],[data-step]');
      if(reel){changeReel(reel);return;}
      if(event.target.closest('[data-star-account]')){$('#account-entry').click();return;}
      const save=event.target.closest('[data-save],[data-sync]');
      if(save){toggleSaved(save);return;}
      const filter=event.target.closest('[data-facet],[data-clear-filters]');
      if(filter){changeFilters(filter);return;}
      if(event.target.closest('[data-random]')){
        const active=projects.filter(p=>!p.archived);
        if (active.length) {
          const id=active[Math.floor(Math.random()*active.length)].id;
          if (!openProject?.(id)) location.hash=id;
        }
      }
      if(event.target.closest('#global-search-clear'))clearSearch();
    });
    const field=$('#global-search'), clear=$('#global-search-clear');
    function clearSearch(){
      field.value=query='';
      clear.hidden=true;
      if(location.hash==='#search')location.hash=hasFilters()?'all':'discover';
      field.blur();
    }
    function search(event) {
      if(event.isComposing || query===field.value)return;
      query=field.value.slice(0,160);
      clear.hidden=!query;
      if(!query.trim()){if(location.hash==='#search')location.hash=hasFilters()?'all':'discover';return;}
      if(location.hash==='#search')render(target||$('#project-content'),'search');
      else location.hash='search';
    }
    field.addEventListener('input',search);
    field.addEventListener('compositionend',search);
    field.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&!event.isComposing){event.preventDefault();clearSearch();}
    });
  }
  window.ATLAS_DISCOVERY={init,render,onProject,listingState,notify,starFeedback,selectFilter,openingMedia,originals,previews,featuredPoster,featuredStill,hasCover,coverTier,stopFilm:()=>stopPreview?.()};
})();
