(() => {
  'use strict';
  const {t, locale} = window.ATLAS_I18N;
  const admin = location.pathname === '/manage';
  const endpoint = '/api/discovery/feedback';
  const when = new Intl.DateTimeFormat(locale.tag, {
    timeZone:'Asia/Shanghai', dateStyle:'medium', timeStyle:'short'
  });
  const date = seconds => when.format(seconds * 1000);
  const mail = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m4 7 8 6 8-6"/></svg>';
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  };
  const sender = item => item.demo ? t('AI 模拟反馈','AI sample') :
    admin ? item.author || t('游客','Guest') : t('我的反馈','My feedback');
  const status = item => item.replies.length ? t('已回复','Replied') : t('待回复','Awaiting reply');
  const title = admin ? t('反馈收件箱','Feedback inbox') : t('我的反馈','My feedback');

  function render(root) {
    const account = window.ATLAS_ACCOUNT;
    const box = node('section', null, 'mailbox');
    root.replaceChildren(box);
    const head = node('div', null, 'mail-head');
    head.append(node(admin ? 'h1' : 'h2', title));
    box.append(head);
    if (!account.ready) {
      box.append(node('p',t('正在确认账号…','Checking account…')));
      return;
    }
    if (account.offline || (admin && (location.protocol === 'https:' || account.githubEnabled) &&
        (!account.user || !account.showManagement))) {
      box.append(node('p',account.offline ? t('请检查网络，刷新后再试。','Check your connection and reload.') :
        t('当前账号没有访问权限','Admin access required')));
      return;
    }
    const controls = node('div', null, 'mail-tools');
    const refresh = node('button',t('刷新','Refresh'),'button');
    if (!admin) account.composeFeedback();
    controls.append(refresh);
    head.append(controls);
    if (!admin) box.append(node('p',account.user ?
      t('管理员的回复会显示在这里。','Replies from the admin appear here.') :
      t('游客请在 30 天内用此浏览器查看回复。清除 Cookie 后无法找回。','As a guest, check replies in this browser within 30 days. Clearing cookies removes access.'),'mail-hint'));
    const note = node('p',null,'mail-note');
    note.setAttribute('role','status');
    const grid = node('div',null,'mail-grid');
    const pane = node('div',null,'mail-pane');
    const list = node('div',null,'mail-list');
    const more = node('button',t('查看更早的反馈','Load older feedback'),'button');
    const detail = node('article',null,'mail-detail');
    pane.append(list,more);
    grid.append(pane,detail);
    grid.hidden = more.hidden = true;
    box.append(note,grid);

    let items = [], active, busy = false, sending = false;
    const drafts = new Map();
    const current = () => box.isConnected && location.hash === '#feedback';
    function lock() {
      refresh.disabled = more.disabled = busy || sending;
      for (const button of list.children) button.disabled = sending;
      const submit = detail.querySelector('form button');
      if (submit) submit.disabled = sending || busy;
    }
    function drawList() {
      list.replaceChildren();
      for (const item of items) {
        const row = node('button',null,'mail-row');
        row.setAttribute('aria-pressed', String(item === active));
        const line = node('span',null,'mail-line');
        line.append(node('strong',sender(item)),node('span',status(item),item.replies.length ? '' : 'mail-pending'));
        row.append(line,node('span',item.message,'mail-preview'),node('time',date(item.created)));
        row.onclick = () => {
          select(item);
          grid.classList.add('reading');
          if (matchMedia('(max-width:760px)').matches) {
            detail.querySelector('button').focus({preventScroll:true});
            box.scrollIntoView({block:'start'});
          }
        };
        list.append(row);
      }
    }
    function select(item) {
      active = item;
      detail.replaceChildren();
      for (const [i,button] of Array.from(list.children).entries()) {
        button.setAttribute('aria-pressed', String(items[i] === active));
      }
      if (!item) return;
      const back = node('button',t('返回列表','Back to list'),'mail-back button');
      back.onclick = () => {
        grid.classList.remove('reading');
        list.querySelector('[aria-pressed=true]')?.focus();
      };
      const heading = node('div',null,'mail-heading');
      const glyph = node('span',null,'mail-glyph');
      glyph.innerHTML = mail;
      const identity = node('div');
      identity.append(node('h2',sender(item)));
      if (admin) identity.append(node('span',item.email || t('未提供账号邮箱','No account email provided')));
      heading.append(glyph,identity,node('time',date(item.created)));
      detail.append(back,heading,node('p',item.message,'mail-body'));
      for (const response of item.replies) {
        const entry = node('section',null,'mail-response');
        entry.append(node('strong',item.demo ? t('模拟回复','Sample reply') : t('管理员回复','Admin reply')),
          node('time',date(response.created)),node('p',response.message,'mail-body'));
        detail.append(entry);
      }
      if (!admin) {
        if (!item.replies.length) detail.append(node('p',t('等待管理员回复','Waiting for the admin to reply'),'mail-hint'));
        return;
      }
      const form = node('form',null,'mail-reply');
      const label = node('label',t('回复内容','Your reply'));
      label.htmlFor = 'reply-text';
      const input = node('textarea');
      input.id = label.htmlFor;
      input.rows = 4;
      input.placeholder = t('写下你的回复…','Write a reply…');
      input.setAttribute('aria-describedby','reply-status');
      input.value = drafts.get(item.id)?.message || '';
      const hint = node('small',item.demo ? t('仅用于演示，不会发送给真实用户。','Demo only. No real user will receive this.') :
        t('对方可在「反馈」页查看站内回复。','The sender can read this reply on the Feedback page.'));
      const footer = node('div',null,'mail-line');
      const send = node('button',item.demo ? t('模拟回复','Save sample reply') : t('发送回复','Send reply'),'button button-primary');
      const info = node('span');
      info.id = 'reply-status';
      info.setAttribute('role','status');
      const count = () => { info.textContent = [...input.value].length + ' / 1000'; };
      count();
      input.oninput = () => {
        input.removeAttribute('aria-invalid');
        drafts.set(item.id,{message:input.value});
        count();
      };
      footer.append(info,send);
      form.append(label,input,hint,footer);
      detail.append(form);
      form.onsubmit = async event => {
        event.preventDefault();
        if (sending || busy) return;
        const message = input.value.trim();
        if (!message || [...message].length > 1000) {
          info.textContent = message ? t('请将回复精简到 1000 字以内。','Shorten your reply to 1,000 characters.') :
            t('请先填写回复内容。','Write a reply first.');
          input.setAttribute('aria-invalid','true');
          input.focus();
          return;
        }
        const draft = drafts.get(item.id) || {message};
        draft.requestKey ||= Array.from(crypto.getRandomValues(new Uint8Array(16)), x=>x.toString(16).padStart(2,'0')).join('');
        drafts.set(item.id,draft);
        input.readOnly = send.disabled = sending = true;
        lock();
        info.textContent = t('正在提交…','Sending…');
        try {
          const reply = await window.ATLAS_CATALOG.request(endpoint + '/reply',{
            method:'POST', body:JSON.stringify({id:item.id,message,requestKey:draft.requestKey})
          });
          if (!current()) return;
          drafts.delete(item.id);
          item.replies.push(reply);
          drawList();
          select(item);
          const result = item.demo ? t('模拟回复已保存。','Sample reply saved.') : t('已发送站内回复。','Reply sent.');
          detail.querySelector('#reply-status').textContent = result;
          window.ATLAS_DISCOVERY.notify(result);
        } catch (error) {
          info.textContent = error.status === 403 || error.status === 401 ?
            t('管理登录已失效。请复制回复后重新登录。','Copy your reply and sign in to the admin panel again.') :
            error.code === 'no_recipient' ? t('这条旧反馈没有可接收回复的账号或浏览器。','This older message has no return address.') :
            error.code === 'invalid_reply' ? t('请删除无效字符后重试。','Remove invalid characters and retry.') :
            t('未能确认发送结果。回复已保留，请重试。','Delivery unconfirmed. Your draft is here. Retry.') +
            (error.requestId ? ' (' + error.requestId + ')' : '');
        } finally {
          input.readOnly = send.disabled = sending = false;
          lock();
        }
      };
    }
    async function load(older=false) {
      if (busy || sending) return;
      busy = true;
      lock();
      note.textContent = t('正在读取反馈…','Loading feedback…');
      try {
        const before = older ? items.at(-1)?.id : undefined;
        const page = admin ? await window.ATLAS_CATALOG.request(endpoint + (before ? '?before='+before : ''), {cache:'no-store'})
          : await account.myFeedback(before);
        if (!current()) return;
        if (!admin && !older) account.composeFeedback(page.email);
        items = older ? items.concat(page.items) : page.items;
        more.hidden = !page.more;
        grid.hidden = !items.length;
        note.textContent = items.length ? '' : admin ? t('暂时还没有收到反馈。','No feedback yet.') :
          t('你还没有提交过反馈。','You haven’t sent feedback yet.');
        if (!older) {
          const previous = active?.id;
          active = items.find(row=>row.id === previous) || items[0];
          if (!active || active.id !== previous) grid.classList.remove('reading');
        }
        drawList();
        if (!older) select(active);
      } catch (error) {
        if (error.status === 401 || error.status === 403) {
          grid.hidden = true;
          list.replaceChildren();
          detail.replaceChildren();
          if (!admin) account.refresh();
          note.textContent = t('登录状态已变化，请重新登录。','Your session changed. Sign in again.');
        } else note.textContent = t('未能读取反馈，请检查网络后重试。','Couldn’t load feedback. Check your connection and retry.');
      } finally { busy = false; lock(); }
    }
    refresh.onclick = () => load();
    more.onclick = () => load(true);
    load();
  }

  window.addEventListener('atlas:feedback-sent', () => {
    if (location.hash === '#feedback' && !admin) render(document.getElementById('project-content'));
  });
  window.ATLAS_FEEDBACK = {render};
})();
