(() => {
  'use strict';
  const t = window.ATLAS_I18N?.t || (zh => zh);
  const languageCode = window.ATLAS_I18N?.lang || 'zh';
  const english = languageCode !== 'zh';
  const translate = text => window.ATLAS_I18N?.translate?.(text) ?? text;
  const $ = id => document.getElementById(id);
  const dialog = $('account-dialog'), form = $('account-form'), entry = $('account-entry');
  const registerEntry = $('register-entry');
  const guestButton = $('account-guest'), legacy = $('account-migrate'), contact = $('account-contact');
  let opener = entry, star = null, prompted = false, checking = false;
  const promptKey = 'atlas-login-prompted';
  const supportProject = 'gh-repo-1498647252';
  let checkingInvite = '', afterGrant = '', lastVisitCheck, offer;
  let usage;
  const welcomeKey = 'gitsteam-github-welcome';
  const fallbackKey = 'gitsteam-legacy-contact';
  let legacyOffered = false;
  try { prompted = sessionStorage.getItem(promptKey) === '1'; } catch {}
  const name = $('account-name'), pass = $('account-pass'), next = $('account-new'), confirm = $('account-confirm');
  const error = $('account-error'), submit = $('account-submit'), change = $('account-switch');
  const channel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('atlas-account') : null;
  const invited = new Set();
  const withSync = () => state?.githubEnabled && state.githubSyncAvailable === true && !state.github;
  const syncTerms = t('同步最长 90 天，可随时关闭。GitHub 的 public_repo 权限还允许读写公开仓库代码。',
    'Sync lasts up to 90 days. Turn it off anytime. GitHub’s public_repo permission also allows read and write access to code in public repositories.');
  const syncNotice = t('新点的 Star 会同步到 GitHub 原仓库。', 'New Stars sync to the original repositories on GitHub. ') + syncTerms;
  let state = null, mode = 'login', pending = false, generation = 0, dirty = false;
  const guest = {user:null, favorites:[]};
  const fields = {username:name, contact, password:pass, newPassword:next};
  const signsIn = () => ['login','register','migrate'].includes(mode);
  const message = e => e.status ? [e.message,e.action].filter(Boolean).join('') :
    t('暂时无法确认操作结果。请检查网络，刷新页面核对后再试。', 'We couldn’t confirm the result. Check your connection and refresh the page before trying again.');
  // Bind messages to API codes. Never surface an unexpected account response in English.
  function accountError(detail, action, status) {
    const messages = {
      invalid_credentials: action === 'migrate'
        ? 'Check your original username and password. If you’ve already added a phone or email or linked GitHub, sign in that way instead.'
        : action === 'password' ? 'Check your current password and try again.' : 'Check your phone number or email and your password, then try again.',
      session_expired: 'Your session expired or your account changed. Refresh the page and check your account before trying again.',
      password_length: 'Use a password with 8 to 128 characters.',
      password_control: 'Remove any line breaks, tabs or other control characters from your password.',
      password_username: 'Your password matches your display name. Choose a different password.',
      password_contact: action === 'migrate' ? 'This matches your password. Use a different phone number or email.' :
        'Your password matches your phone number or email. Choose a different password.',
      password_repeated: 'Your password cannot be all spaces or a single repeated character. Use a mix of characters.',
      weak_password: 'This password is too common or follows a sequence. Choose a less predictable password.',
      password_required: 'Enter your current GitSteam password to continue.',
      wrong_password: 'Incorrect GitSteam password. Check it and try again.',
      account_busy: 'Another sign-in request is in progress. Try again in a moment.',
      rate_limited: action === 'register' ? 'Too many sign-up attempts. Try again in an hour.' : 'Too many attempts. Try again in 10 minutes.',
      invalid_name: action === 'migrate' ? 'Enter your original GitSteam username.' : 'Use 3 to 24 characters for your display name. You can use letters, numbers, underscores and hyphens.',
      invalid_contact: 'Enter a valid email address or phone number with country code.',
      unavailable_contact: 'Use another phone number or email, or sign in with your existing account.',
      invalid_password: 'Enter a password of up to 128 characters.',
      unavailable_name: 'This display name is reserved. Choose another name.',
      phone_nickname: 'Don’t use a phone number as your display name. Choose another name.',
      unchanged_password: 'Your new password matches your current one. Choose a different password.',
      unknown_project: 'This project is no longer in the public catalog. Refresh the list and try again.',
      invalid_favorite: 'The request did not specify whether to keep the star. Click the star button again.',
      github_flow_expired: 'The GitHub request expired or your account changed. Return to GitSteam and reconnect from your current account.',
      github_unavailable: 'GitHub could not verify your identity. Return to GitSteam and try again later.',
      github_disabled: 'GitHub sign-in is unavailable. Sign in with your GitSteam account or download without signing in.',
      github_unlink_required_login: 'GitHub is your only sign-in method. Keep it linked. You can turn off Star sync in your account.',
      github_sync_scope: 'GitHub didn’t grant the required public_repo permission. Sync is off. Return to your GitSteam account to try again.',
      github_sync_mismatch: 'Sync is off. Switch to the GitHub account linked to GitSteam and try again.',
      github_sync_unavailable: 'GitHub Star sync isn’t available on this site. Your GitSteam Stars are safe. You can star projects directly on GitHub.',
      github_migrate: 'Return to GitSteam and choose “Used a username?” to add a phone number or email first.',
      github_conflict: 'The GitHub and GitSteam accounts don’t match. No links changed. Sign in with the original account or unlink it first.',
      https_required: 'Account features require a secure connection. Open GitSteam over HTTPS.',
      account_origin: 'GitSteam could not verify where this request came from. Refresh the page and try again.',
      unexpected_fields: 'The form contains unsupported fields. Refresh the page and try again.',
      unknown_account_action: 'This account action is unavailable. Refresh the page and try again.',
      account_unavailable: 'We couldn’t confirm the result. Refresh the page to check your account. If the problem persists, contact the site administrator.'
    };
    const fallback = status === 429 ? 'Too many requests. Try again later.' :
      'We couldn’t confirm the result. Refresh the page to check your account before trying again.';
    const text = Object.hasOwn(messages, detail.code) ? messages[detail.code] : fallback;
    return translate(text) + (detail.requestId ? ' (Reference ' + detail.requestId + ')' : '');
  }

  const displayName = value => value?.github?.only && !value.github.legacy ? '@' + value.github.login : value?.user;

  if (window.location?.pathname === '/api/account/github/callback') {
    finishGithub();
    return;
  }

  async function finishGithub() {
    const query = new URLSearchParams(location.search);
    history.replaceState(null,'',location.pathname);
    const note = $('github-result');
    let back = '#discover', home = '/';
    try {
      const hash = sessionStorage.getItem('atlas-github-return');
      sessionStorage.removeItem('atlas-github-return');
      if (/^#[\w./%-]{1,180}$/.test(hash)) back = hash;
      const lang = sessionStorage.getItem('atlas-github-language');
      sessionStorage.removeItem('atlas-github-language');
      if (window.ATLAS_I18N?.valid?.(lang) || lang === 'en' || lang === 'zh') home = '/?lang=' + lang;
    } catch {}
    document.querySelector('main a').href = home + back;
    if (query.has('error') || !query.get('state') || !query.get('code')) {
      note.textContent = t('GitHub 授权未完成。请返回 GitSteam 查看账号，需要时可重新授权。', 'GitHub authorization didn’t finish. Return to GitSteam to check your account and try again.');
      return;
    }
    try {
      const result = await api('github/finish',{code:query.get('code'),state:query.get('state')});
      const check = await api('session');
      if (!result.github || !check.github || !check.context || result.context !== check.context || result.accountKey !== check.accountKey) {
        note.textContent = t('登录状态未保留。请允许本站使用 Cookie，返回后重新登录。', 'You’re no longer signed in. Allow cookies for GitSteam, then return and sign in again.');
        return;
      }
      try {
        sessionStorage.removeItem(fallbackKey);
        sessionStorage.setItem(welcomeKey, JSON.stringify({account:check.accountKey, until:Date.now()+120000}));
      } catch {}
      channel?.postMessage('refresh');
      location.replace(home + back);
    } catch (e) {
      note.textContent = e.status ? message(e) : t('未能确认 GitHub 授权结果。请返回 GitSteam 核对账号后再试。', 'We couldn’t confirm GitHub authorization. Return to GitSteam and check your account before trying again.');
    }
  }

  async function api(action, data) {
    const controller = new AbortController();
    const recording = action === 'star-event' || action === 'star-intent';
    const timer = setTimeout(() => controller.abort(), recording ? 4000 : action.startsWith('github/') ? 18000 : data ? 12000 : 5000);
    try {
      const headers = {'Accept':'application/json','X-Atlas-Client':'web'};
      if (data) headers['Content-Type'] = 'application/json';
      if (data && state?.context) headers['X-Atlas-Context'] = state.context;
      const response = await fetch('/api/account/' + action, {
        method:data ? 'POST' : 'GET', headers, credentials:'same-origin', cache:'no-store', keepalive:recording,
        redirect:'error', signal:controller.signal, body:data ? JSON.stringify(data) : undefined
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        const detail = payload?.error || {};
        const fallback = response.status === 429 ? '操作过于频繁，请稍后再试。' :
          '账号服务暂不可用，请刷新页面核对结果后再试。';
        const text = english ? accountError(detail, data?.legacy ? 'migrate' : action, response.status) : detail.message || fallback;
        throw Object.assign(new Error(text), {
          status:response.status, code:detail.code, requestId:detail.requestId, action:english ? '' : detail.action, field:detail.field
        });
      }
      if (recording && payload?.recorded === true) return payload;
      if (action === 'feedback/mine' && Array.isArray(payload?.items)) return payload;
      if (action === 'feedback') {
        if (payload?.received !== true) throw new Error();
        return payload;
      }
      if (action === 'github/start') {
        if (!payload?.url?.startsWith('https://github.com/login/oauth/authorize?')) throw new Error();
        return payload;
      }
      if (!Array.isArray(payload?.favorites) || (payload.user !== null &&
          (typeof payload.user !== 'string' || typeof payload.context !== 'string' ||
           typeof payload.accountKey !== 'string' || !payload.accountKey))) throw new Error();
      return payload;
    } finally { clearTimeout(timer); }
  }

  function rememberPrompt(value) {
    if (prompted === value) return;
    prompted = value;
    try { sessionStorage.setItem(promptKey,value ? '1' : '0'); } catch {}
  }
  // A suspended tab can miss the deadline. Recheck it on reads as well as on the timer.
  function currentGithub(github = state?.github) {
    if (!github?.connected || (Number.isFinite(github.syncUntil) && github.syncUntil * 1000 > Date.now())) return github;
    return {...github, connected:false};
  }
  let syncTimer;
  function apply(value) {
    const previous = state;
    clearTimeout(syncTimer);
    if (value.github?.connected) {
      value = {...value, github:currentGithub(value.github)};
      if (value.github.connected) {
        syncTimer = setTimeout(() => {
          if (state !== value) return;
          apply(value);
          if (!state.github.connected) refresh();
        }, Math.min(2147483647, value.github.syncUntil * 1000 - Date.now()));
      }
    }
    state = value;
    if (previous?.context !== value.context) {
      afterGrant = checkingInvite = '';
      lastVisitCheck = offer = usage = null;
    }
    if (!pending && dialog.open && mode === 'support' && !offer?.reminder &&
        (value.favorites.includes(supportProject) || !!currentGithub()?.connected !== offer?.sync)) {
      dialog.close();
    }
    $('management-entry').hidden = !(value.user && value.showManagement === true);
    const admin = !$('management-entry').hidden || (window.location?.pathname === '/manage' &&
      window.location?.protocol !== 'https:' && !value.githubEnabled);
    $('feedback-entry').hidden = !admin;
    $('feedback-rail').hidden = admin;
    if (previous && previous.accountKey !== value.accountKey) {
      if (value.user || $('feedback-compose').hidden) clearFeedback();
      else {
        $('feedback-address').hidden = true;
        $('feedback-email').value = '';
      }
    }
    if (value.user) rememberPrompt(false);
    $('account-label').textContent = displayName(value) || t('登录', 'Sign in');
    registerEntry.hidden = !!value.user;
    entry.toggleAttribute('data-signed', !!value.user);
    entry.setAttribute('aria-label', value.user ? t('我的账号，', 'My account, ') + displayName(value) : t('登录', 'Sign in'));
    if (dialog.open && !pending && mode === 'legacy' && !value.user && !value.githubEnabled) show('migrate');
    if (dialog.open && !pending && ((mode === 'invite' && !withSync()) ||
        (mode === 'welcome' && (!value.github || previous?.github?.connected !== value.github.connected)) ||
        (mode === 'link' && (value.github || previous?.githubSyncAvailable !== value.githubSyncAvailable)))) {
      dialog.close();
    }
    if (dialog.open && (!pending || mode === 'logout') && previous?.context === value.context) {
      showGithub();
      if (!value.user) updateGuestActions();
    }
    if (previous?.context !== value.context && dialog.open && !pending) {
      dialog.close();
      window.ATLAS_DISCOVERY.notify(value.user ? t('登录状态已更新，请确认当前账号。', 'Your session changed. Check which account you’re using.') : t('当前登录已失效，请重新登录。', 'Your session expired. Sign in again.'));
    }
    if (!previous || previous.context !== value.context || previous.accountKey !== value.accountKey || previous.offline !== value.offline ||
        previous.showManagement !== value.showManagement || previous.githubEnabled !== value.githubEnabled || JSON.stringify(previous.github) !== JSON.stringify(value.github) ||
        JSON.stringify(previous.favorites) !== JSON.stringify(value.favorites)) {
      window.dispatchEvent(new Event('atlas:account'));
    }
  }
  function promptLogin(trigger = entry, intent = null) {
    if (pending || dialog.open || document.querySelector('dialog[open]')) return false;
    opener = trigger;
    star = intent;
    show(state?.needsContact ? legacyMode() : 'login');
    return true;
  }
  const legacyMode = () => state?.githubEnabled ? 'legacy' : 'migrate';
  function canPrompt() {
    return !pending && !dialog.open && !document.hidden && window.location?.pathname !== '/manage' && window.location?.hash !== '#feedback' &&
      !document.querySelector('dialog[open], #sidebar:not([hidden]), input:focus, textarea:focus');
  }
  function rememberInvite(key) {
    invited.add(key);
    try { localStorage.setItem('gitsteam-github-invite:' + key,'1'); }
    catch { try { sessionStorage.setItem('gitsteam-github-invite:' + key,'1'); } catch {} }
  }
  function inviteGithub() {
    if (!state?.user || !withSync() || !canPrompt() || invited.has(state.accountKey)) return;
    const key = 'gitsteam-github-invite:' + state.accountKey;
    // Do not replace a dismissed Star question with a different prompt on refresh.
    try { if (sessionStorage.getItem('gitsteam-support-shown') === state.accountKey) return; } catch {}
    try { if (localStorage.getItem(key)) return; } catch {}
    try { if (sessionStorage.getItem(key)) return; } catch {}
    star = null;
    opener = entry;
    show('invite');
    rememberInvite(state.accountKey);
  }
  // The server arbitrates returning visits and simultaneous tabs. Checking never adds a Star.
  function recordReminder(choice, event) {
    if (!choice?.receipt || choice !== offer || choice.context !== state?.context ||
        !dialog.open || mode !== 'support' || document.hidden || !dialog.getClientRects().length ||
        window.navigator?.globalPrivacyControl || window.navigator?.doNotTrack === '1' || choice[event]) return;
    choice[event] = true;
    const send = () => api('star-event', {receipt:choice.receipt, event});
    void send().catch(error => {
      if (!error.status || error.status >= 500) setTimeout(() => {
        if (state?.context === choice.context) void send().catch(() => {});
      }, 1200);
    });
  }
  function afterReminderPaint(choice) {
    if (choice?.receipt && !choice.shown && !choice.clicked) {
      window.requestAnimationFrame(() => window.requestAnimationFrame(() => recordReminder(choice,'shown')));
    }
  }
  function directGithub() {
    return state?.user && state.github?.only && !state.github.legacy && !state.showManagement;
  }
  function showSupport(result, {reminder = false, followup = false} = {}) {
    star = null;
    opener = entry;
    offer = {context:state.context, reminder, followup, receipt:reminder && result.reminderReceipt,
      sync:!!currentGithub()?.connected && !!currentGithub(result.github)?.connected};
    show('support');
    afterReminderPaint(offer);
    try { sessionStorage.setItem('gitsteam-support-shown',state.accountKey); } catch {}
  }
  // A download can leave its picker open, and a repository opens in another tab.
  // Wait until the page is free, including if focus changes during the claim.
  function afterProjectAction() {
    if (!usage || usage.queued || !directGithub() || state.favorites.includes(supportProject)) return;
    usage.queued = true;
    scheduleUsageInvite();
  }
  function scheduleUsageInvite() {
    const job = usage;
    if (!job?.queued || job.busy || job.timer) return;
    job.timer = setTimeout(async () => {
      job.timer = null;
      if (job !== usage || !canPrompt()) return;
      if (!directGithub() || state.favorites.includes(supportProject)) { usage = null; return; }
      if (!job.result) {
        job.busy = true;
        try { job.result = await api('star-usage',{}); }
        catch { job.queued = false; return; }
        finally { job.busy = false; }
      }
      if (job !== usage || !canPrompt()) return;
      usage = null;
      const result = job.result;
      if (result.starInvite === true && result.context === state.context && result.accountKey === state.accountKey &&
          directGithub() && !state.favorites.includes(supportProject) && !result.favorites.includes(supportProject))
        showSupport(result,{followup:true});
    }, 700);
  }
  async function visit({allowLink = false} = {}) {
    if (!state?.user || !canPrompt()) return;
    const {context, accountKey} = state;
    const afterSync = afterGrant === context && !!currentGithub()?.connected;
    if (!afterSync && window.ATLAS_CATALOG?.state?.ready === false) return;
    if (!afterSync && !window.ATLAS_PROJECTS?.some(p=>p.id===supportProject)) {
      if (allowLink) inviteGithub();
      return;
    }
    if (checkingInvite === context || (!afterSync && lastVisitCheck && Date.now()-lastVisitCheck < 60000)) return;
    checkingInvite = context;
    try {
      const request = afterSync ? {afterSync:true} : {};
      if (directGithub()) request.githubReminder = true;
      const result = await api('star-invite',request);
      if (state?.context !== context || result.accountKey !== accountKey || result.context !== context) return;
      lastVisitCheck = result.starInviteDone || result.starInvite ? Infinity : Date.now();
      afterGrant = '';
      const reminder = request.githubReminder && result.githubReminder === true;
      if (request.githubReminder && result.usageInvite === true) usage = {};
      if (result.starInvite === true && canPrompt() && (reminder ||
          (!state.favorites.includes(supportProject) && !result.favorites.includes(supportProject)))) {
        if (request.githubReminder) usage = {};
        showSupport(result,{reminder});
      } else if (allowLink && !afterSync) inviteGithub();
    } catch {
      // A failed invitation check must never block sign-in or submit a Star.
      if (allowLink && !afterSync && state?.context === context) inviteGithub();
    } finally {
      if (checkingInvite === context) checkingInvite = '';
    }
  }
  async function refresh() {
    if (state?.github?.connected && !currentGithub().connected) apply(state);
    if (pending) { dirty = true; return; }
    const ticket = ++generation;
    let value;
    try { value = await api('session'); }
    catch (e) {
      if (ticket === generation && !state) apply(e.status === 404 ? {...guest,local:true} : {...guest,offline:true});
      return;
    }
    if (ticket !== generation) return;
    const expired = !!state?.user && !value.user;
    apply(value);
    if (canPrompt()) {
      let welcome, fallback;
      try {
        fallback = Number(sessionStorage.getItem(fallbackKey)) > Date.now();
        sessionStorage.removeItem(fallbackKey);
        welcome = JSON.parse(sessionStorage.getItem(welcomeKey) || 'null');
        sessionStorage.removeItem(welcomeKey);
      } catch {}
      if (value.user && value.github && welcome?.account === value.accountKey && welcome.until > Date.now()) {
        if (!currentGithub()?.connected) return show('welcome');
        afterGrant = value.context;
        return visit();
      }
      if (fallback && !value.user) {
        legacyOffered = true;
        return show('migrate');
      }
      if (value.needsContact && !legacyOffered && value.githubEnabled) return show('legacy');
    }
    if (value.user) return visit({allowLink:true});
    if ((prompted && !expired) || !canPrompt()) return;
    if (promptLogin() && expired && !value.needsContact) {
      $('account-note').textContent = t('登录已过期，请重新登录后再操作。浏览和下载无需登录。', 'Your session expired. Sign in again to continue, or keep browsing and downloading as a guest.');
    }
  }
  function updateGuestActions() {
    guestButton.hidden = mode !== 'login' && mode !== 'migrate';
    if (!signsIn()) return;
    if (!star) {
      guestButton.textContent = t('先逛逛', 'Keep browsing');
      guestButton.disabled = false;
      return;
    }
    const unknown = !state || state.offline;
    guestButton.textContent = checking || !state ? t('正在检查登录状态…', 'Checking sign-in status…') :
      unknown ? t('重新检查登录状态', 'Check sign-in status again') : t('只存到当前浏览器', 'Save in this browser only');
    guestButton.disabled = checking || !state;
    if (mode === 'login') {
      $('account-note').textContent = !state || checking ? t('正在检查登录状态，Star 尚未更改。', 'Checking your sign-in status. Your stars haven’t changed.') :
        unknown ? t('暂时无法确认登录状态，Star 未更改。请检查网络后重试，或直接登录。', 'We couldn’t check your sign-in status. Your stars haven’t changed. Check your connection and try again, or sign in.')
        : t('把「' + star.label + '」存到账号，换台设备也能找到。',
          'Save “' + star.label + '” to your account so you can find it on any device.', "saveName", star.label);
      submit.textContent = t('登录并 Star', 'Sign in and star');
    } else if (mode === 'migrate') {
      submit.textContent = t('保存、登录并 Star', 'Save, sign in and star');
    } else {
      submit.textContent = t('注册并 Star', 'Sign up and star');
    }
  }
  async function checkStarSession() {
    if (checking) return;
    checking = true;
    updateGuestActions();
    try { await refresh(); }
    finally {
      checking = false;
      if (dialog.open && star && !pending) updateGuestActions();
    }
  }
  const canSwitchLanguage = () => !star && signsIn();
  function busy(value) {
    pending = value;
    if (pending) generation++;
    for (const control of dialog.querySelectorAll('button,input,select')) control.disabled = value;
    entry.disabled = registerEntry.disabled = value;
    form.setAttribute('aria-busy',String(value));
    if (!value && dirty) { dirty = false; refresh(); }
    if (!value) scheduleUsageInvite();
  }
  function clearError() {
    error.hidden = true;
    if (error.parentElement === form) form.after(error);
    for (const field of [name,contact,pass,next,confirm]) field.removeAttribute('aria-invalid');
  }
  function fail(detail, field) {
    // Keep the correction next to its field even when the dialog scrolls.
    field?.closest?.('#account-form > div')?.after(error);
    error.textContent = detail;
    error.hidden = false;
    if (field) {
      field.setAttribute('aria-invalid','true');
      field.focus();
    }
    error.scrollIntoView?.({block:'nearest'});
  }
  function clearSecrets() {
    for (const input of [pass,next,confirm]) { input.value = ''; input.type = 'password'; }
    for (const button of form.querySelectorAll('[data-show]')) button.textContent = t('显示', 'Show');
  }
  function showGithub() {
    const github = currentGithub();
    const options = $('github-options');
    options.hidden = !state?.githubEnabled || !['login','register','logout','invite'].includes(mode);
    const signup = mode === 'register' && !options.hidden;
    dialog.toggleAttribute('data-signup', signup);
    const notice = $('signup-notice');
    notice.hidden = !['register','login','legacy','migrate'].includes(mode);
    const before = signup ? $('account-note') : guestButton;
    if (options.nextElementSibling !== before) dialog.insertBefore?.(options, before);
    $('github-options').toggleAttribute('data-login-sync', !!withSync());
    $('account-github').hidden = !!github && (github.connected || !github.syncAvailable);
    $('github-disconnect').hidden = !github?.connected;
    $('github-label').textContent = signup ? t('使用 GitHub 注册', 'Sign up with GitHub') :
      !state?.user || mode === 'invite' ? t('使用 GitHub 登录', 'Sign in with GitHub') :
      github ? t('开启 GitHub Star 同步', 'Enable GitHub Star sync') : t('关联 GitHub', 'Link GitHub');
    let note;
    if (withSync()) {
      const hint = state.user ? '' : star
        ? t('登录后请再点一次 Star。已有本站账号请先用密码登录。', 'Click Star again after signing in. Already have an account? Use your password first. ')
        : t('已有本站账号？请先用密码登录再关联。', 'Already have a GitSteam account? Sign in with your password before linking. ');
      note = hint + t('使用 GitHub 登录或关联后，新点的 Star 会同步到 GitHub 原仓库。',
        'Sign in with GitHub or link it to sync new Stars to the original repositories on GitHub. ') + syncTerms;
    } else if (!state?.user) {
      note = star ? t('使用 GitHub 登录后，请再点一次 Star。已有本站账号？请先用密码登录再关联。',
        'After signing in with GitHub, click the Star again. Already have a GitSteam account? Sign in with your password first.') :
        t('登录不会开启 Star 同步。已有本站账号？请先用密码登录再关联。',
          'Signing in leaves Star sync off. Already have a GitSteam account? Sign in with your password before linking GitHub.');
    } else if (!github) {
      note = t('关联后可用 GitHub 登录。Star 同步需另行开启。',
        'Link GitHub to sign in with it. Star sync requires separate authorization.');
    } else if (github.connected) {
      const until = new Intl.DateTimeFormat(t('zh-CN','en-US'), {
        dateStyle:'medium', timeStyle:'short'
      }).format(github.syncUntil * 1000);
      note = t('新点的 Star 会同步到 GitHub @' + github.login + '，取消只影响本站。授权至本地时间 ' + until + '。退出或关闭同步仅影响本次登录。你也可以在 GitHub 撤销应用授权。',
        'New Stars sync to GitHub @' + github.login + ' until ' + until + ' (local time). Removing a Star only affects GitSteam. Signing out or turning off sync stops it for this session only. You can also revoke access on GitHub.', "syncUntil", github.login, until);
    } else if (github.syncAvailable) {
      note = t('已关联 @' + github.login + '，Star 同步未开启。每次授权最长 90 天，期间只在点 Star 时同步并按需自动续期。退出或关闭同步即停止。已有 Star 可逐个同步。GitHub 要求授权 public_repo，包含公开仓库代码的读写权限。',
        'Linked to @' + github.login + '. Sync is off. For up to 90 days, GitSteam syncs new Stars and renews access as needed when you star a project. Signing out or turning off sync ends it. You can sync older Stars individually. GitHub requires public_repo, which includes read and write access to code in public repositories.', "syncTerms", github.login);
    } else {
      note = t('已关联 @' + github.login + '。本站暂未配置 GitHub 同步，Star 只保存在本站账号中。',
        'Linked to @' + github.login + '. GitHub sync is unavailable on this site. Your Stars stay on GitSteam.', "syncUnavailable", github.login);
    }
    if ($('github-note').textContent !== note) $('github-note').textContent = note;
    $('github-unlink').hidden = !github || github.only;
  }
  async function beginGithub(body) {
    if (pending) return;
    busy(true);
    clearError();
    try {
      const result = await api('github/start',body);
      try {
        sessionStorage.setItem('atlas-github-return',location.hash);
        sessionStorage.setItem('atlas-github-language',languageCode);
        if (body.legacy) sessionStorage.setItem(fallbackKey, String(Date.now()+600000));
        else sessionStorage.removeItem(fallbackKey);
      } catch {}
      clearSecrets();
      window.location.assign(result.url);
    } catch (e) {
      fail(message(e), fields[e.field]);
      if (e.code === 'session_expired') dirty = true;
    } finally { busy(false); }
  }
  function supportFeedback(sync) {
    if (sync === 'synced') return t('已确认你在 GitHub 上给 GitSteam 点了 Star，感谢支持！','GitSteam is starred on GitHub. Thank you!');
    if (sync === 'expired') return t('GitHub 同步已过期，尚未点 Star。请在账号设置重新开启后再试。','GitHub sync expired. No Star was sent. Enable sync in your account to try again.');
    if (sync === 'blocked') return t('GitHub 拒绝了请求，请前往 GitSteam 的 GitHub 仓库手动点 Star。','GitHub declined the request. Open the GitSteam repository on GitHub to star it manually.');
    if (sync === 'retry') return t('GitHub 授权暂时无法续期，请稍后前往 GitHub 给 GitSteam 点 Star。','Couldn’t renew GitHub access. Please star GitSteam on GitHub later.');
    return t('暂时无法确认点星结果，请前往 GitHub 查看 GitSteam 的 Star 状态。','Couldn’t confirm the Star. Check the GitSteam repository on GitHub.');
  }
  // This is the repository total, independent of the visitor's own saved projects.
  function renderSupportStars() {
    const row = $('support-stars');
    if (!row) return;
    const repo = window.ATLAS_REPOSITORY_SNAPSHOT?.repositories?.[supportProject];
    const visible = mode === 'support' && Number.isSafeInteger(repo?.stars) && repo.stars >= 0 &&
      typeof repo.fullName === 'string' && repo.fullName.toLowerCase() === 'jordanxjason08-ironman/gitsteam' &&
      window.ATLAS_PROJECTS?.some(project => project.id === supportProject);
    row.hidden = !visible;
    dialog.setAttribute('aria-describedby', visible ? 'account-note support-stars' : 'account-note');
    if (!visible) return;
    const number = repo.stars.toLocaleString(window.ATLAS_I18N?.locale?.tag || languageCode);
    if ($('support-count').textContent === number) return;
    const single = repo.stars === 1;
    const [before, after] = t('GitHub 上已有 {0} 个 Star', single ? '{0} star on GitHub' : '{0} stars on GitHub',
      single ? 'supportStar' : 'supportStars', '{0}').split('{0}');
    $('support-before').textContent = before;
    $('support-count').textContent = number;
    $('support-after').textContent = after;
  }

  function show(page) {
    mode = page;
    const invite = mode === 'invite';
    const welcome = mode === 'welcome', support = mode === 'support', old = mode === 'legacy';
    if (old) legacyOffered = true;
    dialog.toggleAttribute('data-invite', invite);
    dialog.toggleAttribute('data-welcome', welcome);
    dialog.toggleAttribute('data-support', support);
    renderSupportStars();
    $('account-close').hidden = support;
    // Start on the question so pressing Enter cannot accidentally submit a Star.
    const title = $('account-title');
    if (support) title.setAttribute('tabindex','-1');
    else title.removeAttribute('tabindex');
    const language = dialog.querySelector?.('[data-language]');
    if (language) language.hidden = !canSwitchLanguage();
    clearError();
    clearSecrets();
    const register = mode === 'register', edit = mode === 'password', profile = mode === 'logout';
    const copy = support ? [
      offer.followup ? t('GitSteam 帮上忙了吗？','Was GitSteam helpful?') :
        t('愿意给 GitSteam 点个 Star 吗？','Would you star GitSteam?'),
      offer.followup ? t('如果你在这里找到了好项目，欢迎在 GitHub 上给我们一个 Star。','If you found a great project here, give us a star on GitHub!') :
        t('您的支持是我们最大的动力','Your support keeps us going.'),
      offer.sync ? t('愿意，在 GitHub 上点 Star','Yes, star on GitHub') : t('去 GitHub 点 Star','Open GitHub to star'),
      t('暂时不用','Not now')
    ] : welcome ? [
      state.github.syncAvailable ? t('开启 GitHub Star 同步','Turn on GitHub Star sync') : t('已用 GitHub 登录','Signed in with GitHub'),
      t('打开「我的 Star」，就能找到你以前在 GitSteam 收藏的项目。','Open My Stars to revisit projects you’ve saved on GitSteam.'),
      state.github.syncAvailable ? t('开启同步','Turn on sync') : t('查看我的 Star','View My Stars'),
      state.github.syncAvailable ? t('暂时不用','Not now') : t('继续浏览','Keep browsing')
    ] : old ? [
      t('关联 GitHub 账号','Link your GitHub account'),
      t('验证原账号，保留昵称和已有 Star。关联后，GitHub 将是你唯一的登录方式，无需填写手机号或邮箱。',
        'Verify your old account to keep your name and Stars. GitHub will be your only sign-in method. No phone or email needed.'),
      withSync() ? t('关联 GitHub 并开启同步','Link GitHub and turn on sync') : t('关联 GitHub 并登录','Link GitHub and sign in'),
      t('改用手机号或邮箱','Use phone or email instead')
    ] : (english ? {
      invite:['Link your GitHub account','Keep your GitSteam account and all your Stars.','','Not now'],
      login:['Sign in','See your stars on any device. You’ll stay signed in for 90 days.','Sign in','New here? Sign up'],
      register:['Sign up','Check your phone number or email before signing up. You’ll use it to sign in. Password recovery isn’t available yet.','Create account','Already have an account? Sign in'],
      migrate:['Welcome back','Add your usual phone number or email for future sign-ins. Double-check it before saving. Your password and stars stay the same.','Save and sign in','Sign in with phone or email'],
      logout:[displayName(state),'Your stars are saved to your GitSteam account. Signing out clears the browsing history in this tab.','Sign out','Change password'],
      link:['Link GitHub','Confirm your GitSteam password, then authorize access on GitHub. Linking won’t enable Star sync. You’ll need to sign in again on other devices.','Continue to GitHub','Back to my account'],
      unlink:['Unlink GitHub','Sign in with your GitSteam password after unlinking. Both sites will keep your stars. You’ll be signed out on other devices.','Unlink GitHub','Back to my account'],
      password:['Change password','You’ll need to sign in again on other devices.','Save new password','Back to my account']
    } : {
      invite:['关联 GitHub 账号','你在 GitSteam 的账号和已有 Star 都会保留。','','暂时不用'],
      login:['登录','登录后可跨设备查看 Star，登录状态保留 90 天。','登录','还没有账号？注册'],
      register:['注册账号','请填本人常用的手机号或邮箱，核对后再注册。以后用它登录，暂不支持找回密码。','注册并登录','已有账号？登录'],
      migrate:['继续登录','请填本人常用的手机号或邮箱，核对后保存。下次用它和原密码登录，已有 Star 不变。','保存并登录','用手机号或邮箱登录'],
      logout:[displayName(state),'Star 已保存在本站账号中。退出后清除当前标签页的浏览记录。','退出登录','修改密码'],
      link:['关联 GitHub','先验证本站密码，再前往 GitHub 授权。关联不会开启 Star 同步，其他设备需要重新登录。','继续前往 GitHub','返回我的账号'],
      unlink:['解除关联','解除后请用本站密码登录。两边的 Star 都会保留，其他设备会退出本站。','确认解除关联','返回我的账号'],
      password:['修改密码','修改成功后，其他设备需要重新登录。','保存新密码','返回我的账号']
    })[mode].map((text,i) => i === 0 && mode === 'logout' ? text : translate(text));
    title.textContent = copy[0];
    const benefit = $('star-benefit'), terms = $('star-terms');
    benefit.hidden = !welcome;
    if (welcome) {
      benefit.textContent = state.github.syncAvailable
          ? t('开启后，在这里点 Star，原仓库也会加入你的 GitHub 收藏。',
              'Turn on sync to add new Stars here to your GitHub Stars too.')
          : t('GitHub 同步暂不可用，新的 Star 会保存在本站。','GitHub sync is unavailable. New Stars stay on GitSteam.');
    }
    terms.hidden = !(old && withSync()) && !(welcome && state.github.syncAvailable);
    if (!terms.hidden) terms.textContent = old ? syncNotice + (star ? t('登录后请再点一次 Star。',' Click Star again after signing in.') : '') : syncTerms;
    $('account-note').textContent = mode === 'link' && withSync()
      ? t('先验证本站密码，再到 GitHub 授权。关联后会开启 Star 同步，其他设备需重新登录。',
          'Confirm your GitSteam password, then authorize on GitHub. Linking enables Star sync and signs you out on other devices.')
      : copy[1];
    submit.hidden = invite;
    submit.textContent = copy[2];
    change.textContent = copy[3];
    change.hidden = profile && !!state?.github?.only;
    if (!state?.user) rememberPrompt(true);
    updateGuestActions();
    showGithub();
    form.hidden = profile || invite || welcome || support;
    $('account-name-row').hidden = !register && mode !== 'migrate' && !old;
    // On the one-time update the saved credential still belongs to the original username.
    name.autocomplete = old || mode === 'migrate' ? 'username' : 'nickname';
    contact.autocomplete = mode === 'migrate' ? 'off' : 'username';
    $('account-name-label').textContent = register ? t('昵称', 'Display name') : t('原用户名', 'Original username');
    name.placeholder = register ? t('输入昵称，可以重名', 'Choose a display name') : t('输入原用户名', 'Enter your original username');
    $('account-contact-row').hidden = !signsIn();
    legacy.hidden = mode !== 'login';
    $('account-name-rule').hidden = !register;
    $('account-new-row').hidden = !edit;
    $('account-confirm-row').hidden = $('account-rule').hidden = !register && !edit;
    $('account-pass-label').textContent = old || mode === 'migrate' ? t('原密码', 'Original password') :
      signsIn() ? t('密码', 'Password') : t('当前本站密码', 'Current GitSteam password');
    pass.autocomplete = register ? 'new-password' : 'current-password';
    pass.placeholder = register ? t('设置密码', 'Choose a password') : t('输入密码', 'Enter your password');
    name.setAttribute('aria-describedby',register ? 'account-name-rule account-error' : 'account-error');
    pass.setAttribute('aria-describedby',register ? 'account-rule account-error' : 'account-error');
    next.setAttribute('aria-describedby','account-rule account-error');
    form.action = '/api/account/' + (old ? 'github/start' : mode);
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    (support ? title : welcome ? submit : invite || (register && state?.githubEnabled) ? $('account-github') : profile ? $('account-close') :
      mode === 'login' ? contact : old || signsIn() ? name : pass).focus();
  }

  async function mutate(action, body) {
    if (pending) return;
    busy(true);
    try {
      let result = await api(action, body);
      if (['login','register','migrate','password','github/unlink'].includes(action)) {
        const confirmed = await api('session');
        if (!confirmed.context || confirmed.context !== result.context || confirmed.accountKey !== result.accountKey) {
          apply(confirmed);
          if (confirmed.user) {
            throw Object.assign(new Error(t('登录状态已变化，请确认当前账号。', 'Your session changed. Check which account you’re using.')),
              {status:401,code:'cookie_unavailable'});
          }
          const note = action === 'register' ? t('账号已注册。', 'Account created. ') :
            action === 'migrate' ? t('登录方式已保存。', 'Your sign-in details were saved. ') :
            action === 'password' ? t('密码已更新。', 'Password updated. ') : '';
          throw Object.assign(new Error(note + t('登录状态未保留，请允许本站使用 Cookie 后重新登录。', 'You’re no longer signed in. Allow cookies for GitSteam and sign in again.')),
            {status:401,code:'cookie_unavailable'});
        }
        result = confirmed;
      }
      apply(result);
      channel?.postMessage('refresh');
      return result;
    } catch (e) {
      if (!state || e.code === 'session_expired' || !e.status || e.status >= 500) dirty = true;
      throw e;
    } finally { busy(false); }
  }

  const namePattern = /^[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ0-9_\-\u4e00-\u9fff\u3041-\u3096\u30a1-\u30fa\u30fc\uac00-\ud7a3]{3,24}$/;
  function isPhone(value) {
    const phone = value.replace(/[ ()-]/g,'').replace(/^00/,'+');
    return /^(?:\+86)?1[3-9]\d{9}$/.test(phone) || (!phone.startsWith('+86') && /^\+[1-9]\d{7,14}$/.test(phone));
  }
  function contactError(value) {
    if (!value) return t('请填写手机号或邮箱。', 'Enter your phone number or email.');
    if (value.includes('@')) {
      const labels = value.slice(value.indexOf('@') + 1).split('.');
      if (value.length > 254 || !/^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@/.test(value) ||
          value.startsWith('.') || value.includes('.@') || value.includes('..') ||
          labels.length < 2 || /^\d+$/.test(labels[labels.length-1]) ||
          !labels.every(label => /^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/.test(label))) {
        return t('邮箱格式不正确，请填写完整邮箱，例如 name@example.com。', 'Enter a complete email address, such as name@example.com.');
      }
    } else if (!isPhone(value)) {
      if (mode === 'login' && namePattern.test(value) && /[^\d-]/.test(value)) {
        return t('请用手机号或邮箱登录。首次补充请点「以前用用户名登录？」。', 'Sign in with your phone or email. To add one, select “Used a username?”');
      }
      return t('请填写 11 位大陆手机号、带 + 区号的其他号码或完整邮箱。', 'Enter a phone number with its country code, such as +1, or a complete email address.');
    }
    return '';
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (pending || mode === 'invite') return;
    clearError();
    if (mode === 'support') {
      const choice = offer;
      if (!choice || choice.context !== state?.context || !state.user ||
          (!choice.reminder && state.favorites.includes(supportProject))) return dialog.close();
      recordReminder(choice,'clicked');
      usage = null;
      if (!choice.followup && !choice.clicked && directGithub() && (!choice.sync || !currentGithub()?.connected))
        void api('star-intent',{}).catch(() => {});
      if (!choice.sync) {
        window.open('https://github.com/jordanxjason08-ironman/GitSteam','_blank','noopener,noreferrer');
        return dialog.close();
      }
      if (!currentGithub()?.connected) {
        dialog.close();
        window.ATLAS_DISCOVERY.notify(supportFeedback('expired'));
        return;
      }
      const original = submit.textContent;
      submit.textContent = t('正在连接 GitHub…','Contacting GitHub…');
      try {
        const result = await mutate('github/support',{});
        dialog.close();
        window.ATLAS_DISCOVERY.notify(supportFeedback(result.sync));
      } catch (e) {
        submit.textContent = original;
        fail(e.status ? message(e) : supportFeedback('unknown'));
      }
      return;
    }
    if (mode === 'welcome') {
      if (!state?.github) return dialog.close();
      if (!currentGithub().connected && state.github.syncAvailable) return beginGithub({sync:true});
      dialog.close();
      window.location.hash = '#saved';
      return;
    }
    const body = {}, username = name.value.trim();
    if (mode === 'register' || mode === 'migrate' || mode === 'legacy') {
      if (mode !== 'register' && !namePattern.test(username))
        return fail(t('请输入注册时使用的原用户名。', 'Enter the username you signed up with.'), name);
      if (!username) return fail(t('请填写昵称。', 'Enter your display name.'), name);
      if (mode === 'register' && isPhone(username))
        return fail(t('请勿用手机号做昵称，请换一个昵称。', 'Don’t use a phone number as your display name. Choose another name.'),name);
      if (!namePattern.test(username))
        return fail(t('昵称需要 3 至 24 个汉字、日文假名、韩文、英语或西班牙语字母、数字、下划线或短横线。', 'Use 3 to 24 characters for your display name. You can use letters, numbers, underscores and hyphens.'),name);
      body.username = username;
    }
    if (signsIn()) {
      body.contact = contact.value.trim();
      const issue = contactError(body.contact);
      if (issue) return fail(issue,contact);
    }
    if (mode !== 'logout') {
      if (!pass.value) return fail(mode === 'password' ? t('请输入当前密码。', 'Enter your current password.') : t('请填写密码。', 'Enter your password.'),pass);
      body.password = pass.value;
    }
    if (mode === 'register' || mode === 'password') {
      const field = mode === 'password' ? next : pass;
      const length = [...field.value].length;
      if (length < 8 || length > 128) return fail(t('密码需要 8 至 128 个字符，请调整长度。', 'Use a password with 8 to 128 characters.'),field);
      if (mode === 'register' && field.value.toLowerCase() === username.toLowerCase())
        return fail(t('密码与昵称相同，请换一个不同的密码。', 'Your password matches your display name. Choose a different password.'),field);
      if (field.value !== confirm.value) return fail(t('两次输入的密码不一致，请重新确认。', 'The passwords don’t match. Enter the same password in both fields.'),confirm);
      if (mode === 'password') body.newPassword = next.value;
    }
    if (mode === 'legacy') body.legacy = true;
    if (mode === 'link' || mode === 'legacy') return beginGithub(withSync() ? {...body,withStarSync:true} : body);
    const label = submit.textContent;
    submit.textContent = t('正在提交…', 'Submitting…');
    try {
      const result = await mutate(mode === 'unlink' ? 'github/unlink' : mode, body);
      if (mode === 'logout') rememberPrompt(true);
      const intent = star;
      if (mode === 'unlink' || (mode === 'migrate' && legacyOffered)) rememberInvite(result.accountKey);
      if (result?.user && (intent || mode === 'register')) invited.add(result.accountKey);
      dialog.close();
      if (intent && result?.user && signsIn()) {
        // Only add this project to the confirmed site account. Never toggle, import or sync externally.
        if (!result.favorites.includes(intent.project)) {
          try { await mutate('favorite',{project:intent.project,saved:true}); }
          catch (e) { window.ATLAS_DISCOVERY.notify(t('已登录。', 'Signed in. ') + message(e)); return; }
        }
        window.ATLAS_DISCOVERY.notify(t('已登录，「' + intent.label + '」已在我的 Star 中。',
          'Signed in. You can find “' + intent.label + '” in My Stars.', "savedName", intent.label));
        return;
      }
      window.ATLAS_DISCOVERY.notify({
        register:t('注册成功，已登录', 'Account created. You’re signed in.'),
        login:t('已登录', 'Signed in'),
        migrate:t('已登录，下次请用手机号或邮箱登录', 'Signed in. Next time, use your phone or email.'),
        logout:t('已退出登录', 'Signed out'),
        password:t('密码已更新，其他设备已退出', 'Password updated. You’re signed out on other devices.'),
        unlink:t('已解除关联，两边的 Star 都已保留', 'GitHub unlinked. Both sites kept your stars.')
      }[mode]);
      if (mode === 'login' || mode === 'migrate') {
        clearSecrets();
        name.value = contact.value = '';
        visit({allowLink:true});
      } else if (mode === 'register') visit();
    } catch (e) {
      submit.textContent = label;
      if (e.code === 'cookie_unavailable') show(state?.user ? 'logout' : 'login');
      fail(message(e), fields[e.field]);
    }
  });
  change.addEventListener('click', () => {
    if (mode === 'support' || mode === 'invite' || mode === 'welcome') return dialog.close();
    if (mode === 'legacy') return show('migrate');
    show({login:'register',register:'login',migrate:'login',logout:'password'}[mode] || 'logout');
  });
  legacy.addEventListener('click', () => {
    // A password manager may still fill the old username into the sign-in field.
    const typed = contact.value.trim();
    if (namePattern.test(typed) && !isPhone(typed)) {
      name.value = typed;
      contact.value = '';
    }
    show(legacyMode());
  });
  $('account-github').addEventListener('click', () => {
    if (pending || !state?.githubEnabled) return;
    if (!state.user && (mode === 'login' || mode === 'register')) return beginGithub(withSync() ? {withStarSync:true} : {});
    if (!state.user || !['logout','invite'].includes(mode)) return;
    if (!state.github) return show('link');
    if (state.github.syncAvailable && !currentGithub().connected) return beginGithub({sync:true});
  });
  $('github-disconnect').addEventListener('click', async () => {
    if (pending || mode !== 'logout' || !currentGithub()?.connected) return;
    clearError();
    try {
      await mutate('github/disconnect',{});
      showGithub();
      ($('account-github').hidden ? $('account-close') : $('account-github')).focus();
    } catch (e) { fail(message(e)); }
  });
  $('github-unlink').addEventListener('click', () => show('unlink'));
  form.addEventListener('input', clearError);
  form.addEventListener('click', event => {
    const button = event.target.closest('[data-show]');
    if (!button) return;
    const input = $(button.dataset.show);
    input.type = input.type === 'password' ? 'text' : 'password';
    button.textContent = input.type === 'password' ? t('显示', 'Show') : t('隐藏', 'Hide');
  });
  function openAccount(event) {
    opener=event.currentTarget;
    star = null;
    show(state?.user ? 'logout' : opener===registerEntry ? 'register' : 'login');
  }
  entry.addEventListener('click', openAccount);
  registerEntry.addEventListener('click', openAccount);
  guestButton.addEventListener('click', () => {
    if (pending || (star && checking)) return;
    if (star && (!state || state.offline)) return checkStarSession();
    const intent = star;
    dialog.close();
    if (intent && !state.user) intent.saveLocal();
  });
  const suggestion = $('feedback-text');
  const send = $('feedback-submit'), status = $('feedback-status');
  let draft, sending = false, emailEdited = false;
  function clearFeedback() {
    suggestion.value = status.textContent = $('feedback-email').value = '';
    $('feedback-email').removeAttribute('aria-invalid');
    suggestion.removeAttribute('aria-invalid');
    $('feedback-count').textContent = '0 / 500';
    draft = null;
    emailEdited = false;
  }
  function composeFeedback(email) {
    const field = $('feedback-email');
    $('feedback-address').hidden = !state?.user || !!state.github?.only;
    if (!emailEdited && email !== undefined) field.value = email || '';
    $('feedback-compose').hidden = false;
  }
  $('feedback-email').addEventListener('input', () => {
    emailEdited = true;
    $('feedback-email').removeAttribute('aria-invalid');
    status.textContent = '';
  });
  suggestion.addEventListener('input', () => {
    $('feedback-count').textContent = [...suggestion.value].length + ' / 500';
    status.textContent = '';
    suggestion.removeAttribute('aria-invalid');
  });
  $('feedback-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (sending) return;
    const text = suggestion.value.trim();
    const empty = t('请先写下你的建议。', 'Write your suggestion first.');
    const long = t('请将反馈精简到 500 字以内。', 'Shorten your feedback to 500 characters or less.');
    if (!text || [...text].length > 500) {
      status.textContent = text ? long : empty;
      suggestion.setAttribute('aria-invalid','true');
      suggestion.focus();
      return;
    }
    const email = $('feedback-address').hidden ? '' : $('feedback-email').value.trim();
    if (draft?.message !== text || draft.email !== email) {
      const requestKey = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,'0')).join('');
      draft = {message:text, requestKey, email};
    }
    const attempt = draft;
    sending = send.disabled = $('feedback-email').readOnly = suggestion.readOnly = true;
    status.textContent = t('正在提交…','Sending…');
    try {
      await api('feedback', attempt);
      if (draft !== attempt) return;
      clearFeedback();
      window.dispatchEvent(new Event('atlas:feedback-sent'));
      window.ATLAS_DISCOVERY.notify(t('已收到反馈，谢谢你的建议！','Thanks! Your feedback was received.'));
    } catch (error) {
      if (draft !== attempt) return;
      const retry = t('暂时无法确认是否收到反馈。内容已保留，请检查网络后重试。','Delivery unconfirmed. Your draft is here. Check your connection and retry.');
      const errors = {
        feedback_empty:empty, feedback_long:long,
        feedback_email:t('请填写当前账号的登录邮箱，或清空邮箱后提交。','Enter your sign-in email or clear the field to submit.'),
        feedback_email_unavailable:t('暂时无法加密邮箱。请清空邮箱后提交。','Email encryption is unavailable. Clear the field to submit.'),
        feedback_text:t('请删除无法显示的字符再提交。','Remove invalid characters and try again.'),
        session_expired:t('登录已过期。内容已保留，请确认后以游客身份重试。','Session expired. Your draft is here. Retry as a guest.'),
        rate_limited:t('提交过于频繁。内容已保留，请 10 分钟后再试。','Too many submissions. Your draft is here. Retry in 10 minutes.')
      };
      if (error.code === 'session_expired') refresh();
      if (error.code === 'feedback_conflict' || error.code === 'feedback_key') draft = null;
      status.textContent = errors[error.code] || retry + (error.requestId ? ' (' + error.requestId + ')' : '');
      if (error.field === 'email') {
        $('feedback-email').setAttribute('aria-invalid','true');
        $('feedback-email').focus();
      } else suggestion.focus();
    } finally {
      sending = send.disabled = $('feedback-email').readOnly = suggestion.readOnly = false;
    }
  });

  $('account-close').addEventListener('click', () => mode === 'legacy' ? show('migrate') : dialog.close());
  dialog.addEventListener('cancel', e => {
    if (pending || mode === 'legacy') e.preventDefault();
    if (!pending && mode === 'legacy') show('migrate');
  });
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    star = null;
    clearSecrets(); name.value = contact.value = ''; clearError();
    (opener.hidden || !opener.getClientRects?.().length ? entry : opener).focus({preventScroll:true});
  });
  channel?.addEventListener('message', refresh);
  window.addEventListener('pageshow', e => { if (e.persisted) refresh(); });
  window.addEventListener('online', refresh);
  window.addEventListener('atlas:catalog-updated', () => {
    if (dialog.open && mode === 'support') renderSupportStars();
  });
  window.addEventListener('atlas:catalog-ready',()=>visit({allowLink:true}));
  window.addEventListener('hashchange',()=>visit());
  document.addEventListener('close',scheduleUsageInvite,true);
  document.addEventListener('focusout',scheduleUsageInvite);
  window.addEventListener('focus',scheduleUsageInvite);
  document.addEventListener('pointerup',scheduleUsageInvite);
  document.addEventListener('pointerup',()=>{if (lastVisitCheck && Date.now()-lastVisitCheck >= 60000) visit();});
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    if (dialog.open && mode === 'support') afterReminderPaint(offer);
    refresh();
    scheduleUsageInvite();
  });
  window.ATLAS_ACCOUNT = {
    afterProjectAction,
    composeFeedback,
    myFeedback: before => api('feedback/mine', before ? {before} : {}),
    get user(){return state?.user;},
    get showManagement(){return !!state?.user && state.showManagement === true;},
    get accountKey(){return state?.accountKey;},
    get favorites(){return state?.user ? state.favorites : null;},
    get ready(){return !!state;},
    get offline(){return !!state?.offline;},
    get pending(){return pending;},
    get dialogMode(){return dialog.open && !pending && canSwitchLanguage() ? mode : null;},
    get local(){return !!state?.local;},
    refresh,
    promptStar(button,project,label,saveLocal) {
      if (promptLogin(button,{project,label,saveLocal}) && state?.offline) checkStarSession();
    },
    get github(){return currentGithub();},
    get githubEnabled(){return !!state?.githubEnabled;},
    async save(project,saved){
      const added = saved && project !== supportProject && !state?.favorites.includes(project);
      try {
        const result = saved && currentGithub()?.connected ? await mutate('github/star',{project}) : await mutate('favorite',{project,saved});
        if (added && result?.favorites.includes(project)) afterProjectAction();
        return result;
      }
      catch(e) {
        window.ATLAS_DISCOVERY.notify(e.code === 'session_expired'
          ? t('登录状态已变化，Star 未更改。请确认账号后再试。', 'Your session changed. Your stars haven’t changed. Check your account before trying again.') : message(e));
      }
    }
  };
  document.addEventListener('DOMContentLoaded',refresh,{once:true});
})();
