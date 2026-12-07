const assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');

module.exports=async function verifyRoles(browser,admin,base,credentials) {
  const rolePage=async key=>{
    const context=await browser.newContext();
    const page=await context.newPage();page.setDefaultTimeout(5000);
    await page.goto(base+'login');
    await page.getByLabel('Электронная почта').fill(credentials[key].login);
    await page.getByLabel('Пароль',{exact:true}).fill(credentials[key].password);
    await page.getByRole('button',{name:'Войти',exact:true}).click();
    await page.getByRole('button',{name:'Выйти',exact:true}).waitFor();
    return page;
  };
  const a=await rolePage('student-a'),b=await rolePage('student-b');
  for(const [page,mine,other] of [[a,1,2],[b,2,1]]){
    await page.getByRole('heading',{name:'Практикум '+mine,exact:true}).waitFor();
    assert.equal(await page.getByText('Практикум '+other,{exact:true}).count(),0);
    assert.equal((await page.request.get(base+'api/office')).status(),403);
    await page.getByText('Вводное занятие '+mine,{exact:true}).click();
    await page.getByText('Материал тестового практикума '+mine,{exact:true}).waitFor();
  }
  await a.getByLabel('Ответ на задание').fill('Личный ответ ученика А');
  await a.getByRole('button',{name:'Отправить ответ'}).click();
  await a.getByText(/Личный ответ ученика А/).waitFor();
  await b.reload();
  await b.getByRole('heading',{name:'Мои тренинги'}).waitFor();
  assert.equal(await b.getByText(/Личный ответ ученика А/).count(),0);

  const created=await admin.request.post(base+'api/office/records/processes',{data:{title:'Проверка конструктора',
    fields:{step:'Создать задачу',body:'Старт'},request_id:randomUUID()}});
  assert.equal(created.status(),200);
  const pid=(await created.json()).id;
  await admin.goto(base+'pl/tasks/mission/index#record/'+pid);
  await admin.getByRole('button',{name:'Конструктор процесса'}).click();
  await admin.getByLabel('Текст операции',{exact:true}).fill('Проверить практикум ученика');
  await admin.getByLabel('Новый блок',{exact:true}).selectOption('condition');
  await admin.getByRole('button',{name:'Добавить блок',exact:true}).click();
  await admin.getByLabel('Новый блок',{exact:true}).selectOption('message');
  await admin.getByLabel('Вставить в ветвь').selectOption('no');
  await admin.getByRole('button',{name:'Добавить блок',exact:true}).click();
  await admin.getByLabel('Текст операции',{exact:true}).fill('Получен ответ на практикум');
  await admin.getByLabel('Способ запуска').selectOption('answer');
  await admin.getByRole('button',{name:'Сохранить схему',exact:true}).click();
  await admin.getByText(/Схема сохранена/).waitFor();
  const uid=(await (await a.request.get(base+'api/session')).json()).user_id;
  await admin.getByLabel('Ученик для запуска').selectOption(String(uid));
  await admin.getByRole('button',{name:'Протестировать',exact:true}).click();
  await admin.getByText(/Пробный запуск/).waitFor();
  let def=await (await admin.request.get(base+'api/processes/'+pid)).json();
  assert.equal(def.graph.nodes.length,4);assert.equal(def.runs.length,0);
  const manager=await rolePage('manager');
  await manager.getByLabel('Процесс',{exact:true}).selectOption(String(pid));
  await manager.getByLabel('Ученик',{exact:true}).selectOption(String(uid));
  await manager.getByRole('button',{name:'Запустить процесс'}).click();
  await manager.getByRole('heading',{name:'Проверить практикум ученика'}).waitFor();
  const f=manager.locator('form').filter({has:manager.getByRole('heading',{name:'Проверить практикум ученика'})});
  await f.getByLabel('Статус').selectOption('Готова');await f.getByRole('button',{name:'Сохранить'}).click();
  await manager.getByText('Статус задачи сохранён.').waitFor();
  assert.equal((await manager.request.put(base+'api/processes/'+pid,{data:{}})).status(),403);
  await b.getByText('Вводное занятие 2',{exact:true}).click();
  await b.getByLabel('Ответ на задание').fill('Запуск по событию');
  await b.getByRole('button',{name:'Отправить ответ'}).click();
  await b.getByText('Ответ передан на проверку.').waitFor();
  await admin.getByRole('button',{name:'История запусков'}).click();
  await admin.getByText(/Сообщение в журнале доставки/).first().waitFor();
  def=await (await admin.request.get(base+'api/processes/'+pid)).json();
  assert.deepEqual(def.runs.map(r=>[r.source,r.status]),[['answer','done'],['manual','done']]);
  assert(def.runs.every(r=>r.steps.some(s=>s.result==='Нет')));
  await require('./staff_nested.cjs')(admin,manager,a,base,uid,pid,rolePage,credentials);
  await a.getByRole('button',{name:'Выйти',exact:true}).click();
  await a.getByRole('button',{name:'Войти',exact:true}).waitFor();
  assert.equal((await a.request.get(base+'api/learn')).status(),401);
  for(const page of [a,b,manager])await page.context().close();
  console.log('Roles and builder UI passed: separate student sessions and materials, branch editing, preview, manual and automatic tasks, messages and history.');
};
