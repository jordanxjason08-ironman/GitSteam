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
    management_required: 'Sign in to the admin panel to manage projects.',
    management_origin: 'GitSteam could not verify this request. Refresh the admin page and try again.',
    external_origin: 'This request came from another site. Try again from the local preview page.',
    external_host: 'Open the local preview at 127.0.0.1 or localhost and try again.',
    invalid_settings: 'The settings format is invalid. Check the form and submit it again.',
    unknown_setting: 'Unsupported setting. Use only the fields on this page.',
    invalid_cadence: 'Choose Weekly, Every 30 days or Manual only as the update frequency.',
    invalid_threshold: 'Enter a whole number from 0 to 100 for the minimum score. Your settings haven’t been saved.',
    invalid_max_repos: 'Enter a whole number from 1 to 12 for projects per batch. Your settings haven’t been saved.',
    invalid_auto_publish: 'Choose whether to publish automatically and submit your settings again.',
    invalid_queries: 'Enter 1 to 5 GitHub queries with 3 to 250 characters each.',
    invalid_repository: 'Enter owner/repo or https://github.com/owner/repo without a branch or file path.',
    invalid_repositories: 'Check the number of repositories against your batch limit, or leave it blank for automatic discovery.',
    invalid_run_payload: 'Submit a list of repositories or run discovery without one.',
    invalid_idempotency_key: 'The request ID is invalid. Check the current update, then submit a new request.',
    idempotency_conflict: 'That request ID was used for a different batch. Start a new request.',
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
    const added = job.publishedProjects?.[0], updated = job.updatedProjects?.[0];
    if (added || updated) {
      const p = added || updated;
      feedback('<strong>' + (added ? t('已自动收录', 'Published automatically') : t('已更新现有项目', 'Existing project updated')) +
        '</strong> ' + projectAnchor(p) + ' · ' + starCount(p.stars) +
        (Number.isFinite(p.score) ? ' · ' + p.score + t(' 分', ' pts') : ''));
    } else if (job.errors?.length) {
      feedback(esc(jobError(job.errors[0])));
    } else if (job.counts?.candidates) {
      feedback(t('已采集，请在下方「候选项目」中查看评分和收录选项。', 'Collected. See Candidates below for the score and publishing options.'));
    } else {
      feedback(t('采集已结束，请查看上方更新结果。', 'Collection finished. See the update results above.'));
    }
  }

  function renderProgress(status) {
    const node = $('#discovery-progress');
    if (!node) return;
    const job = status.activeJob || status.lastJob || lastJob;
    const settings = status.settings || {};
    const counts = job && job.counts || {};
    const cadence = settings.cadence === 'monthly' ? t('每 30 天', 'Every 30 days') : settings.cadence === 'manual' ? t('仅手动', 'Manual only') : t('每周', 'Weekly');
    const next = settings.cadence === 'manual' ? t('由你点击开始', 'Start manually') : status.nextRunAt ? date(status.nextRunAt) + t('（北京时间）', ' (Beijing time)') : t('首次更新后安排', 'Scheduled after the first update');
    const model = status.modelConfigured ? t('规则评分 + 模型辅助', 'Rules with AI assistance') : t('规则评分', 'Rules');
    const errors = job && Array.isArray(job.errors) ? job.errors : [];
    const threshold = esc(settings.threshold == null ? 70 : settings.threshold);
    const earlier = (status.recentPublications || []).filter(batch => batch.id !== job?.id && batch.publishedProjects?.length);
    const html = '<div class="update-schedule"><div><span class="update-label">' + t('自动发现', 'Discovery schedule') + '</span><strong>' + cadence +
      '</strong><span>' + t('下次：', 'Next run · ') + esc(next) + '</span></div><div><span class="update-label">' + t('筛选方式', 'Scoring') + '</span><strong>' + model +
      '</strong><span>' + t('达到 ' + threshold + ' 分且资料符合条件后自动收录',
        'Automatically publish eligible projects that score ' + threshold + ' or higher.') + '</span></div></div>' +
      '<div class="job-summary"><div><h2>' + esc(job ? stateNames[job.state] || job.state : t('准备好发现新项目', 'Ready to find new projects')) + '</h2><p>' +
      esc(job ? (phaseNames[job.phase] || t('正在读取项目资料', 'Loading project details')) + (job.currentRepository ? ' · ' + job.currentRepository : '') : t('上次更新：', 'Last update · ') + date(status.lastRunAt)) +
      (job?.finishedAt ? ' · ' + date(job.finishedAt) + t('（北京时间）', ' · Beijing time') : '') + '</p></div>' +
      '<button class="button button-primary" type="button" data-run ' + (runPending || running(job) ? 'disabled' : '') + '>' +
      (runPending || running(job) ? t('正在更新…', 'Updating…') : t('立即更新', 'Update now')) + '</button></div>' +
      (job ? '<div class="update-counts"><span>' + t('已处理 ', 'Processed ') + '<strong>' + esc(counts.processed || job.done || 0) +
      '</strong> / ' + esc(job.total || counts.discovered || 0) + '</span><span>' + t('自动收录 ', 'Published ') + '<strong>' + esc(counts.published || 0) +
      '</strong></span>' + (counts.updated ? '<span>' + t('已更新 ', 'Refreshed ') + '<strong>' + esc(counts.updated) + '</strong></span>' : '') +
      '<span>' + t('留作候选 ', 'Candidates ') + '<strong>' + esc(counts.candidates || 0) + '</strong></span>' +
      (counts.failed ? '<span>' + t('待重试 ', 'To retry ') + '<strong>' + esc(counts.failed) + '</strong></span>' : '') + '</div>' : '') +
      (running(job) ? '<progress aria-label="' + t('项目采集进度', 'Project collection progress') + '" max="' + Math.max(1, job.total || 1) + '" value="' + (job.done || 0) + '"></progress>' : '') +
      projectList(t('本次自动收录', 'Published automatically'), job?.publishedProjects) +
      projectList(t('已更新现有项目', 'Existing projects refreshed'), job?.updatedProjects) +
      (earlier.length ? '<details id="publication-history"><summary>' + t('此前自动收录', 'Previous automatic publications') + '</summary>' +
        earlier.map(batch => projectList(date(batch.finishedAt) + t('（北京时间）', ' · Beijing time'), batch.publishedProjects)).join('') + '</details>' : '') +
      (errors.length ? '<details class="update-errors"><summary>' +
      t('查看 ' + errors.length + ' 条未完成说明', 'View issues (' + errors.length + ')') + '</summary><ul>' +
      errors.map(error => '<li>' + esc(jobError(error)) + '</li>').join('') +
      '</ul></details>' : '') + '<p class="update-footnote">' + t('服务运行时按计划采集；关闭服务后，下次启动会检查错过的更新。', 'Scheduled updates run while the service is online. When it restarts, it checks for missed updates.') + '</p>';
    if (html !== progressMarkup || !node.querySelector('.job-summary')) {
      const expanded = $('#publication-history')?.open;
      node.innerHTML = progressMarkup = html;
      if (expanded && $('#publication-history')) $('#publication-history').open = true;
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

  function featuredPanel() {
    return '<section id="featured-panel" class="update-panel" aria-labelledby="featured-title" tabindex="-1" hidden>' +
      '<div class="featured-heading"><h2 id="featured-title">' + t('首页大屏', 'Homepage features') + '</h2>' +
      '<a target="_blank" rel="noopener" href="/' + t('zh', 'en') + '/">' + t('查看首页', 'View homepage') + '</a></div>' +
      '<p>' + t('每次更新后，按 GitHub Star 从高到低推荐本批项目。选择项目可固定位置，改回「自动推荐」即可取消固定。',
        'Each update ranks the batch by GitHub stars. Pick a project to pin it in place, or choose Automatic to unpin it.') + '</p>' +
      '<form id="featured-form"><div class="featured-slots">' + Array.from({length: 5}, (_, i) =>
        '<div class="featured-slot"><label for="featured-' + i + '">' + t('第 ' + (i + 1) + ' 位', 'Slot ' + (i + 1)) +
        ' · <span data-pin-mode></span></label><div class="featured-preview"></div>' +
        '<select id="featured-' + i + '" data-slot="' + i + '"></select></div>').join('') +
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
    panel.hidden = false;
    $('#jump-featured').disabled = false;
    const projects = new Map(window.ATLAS_PROJECTS.map(p => [p.id, p]));
    const repositories = window.ATLAS_REPOSITORY_SNAPSHOT.repositories;
    const pins = pinDraft || featured.pins;
    const automatic = featured.automaticIds.filter(id => !pins.includes(id));
    const ids = pinDraft ? pins.map(id => id || automatic.shift()) : featured.ids;
    const options = '<option value="">' + t('自动推荐', 'Automatic') + '</option><optgroup label="' + t('固定项目', 'Pin a project') + '">' +
      [...projects.values()].sort((a, b) => a.name.localeCompare(b.name)).map(p =>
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
      select.disabled = savingPins;
      if (select.value !== (pins[index] || '')) select.value = pins[index] || '';
      const key = JSON.stringify([api.state.catalogVersion, ids[index]]);
      if (preview.dataset.key === key) return;
      preview.dataset.key = key;
      if (!p) {
        preview.textContent = ids[index] ? t('正在读取项目…', 'Loading project…') : t('等待收录', 'No project yet');
        return;
      }
      const url = safe(window.ATLAS_DISCOVERY?.featuredPoster?.(p));
      preview.innerHTML = '<span class="featured-poster" aria-hidden="true"><span>' + esc(p.name) + '</span>' +
        (url ? '<img src="' + esc(url) + '" alt="" loading="lazy" decoding="async">' : '') + '</span>' +
        projectAnchor(p) + '<span class="featured-stars">' + starCount(repositories[p.id]?.stars) + '</span>';
      const image = preview.querySelector('img');
      if (image) {
        const ready = () => { image.dataset.ready = 'true'; };
        image.addEventListener('load', ready, {once: true});
        if (image.complete && image.naturalWidth) ready();
      }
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

  function renderCandidates() {
    const node = $('#candidate-list');
    if (!node) return;
    const visible = items.filter(item => candidateFilter === 'dismissed' ?
      ['dismissed', 'rejected'].includes(item.status) : !['dismissed', 'rejected', 'published'].includes(item.status));
    const count = $('#candidate-count');
    if (count) count.textContent = String(visible.length);
    if (!visible.length) {
      node.innerHTML = '<div class="candidate-empty"><h3>' + (candidateLoading ? t('正在读取候选项目', 'Loading candidates') :
        candidateFilter === 'dismissed' ? t('还没有暂不收录的项目', 'No dismissed projects') : t('当前没有待判断项目', 'No projects to review')) + '</h3><p>' +
        (candidateLoading ? t('已收录的项目仍可正常浏览。', 'You can still browse published projects.') : t('采集后，资料不足或分数未达门槛的项目会留在这里，并附上原因。', 'Projects that need more information or fall below the score threshold appear here with an explanation.')) + '</p></div>';
      return;
    }
    node.innerHTML = visible.map(item => {
      const project = item.project || {}, evaluation = item.evaluation || project.evaluation || {};
      const repository = item.repository || {};
      const media = (project.media || []).find(value => ['image', 'gif'].includes(value.kind)) || (project.media || []).find(value => value.poster);
      const image = media && (['image', 'gif'].includes(media.kind) ? media.url : media.poster);
      const pending = mutations.has(item.id);
      const weaknesses = Array.isArray(evaluation.weaknesses) ? evaluation.weaknesses : [];
      const reasons = Array.isArray(evaluation.reasons) ? evaluation.reasons : [];
      return '<article class="candidate-card"><div class="candidate-visual"><span>' + esc(project.name || repository.fullName) + '</span>' +
        (safe(image) ? '<img src="' + esc(safe(image)) + '" alt="' + esc(project.name) + t(' 官方展示', ' official preview') + '" loading="lazy">' : '') +
        '</div><div class="candidate-content"><div class="candidate-title"><h3>' + esc(project.name || repository.fullName) +
        '</h3><span class="candidate-score">' + esc(evaluation.score == null ? t('待核对', 'Review pending') : evaluation.score + t(' 分', ' pts')) + '</span></div>' +
        '<p>' + esc(project.subtitle || repository.description || t('官方简介尚未提供，请先查看仓库说明。', 'No official summary yet. Check the repository for details.')) + '</p>' +
        '<ul class="candidate-reasons">' + reasons.map(reason => '<li>' + esc(reason) + '</li>').join('') + '</ul>' +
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
      const completedBetweenPolls = status.lastRunAt && status.lastRunAt !== observedRunAt;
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
      }
      await candidates();
      message(action === 'publish' ? t('项目已收录。可在「首页大屏」查看推荐顺序或固定位置。', 'Published. Check the homepage lineup or pin the project to a slot.') : t('已标记为暂不收录，之后可以重新收录。', 'Project dismissed. You can still publish it later.'), true);
    } catch (error) { message(error); }
    finally { mutations.delete(id); renderCandidates(); }
  }

  async function loadFeedback(panel, before) {
    const list = panel.querySelector('ol'), note = panel.querySelector('[role="status"]');
    const more = panel.querySelector('[data-older]'), refresh = panel.querySelector('[data-reload]');
    refresh.disabled = more.disabled = true;
    note.textContent = t('正在读取反馈…', 'Loading feedback…');
    try {
      const page = await api.request('/api/discovery/feedback' + (before ? '?before=' + before : ''), {cache:'no-store'});
      if (!list.isConnected) return;
      if (!before) list.replaceChildren();
      for (const item of page.items) {
        const row = document.createElement('li');
        const author = document.createElement('strong'), when = document.createElement('time');
        const text = document.createElement('p');
        author.textContent = item.author || t('游客', 'Guest');
        when.dateTime = new Date(item.created * 1000).toISOString();
        when.textContent = new Intl.DateTimeFormat(english ? 'en-GB' : 'zh-CN', {
          timeZone:'Asia/Shanghai', dateStyle:'medium', timeStyle:'short'
        }).format(item.created * 1000);
        text.textContent = item.message;
        row.append(author, when, text);
        list.append(row);
        more.dataset.older = item.id;
      }
      more.hidden = !page.more;
      note.textContent = list.childElementCount ? '' : t('暂时还没有收到反馈。', 'No feedback yet.');
    } catch (error) {
      note.textContent = (error.status === 403 || error.status === 401)
        ? t('请重新登录管理后台查看反馈。','Sign in to the admin panel again to read feedback.')
        : t('未能读取反馈，请检查网络后重试。','Couldn’t load feedback. Check your connection and retry.') +
          (error.requestId ? ' (' + error.requestId + ')' : '');
    } finally { refresh.disabled = more.disabled = false; }
  }

  function toggleFeedback(button) {
    const panel = $('#feedback-inbox');
    panel.hidden = !panel.hidden;
    button.setAttribute('aria-expanded', String(!panel.hidden));
    // Removing the old controls also isolates any late response after a reopen.
    panel.replaceChildren();
    if (panel.hidden) return;
    panel.innerHTML = '<div class="traffic-head"><h2 id="inbox-heading">' + t('用户反馈','Feedback inbox') +
      '</h2><button class="button" type="button" data-reload>' + t('刷新','Refresh') +
      '</button></div><ol></ol><div role="status"></div><button type="button" class="button" data-older hidden>' +
      t('查看更早的反馈','Load older feedback') + '</button>';
    panel.querySelector('[data-reload]').onclick = () => loadFeedback(panel);
    panel.querySelector('[data-older]').onclick = event => loadFeedback(panel, event.currentTarget.dataset.older);
    loadFeedback(panel);
  }

  function render(node) {
    const personal = window.ATLAS_ACCOUNT;
    // /manage is served only after the owner's separate authentication. Don't
    // leave a previously open panel visible when a different member signs in.
    const restricted = location.protocol === 'https:' || personal?.githubEnabled;
    if (restricted && (location.pathname !== '/manage' ||
        (personal && (!personal.ready || personal.offline || (personal.user && !personal.showManagement))))) {
      mounted = null;
      const checking = location.pathname === '/manage' && personal && !personal.ready;
      node.innerHTML = '<section class="discovery-empty"><h2>' + (checking ? t('正在确认账号…', 'Checking account…') :
        t('当前账号没有访问权限', 'Admin access required')) + '</h2>' +
        '<a class="button button-primary" href="#discover">' + t('返回发现', 'Back to Discover') + '</a></section>';
      return;
    }
    mounted = node;
    mountedSettings = false;
    node.innerHTML = '<div data-updates-root class="updates-page"><div class="discovery-title"><div><h1>' + t('管理后台', 'Admin panel') + '</h1>' +
      '<p>' + t('查看网站流量，管理项目收录与自动更新。', 'Review website traffic, submissions and automatic updates.') + '</p></div>' +
      '<div class="update-shortcuts"><button class="button" type="button" id="feedback-toggle" aria-expanded="false" aria-controls="feedback-inbox">' + t('反馈','Feedback') +
      '</button><button class="button" type="button" data-jump="discovery-progress">' + t('收录结果', 'Update results') +
      '</button><button class="button" type="button" id="jump-featured" data-jump="featured-panel" disabled>' + t('首页大屏', 'Homepage features') + '</button></div></div>' +
      '<section id="feedback-inbox" class="update-panel" aria-labelledby="inbox-heading" hidden></section>' +
      '<section id="site-traffic" class="update-panel" aria-labelledby="traffic-title"></section>' +
      '<div id="updates-message" class="updates-message" hidden></div>' +
      '<section id="discovery-progress" class="update-panel" tabindex="-1" aria-label="' + t('自动采集状态', 'Discovery status') + '" aria-live="polite"><h2>' + t('正在读取更新状态', 'Loading update status') + '</h2></section>' +
      '<div class="update-form-grid"><section class="update-panel"><h2>' + t('提交一个项目', 'Submit a project') + '</h2><p>' + t('粘贴 GitHub 仓库地址，程序会提取图片和演示，再判断是否收录。', 'Paste a GitHub repository URL to collect images and demos and check whether the project qualifies for publication.') + '</p>' +
      '<form id="repository-form" novalidate><label for="repository-url">' + t('GitHub 仓库地址（必填）', 'GitHub repository URL (required)') + '</label><input id="repository-url" name="repositories" type="text" ' +
      'placeholder="https://github.com/owner/repo" autocomplete="off" maxlength="250" required aria-describedby="repository-feedback"><button id="repository-submit" class="button button-primary" type="submit">' + t('采集这个项目', 'Collect project') + '</button><div id="repository-feedback" role="status"></div></form></section>' +
      '<section class="update-panel"><h2>' + t('自动更新设置', 'Automatic updates') + '</h2><form id="discovery-settings" novalidate><label for="discovery-cadence">' + t('更新频率', 'Update frequency') + '</label>' +
      '<select id="discovery-cadence" name="cadence"><option value="weekly">' + t('每周', 'Weekly') + '</option><option value="monthly">' + t('每 30 天', 'Every 30 days') + '</option><option value="manual">' + t('仅手动', 'Manual only') + '</option></select>' +
      '<div class="settings-number-row"><label for="discovery-threshold">' + t('自动收录分数', 'Minimum score') + '<input id="discovery-threshold" name="threshold" type="number" min="0" max="100" value="70" required></label>' +
      '<label for="discovery-max">' + t('每批最多项目数', 'Projects per batch') + '<input id="discovery-max" name="maxRepos" type="number" min="1" max="12" value="8" required></label></div>' +
      '<button class="button" type="submit">' + t('保存设置', 'Save settings') + '</button></form></section></div>' +
      featuredPanel() +
      '<section class="candidate-section"><div class="section-heading"><div><h2>' + t('候选项目 ', 'Candidates ') + '<span id="candidate-count">0</span></h2><p>' + t('分数未达门槛或资料需要再判断的项目，会附上原因留在这里。', 'Review projects below the score threshold or missing key information. Each includes a reason.') + '</p></div>' +
      '<button type="button" class="quiet-action" data-candidates-refresh>' + t('刷新候选', 'Refresh candidates') + '</button></div><div class="category-tabs" role="toolbar" aria-label="' + t('候选状态', 'Candidate status') + '">' +
      '<button type="button" data-candidate-filter="candidate" aria-pressed="' + (candidateFilter === 'candidate') + '">' + t('待判断', 'Needs review') + '</button>' +
      '<button type="button" data-candidate-filter="dismissed" aria-pressed="' + (candidateFilter === 'dismissed') + '">' + t('暂不收录', 'Dismissed') + '</button></div><div id="candidate-list"></div></section></div>';
    if (location.search && new URLSearchParams(location.search).get('feedback') === '1') toggleFeedback($('#feedback-toggle'));
    window.ATLAS_TRAFFIC?.mount(node.querySelector('#site-traffic'));
    if (api.state.status) { renderProgress(api.state.status); fillSettings(api.state.status); renderFeatured(api.state.status.featured); }
    renderCandidates();
    poll();
    candidates();
  }

  document.addEventListener('click', event => {
    if (!active()) return;
    const inbox = event.target.closest('#feedback-toggle');
    if (inbox) return toggleFeedback(inbox);
    const jump = event.target.closest('[data-jump]');
    if (jump) {
      const section = $('#' + jump.dataset.jump);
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
    if (filter) {
      candidateFilter = filter.dataset.candidateFilter;
      mounted.querySelectorAll('[data-candidate-filter]').forEach(button =>
        button.setAttribute('aria-pressed', String(button === filter)));
      renderCandidates();
    }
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
      for (const [name, label, min, max] of [['threshold', t('自动收录分数', 'Minimum score'), 0, 100], ['maxRepos', t('每批最多项目数', 'Projects per batch'), 1, 12]]) {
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
        mountedSettings = false; fillSettings(status); renderProgress(status);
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
