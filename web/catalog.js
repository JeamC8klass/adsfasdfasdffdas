/* Каталог курсов, заказы и доступ к курсам в локальном кабинете. */
(() => {
  'use strict';

  const element = (tag, text, css) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (css) el.className = css;
    return el;
  };

  function button(title, onClick, primary = false) {
    const el = element('button', title, primary ? 'btn btn-blue' : 'btn');
    el.type = 'button';
    el.addEventListener('click', onClick);
    return el;
  }

  function table(labels, rows, empty) {
    const wrapper = element('div', null, 'table-scroll');
    const t = element('table', null, 'gc-table');
    const head = t.createTHead().insertRow();
    for (const label of labels) {
      const th = element('th', label);
      th.scope = 'col';
      head.append(th);
    }
    const body = t.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      for (const value of row) {
        const td = tr.insertCell();
        if (value instanceof Node) td.append(value);
        else td.textContent = value ?? '';
      }
    }
    if (!rows.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = labels.length;
      cell.textContent = empty || 'Записей нет';
    }
    wrapper.append(t);
    return wrapper;
  }

  async function request(path, method = 'GET', values) {
    const options = {method};
    if (values !== undefined) {
      options.headers = {'Content-Type':'application/json'};
      options.body = JSON.stringify(values);
    }
    const response = await window.localFetch(path, options);
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'Ошибка при сохранении');
    return result;
  }

  function editor(title, fields, save) {
    const dialog = element('dialog', null, 'gc-dialog catalog-dialog');
    dialog.setAttribute('aria-label',title);
    const form = element('form',null,'dialog-form');
    form.append(element('h3',title));
    for (const f of fields) {
      const label = element('label',f.label);
      const input = element(f.options ? 'select' : f.multiline ? 'textarea' : 'input',null,'dialog-input');
      input.name = f.name;
      if (f.options) {
        for (const [value, name] of f.options) input.add(new Option(name,String(value)));
      } else if (!f.multiline) {
        input.type = f.type || 'text';
        if (f.min != null) input.min = f.min;
        if (f.step) input.step = f.step;
      }
      if (f.maxLength) input.maxLength = f.maxLength;
      input.required = !!f.required;
      if (f.value !== undefined) input.value = String(f.value);
      label.append(input); form.append(label);
    }
    const error = element('p',null,'local-error'); error.setAttribute('role','alert');
    const foot = element('div',null,'catalog-toolbar');
    const submit = element('button','Сохранить','btn btn-blue'); submit.type = 'submit';
    foot.append(submit, button('Отмена', () => dialog.close()));
    form.append(error,foot);
    dialog.append(form); document.body.append(dialog);
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    form.addEventListener('submit',async e => {
      e.preventDefault();
      submit.disabled = true; error.textContent = '';
      try { await save(Object.fromEntries(new FormData(form))); dialog.close(); }
      catch (e) { error.textContent = e.message; submit.disabled = false; }
    });
    dialog.showModal();
  }

  function mount(host, kind, key, context) {
    const enrolled = kind === 'tab' && key === 'trainings';
    const pages = ['courses','products','orders','my-purchases','deals-board','sales-stat'];
    if (!enrolled && !(kind === 'page' && pages.includes(key))) return false;

    const area = element('div', 'Загрузка…', 'catalog-body');
    host.append(area);
    let data;
    function go(fragment) {
      history.pushState(null,'',location.pathname + location.search + fragment);
      render();
    }
    function link(text, fragment) {
      const a = element('a', text, 'view-link');
      a.href = location.pathname + location.search + fragment;
      a.addEventListener('click', e => {
        if (e.metaKey||e.ctrlKey||e.shiftKey||e.altKey) return;
        e.preventDefault(); go(fragment);
      });
      return a;
    }
    function save(path, values, method = 'POST') {
      return request(path, method, values).then(async result => {
        data = result;
        await context.refresh();
        render();
      });
    }
    function currency(minor) {
      return new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB'}).format(minor/100);
    }
    const titleField = {name:'title',label:'Название',required:true,maxLength:512};

    function courseIndex() {
      const add = button('Добавить тренинг', () => editor('Новый тренинг',[titleField],v => save('/api/courses', v)), true);
      if (!enrolled) area.append(add);
      const list = element('div',null,'catalog-course-list');
      const access = new Set(data.purchases.filter(p=>p.active).map(p=>p.course_id));
      const courses = enrolled ? data.courses.filter(c=>access.has(c.id) || c.lessons.some(l=>l.manual)) : data.courses;
      if (enrolled) {
        const summary = element('p','Доступных тренингов: '+courses.length,'view-text');
        area.append(summary,table(['Тренинг','Комментарии','Доступ к урокам'],courses.map(course=>[
          link(course.title,'#course/'+course.id),'0',String(access.has(course.id) ? course.lessons.length : course.lessons.filter(l=>l.manual).length)
        ]),'Доступных тренингов пока нет.'));
        return;
      }
      for (const course of courses) {
        const row = element('div',null,'catalog-course');
        row.append(link(course.title,'#course/'+course.id));
        const detail = [course.modules.length ? 'Разделов: '+course.modules.length : '',course.lessons.length ? 'Локальных уроков: '+course.lessons.length : ''].filter(Boolean);
        if (detail.length) row.append(element('small',detail.join(' · ')));
        list.append(row);
      }
      area.append(list);
    }

    function courseView(course, lessonId, moduleIndex) {
      area.append(link('← Список тренингов',''),element('h3',course.title));
      const courseRoute = '#course/'+course.id;
      const blocked = lesson => enrolled && !lesson.manual && course.lessons.some(previous =>
        previous.id < lesson.id && previous.is_stop && !previous.skip_stop && !previous.passed);
      const lessonForm=(lesson,position)=>{
        const fields=[{...titleField,value:lesson?.title || ''},{name:'body',label:'Материал урока',multiline:true,maxLength:30000,value:lesson?.body || ''},
          {name:'is_stop',label:'Стоп-урок',options:[['0','Нет'],['1','Да']],value:lesson?.is_stop || 0},
          {name:'module_position',label:'Раздел',options:[['','Без раздела'],...course.modules.map((m,i)=>[i,m])],value:position ?? ''}];
        editor(lesson?'Редактировать урок':'Новый урок',fields,v=>save('/api/courses/'+course.id+'/lessons'+(lesson?'/'+lesson.id:''),
          {...v,is_stop:v.is_stop==='1',module_position:v.module_position===''?null:Number(v.module_position),version:lesson?.version},lesson?'PATCH':'POST'));
      };
      if (lessonId) {
        const lesson = course.lessons.find(l=>l.id===lessonId);
        area.append(link('Содержание',courseRoute),element('h4',lesson?.title || 'Урок не найден'));
        if (lesson) {
          area.append(element('p',blocked(lesson) ? 'Сначала пройдите предыдущий стоп-урок.' : lesson.body || 'Материал урока пока пуст.','catalog-prose'));
          if (!enrolled) area.append(button('Редактировать урок',()=>lessonForm(lesson,lesson.module_position)));
          else if (!blocked(lesson)) area.append(button('Отправить ответ',()=>{
            const token=crypto.randomUUID();
            editor('Ответ на задание',[{name:'answer',label:'Ответ',multiline:true,required:true,maxLength:10000}],
              values=>save('/api/lessons/'+lesson.id+'/answer',{...values,request_id:token}).then(()=>context.notify('Ответ передан на проверку.')));
          }));
        }
        return;
      }
      if (moduleIndex !== undefined) {
        area.append(link('Содержание',courseRoute),element('h4',course.modules[moduleIndex] || 'Раздел не найден'));
        if (course.modules[moduleIndex] === undefined) return;
      }
      if (!enrolled) {
        area.append(button('Добавить урок',()=>lessonForm(null,moduleIndex),true));
        if (moduleIndex===undefined) area.append(button('Добавить раздел',()=>editor('Новый раздел',[titleField],
          v=>save('/api/courses/'+course.id+'/modules',v))));
      }
      const contents=element('div',null,'catalog-course-list');
      if (moduleIndex === undefined) course.modules.forEach((m,i)=>{const row=element('div',null,'catalog-course');row.append(link(m,courseRoute+'/module/'+i));contents.append(row);});
      const lessons = course.lessons.filter(l=>moduleIndex===undefined ? l.module_position==null || !course.modules.length : l.module_position===moduleIndex);
      for(const lesson of lessons){const row=element('div',null,'catalog-course');row.append(link(lesson.title,courseRoute+'/lesson/'+lesson.id));contents.append(row);}
      if (!contents.childElementCount) contents.append(element('p','В тренинге пока нет уроков.'));
      area.append(contents);
    }

    function products() {
      area.append(button('Добавить продукт',()=>editor('Новый продукт',[
        titleField,{name:'description',label:'Описание',multiline:true,maxLength:10000},
        {name:'course_id',label:'Тренинг',options:[['','Без привязки'],...data.courses.map(c=>[c.id,c.title])]}
      ],v=>save('/api/products',{...v,course_id:v.course_id ? Number(v.course_id) : null})),true));
      area.append(table(['ID','Теги','Название продукта','Описание','Актуальность'],
        data.products.map(p=>[p.id,'',p.title,p.description,'Актуален'])));
    }
    function newOrder() {
      editor('Создать заказ',[
        {name:'product_id',label:'Продукт',required:true,options:data.products.map(p=>[p.id,p.title])},
        {name:'amount',label:'Стоимость, руб.',required:true,type:'number',step:'0.01',min:0,value:0}
      ],v=>save('/api/orders',{product_id:Number(v.product_id),amount_minor:Math.round(Number(v.amount)*100)}));
    }
    function statusControl(order) {
      const change = button(order.status,()=>editor('Заказ № '+order.number,[{
        name:'status',label:'Статус',value:order.status,options:['Новый','Завершен','Отменен'].map(s=>[s,s])
      }],v=>save('/api/orders/'+order.id,v,'PATCH')));
      change.setAttribute('aria-label','Изменить статус заказа № '+order.number);
      return change;
    }
    function orders() {
      area.append(button('Создать заказ',newOrder,true));
      if (key==='deals-board') {
        const board=element('div',null,'catalog-board');
        for(const status of ['Новый','Завершен','Отменен']){
          const column=element('section',null,'catalog-lane');
          column.append(element('h3',status));
          for(const o of data.orders.filter(o=>o.status===status)){
            const card=element('article',null,'catalog-ticket');
            card.append(element('b','№ '+o.number),element('p',o.title),element('p',currency(o.amount_minor)),statusControl(o));
            column.append(card);
          }
          board.append(column);
        }
        area.append(board);return;
      }
      area.append(table(['№','Дата создания','Клиент','Состав заказа','Статус','Стоимость','Партнер','Менеджер','Теги'],
        data.orders.map(o=>[o.number,new Date(o.created_at*1000).toLocaleDateString('ru-RU'),o.customer,o.title,statusControl(o),currency(o.amount_minor),'','',''])));
    }
    function render() {
      area.replaceChildren();
      if (enrolled || key==='courses') {
        const target=location.hash.match(/^#course\/(\d+)(?:\/(lesson|module)\/(\d+))?$/);
        let course=target && data.courses.find(c=>c.id===Number(target[1]));
        if (enrolled && course && !data.purchases.some(p=>p.active&&p.course_id===course.id)) {
          const lessons = course.lessons.filter(l=>l.manual);
          course = lessons.length ? {...course, lessons, modules:[]} : null;
        }
        if(course) courseView(course,target[2]==='lesson' ? Number(target[3]) : null,target[2]==='module' ? Number(target[3]) : undefined);
        else courseIndex();
      } else if (key==='products') products();
      else if (key==='orders'||key==='deals-board') orders();
      else if (key==='sales-stat') {
        area.append(table(['Статус','Заказов','Стоимость'],['Новый','Завершен','Отменен'].map(s=>{
          const matches=data.orders.filter(o=>o.status===s);
          return [s,matches.length,currency(matches.reduce((a,o)=>a+o.amount_minor,0))];
        })));
      } else {
        area.append(table(['№','Продукт','Начало доступа','Статус'],data.purchases.map(p=>[
          p.id,p.title,new Date(p.starts_at*1000).toLocaleDateString('ru-RU'),p.active?'Активна':'Отключена'
        ]),'Покупок пока нет.'));
      }
    }
    request('/api/catalog').then(result=>{data=result;render();}).catch(err=>area.replaceChildren(element('p',err.message,'local-error')));
    return true;
  }
  window.LocalCatalog = {mount};
})();
