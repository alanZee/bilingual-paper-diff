// 离线审阅。只存用户的批注与决定，论文内容始终来自生成时的文件。
(() => {
  const one = (s, root=document) => root.querySelector(s);
  const many = (s, root=document) => Array.from(root.querySelectorAll(s));
  const panel=one('#panel'), status=one('#status'), main=one('main');
  const config=JSON.parse(one('#settings').textContent);
  const key='paper-review.v1.'+config.project+(config.epoch?'.'+config.epoch:'');
  const state={version:1, project:config.project, approvals:{}, notes:{}};
  if(config.epoch)state.epoch=config.epoch;
  // 没有标题译文时沿用原题，和共用图件一样沿用同一批准键。
  for(const slot of many('.paper.zh .mirror, .paper.zh :is(.heading,.subheading).empty')){
    const heading=slot.classList.contains('empty');
    if(heading && !config.meta?.[Number(slot.dataset.key)-1]?.numbers)continue;
    const copy=one('.paper.en [data-key="'+slot.dataset.key+'"]').cloneNode(true);
    if(heading)copy.lang='en';
    slot.replaceWith(copy);
  }
  const edits=new Map(), units=many('.paper .unit[data-key]');
  const ambiguous=new Set(config.ambiguous);
  const view=()=>one('input[name=view]:checked').id;
  const visible=e=>e.getClientRects().length>0;
  const git=config.git, native=document.body.classList.contains('native');
  let filtered=false, persistent=true, savedSelection;
  new ResizeObserver(()=>document.body.style.setProperty('--bar',(one('header').offsetHeight+6)+'px')).observe(one('header'));
  const say=text=>{status.textContent=text};
  const el=(tag,text,where=panel)=>{
    const x=document.createElement(tag); x.textContent=text; where.append(x);return x;
  };
  const button=(text,action,id='',where=panel)=>{
    const x=el('button',text,where); if(id)x.id=id; x.onclick=action;return x;
  };
  function merge(data){
    if(!data || data.version!==1 || data.project!==config.project || (data.epoch && state.epoch && data.epoch!==state.epoch))
      throw Error('记录与这份手稿或批次不匹配');
    for(const field of ['approvals','notes']){
      for(const [id,r] of Object.entries(data[field]||{})){
        if(!/^[a-z0-9-]{8,80}$/i.test(id)||!r||!Number.isSafeInteger(r.at))continue;
        if(field==='notes'&&!r.deleted&&(!r.anchor||typeof r.text!=='string'||typeof r.anchor.quote!=='string'))continue;
        if(r.at>(state[field][id]?.at||0))state[field][id]=r;
      }
    }
  }
  function read(){
    const raw=localStorage.getItem(key); if(raw)merge(JSON.parse(raw));
  }
  function save(quiet=false){
    try{
      read();
      const text=JSON.stringify(state);
      localStorage.setItem(key,text);
      if(localStorage.getItem(key)!==text)throw Error();
      persistent=true;say(quiet?'':'已保存到此浏览器');
    }catch{
      persistent=false;say('本机存储不可用，请导出审阅记录');
    }
  }
  try{read()}catch{persistent=false}
  if(config.state){try{merge(config.state);save()}catch{say('嵌入记录无法载入')}}
  if(!persistent)say('本机存储不可用，请导出审阅记录');
  const notes=()=>Object.entries(state.notes).filter(([,v])=>!v.deleted);
  const approved=id=>state.approvals[id]?.yes===true;
  for(const u of units){
    u.style.setProperty('--line',u.dataset.key);
    const meta=config.meta?.[Number(u.dataset.key)-1];
    if(['preamble','code'].includes(meta?.role)&&!one('img',u))u.classList.add('tex');
    for(const t of many('[data-edit]',u)){
      const key=t.dataset.edit, id=config.groups?.[key]||key;
      t.dataset.group=id;
      if(!edits.has(id))edits.set(id,{id,unit:u,parts:new Map(),units:[]});
      const entry=edits.get(id);
      if(!entry.units.includes(u))entry.units.push(u);
      if(entry.parts.get(key)?.unit && entry.parts.get(key).unit!==u)entry.shared=true;
      const parts=edits.get(id).parts;
      if(!parts.has(key))parts.set(key,{unit:u,before:'',after:''});
      parts.get(key)[t.tagName==='DEL'?'before':'after']=t.textContent;
      t.title='查看此处修订';
    }
  }
  const done=e=>[...e.parts.keys()].every(approved);
  const inLanguage=u=>!one('#english:checked,#chinese:checked') ||
    !!u.closest(one('#english:checked')?'.en':'.zh');
  function relevant(entry){
    if(done(entry)||entry.shared)return entry.units.some(inLanguage);
    return [...entry.parts].some(([id,p])=>!approved(id)&&inLanguage(p.unit));
  }
  const pending=()=>Array.from(edits.values()).filter(e=>relevant(e)&&!done(e));
  const headingLevel=u=>({title:1,heading:2,subheading:3})[
    ['title','heading','subheading'].find(k=>u.classList.contains(k))]||0;

  // 编号属于标题的排版，不进入文字差分、待审计数或批准内容。
  function numberHeading(u,[old,next]){
    function prefix(container,number){
      if(!container)return;
      let tag=one(':scope > .section-number',container);
      if(!number){tag?.remove();return}
      if(!tag){
        tag=document.createElement('span');
        tag.className='section-number';
        container.prepend(tag);
      }
      if(u.closest('.zh') && u.lang!=='en')number=number.replace(/^Appendix /,'附录 ');
      const label=number+' ';
      if(tag.textContent!==label)tag.textContent=label;
    }
    prefix(one('.inline',u)||u,view()==='old'||u.classList.contains('removed')?old:next);
    prefix(one('.before',u),old);
    prefix(one('.after',u),next);
  }

  function update(){
    const open=pending(), keep=new Set(), headings=[];
    for(const node of many('.paper [data-edit]')){
      node.classList.toggle('accepted',approved(node.dataset.edit));
    }
    for(const u of units){
      if(!one('[data-edit]',u))continue;
      const partial=!!one('[data-edit]:not(.accepted)',u);
      u.classList.toggle('resolved',!partial);
      if(partial&&inLanguage(u))keep.add(u.dataset.key);
      const before=one('.before',u);
      // 若一段只批准一部分，旧段在批准处也采用新文，剩余的才是一对差异。
      if(before){
        const copy=one('.inline',u).cloneNode(true);
        many('ins:not(.accepted),del.accepted',copy).forEach(x=>x.remove());
        before.replaceChildren(...copy.childNodes);
      }
    }
    for(const u of units){
      const numbers=config.meta?.[Number(u.dataset.key)-1]?.numbers;
      if(numbers)numberHeading(u,numbers);
    }
    for(const u of units.filter(u=>u.closest('.en'))){
      const n=headingLevel(u);
      if(n && !u.classList.contains('removed')){
        headings.length=n-1; headings[n-1]=u.dataset.key;
      }
      if(keep.has(u.dataset.key))headings.forEach(h=>keep.add(h));
    }
    document.body.classList.toggle('filtering',filtered);
    for(const u of units)u.classList.toggle('omit',filtered&&!keep.has(u.dataset.key));
    one('#none').hidden=!filtered||!!open.length;
    one('#all').setAttribute('aria-pressed',String(!filtered));
    one('#only').setAttribute('aria-pressed',String(filtered));
    one('#edits').textContent='待审 '+open.length;
    const total=notes().length;
    one('#notes').textContent='批注 '+total;
    if(noteNotice.classList.contains('shown'))noteNotice.textContent=noteMessage(total);
    one('#only').disabled=native;
    one('#edits').disabled=native;
    const page=view()==='pages';
    if(page && persistent){
      const pendingRebuild=Array.from(edits.values()).some(e=>[...e.parts.keys()].some(id=>
        approved(id)!==(config.state?.approvals?.[id]?.yes===true)));
      say(pendingRebuild?'原排版尚未同步本页的批准变动。请导出审阅记录后重新编译。':'原排版按生成时的版本显示');
    }else if(status.textContent.startsWith('原排版'))say('');
    document.body.classList.toggle('original-pages',page);
    if(noneSelected())one('#createNote').classList.remove('ready');
    document.dispatchEvent(new Event('reviewupdate'));
  }
  const noteNotice=one('#noteNotice');
  const noteMessage=total=>'批注已添加 1 条 / 现在共 '+total+' 条';
  let noteTimer;
  function addedNote(){
    close();
    clearTimeout(noteTimer);
    noteNotice.textContent=noteMessage(notes().length);
    noteNotice.classList.add('shown');
    noteTimer=setTimeout(()=>noteNotice.classList.remove('shown'),2700);
  }
  function show(title){
    noteNotice.classList.remove('shown');
    panel.hidden=false;panel.replaceChildren();
    const top=el('div','');top.className='panel-head';
    el('strong',title,top);button('关闭',close,'dismiss',top);
    panel.scrollTop=0;
  }
  function close(){panel.hidden=true;panel.replaceChildren();}
  const jump=node=>{
    if(!node)return;
    node.scrollIntoView({block:'center',behavior:'instant'});
    node.classList.add('locate');setTimeout(()=>node.classList.remove('locate'),1300);
  };
  function setFilter(value){
    const mark=units.find(u=>visible(u)&&u.getBoundingClientRect().bottom>one('header').offsetHeight);
    if(value && !['block','inline'].includes(view()))one('label[for=inline]').click();
    filtered=value;update();
    if(mark&&visible(mark))jump(mark);
    else if(mark)jump(units.find(u=>visible(u)&&Number(u.dataset.key)>=Number(mark.dataset.key))||units.find(visible));
  }
  one('#only').onclick=()=>setFilter(true);
  one('#all').onclick=()=>setFilter(false);
  function describe(entry,box,limit){
    const common=entry.shared;
    for(const [key,p] of entry.parts){
      if(limit && !done(entry) && approved(key))continue;
      el('small',p.unit.title+' · '+(common?'双语共用':p.unit.closest('.zh')?'中文':'EN'),box);
      if(state.approvals[key]?.rejected)el('small','已拒绝，待处理',box);
      if(p.before)el('del',p.before.slice(0,limit),box);
      if(p.after)el('ins',p.after.slice(0,limit),box);
      if(!limit&&ambiguous.has(entry.id))decision(entry,[key],approved(key));
    }
  }
  function decision(entry,keys,yes,together=false){
    const label=together?(yes?'撤销本组批准':'批准以上改动'):(yes?'撤销批准':'批准此处');
    const individual=ambiguous.has(entry.id)&&!together;
    function decide(accept,rejected=false){
      const at=Math.max(Date.now(),...keys.map(k=>(state.approvals[k]?.at||0)+1));
      for(const key of keys)state.approvals[key]={yes:accept,rejected,at};
      save();update();review(entry.id);
    }
    button(label,()=>decide(!yes),individual?'':'approve');
    if(!yes){
      const rejected=keys.every(k=>state.approvals[k]?.rejected);
      button(rejected?'撤销拒绝':together?'拒绝以上改动':'拒绝此处',
        ()=>decide(false,!rejected),individual?'':'reject');
    }
  }
  function review(id){
    const entry=edits.get(id);
    if(!entry)return;
    document.dispatchEvent(new CustomEvent('reviewfocus',{detail:id}));
    show('修订详情');
    if(ambiguous.has(id))el('small','同一句中的改动无法逐一配对，已合并定位。请核对以下各项。');
    describe(entry,panel);
    if(!ambiguous.has(id))decision(entry,[...entry.parts.keys()],done(entry));
    else if([...entry.parts.values()].filter(p=>p.unit.closest('.en')).length===1)
      decision(entry,[...entry.parts.keys()],done(entry),true);
    if(done(entry))el('small','已批准。后续批次仍保留修订后的正文。');
    button('返回列表',()=>listEdits(done(entry)));
  }
  function listEdits(completed=false){
    show(completed?'本稿已批准':'待审修订');
    button(completed?'查看待审':'查看已批准',()=>listEdits(!completed));
    let count=0;
    const ordered=[...edits.values()].filter(relevant);
    ordered.sort((a,b)=>a.unit.dataset.key-b.unit.dataset.key);
    for(const entry of ordered){
      if(done(entry)!==completed)continue;
      count++;
      const b=button('',()=>{
        if(!['inline','block'].includes(view()))one('label[for=inline]').click();
        if(completed&&filtered)setFilter(false);
        const marker=many('[data-group="'+entry.id+'"]',main).find(visible);
        jump(marker||entry.units.find(visible));
        review(entry.id);
      });
      b.className='snippet';
      describe(entry,b,120);
    }
    if(!count)el('p',completed?'本稿尚无批准记录。':'没有待审修改。');
  }
  one('#edits').onclick=()=>listEdits();
  // 放大只展示原图。修订详情仍可从图旁的标记或查看器中打开。
  function enlarge(img,point){
    const dialog=el('dialog','',document.body);
    dialog.id='zoomViewer';
    dialog.setAttribute('aria-label','图片查看器');
    const bar=el('div','',dialog);
    el('strong',img.alt,bar);
    const minus=button('−',()=>zoom(scale/1.25),'',bar);
    minus.setAttribute('aria-label','缩小');
    const value=el('output','',bar);
    const plus=button('+',()=>zoom(scale*1.25),'',bar);
    plus.setAttribute('aria-label','放大');
    button('适应窗口',()=>zoom(fit),'',bar);
    const edit=img.closest('[data-group]');
    if(edit && ['inline','block'].includes(view())){
      button('修订详情',()=>{dialog.close();review(edit.dataset.group)},'',bar);
    }
    button('关闭',()=>dialog.close(),'',bar).autofocus=true;
    const area=el('div','',dialog), pic=el('img','',area);
    pic.alt=img.alt;pic.src=img.currentSrc||img.src;pic.draggable=false;
    const original=img.getBoundingClientRect();
    dialog.showModal();
    const fit=Math.min(area.clientWidth/img.naturalWidth,area.clientHeight/img.naturalHeight);
    let scale=fit,drag;
    function zoom(next,x=area.clientWidth/2,y=area.clientHeight/2){
      const frame=area.getBoundingClientRect(),prev=pic.getBoundingClientRect();
      const anchor=point||[(x+frame.left-prev.left)/prev.width,(y+frame.top-prev.top)/prev.height];
      point=null;
      const max=Math.max(4,fit*6);
      scale=Math.max(fit,Math.min(max,next));
      pic.style.width=img.naturalWidth*scale+'px';
      pic.style.height=img.naturalHeight*scale+'px';
      area.scrollLeft=anchor[0]*pic.offsetWidth-x;
      area.scrollTop=anchor[1]*pic.offsetHeight-y;
      value.value=Math.round(scale*100)+'%';
      minus.disabled=scale===fit;plus.disabled=scale===max;
      pic.classList.toggle('movable',scale>fit);
    }
    const current=original.width/img.naturalWidth;
    zoom(img.classList.contains('facsimile')||fit<=current?Math.max(fit,current*1.65):fit);
    area.onwheel=e=>{
      e.preventDefault();
      const box=area.getBoundingClientRect();
      zoom(scale*Math.exp(-Math.sign(e.deltaY)*.17),e.clientX-box.left,e.clientY-box.top);
    };
    pic.onpointerdown=e=>{
      if(e.button!==0||scale<=fit)return;
      pic.setPointerCapture(e.pointerId);
      drag=[area.scrollLeft+e.clientX,area.scrollTop+e.clientY];
    };
    pic.onpointermove=e=>{
      if(drag){area.scrollLeft=drag[0]-e.clientX;area.scrollTop=drag[1]-e.clientY}
    };
    pic.onlostpointercapture=()=>{drag=null};
    area.onclick=e=>{if(e.target===area)dialog.close()};
    dialog.onclose=()=>dialog.remove();
  }
  for(const img of many('main img.graphic-preview,main img.facsimile')){
    img.tabIndex=0;img.title='点击放大';
    img.setAttribute('role','button');
    img.setAttribute('aria-label','放大查看'+img.alt);
    img.onkeydown=e=>{
      if(img.naturalWidth&&(e.key==='Enter'||e.key===' ')){e.preventDefault();enlarge(img,[.5,.5])}
    };
  }
  main.addEventListener('click',ev=>{
    const page=ev.target.closest('.page-wrap');
    const img=page?one('img',page):ev.target.closest('img.graphic-preview');
    if(img&&img.naturalWidth&&noneSelected()&&!ev.target.closest('.page-text span')){
      const rect=img.getBoundingClientRect();
      enlarge(img,page?[(ev.clientX-rect.left)/rect.width,(ev.clientY-rect.top)/rect.height]:[.5,.5]);
      return;
    }
    const t=ev.target.closest('[data-edit]');
    if(t&&!t.classList.contains('accepted')&&noneSelected()&&['inline','block'].includes(view()))review(t.dataset.group);
  });

  function noneSelected(){return !getSelection()?.toString().trim()}
  function remember(){
    const s=getSelection();
    if(!s?.rangeCount||noneSelected())return;
    savedSelection=null;
    const r=s.getRangeAt(0), start=r.startContainer;
    const u=(start.nodeType===Node.ELEMENT_NODE?start:start.parentElement).closest('.unit,.page-text');
    if(!u||!main.contains(u)||!main.contains(r.endContainer))return;
    const lang=u.closest('.en')?'en':'zh';
    const quote=s.toString().trim();
    if(!quote)return;
    const pos=u.innerText.indexOf(quote);
    // Only visible markers intersecting the selection count. A paragraph can hold many edits.
    const scope=u.contains(r.endContainer)?u:main;
    const touched=many('[data-edit]',scope).filter(n=>r.intersectsNode(n)&&visible(n));
    const selected=[...new Set(touched.map(n=>n.dataset.edit))];
    savedSelection={quote,lang,edits:selected,view:view(),proof:one('input[name=proof]:checked')?.id,label:u.title||u.dataset.key||'',
      prefix:pos<0?'':u.innerText.slice(Math.max(pos-40,0),pos),
      suffix:pos<0?'':u.innerText.slice(pos+quote.length,pos+quote.length+40)};
    one('#createNote').classList.add('ready');
  }
  main.addEventListener('mouseup',remember);
  main.addEventListener('keyup',remember);
  document.addEventListener('selectionchange',()=>{
    if(!noneSelected())remember();
    else if(!one('#noteText'))one('#createNote').classList.remove('ready');
  });
  const drafts=new Map();
  let pendingAnchor;
  one('#createNote').onpointerdown=e=>{remember();e.preventDefault()};
  one('#createNote').onclick=()=>{
    remember();
    const anchor=noneSelected()?pendingAnchor:savedSelection;
    if(!anchor){say('请先选中稿件中的文字');return}
    editNote(null,anchor);
  };
  function editNote(id,anchor){
    show(id?'编辑批注':'添加批注');
    el('blockquote',anchor.quote);
    const field=el('textarea','');field.id='noteText';field.placeholder='输入批注…';field.setAttribute('aria-label','批注内容');
    const draft=id||JSON.stringify(anchor);
    field.value=drafts.get(draft)??(id?state.notes[id].text:'');
    function discard(){
      drafts.delete(draft);
      if(!id){pendingAnchor=null;one('#createNote').textContent='添加批注'}
    }
    field.oninput=()=>{
      if(!field.value.trim()){discard();return}
      drafts.set(draft,field.value);
      if(!id){pendingAnchor=anchor;one('#createNote').textContent='添加批注 · 草稿'}
    };
    button('保存批注',()=>{
      if(!field.value.trim()){field.focus();return}
      const uid=id||Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
      state.notes[uid]={anchor,text:field.value,at:Date.now()};
      discard();save(!id);update();
      if(id)listNotes();
      else addedNote();
    },'saveNote');
    button('取消',()=>{discard();listNotes()});field.focus();
  }
  function locate(a){
    if(filtered)setFilter(false);
    if(['block','inline','old','new','pages'].includes(a.view)&&one('#'+a.view))
      one('label[for='+a.view+']').click();
    if(a.view==='pages'&&['proofOld','proofDiff','proofNew'].includes(a.proof)&&one('#'+a.proof))
      one('label[for='+a.proof+']').click();
    if(one('#both'))one('label[for=both]').click();
    const blocks=many('.'+(a.lang==='zh'?'zh':'en')+' .unit, .page-text.'+(a.lang==='zh'?'zh':'en')).filter(visible);
    const matches=blocks.filter(x=>x.innerText.includes(a.quote));
    const exact=matches.filter(x=>x.innerText.includes(a.prefix+a.quote+a.suffix));
    const u=exact.length===1?exact[0]:matches.length===1?matches[0]:null;
    if(!u){say('原选区已变化或存在多处匹配，已保留原引文');return}
    jump(u);
    const walker=document.createTreeWalker(u,NodeFilter.SHOW_TEXT);
    let text='',node;const spans=[];
    while((node=walker.nextNode())){
      if(!visible(node.parentElement))continue;
      spans.push([node,text.length]);text+=node.data;
    }
    const whole=a.prefix+a.quote+a.suffix,at=text.indexOf(whole);
    const start=at<0?text.indexOf(a.quote):at+a.prefix.length,end=start+a.quote.length;
    if(start<0||text.indexOf(at<0?a.quote:whole,(at<0?start:at)+1)>=0)return;
    const range=new Range();
    for(const [n,k] of spans){
      if(k<=start&&k+n.length>start)range.setStart(n,start-k);
      if(k<end&&k+n.length>=end)range.setEnd(n,end-k);
    }
    const s=getSelection();s.removeAllRanges();s.addRange(range);
  }
  // 已删批注仅留在本页内存。存储和导出只保留删除时间。
  const removed=new Map(), toast=one('#undoNotice');
  let timer, recentId;
  function restore(id){
    const item=removed.get(id);
    if(!item)return;
    if(id===recentId)toast.hidden=true;
    removed.delete(id);
    if(state.notes[id]?.deleted && state.notes[id].at===item.at){
      state.notes[id]={...item.note,at:Math.max(Date.now(),item.at+1)};
      save(); update();
      if(persistent)say('已恢复批注');
    }else say('这条批注已在其他位置更新');
    if(one('#recent'))listNotes();
  }
  function removeNote(id){
    const note=state.notes[id], at=Math.max(Date.now(),note.at+1);
    removed.set(id,{note,at});
    state.notes[id]={deleted:true,at};
    save();update();listNotes();
    recentId=id;
    toast.hidden=false;
    clearTimeout(timer);
    timer=setTimeout(()=>{toast.hidden=true},10000);
  }
  one('#undoDelete').onclick=()=>restore(recentId);
  function listNotes(){
    show('批注');
    if(!notes().length)el('p','选中稿件中的文字，再点“添加批注”。');
    let suffix='';
    for(const [id,r] of notes().sort((a,b)=>b[1].at-a[1].at)){
      const card=el('section','');
      el('small',r.anchor.label,card);el('blockquote',r.anchor.quote,card);el('p',r.text,card);
      button('定位',()=>locate(r.anchor),'',card);
      button('修改',()=>editNote(id,r.anchor),'editNote'+suffix,card);
      button('删除',()=>removeNote(id),'deleteNote'+suffix,card);
      suffix='-'+id;
    }
    if(removed.size){
      const box=el('details','');box.id='recent';
      el('summary','最近删除（'+removed.size+'）',box);
      el('small','刷新或关闭页面后清空',box);
      for(const [id,{note}] of [...removed].reverse()){
        const card=el('section','',box);
        el('blockquote',note.anchor.quote,card);el('p',note.text,card);
        button('恢复',()=>restore(id),'',card);
      }
    }
  }
  one('#notes').onclick=listNotes;
  function download(){
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([JSON.stringify(state,null,2)],{type:'application/json'}));
    link.download='review-state.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
  one('#history').onclick=()=>{
    show('审阅记录');
    el('p',persistent?'批注和批准保存在当前浏览器。更换路径、浏览器或设备前请导出。':'无法使用本机存储，请在关页前导出。');
    button('导出记录',download,'exportState');
    const input=el('input','');input.id='upload';input.type='file';input.accept='.json';input.hidden=true;
    button('导入记录',()=>input.click());
    input.onchange=async()=>{
      if(!input.files.length)return;
      try{merge(JSON.parse(await input.files[0].text()));save();update();if(persistent)say('已合并同一稿件的记录')}
      catch{say('记录格式错误或不属于本稿本批')}
    };
    if(git){
      el('small','生成时间 '+config.stamp);
      function showSource(name,source){
        const section=el('details','');el('summary',name,section);
        section.ontoggle=()=>{if(section.open&&!one('pre',section))el('pre',source,section)};
      }
      showSource(config.reviewPatch!==undefined?'本批原始 Git 差异':'原始 Git 差异（含已批准项）',config.patch||'无源文改动');
      if(config.reviewPatch!==undefined)showSource('审阅差异（含上批未点名修订）',config.reviewPatch||'无源文改动');
      for(const [file,text] of Object.entries(config.sources))showSource(file,text);
    }
  };
  const toc=one('#toc'), contents=one('#contents');
  let links=[], currentLink, frame;
  function markCurrent(selected){
    if(!selected || currentLink===selected)return;
    currentLink?.removeAttribute('aria-current');
    currentLink=selected;
    selected.setAttribute('aria-current','location');
    if(!toc.matches(':hover,:focus-within')){
      const y=selected.offsetTop;
      if(y<toc.scrollTop+58 || y+selected.offsetHeight>toc.scrollTop+toc.clientHeight)
        toc.scrollTop=y-70;
    }
  }
  function trackSection(){
    if(toc.hidden || frame)return;
    frame=requestAnimationFrame(()=>{
      frame=null;
      let active;
      const top=one('header').offsetHeight+35;
      for(const [link,target] of links){
        if(!visible(target))continue;
        if(target.getBoundingClientRect().top>top)break;
        active=link;
      }
      markCurrent(active||links[0]?.[0]);
    });
  }
  function toggleToc(){
    const top=one('header').offsetHeight;
    const anchor=many('.paper .unit,.page-wrap',main).find(u=>visible(u)&&u.getBoundingClientRect().bottom>top);
    const y=anchor?.getBoundingClientRect().top;
    if(toc.hidden)openToc();else hideToc();
    if(anchor&&scrollY>0)window.scrollBy(0,anchor.getBoundingClientRect().top-y);
    trackSection();
  }
  function hideToc(){
    toc.hidden=true;
    contents.setAttribute('aria-expanded','false');
  }
  function openToc(){
    links=[];currentLink=null;
    const oldScroll=toc.scrollTop;
    toc.replaceChildren();
    const top=el('div','',toc);top.className='panel-head';
    el('strong','目录',top);button('收起',toggleToc,'',top);
    const item=(level,title,target)=>{
      if(!target || !title)return;
      const link=button(title,()=>{
        if(filtered && target.classList.contains('omit'))setFilter(false);
        target.scrollIntoView({block:'start',behavior:'instant'});
        markCurrent(link);
      },'',toc);
      links.push([link,target]);
      link.className=level===1?'toc-item toc-root':'toc-item';
      if(title.startsWith('− '))link.classList.add('removed-title');
      link.style.setProperty('--depth',Math.max(0,level-1));
    };
    if(view()==='pages'||native){
      const version=one('input[name=proof]:checked')?.id.slice(5).toLowerCase();
      const pages=many(native?'.spread.unit':'.page-wrap',version?one('[data-proof="'+version+'"]'):main).filter(visible);
      const entries=config.indexes?.[version]?.toc || [];
      for(const [depth,title,page] of entries){
        const deleted=/\\sout@orig/.test(title)&&!/\\uline/.test(title);
        const label=title.replace(/~/g,' ').replace(/\\DIFdelbegin[\s\S]*?\\DIFdelend/g,' ')
          .replace(/\\color\s*\{[^{}]*\}|\\[a-zA-Z@]+|[{}$]/g,'').replace(/\s+/g,' ').trim();
        item(depth,(deleted?'− ':'')+label,pages[page-1]);
      }
      if(!one('.toc-item',toc))pages.forEach((page,i)=>item(1,'第 '+(i+1)+' 页',page));
    }else{
      const seen=new Set();
      const preferred=one('#chinese:checked')?'.zh':'.en';
      for(const u of units.filter(u=>headingLevel(u)).sort((a,b)=>Number(a.dataset.key)-Number(b.dataset.key)||
          Number(!!b.closest(preferred))-Number(!!a.closest(preferred)))){
        const key=u.dataset.key, role=config.meta?.[Number(key)-1]?.role;
        if(seen.has(key)||!inLanguage(u)||['paragraph','subparagraph'].includes(role))continue;
        const removed=u.classList.contains('removed'), original=view()==='old';
        if(original ? u.classList.contains('added') :
            removed && (view()==='new'||u.classList.contains('resolved')))continue;
        const copy=(one('.inline',u)||u).cloneNode(true);
        many('small,.split',copy).forEach(n=>n.remove());
        many(original?'ins':removed?'ins:not(.accepted),del.accepted':'del',copy).forEach(n=>n.remove());
        const text=copy.textContent.trim();
        if(!text)continue;
        seen.add(key);
        item(role==='subsubsection'?3:Math.max(1,headingLevel(u)-1),(removed&&!original?'− ':'')+text,u);
      }
    }
    if(!one('.toc-item',toc))el('p','本稿未识别到章节标题。',toc);
    toc.hidden=false;contents.setAttribute('aria-expanded','true');
    toc.scrollTop=oldScroll;trackSection();
  }
  contents.onclick=toggleToc;
  window.addEventListener('scroll',trackSection,{passive:true});
  window.addEventListener('resize',trackSection);
  document.addEventListener('reviewupdate',()=>{if(!toc.hidden)openToc()});
  // Capture before the clicked revision opens its own details.
  function dismissOutside(ev){
    if(!panel.hidden&&!panel.contains(ev.target))close();
  }
  document.addEventListener('pointerdown',dismissOutside,true);
  document.addEventListener('click',dismissOutside,true);
  one('#printProof').onclick=()=>window.print();
  document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!one('#zoomViewer[open]')){if(!panel.hidden)close();else if(!toc.hidden)toggleToc()}});
  document.addEventListener('change',ev=>{
    if(!ev.target.matches('input[type=radio]'))return;
    if(ev.target.name==='proof'){if(!toc.hidden)openToc();return}
    if(!['block','inline'].includes(view()))filtered=false;
    update();
  });
  window.addEventListener('storage',ev=>{if(ev.key===key&&ev.newValue){
    try{merge(JSON.parse(ev.newValue));update()}catch{say('请核对审阅记录')}
  }});
  update();
})();

// 在原排版页的版心上定位可选择的 PDF 文字。仅测量临近视口的页面。
(() => {
  const context=document.createElement('canvas').getContext('2d');
  const visible=new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(!entry.isIntersecting)continue;
      const layer=entry.target;
      context.font='16px "Times New Roman",serif';
      for(const s of layer.children){
        const width=parseFloat(s.style.width)/100;
        const height=parseFloat(s.style.height)/100*layer.offsetHeight/layer.offsetWidth;
        const ratio=context.measureText(s.textContent).width/16;
        s.style.fontSize=(100*height)+'cqw';
        s.style.transform='scaleX('+(width/(ratio*height||1))+')';
      }
      visible.unobserve(layer);
    }
  },{rootMargin:'500px'});
  document.querySelectorAll('.page-text').forEach(el=>visible.observe(el));
})();
