(() => {
  'use strict';
  const root = document.documentElement;
  const key = 'gitsteam-language';
  // The old static Star export and the private admin still have a bilingual shell.
  const registry = window.ATLAS_LOCALES || {
    zh:{tag:'zh-CN',label:'简体中文',compact:'中文'}, en:{tag:'en',label:'English',compact:'EN'}
  };
  const url = new URL(location.href);
  const management = url.pathname === '/manage';
  const legacy = url.pathname === '/local-stars';
  const bilingual = code => ['zh','en'].includes(code);
  const available = code => Object.hasOwn(registry,code) && (!legacy || bilingual(code));
  const valid = code => available(code) && (!management || bilingual(code));
  // Old links and browser history can leave Discover inside the private shell.
  // Return to the public root so the visitor's normal preference and IP apply.
  if (management && url.hash === '#discover') {
    const home = new URL('/',url);
    const explicit = url.searchParams.get('lang');
    if (available(explicit) || explicit === 'auto') home.searchParams.set('lang',explicit);
    location.replace(home.href);
  }
  const browser = navigator.language?.toLowerCase().split('-')[0] || 'zh';
  const hint = root.dataset.region;
  const regional = valid(hint) && hint !== 'en' ? hint :
    valid(browser) && (hint !== 'en' || browser !== 'zh') ? browser : 'en';
  const first = url.pathname.split('/')[1];
  const pathLang = valid(first) ? first : '';
  let preference;
  try {
    preference = localStorage.getItem(key);
    if (url.pathname === '/api/account/github/callback')
      preference = sessionStorage.getItem('atlas-github-language') || preference;
  } catch {}
  const link = pathLang || url.searchParams.get('lang');
  const choice = valid(link) || link === 'auto' ? link : valid(preference) ? preference : 'auto';
  const lang = choice === 'auto' ? regional : choice;
  const locale = registry[lang];
  const messages = locale.messages || {};
  // Static messages use their English source as the lookup key. Variable phrases
  // supply a stable key and positional values, so translators control word order.
  const translate = (id, fallback=id, ...args) => Object.hasOwn(messages,id)
    ? messages[id].replace(/\{(\d+)\}/g, (_,i) => args[i] ?? '') : fallback;
  const t = (zh, en, id=en, ...args) => lang === 'zh' ? zh : translate(id,en,...args);
  root.lang = locale.tag;
  const web = ['http:', 'https:'].includes(url.protocol) && url.pathname !== '/manage';
  const sectionLink = section => web ? '/' + lang + '/' + (section === 'discover' ? '' : section) : '#' + section;
  const projectLink = id => (web ? '/' + lang + '/projects/' : '#') + encodeURIComponent(id);
  window.ATLAS_I18N = {lang, locale, valid, t, translate, projectLink, sectionLink};
  if (management) {
    for (const anchor of document.querySelectorAll('a[href="#discover"]')) anchor.href = '/';
    window.addEventListener('hashchange', () => {
      if (location.hash === '#discover') location.replace('/');
    });
  }
  if (web) {
    for (const anchor of document.querySelectorAll('a[href="#charts"],a[href="#discover"],a[href="#latest"],a[href="#topics"]')) {
      anchor.href = sectionLink(anchor.hash.slice(1));
    }
  }

  // Only translate the static shell. Project data and generated UI use their
  // own renderers, so a project name or a visitor's input is never replaced.
  if (lang !== 'zh') {
    for (const node of document.querySelectorAll('[data-en]')) node.textContent = translate(node.dataset.en);
    for (const attr of ['title', 'aria-label', 'placeholder', 'content']) {
      const source = 'data-en-' + attr;
      for (const node of document.querySelectorAll('[' + source + ']')) node.setAttribute(attr, translate(node.getAttribute(source)));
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
    if (!available(value) && value !== 'auto') return;
    // Keep the current route and search across the language change. Never
    // transfer account fields or replay a pending Star, login or other write.
    const next = new URL(location.href);
    if (management && value !== 'auto' && !bilingual(value)) {
      // Never carry the admin route or its query string onto a public page.
      next.pathname = '/';
      next.search = '';
      if (next.hash === '#updates') next.hash = '';
    }
    next.searchParams.delete('lang');
    if (pathLang) {
      if (value === 'auto') {
        const suffix = next.pathname.slice(pathLang.length+2);
        if (!next.hash && suffix) next.hash = suffix.replace(/^projects\//,'');
        next.pathname = '/';
      } else next.pathname = '/' + value + next.pathname.slice(pathLang.length+1);
    }
    if (!pathLang && next.pathname === '/' && value !== 'auto' && window.ATLAS_LOCALES) next.pathname = '/' + value + '/';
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
      ...Object.keys(registry).filter(available).map(code => {
        const note = management && !bilingual(code) ? t('（前往前台）',' (public site)') : '';
        return new Option(registry[code].label + note,code);
      }));
    select.value = choice;
    select.addEventListener('change', change);
    const current = document.createElement('span');
    current.setAttribute('aria-hidden','true');
    current.textContent = locale.compact;
    label.append(current, select);
  }
})();
