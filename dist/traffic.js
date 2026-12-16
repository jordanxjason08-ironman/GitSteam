(() => {
  'use strict';
  const t = window.ATLAS_I18N?.t || (zh => zh);
  const sourceLabels = {
    direct: t('直接或未知', 'Direct or unknown'), github: 'GitHub',
    search: t('搜索引擎', 'Search'), ai: t('AI 引荐', 'AI referrals'), other: t('其他网站', 'Other sites')
  };
  const dimensions = {
    source: t('来源','Source'), region: t('地区','Region'),
    device: t('设备','Device'), browser: t('浏览器','Browser')
  };
  const deviceLabels = {desktop:t('电脑','Computer'), phone:t('手机','Phone'), tablet:t('平板','Tablet')};
  const browserLabels = {
    wechat:t('微信','WeChat'), edge:'Edge', firefox:'Firefox', chrome:'Chrome', safari:'Safari',
    samsung:'Samsung Internet', opera:'Opera', qq:t('QQ 浏览器','QQ Browser'), uc:'UC Browser',
    webview:t('应用内浏览器','In-app browser'), other:t('其他','Other')
  };
  // Send only coarse categories. iPadOS can request desktop pages as a Mac.
  function clientCategories() {
    const ua = navigator.userAgent || '';
    const tablet = /iPad|Tablet|Kindle|Silk\//i.test(ua) ||
      (/Macintosh/i.test(ua) && navigator.maxTouchPoints > 1) ||
      (/Android/i.test(ua) && !/Mobile/i.test(ua));
    const device = tablet ? 'tablet' :
      /iPhone|iPod|Mobile|Windows Phone/i.test(ua) || navigator.userAgentData?.mobile ? 'phone' :
      /Windows NT|Macintosh|X11|CrOS|Linux/i.test(ua) ? 'desktop' : 'unknown';
    // Embedded clients and Chromium variants also advertise Chrome or Safari.
    const rules = [
      [/MicroMessenger/i,'wechat'], [/Edg(?:e|A|iOS)?\//i,'edge'], [/Firefox\/|FxiOS\//i,'firefox'],
      [/SamsungBrowser/i,'samsung'], [/OPR\/|Opera|OPiOS\//i,'opera'], [/QQBrowser/i,'qq'],
      [/UCBrowser/i,'uc'], [/;\s*wv\)/i,'webview'], [/Chrome\/|CriOS\//i,'chrome'],
      [/Version\/.*Safari\//i,'safari']
    ];
    const browser = rules.find(([pattern]) => pattern.test(ua))?.[1] || (ua ? 'other' : 'unknown');
    return {device, browser};
  }
  const disabled = location.pathname === '/manage' || !/^https?:$/.test(location.protocol) ||
    navigator.globalPrivacyControl === true || navigator.doNotTrack === '1' ||
    /bot\b|spider|crawler|headlesschrome|lighthouse|preview\b/i.test(navigator.userAgent);
  const uuid = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
  // Only the category leaves the browser. Keep it through same-tab navigation
  // when the site's no-referrer policy strips the preceding page.
  function referral() {
    let host = '';
    try { host = new URL(document.referrer).hostname.toLowerCase(); } catch {}
    const matches = names => names.some(domain => host === domain || host.endsWith('.' + domain));
    const tag = new URL(location.href).searchParams.get('utm_source')?.toLowerCase();
    let source = 'direct';
    if (tag === 'github' || matches(['github.com','github.io'])) source = 'github';
    else if (['chatgpt.com','chatgpt','perplexity','claude','gemini'].includes(tag) ||
      matches(['chatgpt.com','chat.openai.com','perplexity.ai','claude.ai','gemini.google.com','copilot.microsoft.com','chat.baidu.com','yuanbao.tencent.com','grok.com','deepseek.com','doubao.com','kimi.com'])) source = 'ai';
    else if (matches(['bing.com','duckduckgo.com','baidu.com','sogou.com','search.yahoo.com','yandex.com']) ||
      /(^|\.)google\.(com(\.\w{2})?|co\.\w{2}|\w{2})$/.test(host)) source = 'search';
    else if (host && host !== location.hostname) source = 'other';
    try {
      const key = 'gitsteam-source';
      const previous = JSON.parse(sessionStorage.getItem(key) || 'null');
      if (source === 'direct' && previous?.until > Date.now() && Object.prototype.hasOwnProperty.call(sourceLabels,previous.source)) source = previous.source;
      sessionStorage.setItem(key, JSON.stringify({source, until: Date.now() + 1800000}));
    } catch {}
    return source;
  }

  let visitorId, source, categories, previousPage, projectCounted;
  async function deliver(body, retry = true) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch('/api/traffic', {
        method: 'POST', body, headers: {'Content-Type':'application/json', 'X-Atlas-Client':'web'},
        credentials:'omit', keepalive:true, signal:controller.signal
      });
      if (response.status < 500) return;
    } catch { /* Never interrupt browsing or downloads. */ }
    finally { clearTimeout(timer); }
    if (retry) setTimeout(() => deliver(body, false), 1200);
  }
  function count(kind) {
    if (disabled || location.hash === '#updates' || !window.crypto?.getRandomValues) return;
    try {
      if (!visitorId) {
        const key = 'gitsteam-visitor';
        visitorId = localStorage.getItem(key);
        if (!/^[0-9a-f]{32}$/.test(visitorId)) {
          visitorId = uuid();
          localStorage.setItem(key, visitorId);
        }
        source = referral();
        categories = clientCategories();
      }
      void deliver(JSON.stringify({visitorId, eventId:uuid(), kind, source, ...categories}));
    } catch { visitorId = null; }
  }
  function page(id, isProject) {
    if (previousPage !== id) {
      previousPage = id;
      projectCounted = false;
      count('view');
    }
    // A dynamically discovered project can resolve after the initial page view.
    if (isProject && !projectCounted) {
      projectCounted = true;
      count('project');
    }
  }
  function outgoing(event) {
    if (event.defaultPrevented || (event.type === 'auxclick' && event.button !== 1)) return;
    const link = event.target.closest('a');
    if (!link || link.hostname !== 'github.com') return;
    if (link.matches('.package-link, .source-download a')) count('download');
    else if (link.matches('.project-actions a, .card-foot a, .guide-evidence a') &&
      /^\/[^/]+\/[^/]+\/?$/.test(link.pathname)) count('repository');
  }
  document.addEventListener('click', outgoing);
  document.addEventListener('auxclick', outgoing);

  const fmt = n => Number(n).toLocaleString(t('zh-CN','en-US'));
  const fields = [
    ['visitors',t('独立访客','Visitors')],['engaged',t('活跃访客','Engaged visitors')],
    ['views',t('页面浏览','Page views')],['projects',t('打开项目','Project opens')],
    ['downloads',t('下载点击','Download clicks')],['repositories',t('前往仓库','Repo clicks')]
  ];
  const escapeText = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const timestamp = value => String(value).slice(0,16).replace('T',' ').replace(/[^0-9 :\-]/g,'');
  function breakdown(title, column, rows, label) {
    const peak = rows.reduce((max,row) => Math.max(max,row.visitors),1);
    const tr = row => `<tr><th scope="row">${escapeText(label(row))}</th>
      <td><meter min="0" max="${peak}" value="${Number(row.visitors)}" aria-hidden="true"></meter>${fmt(row.visitors)}</td>
      <td>${fmt(row.engaged)}</td><td>${fmt(row.views)}</td></tr>`;
    return `<div class="traffic-scroll" ${rows.length>5?'tabindex="0"':''}>
      <table aria-label="${title}"><thead><tr><th scope="col">${column}</th>
      <th scope="col">${t('访客','Visitors')}</th><th scope="col">${t('活跃','Engaged')}</th><th scope="col">${t('浏览','Views')}</th>
      </tr></thead><tbody>${rows.map(tr).join('')}</tbody></table></div>`;
  }
  function audienceTable(data, dimension) {
    if (dimension === 'source') {
      const sources = data.sources.filter(row => Object.hasOwn(sourceLabels,row.source))
        .sort((a,b) => b.visitors-a.visitors || b.views-a.views);
      return breakdown(t('访问来源','Traffic sources'), dimensions.source, sources, row => sourceLabels[row.source]);
    }
    const rows = data.audience?.[dimension] || [];
    const labels = dimension === 'device' ? deviceLabels : browserLabels;
    const unknown = t('未识别','Unknown');
    const label = row => dimension === 'region' ? row.label || unknown :
      Object.hasOwn(labels,row.label) ? labels[row.label] : unknown;
    const missing = data.totals.views - rows.reduce((sum,row) => sum + row.views,0);
    const since = timestamp(data.audienceStartedAt);
    const notes = [];
    if (dimension === 'region') notes.push(t('地区按 IP 估算，切换网络可能改变结果。','Regions are estimated from IP addresses and can change with the network.'));
    if (missing > 0 && since) notes.push(t(`${since} 起统计，所选时段有 ${fmt(missing)} 次浏览未采集此信息。`,
      `Tracking began ${since}. This information is missing for ${fmt(missing)} page views in this period.`));
    const table = rows.length ? breakdown(dimensions[dimension], dimensions[dimension], rows, label) :
      `<p>${t('暂无分布数据。新访客浏览公开页面后，点击刷新查看。','No breakdown yet. Refresh after a new visit to a public page.')}</p>`;
    return table + (notes.length ? `<p class="traffic-caption">${notes.join(' ')}</p>` : '');
  }
  function report(data, dimension) {
    const started = timestamp(data.startedAt);
    const rows = data.daily.filter(row => row.date >= started.slice(0,10)).reverse();
    const daily = t('每日趋势','Daily traffic');
    const choices = Object.entries(dimensions).map(([key,name]) =>
      `<button type="button" data-dimension="${key}" aria-pressed="${dimension === key}">${name}</button>`).join('');
    const totals = fields.map(([name,label]) => `<div><dt>${label}</dt><dd>${fmt(data.totals[name])}</dd></div>`).join('');
    const accounts = t(`全站现有 ${fmt(data.accounts.members)} 个注册账号，${fmt(data.accounts.stars)} 条账号 Star`,
      `${fmt(data.accounts.members)} registered accounts and ${fmt(data.accounts.stars)} saved stars across all accounts`);
    return `<dl class="traffic-totals">${totals}</dl>
      <p class="traffic-caption">${t('按浏览器去重。打开项目、点击下载或前往作者仓库，均算活跃。','Visitors are unique browsers. Engagement means opening a project or clicking a download or repository link.')}</p>
      ${data.totals.visitors ? `<div class="traffic-breakdown">
        <div><h3>${daily}</h3>${breakdown(daily,t('日期','Date'),rows,row => row.date.slice(5))}</div>
        <div class="traffic-audience">
          <div class="traffic-head"><h3>${t('访客分布','Audience')}</h3>
            <div class="traffic-controls" role="group" aria-label="${t('访客分布维度','Group visitors by')}">${choices}</div>
          </div>
          <div data-audience aria-live="polite">${audienceTable(data,dimension)}</div>
        </div></div>` :
        `<p>${t('所选日期还没有记录。公开页面有人访问后，点击刷新查看。','No visits recorded yet. Refresh after someone visits a public page.')}</p>`}
      <div class="traffic-note">${accounts}</div>
      <details><summary>${t('统计口径','How we count')}</summary>
      <p>${t('北京时间 '+started+' 开始统计。每组按匿名浏览器标识去重，同一访客可能出现在多个分组中，访客数不能直接相加。地区按 IP 估算，设备和浏览器按客户端特征推断，可能有误。跨设备或清除存储会重复计数，拒绝跟踪或禁用存储可能漏计。下载点击不代表安装，AI 引荐只反映可识别的到访。账号与 Star 是当前总量，不受日期筛选影响。',
        'Tracking began '+started+' Beijing time. Each group counts unique browsers independently. Visitors can appear in multiple groups, so counts do not add up. Regions, devices and browsers are estimates. Devices and cleared storage can cause repeats. Tracking preferences or blocked storage can hide visits. Clicks do not confirm installs. AI referrals only count recognizable visits. Account totals are current, regardless of date range.')}</p></details>`;
  }
  function mount(root) {
    const choices = [[1,t('今天','Today')],[7,t('近 7 天','7 days')],[30,t('近 30 天','30 days')]];
    root.innerHTML = `<div class="traffic-head"><h2 id="traffic-title">${t('流量看板','Website traffic')}</h2>
      <div class="traffic-controls" role="group" aria-label="${t('按北京时间筛选','Date range, Beijing time')}">
      ${choices.map(([days,name])=>`<button type="button" data-days="${days}">${name}</button>`).join('')}
      <button type="button" data-refresh>${t('刷新','Refresh')}</button></div></div>
      <div role="status" class="traffic-status"></div><div data-report></div>`;
    const status = root.querySelector('[role="status"]');
    const output = root.querySelector('[data-report]');
    const refresh = root.querySelector('[data-refresh]');
    let selected = 7, requestId = 0;
    let dimension = 'source', current;
    async function load(days) {
      const serial = ++requestId;
      if (days !== selected) output.replaceChildren();
      selected = days;
      for (const button of root.querySelectorAll('[data-days]')) button.setAttribute('aria-pressed',String(Number(button.dataset.days) === days));
      refresh.disabled = true;
      output.setAttribute('aria-busy','true');
      status.textContent = t('正在读取流量…','Loading traffic…');
      try {
        const data = await window.ATLAS_CATALOG.request('/api/discovery/traffic?days='+days);
        if (serial !== requestId || !root.isConnected) return;
        output.innerHTML = report(data, dimension);
        current = data;
        const start = data.startedAt.slice(0,10);
        const first = data.from <= start ? data.startedAt.slice(0,16).replace('T',' ') : data.from;
        const range = first.slice(0,10) === data.to ? first : first + ' – ' + data.to;
        status.textContent = range + (data.from <= start && data.to === start ? t(' 起',' onward') : '') + t(' · 北京时间',' · Beijing time');
      } catch (error) {
        if (serial !== requestId) return;
        const locked = [401,403].includes(error.status);
        const unavailable = error.code === 'traffic_unavailable';
        status.textContent = (unavailable ? t('流量库暂时不可用，请检查存储空间和权限后刷新。','Traffic storage is unavailable. Check disk space and permissions, then refresh.') :
          locked ? t('请重新登录管理后台，再刷新流量。','Sign in to the admin panel again, then refresh.') :
          t('未能更新流量，请检查连接后点击刷新。','Traffic could not update. Check your connection and refresh.')) +
          (output.childElementCount ? t(' 下方保留上次结果。',' Previous results are shown.') : '') +
          (error.requestId ? ' #'+error.requestId : '');
      } finally {
        if (serial === requestId) { refresh.disabled = false; output.setAttribute('aria-busy','false'); }
      }
    }
    root.addEventListener('click', event => {
      const button = event.target.closest('button');
      if (button === refresh) load(selected);
      else if (button?.dataset.days && Number(button.dataset.days) !== selected) load(Number(button.dataset.days));
      else if (current && button?.dataset.dimension && dimension !== button.dataset.dimension) {
        dimension = button.dataset.dimension;
        for (const item of output.querySelectorAll('[data-dimension]')) item.setAttribute('aria-pressed',String(item === button));
        output.querySelector('[data-audience]').innerHTML = audienceTable(current,dimension);
      }
    });
    load(selected);
  }
  window.ATLAS_TRAFFIC = {page, mount};
})();
