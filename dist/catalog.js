(() => {
  'use strict';
  const en = (window.ATLAS_I18N?.lang || 'zh') !== 'zh';
  const t = window.ATLAS_I18N?.t || ((zh) => zh);
  const state = {online: false, error: null, catalogError: null, status: null, ready: false, catalogVersion: null, featuredIds: []};
  const seedIds = new Set(window.ATLAS_PROJECTS.map(project => project.id));
  let catalogRequest;

  async function request(path, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 16000);
    try {
      const response = await fetch(path, {
        ...options, signal: controller.signal, credentials: 'same-origin',
        headers: {'Accept': 'application/json', 'Accept-Language': window.ATLAS_I18N?.locale?.tag || (en ? 'en' : 'zh-CN'), ...(options.body ? {'Content-Type':'application/json','X-Atlas-Client':'web'} : {}), ...(options.headers || {})}
      });
      let body;
      try { body = await response.json(); } catch {
        throw Object.assign(new Error(t('暂时无法读取更新服务。现有项目已保留，请稍后重试。', 'Couldn’t read the update service response. Your projects are unchanged. Try again later.')), {code: 'SERVICE_UNAVAILABLE'});
      }
      if (!response.ok) {
        const detail = body?.error || {};
        let {message, action} = detail;
        // Older catalog endpoints only return Chinese diagnostics. Management handles its own field errors.
        if (en && path.startsWith('/api/catalog') && (!message || /\p{Script=Han}/u.test(message))) {
          if (detail.code === 'invalid_project' || detail.code === 'project_not_found') {
            message = 'This download link is invalid. Select Download on the project page to try again.';
          } else if (detail.code === 'release_unavailable') {
            message = 'Couldn’t check GitHub release files. Try again later or open All releases.';
          } else {
            message = 'The catalog is unavailable. Your projects are unchanged. Try reloading the catalog later.';
          }
          message = window.ATLAS_I18N?.translate?.(message) || message;
          action = '';
        }
        throw Object.assign(new Error(message || t('这次请求没有完成，请稍后重试。','The request didn’t finish. Try again later.')), {
          code: detail.code, field: detail.field, action, requestId: detail.requestId, status: response.status
        });
      }
      state.online = true;
      state.error = null;
      return body;
    } catch (error) {
      if (error.name === 'AbortError') {
        if (path === '/api/catalog') {
          throw new Error(t('读取目录超时。已保留现有项目，请稍后重新读取目录。', 'The catalog timed out. Your projects are unchanged. Try reloading the catalog later.'));
        }
        throw new Error(t('更新服务响应超时。现有项目和输入已保留，请先查看任务状态再重试。', 'The update service timed out. Your projects and input are unchanged. Check the job status before retrying.'));
      }
      if (error instanceof TypeError) {
        state.online = false;
        if (path === '/api/catalog') {
          throw new Error(t('暂时连接不上目录服务。已保留现有项目，请检查网络后重新读取目录。', 'Couldn’t reach the catalog. Your projects are unchanged. Check your connection and reload the catalog.'));
        }
        throw new Error(t('暂时连接不上更新服务。现有项目和输入已保留，请检查服务后重试。', 'Couldn’t reach the update service. Your projects and input are unchanged. Check the connection and try again.'));
      }
      throw error;
    } finally { clearTimeout(timer); }
  }

  function apply(payload) {
    if (!Array.isArray(payload?.projects) || !payload.repositories || typeof payload.repositories !== 'object') {
      throw new Error(t('更新目录的格式不完整。已保留上一次可用的项目，请稍后重试。', 'The catalog is incomplete. Your previous projects are still available. Try again later.'));
    }
    const seen = new Set();
    const projects = payload.projects;
    for (const item of projects) {
      if (!item || typeof item.id !== 'string' || seen.has(item.id) ||
          typeof item.name !== 'string' || !Array.isArray(item.media) ||
          !Array.isArray(item.tags) || !Array.isArray(item.steps)) {
        throw new Error(t('更新目录包含不完整或重复的项目。已保留现有资料，请重新更新。', 'The catalog contains incomplete or duplicate projects. Your projects are unchanged. Reload the catalog.'));
      }
      seen.add(item.id);
    }
    if ([...seedIds].some(id => !seen.has(id))) {
      throw new Error(t('更新目录缺少原有精选项目。已保留上一次完整资料，请重新更新。', 'The catalog is missing featured projects. Your previous catalog is still available. Reload it to try again.'));
    }
    if (en) (window.ATLAS_LOCALIZE_PROJECTS || window.ATLAS_PROJECT_EN)?.(projects);
    // Keep the array/object identities shared by the existing viewer and discovery page.
    window.ATLAS_PROJECTS.splice(0, window.ATLAS_PROJECTS.length, ...projects);
    const snapshot = window.ATLAS_REPOSITORY_SNAPSHOT;
    Object.assign(snapshot.repositories, payload.repositories);
    if (payload.checkedAt) snapshot.checkedAt = payload.checkedAt;
    state.featuredIds = Array.isArray(payload.featuredIds)
      ? [...new Set(payload.featuredIds.filter(id => seen.has(id)))].slice(0, 5) : [];
    state.catalogVersion = payload.catalogVersion;
    document.querySelectorAll('[data-catalog-count]').forEach(node => { node.textContent = projects.length; });
    const footer = document.querySelector('#catalog-summary');
    if (footer) footer.textContent = t(`GitSteam · 当前 ${projects.length} 个收录项目`, `GitSteam · ${projects.length} ${projects.length === 1 ? 'project' : 'projects'}`, "summary", projects.length);
    window.dispatchEvent(new CustomEvent('atlas:catalog-updated', {detail: {count: projects.length}}));
  }

  async function refresh(fresh = false) {
    if (catalogRequest) {
      if (!fresh) return catalogRequest;
      await catalogRequest.catch(() => {});
      return refresh();
    }
    catalogRequest = request('/api/catalog').then(payload => { apply(payload); state.catalogError = null; return payload; })
      .catch(error => { state.error = error; state.catalogError = error; throw error; }).finally(() => {
        state.ready = true;
        catalogRequest = null;
        window.dispatchEvent(new CustomEvent('atlas:catalog-ready'));
      });
    return catalogRequest;
  }

  async function status(management = false) {
    const payload = await request(management ? '/api/discovery/management' : '/api/discovery/status');
    if (management) state.status = payload;
    return payload;
  }

  const key = () => window.crypto && typeof window.crypto.randomUUID === 'function' ?
    window.crypto.randomUUID() : String(Date.now()) + '-' + String(Math.random()).slice(2);
  // Device hints stay in this tab. iPadOS can report a desktop Mac platform.
  function device(nav) {
    const agent = nav.userAgent || '';
    const platform = nav.userAgentData?.platform || nav.platform || agent;
    let system = '';
    if (/Android/i.test(agent + platform)) system = 'Android';
    else if (/iPhone|iPad|iPod/i.test(agent) || (/Mac/i.test(platform) && nav.maxTouchPoints > 1)) system = 'iOS';
    else if (/Win/i.test(platform)) system = 'Windows';
    else if (/Mac/i.test(platform)) system = 'macOS';
    else if (/Linux/i.test(platform) && !/CrOS/.test(agent)) system = 'Linux';
    const arch = /arm64|aarch64/i.test(agent) ? 'ARM64' : /x86_64|x64|Win64|amd64/i.test(agent) ? 'x64' : '';
    return {system, arch};
  }

  function packagesFor(packages, system, arch) {
    const formats = ['DMG','MSI','APPIMAGE','APK','EXE','PKG','MSIX','DEB','RPM','ZIP'];
    const rank = file => {
      const match = file.arch === '通用' || (arch && file.arch === arch);
      const penalty = !file.arch || match ? 0 : arch ? 100 : file.arch === 'x64' ? 10 : 20;
      return penalty + formats.indexOf(file.format);
    };
    return packages.filter(f => f.system === system && formats.includes(f.format))
      .sort((a, b) => rank(a) - rank(b));
  }

  window.ATLAS_CATALOG = {state, request, refresh, status, key, device, packagesFor};
  document.addEventListener('DOMContentLoaded', () => {
    refresh().catch(() => { /* Static seed content stays usable when this is served without the backend. */ });
    window.ATLAS_UPDATES && window.ATLAS_UPDATES.start();
  }, {once: true});
})();
