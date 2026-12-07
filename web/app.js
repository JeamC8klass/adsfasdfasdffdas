(() => {
  'use strict';

  const qs = (selector, parent = document) => parent.querySelector(selector);
  const all = (selector, parent = document) => [...parent.querySelectorAll(selector)];
  const node = (tag, className, text) => {
    const result = document.createElement(tag);
    if (className) result.className = className;
    if (text !== undefined && text !== null) result.textContent = String(text);
    return result;
  };
  const standardTabs = {
    profile: 'Профиль', groups: 'Группы', trainings: 'Список тренингов', assignments: 'Задания',
    emails: 'Письма', surveys: 'Анкеты', webinars: 'Вебинары', tests: 'Тестирования', quality: 'Контроль качества'
  };
  const fieldLabels = {
    first_name: 'Имя', last_name: 'Фамилия', display_name: 'Имя в профиле', email: 'Эл. почта',
    phone: 'Телефон', city: 'Город', country: 'Страна', birth_date: 'День рождения', note: 'Примечание',
    manager: 'Персональный менеджер', facebook: 'Facebook', vk: 'Vkontakte', yandex_id: 'Yandex ID'
  };
  let snapshot;
  let views = {tabs: {}, modules: {}, pages: {}};
  let route = {kind: 'tab', key: 'profile'};
  let sideTab = 'history';
  let activeModule = '';
  const draft = new Map();
  let groupDraft = null;
  let pendingWrite = false;
  let noticeTimer;
  let dialog = null;
  let fullProfileTitle = '';

  function notify(message, isError = false) {
    const target = qs('#notice');
    if (!target) return;
    clearTimeout(noticeTimer);
    target.textContent = message;
    target.hidden = false;
    target.classList.toggle('is-error', isError);
    target.setAttribute('role', isError ? 'alert' : 'status');
    noticeTimer = setTimeout(() => { target.hidden = true; }, isError ? 8500 : 3200);
  }

  const pathUser = location.pathname.match(/\/(?:id|userId)\/(\d+)(?:\/|$)/)?.[1] ||
    location.pathname.match(/^\/pl\/(\d+)\/?$/)?.[1];
  const initialUser = pathUser === '414868712' ? '1' : pathUser || new URLSearchParams(location.search).get('local_user') || '1';

  window.localFetch = (url, opts = {}) => {
    if (!url.startsWith('/api/')) return fetch(url, opts);
    const headers = new Headers(opts.headers);
    headers.set('X-Local-User', String(snapshot?.profile.id || initialUser));
    return fetch(url, {...opts, headers});
  };

  async function json(url, opts = {}) {
    const response = await window.localFetch(url, {credentials: 'same-origin', ...opts});
    let data;
    try { data = await response.json(); }
    catch { throw Error('Сервер вернул ответ, который не удалось прочитать.'); }
    if (!response.ok) throw Error(data.error || 'Сервер вернул ошибку ' + response.status + '.');
    return data;
  }

  async function write(url, method, data) {
    if (pendingWrite) throw Error('Дождитесь завершения сохранения.');
    pendingWrite = true;
    try {
      snapshot = await json(url, {method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
    } finally {
      pendingWrite = false;
    }
  }

  function currentValue(key) {
    return draft.has(key) ? draft.get(key) : snapshot.profile[key];
  }

  function setDraft(key, value) {
    if (value === snapshot.profile[key]) draft.delete(key);
    else draft.set(key, value);
  }

  function renderFields() {
    qs('#bonus-balance').textContent = snapshot.bonus_minor ? (snapshot.bonus_minor / 100).toLocaleString('ru-RU') + ' ₽' : '';
    if (snapshot.paid_until) qs('#paid-until').textContent = snapshot.paid_until;
    qs('.school-name').textContent = snapshot.school_settings?.appearance?.title || 'anofedorenko';
    const custom = qs('#custom-fields');
    custom.replaceChildren();
    for (const f of snapshot.custom_fields || []) {
      const field = node('button','link',f.value || 'изменить');
      field.addEventListener('click',()=>window.LocalOffice.action('extra',officeContext(),{field:f.id}));
      const label = node('p','',f.title + ' · ');
      label.append(field); custom.append(label);
    }
    if (!custom.childElementCount) custom.textContent='Нет дополнительных полей';
    const stamp = (seconds, time) => {
      if (!Number.isFinite(seconds)) return '';
      const date = new Date(seconds * 1000);
      const weekday = ['Вс','Пн','Вт','Ср','Чт','Пт','Сб'][date.getUTCDay()];
      const month = ['Янв','Фев','Мар','Апр','Май','Июн','Июл','Авг','Сен','Окт','Ноя','Дек'][date.getUTCMonth()];
      const end = time ? date.toISOString().slice(11,16) : date.getUTCFullYear();
      return [weekday, date.getUTCDate(), month, end].join(' ');
    };
    const fields = {...snapshot.profile,
      registered_label: stamp(snapshot.profile.registered_at, false),
      activity_label: stamp(snapshot.profile.last_active_at, true)
    };
    for (const element of all('[data-bind]')) {
      const value = fields[element.dataset.bind];
      if (value !== undefined) element.textContent = value ?? '';
    }
    for (const element of all('[data-field]')) {
      const key = element.dataset.field;
      const value = currentValue(key);
      if (value === undefined) continue;
      if (element.matches('input[type="checkbox"]')) {
        element.checked = Boolean(value);
      } else if (element.matches('input, textarea, select')) {
        if (element.tagName === 'SELECT' && value && !Array.from(element.options).some(option => option.value === String(value))) {
          element.add(new Option(value, value));
        }
        if (document.activeElement !== element) element.value = value ?? '';
      } else if (!element.querySelector('.field-editor')) {
        element.textContent = value || element.dataset.empty || 'изменить';
        element.classList.toggle('has-value', Boolean(value));
      }
    }
    const orders = qs('#orders-list');
    const calls = qs('#calls-list');
    calls.replaceChildren();
    for (const contact of snapshot.contacts) {
      calls.append(node('p', '', new Date(contact.occurred_at * 1000).toLocaleString('ru-RU') +
        ' · ' + contact.kind + ' · ' + contact.summary));
    }
    if (!snapshot.contacts.length) calls.textContent = 'Нет звонков и встреч';
    if (orders) {
      orders.replaceChildren();
      for (const order of snapshot.orders || []) {
        const amount = new Intl.NumberFormat('ru', {style:'currency',currency:order.currency}).format(order.total_minor / 100);
        orders.append(node('p','', 'Заявка #' + order.number + ' — ' + amount + ' · ' + order.status));
      }
      if (!orders.childElementCount) orders.textContent = 'Нет заказов';
    }
    if (route.kind === 'tab' && route.key === 'profile') document.title = snapshot.profile.display_name || fullProfileTitle;
  }

  function stageEditor(element) {
    const key = element.dataset.field;
    const original = currentValue(key) ?? '';
    const input = node(key === 'note' ? 'textarea' : 'input','editable-link form-control field-editor');
    input.dataset.field = key;
    input.setAttribute('aria-label',fieldLabels[key] || key);
    if (input.tagName === 'INPUT') {
      input.type = ({email:'email',birth_date:'date',phone:'tel'})[key] || 'text';
    }
    input.required = key === 'email';
    input.value = original;
    element.hidden = true;
    element.after(input);
    const finish = () => {
      if (!input.isConnected) return;
      if (!input.checkValidity()) {
        input.reportValidity();
        return;
      }
      setDraft(key,input.value.trim());
      input.removeEventListener('blur', finish);
      input.remove();
      element.hidden = false;
      renderFields();
    };
    input.addEventListener('blur',finish);
    input.addEventListener('keydown',event => {
      if (event.key === 'Escape') {
        input.value = original;
        finish();
        element.focus();
      } else if (event.key === 'Enter' && input.tagName === 'INPUT') {
        event.preventDefault();
        if (input.reportValidity()) {finish();element.focus();}
      }
    });
    input.focus();
    if (input.tagName === 'TEXTAREA' || ['email','text','tel'].includes(input.type)) input.select();
  }

  async function saveProfile() {
    for (const input of all('.field-editor')) {
      if (!input.reportValidity()) return;
      input.blur();
    }
    if (!draft.size && !groupDraft) {notify('Все изменения сохранены.');return;}
    const changes = Object.fromEntries(draft);
    const selected = groupDraft;
    if (selected) changes.group_ids = [...selected];
    await write('/api/profile','PATCH',changes);
    for (const [key,value] of Object.entries(changes)) {
      if (draft.get(key) === value) draft.delete(key);
    }
    if (groupDraft === selected) groupDraft = null;
    renderFields();
    renderSide();
    if (route.kind === 'tab' && route.key === 'groups') renderRoute();
    notify('Изменения сохранены.');
  }

  function closeDialog() {
    if (dialog?.open) dialog.close();
  }

  function openDialog(title, ...contents) {
    closeDialog();
    const popup = node('dialog', 'gc-dialog');
    const header = node('div', 'dialog-head');
    const heading = node('h3', '', title);
    heading.id = 'gc-dialog-title';
    popup.setAttribute('aria-labelledby', heading.id);
    const close = node('button', 'dialog-close', '×');
    close.type = 'button';
    close.setAttribute('aria-label', 'Закрыть');
    close.addEventListener('click', () => popup.close());
    header.append(heading, close);
    popup.append(header, ...contents);
    document.body.append(popup);
    popup.addEventListener('close', () => {
      popup.remove();
      if (dialog === popup) dialog = null;
    }, {once: true});
    popup.addEventListener('click', event => { if (event.target === popup) popup.close(); });
    popup.showModal();
    dialog = popup;
    return popup;
  }

  function showAddNote() {
    const form = node('form', 'dialog-form');
    const caption = node('label', '', 'Текст примечания');
    const input = node('textarea', 'dialog-input');
    input.required = true;
    input.maxLength = 4000;
    input.id = 'gc-note-text';
    caption.htmlFor = input.id;
    const button = node('button', 'gc-primary', 'Добавить');
    button.type = 'submit';
    form.append(caption, input, button);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text) { input.focus(); return; }
      button.disabled = true;
      try {
        await write('/api/notes', 'POST', {text});
        closeDialog();
        sideTab = 'history';
        qs('#side-panel').hidden = false;
        renderFields();
        renderSide();
        notify('Примечание добавлено.');
      } catch (error) {
        const output = qs('[role="alert"]', form) || node('p', 'local-error');
        output.setAttribute('role','alert');
        output.textContent = error.message;
        form.append(output);
      } finally { button.disabled = false; }
    });
    openDialog('Добавить примечание', form);
    input.focus();
  }

  function renderContactForm(host) {
    const form = node('form', 'dialog-form');
    function field(title, control) {
      const label = node('label', '', title);
      label.append(control);
      form.append(label);
      return control;
    }
    function choices(title, name, options, selected) {
      const group = node('fieldset', 'line-control');
      group.append(node('legend', '', title));
      for (const value of options) {
        const label = node('label', 'check-label');
        const input = node('input');
        input.type = 'radio';
        input.name = name;
        input.value = value;
        input.checked = value === selected;
        label.append(input, document.createTextNode(' ' + value));
        group.append(label);
      }
      form.append(group);
      return group;
    }
    const email = field('Введите email пользователя', node('input', 'dialog-input'));
    email.type = 'email';
    email.required = true;
    email.value = snapshot.profile.email;
    const manager = field('Менеджер', node('select', 'dialog-input'));
    manager.add(new Option('<Не выбран>', ''));
    for (const value of new Set([snapshot.profile.manager, 'Тестовый администратор'].filter(Boolean))) {
      manager.add(new Option(value, value));
    }
    manager.value = snapshot.profile.manager;
    choices('Тип коммуникации', 'kind', ['Звонок', 'Встреча', 'Скайп'], 'Звонок');
    const when = field('Дата', node('input', 'dialog-input'));
    when.type = 'datetime-local';
    const now = new Date();
    when.value = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    when.required = true;
    const summary = field('Суть', node('input', 'dialog-input'));
    summary.required = true;
    summary.maxLength = 4000;
    const description = field('Описание', node('textarea', 'dialog-input'));
    description.maxLength = 5000;
    const result = choices('Результат', 'finish_status', ['Еще не завершено', 'Контакт состоялся', 'Контакт не состоялся'], 'Еще не завершено');
    choices('Направление', 'direction', ['Входящий', 'Исходящий'], '');
    const reason = choices('Причина', 'failed_reason', ['Не отвечает', 'Неверный телефон', 'Телефон недоступен'], '');
    reason.hidden = true;
    result.addEventListener('change', () => { reason.hidden = form.elements.finish_status.value !== 'Контакт не состоялся'; });
    const transcript = field('Транскрибация', node('textarea', 'dialog-input'));
    transcript.maxLength = 10000;
    const submit = node('button', 'gc-primary', 'Сохранить');
    submit.type = 'submit';
    const error = node('p', 'local-error');
    error.setAttribute('role', 'alert');
    form.append(submit, error);
    host.append(form);
    const requestId = crypto.randomUUID();
    form.addEventListener('submit', async event => {
      event.preventDefault();
      submit.disabled = true;
      try {
        await write('/api/contacts', 'POST', {
          ...Object.fromEntries(new FormData(form)), email: email.value, manager: manager.value,
          summary: summary.value, description: description.value, transcript: transcript.value,
          occurred_at: Math.floor(new Date(when.value).getTime() / 1000), request_id: requestId
        });
        renderFields();
        renderSide();
        goto('page','contacts');
        notify('Запись сохранена.');
      } catch (failure) { error.textContent = failure.message; }
      finally { submit.disabled = false; }
    });
  }

  function renderPublicProfile(host) {
    const profile = snapshot.profile;
    const info = node('section','public-user');
    info.append(node('h1','',profile.display_name));
    if (snapshot.public_settings?.country !== 'Нет') info.append(node('p','', 'Откуда: ' + [profile.country,profile.city].filter(Boolean).join(', ')));
    if (snapshot.public_settings?.registered !== 'Нет' && Number.isFinite(profile.registered_at)) {
      const days = Math.max(0,Math.floor((Date.now() / 1000 - profile.registered_at) / 86400));
      const [number,unit] = days >= 365 ? [Math.floor(days/365),'year'] :
        days >= 30 ? [Math.floor(days/30),'month'] : [days,'day'];
      const elapsed = days ? new Intl.RelativeTimeFormat('ru').format(-number,unit) : 'сегодня';
      info.append(node('p','','Регистрация: ' + elapsed));
    }
    const actions = node('nav','public-user-actions');
    const card = routeLink('tab','profile','Карточка пользователя');
    card.classList.add('btn');
    actions.append(card);
    for (const title of ['Настроить вид','Нравится']) {
      const button = node('button','btn',title);
      button.type = 'button';
      if (title==='Настроить вид') button.addEventListener('click',()=>goto('page','public-settings'));
      else {
        button.setAttribute('aria-pressed',String(snapshot.liked));
        button.addEventListener('click',()=>window.LocalOffice.action('like',officeContext()));
      }
      actions.append(button);
    }
    info.append(actions);
    host.append(info);
  }

  function localHint(title) {
    openDialog(title, node('p', 'local-note', 'Это действие пока недоступно в локальной копии.'));
  }

  function renderSide() {
    const list = qs('#history-list');
    if (!list || !snapshot) return;
    list.replaceChildren();
    for (const item of all('[data-side-tab]')) {
      item.classList.toggle('active', item.dataset.sideTab === sideTab);
      item.setAttribute('aria-pressed', String(item.dataset.sideTab === sideTab));
    }
    if (sideTab === 'profile') {
      const info = node('dl','profile-summary');
      for (const key of ['display_name','email','phone','country','city','note']) {
        if (snapshot.profile[key]) info.append(node('dt','',fieldLabels[key]), node('dd','',snapshot.profile[key]));
      }
      list.append(info);
      return;
    }
    if (sideTab === 'tasks') {
      const state = node('div','side-tasks');
      state.append(node('p','local-note','Загрузка…'));
      list.append(state);
      json('/api/workflow').then(data => {
        if (!state.isConnected) return;
        state.replaceChildren();
        for (const task of data.tasks || []) {
          const entry = node('div','side-event');
          entry.append(node('span','side-time',task.status),node('span','side-detail',task.title));
          state.append(entry);
        }
        if (!state.childElementCount) state.append(node('p','local-note','Задач пока нет.'));
      }).catch(error => {
        if (state.isConnected) state.replaceChildren(node('p','local-error',error.message));
      });
      return;
    }
    let entries = snapshot.history || [];
    if (sideTab === 'orders') entries = entries.filter(row => row.kind === 'order');
    if (sideTab === 'calls') entries = entries.filter(row => row.kind === 'contact');
    if (sideTab === 'comments' || sideTab === 'notes') entries = entries.filter(row => row.kind === 'note');
    if (sideTab === 'visits') entries = entries.filter(row=>row.kind==='operation' && /^(Тестовое посещение|Тестовый переход)/.test(row.text));
    if (sideTab === 'webinars') entries = entries.filter(row=>row.kind==='operation' && row.text.startsWith('Войти в комнату'));
    if (sideTab === 'related') entries = entries.filter(row=>row.kind==='operation' && /^(Закрепить за партнером|Объединить с карточкой)/.test(row.text));
    if (!['orders','history','comments','notes','calls','visits','webinars','related'].includes(sideTab)) entries = [];
    if (!entries.length) {
      list.append(node('p','local-note','Нет записей.'));
      return;
    }
    let lastDate;
    for (const item of entries) {
      if (item.date && item.date !== lastDate) {
        lastDate = item.date;
        list.append(node('div','side-day',item.date));
      }
      if (item.kind === 'order') {
        list.append(node('div','side-order',item.text));
      } else {
        const entry = node('div','side-event');
        entry.append(node('span','side-time',item.time || ''),node('span','side-detail',item.text));
        list.append(entry);
      }
    }
  }

  function renderGroups(host) {
    const block = node('section','view-section group-section');
    const groups = snapshot.groups || [];
    const selected = () => groupDraft || new Set(groups.filter(group => group.member).map(group => group.id));
    const tools = node('div','view-toolbar group-tools');
    const allButton = node('button','link','Все группы');
    const chosenButton = node('button','link','Только выбранные');
    const collapse = node('button','link','Свернуть все');
    const expand = node('button','link','Развернуть все');
    const list = node('div','group-list');
    const counts = node('p','local-note');
    let onlyMembers = false;
    let expanded = true;
    const categories = new Map();
    for (const group of groups) {
      const category = group.category || 'Группы';
      if (!categories.has(category)) categories.set(category,[]);
      categories.get(category).push(group);
    }
    const render = () => {
      const checked = selected();
      counts.textContent = 'Групп пользователя: ' + checked.size;
      allButton.setAttribute('aria-pressed',String(!onlyMembers));
      chosenButton.setAttribute('aria-pressed',String(onlyMembers));
      list.replaceChildren();
      for (const [category,records] of categories) {
        const matching = records.filter(group => !onlyMembers || checked.has(group.id));
        if (!matching.length) continue;
        const branch = node('details','group-branch');
        branch.open = expanded;
        branch.append(node('summary','',category));
        for (const group of matching) {
          const label = node('label','group-option');
          const toggle = node('input');
          toggle.type='checkbox';
          toggle.checked=checked.has(group.id);
          toggle.addEventListener('change',() => {
            const result = new Set(selected());
            if (toggle.checked) result.add(group.id);
            else result.delete(group.id);
            groupDraft = groups.every(record => record.member === result.has(record.id)) ? null : result;
            if (onlyMembers) render();
            else counts.textContent = 'Групп пользователя: ' + selected().size;
          });
          label.append(toggle,document.createTextNode(' ' + group.name));
          branch.append(label);
        }
        list.append(branch);
      }
      if (!list.childElementCount) list.append(node('p','local-note','Нет выбранных групп.'));
    };
    allButton.onclick = () => {onlyMembers=false;render();};
    chosenButton.onclick = () => {onlyMembers=true;render();};
    collapse.onclick = () => {expanded=false;for (const branch of all('details',list)) branch.open=false;};
    expand.onclick = () => {expanded=true;for (const branch of all('details',list)) branch.open=true;};
    tools.append(node('span','','Показать: '),allButton,chosenButton,collapse,expand);
    const save = node('button','btn btn-blue','Сохранить');
    save.type='button';
    save.dataset.action='save';
    render();
    block.append(tools,list,counts,save);
    host.append(block);
  }

  function renderActivityTab(host, key, spec) {
    if (!['webinars', 'tests', 'quality'].includes(key)) return false;
    const filter = () => {
      const parts = location.hash.slice(1).split('/');
      return parts.length === 2 && parts[0] === key ? parts[1] : '';
    };
    const changeFilter = value => {
      const url = location.pathname + location.search + (value ? '#' + key + '/' + encodeURIComponent(value) : '');
      if (url !== location.pathname + location.search + location.hash) history.pushState(null, '', url);
    };

    if (key === 'quality') {
      const caption = node('label', 'view-filter', 'Тренинг');
      const select = node('select', 'view-search');
      select.add(new Option('Все тренинги', ''));
      select.disabled = true;
      caption.append(select);
      const result = node('p', 'local-note', spec.empty);
      result.setAttribute('role','status');
      host.append(caption, result);
      window.LocalOffice.read().then(data => {
        if (!select.isConnected) return;
        const courses = data.options.courses;
        for (const course of courses) select.add(new Option(course.title, String(course.id)));
        const fromUrl = filter();
        select.value = courses.some(c => String(c.id) === fromUrl) ? fromUrl : '';
        const feedback = node('div');
        host.append(feedback);
        const update = () => {
          feedback.replaceChildren();
          const reviews = data.records.filter(r => r.section==='quality-all' && (!select.value || r.fields.course===Number(select.value)));
          result.hidden = reviews.length > 0;
          if (reviews.length) renderSpec(feedback,{columns:['Тренинг','Отзыв','Оценка'],rows:reviews.map(r=>[
            courses.find(c=>c.id===r.fields.course)?.title || '',r.fields.body,r.fields.rating])});
        };
        select.disabled = false;
        select.addEventListener('change',()=>{changeFilter(select.value);update();});
        update();
      }).catch(error => { if (select.isConnected) result.textContent = error.message; });
      return true;
    }

    const webinar = key === 'webinars';
    const options = [...(webinar ? spec.webinars : spec.tests)];
    let activityState;
    const layout = node('div','activity-layout');
    const menu = node('nav','questionaryMenu');
    menu.setAttribute('aria-label',webinar ? 'Список вебинаров' : 'Все тестирования');
    const detail = node('section','questionaryDetails');
    detail.setAttribute('aria-live','polite');
    const links = [];
    const show = () => {
      const selected = options.find(item => item.key === filter());
      const selectedKey = selected?.key || '';
      for (const [id, link] of links) {
        link.classList.toggle('active',id === selectedKey);
        if (id === selectedKey) link.setAttribute('aria-current','true');
        else link.removeAttribute('aria-current');
      }
      detail.replaceChildren();
      if (selected?.record) {
        detail.append(node('h3','',selected.title));
        const op = webinar ? 'webinar-join' : 'take-test';
        const records = activityState.events.filter(e=>e.record_id===selected.record && e.action===op);
        if (records.length) window.LocalOffice.eventsTable(detail,records,activityState);
        else detail.append(node('p','local-note',spec.empty));
        detail.append(window.LocalOffice.actionButton(op,activityState,officeContext(),{record:selected.record}));
        return;
      }
      if (!selected && !webinar && activityState) {
        const results=activityState.events.filter(e=>e.action==='take-test');
        if (results.length) window.LocalOffice.eventsTable(detail,results,activityState);
      }
      if (webinar) {
        if (selected) detail.append(node('h3','',selected.title));
        detail.append(node('p','local-note',selected ? spec.empty : spec.prompt));
        return;
      }
      const results = (selected ? [selected] : options).filter(item => item.example?.length);
      if (!results.length) detail.append(node('p','local-note',spec.empty));
      for (const item of results) {
        const table = node('table','gc-table result-table');
        const head = node('th','','Демонстрационный результат · ' + item.title);
        head.colSpan = 2;
        table.createTHead().insertRow().append(head);
        const body = table.createTBody();
        for (const pair of item.example) {
          const row = body.insertRow();
          const prompt = node('th','',pair.question);
          prompt.scope = 'row';
          row.append(prompt);
          row.insertCell().textContent = pair.answer;
        }
        detail.append(table);
      }
    };
    const addLink = (id, title) => {
      const link = node('a','activity-choice',title);
      link.href = location.pathname + location.search + (id ? '#' + key + '/' + id : '');
      link.addEventListener('click', event => {
        if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
        event.preventDefault();
        changeFilter(id);
        show();
      });
      links.push([id,link]);
      menu.append(link);
    };
    if (!webinar) addLink('','Все тестирования');
    for (const item of options) addLink(item.key,item.title);
    layout.append(menu,detail);
    host.append(layout);
    show();
    window.LocalOffice.read().then(state=>{
      if (!layout.isConnected) return;
      activityState = state;
      for (const r of state.records.filter(r=>r.section===(webinar?'live':'test-list'))) {
        const item={key:'record-'+r.id,title:r.title,record:r.id};
        options.push(item); addLink(item.key,item.title);
      }
      show();
    }).catch(error=>{if(layout.isConnected) detail.append(node('p','local-error',error.message));});
    return true;
  }

  function tabDef(key) {
    return {title: standardTabs[key] || key, ...(views.tabs?.[key] || {})};
  }

  function pageDef(key) {
    return views.pages?.[key] || {};
  }

  function normalizePath(path) {
    if (typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//') || path.includes('\\\\')) return '';
    try {
      const url = new URL(path, location.origin);
      if (url.origin !== location.origin) return '';
      if (url.searchParams.has('local_user')) url.searchParams.delete('local_user');
      return url.pathname.replace(/\/$/,'') + url.search || '/';
    } catch { return ''; }
  }

  function configuredPath(kind, key) {
    let path = (kind === 'tab' ? tabDef(key) : pageDef(key)).path;
    if (kind === 'page' && !path) {
      for (const module of Object.values(views.modules || {})) {
        const item = (module.items || []).find(item => item.view === key && item.path);
        if (item) { path = item.path; break; }
      }
    }
    const id = snapshot?.profile?.id || 1;
    return normalizePath(path?.split('{id}').join(String(id)).split(':id').join(String(id)));
  }

  function urlFor(kind, key) {
    const path = configuredPath(kind, key) || (kind === 'tab' && key === 'profile' ? '/' : '/#' + kind + '/' + encodeURIComponent(key));
    if (kind !== 'page' || key==='public-profile' || !snapshot || snapshot.profile.id===1) return path;
    const url = new URL(path,location.origin);
    url.searchParams.set('local_user',snapshot.profile.id);
    return url.pathname+url.search+url.hash;
  }

  function locationRoute() {
    const match = location.hash.match(/^#(tab|page)\/([^/?#]+)$/);
    if (match) {
      let key;
      try { key = decodeURIComponent(match[2]); } catch { key = ''; }
      if ((match[1] === 'tab' && Object.prototype.hasOwnProperty.call(standardTabs,key)) || (match[1] === 'page' && Object.prototype.hasOwnProperty.call(views.pages || {},key))) {
        return {kind: match[1], key};
      }
    }
    const at = normalizePath(location.pathname + location.search);
    if (at === '/user/control/user/index') return {kind:'page', key:'user-list'};
    for (const [kind, keys] of [['tab',Object.keys(standardTabs)], ['page',Object.keys(views.pages || {})]]) {
      const matches = key => {
        const path = configuredPath(kind, key);
        if (path === at || (kind === 'page' && pageDef(key).aliases?.includes(at))) return true;
        if (kind === 'page' && key === 'public-profile' && /^\/pl\/\d+$/.test(at)) return true;
        if (kind !== 'tab' || !path) return false;
        const canonical = value => value.replace(/\/(id|userId)\/\d+(?=\/|$|\?)/g, '/$1/:id');
        return canonical(at) === canonical(path);
      };
      const key = keys.find(matches);
      if (key) return {kind,key};
    }
    return {kind:'tab',key:'profile'};
  }

  function goto(kind, key, push = true) {
    route = {kind, key};
    closeMenus();
    if (push) {
      const target = urlFor(kind, key);
      if (target !== location.pathname + location.search + location.hash) history.pushState(null, '', target);
    }
    renderRoute();
    window.scrollTo(0,0);
  }

  function routeLink(kind, key, title) {
    const link = node('a', 'view-link', title);
    link.href = urlFor(kind, key);
    link.dataset.goto = kind;
    link.dataset.key = key;
    return link;
  }

  function linkRow(spec) {
    const nav = node('nav','view-links');
    for (const ref of spec.links || []) {
      if (ref.tab) nav.append(routeLink('tab',ref.tab,ref.title));
      else if (ref.view) nav.append(routeLink('page',ref.view,ref.title));
    }
    return nav;
  }

  function makeTable(columns, rows, placeholder) {
    const wrap = node('div', 'table-scroll');
    const table = node('table', 'gc-table');
    const head = table.createTHead().insertRow();
    for (const name of columns) {
      const th = node('th','',name);
      th.scope = 'col';
      head.append(th);
    }
    const body = table.createTBody();
    for (const row of rows) {
      const cells = Array.isArray(row) ? row : row.cells || columns.map(column => row[column] ?? '');
      const tr = body.insertRow();
      for (const cell of cells) {
        const td = tr.insertCell();
        if (cell && typeof cell === 'object') {
          if (cell.user) {
            const link=node('a','view-link',cell.title);
            link.href=tabDef('profile').path.replace('{id}',String(cell.user));
            td.append(link);
          } else if (cell.tab || cell.view) td.append(routeLink(cell.tab ? 'tab' : 'page',cell.tab || cell.view,cell.title || cell.text));
          else if (cell.contact) {
            const details = node('details');
            details.append(node('summary', '', cell.text));
            const contact = cell.contact;
            for (const [label, value] of [['Результат', contact.finish_status], ['Направление', contact.direction],
              ['Причина', contact.failed_reason], ['Описание', contact.description], ['Транскрибация', contact.transcript]]) {
              if (value) details.append(node('p', '', label + ' — ' + value));
            }
            td.append(details);
          }
          else td.textContent = cell.text || '';
        } else td.textContent = cell ?? '';
      }
    }
    if (!rows.length) {
      const emptyCell = body.insertRow().insertCell();
      emptyCell.colSpan = Math.max(1,columns.length);
      emptyCell.className = 'empty-row';
      emptyCell.textContent = placeholder || 'Записей нет.';
    }
    wrap.append(table);
    return wrap;
  }

  function renderSpec(host, spec) {
    if (spec.text) host.append(node('p', 'view-text', spec.text));
    if (spec.links?.length) host.append(linkRow(spec));
    const rows = spec.rows || [];
    const columns = spec.columns || [];
    if (columns.length || rows.length || spec.filters?.length) {
      const toolbar = node('div', 'view-toolbar');
      const table = node('div');
      host.append(toolbar, table);
      const filters = [];
      for (const def of spec.filters || []) {
        const field = typeof def === 'string' ? {label:def} : def;
        const label = node('label','view-filter',field.label || 'Поиск');
        const control = node(field.options ? 'select' : 'input', 'view-search');
        if (field.options) {
          control.add(new Option('Все',''));
          for (const o of field.options) control.add(new Option(o,o));
        } else { control.type = 'search'; control.placeholder = field.placeholder || ''; }
        label.append(control);
        toolbar.append(label);
        let index = typeof field.column === 'number' ? field.column : columns.indexOf(field.column || field.label);
        if (index < 0) index = undefined;
        filters.push({control,index, exact:Boolean(field.options)});
      }
      const redraw = () => {
        const active = filters.filter(f => f.control.value.trim());
        const filtered = rows.filter(row => {
          const cells = Array.isArray(row) ? row : row.cells || columns.map(c => row[c] || '');
          const valueOf = c => String(c?.title ?? c?.text ?? c ?? '').toLocaleLowerCase('ru');
          return active.every(({control,index,exact}) => {
            const term = control.value.trim().toLocaleLowerCase('ru');
            const values = index === undefined ? cells.map(valueOf) : [valueOf(cells[index])];
            return values.some(value => exact ? value === term : value.includes(term));
          });
        });
        if (columns.length || rows.length) table.replaceChildren(makeTable(columns,filtered, active.length ? 'Ничего не найдено.' : spec.empty));
        else table.replaceChildren(node('p','local-note',spec.empty || 'Нет записей.'));
      };
      for (const {control} of filters) control.addEventListener('input',redraw);
      redraw();
    } else if (spec.empty) host.append(node('p','local-note',spec.empty));
    for (const nested of spec.sections || []) {
      const section = node('section', 'view-section');
      if (nested.title) section.append(node('h3','',nested.title));
      renderSpec(section, nested);
      host.append(section);
    }
  }

  function officeContext() {
    return {go:goto, notify, profile:snapshot.profile, pageDef, async changed(message) {
      snapshot = await json('/api/profile');
      renderFields(); renderSide(); renderRoute();
      notify(message);
    }};
  }

  function renderRoute() {
    const body = qs('#profile-body');
    const section = qs('#section-body');
    if (!body || !section || !snapshot) return;
    for (const tab of all('.tabs [data-tab]')) {
      const selected = route.kind === 'tab' && route.key === tab.dataset.tab;
      tab.classList.toggle('active',selected);
      tab.toggleAttribute('aria-current',selected);
      if (selected) tab.setAttribute('aria-current','page');
      if (tab.tagName === 'A') tab.href = urlFor('tab',tab.dataset.tab);
    }
    const profile = route.kind === 'tab' && route.key === 'profile';
    body.hidden = !profile;
    section.hidden = profile;
    section.replaceChildren();
    const page = route.kind === 'page';
    document.body.classList.toggle('module-page',page);
    document.body.classList.toggle('school-public-page',page && ['certification','school-profile','lesson-signup'].includes(route.key));
    const owner = page
      ? Object.entries(views.modules || {}).find(([, menu]) => (menu.items || []).some(item => item.view === route.key))?.[0]
      : 'users';
    for (const item of all('.rail [data-module]')) item.classList.toggle('current',item.dataset.module === owner);
    if (profile) { renderFields(); return; }
    const spec = page ? pageDef(route.key) : tabDef(route.key);
    const title = spec.title || route.key;
    document.title = title + ' · ' + (snapshot.profile.display_name || 'Кабинет');
    const block = node('div','local-view');
    if (page && route.key === 'public-profile') {
      renderPublicProfile(block);
      section.append(block);
      return;
    }
    if (page) block.append(routeLink('tab','profile','← Карточка пользователя'));
    const context = {
      go:goto,notify,snapshot,pagePath:key=>urlFor('page',key),profile:snapshot.profile,refresh:async () => {
        snapshot = await json('/api/profile');
        renderFields();
        renderSide();
      }
    };
    if (window.LocalSchool?.mount(block,route.kind,route.key,context)) {
      section.append(block);
      return;
    }
    block.append(node('h2','',title));
    if (page && spec.office) {
      window.LocalOffice.mount(block,route.key,spec.office,officeContext());
      section.append(block);
      return;
    }
    if (route.kind === 'tab' && route.key === 'groups') renderGroups(block);
    const activity = route.kind === 'tab' && renderActivityTab(block,route.key,spec);
    const mounted = activity || window.LocalCatalog?.mount(block,route.kind,route.key,context)
      || window.LocalWorkflow?.mount(block,route.kind,route.key,context);
    if (mounted) {
      if (!page) window.LocalOffice.tabEntries(block,route.key,officeContext());
      section.append(block); return;
    }
    if (page && (spec.type === 'users' || route.key === 'users' || route.key === 'user-list')) {
      const create = node('button','btn btn-blue','Добавить пользователя');
      create.addEventListener('click',()=>window.LocalOffice.action('student-create',officeContext()));
      block.append(create);
      const columns = spec.columns || ['Пользователь','Эл. почта','Страна'];
      const fields = {'id':'id','номер':'id','email':'email','e-mail':'email','эл. почта':'email','электронная почта':'email',
        'страна':'country','город':'city','телефон':'phone','фамилия':'last_name'};
      const rows = snapshot.users.map(p=>columns.map(label=>{
        const name = label.trim().toLocaleLowerCase('ru');
        if (['отображаемое имя','пользователь','имя','имя пользователя','название'].includes(name)) return {user:p.id,title:p.display_name};
        if (name==='статус') return 'Активен';
        if (name==='тип') return 'Ученик';
        return p[fields[name]] ?? '';
      }));
      renderSpec(block,{...spec, columns, filters:spec.filters || ['Поиск'],rows});
    } else if (page && route.key === 'new-contact') {
      renderContactForm(block);
    } else if (page && route.key === 'contacts') {
      const add = node('button', 'btn btn-blue', '+ Новый звонок или встреча');
      add.dataset.action = 'add-contact';
      block.append(add);
      const rows = snapshot.contacts.map(c => [c.id, {tab:'profile', title:snapshot.profile.display_name},
        new Date(c.occurred_at * 1000).toLocaleString('ru-RU'), c.kind, {text:c.summary, contact:c}, '', c.manager, '', c.phone, '']);
      renderSpec(block, {...spec, rows, empty:'Ничего не найдено.', filters:['Поиск',
        {label:'Тип', options:['Звонок','Встреча','Скайп']}, {label:'Менеджер'}]});
    } else if (!page && ['surveys','assignments'].includes(route.key)) {
      window.LocalOffice.tabEntries(block,route.key,officeContext());
    } else renderSpec(block,spec);
    section.append(block);
  }

  function closeMenus() {
    activeModule = '';
    const menu = qs('#module-menu');
    if (menu) menu.hidden = true;
    qs('[data-action="actions"]')?.setAttribute('aria-expanded','false');
    const actions = qs('#actions-menu');
    if (actions) actions.hidden = true;
    for (const item of all('[data-module]')) {
      item.classList.remove('is-open');
      item.setAttribute('aria-expanded','false');
    }
  }

  function openSearch(menu) {
    const search = node('input','view-search');
    search.type = 'search';
    search.placeholder = 'Найти в кабинете';
    search.setAttribute('aria-label', search.placeholder);
    const results = node('div','menu-results');
    const update = () => {
      const term = search.value.trim().toLocaleLowerCase('ru');
      const candidates = [
        {kind:'tab', key:'profile', title:snapshot.profile.display_name},
        ...Object.entries(standardTabs).map(([key,title]) => ({kind:'tab',key,title})),
        ...Object.entries(views.pages || {}).map(([key,v]) => ({kind:'page',key,title:v.title || key}))
      ];
      results.replaceChildren();
      for (const item of candidates.filter(x => x.title.toLocaleLowerCase('ru').includes(term)).slice(0,35)) {
        results.append(routeLink(item.kind,item.key,item.title));
      }
      if (!results.childElementCount) results.append(node('p','local-note','Ничего не найдено.'));
    };
    search.addEventListener('input',update);
    menu.append(search,results);
    update();
    search.focus();
  }

  function openModule(key) {
    const menu = qs('#module-menu');
    if (!menu) return;
    if (activeModule === key) { closeMenus(); return; }
    closeMenus();
    activeModule = key;
    const item = all('[data-module]').find(el => el.dataset.module === key);
    item?.classList.add('is-open');
    item?.setAttribute('aria-expanded','true');
    const spec = views.modules?.[key] || {};
    menu.replaceChildren(node('h3', '', spec.title || item?.textContent.trim() || 'Раздел'));
    menu.hidden = false;
    if (key === 'search') { openSearch(menu); return; }
    if (key === 'notifications') {menu.append(routeLink('page','notifications','Уведомления'));return;}
    if (key === 'account') {
      if (!spec.items?.length) menu.append(routeLink('tab','profile','Профиль'));
      const {link,button,api}=window.CabinetControls;
      menu.append(link('Учётные записи','/accounts'),link('Задачи менеджера','/desk'),button('Выйти',async()=>{
        try{await api('/api/logout','POST',{});location.replace('/login');}catch(e){notify(e.message,true);}
      }));
    }
    for (const entry of spec.items || []) {
      if (entry.view || entry.tab) menu.append(routeLink(entry.tab ? 'tab' : 'page',entry.tab || entry.view, entry.title));
      else {
        const button = node('button','view-link',entry.title);
        button.type = 'button';
        button.addEventListener('click',() => {closeMenus(); localHint(entry.title);});
        menu.append(button);
      }
    }
    if (menu.childElementCount === 1) menu.append(node('p','local-note','Нет доступных пунктов.'));
  }

  function showActions() {
    const menu = qs('#actions-menu');
    if (!menu) return;
    const open = menu.hidden;
    closeMenus();
    if (!open) return;
    if (views.actions?.length) {
      menu.replaceChildren();
      for (const entry of views.actions) {
        const title = typeof entry === 'string' ? entry : entry.title;
        const button = node('button','',title);
        button.type = 'button';
        button.addEventListener('click',() => {
          closeMenus();
          if (entry.tab || entry.view) goto(entry.tab ? 'tab' : 'page',entry.tab || entry.view);
          else if (entry.field) editProfileAction(entry);
          else if (entry.operation) window.LocalOffice.action(entry.operation,officeContext());
          else if (title === 'Отправить сообщение' && window.LocalWorkflow) window.LocalWorkflow.compose();
          else if (/примечан/i.test(title)) showAddNote();
          else localHint(title);
        });
        menu.append(button);
      }
    }
    menu.hidden = false;
    qs('[data-action="actions"]')?.setAttribute('aria-expanded','true');
  }

  function editProfileAction(entry) {
    const form = node('form', 'dialog-form');
    let control;
    if (entry.field === 'manager' && entry.value === undefined) {
      const label = node('label', '', 'Персональный менеджер');
      control = node('input', 'dialog-input');
      control.required = true;
      control.maxLength = 512;
      control.value = currentValue('manager') || '';
      label.append(control);
      form.append(label);
    } else {
      form.append(node('p', '', entry.field === 'mail_general' ? 'Общие рассылки' :
        entry.value || 'Снять назначение менеджера'));
    }
    const submit = node('button', 'gc-primary', 'Сохранить');
    submit.type = 'submit';
    const error = node('p', 'local-error');
    error.setAttribute('role', 'alert');
    form.append(submit, error);
    const popup = openDialog(entry.title, form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const value = control ? control.value.trim() : entry.value;
      if (control && !value) { control.focus(); return; }
      submit.disabled = true;
      try {
        await write('/api/profile', 'PATCH', {[entry.field]: value});
        draft.delete(entry.field);
        renderFields();
        renderSide();
        popup.close();
        notify('Изменения сохранены.');
      } catch (failure) {
        error.textContent = failure.message;
      } finally { submit.disabled = false; }
    });
  }

  function usersPage() {
    const found = Object.entries(views.pages || {}).find(([id,spec]) => spec.type === 'users' || ['users','user-list'].includes(id) || spec.path?.includes('/user/user/index'));
    if (found) goto('page', found[0]);
    else {
      views.pages.users = {title:'Список пользователей',type:'users'};
      goto('page','users');
    }
  }

  async function action(name, element) {
    switch (name) {
      case 'save': await saveProfile(); break;
      case 'actions': showActions(); break;
      case 'public-profile': goto('page','public-profile'); break;
      case 'users': usersPage(); break;
      case 'toggle-side': {
        const panel = qs('#side-panel');
        if (panel) panel.hidden = !panel.hidden;
        break;
      }
      case 'add-note': showAddNote(); break;
      case 'add-contact': goto('page', 'new-contact'); break;
      case 'communicate':
        if (window.LocalWorkflow) window.LocalWorkflow.compose();
        else localHint('Общение с пользователем');
        break;
      case 'billing': goto('page','billing'); break;
      case 'help': openDialog('Справка',node('p','local-note','Измените поля профиля и нажмите «Сохранить». Состав групп сохраняется той же кнопкой. Примечания в истории записываются сразу. Данные хранятся на этом компьютере.')); break;
      default: localHint(element.textContent.trim() || element.title || 'Действие');
    }
  }

  document.addEventListener('click', async event => {
    if (!snapshot || event.defaultPrevented || event.button !== 0) return;
    const el = event.target.closest('[data-module],[data-action],[data-tab],[data-side-tab],[data-field],[data-goto]');
    if (!el) {
      if (!event.target.closest('#module-menu,#actions-menu')) closeMenus();
      return;
    }
    if (el.dataset.field && el.matches('input, select, textarea')) return;
    if ((event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) && el.matches('a[href]')) return;
    event.preventDefault();
    try {
      if (el.dataset.module) openModule(el.dataset.module);
      else if (el.dataset.tab) goto('tab',el.dataset.tab);
      else if (el.dataset.goto) goto(el.dataset.goto,el.dataset.key);
      else if (el.dataset.sideTab) { sideTab = el.dataset.sideTab; renderSide(); }
      else if (el.dataset.field) stageEditor(el);
      else if (el.dataset.action) await action(el.dataset.action,el);
    } catch (error) { notify(error.message,true); }
  });

  document.addEventListener('input', event => {
    const el = event.target;
    if (!snapshot || !el.dataset.field || !el.matches('input,select,textarea')) return;
    setDraft(el.dataset.field, el.type === 'checkbox' ? el.checked : el.value);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeMenus();
  });
  window.addEventListener('popstate', () => { if (snapshot) {const r = locationRoute(); goto(r.kind,r.key,false);} });
  window.addEventListener('beforeunload', event => { if (draft.size || groupDraft) {event.preventDefault(); event.returnValue = '';} });

  async function init() {
    fullProfileTitle = document.title;
    if (window.matchMedia('(max-width: 1000px)').matches) {
      const panel = qs('#side-panel');
      if (panel) panel.hidden = true;
    }
    try {
      [snapshot, views] = await Promise.all([json('/api/profile'),json('/views.json')]);
      route = locationRoute();
      renderFields();
      renderSide();
      renderRoute();
    } catch (error) { notify('Не удалось загрузить локальную карточку. ' + error.message,true); }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',init,{once:true});
  else init();
})();
