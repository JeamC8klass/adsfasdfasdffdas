const assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');

module.exports=async function verifyStaffAndSubprocesses(admin,manager,student,base,uid,existing,rolePage,credentials){
  const api=base+'api/';
  async function createProcess(title){
    const res=await admin.request.post(api+'office/records/processes',{data:{title,
      fields:{step:'Создать задачу',body:'Начало проверки'},request_id:randomUUID()}});
    assert.equal(res.status(),200);
    return (await res.json()).id;
  }
  const child=await createProcess('Проверка участия'),root=await createProcess('Основной с ветками');
  const template={version:0,trigger:'manual',published:false,graph:{start:'check',nodes:[
    {id:'check',type:'condition',field:'group',value:1,yes:'yes',no:'no'},
    {id:'yes',type:'end',outcome:'positive',title:'Участник'},
    {id:'no',type:'end',outcome:'negative',title:'Гость'}]}};
  assert.equal((await admin.request.put(api+'processes/'+child,{data:template})).status(),200);
  await admin.goto(base+'pl/tasks/mission/index#record/'+root);
  await admin.getByRole('button',{name:'Конструктор процесса'}).click();
  await admin.getByLabel('Новый блок',{exact:true}).selectOption('subprocess');
  await admin.getByRole('button',{name:'Добавить блок',exact:true}).click();
  await admin.getByLabel('Вложенный процесс').selectOption(String(child));
  await admin.getByLabel('Выход · Участник (Положительное)').waitFor();
  await admin.getByLabel('Выход · Гость (Отрицательное)').waitFor();
  await admin.getByLabel('Вставить в ветвь').selectOption('no');
  await admin.getByLabel('Новый блок',{exact:true}).selectOption('task');
  await admin.getByRole('button',{name:'Добавить блок',exact:true}).click();
  await admin.getByLabel('Текст операции',{exact:true}).fill('Проверить гостя');
  await admin.getByRole('button',{name:'Сохранить схему',exact:true}).click();
  await admin.getByText(/Схема сохранена/).waitFor();
  await admin.getByLabel('Ученик для запуска').selectOption(String(uid));
  await admin.getByRole('button',{name:'Протестировать',exact:true}).click();
  await admin.getByText(/Пробный запуск/).waitFor();
  await admin.locator('summary').filter({hasText:'Подпроцесс №'+child}).waitFor();
  const runs=async()=> (await (await admin.request.get(api+'processes/'+root+'/runs')).json()).runs;
  assert.equal((await runs()).length,0);
  await admin.getByRole('button',{name:'Запустить',exact:true}).click();
  await admin.getByText('Запуск сохранён.').waitFor();
  const [run]=await runs();
  assert.equal(run.status,'done');assert.equal(run.children[0].finish_node,'no');

  credentials.reviewer={login:'reviewer@example.test',password:randomUUID()};
  assert.equal((await admin.request.post(api+'accounts',{data:{...credentials.reviewer,role:'manager'}})).status(),200);
  const reviewer=await rolePage('reviewer');
  try{
    await admin.goto(base+'accounts');
    const card=admin.locator('details').filter({has:admin.getByText('reviewer@example.test · Менеджер · Права',{exact:true})});
    await card.locator('summary').click();
    await card.getByLabel('Менять статус задач').uncheck();
    await card.getByLabel('Запускать включённые процессы').uncheck();
    await card.getByLabel('Смотреть историю запусков').check();
    await card.getByLabel('Видеть контактные данные в карточке ученика').check();
    await card.getByRole('button',{name:'Сохранить права'}).click();
    await admin.getByText('Права сохранены для reviewer@example.test.').waitFor();
    await reviewer.reload();
    await reviewer.getByLabel('Список учеников').selectOption(String(uid));
    await reviewer.getByRole('button',{name:'Карточка ученика'}).click();
    await reviewer.getByText('student-a@example.test',{exact:true}).waitFor();
    await reviewer.getByLabel('Схема процесса',{exact:true}).selectOption(String(root));
    await reviewer.getByRole('button',{name:'История запусков'}).click();
    await reviewer.locator('summary').filter({hasText:'Подпроцесс №'+child}).waitFor();
    assert.equal(await reviewer.getByRole('button',{name:'Запустить процесс'}).count(),0);
    assert.equal(await reviewer.getByRole('button',{name:'Сохранить',exact:true}).count(),0);
    const desk=await (await reviewer.request.get(api+'desk')).json(),tid=desk.tasks[0].id;
    const rid=(await (await reviewer.request.get(api+'session')).json()).id;
    const perms=api+'accounts/'+rid+'/permissions';
    const runUrl=api+'processes/'+existing+'/run',payload={user_id:uid,request_id:randomUUID()};
    assert.equal((await reviewer.request.post(runUrl,{data:payload})).status(),403);
    assert.equal((await reviewer.request.patch(api+'desk/tasks/'+tid,{data:{status:'Готова'}})).status(),403);
    assert.equal((await reviewer.request.put(perms,{data:{version:1,permissions:['processes.run']}})).status(),403);
    assert.equal((await student.request.get(api+'desk/users/'+uid+'/card')).status(),403);
    assert.equal((await manager.request.get(api+'desk/users/'+uid+'/card')).status(),403);
    assert.equal((await manager.request.post(runUrl,{data:payload})).status(),200);
    assert.equal((await admin.request.put(perms,{data:{version:0,permissions:[]}})).status(),409);
    assert.equal((await admin.request.put(perms,{data:{version:1,permissions:['users.groups']}})).status(),422);
    assert.equal((await admin.request.put(perms,{data:{version:1,permissions:['users.view','users.groups','processes.design']}})).status(),200);
    assert.equal((await reviewer.request.get(api+'desk/users/'+uid+'/card')).status(),403);
    assert.equal((await reviewer.request.get(api+'processes/'+root+'/runs')).status(),403);
    await reviewer.reload();
    await reviewer.getByLabel('Список учеников').selectOption(String(uid));
    await reviewer.getByRole('button',{name:'Группы ученика'}).click();
    await reviewer.getByLabel('Группа ученика',{exact:true}).selectOption('1');
    await reviewer.getByLabel('Состоит в группе').check();
    await reviewer.getByRole('button',{name:'Сохранить участие'}).click();
    await reviewer.getByText('Участие в группе сохранено.').waitFor();
    await reviewer.getByLabel('Схема процесса',{exact:true}).selectOption(String(root));
    await reviewer.getByRole('button',{name:'Конструктор процесса'}).click();
    await reviewer.getByLabel('Ученик для запуска').selectOption(String(uid));
    await reviewer.getByRole('button',{name:'Протестировать'}).click();
    await reviewer.getByText(/завершение yes/).waitFor();
    assert.equal(await reviewer.getByRole('button',{name:'Запустить',exact:true}).count(),0);
    assert.equal((await admin.request.put(perms,{data:{version:2,permissions:[]}})).status(),200);
    assert.equal((await reviewer.request.put(api+'processes/'+child,{data:{...template,version:1}})).status(),403);
    assert.deepEqual((await (await reviewer.request.get(api+'desk')).json()).tasks,[]);
    await reviewer.reload();await reviewer.getByText('Доступ к рабочим разделам ещё не назначен.').waitFor();
  }finally{await reviewer.context().close();}
  console.log('Nested branch preview and execution, employee rights, group operations and live revocation passed.');
};
