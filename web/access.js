(() => {
  'use strict';
  const {el,button,link,select,input,field,api,form}=window.CabinetControls;
  const content=document.querySelector('#role-content'),nav=document.querySelector('#role-nav');
  const roles={student:'Ученик',manager:'Менеджер',admin:'Администратор'};
  const say=message=>{document.querySelector('#role-status').textContent=message;};
  const go=url=>location.replace(url);
  const title=name=>{content.replaceChildren(el('h1',name));document.title=name+' · Локальная школа';say('');};
  function login() {
    title('Вход в школу');
    const email=input('email'),password=input('password');
    email.name='login';password.name='password';email.required=password.required=true;
    email.autocomplete='username';password.autocomplete='current-password';
    const f=form('Войти',async()=>{
      await api('/api/login','POST',{login:email.value,password:password.value});
      const a=await api('/api/session');
      if(a.role==='admin' && !['/login','/learn','/desk','/access.html'].includes(location.pathname))location.reload();
      else go(({admin:'/',student:'/learn',manager:'/desk'})[a.role]);
    },say);
    f.prepend(field('Электронная почта',email),field('Пароль',password));
    content.append(f);email.focus();
  }
  async function student() {
    title('Мои тренинги');
    const data=await api('/api/learn');
    for(const c of data.courses){
      const section=el('section',null,'catalog-course');section.append(el('h2',c.title));
      for(const l of c.lessons){
        const d=el('details');d.append(el('summary',l.title));
        if(l.available){
          const answer=el('textarea',null,'dialog-input');answer.required=true;answer.maxLength=10000;
          const requestId=crypto.randomUUID();
          const f=form('Отправить ответ',async()=>{
            await api('/api/lessons/'+l.id+'/answer','POST',{answer:answer.value,request_id:requestId});
            await student();say('Ответ передан на проверку.');
          },say);
          f.prepend(field('Ответ на задание',answer));
          d.append(el('p',l.body,'catalog-prose'),f);
        }else d.append(el('p','Сначала пройдите предыдущий стоп-урок.'));
        section.append(d);
      }
      content.append(section);
    }
    if(!data.courses.length)content.append(el('p','Доступных тренингов пока нет.'));
    if(data.answers.length)content.append(el('h2','Мои ответы'));
    data.answers.forEach(a=>content.append(el('p',a.title+' · '+a.status+' — '+a.answer)));
  }
  async function manager() {
    title('Задачи и процессы');
    const data=await api('/api/desk');
    const can=right=>data.permissions.includes(right);
    if(can('users.view') && data.users.length){
      const person=select(data.users.map(u=>[u.id,u.display_name])),panel=el('section');
      const path=()=>'/api/desk/users/'+person.value;
      person.addEventListener('change',()=>panel.replaceChildren());
      content.append(el('h2','Ученики'),field('Список учеников',person));
      if(can('users.card'))content.append(button('Карточка ученика',async()=>{
        const url=path();
        try{
          const user=await api(url+'/card');
          if(url===path())panel.replaceChildren(el('h3',user.display_name),el('p',user.email),el('p',user.phone));
        }catch(e){say(e.message);}
      }));
      if(can('users.groups'))content.append(button('Группы ученика',async()=>{
        const url=path();
        try{
          const {groups}=await api(url+'/groups');
          if(url!==path())return;
          const group=select(groups.map(g=>[g.id,g.name])),member=input('checkbox');
          const sync=()=>{member.checked=Boolean(groups.find(g=>g.id===Number(group.value))?.member);};
          group.addEventListener('change',sync);sync();
          const f=form('Сохранить участие',async()=>{
            const id=Number(group.value),value=member.checked;
            await api(url+'/groups/'+id,'PUT',{member:value});
            groups.find(g=>g.id===id).member=value;say('Участие в группе сохранено.');
          },say);
          f.prepend(field('Группа ученика',group),field('Состоит в группе',member));panel.replaceChildren(f);
        }catch(e){say(e.message);}
      }));
      content.append(panel);
    }
    const enabled=data.processes.filter(p=>p.published);
    if(can('processes.run') && enabled.length && data.users.length){
      const person=select(data.users.map(u=>[u.id,u.display_name]));
      const process=select(enabled.map(p=>[p.id,p.title]));
      const obj=window.CabinetControls.objectPicker(person,()=>data.processes.find(p=>p.id===Number(process.value)).object_type,say);
      process.addEventListener('change',obj.refresh);
      let key=crypto.randomUUID();
      const f=form('Запустить процесс',async()=>{
        const run=await api('/api/processes/'+process.value+'/run','POST',{user_id:Number(person.value),request_id:key,...obj.value()});
        key=crypto.randomUUID();await manager();say('Запуск №'+run.id+' · '+runState(run.status));
      },say);
      f.addEventListener('change',()=>{key=crypto.randomUUID();});
      f.prepend(field('Процесс',process),field('Ученик',person),obj.label);content.append(f);
    }
    if((can('processes.design')||can('processes.history')) && data.processes.length){
      const choice=select(data.processes.map(p=>[p.id,p.title]));
      const panel=el('section');
      choice.addEventListener('change',()=>panel.replaceChildren());
      content.append(field('Схема процесса',choice));
      if(can('processes.design'))content.append(button('Конструктор процесса',async()=>{
        try{
          const state=await api('/api/desk/designer');
          await window.ProcessBuilder.editor(panel,{id:Number(choice.value)},state,{profile:{id:data.users[0]?.id}});
        }catch(e){say(e.message);}
      }));
      if(can('processes.history'))content.append(button('История запусков',async()=>{
        try{
          const result=await api('/api/processes/'+choice.value+'/runs');
          panel.replaceChildren(...result.runs.map(r=>window.ProcessBuilder.history(r,data.users,can('processes.stop'),say)));
          if(!result.runs.length)panel.append(el('p','Запусков пока нет.'));
        }catch(e){say(e.message);}
      }));
      content.append(panel);
    }
    if(!data.permissions.length)content.append(el('p','Доступ к рабочим разделам ещё не назначен.'));
    if(!can('tasks.view'))return;
    content.append(el('h2','Задачи'));
    if(!data.tasks.length)content.append(el('p','Задач пока нет.'));
    for(const t of data.tasks){
      if(!can('tasks.edit')){
        content.append(el('h3',t.title),el('p',t.display_name+' · '+t.status));
        continue;
      }
      const st=select(['В очереди','В работе','Готова'].map(s=>[s,s]),t.status);
      const f=form('Сохранить',async()=>{
        await api('/api/desk/tasks/'+t.id,'PATCH',{status:st.value});say('Статус задачи сохранён.');
      },say);
      f.prepend(el('h3',t.title),el('p',t.display_name),field('Статус',st));content.append(f);
    }
  }
  function runState(s){return ({done:'завершён',waiting:'ожидает',failed:'ошибка',running:'выполняется'})[s]||s;}
  async function accounts(){
    title('Учётные записи');
    const [list,desk]=await Promise.all([api('/api/accounts'),api('/api/desk')]);
    const email=input('email'),pw=input('password'),role=select(Object.entries(roles),'student'),person=select(desk.users.map(u=>[u.id,u.display_name]));
    email.required=pw.required=true;pw.minLength=10;pw.autocomplete='new-password';
    const personField=field('Карточка ученика',person);
    role.addEventListener('change',()=>{personField.hidden=role.value!=='student';});
    const f=form('Сохранить учётную запись',async()=>{
      const values={login:email.value,password:pw.value,role:role.value};
      if(role.value==='student')values.user_id=Number(person.value);
      await api('/api/accounts','POST',values);await accounts();say('Учётная запись сохранена.');
    },say);
    f.prepend(field('Email',email),field('Новый пароль',pw),field('Роль',role),personField);
    content.append(f,el('h2','Пользователи с доступом'));
    list.accounts.forEach(a=>{
      if(a.role!=='manager'){content.append(el('p',a.login+' · '+roles[a.role]));return;}
      const card=el('details'),checks=new Map();
      card.append(el('summary',a.login+' · '+roles[a.role]+' · Права'));
      const editor=form('Сохранить права',async()=>{
        const permissions=[...checks].filter(([,box])=>box.checked).map(([key])=>key);
        const saved=await api('/api/accounts/'+a.id+'/permissions','PUT',{permissions,version:a.permissions_version});
        a.permissions_version=saved.version;say('Права сохранены для '+a.login+'.');
      },say);
      for(const [key,label] of Object.entries(list.permissions)){
        const box=input('checkbox');box.checked=a.permissions.includes(key);checks.set(key,box);
        box.addEventListener('change',()=>{
          const dependency=list.requires[key];
          if(box.checked && dependency)checks.get(dependency).checked=true;
          if(!box.checked)for(const [other,needs] of Object.entries(list.requires)){
            if(needs===key)checks.get(other).checked=false;
          }
        });
        editor.insertBefore(field(label,box),editor.lastElementChild);
      }
      card.append(editor);content.append(card);
    });
  }
  async function start(){
    let a;
    try{a=await api('/api/session');}catch(e){if(e.status!==401)throw e;}
    if(['/certification','/page0'].includes(location.pathname)){
      window.localFetch=window.fetch.bind(window);
      nav.append(link('Войти в школу','/login'));
      window.LocalSchool.mount(content,'page',location.pathname==='/page0'?'lesson-signup':'certification',{
        snapshot:{},publicForm:true,go:()=>go(a?'/learn':'/login'),notify:say});
      return;
    }
    if(!a){login();return;}
    nav.append(el('span',roles[a.role]+' · '+a.login+' '));
    if(a.role==='admin')nav.append(link('Кабинет администратора','/'),document.createTextNode(' · '),link('Учётные записи','/accounts'));
    nav.append(button('Выйти',async()=>{try{await api('/api/logout','POST',{});go('/login');}catch(e){say(e.message);}}));
    if(a.role==='student')await student();
    else if(a.role==='manager'||location.pathname==='/desk')await manager();
    else if(location.pathname==='/accounts')await accounts();
    else go('/');
  }
  start().catch(e=>say(e.message));
})();
