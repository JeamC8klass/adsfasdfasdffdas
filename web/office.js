(() => {
  'use strict';
  function el(tag, text, cls) {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    if (cls) item.className = cls;
    return item;
  }
  function button(text, fn, cls = 'btn') {
    const item = el('button', text, cls);
    item.type = 'button';
    item.addEventListener('click', fn);
    return item;
  }
  const timestamp = n => new Date(n * 1000).toLocaleString('ru-RU');
  const rubles = minor => (minor / 100).toLocaleString('ru-RU', {style:'currency',currency:'RUB'});
  async function api(path = '', method = 'GET', body) {
    const opts = {method};
    if (body) { opts.headers = {'Content-Type':'application/json'}; opts.body = JSON.stringify(body); }
    const response = await window.localFetch('/api/office' + path, opts);
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Ошибка сохранения.');
    return data;
  }
  function table(host, columns, rows, empty = 'Ничего не найдено.') {
    const scroll = el('div', undefined, 'table-scroll');
    const t = el('table', undefined, 'gc-table');
    const h = t.createTHead().insertRow();
    columns.forEach(c => h.append(el('th', c)));
    const b = t.createTBody();
    for (const cells of rows) {
      const row = b.insertRow();
      for (const value of cells) {
        const cell = row.insertCell();
        if (value instanceof Node) cell.append(value);
        else cell.textContent = value ?? '';
      }
    }
    if (!rows.length) {
      const cell = b.insertRow().insertCell();
      cell.colSpan = columns.length; cell.className = 'empty-row'; cell.textContent = empty;
    }
    scroll.append(t); host.append(scroll);
  }
  function options(state, source) {
    const entries = state.options[source] || state.records.filter(r => r.section === source);
    return source === 'coupons' ? entries.filter(c => !c.used) : entries;
  }
  function display(state, def, value) {
    if (def.kind === 'ref') return options(state, def.source).find(i => i.id === value)?.title || '—';
    if (def.kind === 'datetime-local' && value) return new Date(value).toLocaleString('ru-RU');
    return value ?? '';
  }
  function inputs(form, defs, state, initial = {}, fixed = {}) {
    const controls = [];
    for (const def of defs) {
      const label = el('label', def.label);
      const isSelect = def.kind === 'select' || def.kind === 'ref';
      const ctl = el(isSelect ? 'select' : ['textarea','lines'].includes(def.kind) ? 'textarea' : 'input', undefined, 'dialog-input');
      ctl.name = def.key; ctl.required = def.required;
      if (def.kind === 'ref') {
        ctl.add(new Option('— Выберите —', ''));
        options(state, def.source).forEach(i => ctl.add(new Option(i.title, String(i.id))));
      } else if (def.kind === 'select') {
        def.options.forEach(o => ctl.add(new Option(o,o)));
      } else if (ctl.tagName === 'INPUT') {
        ctl.type = ({positive:'number', percent:'number', money:'number',price:'number'})[def.kind] || def.kind;
        if (ctl.type === 'number') {
          ctl.min = def.kind === 'money' ? '0.01' : def.kind === 'price' ? '0' : '1'; ctl.step = ['money','price'].includes(def.kind) ? '0.01' : '1';
          if (def.kind === 'percent') ctl.max = '100';
        }
      }
      ctl.value = fixed[def.key] ?? initial[def.key] ?? def.default ?? '';
      if (Object.hasOwn(fixed, def.key)) ctl.disabled = true;
      label.append(ctl); form.append(label); controls.push([def, ctl]);
    }
    return () => {
      const data = {};
      for (const [def,ctl] of controls) {
        if (ctl.value === '') continue;
        data[def.key] = ['ref','positive','percent','money','price'].includes(def.kind) ? Number(ctl.value) : ctl.value;
      }
      return data;
    };
  }
  function popup(title) {
    const d = el('dialog', undefined, 'gc-dialog wf-dialog');
    d.setAttribute('aria-label', title);
    const h = el('div', undefined, 'dialog-head');
    const close = button('×', () => d.close(), 'dialog-close');
    close.setAttribute('aria-label','Закрыть');
    h.append(el('h3',title),close);
    const form = el('form', undefined, 'dialog-form wf-form');
    d.append(h,form); document.body.append(d);
    d.addEventListener('close', () => d.remove(), {once:true});
    d.showModal();
    return {d, form};
  }
  function submit(form, label, build, send, done) {
    const save = el('button', label, 'btn btn-blue'); save.type = 'submit';
    const error = el('p', '', 'local-error'); error.setAttribute('role','alert');
    form.append(save, error);
    let signature = '', token;
    form.addEventListener('submit', async e => {
      e.preventDefault(); if (save.disabled) return;
      save.disabled = true; error.textContent = '';
      try {
        const body = build(); const next = JSON.stringify(body);
        if (next !== signature) { token = crypto.randomUUID(); signature = next; }
        const result = await send({...body, request_id:token});
        await done(result);
      } catch (failure) { error.textContent = failure.message; }
      finally { save.disabled = false; }
    });
  }
  function recordEditor(key,state,ctx,entry) {
    const def = state.definitions[key];
    const {d,form} = popup(entry ? entry.title : def.button);
    const title = {key:'title',label:'Название',kind:'text',required:true};
    const read = inputs(form,[title,...def.fields],state,entry ? {...entry.fields,title:entry.title} : {});
    submit(form,'Сохранить',() => {
      const {title,...fields} = read();
      return {title,fields,version:entry?.version};
    }, body => api('/records/'+key+(entry ? '/'+entry.id : ''),entry ? 'PATCH':'POST',body),
    async result => { d.close(); await ctx.changed(result.message); });
  }
  const localTransport = key => ['callback','mail-send','partner-notify','staff-notify','message','reply','bill'].includes(key) || key.startsWith('send-');
  async function action(key,ctx,fixed = {}) {
    const state = await api();
    const def = state.actions[key];
    const {d,form} = popup(def.title);
    if (['block-hide','block-restore'].includes(key) && fixed.record) {
      state.options.blocks = state.options.blocks.filter(b=>b.widget_id===fixed.record && Boolean(b.hidden)===(key==='block-restore'));
    }
    if (localTransport(key)) {
      form.append(el('p',key === 'callback' ? 'Запрос получит локальный тестовый приёмник.' :
        key === 'bill' ? 'Тестовый период записывается в локальном кабинете.' : 'Сообщение сохранится в локальном журнале доставки.', 'local-note'));
    }
    const defaults = key==='message' ? {channel:state.saved['mail-settings']?.fields.transport || 'Email'} : {};
    const read=inputs(form,def.fields,state,defaults,fixed);
    const recordSelect = form.elements.namedItem('record');
    if (key==='process') {
      const update=()=>{
        const type=state.processes[recordSelect.value]?.object_type || 'user';
        for(const target of ['order','purchase']){
          const ctl=form.elements.namedItem(target);ctl.parentElement.hidden=target!==type;
          ctl.required=target===type;if(target!==type)ctl.value='';
        }
      };
      recordSelect.addEventListener('change',update);update();
    }
    if (recordSelect && ['survey','take-test'].includes(key)) {
      const q = el('p','', 'view-text');
      const update = () => { q.textContent = state.records.find(r=> r.id===Number(recordSelect.value))?.fields.question || ''; };
      recordSelect.parentNode.after(q); recordSelect.addEventListener('change',update); update();
    }
    if (!def.fields.length) form.append(el('p',ctx.profile.display_name));
    submit(form,'Запустить',()=>({fields:read()}),body=>api('/actions/'+key,'POST',body),
      async result=>{ d.close(); await ctx.changed(result.message); });
  }
  function act(key,ctx,fixed) { action(key,ctx,fixed).catch(err=>ctx.notify(err.message,true)); }
  function actionButton(key,state,ctx,fixed) {
    const b=button(state.actions[key].title,()=>act(key,ctx,fixed)); b.dataset.operation=key; return b;
  }
  function eventsTable(host,events,state) {
    table(host,['Дата','Действие','Объект','Результат'],
      events.map(e => [timestamp(e.created_at),state.actions[e.action]?.title || ({outbox:'Локальная доставка'})[e.action] || e.action,e.subject,e.detail]));
  }
  function settingsPage(host,key,state,ctx) {
    const saved=state.saved[key] || {fields:{},version:0};
    const defs=state.settings[key];
    const form=el('form',undefined,'dialog-form wf-form');
    const read=inputs(form,defs,state,saved.fields);
    submit(form,'Сохранить',()=>({fields:read(),version:saved.version}),body=>api('/settings/'+key,'PUT',body),r=>ctx.changed(r.message));
    host.append(form);
    if (key==='showcase' && saved.fields.published==='Опубликована') {
      const product=options(state,'products').find(r=>r.id===saved.fields.product);
      if (product) host.append(el('h3',saved.fields.title),el('p',product.title),actionButton('order-create',state,ctx,{product:product.id}));
    }
    if (key==='app-school' && saved.fields.catalog!=='Скрыть') host.append(button('Каталог тренингов',()=>ctx.go('page','courses')));
    if (key==='site-menu' && saved.version) {
      const target = {'Тренинги':'courses','Витрина курсов':'showcase','Чаты':'chats'}[saved.fields.target];
      host.append(button(saved.fields.title,()=>ctx.go('page',target),'view-link'));
    }
    if (key==='checkout') host.append(el('p',saved.fields.text || ''), actionButton('order-create',state,ctx));
  }
  const columns = {
    widgets:['ID','Название','Теги'],live:['ID','Название','Дата и время','Состояние'],
    schedule:['Статус','Урок','Учитель','Дата и время'],answers:['Урок','Ответ','Статус'],
    'test-list':['ID','Название','Теги','Кол-во ответов','Верных ответов'],
    diplomas:['ID','Название','Выдано'], goals:['ID','Название','Баллы','Цель'],
    'quality-all':['Тренинг','Оценка','Отзыв'],forms:['Id','Название','Тип анкеты','Статус','Ответы'],
    dashboards:['ID','Теги','Название','Показатель','Значение'],funnels:['Название','Этапы','Текущий этап'],
    processes:['ID','Название','Тип объекта','Операция','Запусков'], 'crm-training':['Название','Состояние'],
    helpdesk:['Тема','Статус','Ответов'],'mailing-list':['ID','Название','Транспорт','Категория','Сообщения'],
    templates:['Название','Транспорт','Текст'],partners:['Отображаемое имя','Email','Закреплено пользователей'],
    promos:['ID','Название','Дата начала','Дата завершения','Скидка','Кол-во кодов'],
    streams:['Месяц','Продукт','Поток','Период','Мест','Заполнено','Свободно'],
    chats:['Название','Участники','Сообщения'],ads:['Название','Источник','Бюджет','Переходы'],
    badges:['Название','Выдано'],blog:['Заголовок','Статус']
  };
  function recordCells(key,r,state,open) {
    const f=r.fields, id=r.id;
    const link=button(r.title,open,'view-link');
    const log=state.events.filter(e=>e.record_id===id);
    const totals = state.totals[id] || {};
    const count=k=>totals[k]?.count || 0;
    const members=k=>totals[k]?.members || 0;
    const ref=(group,value)=>options(state,group).find(x=>x.id===value)?.title || '—';
    const total=k=>totals[k]?.sum || 0;
    switch(key){
      case 'widgets':return [id,link,f.tags];
      case 'live':return [id,link,display(state,{kind:'datetime-local'},f.when),
        ({'webinar-start':'В эфире','webinar-end':'Завершён'})[state.rooms[id]] || 'Запланирован'];
      case 'schedule':return [count('event-done')?'Проведено':'Запланировано',link,f.teacher];
      case 'answers':return [ref('lessons',f.lesson),link,log[0]?.detail || 'На проверке'];
      case 'test-list':return [id,link,f.tags,count('take-test'),'Верных ответов: '+total('take-test')];
      case 'diplomas':return [id,link,members('diploma')];
      case 'goals':return [id,link,count('points'),timestamp(r.created_at)];
      case 'quality-all':return [ref('courses',f.course),f.rating,link];
      case 'forms':return [id,link,'Анкета пользователя',f.status,count('survey')];
      case 'dashboards':return [id,f.tags,link,f.metric+' · '+(state.metrics[f.metric] ?? 0)];
      case 'funnels':return [link,f.stages.split('\n').join(' → '),log.find(e=>e.action==='advance')?.detail || 'Не запущена'];
      case 'processes':{
        const p=state.processes[id], t=window.ProcessBuilder;
        return [id,f.tags,link,t.objects[p?.object_type||'user'],'Администратор',t.triggers[p?.trigger||'manual'],p?.published===0?'Отключён':'Включён','—'];
      }
      case 'crm-training':return [link,state.members.some(m=>m.record_id===id && m.kind==='study')?'Изучено':'Доступно'];
      case 'helpdesk':return [link,f.status,count('reply')];
      case 'mailing-list':return [id,'Администратор',f.tags,timestamp(r.created_at),'Пользователь',link,f.channel,f.category,count('outbox')?'Доставлено локально':'Черновик',count('mail-send'),count('outbox')];
      case 'templates':return [link,f.channel,f.body];
      case 'partners':return [link,rubles(total('partner-credit')),rubles(-total('partner-payout')),rubles(total('partner-credit')+total('partner-payout'))];
      case 'promos':return [id,link,f.start,f.end,f.priority || 1,count('discount')];
      case 'streams':{
        const enrolled=members('enroll'), paid=totals.paid || 0;
        return [f.start.slice(0,7),ref('products',f.product),link,f.start+' — '+f.end,f.place || '—',enrolled,paid,f.capacity-paid];
      }
      case 'chats':return [link,members('chat-invite'),count('chat-post')];
      case 'ads':return [link,f.source,rubles(f.budget*100),count('ad-visit')];
      case 'badges':return [link,members('badge-add')];
      case 'blog':return [link,f.status];
      default:return [link,f.address,f.enabled];
    }
  }
  function detailPage(host,key,rec,state,ctx,back) {
    host.replaceChildren(button('← К списку',back,'view-link'),el('h3',rec.title));
    for (const f of state.definitions[key].fields) {
      if (rec.fields[f.key]!==undefined) host.append(el('p',f.label+' — '+display(state,f,rec.fields[f.key])));
    }
    if (!rec.fields.hidden) host.append(button('Редактировать',()=>recordEditor(key,state,ctx,rec)));
    if (key==='processes') {
      const area=el('section');
      host.append(button('Конструктор процесса',()=>window.ProcessBuilder.editor(area,rec,state,ctx).catch(e=>ctx.notify(e.message,true)),'btn btn-blue'),area);
    }
    for (const op of state.row_actions[key] || []) {
      if (rec.fields.hidden && op!=='widget-hide') continue;
      if (['block-hide','block-restore'].includes(op) &&
          !state.options.blocks.some(b=>b.widget_id===rec.id && Boolean(b.hidden)===(op==='block-restore'))) continue;
      host.append(actionButton(op,state,ctx,{record:rec.id}));
    }
    if (key==='widgets' && !rec.fields.hidden) {
      const preview=el('details');preview.append(el('summary','Предпросмотр'),el('p',rec.fields.body));
      for (const b of state.options.blocks.filter(b=>b.widget_id===rec.id && !b.hidden)) preview.append(el('p',b.title));
      if(rec.fields.type==='Форма') preview.append(actionButton('inbox-new',state,ctx));host.append(preview);
    }
    const events=state.events.filter(e=>e.record_id===rec.id);
    if (events.length) eventsTable(host,events,state);
  }
  function recordsPage(host,key,state,ctx) {
    const def=state.definitions[key];
    const records=state.records.filter(r=>r.section===key);
    const showList=()=>{
      host.replaceChildren(button(def.button,()=>recordEditor(key,state,ctx),'btn btn-blue'));
      const find=el('input',undefined,'view-search');find.type='search';find.placeholder='Поиск';find.setAttribute('aria-label','Поиск');
      const body=el('div');host.append(find);
      let trash;
      if(key==='widgets') {
        trash=el('input');trash.type='checkbox';const label=el('label',' Корзина');
        label.prepend(trash);host.append(label);
      }
      host.append(body);
      const render=()=>{
        body.replaceChildren();const term=find.value.trim().toLocaleLowerCase('ru');
        const matches=records.filter(r=>(!trash || Boolean(r.fields.hidden)===trash.checked) && (r.title+' '+Object.values(r.fields).join(' ')).toLocaleLowerCase('ru').includes(term));
        table(body,ctx.pageDef(key).columns || columns[key] || ['Название','Канал','Состояние'],matches.map(rec=>recordCells(key,rec,state,()=>{
          location.hash='record/'+rec.id;
        })));
      };
      find.addEventListener('input',render);trash?.addEventListener('change',render);render();
    };
    const id=Number(location.hash.match(/^#record\/(\d+)$/)?.[1]);
    const rec=records.find(r=>r.id===id);
    if(rec)detailPage(host,key,rec,state,ctx,()=>{location.hash='';}); else showList();
  }
  function report(host,key,state,ctx) {
    const events=state.events;
    if (key==='merge-users') {
      host.append(actionButton('duplicate-new',state,ctx));
      table(host,['Профиль-дубль','Email','Действие'],state.options.duplicates.map(r=>[r.title,r.email,actionButton('merge',state,ctx,{duplicate:r.id})]));
    } else if (key==='user-stat') {
      table(host,['Показатель','Количество'],Object.entries(state.metrics));
    } else if (key==='traffic') {
      host.append(actionButton('visit',state,ctx));
      const visits=events.filter(e=>['ad-visit','visit'].includes(e.action));
      const counts=new Map();
      visits.forEach(e=>counts.set(e.detail,(counts.get(e.detail)||0)+1));
      table(host,['Источник','Посещения'],[...counts]);
      if(visits.length)eventsTable(host,visits,state);
    } else if (key==='billing') {
      const paid=events.find(e=>e.action==='bill'); if(paid)host.append(el('p','Учебный период оплачен до '+paid.detail));
      host.append(actionButton('bill',state,ctx));eventsTable(host,events.filter(e=>e.action==='bill'),state);
    } else if (key==='notifications') {
      eventsTable(host,events.filter(e=>['staff-notify','partner-notify','reply','chat-invite'].includes(e.action)),state);
    } else if (key==='inbox') {
      host.append(actionButton('inbox-new',state,ctx),actionButton('message',state,ctx));
      if (state.options.confirmations.length) table(host,['Подтверждение регистрации','Действие'],
        state.options.confirmations.map(c=>[c.title,actionButton('confirm-email',state,ctx,{confirmation:c.id})]));
      eventsTable(host,events.filter(e=>['inbox-new','outbox','reply','callback'].includes(e.action)),state);
    }
  }
  function mount(block,key,mode,ctx) {
    const host=el('section','Загрузка…','wf-view');block.append(host);
    api().then(state=>{
      if(!host.isConnected)return;host.replaceChildren();
      if(mode==='records')recordsPage(host,key,state,ctx);
      else if(mode==='settings')settingsPage(host,key,state,ctx);
      else report(host,key,state,ctx);
    }).catch(err=>{host.textContent=err.message;host.setAttribute('role','alert');});
  }
  function tabEntries(host,key,ctx) {
    const actions=({surveys:['survey'],emails:['outbox'],assignments:['accept-answer','return-answer']})[key];
    if(!actions)return;
    const extras=el('section');host.append(extras);
    api().then(state=>{
      if(!extras.isConnected)return;
      const events=state.events.filter(e=>actions.includes(e.action));
      if(key==='surveys')extras.append(actionButton('survey',state,ctx));
      if(key==='emails')extras.append(actionButton('message',state,ctx));
      if (key==='assignments') {
        table(extras,['Урок','Ответ','Статус'],state.records.filter(r=>r.section==='answers').map(r=>[
          display(state,{kind:'ref',source:'lessons'},r.fields.lesson),r.fields.answer,events.find(e=>e.record_id===r.id)?.detail || 'На проверке']),'Ответов пока нет.');
      } else if (events.length) eventsTable(extras,events,state);
      else if (key==='surveys') extras.append(el('p','Ответов на анкеты пока нет.','local-note'));
    }).catch(err=>{extras.textContent=err.message;});
  }
  window.LocalOffice={mount, action:act, tabEntries, read:api, eventsTable, actionButton};
})();
