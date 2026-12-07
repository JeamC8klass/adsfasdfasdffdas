(() => {
  'use strict';
  const {el,button,field,input,select,api}=window.CabinetControls;
  const kinds={'task':'Создать задачу','message':'Отправить сообщение','add-group':'Добавить в группу','remove-group':'Удалить из группы',
    'grant-lesson':'Выдать доступ к уроку','order-status':'Изменить статус заказа','purchase-access':'Изменить доступ по покупке',
    'condition':'Условие','wait':'Ожидание условия','delay':'Задержка','subprocess':'Подпроцесс','end':'Завершение'};
  const triggers={manual:'Вручную',registered:'При регистрации пользователя','order-created':'При создании заказа',paid:'При завершении заказа',purchased:'При создании покупки',answer:'При получении ответа на урок'};
  const objects={user:'Пользователь',order:'Заказ',purchase:'Покупка'};
  const orders=['Новый','Завершен','Отменен'];
  const pairs=values=>values.map(v=>[v,v]);
  const statuses={done:'Завершён',waiting:'Ожидание',running:'Выполняется',failed:'Ошибка',cancelled:'Остановлен'};
  const svgNS='http://www.w3.org/2000/svg';
  function shape(tag,attrs){
    const s=document.createElementNS(svgNS,tag);
    Object.entries(attrs).forEach(([key,value])=>s.setAttribute(key,String(value)));
    return s;
  }
  const outcomes={neutral:'Нейтральное',positive:'Положительное',negative:'Отрицательное'};
  function branches(n){
    if(n.type==='subprocess')return Object.keys(n.exits||{});
    return n.type==='end'?[]:n.type==='condition'?['yes','no']:['next'];
  }
  function links(n){return n.type==='subprocess'?n.exits:n;}
  function history(run,people,canStop,onError){
    const d=el('details');d.open=true;
    const prefix=run.parent_run_id?'Подпроцесс №'+run.process_id+' · блок '+run.parent_node+' · ':'';
    d.append(el('summary',prefix+'№'+run.id+' · '+statuses[run.status]+' · '+(people.find(p=>p.id===run.user_id)?.display_name||run.user_id)));
    d.append(el('p',objects[run.object_type]+' №'+run.object_id+' · Версия '+run.version));
    run.steps?.forEach(s=>d.append(el('p',s.node+' · '+s.result)));
    if(run.finish)d.append(el('p','Завершение · '+run.finish.title+' · '+outcomes[run.finish.outcome]));
    if(run.error)d.append(el('p',run.error,'local-error'));
    if(run.due)d.append(el('p','Следующая проверка · '+new Date(run.due*1000).toLocaleString('ru-RU')));
    for(const child of run.children||[])d.append(history(child,people,false,onError));
    if(canStop && run.status==='waiting'){
      d.append(button('Остановить запуск',async()=>{
        try{
          const changed=await api('/api/processes/'+run.process_id+'/runs/'+run.id+'/stop','POST',{});
          d.replaceWith(history(changed,people,canStop,onError));
        }catch(e){onError(e.message);}
      }));
    }
    return d;
  }
  async function editor(host,rec,state,ctx){
    host.replaceChildren(el('p','Загрузка…'));
    let model=await api('/api/processes/'+rec.id),graph=model.graph,selected=graph.start,dirty=false;
    const message=el('p','','local-note');message.setAttribute('role','status');
    const changed=()=>{dirty=true;message.textContent='Есть несохранённые изменения.';};
    const options=key=>state.options[key].map(i=>[i.id,i.title]);
    const desk=await api('/api/desk'),people=desk.users;
    const templates=(state.templates || (await api('/api/desk/designer')).templates).filter(p=>p.id!==rec.id);
    const can=right=>desk.permissions.includes('processes.'+right);
    const available=()=>templates.filter(t=>t.object==='user'||t.object===(graph.object||'user'));
    const template=id=>templates.find(t=>t.id===id);
    function chooseTemplate(n,id,next){
      const previous=n.exits||{};
      n.value=id;
      n.exits=Object.fromEntries((template(id)?.finishes||[]).map(f=>[f.id,previous[f.id]||next||'']));
    }
    function edgeLabel(n,b){
      if(n.type!=='subprocess')return ({next:'Далее',yes:'Если да',no:'Если нет'})[b];
      const f=template(n.value)?.finishes.find(f=>f.id===b);
      return 'Выход · '+(f?f.title+' ('+outcomes[f.outcome]+')':b);
    }
    const byId=id=>graph.nodes.find(n=>n.id===id);
    const nodeChoices=()=>graph.nodes.map(n=>[n.id,n.id+' · '+kinds[n.type]]);
    const path='/api/processes/'+rec.id;
    function control(title,ctl,onChange){
      ctl.addEventListener('change',()=>{onChange(ctl.value);changed();draw();});
      return field(title,ctl);
    }
    function canvas(){
      const width=850, pos=new Map(), depth=new Map(), lanes=[];
      const visit=(id,d,seen)=>{
        if(!byId(id)||seen.has(id)||depth.has(id))return;
        depth.set(id,d);
        const n=byId(id);branches(n).forEach(b=>visit(links(n)[b],d+1,new Set([...seen,id])));
      };
      visit(graph.start,0,new Set());
      graph.nodes.forEach(n=>{
        const d=depth.get(n.id)??0, lane=lanes[d]||0;lanes[d]=lane+1;
        pos.set(n.id,{x:n.x??(25+lane*220),y:n.y??(20+d*85)});
      });
      const maxX=Math.max(width,...[...pos.values()].map(p=>p.x+220)),maxY=Math.max(150,...[...pos.values()].map(p=>p.y+80));
      const svg=shape('svg',{viewBox:'0 0 '+maxX+' '+maxY,width:maxX,height:maxY,role:'group','aria-label':'Схема процесса'});
      const defs=shape('defs',{}),marker=shape('marker',{id:'gc-process-arrow',markerWidth:7,markerHeight:7,refX:6,refY:3.5,orient:'auto'});
      marker.append(shape('path',{d:'M0 0 L7 3.5 L0 7',fill:'#728496'}));defs.append(marker);svg.append(defs);
      graph.nodes.forEach(n=>branches(n).forEach((edge,i)=>{
        const a=pos.get(n.id),b=pos.get(links(n)[edge]);if(!b)return;
        const x=a.x+200*(i+1)/(branches(n).length+1),y=a.y+40,end=b.x+100;
        svg.append(shape('path',{d:'M'+x+' '+y+' C'+x+' '+(y+28)+' '+end+' '+(b.y-22)+' '+end+' '+(b.y-2),
          fill:'none',stroke:'#728496','stroke-width':1.5,'marker-end':'url(#gc-process-arrow)'}));
        if(['condition','subprocess'].includes(n.type)){const label=shape('text',{x:x+4,y:y+14,'font-size':11});
          label.textContent=n.type==='subprocess'?edge:(i?'Нет':'Да');svg.append(label);}
      }));
      graph.nodes.forEach(n=>{
        const p=pos.get(n.id), active=n.id===selected;
        const g=shape('g',{transform:'translate('+p.x+' '+p.y+')',tabindex:0,role:'button','aria-label':n.id+' '+kinds[n.type]});
        g.style.cursor='move';g.style.touchAction='none';
        g.append(shape('rect',{width:200,height:40,rx:3,fill:active?'#eaf3fa':'#f7f7f7',stroke:active?'#337ab7':'#9aa7ad'}));
        const text=shape('text',{x:10,y:24,'font-size':13,fill:'#243746'});text.textContent=n.id+' · '+kinds[n.type];g.append(text);
        g.addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();selected=n.id;draw();}});
        g.addEventListener('pointerdown',e=>{
          if(e.button!==0)return;
          g.setPointerCapture(e.pointerId);
          const originX=e.clientX,originY=e.clientY,ratio=maxX/svg.getBoundingClientRect().width;
          const move=ev=>{let dx=(ev.clientX-originX)*ratio,dy=(ev.clientY-originY)*ratio;
            if(Math.abs(dx)+Math.abs(dy)<5)return;
            n.x=Math.max(0,Math.min(4000,Math.round(p.x+dx)));n.y=Math.max(0,Math.min(6000,Math.round(p.y+dy)));
            g.setAttribute('transform','translate('+n.x+' '+n.y+')');changed();};
          const finish=()=>{g.removeEventListener('pointermove',move);selected=n.id;draw();};
          g.addEventListener('pointermove',move);g.addEventListener('pointerup',finish,{once:true});
        });
        svg.append(g);
      });
      const wrap=el('div',null,'table-scroll');svg.style.maxWidth='100%';svg.style.height='auto';wrap.append(svg);return wrap;
    }
    function draw(){
      if(!host.isConnected)return;
      const n=byId(selected)||graph.nodes[0];selected=n.id;
      const settings=el('div',null,'dialog-form wf-form');
      const published=input('checkbox');published.checked=model.published;
      const obj=graph.object||'user';
      const supportedKinds=Object.entries(kinds).filter(([k])=>!(k==='order-status'&&obj!=='order'||k==='purchase-access'&&obj!=='purchase'));
      const events=obj==='order'?['manual','order-created','paid']:obj==='purchase'?['manual','purchased']:Object.keys(triggers);
      settings.append(control('Объект процесса',select(Object.entries(objects),obj),v=>{graph.object=v;model.trigger='manual';}),
        control('Способ запуска',select(events.map(k=>[k,triggers[k]]),model.trigger),v=>{model.trigger=v;}),
        control('Входное условие · группа',select([['','Все пользователи'],...options('groups')],graph.group??''),v=>{graph.group=v?Number(v):null;}),
        control('Начальный блок',select(nodeChoices(),graph.start),v=>{graph.start=v;}),
        control('Процесс включён',published,()=>{model.published=published.checked;}));
      const edit=el('div',null,'dialog-form wf-form');
      const selectedBlock=select(nodeChoices(),selected);
      selectedBlock.addEventListener('change',()=>{selected=selectedBlock.value;draw();});
      edit.append(el('h3','Параметры блока'),field('Выбранный блок',selectedBlock));
      const params=type=>{
        if(type==='task'||type==='message')return 'Текст операции';
        if(type==='delay')return 60;
        if(type==='end')return null;
        if(type==='subprocess')return available()[0]?.id||0;
        if(type==='order-status')return 'Завершен';
        if(type==='purchase-access')return 'Открыть';
        return Number(options(type==='grant-lesson'?'lessons':'groups')[0]?.[0])||0;
      };
      const kind=select(supportedKinds,n.type);
      edit.append(control('Тип блока',kind,v=>{
        const next=links(n)[branches(n)[0]] || graph.nodes.find(o=>o.id!==n.id)?.id;
        n.type=v;n.value=params(v);n.field='group';delete n.yes;delete n.no;delete n.next;delete n.exits;
        if(v==='subprocess')chooseTemplate(n,n.value,next);
        else branches(n).forEach(b=>{n[b]=next;});
      }));
      if(['task','message','delay'].includes(n.type)){
        const val=input(n.type==='delay'?'number':'text',n.value);val.min='1';
        val.addEventListener('input',()=>{n.value=n.type==='delay'?Number(val.value):val.value;changed();});
        edit.append(field(n.type==='delay'?'Задержка, секунд':'Текст операции',val));
      }
      if(n.type==='subprocess'){
        edit.append(control('Вложенный процесс',select([['','Выберите процесс'],...available().map(t=>[t.id,t.title])],n.value),
          v=>chooseTemplate(n,Number(v),Object.values(n.exits||{})[0])));
        if(!available().length)edit.append(el('p','Сохраните отдельный отключённый процесс с ручным запуском и без входной группы.'));
      }
      if(n.type==='end'){
        const caption=input('text',n.title||'');caption.maxLength=100;
        caption.addEventListener('input',()=>{n.title=caption.value;changed();});
        edit.append(field('Название завершения',caption),control('Результат завершения',
          select(Object.entries(outcomes),n.outcome||'neutral'),v=>{n.outcome=v;}));
      }
      const criteria=[['group','Членство в группе'],['course','Доступ к тренингу']];
      if(obj!=='user')criteria.push(['product','Продукт']);
      if(obj==='order')criteria.push(['order-status','Статус заказа']);
      if(obj==='purchase')criteria.push(['active','Активная покупка']);
      if(['condition','wait'].includes(n.type)){
        edit.append(control('Проверять',select(criteria,n.field),v=>{
          n.field=v;n.value=v==='order-status'?'Новый':v==='active'?'Да':Number(options(({group:'groups',course:'courses',product:'products'})[v])[0]?.[0]);}));
      }
      if(n.type==='order-status'||n.type==='purchase-access'){
        edit.append(control('Новое состояние',select(pairs(n.type==='order-status'?orders:['Открыть','Закрыть']),n.value),v=>{n.value=v;}));
      }
      if(['condition','wait','add-group','remove-group','grant-lesson'].includes(n.type)){
        const criterion=['condition','wait'].includes(n.type)?n.field:null;
        if(criterion==='order-status'||criterion==='active'){
          edit.append(control('Значение условия',select(pairs(criterion==='active'?['Да','Нет']:orders),n.value),v=>{n.value=v;}));
        }else{
          const source=n.type==='grant-lesson'?'lessons':({course:'courses',product:'products'})[criterion]||'groups';
          edit.append(control(({lessons:'Урок',courses:'Тренинг',groups:'Группа',products:'Продукт'})[source],select(options(source),n.value),v=>{n.value=Number(v);}));
        }
      }
      branches(n).forEach(b=>edit.append(control(edgeLabel(n,b),
        select([['','Выберите блок'],...nodeChoices().filter(([id])=>id!==n.id)],links(n)[b]||''),v=>{links(n)[b]=v;})));
      const newType=select(supportedKinds,'task');
      const branch=select(branches(n).map(b=>[b,edgeLabel(n,b)]));
      edit.append(field('Новый блок',newType));if(branches(n).length>1)edit.append(field('Вставить в ветвь',branch));
      edit.append(button('Добавить блок',()=>{
        let num=1;while(byId('n'+num))num++;
        const id='n'+num,type=newType.value;
        const inserted={id,type,value:params(type),field:'group'};
        const edge=branch.value||'next',previous=links(n)[edge];
        if(type==='subprocess')chooseTemplate(inserted,inserted.value);
        if(n.type==='end'){
          if(type!=='end'){
            graph.nodes.forEach(o=>branches(o).forEach(b=>{if(links(o)[b]===n.id)links(o)[b]=id;}));
            if(graph.start===n.id)graph.start=id;
            branches(inserted).forEach(b=>{links(inserted)[b]=n.id;});
          }
        }else{
          if(!branches(n).length){message.textContent='Сначала выберите вложенный процесс.';return;}
          links(n)[edge]=id;branches(inserted).forEach(b=>{links(inserted)[b]=previous;});
        }
        graph.nodes.push(inserted);selected=id;changed();draw();
      }),button('Удалить блок',()=>{
        if(graph.nodes.length===1){message.textContent='В схеме должен остаться блок.';return;}
        const others=graph.nodes.filter(o=>o!==n),next=links(n)[branches(n)[0]];
        others.forEach(o=>branches(o).forEach(b=>{if(links(o)[b]===n.id)links(o)[b]=next||'';}));
        graph.nodes=others;if(graph.start===n.id)graph.start=next||others[0].id;
        selected=graph.start;changed();draw();
      }));
      const output=el('div');const users=select(people.map(p=>[p.id,p.display_name]),ctx.profile.id);
      const target=window.CabinetControls.objectPicker(users,()=>obj,m=>{message.textContent=m;});
      const showRun=r=>history(r,people,can('stop') && r.source!=='preview',m=>{message.textContent=m;});
      function command(label,fn,primary=false){
        let b=button(label,async()=>{b.disabled=true;try{await fn();}catch(e){message.textContent=e.message;}finally{b.disabled=false;}},primary);
        return b;
      }
      let requestKey=crypto.randomUUID();
      users.addEventListener('change',()=>{requestKey=crypto.randomUUID();});
      target.label.addEventListener('change',()=>{requestKey=crypto.randomUUID();});
      async function start(mode){
        if(dirty)throw Error('Сначала сохраните изменения схемы.');
        const r=await api(path+'/'+mode,'POST',{user_id:Number(users.value),request_id:requestKey,...target.value()});
        requestKey=crypto.randomUUID();
        output.replaceChildren(r.steps?showRun(r):el('p','№'+r.id+' · '+statuses[r.status]));
        message.textContent=mode==='preview'?'Пробный запуск. Изменения отменены.':'Запуск сохранён.';
      }
      host.replaceChildren(el('h3','Конструктор процесса'),settings,canvas(),edit,
        command('Сохранить схему',async()=>{
          model=await api(path,'PUT',{graph,trigger:model.trigger,published:model.published,version:model.version});
          graph=model.graph;dirty=false;message.textContent='Схема сохранена. Версия '+model.version+'.';draw();
        },true),field('Ученик для запуска',users),target.label,command('Протестировать',()=>start('preview')),
        ...(can('run')?[command('Запустить',()=>start('run'))]:[]),
        ...(can('history')?[command('История запусков',async()=>{
          const data=await api(path+'/runs');output.replaceChildren(...data.runs.map(showRun));
          if(!data.runs.length)output.append(el('p','Запусков пока нет.'));
        })]:[]),message,output);
    }
    draw();
  }
  window.ProcessBuilder={editor,history,objects,triggers};
})();
