(() => {
  'use strict';
  const t = window.ATLAS_I18N?.t || (zh => zh);
  const sourceLabels = {
    direct: t('直接或未知', 'Direct or unknown'), github: 'GitHub',
    search: t('搜索引擎', 'Search'), ai: t('AI 引荐', 'AI referrals'), other: t('其他网站', 'Other sites')
  };
  const engines = {yahoo_jp:'Yahoo! JAPAN', naver:'NAVER', daum:'Daum', google:'Google',
    bing:'Bing', baidu:'Baidu', yahoo:'Yahoo', duckduckgo:'DuckDuckGo', other:t('其他搜索','Other search')};
  const dimensions = {
    source: t('来源','Source'), engine:t('搜索引擎','Search engines'), region: t('地区','Region'),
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
    else if (matches(['search.yahoo.co.jp','search.yahoo.ne.jp'])) source='yahoo_jp';
    else if (matches(['search.naver.com'])) source='naver';
    else if (matches(['search.daum.net'])) source='daum';
    else if (/^(?:(?:www|m|search)\.)?google\.(?:com(?:\.\w{2})?|co\.\w{2}|\w{2})$/.test(host)) source='google';
    else if (matches(['bing.com'])) source='bing';
    else if (matches(['baidu.com'])) source='baidu';
    else if (matches(['search.yahoo.com'])) source='yahoo';
    else if (matches(['duckduckgo.com'])) source='duckduckgo';
    else if (matches(['sogou.com','yandex.com','yandex.ru','search.goo.ne.jp','search.biglobe.ne.jp','search.nifty.com','search.zum.com','so.com','ecosia.org','search.brave.com'])) source='search';
    else if (host && host !== location.hostname) source = 'other';
    try {
      const key = 'gitsteam-source';
      const previous = JSON.parse(sessionStorage.getItem(key) || 'null');
      if (source === 'direct' && previous?.until > Date.now() && (Object.hasOwn(sourceLabels,previous.source) || Object.hasOwn(engines,previous.source))) source = previous.source;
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
        if (source === 'search' || (source !== 'other' && Object.hasOwn(engines,source))) {
          categories.engine = source === 'search' ? 'other' : source;
          source = 'search';
        }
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
    else if (/^\/[^/]+\/[^/]+\/?$/.test(link.pathname)) {
      if (link.matches('.project-actions a, .card-foot a, .guide-evidence a')) count('repository');
      else if (!link.matches('.release-from a')) return;
    } else return;
    window.ATLAS_ACCOUNT?.afterProjectAction?.();
  }
  document.addEventListener('click', outgoing);
  document.addEventListener('auxclick', outgoing);

  const fmt = n => Number(n).toLocaleString(t('zh-CN','en-US'));
  const periodFields = [
    ['visitors',t('独立访客','Visitors')],['engaged',t('活跃访客','Engaged visitors')],
    ['registrations',t('新增注册','New signups')],['newStars',t('新增 Star','New Stars')],
    ['views',t('页面浏览','Page views')],['projects',t('打开项目','Project opens')],
    ['downloads',t('下载点击','Download clicks')],['repositories',t('前往仓库','Repo clicks')]
  ];
  const accountFields = [
    ['members',t('累计注册','Total accounts')],['starredMembers',t('点过 Star 的人数','Users who starred')],
    ['githubLinked',t('已绑定 GitHub','Linked to GitHub')],['stars',t('当前 Star 总数','Current Stars')]
  ];
  const escapeText = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const timestamp = value => String(value).slice(0,16).replace('T',' ').replace(/[^0-9 :\-]/g,'');
  function breakdown(title, column, rows, label, showRegistrations = false) {
    const peak = rows.reduce((max,row) => Math.max(max,row.visitors),1);
    const tr = row => `<tr><th scope="row">${escapeText(label(row))}</th>
      <td class="traffic-track" aria-hidden="true"><meter min="0" max="${peak}" value="${Number(row.visitors)}"></meter></td>
      <td>${fmt(row.visitors)}</td>
      <td>${fmt(row.engaged)}</td><td>${fmt(row.views)}</td>
      ${showRegistrations ? `<td>${fmt(row.registrations)}</td>` : ''}</tr>`;
    return `<div class="traffic-scroll" ${rows.length>5?'tabindex="0"':''}>
      <table aria-label="${title}"><thead><tr><th scope="col">${column}</th>
      <th scope="col" colspan="2">${t('访客','Visitors')}</th><th scope="col">${t('活跃','Engaged')}</th><th scope="col">${t('浏览','Views')}</th>
      ${showRegistrations ? `<th scope="col">${t('新增注册','Signups')}</th>` : ''}
      </tr></thead><tbody>${rows.map(tr).join('')}</tbody></table></div>`;
  }
  function audienceTable(data, dimension) {
    if (dimension === 'source') {
      const sources = data.sources.filter(row => Object.hasOwn(sourceLabels,row.source))
        .sort((a,b) => b.visitors-a.visitors || b.views-a.views);
      return breakdown(t('访问来源','Traffic sources'), dimensions.source, sources, row => sourceLabels[row.source]);
    }
    const rows = data.audience?.[dimension] || [];
    const labels = dimension === 'engine' ? engines : dimension === 'device' ? deviceLabels : browserLabels;
    const unknown = t('未识别','Unknown');
    const label = row => dimension === 'region' ? row.label || unknown :
      Object.hasOwn(labels,row.label) ? labels[row.label] : unknown;
    const missing = data.totals.views - rows.reduce((sum,row) => sum + row.views,0);
    const since = timestamp(data.audienceStartedAt);
    const notes = [];
    if (dimension === 'region') notes.push(t('地区按 IP 估算，切换网络可能改变结果。','Regions are estimated from IP addresses and can change with the network.'));
    if (dimension === 'engine') notes.push(t('仅统计识别到搜索来源的新访问，不追溯历史记录。','Only new, identifiable search referrals are included.'));
    else if (missing > 0 && since) notes.push(t(`${since} 起统计，所选时段有 ${fmt(missing)} 次浏览未采集此信息。`,
      `Tracking began ${since}. This information is missing for ${fmt(missing)} page views in this period.`));
    const table = rows.length ? breakdown(dimensions[dimension], dimensions[dimension], rows, label) :
      `<p>${t('暂无分布数据。新访客浏览公开页面后，点击刷新查看。','No breakdown yet. Refresh after a new visit to a public page.')}</p>`;
    return table + (notes.length ? `<p class="traffic-caption">${notes.join(' ')}</p>` : '');
  }
  const stockKeys = new Set(accountFields.map(([key]) => key));
  const rateLabel = t('二次回访率','Return visitor rate');
  const metrics = new Map([...periodFields,...accountFields,['returning',rateLabel]]);
  // Integer tenths of a percent keep the same chart scale and missing-value checks as counts.
  const rate = row => row?.trackedVisitors > 0 ? Math.round(1000*row.returning/row.trackedVisitors) : null;
  const percent = n => n == null ? '—' : fmt(n/10)+'%';
  const ratio = row => fmt(row.returning)+' / '+fmt(row.trackedVisitors);
  function retention(data,view) {
    if(!data.returnStartedAt) return '';
    const row = data.totals;
    const tracked = row.trackedVisitors > 0;
    const detail = tracked ? t('回访人数 / 统计访客','Returning / tracked visitors') : t('等待首次访问','Awaiting the first visit');
    const since = data.returnStartedAt.slice(0,10)>=data.from ? timestamp(data.returnStartedAt) : data.from;
    return `<div class="traffic-totals return-stat"><button type="button" data-metric="returning" aria-controls="traffic-timeline"
      aria-pressed="${view.metric==='returning'}"><span>${rateLabel}</span><strong>${percent(rate(row))}</strong>
      <span>${detail}${tracked?' · '+ratio(row):''}</span>
      <small>${t('间隔至少 30 分钟 · ','30+ min apart · ')+since+t(' 起统计',' onward')}</small></button></div>`;
  }
  function reminderResults(row) {
    if (!row?.total) return '';
    const {total,pending,unconfirmed,skipped,shown,clicked,starred} = row;
    const conversion = percent(shown ? Math.round(1000*starred/shown) : null);
    const counts = [t(`本批 ${fmt(total)} 人`,`${fmt(total)} targeted`),
      t(`待提醒 ${fmt(pending)} 人`,`${fmt(pending)} pending`),
      t(`显示未确认 ${fmt(unconfirmed)} 人`,`${fmt(unconfirmed)} unconfirmed`)];
    if (skipped) counts.push(t(`已点星跳过 ${fmt(skipped)} 人`,`${fmt(skipped)} skipped (already starred)`));
    const values = [[t('弹窗已显示','Shown'),fmt(shown)], [t('点击 Star 按钮','Button clicks'),fmt(clicked)],
      [t('显示后点星','Starred after display'),fmt(starred)], [t('显示后点星率','Star rate'),conversion]];
    const checked = row.checkedAt ? t('上次核对 ','Last check ')+timestamp(row.checkedAt)+t('（北京时间）',' (Beijing time)') : '';
    const note = !shown ? t('还没有确认显示的弹窗，暂不计算点星率。','No confirmed displays yet. The rate will appear after the first one.') :
      row.delayed ? t('GitHub 核对延迟，已保留确认结果，稍后自动重试。','GitHub verification is delayed. Confirmed results are saved. Checks will retry automatically.') :
      t('按账号去重，仅计算 GitHub 已确认的点星。在 GitHub 页面点星可能稍后计入。',
        'Each account counts once. Only confirmed GitHub Stars count. Stars on GitHub may appear later.');
    return `<section class="reminder-results" aria-labelledby="reminder-title">
      <div class="traffic-account-head"><h3 id="reminder-title">${t('Star 提醒效果','Star reminder results')}</h3>
        <span>${counts.join(' · ')}</span></div>
      <dl>${values.map(([label,value])=>`<div><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>
      <p>${note}${checked?' '+checked:''}</p>
      <details><summary>${t('点星率怎么算？','How is the Star rate calculated?')}</summary>
        <p>${t('点星率 = 显示后给 GitSteam 点星的人数 ÷ 弹窗已显示人数。只统计本批，不受日期筛选影响。提醒已发出，但浏览器没确认弹窗在前台显示的，列入“显示未确认”。',
          'The rate divides people who starred GitSteam after the reminder appeared by people whose browser confirmed a visible reminder. This batch covers all dates. Reminders issued without a display report are unconfirmed.')}</p>
        <p>${t('点击包括“愿意”和“去 GitHub 点 Star”。仅点击、站内收藏和已有的 Star 都不算新增。站内同步可直接确认，跳转后约每 15 分钟核对一次。GitHub 记录可能延迟。确认后取消 Star 仍计入人数。',
          'Clicks include both the sync and GitHub buttons. Clicks alone, local saves and prior Stars do not count. A new synced Star can be confirmed immediately. Public GitHub events are checked about every 15 minutes and may be delayed. Removing a confirmed Star does not reduce this count.')}</p>
      </details>
    </section>`;
  }
  const metricNotes = {
    returning:t('同一浏览器至少 30 分钟没有访问记录，再次访问算回访。回访率为时段内回访人数除以同一时段参与统计的访客数，两者分别去重。可识别近 30 天的访问，括号内为回访人数 / 统计访客。',
      'A browser returning after 30 minutes of inactivity counts once per period. The rate divides returning browsers by all tracked browsers in that period. History covers up to 30 days. Counts show returning / tracked.'),
    visitors:t('每个时段按浏览器去重，同一访客跨时段会分别计数。','Unique browsers per interval. A visitor can appear in multiple intervals.'),
    engaged:t('打开项目、点击下载或前往仓库的访客。每个时段按浏览器去重。','Unique browsers that opened a project or clicked a download or repository link in each interval.'),
    registrations:t('新建账号计一次，登录或关联已有账号不重复计算。','Only new accounts count. Signing in or linking an existing account adds no signups.'),
    newStars:t('本站账号每新增一条收藏计一次，取消后重新点星会再计一次。不含游客。','Each newly saved Star counts. Removing and adding it again counts again. Guest Stars are excluded.'),
    members:t('该时点的本站账号数，包含没有注册日期的早期账号。','Accounts at that time, including older accounts without a signup date.'),
    starredMembers:t('截至该时点点过 Star 的账号数。取消收藏后仍计入人数。','Accounts that had starred a project by that time, even if they later removed their Stars.'),
    githubLinked:t('该时点仍与 GitHub 关联的账号数，关闭同步不会解除关联。','Accounts linked to GitHub at that time. Turning off sync does not unlink an account.'),
    stars:t('该时点保留的本站 Star 数，取消后会减少。','Stars saved on GitSteam at that time. Removing a Star reduces this count.'),
    views:t('打开或切换页面的次数。','Visits to pages, including navigation between pages.'),
    projects:t('打开项目详情的次数。','Times a project page was opened.'),
    downloads:t('点击下载链接的次数，不代表已安装。','Clicks on a download link. These do not confirm installs.'),
    repositories:t('点击原仓库链接的次数。','Clicks through to an original repository.')
  };
  const hourText = hour => String(hour).padStart(2,'0') + ':00';
  const shortDate = date => date.slice(5).replace('-','/');
  const amount = (metric,n) => {
    if(metric==='returning') return percent(n);
    const unit = ['visitors','engaged','starredMembers','githubLinked','members','registrations'].includes(metric)
      ? ' 人' : metric === 'stars' ? ' 条' : ' 次';
    return fmt(n) + t(unit,'');
  };
  // Keep missing intervals distinct from observed zeroes, especially on the first day.
  function timeline(data, view) {
    const {metric, day} = view;
    const byHour = view.unit === 'hour', stock = stockKeys.has(metric);
    const account = stock || metric === 'newStars';
    const returning = metric==='returning';
    const value = r=>returning ? rate(r) : r?.[metric];
    const start = timestamp(returning ? data.returnStartedAt : account || (byHour && metric === 'registrations') ? data.accountStartedAt :
      byHour ? data.hourlyStartedAt : data.startedAt);
    const asOf = timestamp(data.asOf);
    const days = data.daily.filter(r => r.date >= data.startedAt.slice(0,10));
    const buckets = byHour ? new Map((data.hourly || []).filter(r=>r.date===day).map(r=>[r.hour,r])) : null;
    const points = byHour ? Array.from({length:24},(_,h)=>({
      label:hourText(h), full:hourText(h)+'–'+hourText(h+1), n:value(buckets.get(h)),row:buckets.get(h)
    })) : data.daily.map(r=>({
      label:shortDate(r.date),full:r.date,row:r,
      n:r.date < start.slice(0,10) ? null : (stock ? r.closing?.[metric] : value(r))
    }));
    const known = points.filter(p=>Number.isSafeInteger(p.n) && p.n >= 0);
    const high = Math.max(0,...known.map(p=>p.n));
    const peaks = high ? known.filter(p=>p.n===high) : [];
    const focus = peaks.at(-1) || known.at(-1);
    const peak = !known.length ? (returning ? t('暂无可计算回访率的访客','No tracked visitors yet') : t('这个时段尚未开始统计','No tracking for this period')) :
      !high ? (returning ? t('已统计时段内回访率均为 0%','Return rate is 0% in tracked intervals') : t('已统计时段内均为 0','Zero in all tracked intervals')) :
      t('最高 ','Peak ') + amount(metric,high) + (returning && peaks.length===1?' ('+ratio(focus.row)+')':'') + ' · ' +
        (peaks.length===known.length && peaks.length>1 ? t('各时段相同','All tracked intervals equal') :
          focus.full + (peaks.length>1 ? t(' 等 '+peaks.length+' 个时段并列',' (tie across '+peaks.length+' intervals)') : ''));
    const hourlyDays = new Set((data.hourly || []).filter(r=>Number.isSafeInteger(r[metric]) &&
      (!returning || r.date>=start.slice(0,10))).map(r=>r.date));
    const showHour = hourlyDays.size>0;
    const dates = days.slice().reverse().map(r=>'<option value="'+r.date+'"'+(r.date===day?' selected':'')+
      (hourlyDays.has(r.date)?'':' disabled')+'>'+r.date+'</option>').join('');
    const controls = '<div class="traffic-controls timeline-controls">'+(byHour?
      '<select data-chart-date aria-label="'+t('选择日期','Choose day')+'">'+dates+'</select>':'')+
      ['day','hour'].map((unit,i)=>'<button type="button" data-unit="'+unit+'" aria-pressed="'+(unit===view.unit)+'"'+
        (i&&!showHour?' disabled':'')+'>'+(i?t('按小时','Hourly'):t('按天','Daily'))+'</button>').join('')+'</div>';
    const notes = [metricNotes[metric]];
    if (stock) notes.push(t('显示各时段末的数量，当前时段截至本次刷新。','Counts are at the end of each interval or the most recent refresh.'));
    if (metric==='registrations') notes.push(t('按天统计仍保留的账号，小时数据保留当时的注册次数。',
      'Daily counts exclude deleted accounts. Hourly counts retain the original signups.'));
    const since = byHour || account || returning ? start : timestamp(metric==='registrations'?data.accountStartedAt:data.hourlyStartedAt);
    if (since && since.slice(0,10)>=(byHour?day:data.from)) {
      notes.push((byHour || account || returning ? t('从 ','Tracking from ') : t('小时数据从 ','Hourly data from '))+since+t(' 起记录。','.'));
    }
    if (known.length < points.length) notes.push(returning?t('短横线表示没有可统计的访客。','Dashes mark intervals without tracked visitors.'):t('短横线表示未统计或尚未到达。','Dashes mark untracked or future intervals.'));
    if (!byHour && showHour) notes.push(t('点击有小时记录的日期，查看当天分布。','Select a day with hourly data to see its hours.'));
    const chartName = metrics.get(metric) + t(metric==='newStars'||metric==='githubLinked'?' 时间线':'时间线',' timeline');
    return `<div class="traffic-head"><h3 id="timeline-title">${chartName}</h3>${controls}</div>
      <div class="timeline-readout"><span>${peak}</span><output data-readout aria-live="polite"></output></div>
      ${plot(metric,points,high,focus,byHour,hourlyDays)}
      <p class="traffic-caption">${notes.join(t('',' '))} ${asOf ? t('截至 ','Updated ')+asOf.slice(-5)+t('（北京时间）',' (Beijing time)'):''}</p>`;
  }

  function plot(metric,points,high,focus,byHour,hourlyDays) {
    const labelValue = metric==='returning' ? percent : fmt;
    const magnitude = 10 ** Math.floor(Math.log10(Math.max(1,high/4)));
    const step = metric==='returning' && high>800 ? 250 : Math.ceil(high / (4*magnitude))*magnitude || 1;
    const intervals = Math.max(1,Math.ceil(high/step));
    const ceiling = intervals*step;
    const grid = Array.from({length:intervals+1},(_,i)=>'<div><span>'+labelValue(ceiling-step*i)+'</span></div>').join('');
    const every = byHour ? 3 : points.length>7 ? 5 : 1;
    const bars = points.map((p,i)=>{
      const known = Number.isSafeInteger(p.n) && p.n >= 0;
      const readout = p.full+' · '+(known ? amount(metric,p.n)+(metric==='returning'?' ('+ratio(p.row)+')':'') : t('未统计','No data'));
      const drill = !byHour && hourlyDays.has(p.full);
      const height = known ? (p.n/ceiling*100).toFixed(4) : 0;
      const tick = i%every===0 || i===points.length-1;
      const label = !tick ? '' : byHour ? p.label.slice(0,2) : p.label;
      const value = points.length <= 7 ? `<text x="50%" y="${100-height}%" dy="-7" text-anchor="middle">${labelValue(p.n)}</text>` : '';
      const bar = !known ? '<span class="timeline-gap"></span>' :
        `<svg width="100%" height="100%" aria-hidden="true"><rect x="0" y="${p.n?100-height:98.5}%" width="100%" height="${p.n?height:1.5}%" rx="3"/>${value}</svg>`;
      return `<button type="button" data-point="${i}" data-label="${readout}" ${drill?'data-drill="'+p.full+'"':''}
        aria-label="${readout}${drill?t('，查看小时明细',', view hours'):''}" ${known?'':'disabled'}
        class="${focus===p?'is-current ':''}${high && p.n===high?'is-peak':''}">
        ${bar}<span class="timeline-label">${label}</span></button>`;
    }).join('');
    return `<div class="timeline-plot"><div aria-hidden="true" class="timeline-grid">${grid}</div>
      <div class="timeline-bars ${byHour?'is-hour':points.length>7?'is-month':'is-week'}">${bars}</div></div>`;
  }

  function signupStars(data) {
    const check = data.starCheck || {};
    const linked = data.countries.reduce((n,row)=>n + (row.linked || 0),0);
    const starred = data.countries.reduce((n,row)=>n + (row.starred || 0),0);
    const unlinked = data.total - data.unrecorded - linked;
    const missing = t('未绑定 GitHub','Not linked to GitHub');
    const counts = check.checkedAt ?
      [t(`已点 Star ${fmt(starred)} 人`,`${fmt(starred)} starred`),
       t(`未点 Star ${fmt(linked-starred)} 人`,`${fmt(linked-starred)} not starred`)] :
      [t(`待核实 ${fmt(linked)} 人`,`${fmt(linked)} unverified`)];
    counts.push(t(`${missing} ${fmt(unlinked)} 人`,`${fmt(unlinked)} unlinked`));
    const stamp = check.checkedAt ? t(`上次核对 ${timestamp(check.checkedAt)}（北京时间）`,
      `Last checked ${timestamp(check.checkedAt)} (Beijing time)`):'';
    const warning = check.state==='authorize' ? t('请在站主账号中开启 GitHub Star 同步，再重新展开注册地区。','Enable GitHub Star sync for the owner account and reopen this section.') :
      check.state==='failed' ? t('暂时无法核对完整的 GitHub 点星名单。请稍后重新展开注册地区。','Could not verify the full list on GitHub. Reopen this section later.') : '';
    return `<div class="signup-star-overview"><strong>GitSteam</strong><span class="signup-star-totals">${counts.map(text=>`<span>${text}</span>`).join(' ')}</span>
      ${stamp?`<span>${stamp}</span>`:''}</div>${warning?`<p role="status">${warning}</p>`:''}`;
  }

  function signupStarCounts(row) {
    if (row.linked===0) return t('未绑定','Unlinked');
    if (row.starred==null) return t('待核实','Unverified');
    return `<span class="signup-star-counts"><span>${t('已点','Yes')} <strong>${fmt(row.starred)}</strong></span>
      <span>${t('未点','No')} ${fmt(row.linked-row.starred)}</span></span>`;
  }

  function signupStarLabel(value) {
    if (value==='yes') return '<strong>'+t('已点 Star','Starred')+'</strong>';
    if (value==='no') return t('未点 Star','Not starred');
    if (value==='unlinked') return t('未绑定 GitHub','GitHub not linked');
    return t('待核实','Unverified');
  }

  function registrationView(data) {
    const unknown = t('未识别','Unknown');
    const recorded = data.total - data.unrecorded;
    const filled = data.countries.reduce((sum,row)=>sum + row.backfilled,0);
    const note = t(`共 ${fmt(data.total)} 个账号，注册时记录 ${fmt(recorded-filled)} 个，登录补录 ${fmt(filled)} 个，待补录 ${fmt(data.unrecorded)} 个。`,
      `${fmt(data.total)} accounts · ${fmt(recorded-filled)} recorded at signup · ${fmt(filled)} added at sign-in · ${fmt(data.unrecorded)} pending.`);
    const summary = `<p>${note}</p>`;
    if (!recorded) return summary + `<p>${t('新账号注册或老账号下次登录后，这里会显示各国人数。','Country counts will appear after new signups or returning users sign in.')}</p>`;
    const countries = data.countries.map(row => `<tr><th scope="row">${escapeText(row.country || unknown)}</th>
      <td><strong>${fmt(row.count)}</strong>${row.backfilled?`<small class="signup-later">${t('补录','Later')} ${fmt(row.backfilled)}</small>`:''}</td>
      <td>${fmt(row.count-row.github)}</td><td>${fmt(row.github)}</td>
      <td>${signupStarCounts(row)}</td><td class="signup-extra">${fmt(row.backfilled)}</td></tr>`).join('');
    const table = `${signupStars(data)}<div class="traffic-scroll" tabindex="0">
      <table aria-label="${t('各国注册人数','Accounts by signup country')}"><thead><tr>
      <th scope="col">${t('国家或地区','Country or region')}</th><th scope="col">${t('注册人数','Total')}</th>
      <th scope="col">${t('普通注册','Local')}</th><th scope="col">${t('GitHub 注册','GitHub')}</th>
      <th scope="col">${t('是否点 Star','Starred?')}</th>
      <th scope="col" class="signup-extra">${t('其中补录','Of which added later')}</th></tr></thead><tbody>${countries}</tbody></table></div>
      <p>${t('按绑定的 GitHub 账号核对 GitSteam 仓库，含普通注册后绑定的账号。未绑定者不计入已点或未点。',
        'Checks GitSteam on GitHub, including accounts linked after signup. Unlinked accounts are excluded from both counts.')}</p>
      <p>${t('人数已含补录。地区按 IP 估算，补录反映登录时的网络出口。','Counts include later entries. IP estimates for these entries reflect the location at sign-in.')}</p>`;
    const toggle = `<button type="button" aria-expanded="${!!data.records}" data-origin-page="${data.records?0:1}">${data.records ?
      t('收起注册明细','Hide details') : t('查看注册明细与 IP','View signups and IPs')}</button>`;
    if (!data.records) return summary + table + `<div class="traffic-controls">${toggle}</div>`;
    const records = data.records.map(row => `<li>
      <div><strong>${escapeText(row.name)}</strong> #${row.member}<br>${row.method==='github'?'GitHub':t('普通注册','Local')} · ${timestamp(row.created)}</div>
      <span class="signup-star-status">${signupStarLabel(row.gitsteamStar)}</span>
      <span>${escapeText(row.country || unknown)} · ${escapeText(row.city || unknown)}</span>
      <div>${row.source==='login' ? t('注册 IP（登录补录）','Signup IP (added at sign-in)') : t('注册 IP','Signup IP')}<br>
        <code>${escapeText(row.ip || unknown)}</code></div></li>`).join('');
    return summary + table + `<div class="traffic-head"><div class="traffic-controls">${toggle}</div>
      <span>${t('按采集时间倒序 · 北京时间','Capture time · newest first · Beijing time')}</span></div>
      <ul aria-label="${t('注册明细','Signups')}">${records}</ul>
      ${data.pages>1?`<div class="traffic-controls">
        <button type="button" data-origin-page="${data.page-1}" ${data.page===1?'disabled':''}>${t('上一页','Previous')}</button>
        <span>${data.page} / ${data.pages}</span>
        <button type="button" data-origin-page="${data.page+1}" ${data.page===data.pages?'disabled':''}>${t('下一页','Next')}</button></div>`:''}`;
  }

  function mountRegistrations(panel) {
    if (!panel) return;
    const body = panel.querySelector('[data-origin-body]');
    const status = panel.querySelector('[role="status"]');
    let serial = 0, summary;
    async function show(page) {
      const request = ++serial;
      body.replaceChildren();
      status.textContent = t('正在读取注册地区…','Loading signup locations…');
      try {
        let data = !page && summary ? summary : await window.ATLAS_CATALOG.request(
          '/api/discovery/registrations' + (page?'?page='+page:''));
        if (request!==serial || !panel.open || !panel.isConnected) return;
        // Render the country totals immediately. Fetch only this repository's Star status
        // through the owner channel, never from the public traffic or account requests.
        if (page===undefined && data.starCheck?.state==='due' && data.countries.some(row=>row.linked)) {
          body.innerHTML = registrationView(data);
          status.textContent = t('正在核对 GitSteam 的 GitHub Star…','Checking GitSteam Stars on GitHub…');
          const details = body.querySelector('[data-origin-page]');
          if (details) details.disabled=true;
          try {
            data = await window.ATLAS_CATALOG.request('/api/discovery/registrations/stars',
              {method:'POST',body:'{}'});
          } catch (error) {
            if ([401,403].includes(error.status)) throw error;
            data.starCheck.state='failed';
          }
          if (request!==serial || !panel.open || !panel.isConnected) return;
        }
        if (page && data.starCheck?.state==='due' && summary?.starCheck?.state==='authorize')
          data.starCheck.state='authorize';
        summary = {total:data.total,unrecorded:data.unrecorded,countries:data.countries,starCheck:data.starCheck};
        body.innerHTML = registrationView(data);
        status.textContent = '';
        if (page !== undefined) body.querySelector('[data-origin-page]')?.focus();
      } catch (error) {
        if (request!==serial || !panel.open || !panel.isConnected) return;
        summary = null;
        body.replaceChildren();
        status.textContent = [401,403].includes(error.status) ?
          t('请重新登录管理后台，再打开注册地区。','Sign in to the admin panel again and reopen signup locations.') :
          t('无法读取注册地区，请检查网络后收起并重新打开。','Check your connection, then close and reopen signup locations.');
      }
    }
    panel.addEventListener('toggle', () => {
      if (panel.open) return show();
      ++serial;
      summary = null;
      body.replaceChildren();
      status.textContent = '';
    });
    panel.addEventListener('click', event => {
      const button = event.target.closest('[data-origin-page]');
      if (button && !button.disabled) show(Number(button.dataset.originPage));
    });
  }


  function report(data, dimension, view) {
    const started = timestamp(data.startedAt);
    const rows = data.daily.filter(row => row.date >= started.slice(0,10)).reverse();
    const daily = t('每日趋势','Daily traffic');
    const choices = Object.entries(dimensions).map(([key,name]) =>
      `<button type="button" data-dimension="${key}" aria-pressed="${dimension === key}">${name}</button>`).join('');
    const values = {...data.totals, ...data.accounts};
    const totals = fields => fields.map(([name,label]) => `<button type="button" data-metric="${name}"
      aria-pressed="${view.metric===name}" aria-controls="traffic-timeline"><span>${label}</span><strong class="${values[name]>=100000?'large-count':''}">${values[name] == null ? '—' : fmt(values[name])}</strong></button>`).join('');
    const accountNote = values.undated ? t(`${fmt(values.undated)} 个历史账号缺少注册日期，只计入累计注册。`,
      `Accounts without a signup date (${fmt(values.undated)}) count only toward total accounts.`) : '';
    return `<div class="traffic-totals traffic-period" role="group" aria-label="${t('所选时段的指标','Period metrics')}">${totals(periodFields)}</div>
      ${retention(data,view)}
      ${reminderResults(data.starReminder)}
      <section class="traffic-accounts" aria-labelledby="traffic-accounts-title">
        <div class="traffic-account-head"><h3 id="traffic-accounts-title">${t('全站账号','Site accounts')}</h3>
          <span>${t('当前总数不受日期筛选影响','All dates · current totals')}</span></div>
        <div class="traffic-totals" role="group" aria-labelledby="traffic-accounts-title">${totals(accountFields)}</div>
        <details class="signup-locations"><summary>${t('注册地区与各国人数','Signups by country')}</summary>
          <div role="status"></div><div data-origin-body></div>
        </details>
      </section>
      <section id="traffic-timeline" aria-labelledby="timeline-title">${timeline(data,view)}</section>
      ${values.visitors || values.registrations || values.newStars ? `<div class="traffic-breakdown">
        <div><h3>${daily}</h3>${breakdown(daily,t('日期','Date'),rows,row => row.date.slice(5),values.registrations != null)}</div>
        <div class="traffic-audience">
          <div class="traffic-head"><h3>${t('访客分布','Audience')}</h3>
            <div class="traffic-controls" role="group" aria-label="${t('访客分布维度','Group visitors by')}">${choices}</div>
          </div>
          <div data-audience aria-live="polite">${audienceTable(data,dimension)}</div>
        </div></div>` :
        `<p>${t('所选日期还没有记录。公开页面有人访问后，点击刷新查看。','No visits recorded yet. Refresh after someone visits a public page.')}</p>`}
      <details><summary>${t('统计口径','How we count')}</summary>
      <p>${accountNote} ${t('北京时间 '+started+' 开始统计。注册成功时按账号计一次，登录不重复计数。注册与匿名访问分开统计，无法按来源分配。点过 Star 的人数只统计本站账号，不含游客保存在浏览器里的 Star。早期已取消且没有留存的记录无法追溯。GitHub 直接登录和主动关联都计入绑定，关闭同步不等于解绑。各组访客分别去重，不能直接相加。地区、设备和浏览器均为估算。跨设备或清除存储会重复计数，拒绝跟踪或禁用存储可能漏计。下载点击不代表安装，AI 引荐只反映可识别的到访。',
        'Tracking began '+started+' Beijing time. Each new account counts once. Signing in again does not count. Signups are separate from anonymous visits and have no traffic source. Star counts exclude guest Stars saved only in a browser. Stars removed before tracking began may be missing. GitHub sign-ins and linked accounts both count. Turning off sync leaves the link in place. Visitor groups can overlap. Regions, devices and browsers are estimates. Devices and cleared storage can cause repeats. Privacy settings can hide visits. Clicks do not confirm installs. AI referrals only count recognizable visits.')}</p></details>`;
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
    const view = {metric:'engaged', unit:'day', day:''};
    function draw(focus) {
      const chart = output.querySelector('#traffic-timeline');
      for (const b of output.querySelectorAll('[data-metric]')) b.setAttribute('aria-pressed',String(b.dataset.metric===view.metric));
      chart.innerHTML = timeline(current,view);
      if (focus) chart.querySelector(focus)?.focus({preventScroll:true});
    }
    function inspect(button) {
      const previous = output.querySelector('[data-point].is-current');
      previous?.classList.remove('is-current');
      button.classList.add('is-current');
      output.querySelector('[data-readout]').textContent = button.dataset.label;
    }
    async function load(days) {
      const serial = ++requestId;
      if (days !== selected) {
        output.replaceChildren();
        current = null;
        view.unit = days===1 ? 'hour' : 'day';
        view.day = '';
      }
      selected = days;
      for (const button of root.querySelectorAll('[data-days]')) button.setAttribute('aria-pressed',String(Number(button.dataset.days) === days));
      refresh.disabled = true;
      output.setAttribute('aria-busy','true');
      status.textContent = t('正在读取流量…','Loading traffic…');
      try {
        const data = await window.ATLAS_CATALOG.request('/api/discovery/traffic?days='+days);
        if (serial !== requestId || !root.isConnected) return;
        if (!view.day || view.day < data.from || view.day > data.to || view.day===current?.to) view.day = data.to;
        if (!data.hourly?.length) view.unit = 'day';
        output.innerHTML = report(data, dimension, view);
        mountRegistrations(output.querySelector('.signup-locations'));
        current = data;
        const start = data.startedAt.slice(0,10);
        const first = data.from <= start ? data.startedAt.slice(0,16).replace('T',' ') : data.from;
        const range = first.slice(0,10) === data.to ? first : first + ' – ' + data.to;
        status.textContent = range + (data.from <= start && data.to === start ? t(' 起',' onward') : '') + t(' · 北京时间',' · Beijing time');
        status.append?.(Object.assign(document.createElement('span'),{textContent:t('点击指标查看时间线','Select a metric to view its timeline')}));
      } catch (error) {
        if (serial !== requestId) return;
        const locked = [401,403].includes(error.status);
        if (locked) { current = null; output.replaceChildren(); }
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
    for (const type of ['pointerover','focusin']) root.addEventListener(type, event => {
      const bar = event.target.closest('[data-point]');
      if (bar && current && !bar.disabled) inspect(bar);
    });
    root.addEventListener('change', event => {
      if (current && event.target.matches('[data-chart-date]') && current.daily.some(r=>r.date===event.target.value)) {
        view.day = event.target.value;
        draw('[data-chart-date]');
      }
    });
    root.addEventListener('keydown', event => {
      const bar = event.target.closest('[data-point]');
      if (!bar || !current || !['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      const available = [...output.querySelectorAll('[data-point]:not(:disabled)')];
      const index = available.indexOf(bar);
      const next = {ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:available.length-1}[event.key];
      event.preventDefault();
      available[next]?.focus({preventScroll:true});
    });
    root.addEventListener('click', event => {
      const button = event.target.closest('button');
      if (button === refresh) load(selected);
      else if (button?.dataset.days && Number(button.dataset.days) !== selected) load(Number(button.dataset.days));
      else if (current && metrics.has(button?.dataset.metric)) {
        view.metric = button.dataset.metric;
        if (view.unit==='hour' && !current.hourly.some(r=>r.date===view.day && Number.isSafeInteger(r[view.metric]))) view.day=current.to;
        draw();
        const chart = output.querySelector('#traffic-timeline');
        if (chart.getBoundingClientRect().bottom > window.innerHeight) chart.scrollIntoView({block:'nearest'});
      } else if (current && button?.dataset.drill) {
        view.unit = 'hour';
        view.day = button.dataset.drill;
        draw('[data-chart-date]');
      } else if (current && button?.dataset.point != null) {
        inspect(button);
      } else if (current && button?.dataset.unit) {
        view.unit = button.dataset.unit;
        draw('[data-unit="'+view.unit+'"]');
      } else if (current && button?.dataset.dimension && dimension !== button.dataset.dimension) {
        dimension = button.dataset.dimension;
        for (const item of output.querySelectorAll('[data-dimension]')) item.setAttribute('aria-pressed',String(item === button));
        output.querySelector('[data-audience]').innerHTML = audienceTable(current,dimension);
      }
    });
    load(selected);
  }
  window.ATLAS_TRAFFIC = {page, mount};
})();
