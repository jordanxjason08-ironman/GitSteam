(() => {
  'use strict';
  const t = window.ATLAS_I18N?.t || (zh => zh);
  const english = window.ATLAS_I18N?.lang === 'en';
  const $ = id => document.getElementById(id);
  const dialog = $('account-dialog'), form = $('account-form'), entry = $('account-entry');
  const registerEntry = $('register-entry');
  const guestButton = $('account-guest');
  let opener = entry, star = null, prompted = false, checking = false;
  const promptKey = 'atlas-login-prompted';
  try { prompted = sessionStorage.getItem(promptKey) === '1'; } catch {}
  const name = $('account-name'), pass = $('account-pass'), next = $('account-new'), confirm = $('account-confirm');
  const error = $('account-error'), submit = $('account-submit'), change = $('account-switch');
  const channel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('atlas-account') : null;
  let state = null, mode = 'login', pending = false, generation = 0, dirty = false;
  const guest = {user:null, favorites:[]};
  const fields = {username:name, password:pass, newPassword:next};
  const message = e => e.status ? [e.message,e.action].filter(Boolean).join('') :
    t('暂时无法确认操作结果。请检查网络，刷新页面核对后再试。', 'We couldn’t confirm the result. Check your connection and refresh the page before trying again.');
  // Bind messages to API codes. Never surface an unexpected account response in English.
  function accountError(detail, action, status) {
    const messages = {
      invalid_credentials: 'Incorrect username or password. Check both and try again.',
      session_expired: 'Your session expired or your account changed. Refresh the page and check your account before trying again.',
      password_length: 'Use a password with 8 to 128 characters.',
      password_control: 'Remove any line breaks, tabs or other control characters from your password.',
      password_username: 'Your password matches your username. Choose a different password.',
      password_repeated: 'Your password cannot be all spaces or a single repeated character. Use a mix of characters.',
      weak_password: 'This password is too common or follows a sequence. Choose a less predictable password.',
      password_required: 'Enter your current GitSteam password to continue.',
      wrong_password: 'Incorrect GitSteam password. Check it and try again.',
      account_busy: 'Another sign-in request is in progress. Try again in a moment.',
      rate_limited: action === 'register' ? 'Too many sign-up attempts. Try again in an hour.' : 'Too many attempts. Try again in 10 minutes.',
      invalid_name: 'Use 3 to 24 characters for your username. You can use Chinese characters, English letters, numbers, underscores and hyphens.',
      invalid_password: 'Enter a password of up to 128 characters.',
      unavailable_name: 'You can’t use this username. Choose another or sign in.',
      unchanged_password: 'Your new password matches your current one. Choose a different password.',
      unknown_project: 'This project is no longer in the public catalog. Refresh the list and try again.',
      invalid_favorite: 'The request did not specify whether to keep the star. Click the star button again.',
      github_flow_expired: 'The GitHub request expired or your account changed. Return to GitSteam and reconnect from your current account.',
      github_unavailable: 'GitHub could not verify your identity. Return to GitSteam and try again later.',
      github_disabled: 'GitHub sign-in is unavailable. Sign in with your GitSteam account or download without signing in.',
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
    return text + (detail.requestId ? ' (Reference ' + detail.requestId + ')' : '');
  }

  const displayName = value => value?.github?.only ? '@' + value.github.login : value?.user;

  if (window.location?.pathname === '/api/account/github/callback') {
    finishGithub();
    return;
  }

  async function finishGithub() {
    const query = new URLSearchParams(location.search);
    history.replaceState(null,'',location.pathname);
    const note = $('github-result');
    let back = '#discover';
    try {
      const hash = sessionStorage.getItem('atlas-github-return');
      sessionStorage.removeItem('atlas-github-return');
      if (/^#[\w./%-]{1,180}$/.test(hash)) back = hash;
    } catch {}
    document.querySelector('main a').href = '/' + back;
    if (query.has('error') || !query.get('state') || !query.get('code')) {
      note.textContent = t('没有完成 GitHub 授权。返回后仍可浏览、下载或使用本站账号登录。', 'GitHub authorization was canceled or incomplete. Return to GitSteam to browse, download or sign in with your password.');
      return;
    }
    try {
      const result = await api('github/finish',{code:query.get('code'),state:query.get('state')});
      const check = await api('session');
      if (!result.github?.connected || !check.context || result.context !== check.context) {
        note.textContent = t('登录状态未保留。请允许本站使用 Cookie，返回后重新登录。', 'You’re no longer signed in. Allow cookies for GitSteam, then return and sign in again.');
        return;
      }
      channel?.postMessage('refresh');
      location.replace('/' + back);
    } catch (e) {
      note.textContent = e.status ? message(e) : t('未能确认登录结果。请返回 GitSteam 核对账号后再试。', 'We couldn’t confirm your sign-in. Return to GitSteam and check your account before trying again.');
    }
  }

  async function api(action, data) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), action.startsWith('github/') ? 18000 : data ? 12000 : 5000);
    try {
      const headers = {'Accept':'application/json','X-Atlas-Client':'web'};
      if (data) headers['Content-Type'] = 'application/json';
      if (data && state?.context) headers['X-Atlas-Context'] = state.context;
      const response = await fetch('/api/account/' + action, {
        method:data ? 'POST' : 'GET', headers, credentials:'same-origin', cache:'no-store',
        redirect:'error', signal:controller.signal, body:data ? JSON.stringify(data) : undefined
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        const detail = payload?.error || {};
        const fallback = response.status === 429 ? '操作过于频繁，请稍后再试。' :
          '账号服务暂不可用，请刷新页面核对结果后再试。';
        const text = english ? accountError(detail, action, response.status) : detail.message || fallback;
        throw Object.assign(new Error(text), {
          status:response.status, code:detail.code, action:english ? '' : detail.action, field:detail.field
        });
      }
      if (action === 'github/start') {
        if (!payload?.url?.startsWith('https://github.com/login/oauth/authorize?')) throw new Error();
        return payload;
      }
      if (!Array.isArray(payload?.favorites) || (payload.user !== null &&
          (typeof payload.user !== 'string' || typeof payload.context !== 'string'))) throw new Error();
      return payload;
    } finally { clearTimeout(timer); }
  }

  function rememberPrompt(value) {
    if (prompted === value) return;
    prompted = value;
    try { sessionStorage.setItem(promptKey,value ? '1' : '0'); } catch {}
  }
  function apply(value) {
    const previous = state;
    state = value;
    if (value.user) rememberPrompt(false);
    $('account-label').textContent = displayName(value) || t('登录', 'Sign in');
    registerEntry.hidden = !!value.user;
    entry.toggleAttribute('data-signed', !!value.user);
    entry.setAttribute('aria-label', value.user ? t('我的账号，', 'My account, ') + displayName(value) : t('登录', 'Sign in'));
    if (dialog.open && !pending && !value.user && !previous?.user) {
      showGithub();
      updateGuestActions();
    }
    if (previous?.context !== value.context && dialog.open && !pending) {
      dialog.close();
      window.ATLAS_DISCOVERY.notify(value.user ? t('登录状态已更新，请确认当前账号。', 'Your session changed. Check which account you’re using.') : t('当前登录已失效，请重新登录。', 'Your session expired. Sign in again.'));
    }
    if (!previous || previous.context !== value.context || previous.offline !== value.offline ||
        JSON.stringify(previous.github) !== JSON.stringify(value.github) ||
        JSON.stringify(previous.favorites) !== JSON.stringify(value.favorites)) {
      window.dispatchEvent(new Event('atlas:account'));
    }
  }
  function promptLogin(trigger = entry, intent = null) {
    if (pending || dialog.open || document.querySelector('dialog[open]')) return false;
    opener = trigger;
    star = intent;
    show('login');
    return true;
  }
  async function refresh() {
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
    if (value.user || (prompted && !expired) || window.location?.pathname === '/manage' ||
        document.hidden || document.querySelector('#sidebar:not([hidden]), input:focus, textarea:focus')) return;
    if (promptLogin() && expired) {
      $('account-note').textContent = t('登录已过期，请重新登录后再操作。浏览和下载无需登录。', 'Your session expired. Sign in again to continue, or keep browsing and downloading as a guest.');
    }
  }
  function updateGuestActions() {
    guestButton.hidden = mode !== 'login';
    if (mode !== 'login' && mode !== 'register') return;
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
          'Save “' + star.label + '” to your account so you can find it on any device.');
      submit.textContent = t('登录并 Star', 'Sign in and star');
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
  const canSwitchLanguage = () => !star && (mode === 'login' || mode === 'register');
  function busy(value) {
    pending = value;
    if (pending) generation++;
    for (const control of dialog.querySelectorAll('button,input,select')) control.disabled = value;
    entry.disabled = registerEntry.disabled = value;
    form.setAttribute('aria-busy',String(value));
    if (!value && dirty) { dirty = false; refresh(); }
  }
  function clearError() {
    error.hidden = true;
    for (const field of [name,pass,next,confirm]) field.removeAttribute('aria-invalid');
  }
  function fail(detail, field) {
    error.textContent = detail;
    error.hidden = false;
    if (field) {
      field.setAttribute('aria-invalid','true');
      field.focus();
    }
  }
  function clearSecrets() {
    for (const input of [pass,next,confirm]) { input.value = ''; input.type = 'password'; }
    for (const button of form.querySelectorAll('[data-show]')) button.textContent = t('显示', 'Show');
  }
  function showGithub() {
    const github = state?.github;
    $('github-options').hidden = !state?.githubEnabled || !['login','logout'].includes(mode);
    $('account-github').hidden = !!github?.connected;
    $('github-label').textContent = !state?.user ? t('使用 GitHub 登录', 'Sign in with GitHub') : github ? t('重新授权 GitHub', 'Reconnect GitHub') : t('关联 GitHub', 'Link GitHub');
    $('github-note').textContent = github
      ? (github.connected ? t('已连接 @' + github.login + '。点 Star 会同步到 GitHub，取消只影响本站。',
          'Connected to @' + github.login + '. New stars sync to GitHub. Removing a star only affects GitSteam.')
        : t('已关联 @' + github.login + '。重新授权后，新点的 Star 才会同步到 GitHub。',
          'Linked to @' + github.login + '. Reconnect to sync new stars to GitHub.'))
      : t('授权后，点 Star 也会给原仓库加星。取消只影响本站。', 'Once connected, new stars also go to GitHub. Removing a star only affects GitSteam. ') +
        (!state?.user ? t('已有本站账号？先用密码登录再关联。', 'Already have a GitSteam account? Sign in with your password before linking.') : t('已有 Star 不会自动同步。', 'Existing stars won’t sync automatically.'));
    $('github-unlink').hidden = !github || github.only;
  }
  async function beginGithub(body) {
    if (pending) return;
    busy(true);
    clearError();
    try {
      const result = await api('github/start',body);
      try { sessionStorage.setItem('atlas-github-return',location.hash); } catch {}
      clearSecrets();
      window.location.assign(result.url);
    } catch (e) {
      fail(message(e), fields[e.field]);
      if (e.code === 'session_expired') dirty = true;
    } finally { busy(false); }
  }
  function show(page) {
    mode = page;
    const language = dialog.querySelector?.('[data-language]');
    if (language) language.hidden = !canSwitchLanguage();
    clearError();
    clearSecrets();
    const register = mode === 'register', edit = mode === 'password', profile = mode === 'logout';
    const copy = (english ? {
      login:['Sign in','Sign in to see your stars on any device. You can browse and download as a guest.','Sign in','New here? Sign up'],
      register:['Sign up','Password recovery isn’t available yet. Keep your password somewhere safe.','Create account','Already have an account? Sign in'],
      logout:[displayName(state),'Your stars are saved to your GitSteam account. Signing out clears the browsing history in this tab.','Sign out','Change password'],
      link:['Link GitHub','Confirm your GitSteam password, then authorize access on GitHub. Existing stars won’t sync. You’ll need to sign in again on other devices.','Continue to GitHub','Back to my account'],
      unlink:['Unlink GitHub','Sign in with your GitSteam password after unlinking. Both sites will keep your stars. You’ll be signed out on other devices.','Unlink GitHub','Back to my account'],
      password:['Change password','You’ll need to sign in again on other devices.','Save new password','Back to my account']
    } : {
      login:['登录','登录后可跨设备查看 Star。浏览和下载无需登录。','登录','还没有账号？注册'],
      register:['注册账号','暂不支持找回密码，请妥善保存。','注册并登录','已有账号？登录'],
      logout:[displayName(state),'Star 已保存在本站账号中。退出后清除当前标签页的浏览记录。','退出登录','修改密码'],
      link:['关联 GitHub','先验证本站密码，再前往 GitHub 授权。已有 Star 不会自动同步。关联后其他设备需要重新登录。','继续前往 GitHub','返回我的账号'],
      unlink:['解除关联','解除后请用本站密码登录。两边的 Star 都会保留，其他设备会退出本站。','确认解除关联','返回我的账号'],
      password:['修改密码','修改成功后，其他设备需要重新登录。','保存新密码','返回我的账号']
    })[mode];
    $('account-title').textContent = copy[0];
    $('account-note').textContent = copy[1];
    submit.textContent = copy[2];
    change.textContent = copy[3];
    change.hidden = profile && !!state?.github?.only;
    if (!state?.user) rememberPrompt(true);
    updateGuestActions();
    showGithub();
    form.hidden = profile;
    $('account-name-row').hidden = edit || mode === 'link' || mode === 'unlink';
    $('account-name-rule').hidden = !register;
    $('account-new-row').hidden = !edit;
    $('account-confirm-row').hidden = $('account-rule').hidden = !register && !edit;
    $('account-pass-label').textContent = $('account-name-row').hidden ? t('当前本站密码', 'Current GitSteam password') : t('密码', 'Password');
    pass.autocomplete = register ? 'new-password' : 'current-password';
    pass.placeholder = register ? t('设置密码', 'Choose a password') : t('输入密码', 'Enter your password');
    name.setAttribute('aria-describedby',register ? 'account-name-rule account-error' : 'account-error');
    pass.setAttribute('aria-describedby',register ? 'account-rule account-error' : 'account-error');
    next.setAttribute('aria-describedby','account-rule account-error');
    form.action = '/api/account/' + mode;
    if (!dialog.open) dialog.showModal();
    (profile ? $('account-close') : $('account-name-row').hidden ? pass : name).focus();
  }

  async function mutate(action, body) {
    if (pending) return;
    busy(true);
    try {
      let result = await api(action, body);
      if (['login','register','password','github/unlink'].includes(action)) {
        const confirmed = await api('session');
        if (confirmed.context !== result.context) {
          apply(confirmed);
          const note = action === 'register' ? t('账号已注册。', 'Account created. ') : action === 'password' ? t('密码已更新。', 'Password updated. ') : '';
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

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (pending) return;
    clearError();
    const body = {}, username = name.value.trim();
    if (mode === 'login' || mode === 'register') {
      if (!username) return fail(t('请填写用户名。', 'Enter your username.'), name);
      if (!/^[a-zA-Z0-9_\-\u4e00-\u9fff]{3,24}$/.test(username))
        return fail(t('用户名需要 3 至 24 个汉字、字母、数字、下划线或短横线。', 'Use 3 to 24 characters for your username. You can use Chinese characters, English letters, numbers, underscores and hyphens.'),name);
      body.username = username;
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
        return fail(t('密码与用户名相同，请换一个不同的密码。', 'Your password matches your username. Choose a different password.'),field);
      if (field.value !== confirm.value) return fail(t('两次输入的密码不一致，请重新确认。', 'The passwords don’t match. Enter the same password in both fields.'),confirm);
      if (mode === 'password') body.newPassword = next.value;
    }
    if (mode === 'link') return beginGithub(body);
    const label = submit.textContent;
    submit.textContent = t('正在提交…', 'Submitting…');
    try {
      const result = await mutate(mode === 'unlink' ? 'github/unlink' : mode, body);
      if (mode === 'logout') rememberPrompt(true);
      const intent = star;
      dialog.close();
      if (intent && result?.user && (mode === 'login' || mode === 'register')) {
        // Only add this project to the confirmed site account. Never toggle, import or sync externally.
        if (!result.favorites.includes(intent.project)) {
          try { await mutate('favorite',{project:intent.project,saved:true}); }
          catch (e) { window.ATLAS_DISCOVERY.notify(t('已登录。', 'Signed in. ') + message(e)); return; }
        }
        window.ATLAS_DISCOVERY.notify(t('已登录，「' + intent.label + '」已在我的 Star 中。',
          'Signed in. You can find “' + intent.label + '” in My Stars.'));
        return;
      }
      window.ATLAS_DISCOVERY.notify({
        register:t('注册成功，已登录', 'Account created. You’re signed in.'),
        login:t('已登录', 'Signed in'),
        logout:t('已退出登录', 'Signed out'),
        password:t('密码已更新，其他设备已退出', 'Password updated. You’re signed out on other devices.'),
        unlink:t('已解除关联，两边的 Star 都已保留', 'GitHub unlinked. Both sites kept your stars.')
      }[mode]);
    } catch (e) {
      submit.textContent = label;
      if (e.code === 'cookie_unavailable') show(state?.user ? 'logout' : 'login');
      fail(message(e), fields[e.field]);
    }
  });
  change.addEventListener('click', () => show({login:'register',register:'login',logout:'password'}[mode] || 'logout'));
  $('account-github').addEventListener('click', () => state?.user && !state.github ? show('link') : beginGithub({}));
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
  $('account-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('cancel', e => { if (pending) e.preventDefault(); });
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    star = null;
    clearSecrets(); name.value = ''; clearError();
    (opener.hidden || !opener.getClientRects?.().length ? entry : opener).focus({preventScroll:true});
  });
  channel?.addEventListener('message', refresh);
  window.addEventListener('pageshow', e => { if (e.persisted) refresh(); });
  window.addEventListener('online', refresh);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  window.ATLAS_ACCOUNT = {
    get user(){return state?.user;},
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
    get github(){return state?.github;},
    get githubEnabled(){return !!state?.githubEnabled;},
    async save(project,saved){
      try { return saved && state?.github?.connected ? await mutate('github/star',{project}) : await mutate('favorite',{project,saved}); }
      catch(e) {
        window.ATLAS_DISCOVERY.notify(e.code === 'session_expired'
          ? t('登录状态已变化，Star 未更改。请确认账号后再试。', 'Your session changed. Your stars haven’t changed. Check your account before trying again.') : message(e));
      }
    }
  };
  document.addEventListener('DOMContentLoaded',refresh,{once:true});
})();
