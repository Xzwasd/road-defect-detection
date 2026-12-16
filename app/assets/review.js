export default function ({parentElement,data,setTriggerValue}) {
  const {width:w,height:h,photo,classes,version}=data;
  const root=parentElement.querySelector(".rv-review");
  root.dataset.version=String(version);
  const svg=root.querySelector("svg"), list=root.querySelector(".rv-list");
  const notice=root.querySelector(".rv-notice"), complete=root.querySelector(".rv-complete");
  const namespace="http://www.w3.org/2000/svg";
  const make=(tag,attrs)=>{
    const node=document.createElementNS(namespace,tag);
    for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    return node;
  };
  const labels={pending:"Не рассмотрена",confirmed:"Подтверждена",edited:"Исправлена",added:"Вручную",rejected:"Отклонена"};
  const snapshot=()=>JSON.stringify([boxes,complete.checked]);
  const initial=JSON.stringify([data.boxes,data.complete]);
  let boxes=structuredClone(data.boxes), back=[], forward=[], selected=null, adding=false, drag=null;
  complete.checked=data.complete;
  svg.setAttribute("viewBox",`0 0 ${w} ${h}`);
  const graphic=make("image",{href:photo,width:w,height:h,"pointer-events":"none"});
  const layer=make("g",{});
  svg.replaceChildren(graphic,layer);
  const nontrivial=(b)=>b.bbox[0]<b.bbox[2]&&b.bbox[1]<b.bbox[3];
  const button=(label,fn)=>{const a=document.createElement("button");a.textContent=label;a.onclick=fn;return a;};
  const command=(name)=>root.querySelector('[data-command="'+name+'"]');
  const saveButton=command("save");
  saveButton.disabled=false;
  delete saveButton.dataset.saving;
  saveButton.dataset.saved=String(data.saved);
  saveButton.textContent=data.saved ? "✓ Сохранено" : "Сохранить";
  const notify=()=>{ const dirty=snapshot()!==initial;
    if(dirty && saveButton.dataset.saved==="true"){
      saveButton.dataset.saved="false";
      saveButton.textContent="Сохранить";
    }
    if(root.dataset.dirty!==String(dirty)){root.dataset.dirty=String(dirty);}
  };
  function restore(saved){[boxes,complete.checked]=JSON.parse(saved);draw();notify();}
  function commit(previous){if(previous!==snapshot()){back.push(previous);forward=[];}draw();notify();}
  const change=(fn)=>{const prev=snapshot();fn();commit(prev);};
  complete.onclick=()=>{const value=complete.checked;complete.checked=!value;change(()=>complete.checked=value);};
  function draw(){
    const dim=Math.max(w,h)/155;
    layer.replaceChildren();
    for(const b of boxes){
      if(b.decision==="rejected")continue;
      const [x,y,x2,y2]=b.bbox, color=classes.find(c=>c.id===b.class_id).color;
      const selectedBox=b.box_id===selected;
      const box=make("rect",{x,y,width:x2-x,height:y2-y,fill:"transparent",stroke:color,
        "stroke-width":selectedBox?dim*.8:dim*.48,"stroke-dasharray":b.decision==="pending"?`${dim*2} ${dim}`:"none"});
      box.dataset.id=b.box_id;box.dataset.part="move";box.style.cursor="move";layer.append(box);
      if(selectedBox) for(const [i,[cx,cy]] of [[x,y],[x2,y],[x2,y2],[x,y2],[(x+x2)/2,y],[x2,(y+y2)/2],[(x+x2)/2,y2],[x,(y+y2)/2]].entries()){
        const handle=make("circle",{cx,cy,r:dim,fill:color,stroke:"white","stroke-width":dim*.15});
        handle.dataset.id=b.box_id;handle.dataset.part=String(i);handle.style.cursor="crosshair";layer.append(handle);
      }
    }
    if(drag)return;
    list.replaceChildren();
    for(const b of boxes){
      const row=document.createElement("div");
      row.setAttribute("aria-selected",String(b.box_id===selected));
      row.append(button(labels[b.decision],()=>{selected=b.box_id;draw();}));
      const select=document.createElement("select");
      select.setAttribute("aria-label","Класс рамки");
      for(const c of classes){const opt=document.createElement("option");opt.value=c.id;opt.textContent=c.label;select.append(opt);}
      select.value=b.class_id;select.disabled=b.decision==="rejected";
      select.onchange=()=>change(()=>{b.class_id=Number(select.value); if(b.prediction_id)b.decision="edited";});
      row.append(select);
      if(b.decision==="rejected"){row.append(button("Вернуть",()=>change(()=>{b.decision="pending";complete.checked=false;})));}
      else if(b.prediction_id){row.append(button("Подтвердить",()=>change(()=>{if(b.decision!=="edited")b.decision="confirmed";})));
                               row.append(button("Отклонить",()=>change(()=>b.decision="rejected")));}
      else row.append(button("Удалить",()=>change(()=>boxes=boxes.filter(o=>o!==b))));
      list.append(row);
    }
    command("undo").disabled=!back.length;
    command("redo").disabled=!forward.length;
    command("add").setAttribute("aria-pressed",String(adding));
    notice.textContent=adding?"Протяните рамку на снимке.":"";
  }
  function coords(event){
    const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(svg.getScreenCTM().inverse());
    return [Math.max(0,Math.min(w-1,p.x)),Math.max(0,Math.min(h-1,p.y))];
  }
  svg.onpointerdown=(event)=>{
    if(event.button!==0)return;
    const target=event.target, point=coords(event), id=target.dataset.id;
    if(!adding&&!id)return;
    if(adding&&(point[0]===w-1||point[1]===h-1))return;
    const previous=snapshot();
    let b=boxes.find(o=>o.box_id===id);
    if(adding){
      b={box_id:crypto.randomUUID(),prediction_id:null,class_id:classes[0].id,decision:"added",bbox:[...point,...point]};
      boxes.push(b);
    }
    selected=b.box_id;
    drag={b,point,old:b.bbox.slice(),previous,part:adding?"add":target.dataset.part};
    svg.setPointerCapture(event.pointerId);draw();
  };
  svg.onpointermove=(event)=>{
    if(!drag)return;
    const {b,point,old,part}=drag;
    const [x,y]=coords(event);
    let [l,t,r,d]=old;
    if(part==="add"){r=x;d=y;}
    else if(part==="move"){
      const dx=Math.max(-l,Math.min(w-1-r,x-point[0]));
      const dy=Math.max(-t,Math.min(h-1-d,y-point[1]));
      l+=dx;r+=dx;t+=dy;d+=dy;
    }else{
      const k=Number(part);
      if([0,3,7].includes(k))l=x;
      if([0,1,4].includes(k))t=y;
      if([1,2,5].includes(k))r=x;
      if([2,3,6].includes(k))d=y;
    }
    b.bbox=[Math.min(l,r),Math.min(t,d),Math.max(l,r),Math.max(t,d)];
    if(b.prediction_id&&b.bbox.some((value,i)=>value!==old[i]))b.decision="edited";
    draw();
  };
  svg.onpointerup=()=>{
    if(!drag)return;
    const {b,previous}=drag;drag=null;adding=false;
    if(!nontrivial(b)){restore(previous);return;}
    commit(previous);
  };
  svg.onpointercancel=()=>{if(drag){const {previous}=drag;drag=null;adding=false;restore(previous);}};
  command("add").onclick=()=>{adding=!adding;draw();};
  command("undo").onclick=()=>{if(back.length){forward.push(snapshot());restore(back.pop());}};
  command("redo").onclick=()=>{if(forward.length){back.push(snapshot());restore(forward.pop());}};
  command("reset").onclick=()=>{if(snapshot()!==initial && !confirm("Отменить несохранённые изменения?"))return;
    back=[];forward=[];adding=false;restore(initial);};
  const submit=(restore)=>setTriggerValue("commit",{nonce:crypto.randomUUID(),version,boxes,complete:complete.checked,restore});
  command("restore").onclick=()=>{if(confirm("Сохранить исходные предсказания новой версией?"))submit(true);};
  command("save").onclick=()=>{
    if(complete.checked&&boxes.some(b=>b.decision==="pending")){
      notice.textContent="Сначала примите решение по всем предложениям.";return;
    }
    saveButton.disabled=true;
    saveButton.dataset.saving="true";
    saveButton.textContent="Сохраняем…";
    submit(false);
  };
  const warn=(event)=>{if(snapshot()!==initial){event.preventDefault();event.returnValue="";}};
  const guard=(event)=>{
    if(!root.isConnected||snapshot()===initial||event.composedPath().includes(root))return;
    if(!event.composedPath().some(node=>node instanceof Element &&
          node.matches("button,a,input,select,summary,[role=button],[role=combobox],[role=option]")))return;
    if(!confirm("Покинуть редактор без сохранения? Нажмите «Отмена», чтобы вернуться и сохранить правки.")){
      event.preventDefault();event.stopImmediatePropagation();
    }else{
      boxes=structuredClone(data.boxes);complete.checked=data.complete;back=[];forward=[];adding=false;draw();notify();
    }
  };
  // A new revision reuses the same host. Retire the previous draft's guards.
  root.rvGuards?.abort();
  const controller=new AbortController();
  root.rvGuards=controller;
  window.addEventListener("beforeunload",warn,{signal:controller.signal});
  document.addEventListener("click",guard,{capture:true,signal:controller.signal});
  draw();
  notify();
  return ()=>controller.abort();
}
