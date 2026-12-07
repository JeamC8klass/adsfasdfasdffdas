(() => {
  'use strict';

  const statuses = ['В очереди', 'В работе', 'Готова'];
  const taskPages = new Set(['mytasks', 'task-list', 'tasks-board', 'task-stat']);
  let active = null;

  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }

  async function api(path = '', method = 'GET', body) {
    const opt = {method};
    if (body) {
      opt.headers = {'Content-Type': 'application/json'};
      opt.body = JSON.stringify(body);
    }
    const response = await window.localFetch('/api/workflow' + path, opt);
    const payload = await response.json();
    if (!response.ok) throw Error(payload.error || 'Не удалось сохранить изменения.');
    return payload;
  }

  function makeRequestId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
  }

  function button(label, action, cls = 'btn') {
    const el = node('button', label, cls);
    el.type = 'button';
    el.addEventListener('click', action);
    return el;
  }

  function alertText(parent, message) {
    let el = parent.querySelector(':scope > .wf-error');
    if (!el) {
      el = node('p', '', 'wf-error');
      el.setAttribute('role', 'alert');
      parent.append(el);
    }
    el.textContent = message;
  }

  function localDate(timestamp) {
    return new Date(timestamp * 1000).toLocaleString('ru-RU', {
      day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'
    });
  }

  function refresh(state, notice = '') {
    if (active?.host.isConnected) draw(active, state, notice);
  }

  function dialog(title) {
    const wrap = node('dialog', undefined, 'gc-dialog wf-dialog');
    wrap.setAttribute('aria-label', title);
    const head = node('div', undefined, 'dialog-head');
    const close = button('×', () => wrap.close(), 'dialog-close');
    close.setAttribute('aria-label', 'Закрыть');
    head.append(node('h3', title), close);
    const form = node('form', undefined, 'dialog-form wf-form');
    wrap.append(head, form);
    wrap.addEventListener('close', () => wrap.remove(), {once: true});
    document.body.append(wrap);
    wrap.showModal();
    return {wrap, form};
  }

  function field(form, label, kind, value, limit, required = false) {
    const box = node('label', label);
    const input = node(kind === 'textarea' ? 'textarea' : 'input');
    if (input.tagName === 'INPUT') input.type = kind;
    input.value = value || '';
    if (limit) input.maxLength = limit;
    input.required = required;
    box.append(input);
    form.append(box);
    return input;
  }

  function submitAction(editor, caption, save, notice) {
    const saveButton = node('button', caption, 'btn btn-blue');
    saveButton.type = 'submit';
    editor.form.append(saveButton);
    editor.form.addEventListener('submit', async event => {
      event.preventDefault();
      if (saveButton.disabled) return;
      saveButton.disabled = true;
      try {
        const state = await save();
        refresh(state, notice);
        editor.wrap.close();
      } catch (error) {
        alertText(editor.form, error.message);
        saveButton.disabled = false;
      }
    });
  }

  function newTask() {
    const editor = dialog('Новая задача');
    const title = field(editor.form, 'Суть задачи', 'text', '', 240, true);
    const details = field(editor.form, 'Описание', 'textarea', '', 5000);
    const deadline = field(editor.form, 'Завершить до', 'date', '');
    const requestId = makeRequestId();
    submitAction(editor, 'Создать задачу', () => api('/tasks', 'POST', {
      title: title.value, details: details.value, deadline: deadline.value, request_id: requestId
    }), 'Задача создана.');
    title.focus();
  }

  async function compose(draft) {
    const editor = dialog(draft?.id ? 'Редактирование черновика' : 'Черновик письма');
    const isDraft = Boolean(draft && draft.id && typeof draft.subject === 'string');
    try {
      const current = await api();
      if (!editor.wrap.isConnected) return;
      const record = isDraft ? current.drafts.find(x => x.id === draft.id) : null;
      if (isDraft && !record) throw Error('Черновик не найден.');
      editor.form.append(node('p', 'Получатель: ' + (record?.recipient || current.profile.email)));
      const subject = field(editor.form, 'Тема', 'text', record?.subject, 512);
      const body = field(editor.form, 'Текст письма', 'textarea', record?.body, 18000);
      const requestId = makeRequestId();
      submitAction(editor, 'Сохранить черновик', () => record
        ? api('/drafts/' + record.id, 'PATCH', {subject: subject.value, body: body.value, version: record.version})
        : api('/drafts', 'POST', {subject: subject.value, body: body.value, request_id: requestId}),
      'Черновик сохранён на этом компьютере.');
      subject.focus();
    } catch (error) {
      alertText(editor.form, error.message);
    }
  }

  function statusPicker(task, host) {
    const el = node('select');
    el.setAttribute('aria-label', 'Статус задачи ' + task.title);
    for (const status of statuses) el.add(new Option(status, status, false, task.status === status));
    el.addEventListener('change', async () => {
      el.disabled = true;
      try {
        const state = await api('/tasks/' + task.id, 'PATCH', {status: el.value});
        refresh(state, 'Статус сохранён.');
      } catch (error) {
        el.value = task.status;
        el.disabled = false;
        alertText(host, error.message);
      }
    });
    return el;
  }

  function table(container, columns, rows, empty) {
    const scroll = node('div', undefined, 'table-scroll');
    const tbl = node('table', undefined, 'gc-table');
    const tr = tbl.createTHead().insertRow();
    for (const name of columns) {
      const heading = node('th', name);
      heading.scope = 'col';
      tr.append(heading);
    }
    const body = tbl.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      for (const item of row) {
        const cell = tr.insertCell();
        if (item instanceof Node) cell.append(item);
        else cell.textContent = item;
      }
    }
    if (!rows.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = columns.length;
      cell.textContent = empty;
    }
    scroll.append(tbl);
    container.append(scroll);
  }

  function taskLabel(task) {
    if (!task.details) return node('span', task.title);
    const detail = node('details', undefined, 'wf-task-details');
    detail.append(node('summary', task.title), node('p', task.details));
    return detail;
  }

  function taskView(view, state) {
    const {host, key} = view;
    if (key === 'task-stat') {
      const rows = statuses.map(status => [status, state.tasks.filter(task => task.status === status).length]);
      table(host, ['Статус', 'Количество задач'], rows, '');
      return;
    }
    host.append(button('Создать задачу', newTask, 'btn btn-blue'));
    if (key === 'tasks-board') {
      const board = node('div', undefined, 'wf-board');
      for (const status of statuses) {
        const column = node('section', undefined, 'wf-column');
        const tasks = state.tasks.filter(task => task.status === status);
        column.append(node('h3', status + ' · ' + tasks.length));
        for (const task of tasks) {
          const card = node('article', undefined, 'wf-card');
          card.append(taskLabel(task));
          if (task.deadline) card.append(node('small', 'Завершить до ' + task.deadline));
          card.append(statusPicker(task, host));
          column.append(card);
        }
        board.append(column);
      }
      host.append(board);
    } else {
      table(host, ['ID', 'Поставлена', 'Клиент', 'Объект', 'Суть задачи', 'Статус', 'Отложена до', 'Завершить до'],
        state.tasks.map(t => [t.id, localDate(t.created_at), state.profile.display_name, 'Пользователь', taskLabel(t),
          statusPicker(t, host), '—', t.deadline || '—']), 'Задач пока нет.');
    }
  }

  function draftView(host, state) {
    host.append(node('h3', 'Личные черновики'), button('Создать черновик', () => compose(), 'btn btn-blue'));
    table(host, ['Тема', 'Получатель', 'Изменён', 'Состояние'],
      state.drafts.map(d => [button(d.subject || '(Без темы)', () => compose(d), 'link'), d.recipient,
        localDate(d.updated_at), 'Черновик']), 'Черновиков пока нет.');
  }

  function draw(view, state, notice) {
    view.host.replaceChildren();
    if (view.key === 'emails') draftView(view.host, state);
    else taskView(view, state);
    if (notice) {
      const status = node('p', notice, 'local-note');
      status.setAttribute('role', 'status');
      view.host.prepend(status);
    }
  }

  function mount(block, kind, key) {
    if (!(kind === 'tab' && key === 'emails') && !(kind === 'page' && taskPages.has(key))) return false;
    const host = node('div', 'Загрузка…', 'wf-view');
    block.append(host);
    const view = {host, key};
    active = view;
    api().then(state => {if (active === view) draw(view, state);})
      .catch(error => {host.replaceChildren(); alertText(host, error.message);});
    return true;
  }

  window.LocalWorkflow = {mount, compose};
})();
