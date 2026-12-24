// 离线审阅。只存用户的批注与决定，论文内容始终来自生成时的文件。
(() => {
  const one = (s, root=document) => root.querySelector(s);
  const many = (s, root=document) => Array.from(root.querySelectorAll(s));
  const panel=one('#panel'), status=one('#status'), main=one('main');
  const config=JSON.parse(one('#settings').textContent);
  const key='paper-review.v1.'+config.project;
  const state={version:1, project:config.project, approvals:{}, notes:{}};
  const edits=new Map(), units=many('.paper .unit[data-key]');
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
    if(!data || data.version!==1 || data.project!==config.project)
      throw Error('记录与这份手稿不匹配');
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
  function save(){
    try{
      read();
      const text=JSON.stringify(state);
      localStorage.setItem(key,text);
      if(localStorage.getItem(key)!==text)throw Error();
      persistent=true;say('已保存到此浏览器');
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
    if(['preamble','code'].includes(meta?.role))u.classList.add('tex');
    for(const t of many('[data-edit]',u)){
      const id=t.dataset.edit;
      if(!edits.has(id))edits.set(id,{unit:u,nodes:[],before:'',after:''});
      const e=edits.get(id);e.nodes.push(t);
      e[t.tagName==='DEL'?'before':'after']=t.textContent;
      t.title='查看此处修订';
    }
  }
  const pending=()=>Array.from(edits.keys()).filter(id=>!approved(id));
  const headingLevel=u=>({title:1,heading:2,subheading:3})[
    ['title','heading','subheading'].find(k=>u.classList.contains(k))]||0;

  function update(){
    const open=pending(), keep=new Set(), headings=[];
    for(const [id,entry] of edits){
      for(const node of entry.nodes)node.classList.toggle('accepted',approved(id));
    }
    for(const u of units){
      if(!one('[data-edit]',u))continue;
      const partial=!!one('[data-edit]:not(.accepted)',u);
      u.classList.toggle('resolved',!partial);
      if(partial)keep.add(u.dataset.key);
      const before=one('.before',u);
      // 若一段只批准一部分，旧段在批准处也采用新文，剩余的才是一对差异。
      if(before){
        const copy=one('.inline',u).cloneNode(true);
        many('ins:not(.accepted),del.accepted',copy).forEach(x=>x.remove());
        before.replaceChildren(...copy.childNodes);
      }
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
    one('#notes').textContent='批注 '+notes().length;
    one('#only').disabled=native;
    one('#edits').disabled=native;
    const page=view()==='pages';
    if(page && persistent){
      const pendingRebuild=Array.from(edits.keys()).some(id=>
        approved(id)!==(config.state?.approvals?.[id]?.yes===true));
      say(pendingRebuild?'原排版尚未同步本页的批准变动。请导出审阅记录后重新编译。':'原排版按生成时的版本显示');
    }else if(status.textContent.startsWith('原排版'))say('');
    document.body.classList.toggle('original-pages',page);
    if(noneSelected())one('#createNote').classList.remove('ready');
    document.dispatchEvent(new Event('reviewupdate'));
  }
  function show(title){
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
  function review(id){
    const entry=edits.get(id);
    if(!entry)return;

    document.dispatchEvent(new CustomEvent('reviewfocus',{detail:id}));
    show('修订详情');
    const {unit,before,after}=entry;
    el('small',unit.title+' · '+(unit.closest('.zh')?'中文':'EN'));
    if(unit.querySelector('.graphic-pair'))el('small','图件修订');
    if(before)el('del',before);
    if(after)el('ins',after);
    const yes=approved(id);
    button(yes?'撤销批准':'批准此处',()=>{
      state.approvals[id]={yes:!yes,at:Date.now()};
      save();update();review(id);
    },'approve');
    if(yes)el('small','已批准。后续批次仍保留修订后的正文。');
    button('返回列表',()=>listEdits(yes));
  }
  function listEdits(done=false){
    show(done?'本稿已批准':'待审修订');
    button(done?'查看待审':'查看已批准',()=>listEdits(!done));
    let count=0;
    const ordered=[...edits];
    if(matchMedia('(min-width:901px)').matches)
      ordered.sort((a,b)=>a[1].unit.dataset.key-b[1].unit.dataset.key);
    for(const [id,e] of ordered){
      if(approved(id)!==done)continue;
      count++;
      const b=button('',()=>{
        if(!['inline','block'].includes(view()))one('label[for=inline]').click();
        if(done&&filtered)setFilter(false);
        if(!visible(e.unit)&&one('#both'))one('label[for=both]').click();
        const marker=many('[data-edit]',e.unit).find(n=>n.dataset.edit===id&&visible(n));
        jump(marker||e.unit);review(id);
      });
      b.className='snippet';
      el('small',e.unit.title+' · '+(e.unit.closest('.zh')?'中文':'EN'),b);
      if(e.before)el('del',e.before.slice(0,120),b);
      if(e.after)el('ins',e.after.slice(0,120),b);
    }
    if(!count)el('p',done?'本稿尚无批准记录。':'没有待审修改。');
  }
  one('#edits').onclick=()=>listEdits();
  main.addEventListener('click',ev=>{
    const t=ev.target.closest('[data-edit]');
    if(t&&!t.classList.contains('accepted')&&noneSelected()&&['inline','block'].includes(view()))review(t.dataset.edit);
  });

  function noneSelected(){return !getSelection()?.toString().trim()}
  function remember(){
    const s=getSelection();
    if(!s?.rangeCount||noneSelected())return;
    savedSelection=null;
    const r=s.getRangeAt(0), u=r.startContainer.parentElement.closest('.unit,.page-text');
    if(!u||!main.contains(u)||!main.contains(r.endContainer))return;
    const lang=u.closest('.en')?'en':'zh';
    const quote=s.toString().trim();
    if(!quote)return;
    const pos=u.innerText.indexOf(quote);
    savedSelection={quote,lang,view:view(),proof:one('input[name=proof]:checked')?.id,label:u.title||u.dataset.key||'',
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
  one('#createNote').onpointerdown=e=>{remember();e.preventDefault()};
  one('#createNote').onclick=()=>{
    remember();
    if(!savedSelection||noneSelected()){say('请先选中稿件中的文字');return}
    editNote(null,savedSelection);
  };
  function editNote(id,anchor){
    show(id?'编辑批注':'添加批注');
    el('blockquote',anchor.quote);
    const field=el('textarea','');field.id='noteText';field.placeholder='输入批注…';field.setAttribute('aria-label','批注内容');
    field.value=id?state.notes[id].text:'';
    button('保存批注',()=>{
      if(!field.value.trim()){field.focus();return}
      const uid=id||Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
      state.notes[uid]={anchor,text:field.value,at:Date.now()};
      save();update();listNotes();
    },'saveNote');
    button('取消',listNotes);field.focus();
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
      catch{say('记录格式错误或不属于本稿')}
    };
    if(git){
      el('small','生成时间 '+config.stamp);
      function showSource(name,source){
        const section=el('details','');el('summary',name,section);
        section.ontoggle=()=>{if(section.open&&!one('pre',section))el('pre',source,section)};
      }
      showSource('原始 Git 差异（含已批准项）',config.patch||'无源文改动');
      for(const [file,text] of Object.entries(config.sources))showSource(file,text);
    }
  };
  one('#printProof').onclick=()=>window.print();
  document.addEventListener('keydown',ev=>{if(ev.key==='Escape')close()});
  document.addEventListener('change',ev=>{
    if(!ev.target.matches('input[type=radio]'))return;
    if(ev.target.name==='proof')return;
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
