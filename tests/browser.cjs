const assert = require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {spawn}=require('node:child_process'),{once}=require('node:events'),readline=require('node:readline');
const {chromium}=require('playwright');
(async()=>{
 process.chdir(path.resolve(__dirname,'..'));
 const views=JSON.parse(fs.readFileSync('web/views.json','utf8')),temp=fs.mkdtempSync(path.join(os.tmpdir(),'gc-office-'));
 const srv=spawn(process.env.PYTHON || 'python',['server.py','--port','0','--db',path.join(temp,'cabinet.db')],{windowsHide:true,stdio:['ignore','pipe','ignore']});
 const finish=once(srv,'exit'), reader=readline.createInterface({input:srv.stdout});
 let browser,page;
 try {
  const [base]=await once(reader,'line');browser=await chromium.launch();
  page=await browser.newPage({viewport:{width:1440,height:960}});page.setDefaultTimeout(10000);
  const errors=[], external=[];
  page.on('pageerror',e=>{errors.push(String(e));console.error('Page error:',e.message);});
  page.on('request',r=>{if(/^https?:/.test(r.url())&&!r.url().startsWith(base))external.push(r.url())});
  page.on('response',r=>{if(r.status()>=500)console.error('Server error:',r.status(),new URL(r.url()).pathname);});
  const read=async()=>await (await page.request.get(base+'api/office')).json();
  const credentials=JSON.parse(fs.readFileSync(path.join(temp,'cabinet.accounts.json'),'utf8')).admin;
  const session=await page.request.post(base+'api/login',{data:{login:credentials.login,password:credentials.password}});
  assert.equal(session.status(),200);
  if(process.argv.includes('--roles-only')){
    await require('./roles.cjs')(browser,page,base,JSON.parse(fs.readFileSync(path.join(temp,'cabinet.accounts.json'),'utf8')));
    assert.deepEqual(errors,[]);return;
  }
  const cfg=await read();
  const section=page.locator('#section-body');
  const dialog=page.locator('dialog[open]');
  const names={}; let pages=0, records=0, settings=0, ops=0;
  async function fill(scope,fields,key) {
   for(const f of fields) {
    const ctl=scope.locator('[name="'+f.key+'"]');
    if(await ctl.isDisabled())continue;
    if(f.kind==='ref'){
     const options=await ctl.locator('option').evaluateAll(elements=>elements.filter(e=>e.value).map(e=>({id:e.value,title:e.textContent})));
     if(f.required&&options.length){
      let pick=options.find(o=>o.title.includes('QA '+f.source))||options.at(-1);
      if(f.source==='partners')pick=options.find(o=>o.title!=='a.petrov')||pick;
      await ctl.selectOption(pick.id);
     }
    } else if (f.kind==='select')await ctl.selectOption(f.options[0]);
    else if(f.kind==='date') await ctl.fill(f.key==='end'?'2030-12-31':'2025-01-01');
    else if(f.kind==='datetime-local') await ctl.fill('2027-01-03T11:15');
    else if(['positive','percent','price','money'].includes(f.kind))await ctl.fill('10');
    else if(f.kind==='url')await ctl.fill('https://example.test/receipt');
    else if(f.kind==='email')await ctl.fill('qa@example.test');
    else await ctl.fill(f.kind==='lines'?'Этап 1\nЭтап 2':f.key==='title'?'QA '+key:'Тест '+f.key);
   }
  }
  async function submit(scope,pathPart,buttonLabel){
   const [r]=await Promise.all([page.waitForResponse(r=>r.request().method()!=='GET'&&new URL(r.url()).pathname.includes(pathPart)),scope.getByRole('button',{name:buttonLabel,exact:true}).click()]);
   assert.equal(r.status(),200,pathPart+' '+await r.text());return await r.json();
  }
  for(const [key,p] of Object.entries(views.pages)){
   if(!p.office)continue;
   await page.goto(new URL(p.path,base).href); await page.waitForFunction(()=>{const h=document.querySelector('#section-body .wf-view');return h&&!h.textContent.includes('Загрузка…')});pages++;
   if(p.office==='records'){
    await section.getByRole('button',{name:cfg.definitions[key].button,exact:true}).click();
    await dialog.locator('[name=title]').fill('QA '+key);
    await fill(dialog,cfg.definitions[key].fields,key);
    const item=await submit(dialog,'/records/'+key,'Сохранить'); names[key]=item.id;
    await section.getByRole('button',{name:'QA '+key,exact:true}).click();await section.getByRole('button',{name:'Редактировать',exact:true}).click();
    await dialog.locator('[name=title]').fill('QA '+key+' updated');await submit(dialog,'/records/'+key,'Сохранить');
    await page.reload();await section.getByRole('heading',{name:'QA '+key+' updated',exact:true}).waitFor();records++;
   } else if(p.office==='settings'){
    await fill(section,cfg.settings[key],key);await submit(section,'/settings/'+key,'Сохранить');settings++;
   }
  }
  console.log('Office pages',pages,'created/edited/reloaded directories',records,'saved settings',settings);
  const goProfile=async()=>{await page.goto(base);await page.locator('.tabs [data-tab=profile][aria-current=page]').waitFor()};
  await goProfile();
  const consent=await page.request.patch(base+'api/profile',{data:{subscribe_status:'Все сообщения'}});
  assert.equal(consent.status(),200);
  for(const entry of views.actions){
   await page.locator('[data-action=actions]').click();await page.locator('#actions-menu').getByRole('button',{name:entry.title,exact:true}).click();
   await dialog.waitFor();
   if(entry.field){
    if(entry.field==='manager'&&entry.value===undefined)await dialog.locator('input').fill('QA менеджер');
    await submit(dialog,'/api/profile','Сохранить');
   }else{
    await fill(dialog,cfg.actions[entry.operation].fields,entry.operation);
    await submit(dialog,'/actions/'+entry.operation,'Запустить');
   }
   await dialog.waitFor({state:'hidden'});ops++;
  }
  const state=await read();assert.equal(state.balance,0);assert(state.events.some(e=>e.action==='callback'));assert(state.events.some(e=>e.action==='diploma'));assert.equal(state.options.coupons.filter(c=>c.used).length,1);
  await page.goto(new URL(views.pages['user-list'].path,base).href);
  await section.getByRole('button',{name:'Добавить пользователя'}).click();
  await dialog.locator('[name=name]').fill('Второй ученик');
  await dialog.locator('[name=email]').fill('second@example.test');
  await submit(dialog,'/actions/student-create','Запустить');
  await section.getByRole('link',{name:'Второй ученик',exact:true}).click();
  const student=Number(new URL(page.url()).pathname.split('/').pop());
  assert(student>1);
  const scope={headers:{'X-Local-User':String(student)}};
  assert.equal((await (await page.request.get(base+'api/profile',scope)).json()).profile.display_name,'Второй ученик');
  const sectionUrl=(key,hash='')=>{
    const url=new URL(views.pages[key].path,base);
    url.searchParams.set('local_user',student);url.hash=hash;return url.href;
  };
  await page.goto(sectionUrl('answers'));
  await section.getByRole('button',{name:cfg.definitions.answers.button}).click();
  await dialog.locator('[name=title]').fill('Ответ второго ученика');
  await fill(dialog,cfg.definitions.answers.fields,'second');
  names.answers=(await submit(dialog,'/records/answers','Сохранить')).id;
  let rowButtons=0;
  for(const [key,operations] of Object.entries(cfg.row_actions)){
   for(const op of operations){
    await page.goto(sectionUrl(key,'record/'+names[key]));
    await section.locator('[data-operation="'+op+'"]').click();
    await fill(dialog,cfg.actions[op].fields,op);
    await submit(dialog,'/actions/'+op,'Запустить');
    await dialog.waitFor({state:'hidden'});rowButtons++;
   }
  }
  await page.goto(sectionUrl('widgets'));
  await section.getByRole('checkbox',{name:'Корзина'}).check();
  await section.getByRole('button',{name:'QA widgets updated',exact:true}).click();
  await section.locator('[data-operation=widget-hide]').click();
  await submit(dialog,'/actions/widget-hide','Запустить');
  await dialog.waitFor({state:'hidden'});
  await page.goto(sectionUrl('merge-users'));
  await section.locator('[data-operation=duplicate-new]').click();
  await dialog.locator('[name=name]').fill('Тестовый дубль');
  await submit(dialog,'/actions/duplicate-new','Запустить');
  await section.locator('[data-operation=merge]').click();
  await submit(dialog,'/actions/merge','Запустить');
  await dialog.waitFor({state:'hidden'});
  for(const [key,operation] of [['billing','bill'],['traffic','visit'],['inbox','inbox-new']]){
   await page.goto(sectionUrl(key));
   await section.locator('[data-operation="'+operation+'"]').click();
   await fill(dialog,cfg.actions[operation].fields,key);
   await submit(dialog,'/actions/'+operation,'Запустить');
   await dialog.waitFor({state:'hidden'});
  }
  const personal=await (await page.request.get(base+'api/office',scope)).json();
  assert(personal.events.some(e=>e.action==='webinar-join'));
  assert(!personal.events.some(e=>e.action==='bonus-add'));
  assert(!personal.options.duplicates.length);
  assert(!state.records.some(r=>r.id===names.answers));
  await page.goto(new URL(views.tabs.tests.path.replace('{id}',String(student)),base).href);
  await section.getByRole('link',{name:'QA test-list updated'}).click();
  await section.getByRole('cell',{name:/Неверно|Верно/}).waitFor();
  await page.reload();await section.getByRole('cell',{name:/Неверно|Верно/}).waitFor();
  console.log('Record buttons',rowButtons,'plus restore, merge, billing, traffic, inbox and second student verified.');

  await page.goto(sectionUrl('courses'));
  await section.getByRole('button',{name:'Добавить тренинг'}).click();
  await dialog.locator('[name=title]').fill('Проверка учебного пути');
  const catalog=await submit(dialog,'/api/courses','Сохранить');
  const course=catalog.courses.find(c=>c.title==='Проверка учебного пути');
  await section.getByRole('link',{name:course.title,exact:true}).click();
  await section.getByRole('button',{name:'Добавить раздел'}).click();
  await dialog.locator('[name=title]').fill('Учебный раздел');
  await submit(dialog,'/modules','Сохранить');
  await section.getByRole('link',{name:'Учебный раздел'}).click();
  await section.getByRole('button',{name:'Добавить урок'}).click();
  await dialog.locator('[name=title]').fill('Практический урок');
  await dialog.locator('[name=body]').fill('Первый вариант');
  await dialog.locator('[name=is_stop]').selectOption('1');
  const saved=await submit(dialog,'/lessons','Сохранить');
  const lesson=saved.courses.find(c=>c.id===course.id).lessons[0];
  assert.equal(lesson.module_position,0);
  await section.getByRole('link',{name:'Практический урок'}).click();
  await section.getByRole('button',{name:'Редактировать урок'}).click();
  await dialog.locator('[name=body]').fill('Выполните упражнение');
  await submit(dialog,'/lessons/','Сохранить');
  await section.getByText('Выполните упражнение',{exact:true}).waitFor();
  await page.request.post(base+'api/office/actions/lesson-grant',{...scope,data:{fields:{lesson:lesson.id},request_id:require('node:crypto').randomUUID()}});
  const studentLesson=views.tabs.trainings.path.replace('{id}',String(student))+'#course/'+course.id+'/lesson/'+lesson.id;
  await page.goto(new URL(studentLesson,base).href);
  await section.getByRole('button',{name:'Отправить ответ'}).click();
  await dialog.locator('[name=answer]').fill('Упражнение выполнено');
  await submit(dialog,'/answer','Сохранить');
  await page.goto(new URL(views.tabs.assignments.path.replace('{id}',String(student)),base).href);
  await section.getByRole('cell',{name:'Упражнение выполнено'}).waitFor();

  await page.goto(sectionUrl('user-settings'));
  await section.locator('[name=confirmation]').selectOption('Включено');
  await submit(section,'/settings/user-settings','Сохранить');
  await page.goto(sectionUrl('lesson-signup'));
  await section.locator('[name=name]').fill('Тест подписки');
  await section.locator('[name=phone]').fill('+70000000000');
  await section.locator('[name=email]').fill('opt-in@example.test');
  await submit(section,'/school/lesson-signup','Перейти к урокам');
  await section.getByRole('button',{name:'Открыть тестовое письмо'}).click();
  await section.locator('[data-operation=confirm-email]').click();
  await submit(dialog,'/actions/confirm-email','Запустить');
  await page.goto(sectionUrl('user-list'));
  await section.getByRole('link',{name:'Тест подписки'}).waitFor();
  console.log('Browser passed lesson editing in a module, student submission, and local email confirmation.');
  await require('./roles.cjs')(browser,page,base,JSON.parse(fs.readFileSync(path.join(temp,'cabinet.accounts.json'),'utf8')));
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  console.log('Profile actions submitted',ops,'no JS exceptions and no external requests.');
 } catch(error) {
   if(page)console.error('Page at failure:',page.url(),(await page.locator('body').innerText({timeout:2000}).catch(()=>'' )).slice(0,1400));
   throw error;
 } finally {if(browser)await browser.close();reader.close();srv.kill();await finish;fs.rmSync(temp,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
