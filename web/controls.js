(() => {
  'use strict';
  function el(tag,text,cls) {
    const n=document.createElement(tag);
    if(text!=null)n.textContent=text;
    if(cls)n.className=cls;
    return n;
  }
  function button(label,fn,primary=false) {
    const b=el('button',label,primary?'btn btn-blue':'btn');
    b.type='button'; b.addEventListener('click',fn); return b;
  }
  function link(label,url) {const a=el('a',label,'view-link');a.href=url;return a;}
  function select(choices,value) {
    const s=el('select',null,'dialog-input');
    choices.forEach(([v,label])=>s.add(new Option(label,String(v))));
    if(value!=null)s.value=String(value);
    return s;
  }
  function input(type='text',value='') {
    const n=el('input',null,'dialog-input');n.type=type;n.value=value;return n;
  }
  function field(text,ctl) {const l=el('label',text);ctl.setAttribute('aria-label',text);l.append(ctl);return l;}
  async function api(url,method='GET',body) {
    const opt={method,credentials:'same-origin'};
    if(body!==undefined){opt.headers={'Content-Type':'application/json'};opt.body=JSON.stringify(body);}
    const res=await fetch(url,opt);
    const data=await res.json();
    if(!res.ok){const err=Error(data.error || 'Ошибка запроса.');err.status=res.status;throw err;}
    return data;
  }
  function form(label,fn,onError) {
    const f=el('form',null,'dialog-form wf-form');
    const submit=el('button',label,'btn btn-blue');submit.type='submit';f.append(submit);
    f.addEventListener('submit',async e=>{
      e.preventDefault();if(submit.disabled)return;submit.disabled=true;
      try{await fn();}catch(err){onError(err.message);}finally{submit.disabled=false;}
    });
    return f;
  }
  function objectPicker(person,getType,onError){
    const choices=select([]),label=field('Объект запуска',choices);
    let version=0;
    async function refresh(){
      const seq=++version,type=getType();
      label.hidden=type==='user';choices.replaceChildren();
      if(label.hidden)return;
      try{
        const data=await api('/api/desk/objects/'+person.value);
        if(seq!==version)return;
        for(const row of data[type]||[])choices.add(new Option('#'+row.id+' · '+row.title,String(row.id)));
        if(!choices.length)choices.add(new Option('Нет подходящих объектов',''));
      }catch(e){if(seq===version)onError(e.message);}
    }
    person.addEventListener('change',refresh);refresh();
    return {label,refresh,value:()=>{
      if(getType()==='user')return {};
      if(!choices.value)throw Error('Выберите заказ или покупку ученика.');
      return {object_id:Number(choices.value)};
    }};
  }
  window.CabinetControls={el,button,link,select,input,field,api,form,objectPicker};
})();
