(() => {
  'use strict';
  const t = window.ATLAS_I18N?.t || (zh => zh);
  const english = window.ATLAS_I18N?.lang === 'en';
  const api = window.ATLAS_CATALOG;
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g,
    char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
  const safe = value => { try { const url = new URL(value); return ['http:', 'https:'].includes(url.protocol) ? url.href : ''; } catch { return ''; } };
  const date = value => {
    if (!value || !Number.isFinite(Date.parse(value))) return t('尚未运行', 'Not yet run');
    return new Intl.DateTimeFormat(t('zh-CN', 'en-US'), {timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit'}).format(new Date(value));
  };
  const running = job => job && ['queued', 'running'].includes(job.state);
  const stateNames = english ? {
    queued: 'Queued', running: 'Updating', completed: 'Update complete', partial: 'Partially complete',
    failed: 'Update failed', interrupted: 'Previous update interrupted'
  } : {queued: '等待开始', running: '正在更新', completed: '更新完成', partial: '部分完成', failed: '更新未完成', interrupted: '上次更新被中断'};
  const phaseNames = english ? {
    queued: 'This update will start shortly', searching: 'Searching GitHub for new projects',
    collecting: 'Gathering descriptions, images and demos', scoring: 'Reviewing projects and writing recommendations',
    completed: 'Projects and recommendations saved', partial: 'Completed projects saved. Retry the rest later.',
    failed: 'See the details below for what went wrong.', interrupted: 'Existing results are safe. You can restart the update.'
  } : {queued: '已排队，马上开始', searching: '正在 GitHub 寻找新项目', collecting: '正在提取官方说明、图片和演示',
    scoring: '正在检查资料并给出收录理由', completed: '本轮项目和推荐理由已保存', partial: '已保存完成的项目，其余可稍后重试',
    failed: '本轮未完成，具体原因见下方说明', interrupted: '已有结果已保留，可以重新更新'};
  let lastJob = null, observedRunAt, timer, started = false, polling = false, runPending = false;
  let mounted = null, mountedSettings = false, candidateFilter = 'candidate';
  let items = [], candidateLoading = false;
  let submittedId, progressMarkup, pollAgain = false;
  let featured, pinDraft, savingPins = false, pinsConflict = false;
  const mutations = new Set();
  const active = () => mounted && mounted.isConnected && location.hash === '#updates' && mounted.querySelector('[data-updates-root]');
  const $ = selector => active() ? mounted.querySelector(selector) : null;

  // Management requests and saved background jobs use the same server error codes.
  const errorMessages = {
    trending_unavailable: 'GitHub Trending returned no verifiable daily gains. Retry the update later.',
    trending_changed: 'Skipped a repository that was archived or could not be verified. Check its identity before resubmitting.',
    invalid_review: 'Refresh the list and select a project and review action.',
    review_missing: 'This project is not published. Refresh the list.',
    review_pinned: 'Unpin this project and save the homepage before archiving.',
    review_conflict: 'This project changed in another window. Refresh the list before reviewing it.',
    featured_archived: 'This project is archived. Restore it or choose another project.',
    management_required: 'Sign in with the linked site owner account to manage projects.',
    management_origin: 'GitSteam could not verify this request. Refresh the admin page and try again.',
    external_origin: 'This request came from another site. Try again from the local preview page.',
    external_host: 'Open the local preview at 127.0.0.1 or localhost and try again.',
    invalid_settings: 'The settings format is invalid. Check the form and submit it again.',
    unknown_setting: 'Unsupported setting. Use only the fields on this page.',
    invalid_cadence: 'Choose Weekly, Every 30 days or Manual only as the update frequency.',
    invalid_threshold: 'Enter a whole number from 0 to 100 for the priority score. Your settings haven’t been saved.',
    invalid_max_repos: 'Enter a whole number from 1 to 16 for projects per batch. Your settings haven’t been saved.',
    invalid_auto_publish: 'New projects require manual review. Omit autoPublish or set it to false.',
    invalid_queries: 'Enter 1 to 5 GitHub queries with 3 to 250 characters each.',
    invalid_repository: 'Enter owner/repo or https://github.com/owner/repo without a branch or file path.',
    invalid_repositories: 'Check the number of repositories against your batch limit, or leave it blank for automatic discovery.',
    invalid_run_payload: 'Submit a list of repositories or run discovery without one.',
    invalid_idempotency_key: 'The request ID is invalid. Check the current update, then submit a new request.',
    idempotency_conflict: 'That request ID was used for a different batch. Start a new request.',
    repository_replaced: 'A different GitHub repository now uses this name. Check the original repository and refresh its new URL first.',
    candidate_not_found: 'Candidate not found. Refresh the candidate list and try again.',
    already_published: 'This project is already published. Refresh the catalog to view it.',
    invalid_featured: 'Choose a project or Automatic for each of the five slots, then save again.',
    duplicate_featured: 'A project can only be pinned once. Choose a different project or Automatic.',
    featured_unavailable: 'A selected project is unavailable. Choose a published project or Automatic.',
    featured_conflict: 'The homepage selection changed elsewhere. Review your draft or load the saved selection.',
    job_not_found: 'Update not found. Refresh the page to see the current update.',
    service_restarted: 'The service restarted mid-update. Completed work is safe. Run the update again to finish the batch.',
    collection_error: 'Couldn’t collect this repository. Completed work is safe. Try this repository again later.',
    batch_stopped: 'Skipped to stay within the GitHub rate limit. Run the update again when the limit resets.',
    github_rate_limit: 'GitHub has limited requests. Completed work is safe. Retry after the limit resets.',
    request_budget: 'This batch reached its request limit. Completed work is safe. Retry with a smaller batch.',
    repository_private: 'This repository is private. Submit a public GitHub repository.',
    repository_not_found: 'Public repository or README not found. Check owner/repo and public access.',
    github_token_invalid: 'GitHub rejected the token. Update GITHUB_TOKEN in .env or remove it to retry anonymously.',
    github_response: 'GitHub could not provide this content. Existing results are safe. Try again later.',
    github_invalid_json: 'GitHub returned incomplete data. Try collecting this repository again later.',
    github_invalid_repository: 'The GitHub response lacks a repository name. Check the address and try again.',
    github_invalid_search: 'GitHub returned invalid search results. Run discovery again later.',
    readme_invalid_format: 'Couldn’t read the README. Review it on GitHub and try again later.',
    readme_invalid_path: 'Invalid README path. Check the repository and try again.',
    proxy_dns_unavailable: 'DNS resolution through the proxy is unavailable. Check the proxy and try again.',
    web_port: 'The source uses a nonstandard port. Choose a public URL on port 80 or 443.',
    unsafe_url: 'Provide a public HTTP or HTTPS URL without credentials.',
    response_too_large: 'The source is too large. Choose a smaller README or official page.',
    network_dns: 'Couldn’t resolve the source domain. Check your connection and try again.',
    network_timeout: 'The source timed out. Existing results are safe. Check your connection and try again.',
    network_unavailable: 'Couldn’t reach the source. Existing results are safe. Check your connection and try again.',
    redirect_insecure: 'The redirect does not use HTTPS. Use the final HTTPS URL.',
    redirect_limit: 'The source redirected too many times or omitted its destination. Use the final public URL.',
    redirect_refused: 'The request was redirected and was not repeated. Check the final API URL.',
    redirect_invalid: 'The source returned an invalid redirect. Use its final public URL.',
    local_server_error: 'Couldn’t confirm the result. Check the current status before trying again. If the problem persists, contact the administrator.'
  };

  function serverError(error) {
    const text = Object.hasOwn(errorMessages, error.code) ? errorMessages[error.code] :
      'Couldn’t confirm the result. Check the update status before trying again.';
    return text + (error.requestId ? ' (Reference ' + error.requestId + ')' : '');
  }

  function jobError(error) {
    if (typeof error === 'string') return english ? serverError({}) : error;
    const repo = error.repo || error.repository || '';
    if (english) return (repo ? repo + ' — ' : '') + serverError(error);
    return repo + '：' + (error.message || error.error || '资料读取未完成') + (error.action ? ' ' + error.action : '');
  }

  function errorText(error) {
    if (typeof error === 'string') return error;
    if (english) return error.status || error.requestId || (error.code && error.code !== 'SERVICE_UNAVAILABLE') ? serverError(error) : error.message;
    return error.message + (error.action ? ' ' + error.action : '') +
      (error.requestId ? '（问题编号：' + error.requestId + '）' : '');
  }

  function message(error, success = false) {
    const node = $('#updates-message');
    if (!node) return;
    node.hidden = false;
    node.className = 'updates-message ' + (success ? 'is-success' : 'is-error');
    node.setAttribute('role', success ? 'status' : 'alert');
    node.textContent = errorText(error);
    if (error.field) {
      const input = mounted.querySelector('[name="' + CSS.escape(error.field) + '"]');
      if (input) { input.setAttribute('aria-invalid', 'true'); input.focus(); }
    }
  }

  const starCount = stars => Number.isFinite(stars) ? stars.toLocaleString(t('zh-CN', 'en-US')) + t(' Star', stars === 1 ? ' star' : ' stars') :
    t('Star 待核对', 'Star count pending');

  function projectAnchor(project) {
    const url = '/' + t('zh', 'en') + '/projects/' + encodeURIComponent(project.id);
    return '<a href="' + esc(url) + '" target="_blank" rel="noopener" title="' + esc(project.fullName || project.repo) +
      '">' + esc(project.name || project.fullName) + '</a>';
  }

  function projectList(title, projects) {
    if (!projects?.length) return '';
    return '<div class="update-results"><h3>' + esc(title) + '</h3><ul>' +
      projects.map(p => '<li>' + projectAnchor(p) + ' <span>' + starCount(p.stars) + '</span></li>').join('') +
      '</ul></div>';
  }

  function feedback(html) {
    const node = $('#repository-feedback');
    if (node) node.innerHTML = html;
  }

  function showSubmission(job) {
    if (!submittedId || job?.id !== submittedId || running(job)) return;
    submittedId = null;
    const p = job.updatedProjects?.[0];
    if (p) {
      feedback('<strong>' + t('已更新现有项目', 'Existing project updated') +
        '</strong> ' + projectAnchor(p) + ' · ' + starCount(p.stars) +
        (Number.isFinite(p.score) ? ' · ' + p.score + t(' 分', ' pts') : ''));
    } else if (job.errors?.length) {
      feedback(esc(jobError(job.errors[0])));
    } else if (job.submission) {
      const submitted = job.submission;
      feedback(esc(submitted.name) + (submitted.status === 'dismissed'
        ? t(' 的资料已更新，仍在「暂不收录」。',' refreshed. It remains in Dismissed.')
        : t(' 已采集到候选项目，等你决定是否收录。',' added to Candidates for your review.')) +
        '<button class="button" type="button" data-locate="' + esc(submitted.id) + '">' +
        t('查看这个候选','Review this project') + '</button>');
    } else if (job.counts?.candidates) {
      feedback(t('已采集，请在下方「候选项目」中查看评分和收录选项。', 'Collected. See Candidates below for the score and publishing options.'));
    } else {
      feedback(t('采集已结束，请查看上方更新结果。', 'Collection finished. See the update results above.'));
    }
  }

  function showReviewCount(status) {
    const due = $('#review-due');
    if (due) due.textContent = status.reviewDue > 0 ? t(' · ' + status.reviewDue + ' 项到期',' · ' + status.reviewDue + ' due') : '';
  }

  function renderProgress(status) {
    showReviewCount(status);
    const node = $('#discovery-progress');
    if (!node) return;
    const job = status.activeJob || status.lastJob || lastJob;
    const settings = status.settings || {};
    const counts = job && job.counts || {};
    const cadence = settings.cadence === 'monthly' ? t('每 30 天', 'Every 30 days') : settings.cadence === 'manual' ? t('仅手动', 'Manual only') : t('每周四 09:00（北京时间）', 'Thursdays at 09:00 (UTC+8)');
    const next = settings.cadence === 'manual' ? t('由你点击开始', 'Start manually') : status.nextRunAt ? date(status.nextRunAt) + t('（北京时间）', ' (Beijing time)') : t('首次更新后安排', 'Scheduled after the first update');
    const model = status.modelConfigured ? t('规则评分 + 模型辅助', 'Rules with AI assistance') : t('规则评分', 'Rules');
    const errors = job && Array.isArray(job.errors) ? job.errors : [];
    const html = '<div class="update-schedule"><div><span class="update-label">' + t('自动发现', 'Discovery schedule') + '</span><strong>' + cadence +
      '</strong><span>' + t('下次：', 'Next run · ') + esc(next) + '</span></div><div><span class="update-label">' + t('筛选方式', 'Scoring') + '</span><strong>' + model +
      '</strong><span>' + t('每次批量更新都会查找 GitHub 日榜飙升项目。新项目由你决定是否收录。', 'Every batch checks GitHub Trending. All new projects go to Candidates for your review.') + '</span></div></div>' +
      '<div class="job-summary"><div><h2>' + esc(job ? stateNames[job.state] || job.state : t('准备好发现新项目', 'Ready to find new projects')) + '</h2><p>' +
      esc(job ? (phaseNames[job.phase] || t('正在读取项目资料', 'Loading project details')) + (job.currentRepository ? ' · ' + job.currentRepository : '') : t('上次更新：', 'Last update · ') + date(status.lastRunAt)) +
      (job?.finishedAt ? ' · ' + date(job.finishedAt) + t('（北京时间）', ' · Beijing time') : '') + '</p></div>' +
      '<button class="button button-primary" type="button" data-run ' + (runPending || running(job) ? 'disabled' : '') + '>' +
      (runPending || running(job) ? t('正在更新…', 'Updating…') : t('立即更新', 'Update now')) + '</button></div>' +
      (job ? '<div class="update-counts"><span>' + t('已处理 ', 'Processed ') + '<strong>' + esc(job.done ?? counts.processed ?? 0) +
      '</strong> / ' + esc(job.total || counts.discovered || 0) + '</span>' + (counts.updated ? '<span>' + t('已更新 ', 'Refreshed ') + '<strong>' + esc(counts.updated) + '</strong></span>' : '') +
      '<span>' + t('进入候选 ', 'Candidates ') + '<strong>' + esc(counts.candidates || 0) + '</strong></span>' +
      (job.trending ? '<span>' + t('其中飙升项目 ', 'From Trending ') + '<strong>' + esc(job.trending.candidates) + '</strong></span>' +
        '<span>' + t('日榜已核对 ', 'Daily chart checked ') + '<strong>' + esc(job.trending.found) + '</strong></span>' : '') +
      (counts.failed ? '<span>' + t('待重试 ', 'To retry ') + '<strong>' + esc(counts.failed) + '</strong></span>' : '') + '</div>' : '') +
      (running(job) ? '<progress aria-label="' + t('项目采集进度', 'Project collection progress') + '" max="' + Math.max(1, job.total || 1) + '" value="' + (job.done || 0) + '"></progress>' : '') +
      projectList(t('已更新现有项目', 'Existing projects refreshed'), job?.updatedProjects) +
      (errors.length ? '<details class="update-errors"><summary>' +
      t('查看 ' + errors.length + ' 条未完成说明', 'View issues (' + errors.length + ')') + '</summary><ul>' +
      errors.map(error => '<li>' + esc(jobError(error)) + '</li>').join('') +
      '</ul></details>' : '') + '<p class="update-footnote">' + t('服务运行时按计划采集；关闭服务后，下次启动会检查错过的更新。', 'Scheduled updates run while the service is online. When it restarts, it checks for missed updates.') + '</p>';
    if (html !== progressMarkup || !node.querySelector('.job-summary')) {
      node.innerHTML = progressMarkup = html;
    }
    const submit = $('#repository-submit');
    if (submit) {
      submit.disabled = runPending || !!submittedId || !!running(job);
      submit.textContent = submit.disabled ? t('正在采集…', 'Collecting…') : t('采集这个项目', 'Collect project');
    }
    const indicator = document.querySelector('#update-indicator');
    if (indicator) indicator.textContent = running(job) ? t('更新中', 'Updating') : '';
  }

  function fillSettings(status) {
    if (!active() || mountedSettings) return;
    const settings = status.settings || {};
    ['cadence', 'threshold', 'maxRepos'].forEach(name => {
      const input = mounted.querySelector('[name="' + name + '"]');
      if (input && settings[name] != null) input.value = settings[name];
    });
    mountedSettings = true;
  }

  const starsOf = p => window.ATLAS_REPOSITORY_SNAPSHOT.repositories[p.id]?.stars;
  const byPriority = (a,b) => (window.ATLAS_DISCOVERY?.coverTier?.(a) || 0) - (window.ATLAS_DISCOVERY?.coverTier?.(b) || 0)
    || (starsOf(b) ?? -1) - (starsOf(a) ?? -1) || a.name.localeCompare(b.name);
  const published = () => window.ATLAS_PROJECTS.filter(p => !p.archived);
  const poster = p => safe(window.ATLAS_DISCOVERY?.featuredPoster?.(p));
  const thumbnail = p => {
    const url = poster(p);
    return `<span class="featured-poster" aria-hidden="true"><span>${t('暂无封面','No cover')}</span>${url ?
      '<img src="' + esc(url) + '" alt="" loading="lazy" decoding="async">' : ''}</span>`;
  };
  function loadThumbnails(root) {
    root.querySelectorAll('img').forEach(image => {
      const ready = () => { image.dataset.ready = 'true'; };
      image.addEventListener('load', ready, {once:true});
      if (image.complete && image.naturalWidth) ready();
    });
  }

  let picker;
  function chooseFeature(index) {
    if (picker || !featured || savingPins) return;
    const pins = pinDraft || featured.pins;
    const automatic = featured.automaticIds.filter(id => !pins.includes(id));
    const slots = pinDraft ? pins.map(id => id || automatic.shift()) : featured.ids;
    const projects = published().sort(byPriority);
    const occupied = id => pins.includes(id) && pins[index] !== id;
    let selected = projects.find(p => p.id === slots[index]);
    const number = index + 1;
    const dialog = picker = document.createElement('dialog');
    dialog.className = 'feature-picker';
    dialog.setAttribute('aria-labelledby', 'picker-title');
    dialog.innerHTML = `<div class="picker-heading">
      <h2 id="picker-title">${t('为第 ' + number + ' 位选项目','Choose a project for slot ' + number)}</h2>
      <button type="button" class="icon-button" aria-label="${t('关闭选图','Close picker')}" data-picker-close autofocus>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div>
      <div class="picker-workspace">
        <div class="picker-tools">
          <input type="search" aria-label="${t('搜索已收录项目','Search published projects')}" placeholder="${t('搜索名称、作者或用途','Name, owner or use')}" autocomplete="off">
          <select aria-label="${t('项目排序','Sort projects')}">
            <option value="default">${t('综合排序','Recommended')}</option>
            <option value="stars">${t('Star 最多','Most stars')}</option>
            <option value="new">${t('最近发现','Recently found')}</option>
            <option value="name">${t('项目名称','Name')}</option>
          </select>
          <label><input type="checkbox"> ${t('只看有图','Covers only')}</label>
        </div>
        <div class="picker-grid" aria-label="${t('项目封面','Project covers')}"></div>
        <div class="picker-stage">
          <div class="picker-meta"><strong>${t('首页预览','Homepage preview')}</strong><span></span></div>
          <div class="picker-still feature" aria-hidden="true"></div>
          <div class="picker-details" aria-live="polite"></div>
          <button class="button button-primary" type="button" data-picker-apply>${t('选到第 ' + number + ' 位','Use in slot ' + number)}</button>
          <small>${t('选好后，点「保存大屏」才会生效。','Save features after selecting to apply changes.')}</small>
        </div>
      </div>`;
    const field = dialog.querySelector('input'), sort = dialog.querySelector('select');
    const coversOnly = dialog.querySelector('input[type="checkbox"]');
    const grid = dialog.querySelector('.picker-grid'), apply = dialog.querySelector('[data-picker-apply]');
    const still = dialog.querySelector('.picker-still'), details = dialog.querySelector('.picker-details');
    const meta = dialog.querySelector('.picker-meta span');
    function show(project) {
      selected = project;
      grid.querySelectorAll('[data-choice]').forEach(button =>
        button.setAttribute('aria-pressed', String(button.dataset.choice === project?.id)));
      apply.disabled = !project || occupied(project.id);
      still.hidden = !project;
      meta.textContent = project ? starCount(starsOf(project)) : '';
      if (!project) {
        still.replaceChildren();
        details.textContent = t('请从列表中选择项目。','Choose a project from the list.');
        return;
      }
      window.ATLAS_DISCOVERY.featuredStill(still, project);
      details.innerHTML = projectAnchor(project) +
        '<p>' + esc(project.subtitle || project.repo) + '</p>' +
        (occupied(project.id) ? '<span>' + t('已固定到第 ' + (pins.indexOf(project.id)+1) + ' 位，请先取消原来的固定。',
          'Already pinned to slot ' + (pins.indexOf(project.id)+1) + '. Unpin it there first.') + '</span>' : '');
    }
    function filter() {
      const key = field.value.trim().toLowerCase();
      const results = projects.filter(p => (!coversOnly.checked || poster(p))
        && [p.name, p.repo, p.subtitle, ...p.tags].join(' ').toLowerCase().includes(key));
      if (sort.value === 'stars') results.sort((a,b) => (starsOf(b) ?? -1) - (starsOf(a) ?? -1));
      if (sort.value === 'new') results.sort((a,b) => (Date.parse(b.discoveredAt)||0) - (Date.parse(a.discoveredAt)||0));
      if (sort.value === 'name') results.sort((a,b) => a.name.localeCompare(b.name));
      grid.innerHTML = results.map(p => {
        const position = pins.indexOf(p.id) + 1;
        return `<button type="button" data-choice="${esc(p.id)}" title="${esc(p.name)}">${thumbnail(p)}
          ${position ? '<b>' + t('第 ' + position + ' 位','Slot ' + position) + '</b>' : ''}
          <strong>${esc(p.name)}</strong><small>${starCount(starsOf(p))}</small></button>`;
      }).join('') || '<p>' + t('没有符合条件的项目，试试其他名称或取消「只看有图」。','No matches. Try a different name or turn off Covers only.') + '</p>';
      grid.scrollTop = 0;
      loadThumbnails(grid);
      show(results.includes(selected) ? selected : results.find(p => !occupied(p.id)) || results[0]);
    }
    field.addEventListener('input', filter);
    sort.addEventListener('change', filter);
    coversOnly.addEventListener('change', filter);
    grid.addEventListener('click', event => {
      const choice = event.target.closest('[data-choice]');
      if (choice) show(projects.find(p => p.id === choice.dataset.choice));
    });
    apply.addEventListener('click', () => {
      if (!active() || !selected || apply.disabled) return;
      const draft = [...(pinDraft || featured.pins)];
      const id = selected.id;
      if (!published().some(p => p.id === id) || draft.some((p,i) => i !== index && p === id)) {
        details.textContent = t('项目状态已变化，请关闭选图后重新选择。','This project changed. Close the picker and choose again.');
        apply.disabled = true;
        return;
      }
      draft[index] = id;
      editPins(draft);
      dialog.close();
    });
    dialog.querySelector('[data-picker-close]').addEventListener('click', () => dialog.close());
    const onRoute = () => dialog.close();
    window.addEventListener('hashchange', onRoute);
    dialog.addEventListener('close', () => {
      window.removeEventListener('hashchange', onRoute);
      dialog.remove();
      picker = null;
    }, {once:true});
    document.body.append(dialog);
    dialog.showModal();
    filter();
  }

  function featuredPanel() {
    return '<section id="featured-panel" class="update-panel" aria-labelledby="featured-title" tabindex="-1" hidden>' +
      '<div class="featured-heading"><h2 id="featured-title">' + t('首页大屏', 'Homepage features') + '</h2>' +
      '<a target="_blank" rel="noopener" href="/' + t('zh', 'en') + '/">' + t('查看首页', 'View homepage') + '</a></div>' +
      '<p>' + t('点「看图选项目」预览首页效果。改回「自动推荐」即可取消固定。',
        'Browse covers to preview each slot. Choose Automatic to unpin a project.') + '</p>' +
      '<form id="featured-form"><div class="featured-slots">' + Array.from({length: 5}, (_, i) =>
        '<div class="featured-slot"><label for="featured-' + i + '">' + t('第 ' + (i + 1) + ' 位', 'Slot ' + (i + 1)) +
        ' · <span data-pin-mode></span></label><div class="featured-preview"></div>' +
        '<div class="slot-tools"><button type="button" class="button" data-pick="' + i + '" aria-haspopup="dialog">' + t('看图选项目', 'Browse covers') + '</button>' +
        '<select id="featured-' + i + '" data-slot="' + i + '"></select></div></div>').join('') +
      '</div><div class="featured-actions"><button type="submit" class="button button-primary" id="featured-save">' + t('保存大屏', 'Save features') +
      '</button><button type="button" class="button" id="featured-auto">' + t('全部改为自动', 'Set all to automatic') +
      '</button><button type="button" class="button" id="featured-undo">' + t('撤销更改', 'Undo changes') +
      '</button><span id="featured-feedback" role="status"></span></div></form></section>';
  }

  function featuredNotice(text) {
    const node = $('#featured-feedback');
    if (node && node.textContent !== text) node.textContent = text;
  }

  function renderFeatured(next) {
    const panel = $('#featured-panel');
    if (!panel) return;
    if (next && (!featured || next.revision >= featured.revision)) {
      if (pinDraft && next.revision !== featured.revision) {
        if (pinDraft.every((id, i) => id === next.pins[i])) {
          pinDraft = null;
          pinsConflict = false;
          featuredNotice(t('首页大屏已更新。', 'Homepage updated.'));
        } else pinsConflict = true;
      }
      featured = next;
    }
    if (!featured || !api.state.ready) return;
    if (panel.hidden && location.search && new URLSearchParams(location.search).get('panel') === 'featured') {
      requestAnimationFrame(() => { if (active()) panel.scrollIntoView({block:'start'}); });
    }
    panel.hidden = false;
    $('#jump-featured').disabled = false;
    const projects = new Map(published().map(p => [p.id, p]));
    const repositories = window.ATLAS_REPOSITORY_SNAPSHOT.repositories;
    const pins = pinDraft || featured.pins;
    const automatic = featured.automaticIds.filter(id => !pins.includes(id));
    const ids = pinDraft ? pins.map(id => id || automatic.shift()) : featured.ids;
    const options = '<option value="">' + t('自动推荐', 'Automatic') + '</option><optgroup label="' + t('固定项目', 'Pin a project') + '">' +
      [...projects.values()].sort(byPriority).map(p =>
        '<option value="' + esc(p.id) + '">' + esc(p.name) + (repositories[p.id]?.fullName ? ' · ' + esc(repositories[p.id].fullName.split('/')[0]) : '') +
        '</option>').join('') + '</optgroup>';
    panel.querySelectorAll('.featured-slot').forEach((slot, index) => {
      const select = slot.querySelector('select'), preview = slot.querySelector('.featured-preview');
      const p = projects.get(ids[index]);
      slot.querySelector('[data-pin-mode]').textContent = pins[index] ? t('固定', 'Pinned') : t('自动', 'Automatic');
      // Keep select elements and drafts alive when a poll adds new projects.
      if (select.dataset.version !== String(api.state.catalogVersion) && document.activeElement !== select) {
        select.innerHTML = options;
        select.dataset.version = String(api.state.catalogVersion);
      }
      select.querySelectorAll('option').forEach(option => {
        const taken = !!option.value && pins.includes(option.value) && option.value !== pins[index];
        if (option.disabled !== taken) option.disabled = taken;
      });
      slot.querySelector('.slot-tools').querySelector('[data-pick]').disabled = savingPins;
      select.disabled = savingPins;
      if (select.value !== (pins[index] || '')) select.value = pins[index] || '';
      const key = JSON.stringify([api.state.catalogVersion, ids[index]]);
      if (preview.dataset.key === key) return;
      preview.dataset.key = key;
      if (!p) {
        preview.textContent = ids[index] ? t('正在读取项目…', 'Loading project…') : t('等待收录', 'No project yet');
        return;
      }
      preview.innerHTML = '<button class="slot-picture" data-pick="' + index + '" type="button" aria-haspopup="dialog" aria-label="' +
        t('预览第 ' + (index+1) + ' 位','Preview slot ' + (index+1)) + '">' + thumbnail(p) + '</button>' +
        projectAnchor(p) + '<span class="featured-stars">' + starCount(repositories[p.id]?.stars) + '</span>';
      loadThumbnails(preview);
    });
    $('#featured-save').disabled = savingPins || !pinDraft;
    $('#featured-auto').disabled = savingPins || !pins.some(Boolean);
    $('#featured-undo').hidden = !pinDraft;
    $('#featured-undo').disabled = savingPins;
    $('#featured-undo').textContent = pinsConflict ? t('载入已保存设置', 'Load saved settings') : t('撤销更改', 'Undo changes');
    if (pinsConflict && !savingPins) featuredNotice(t('大屏设置已在其他页面更改。已保留你的选择，请载入已保存设置，或核对后再次保存。',
      'The selection changed elsewhere. Load the saved settings or review your draft and save again.'));
  }

  function editPins(pins) {
    if (savingPins) return;
    pinDraft = pins.some((id, i) => id !== featured.pins[i]) ? pins : null;
    if (!pinDraft) pinsConflict = false;
    featuredNotice(!pinDraft ? '' : pins.every(Boolean) ?
      t('保存后五个位置都会固定，更新时不再自动更换。', 'Saving will pin all five slots. New batches won’t change the homepage.') :
      t('正在预览，保存后生效。', 'Preview only. Save to apply.'));
    renderFeatured();
  }

  async function savePins() {
    if (!pinDraft || savingPins) return;
    const pins = pinDraft, revision = featured.revision;
    const duplicate = pins.findIndex((id, i) => id && pins.indexOf(id) !== i);
    if (duplicate >= 0) {
      featuredNotice(t('同一项目只能固定一次。请换一个项目或改为「自动推荐」。', errorMessages.duplicate_featured));
      $('#featured-' + duplicate).focus();
      return;
    }
    savingPins = true;
    pinsConflict = false;
    featuredNotice(t('正在保存…', 'Saving…'));
    renderFeatured();
    try {
      const result = await api.request('/api/discovery/featured', {method: 'POST', body: JSON.stringify({pins, revision})});
      if (!Array.isArray(result.featured?.pins)) throw new Error(t('未收到完整的大屏设置。请检查首页后再重试。',
        'The save response was incomplete. Check the homepage before trying again.'));
      pinDraft = null;
      pinsConflict = false;
      featured = result.featured;
      featuredNotice(t('首页大屏已更新。', 'Homepage updated.'));
      try {
        await api.refresh(true);
        if ($('#review-panel')?.open) $('#review-panel').dispatchEvent(new Event('review-refresh'));
      } catch {
        featuredNotice(t('已保存大屏设置，当前目录未刷新。请检查网络后刷新页面。', 'Saved. Check your connection and reload to refresh this catalog.'));
      }
    } catch (error) {
      featuredNotice(errorText(error));
      if (error.code === 'featured_conflict') {
        try {
          const status = await api.status(true);
          renderFeatured(status.featured);
          if (status.catalogVersion !== api.state.catalogVersion) await api.refresh(true);
        } catch {
          featuredNotice(t('暂时无法载入最新设置。选择已保留，请检查网络后重试。', 'Could not load the latest settings. Your draft is safe. Check your connection and try again.'));
        }
      }
    } finally {
      savingPins = false;
      renderFeatured();
    }
  }

  function reviewPanel() {
    return `<details class="update-panel" id="review-panel" tabindex="-1">
      <summary>${t('30 天复查','30-day review')}<span id="review-due"></span></summary>
      <p>${t('收录或继续推荐满 30 天后进入复查。没有收录日期的老项目从启用复查当天算起，可随时在「推荐中」提前查看。',
        'Review projects 30 days after publication or renewal. For older projects without a publication date, the first check starts the clock. Review active projects anytime.')}</p>
      <div class="review-tools">
        <div class="traffic-controls" role="group" aria-label="${t('复查状态','Review status')}">
          <button type="button" data-list="due" aria-pressed="true">${t('到期','Due')}</button>
          <button type="button" data-list="active" aria-pressed="false">${t('推荐中','Active')}</button>
          <button type="button" data-list="archived" aria-pressed="false">${t('已归档','Archived')}</button>
        </div>
        <input aria-label="${t('查找复查项目','Find project to review')}" type="search" placeholder="${t('名称或仓库','Name or repo')}">
        <button type="button" class="button" data-reload>${t('刷新','Refresh')}</button>
      </div>
      <div class="review-message" role="status"></div><div class="review-rows"></div></details>`;
  }

  function mountReviews(panel) {
    if (!panel) return;
    let filter = 'due', records = [], confirmId = null, busy = false;
    const rows = panel.querySelector('.review-rows'), notice = panel.querySelector('.review-message');
    const field = panel.querySelector('input');
    const labels = {
      keep:t('继续推荐','Keep for 30 days'), archive:t('归档','Archive'), restore:t('恢复推荐','Restore'),
      confirm:t('确认归档','Confirm archive'), cancel:t('取消','Cancel')
    };
    const button = action => `<button class="button" type="button" data-review="${action}">${labels[action]}</button>`;
    function draw() {
      const query = field.value.trim().toLowerCase();
      const byId = new Map(window.ATLAS_PROJECTS.map(p => [p.id,p]));
      const matches = records.filter(record => {
        const p = byId.get(record.id);
        return p && (filter === 'due' ? record.due : (filter === 'archived') === !!record.archivedAt)
          && (p.name + ' ' + p.repo).toLowerCase().includes(query);
      }).sort((a,b) => Number(b.due)-Number(a.due) || byPriority(byId.get(a.id),byId.get(b.id)));
      rows.innerHTML = matches.map(record => {
        const p = byId.get(record.id), stars = starsOf(p), score = p.evaluation?.score;
        const pinned = featured?.pins.includes(p.id);
        const high = stars > 200 || (poster(p) && score >= (api.state.status?.settings?.threshold ?? 70));
        const hint = record.archivedAt ? t('已归档','Archived') : pinned ? t('大屏已固定','Pinned') :
          high ? t('建议继续推荐','Consider keeping') : t('请人工判断','Check project');
        const when = record.archivedAt ? date(record.archivedAt) :
          (record.due ? t('已到期 · ','Due · ') : t('下次复查 · ','Next review · ')) + date(record.dueAt);
        const confirm = record.id === confirmId;
        const actions = confirm ? button('cancel') + button('confirm') : record.archivedAt ? button('restore') :
          button('keep') + (pinned ? '' : button('archive'));
        return `<div class="review-row" data-id="${esc(p.id)}">${thumbnail(p)}
          <div>${projectAnchor(p)}<small>${starCount(stars)} · ${hint}${!poster(p) ? t(' · 无图',' · No cover') : ''}</small>
          <small>${when}</small></div><div class="review-action">${confirm ?
          '<span>' + t('退出推荐，仍可搜索、收藏和下载。','Remove from recommendations? Search, stars and downloads remain available.') + '</span>' : ''}${actions}</div></div>`;
      }).join('') || '<p>' + (query ? t('没有匹配项目，请更换名称。','No match. Try another name.') :
        filter === 'due' ? t('暂无到期项目。可在「推荐中」提前复查。','Nothing is due. Choose Active to review early.') :
        t('当前列表没有项目。','This list is empty.')) + '</p>';
      loadThumbnails(rows);
    }
    async function refresh(change) {
      if (busy || !active()) return;
      busy = true;
      let saved = false;
      panel.setAttribute('aria-busy','true');
      const lock = value => panel.querySelectorAll('button,input').forEach(input => { input.disabled = value; });
      lock(true);
      notice.textContent = change ? t('正在保存复查结果…','Saving review…') : t('正在读取复查列表…','Loading reviews…');
      try {
        if (change) {
          await api.request('/api/discovery/reviews',{method:'POST',body:JSON.stringify(change)});
          saved = true;
        }
        const result = await api.request('/api/discovery/reviews');
        if (!Array.isArray(result.items)) throw new Error(t('复查列表不完整，请刷新。','Incomplete review list. Refresh to retry.'));
        const status = await api.status(true);
        if (status.catalogVersion !== api.state.catalogVersion || !api.state.ready) await api.refresh(true);
        if (!active() || !panel.isConnected) return;
        renderFeatured(status.featured);
        showReviewCount(status);
        records = result.items;
        confirmId = null;
        draw();
        notice.textContent = saved ? t('已保存。','Saved. ') + ({
          keep:t('30 天后再次复查。','Review again in 30 days.'),
          archive:t('项目已退出推荐，可在「已归档」中恢复。','Removed from recommendations. Restore from Archived.'),
          restore:t('项目已恢复推荐。','Project restored.')
        })[change.action] : '';
      } catch (error) {
        notice.textContent = (saved ? t('复查已保存，请刷新列表。','Saved. Refresh the list. ') : '') + errorText(error);
        if (error.code === 'management_required' && active()) render(mounted,true);
      } finally {
        busy = false;
        lock(false);
        panel.removeAttribute('aria-busy');
      }
    }
    panel.addEventListener('toggle', () => { if (panel.open) refresh(); });
    field.addEventListener('input', () => { confirmId = null; draw(); });
    panel.addEventListener('click', event => {
      if (busy) return;
      const target = event.target.closest('button');
      if (!target) return;
      if (target.hasAttribute('data-reload')) { refresh(); return; }
      if (target.dataset.list) {
        filter = target.dataset.list;
        panel.querySelectorAll('[data-list]').forEach(btn => btn.setAttribute('aria-pressed', String(btn===target)));
        confirmId = null;
        draw();
        return;
      }
      const action = target.dataset.review;
      if (!action) return;
      const id = target.closest('[data-id]').dataset.id;
      if (action === 'archive' || action === 'cancel') {
        confirmId = action === 'archive' ? id : null;
        draw();
        rows.querySelector('[data-review="cancel"]')?.focus({preventScroll:true});
        return;
      }
      const record = records.find(item => item.id === id);
      if (record && (action !== 'confirm' || confirmId === id)) {
        refresh({id,action:action === 'confirm' ? 'archive' : action,revision:record.revision});
      }
    });
    panel.addEventListener('review-refresh', () => { if (panel.open) refresh(); });
  }

  function renderCandidates() {
    const node = $('#candidate-list');
    if (!node) return;
    const visible = items.filter(item => {
      if (candidateFilter === 'dismissed') return ['dismissed', 'rejected'].includes(item.status);
      if (['dismissed', 'rejected', 'published'].includes(item.status)) return false;
      return candidateFilter !== 'rising' || item.trending;
    });
    if (candidateFilter === 'rising') {
      visible.sort((a,b) => b.trending.checkedAt.localeCompare(a.trending.checkedAt) || b.trending.gain - a.trending.gain);
    }
    const count = $('#candidate-count');
    if (count) count.textContent = String(visible.length);
    if (!visible.length) {
      node.innerHTML = '<div class="candidate-empty"><h3>' + (candidateLoading ? t('正在读取候选项目', 'Loading candidates') :
        candidateFilter === 'rising' ? t('暂无待判断的飙升项目', 'No rising projects to review') :
        candidateFilter === 'dismissed' ? t('还没有暂不收录的项目', 'No dismissed projects') : t('当前没有待判断项目', 'No projects to review')) + '</h3><p>' +
        (candidateLoading ? t('已收录的项目仍可正常浏览。', 'You can still browse published projects.') : candidateFilter === 'rising' ? t('点击「立即更新」查找 GitHub 日榜项目。','Run an update to check GitHub Trending.') : t('可以粘贴仓库地址，也可以等待下一次自动采集。', 'Paste a repository URL or wait for the next collection.')) + '</p></div>';
      return;
    }
    const priority = api.state.status?.settings?.threshold ?? 70;
    node.innerHTML = visible.map(item => {
      const project = item.project || {}, evaluation = item.evaluation || project.evaluation || {};
      const repository = item.repository || {};
      const media = (project.media || []).find(m => !m.unavailable && (safe(m.poster) || ['image','gif'].includes(m.kind) && safe(m.url)));
      const image = media && (safe(media.poster) || safe(media.url));
      const pending = mutations.has(item.id);
      const weaknesses = Array.isArray(evaluation.weaknesses) ? evaluation.weaknesses : [];
      const reasons = Array.isArray(evaluation.reasons) ? evaluation.reasons : [];
      const advice = !Number.isFinite(evaluation.score) ? '' :
        evaluation.score < priority ? t('建议暂缓', 'Lower priority') :
        weaknesses.length ? t('优先核实', 'Check details') : t('优先查看', 'High priority');
      return '<article class="candidate-card" tabindex="-1" id="candidate-' + esc(item.id) + '"><div class="candidate-visual"><span>' + esc(project.name || repository.fullName) + '</span>' +
        (safe(image) ? '<img src="' + esc(safe(image)) + '" alt="' + esc(project.name) + t(' 官方展示', ' official preview') + '" loading="lazy">' : '') +
        '</div><div class="candidate-content"><div class="candidate-title"><h3>' + esc(project.name || repository.fullName) +
        '</h3><span class="candidate-score">' + (advice ? advice + ' · ' : '') + esc(evaluation.score == null ? t('待核对', 'Review pending') : evaluation.score + t(' 分', ' pts')) + '</span></div>' +
        '<div class="candidate-stars">' + starCount(repository.stars) +
        (item.trending ? ' · ' + esc(date(item.trending.checkedAt)) + t(' 飙升日榜 +', ' Trending +') + starCount(item.trending.gain) : '') + (image ? '' : t(' · 暂无封面', ' · No cover')) + '</div>' +
        '<p>' + esc(project.subtitle || repository.description || t('官方简介尚未提供，请先查看仓库说明。', 'No official summary yet. Check the repository for details.')) + '</p>' +
        (reasons.length ? '<details class="score-breakdown"><summary>' + t('评分依据', 'Score breakdown') + '</summary><ul class="candidate-reasons">' +
          reasons.map(reason => '<li>' + esc(reason) + '</li>').join('') + '</ul></details>' : '') +
        (weaknesses.length ? '<p class="candidate-weakness">' + t('待判断：', 'Review needed · ') + esc(weaknesses.slice(0, 2).join(t('；', ' · '))) + '</p>' : '') +
        '<div class="candidate-actions"><a href="' + esc(safe(project.repo || repository.url)) +
        '" target="_blank" rel="noopener noreferrer">' + t('查看 GitHub', 'View on GitHub') + '</a><button class="button button-primary" type="button" data-publish="' +
        esc(item.id) + '" ' + (pending ? 'disabled' : '') + '>' + (pending ? t('保存中…', 'Saving…') : t('收录到网站', 'Publish')) +
        '</button>' + (candidateFilter === 'dismissed' ? '' : '<button class="button" type="button" data-dismiss="' + esc(item.id) +
        '" ' + (pending ? 'disabled' : '') + '>' + t('暂不收录', 'Dismiss') + '</button>') + '</div></div></article>';
    }).join('');
    node.querySelectorAll('img').forEach(image => {
      const ready = () => { image.parentElement.classList.add('has-image'); };
      image.addEventListener('load', ready, {once: true});
      image.addEventListener('error', () => { image.hidden = true; image.parentElement.classList.remove('has-image'); }, {once: true});
      if (image.complete && image.naturalWidth) ready();
    });
  }

  function setFilter(value) {
    candidateFilter = value;
    mounted.querySelectorAll('[data-candidate-filter]').forEach(button =>
      button.setAttribute('aria-pressed', String(button.dataset.candidateFilter === value)));
    renderCandidates();
  }

  async function locateCandidate(id) {
    if (!items.some(item => item.id === id)) await candidates();
    if (!active()) return;
    const item = items.find(entry => entry.id === id);
    if (!item) {
      feedback(t('当前候选列表里没有这个项目，请刷新候选并核对收录状态。',
        'This project is no longer in the list. Refresh Candidates and check its publication status.'));
      return;
    }
    setFilter(item.status === 'dismissed' ? 'dismissed' : 'candidate');
    const card = $('#candidate-' + CSS.escape(id));
    if (card) {
      card.focus({preventScroll:true});
      card.scrollIntoView({block:'center'});
    }
  }

  async function candidates() {
    candidateLoading = true;
    renderCandidates();
    try {
      const payload = await api.request('/api/discovery/candidates');
      if (!Array.isArray(payload.items)) throw new Error(t('候选清单的格式不完整，请重新读取。', 'The candidate list is incomplete. Refresh the list and try again.'));
      if (english && window.ATLAS_PROJECT_EN) {
        for (const item of payload.items) {
          if (!item.project) continue;
          item.project.evaluation = item.evaluation || item.project.evaluation;
          window.ATLAS_PROJECT_EN([item.project]);
          item.evaluation = item.project.evaluation;
        }
      }
      items = payload.items;
    } catch (error) { message(error); }
    finally { candidateLoading = false; renderCandidates(); }
  }

  async function poll(force = false) {
    if (polling) {
      if (force) pollAgain = true;
      return;
    }
    polling = true;
    const management = !!active();
    try {
      const previous = lastJob;
      const status = await api.status(management);
      if (!management) {
        if (api.state.ready && status.catalogVersion !== api.state.catalogVersion) await api.refresh(true);
        return;
      }
      if (status.activeJob) lastJob = status.activeJob;
      else if (status.lastJob) lastJob = status.lastJob;
      else if (lastJob && running(lastJob)) {
        const response = await api.request('/api/discovery/jobs/' + encodeURIComponent(lastJob.id));
        lastJob = response.job;
      }
      if (submittedId && submittedId !== lastJob?.id) {
        const response = await api.request('/api/discovery/jobs/' + encodeURIComponent(submittedId));
        showSubmission(response.job);
      } else showSubmission(lastJob);
      renderProgress(status);
      fillSettings(status);
      const completedBetweenPolls = (status.lastRunAt && status.lastRunAt !== observedRunAt) ||
        (previous && lastJob && previous.id !== lastJob.id && !running(lastJob));
      const catalogChanged = status.catalogVersion != null && status.catalogVersion !== api.state.catalogVersion;
      if (completedBetweenPolls || catalogChanged || previous && running(previous) && lastJob && !running(lastJob)) {
        await api.refresh(true);
        renderFeatured(status.featured);
        if (active()) await candidates();
      } else {
        renderFeatured(status.featured);
      }
      observedRunAt = status.lastRunAt;
      const indicator = document.querySelector('#update-indicator');
      if (indicator) indicator.textContent = running(lastJob) ? t('更新中', 'Updating') : '';
    } catch (error) {
      api.state.error = error;
      if (management && error.code === 'management_required' && active()) {
        render(mounted, true);
        window.ATLAS_ACCOUNT?.refresh();
        return;
      }
      if (active()) {
        const node = $('#discovery-progress');
        if (node && !api.state.status) node.innerHTML = '<h2>' + t('暂时无法读取更新状态', 'Can’t load the update status') + '</h2><p>' + t('现有项目和输入已保留。', 'Your projects and input are still here.') + '</p>' +
          '<button class="button" type="button" data-status-retry>' + t('重新连接', 'Reconnect') + '</button>';
        if (submittedId) feedback(esc(errorText(error)));
        message(error);
      }
    } finally {
      polling = false;
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (document.visibilityState === 'visible' || running(lastJob)) poll();
        else { timer = setTimeout(poll, 60000); }
      }, active() && (running(lastJob) || submittedId) ? 2500 : 60000);
      if (pollAgain || (!management && active())) { pollAgain = false; poll(); }
    }
  }

  async function run(repositories) {
    const busy = t('已有更新任务正在运行。输入已保留，请等当前任务结束后再采集这个地址。', 'An update is already running. Your input is still here. Submit the repository again when this update finishes.');
    if (runPending || submittedId || running(lastJob)) {
      if (repositories) feedback(busy);
      else message(busy);
      return;
    }
    runPending = true;
    if (repositories) feedback(t('正在提交仓库…', 'Submitting repository…'));
    if (api.state.status) renderProgress(api.state.status);
    try {
      const payload = await api.request('/api/discovery/run', {
        method: 'POST', headers: {'Idempotency-Key': api.key()},
        body: JSON.stringify(repositories ? {repositories} : {})
      });
      if (!payload.job || !payload.job.id) throw new Error(t('更新请求没有返回任务编号，请先查看更新状态。', 'No job ID was returned. Check the update status before trying again.'));
      lastJob = payload.job;
      if (repositories) {
        const key = name => name.toLowerCase().replace(/\.git$/, '');
        if (lastJob.repositories?.length === 1 && key(lastJob.repositories[0]) === key(repositories[0])) {
          submittedId = lastJob.id;
          feedback(t('已提交，正在提取资料和评分。', 'Submitted. Collecting details and scoring…'));
        } else feedback(busy);
      }
      await poll(true);
    } catch (error) {
      if (repositories) feedback(esc(errorText(error)));
      else message(error);
    }
    finally {
      runPending = false;
      if (api.state.status) renderProgress(api.state.status);
    }
  }

  async function mutate(id, action) {
    if (mutations.has(id)) return;
    mutations.add(id);
    renderCandidates();
    try {
      await api.request('/api/discovery/candidates/' + encodeURIComponent(id) + '/' + action,
        {method: 'POST', headers: {'Idempotency-Key': api.key()}, body: '{}'});
      if (action === 'publish') {
        await api.refresh(true);
        await poll(true);
        if ($('#review-panel')?.open) $('#review-panel').dispatchEvent(new Event('review-refresh'));
      }
      await candidates();
      if ($('#repository-feedback')?.querySelector('[data-locate]')?.dataset.locate === id) {
        feedback(action === 'publish' ? t('这个项目已收录。','Published.') : t('已移至「暂不收录」。','Moved to Dismissed.'));
      }
      message(action === 'publish' ? t('项目已收录。可在「首页大屏」查看推荐顺序或固定位置。', 'Published. Check the homepage lineup or pin the project to a slot.') : t('已标记为暂不收录，之后可以重新收录。', 'Project dismissed. You can still publish it later.'), true);
    } catch (error) { message(error); }
    finally { mutations.delete(id); renderCandidates(); }
  }

  function render(node, denied = false) {
    picker?.close();
    const personal = window.ATLAS_ACCOUNT;
    // Remove stale management UI on logout or account switch. The API rechecks access.
    const restricted = location.protocol === 'https:' || personal?.githubEnabled;
    if (denied || restricted && (location.pathname !== '/manage' || !personal?.ready || personal.offline ||
        !personal.user || !personal.showManagement)) {
      mounted = null;
      api.state.status = lastJob = submittedId = null;
      items = [];
      featured = pinDraft = null;
      pinsConflict = false;
      const checking = location.pathname === '/manage' && personal && !personal.ready;
      node.innerHTML = '<section class="discovery-empty"><h2>' + (checking ? t('正在确认账号…', 'Checking account…') :
        t('当前账号没有访问权限', 'Admin access required')) + '</h2>' +
        '<a class="button button-primary" href="#discover">' + t('返回发现', 'Back to Discover') + '</a></section>';
      return;
    }
    mounted = node;
    mountedSettings = false;
    node.innerHTML = '<div data-updates-root class="updates-page"><div class="discovery-title"><div><h1>' + t('管理后台', 'Admin panel') + '</h1>' +
      '<p>' + (restricted ? t('查看网站流量，管理项目收录与自动更新。', 'Review website traffic, submissions and automatic updates.') :
        t('本机试用，采集与收录仅保存在当前副本。','Local preview. Collection and publication only affect this copy.')) + '</p></div>' +
      '<div class="update-shortcuts"><button class="button" type="button" data-jump="discovery-progress">' + t('采集结果', 'Update results') +
      '</button><button class="button" type="button" data-jump="candidate-section">' + t('候选项目', 'Candidates') +
      '</button><button class="button" type="button" id="jump-featured" data-jump="featured-panel" disabled>' + t('首页大屏', 'Homepage features') +
      '</button><button class="button" type="button" data-jump="review-panel">' + t('30 天复查','30-day review') + '</button></div></div>' +
      '<section id="site-traffic" class="update-panel" aria-labelledby="traffic-title"></section>' +
      '<div id="updates-message" class="updates-message" hidden></div>' +
      '<section id="discovery-progress" class="update-panel" tabindex="-1" aria-label="' + t('自动采集状态', 'Discovery status') + '" aria-live="polite"><h2>' + t('正在读取更新状态', 'Loading update status') + '</h2></section>' +
      '<div class="update-form-grid"><section class="update-panel"><h2>' + t('提交一个项目', 'Submit a project') + '</h2><p>' + t('粘贴 GitHub 仓库地址，新项目采集评分后会出现在下方候选列表。', 'Paste a GitHub repository URL. New projects appear in Candidates with a score.') + '</p>' +
      '<form id="repository-form" novalidate><label for="repository-url">' + t('GitHub 仓库地址（必填）', 'GitHub repository URL (required)') + '</label><input id="repository-url" name="repositories" type="text" ' +
      'placeholder="https://github.com/owner/repo" autocomplete="off" maxlength="250" required aria-describedby="repository-feedback"><button id="repository-submit" class="button button-primary" type="submit">' + t('采集这个项目', 'Collect project') + '</button><div id="repository-feedback" role="status"></div></form></section>' +
      '<section class="update-panel"><h2>' + t('自动更新设置', 'Automatic updates') + '</h2><form id="discovery-settings" novalidate><label for="discovery-cadence">' + t('更新频率', 'Update frequency') + '</label>' +
      '<select id="discovery-cadence" name="cadence"><option value="weekly">' + t('每周四 09:00（北京时间）', 'Thursdays at 09:00 (UTC+8)') + '</option><option value="monthly">' + t('每 30 天', 'Every 30 days') + '</option><option value="manual">' + t('仅手动', 'Manual only') + '</option></select>' +
      '<div class="settings-number-row"><label for="discovery-threshold">' + t('优先查看分数', 'Priority score') + '<input id="discovery-threshold" name="threshold" type="number" min="0" max="100" value="70" required></label>' +
      '<label for="discovery-max">' + t('每批最多项目数', 'Projects per batch') + '<input id="discovery-max" name="maxRepos" type="number" min="1" max="16" value="16" required></label></div>' +
      '<button class="button" type="submit">' + t('保存设置', 'Save settings') + '</button></form></section></div>' +
      featuredPanel() + reviewPanel() +
      '<section id="candidate-section" tabindex="-1" class="candidate-section"><div class="section-heading"><div><h2>' + t('候选项目 ', 'Candidates ') + '<span id="candidate-count">0</span></h2><p>' + t('无图且未超过 200 Star 的项目排在后面。点「收录到网站」才会公开。', 'Projects without covers rank lower unless they exceed 200 stars. Only projects you publish appear on the site.') + '</p></div>' +
      '<button type="button" class="button" data-candidates-refresh>' + t('刷新候选', 'Refresh candidates') + '</button></div><div class="category-tabs" role="toolbar" aria-label="' + t('候选状态', 'Candidate status') + '">' +
      '<button type="button" data-candidate-filter="candidate" aria-pressed="' + (candidateFilter === 'candidate') + '">' + t('待判断', 'Needs review') + '</button>' +
      '<button type="button" data-candidate-filter="rising" aria-pressed="' + (candidateFilter === 'rising') + '">' + t('飙升项目', 'Rising') + '</button>' +
      '<button type="button" data-candidate-filter="dismissed" aria-pressed="' + (candidateFilter === 'dismissed') + '">' + t('暂不收录', 'Dismissed') + '</button></div><div id="candidate-list"></div></section></div>';
    mountReviews(node.querySelector('#review-panel'));
    window.ATLAS_TRAFFIC?.mount(node.querySelector('#site-traffic'));
    if (api.state.status) { renderProgress(api.state.status); fillSettings(api.state.status); renderFeatured(api.state.status.featured); }
    renderCandidates();
    poll();
    candidates();
  }

  document.addEventListener('click', event => {
    if (!active()) return;
    const locate = event.target.closest('[data-locate]');
    if (locate) { locateCandidate(locate.dataset.locate); return; }
    const pick = event.target.closest('[data-pick]');
    if (pick) { chooseFeature(Number(pick.dataset.pick)); return; }
    const jump = event.target.closest('[data-jump]');
    if (jump) {
      const section = $('#' + jump.dataset.jump);
      if (section.id === 'review-panel') section.open = true;
      section.focus({preventScroll: true});
      section.scrollIntoView({block: 'start'});
      return;
    }
    if (event.target.closest('[data-run]')) run();
    if (event.target.closest('[data-status-retry]')) { api.refresh().catch(message); poll(); }
    if (event.target.closest('[data-candidates-refresh]')) candidates();
    if (event.target.closest('#featured-auto')) editPins(Array(5).fill(null));
    if (event.target.closest('#featured-undo')) editPins(featured.pins);
    const publish = event.target.closest('[data-publish]');
    if (publish) mutate(publish.dataset.publish, 'publish');
    const dismiss = event.target.closest('[data-dismiss]');
    if (dismiss) mutate(dismiss.dataset.dismiss, 'dismiss');
    const filter = event.target.closest('[data-candidate-filter]');
    if (filter) setFilter(filter.dataset.candidateFilter);
  });

  document.addEventListener('change', event => {
    if (!active() || !event.target.matches('[data-slot]')) return;
    const pins = [...(pinDraft || featured.pins)];
    pins[Number(event.target.dataset.slot)] = event.target.value || null;
    editPins(pins);
  });

  document.addEventListener('focusout', event => {
    if (active() && event.target.matches('[data-slot]') && event.target.dataset.version !== String(api.state.catalogVersion)) {
      renderFeatured();
    }
  });

  document.addEventListener('input', event => {
    if (active() && event.target.id === 'repository-url' && !submittedId && !runPending) feedback('');
  });

  document.addEventListener('submit', async event => {
    if (!active()) return;
    if (event.target.id === 'featured-form') {
      event.preventDefault();
      await savePins();
      return;
    }
    if (event.target.id === 'repository-form') {
      event.preventDefault();
      const input = $('#repository-url'), value = input.value.trim();
      const valid = /^(?:https:\/\/github\.com\/)?[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9_.-]+\/?$/.test(value) &&
        !/\/\.{1,2}\/?$/.test(value);
      if (!valid) {
        input.setAttribute('aria-invalid', 'true'); input.focus();
        feedback(t('GitHub 仓库地址不完整。请输入 owner/repo，或完整的 https://github.com/owner/repo 地址。已保留输入。', 'Enter a GitHub repository as owner/repo or https://github.com/owner/repo. Your input is still here.'));
        return;
      }
      input.removeAttribute('aria-invalid');
      await run([value.replace(/^https:\/\/github\.com\//, '').replace(/\/$/, '')]);
    }
    if (event.target.id === 'discovery-settings') {
      event.preventDefault();
      const form = event.target, button = form.querySelector('button[type="submit"]');
      if (button.disabled) return;
      const payload = {};
      for (const [name, label, min, max] of [['threshold', t('优先查看分数', 'Priority score'), 0, 100], ['maxRepos', t('每批最多项目数', 'Projects per batch'), 1, 16]]) {
        const input = form.elements[name], value = Number(input.value);
        if (!input.value.trim() || !Number.isInteger(value) || value < min || value > max) {
          input.setAttribute('aria-invalid', 'true'); input.focus();
          message(t(label + '必须是 ' + min + ' 到 ' + max + ' 之间的整数。已保留输入。',
            'Enter a whole number from ' + min + ' to ' + max + ' for ' + label.toLowerCase() + '. Your input is still here.'));
          return;
        }
        input.removeAttribute('aria-invalid');
        payload[name] = value;
      }
      payload.cadence = form.elements.cadence.value;
      button.disabled = true;
      try {
        const status = await api.request('/api/discovery/settings', {method: 'POST', body: JSON.stringify(payload)});
        api.state.status = status;
        mountedSettings = false; fillSettings(status); renderProgress(status); renderCandidates();
        message(t('更新频率和收录门槛已保存。', 'Update frequency and publishing settings saved.'), true);
      } catch (error) { message(error); }
      finally { button.disabled = false; }
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (started && document.visibilityState === 'visible') poll();
  });
  window.ATLAS_UPDATES = {render, start() { if (!started) { started = true; poll(); } }};
})();
