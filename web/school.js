(() => {
  'use strict';

  const pages = [
    {id: 4434795, title: 'Запись на аттестацию', path: '/certification', key: 'certification'},
    {id: 4267671, title: 'Профиль пользователя', path: '/lsp/profile', key: 'school-profile'},
    {id: 3635815, title: 'ф', path: '/page0', key: 'lesson-signup'}
  ];

  function element(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  function pageLink(page, text, ctx) {
    const link = element('a', 'view-link', text);
    link.href = page.path;
    link.addEventListener('click', event => {
      if (event.button || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      ctx.go('page', page.key);
    });
    return link;
  }

  function renderRegistry(host, ctx) {
    host.append(element('h1', 'school-registry-title', 'Управление сайтом'));
    const tabs = element('nav', 'school-admin-tabs');
    tabs.setAttribute('aria-label', 'Управление сайтом');
    [
      'Страницы', 'Блог', 'Настройки', 'Оформление аккаунта', 'Настройки меню',
      'Страница оплаты', 'Реклама со сквозной аналитикой'
    ].forEach((title,index) => {
      const targets = ['site-pages','blog','site-settings','appearance','site-menu','checkout','ads'];
      const tab = index ? pageLink({path:'/local/'+targets[index],key:targets[index]}, title, ctx) : element('span','active',title);
      if (index && targets[index] === 'ads') tab.href = '/chtm/app/gcads';
      if (!index) tab.setAttribute('aria-current', 'page');
      tabs.append(tab);
    });
    host.append(tabs, element('h2', 'school-tree-title', 'Дерево сайта'));
    const layout = element('div', 'school-tree-layout');
    const folders = element('nav', 'school-tree-folders');
    folders.setAttribute('aria-label', 'Папки сайта');
    const scroll = element('div', 'table-scroll');
    const table = element('table', 'gc-table school-pages-table');
    const headings = table.createTHead().insertRow();
    for (const label of ['ID','Название','Местоположение','Адрес','Теги','Og Image','Индексация','Опубликовано']) {
      const th = element('th', '', label);
      th.scope = 'col';
      headings.append(th);
    }
    const body = table.createTBody();
    const folderNames = ['Все страницы', 'Страницы без папки', 'Системные страницы'];
    function selectFolder(index) {
      Array.from(folders.children).forEach((button,n) => {
        button.setAttribute('aria-pressed', String(n === index));
        button.classList.toggle('selected', n === index);
      });
      body.textContent = '';
      if (index === 2) {
        const cell = body.insertRow().insertCell();
        cell.colSpan = 8;
        cell.textContent = 'В локальном наборе системных страниц нет.';
        return;
      }
      for (const page of pages) {
        const row = body.insertRow();
        row.insertCell().textContent = String(page.id);
        row.insertCell().append(pageLink(page, page.title, ctx));
        row.insertCell().textContent = '-- страница без папки --';
        row.insertCell().append(pageLink(page, page.path, ctx));
        row.insertCell().textContent = 'нет тегов';
        row.insertCell().textContent = '-';
        row.insertCell();
        row.insertCell();
      }
    }
    folderNames.forEach((name,index) => {
      const button = element('button', 'school-folder', name);
      button.type = 'button';
      button.addEventListener('click', () => selectFolder(index));
      folders.append(button);
    });
    selectFolder(0);
    scroll.append(table);
    layout.append(folders,scroll);
    host.append(layout);
  }

  function inputField(type, name, placeholder) {
    const field = element('input', 'school-field');
    field.type = type;
    field.name = name;
    field.required = true;
    field.placeholder = placeholder;
    field.setAttribute('aria-label', placeholder);
    field.autocomplete = ({email:'email',name:'given-name',phone:'tel'})[name];
    return field;
  }

  function formFrame(host, title) {
    host.replaceChildren();
    const form = element('form', 'school-form');
    const heading = element('h1', 'school-form-title', title);
    const message = element('p', 'school-message');
    message.setAttribute('role','status');
    message.setAttribute('aria-live','polite');
    host.append(form);
    form.append(heading);
    return {form,message};
  }

  async function request(path, data) {
    const options = data === undefined ? {} : {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(data)
    };
    const response = await window.localFetch(path, {...options, credentials:'same-origin'});
    const value = await response.json();
    if (!response.ok) {
      const error = new Error(value.error || 'Не удалось сохранить запись.');
      error.slots = value.slots;
      throw error;
    }
    return value;
  }

  function setMessage(message,text,error = false) {
    message.textContent = text;
    message.classList.toggle('error',error);
  }

  function seatCount(n) {
    const ten = n % 10, hundred = n % 100;
    if (hundred < 11 || hundred > 14) {
      if (ten === 1) return n + ' место';
      if (ten >= 2 && ten <= 4) return n + ' места';
    }
    return n + ' мест';
  }

  function renderCertification(host) {
    const {form,message} = formFrame(host,'Запись на итоговую аттестацию: 16.00 -  19.00 (мск)');
    const email = inputField('email','email','Введите ваш эл. адрес');
    const options = element('fieldset','school-slots');
    const submit = element('button','school-submit certification','Записаться');
    submit.type = 'submit';
    submit.disabled = true;
    form.append(email,options,submit,message);
    let slots = [];
    let pending = false;
    function renderSlots(updated) {
      const checked = options.querySelector('input:checked');
      const selected = checked ? checked.value : '';
      slots = updated || [];
      options.textContent = '';
      options.append(element('legend','school-sr-only','Дата аттестации'));
      for (const slot of slots) {
        const label = element('label','school-slot');
        const radio = element('input');
        radio.type = 'radio';
        radio.name = 'slot';
        radio.value = String(slot.id);
        radio.required = true;
        radio.disabled = slot.remaining <= 0;
        radio.checked = !radio.disabled && radio.value === selected;
        const words = element('span');
        words.append(element('span','slot-name','Запись на аттестацию ' + slot.label),
          element('span','slot-places',slot.remaining > 0 ? 'Осталось ' + seatCount(slot.remaining) : 'Мест нет'));
        label.append(radio,words);
        options.append(label);
      }
      submit.disabled = pending || !slots.some(slot => slot.remaining > 0);
    }
    async function load() {
      try { renderSlots((await request('/api/school')).slots); }
      catch (error) { setMessage(message,error.message,true); }
    }
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (pending) return;
      const checked = options.querySelector('input:checked');
      if (!checked) return;
      const selected = slots.find(slot => String(slot.id) === checked.value);
      if (!selected || selected.remaining < 1) return;
      pending = true;
      submit.disabled = true;
      try {
        const result = await request('/api/school/certification',{slot_id:selected.id,email:email.value.trim()});
        renderSlots(result.slots);
        setMessage(message, result.already_registered
          ? 'Вы уже записаны на эту дату на этом компьютере.'
          : 'Запись сохранена на этом компьютере.');
      } catch (error) {
        if (error.slots) renderSlots(error.slots);
        setMessage(message,error.message,true);
      } finally {
        pending = false;
        submit.disabled = !slots.some(slot => slot.remaining > 0);
      }
    });
    load();
  }

  function renderLessonSignup(host, ctx) {
    const {form,message} = formFrame(host,'Заполните данные');
    const email = inputField('email','email','Введите ваш эл. адрес');
    const name = inputField('text','name','Введите ваше имя');
    const phone = inputField('tel','phone','Введите ваш телефон');
    const submit = element('button','school-submit lesson','Перейти к урокам');
    submit.type = 'submit';
    form.append(email,name,phone,submit,message);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      try {
        const result = await request('/api/school/lesson-signup',{email:email.value.trim(),name:name.value.trim(),phone:phone.value.trim()});
        if (result.pending_confirmation && host.isConnected) {
          setMessage(message,'Для доступа к урокам подтвердите адрес в локальном тестовом почтовом ящике. ');
          if(ctx.publicForm){setMessage(message,'Заявка принята. Подтверждение находится в тестовом почтовом ящике школы.');return;}
          const inbox = element('button','view-link','Открыть тестовое письмо');
          inbox.type = 'button';
          inbox.addEventListener('click',()=>ctx.go('page','inbox'));
          message.append(inbox);
          return;
        }
        if (host.isConnected) {
          ctx.go('page','courses');
          ctx.notify('Запись сохранена на этом компьютере.');
        }
      } catch (error) {
        setMessage(message,error.message,true);
      } finally {
        submit.disabled = false;
      }
    });
  }

  function renderProfile(host, profile) {
    host.replaceChildren();
    const panel = element('section','school-public-profile');
    const svgNS = 'http://www.w3.org/2000/svg';
    const portrait = document.createElementNS(svgNS,'svg');
    portrait.setAttribute('class','school-avatar');
    portrait.setAttribute('aria-hidden','true');
    const use = document.createElementNS(svgNS,'use');
    use.setAttribute('href','#i-person');
    portrait.append(use);
    const details = element('div','school-profile-info');
    details.append(element('h1','',profile.display_name));
    const place = [profile.city, profile.country].filter(Boolean).join(', ');
    if (place) details.append(element('p','','Откуда: ' + place));
    const registered = new Date(profile.registered_at * 1000);
    if (Number.isFinite(registered.getTime())) {
      const date = new Intl.DateTimeFormat('ru-RU', {day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(registered);
      details.append(element('p','','Регистрация: ' + date));
    }
    panel.append(portrait,details);
    host.append(panel);
  }

  window.LocalSchool = {
    mount(host, kind, key, ctx) {
      if (kind !== 'page') return false;
      switch (key) {
        case 'site-pages': renderRegistry(host,ctx); break;
        case 'certification': renderCertification(host); break;
        case 'lesson-signup': renderLessonSignup(host,ctx); break;
        case 'school-profile': renderProfile(host,ctx.profile); break;
        default: return false;
      }
      if (key !== 'site-pages') {
        const site = ctx.snapshot.school_settings?.['site-settings'];
        if (site?.title) document.title = site.title + ' · ' + document.title;
        const menu = ctx.snapshot.school_settings?.['site-menu'];
        if (menu?.title) {
          const target = {'Тренинги':'courses','Витрина курсов':'showcase','Чаты':'chats'}[menu.target];
          if (target) host.append(pageLink({path:ctx.pagePath(target),key:target},menu.title,ctx));
        }
      }
      return true;
    }
  };
})();
