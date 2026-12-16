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

  function message(error, success = false) {
    const node = $('#updates-message');
    if (!node) return;
    node.hidden = false;
    node.className = 'updates-message ' + (success ? 'is-success' : 'is-error');
    node.setAttribute('role', success ? 'status' : 'alert');
    if (typeof error === 'string') node.textContent = error;
    else if (english) node.textContent = error.status || error.requestId || (error.code && error.code !== 'SERVICE_UNAVAILABLE') ? serverError(error) : error.message;
    else node.textContent = error.message + (error.action ? ' ' + error.action : '') +
      (error.requestId ? '（问题编号：' + error.requestId + '）' : '');
    if (error.field) {
      const input = mounted.querySelector('[name="' + CSS.escape(error.field) + '"]');
      if (input) { input.setAttribute('aria-invalid', 'true'); input.focus(); }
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
    node.innerHTML = '<div class="update-schedule"><div><span class="update-label">' + t('自动发现', 'Discovery schedule') + '</span><strong>' + cadence +
      '</strong><span>' + t('下次：', 'Next run · ') + esc(next) + '</span></div><div><span class="update-label">' + t('筛选方式', 'Scoring') + '</span><strong>' + model +
      '</strong><span>' + t('达到 ' + threshold + ' 分且资料符合条件后自动收录',
        'Automatically publish eligible projects that score ' + threshold + ' or higher.') + '</span></div></div>' +
      '<div class="job-summary"><div><h2>' + esc(job ? stateNames[job.state] || job.state : t('准备好发现新项目', 'Ready to find new projects')) + '</h2><p>' +
      esc(job ? (phaseNames[job.phase] || t('正在读取项目资料', 'Loading project details')) + (job.currentRepository ? ' · ' + job.currentRepository : '') : t('上次更新：', 'Last update · ') + date(status.lastRunAt)) + '</p></div>' +
      '<button class="button button-primary" type="button" data-run ' + (runPending || running(job) ? 'disabled' : '') + '>' +
      (runPending || running(job) ? t('正在更新…', 'Updating…') : t('立即更新', 'Update now')) + '</button></div>' +
      (job ? '<div class="update-counts"><span>' + t('已处理 ', 'Processed ') + '<strong>' + esc(counts.processed || job.done || 0) +
      '</strong> / ' + esc(job.total || counts.discovered || 0) + '</span><span>' + t('自动收录 ', 'Published ') + '<strong>' + esc(counts.published || 0) +
      '</strong></span><span>' + t('留作候选 ', 'Candidates ') + '<strong>' + esc(counts.candidates || 0) + '</strong></span>' +
      (counts.failed ? '<span>' + t('待重试 ', 'To retry ') + '<strong>' + esc(counts.failed) + '</strong></span>' : '') + '</div>' : '') +
      (running(job) ? '<progress aria-label="' + t('项目采集进度', 'Project collection progress') + '" max="' + Math.max(1, job.total || 1) + '" value="' + (job.done || 0) + '"></progress>' : '') +
      (errors.length ? '<details class="update-errors"><summary>' +
      t('查看 ' + errors.length + ' 条未完成说明', 'View issues (' + errors.length + ')') + '</summary><ul>' +
      errors.map(error => '<li>' + esc(jobError(error)) + '</li>').join('') +
      '</ul></details>' : '') + '<p class="update-footnote">' + t('服务运行时按计划采集；关闭服务后，下次启动会检查错过的更新。', 'Scheduled updates run while the service is online. When it restarts, it checks for missed updates.') + '</p>';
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

  async function poll() {
    if (polling) return;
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
      renderProgress(status);
      fillSettings(status);
      const completedBetweenPolls = status.lastRunAt && status.lastRunAt !== observedRunAt;
      const catalogChanged = status.catalogVersion != null && status.catalogVersion !== api.state.catalogVersion;
      if (completedBetweenPolls || catalogChanged || previous && running(previous) && lastJob && !running(lastJob)) {
        await api.refresh(true);
        if (active()) await candidates();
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
        message(error);
      }
    } finally {
      polling = false;
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (document.visibilityState === 'visible' || running(lastJob)) poll();
        else { timer = setTimeout(poll, 60000); }
      }, active() && running(lastJob) ? 2500 : 60000);
      if (!management && active()) poll();
    }
  }

  async function run(repositories) {
    if (runPending || running(lastJob)) {
      message(t('已有更新任务正在运行。输入已保留，请等当前任务结束后再采集这个地址。', 'An update is already running. Your input is still here. Submit the repository again when this update finishes.'));
      return;
    }
    runPending = true;
    if (api.state.status) renderProgress(api.state.status);
    try {
      const payload = await api.request('/api/discovery/run', {
        method: 'POST', headers: {'Idempotency-Key': api.key()},
        body: JSON.stringify(repositories ? {repositories} : {})
      });
      if (!payload.job || !payload.job.id) throw new Error(t('更新请求没有返回任务编号，请先查看更新状态。', 'No job ID was returned. Check the update status before trying again.'));
      lastJob = payload.job;
      message(repositories ? t('已提交仓库，正在提取资料和评分。输入已保留，便于再次查看。', 'Repository submitted. We’re collecting and scoring the project. The address is still in the form.') : t('已开始发现项目，完成后会自动更新网站。', 'Discovery started. The site will update automatically when it finishes.'), true);
      await poll();
    } catch (error) { message(error); }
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
      if (action === 'publish') await api.refresh();
      await candidates();
      message(action === 'publish' ? t('项目已收录，可以从“最新项目”或搜索打开。', 'Project published. Find it in Latest or use search.') : t('已标记为暂不收录，之后可以重新收录。', 'Project dismissed. You can still publish it later.'), true);
    } catch (error) { message(error); }
    finally { mutations.delete(id); renderCandidates(); }
  }

  function render(node) {
    if (location.protocol === 'https:' && location.pathname !== '/manage') {
      node.innerHTML = '<section class="discovery-empty"><h2>' + t('内容更新需要管理权限', 'Admin access required') + '</h2>' +
        '<p>' + t('个人账号用于保存 Star。采集与审核需要单独登录管理后台。', 'Your personal account saves your stars. Sign in to the admin panel separately to collect and review projects.') + '</p>' +
        '<a class="button button-primary" href="/manage#updates">' + t('进入管理后台', 'Open admin panel') + '</a></section>';
      return;
    }
    mounted = node;
    mountedSettings = false;
    node.innerHTML = '<div data-updates-root class="updates-page"><div class="discovery-title"><div><h1>' + t('管理后台', 'Admin panel') + '</h1>' +
      '<p>' + t('查看网站流量，管理项目收录与自动更新。', 'Review website traffic, submissions and automatic updates.') + '</p></div></div>' +
      '<section id="site-traffic" class="update-panel" aria-labelledby="traffic-title"></section>' +
      '<div id="updates-message" class="updates-message" hidden></div>' +
      '<section id="discovery-progress" class="update-panel" aria-label="' + t('自动采集状态', 'Discovery status') + '" aria-live="polite"><h2>' + t('正在读取更新状态', 'Loading update status') + '</h2></section>' +
      '<div class="update-form-grid"><section class="update-panel"><h2>' + t('提交一个项目', 'Submit a project') + '</h2><p>' + t('粘贴 GitHub 仓库地址，程序会提取图片和演示，再判断是否收录。', 'Paste a GitHub repository URL to collect images and demos and check whether the project qualifies for publication.') + '</p>' +
      '<form id="repository-form" novalidate><label for="repository-url">' + t('GitHub 仓库地址（必填）', 'GitHub repository URL (required)') + '</label><input id="repository-url" name="repositories" type="text" ' +
      'placeholder="https://github.com/owner/repo" autocomplete="off" maxlength="250" required><button class="button button-primary" type="submit">' + t('采集这个项目', 'Collect project') + '</button></form></section>' +
      '<section class="update-panel"><h2>' + t('自动更新设置', 'Automatic updates') + '</h2><form id="discovery-settings" novalidate><label for="discovery-cadence">' + t('更新频率', 'Update frequency') + '</label>' +
      '<select id="discovery-cadence" name="cadence"><option value="weekly">' + t('每周', 'Weekly') + '</option><option value="monthly">' + t('每 30 天', 'Every 30 days') + '</option><option value="manual">' + t('仅手动', 'Manual only') + '</option></select>' +
      '<div class="settings-number-row"><label for="discovery-threshold">' + t('自动收录分数', 'Minimum score') + '<input id="discovery-threshold" name="threshold" type="number" min="0" max="100" value="70" required></label>' +
      '<label for="discovery-max">' + t('每批最多项目数', 'Projects per batch') + '<input id="discovery-max" name="maxRepos" type="number" min="1" max="12" value="8" required></label></div>' +
      '<button class="button" type="submit">' + t('保存设置', 'Save settings') + '</button></form></section></div>' +
      '<section class="candidate-section"><div class="section-heading"><div><h2>' + t('候选项目 ', 'Candidates ') + '<span id="candidate-count">0</span></h2><p>' + t('分数未达门槛或资料需要再判断的项目，会附上原因留在这里。', 'Review projects below the score threshold or missing key information. Each includes a reason.') + '</p></div>' +
      '<button type="button" class="quiet-action" data-candidates-refresh>' + t('刷新候选', 'Refresh candidates') + '</button></div><div class="category-tabs" role="toolbar" aria-label="' + t('候选状态', 'Candidate status') + '">' +
      '<button type="button" data-candidate-filter="candidate" aria-pressed="' + (candidateFilter === 'candidate') + '">' + t('待判断', 'Needs review') + '</button>' +
      '<button type="button" data-candidate-filter="dismissed" aria-pressed="' + (candidateFilter === 'dismissed') + '">' + t('暂不收录', 'Dismissed') + '</button></div><div id="candidate-list"></div></section></div>';
    window.ATLAS_TRAFFIC?.mount(node.querySelector('#site-traffic'));
    if (api.state.status) { renderProgress(api.state.status); fillSettings(api.state.status); }
    renderCandidates();
    poll();
    candidates();
  }

  document.addEventListener('click', event => {
    if (!active()) return;
    if (event.target.closest('[data-run]')) run();
    if (event.target.closest('[data-status-retry]')) { api.refresh().catch(message); poll(); }
    if (event.target.closest('[data-candidates-refresh]')) candidates();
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

  document.addEventListener('submit', async event => {
    if (!active()) return;
    if (event.target.id === 'repository-form') {
      event.preventDefault();
      const input = $('#repository-url'), value = input.value.trim();
      const valid = /^(?:https:\/\/github\.com\/)?[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9_.-]+\/?$/.test(value) &&
        !/\/\.{1,2}\/?$/.test(value);
      if (!valid) {
        input.setAttribute('aria-invalid', 'true'); input.focus();
        message(t('GitHub 仓库地址不完整。请输入 owner/repo，或完整的 https://github.com/owner/repo 地址。已保留输入。', 'Enter a GitHub repository as owner/repo or https://github.com/owner/repo. Your input is still here.'));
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
  window.ATLAS_UPDATES = {render, start() { if (!started) { started = true; poll(); } }};
})();
