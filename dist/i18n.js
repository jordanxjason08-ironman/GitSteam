(() => {
  'use strict';
  const root = document.documentElement;
  const key = 'gitsteam-language';
  const valid = value => value === 'zh' || value === 'en';
  // The production server sets only a language hint. Local previews and private
  // addresses fall back to the browser language. A link override never writes storage.
  const regional = valid(root.dataset.region) ? root.dataset.region :
    (!navigator.language || /^zh(?:-|$)/i.test(navigator.language) ? 'zh' : 'en');
  const url = new URL(location.href);
  const pathLang = url.pathname.match(/^\/(zh|en)\//)?.[1];
  const link = pathLang || url.searchParams.get('lang');
  let preference;
  try { preference = localStorage.getItem(key); } catch {}
  const choice = valid(link) || link === 'auto' ? link : valid(preference) ? preference : 'auto';
  const lang = choice === 'auto' ? regional : choice;
  const t = (zh, en) => lang === 'en' ? en : zh;
  root.lang = t('zh-CN', 'en');
  const web = ['http:', 'https:'].includes(url.protocol) && url.pathname !== '/manage';
  const sectionLink = section => web ? '/' + lang + '/' + (section === 'discover' ? '' : section) : '#' + section;
  const projectLink = id => (web ? '/' + lang + '/projects/' : '#') + encodeURIComponent(id);
  window.ATLAS_I18N = {lang, t, projectLink, sectionLink};
  if (web) {
    for (const anchor of document.querySelectorAll('a[href="#charts"],a[href="#discover"],a[href="#latest"],a[href="#topics"]')) {
      anchor.href = sectionLink(anchor.hash.slice(1));
    }
  }

  // Only translate the static shell. Project data and generated UI use their
  // own renderers, so a project name or a visitor's input is never replaced.
  if (lang === 'en') {
    for (const node of document.querySelectorAll('[data-en]')) node.textContent = node.dataset.en;
    for (const attr of ['title', 'aria-label', 'placeholder', 'content']) {
      const source = 'data-en-' + attr;
      for (const node of document.querySelectorAll('[' + source + ']')) node.setAttribute(attr, node.getAttribute(source));
    }
  }

  const restore = history.state?.gitsteamLanguage;
  if (restore) {
    const state = {...history.state};
    delete state.gitsteamLanguage;
    history.replaceState(state, '');
    document.addEventListener('DOMContentLoaded', () => {
      if (restore.query && location.hash === '#search') {
        const input = document.getElementById('global-search');
        input.value = restore.query;
        input.dispatchEvent(new Event('input'));
      }
      if (restore.dialog) document.getElementById(restore.dialog === 'register' ? 'register-entry' : 'account-entry')?.click();
      if (restore.dialog === 'migrate') document.getElementById('account-migrate')?.click();
    }, {once:true});
  }

  function change(event) {
    const value = event.target.value;
    if (!valid(value) && value !== 'auto') return;
    // Keep the current route and search across the language change. Never
    // transfer account fields or replay a pending Star, login or other write.
    const next = new URL(location.href);
    next.searchParams.delete('lang');
    if (pathLang) {
      if (value === 'auto') {
        const suffix = next.pathname.slice(4);
        if (!next.hash && suffix) next.hash = suffix.replace(/^projects\//,'');
        next.pathname = '/';
      } else next.pathname = '/' + value + next.pathname.slice(3);
    }
    try {
      if (value === 'auto') localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch {
      next.searchParams.set('lang', value);
    }
    const dialog = window.ATLAS_ACCOUNT?.dialogMode;
    const query = location.hash === '#search' ? document.getElementById('global-search')?.value : '';
    history.replaceState({...history.state, gitsteamLanguage:{dialog, query}}, '', next.href);
    location.reload();
  }
  for (const label of document.querySelectorAll('[data-language]')) {
    const select = document.createElement('select');
    select.setAttribute('aria-label', t('切换语言', 'Language'));
    select.append(new Option(t('自动（按地区）', 'Auto (by region)'), 'auto'),
      new Option('简体中文', 'zh'), new Option('English', 'en'));
    select.value = choice;
    select.addEventListener('change', change);
    const current = document.createElement('span');
    current.setAttribute('aria-hidden','true');
    current.textContent = t('中文', 'EN');
    label.append(current, select);
  }
})();
