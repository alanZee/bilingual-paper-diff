// Only replace text nodes in the reading views. Source and approval IDs stay intact.
(() => {
  const config=JSON.parse(document.getElementById('settings').textContent);
  const old=config.indexes?.old || {}, next=config.indexes?.new || {};
  const span=(cls,text='')=>{
    const el=document.createElement('span'); el.className=cls;el.textContent=text;return el;
  };
  function reference(cmd,keys,index) {
    if(cmd.startsWith('cite'))return keys.split(',').map(k=>{
      const item=index.citations?.[k.trim()];
      if(!item)return '['+k.trim()+']';
      return (cmd==='citet' && item[1]? item[1]+' ':'')+'['+item[0]+']';
    }).join(', ');
    const n=index.labels?.[keys] || keys;
    return cmd==='eqref'?'('+n+')':n;
  }
  function math(input,display=false) {
    const expr=input.replace(/\\(?:label|color)\s*\{[^{}]*\}|\\(?:notag|nonumber)\b/g,'')
      .replace(/\\Call\{([^{}]*)\}\{(.*)\}\s*$/,'\\operatorname{$1}($2)')
      .replace(/\\(begin|end)\{(align|gather)(at)?\*?\}/g,'\\$1{$2ed$3}').trim();
    const box=span(display?'display-math':'inline-math');
    try {
      katex.render(expr,box,{output:'mathml',displayMode:display,trust:false,
        strict:'ignore',throwOnError:true,maxExpand:500,maxSize:50});
      box.querySelectorAll('annotation').forEach(a=>a.remove());
    } catch {
      const details=document.createElement('details'), label=document.createElement('summary');
      details.className='unsupported-math';label.textContent='公式源码';
      details.append(label,document.createTextNode(input));box.append(details);
    }
    return box;
  }
  // 一条未修改的公式在两版中可能有不同编号。两栏和分块副本共用同一组编号。
  const displays=new Map();
  function collectDisplay(unit,node,block,source) {
    const env=source.match(/^\\begin\{(equation|align(?:at)?|gather)\}/)?.[1];
    if(!env)return;
    const parent=node.parentElement;
    const side=parent.closest('del,.before,.removed')?'old':parent.closest('ins,.after,.added')?'new':'both';
    const id=unit.dataset.key+side;
    if(!displays.has(id)){
      const grouped=env!=='equation';
      const labels=grouped?rowLabels(source):[source.match(/\\label\s*\{([^}]+)\}/)?.[1]];
      const slots=labels.map(key=>key===null?null:{key});
      displays.set(id,{side,grouped,slots,blocks:[]});
    }
    displays.get(id).blocks.push(block);
  }
  function rowLabels(source) {
    // 只在外层换行处分行。null 为免编号行，undefined 为没有标签的编号行。
    const tokens=/\\(begin|end)\{[^{}]+\}|\\label\s*\{([^{}]+)\}|\\(?:notag|nonumber)\b|\\\\|\\.|[{}]/g;
    let depth=0, key, skip=false;
    const labels=[];
    function finish(){
      // amsmath 会将免编号行开头的标签留给下一条带编号的公式。
      labels.push(skip?null:key);
      if(!skip)key=undefined;
      skip=false;
    }
    for(const [token,env,label] of source.matchAll(tokens)){
      if(env || token==='{' || token==='}'){
        depth+=env==='begin'||token==='{'?1:-1;
      }else if(depth===1){
        if(label)key=label;
        else if(token==='\\\\')finish();
        else if(token==='\\notag'||token==='\\nonumber')skip=true;
      }
    }
    if(!/\\\\\s*\\end\{[a-z]+\}$/.test(source))finish();
    return labels;
  }
  function resolveNumbers(side,index) {
    const slots=[];
    for(const display of displays.values()){
      if(display.side!=='both' && display.side!==side)continue;
      for(const slot of display.slots)if(slot){
        if(slot.key && Object.hasOwn(index.labels || {},slot.key))slot[side]=index.labels[slot.key];
        slots.push(slot);
      }
    }
    if(!config.facsimile || slots.every(s=>s[side]))return;
    // 仅从对应版本 PDF 的文字层补缺。先用已知编号确定栏边，再逐项核对完整序列。
    const known=new Set(slots.map(s=>s[side]).filter(Boolean));
    const marks=[], edges=new Map();
    for(const el of document.querySelectorAll('[data-proof="'+side+'"] .page-text span')){
      const value=el.textContent.trim().match(/^\(((?:[A-Za-z0-9]+[.-])*\d+[a-z]?)\)$/)?.[1];
      if(!value)continue;
      const right=parseFloat(el.style.left)+parseFloat(el.style.width);
      if(!Number.isFinite(right))continue;
      const edge=right.toFixed(1);
      marks.push({value,edge});
      if(known.has(value)){
        if(!edges.has(edge))edges.set(edge,new Set());
        edges.get(edge).add(value);
      }
    }
    const aligned=marks.filter(m=>edges.get(m.edge)?.size>=2);
    if(aligned.length!==slots.length || new Set(aligned.map(m=>m.value)).size!==slots.length)return;
    if(slots.some((s,i)=>s[side] && s[side]!==aligned[i].value))return;
    slots.forEach((s,i)=>s[side]=aligned[i].value);
  }
  function numberDisplay({side,grouped,slots,blocks}) {
    if(!slots.some(s=>s?.new || s?.old))return;
    for(const block of blocks){
      const tag=(slot,el)=>{
        if(!slot || (!slot.old && !slot.new))return;
        const number=side==='old'?slot.old:slot.new;
        const text=grouped?document.createElementNS(el.namespaceURI,'mtext'):span('');
        text.classList.add('eq-number');
        text.textContent=number?'('+number+')':'';
        if(side==='both' && slot.old!==slot.new){
          text.dataset.oldRef=slot.old?'('+slot.old+')':'';
          text.dataset.newRef=text.textContent;
        }
        el.append(text);
      };
      if(!grouped){tag(slots[0],block);continue}
      // 在原 MathML 行中加入编号列，分式和矩阵的行高由浏览器排版。
      const table=block.querySelector('semantics > mtable');
      if(!table || table.children.length!==slots.length)continue;
      block.classList.add('numbered-rows');
      const rows=Array.from(table.children);
      const cols=Math.max(...rows.map(row=>row.children.length));
      const cell=()=>document.createElementNS(table.namespaceURI,'mtd');
      rows.forEach((row,i)=>{
        while(row.children.length<cols)row.append(cell());
        row.prepend(cell());
        row.append(cell(),cell());
        tag(slots[i],row.lastElementChild);
      });
    }
  }
  const fragment=/(\$[^$\n]*\$|\\\([\s\S]*?\\\)|\\(?:eqref|ref|autoref|hyperref|cite[a-z]*|textbf|textit|emph|textsc|texttt|url|label|href|textsuperscript|textsubscript)(?:\[[^\]]*\])*\{[^{}]*\}(?:\{[^{}]*\})?)/g;
  function prose(s,index) {
    const frag=document.createDocumentFragment();
    for(const part of s.split(fragment)){
      if(!part)continue;
      if(part.startsWith('$')&&part.endsWith('$')&&part.length>1){frag.append(math(part.slice(1,-1)));continue}
      if(part.startsWith('\\(')&&part.endsWith('\\)')){frag.append(math(part.slice(2,-2)));continue}
      const tag=part.match(/^\\([a-z]+)(?:\[[^\]]*\])*\{([^{}]*)\}(?:\{([^{}]*)\})?$/);
      if(tag){
        const [,cmd,body,other]=tag;
        if(cmd==='label')continue;
        if(cmd==='hyperref'){frag.append(document.createTextNode(body));continue}
        if(/^(?:eqref|ref|autoref|cite[a-z]*)$/.test(cmd)){
          const primary=reference(cmd,body,index);
          const ref=span('crossref',primary);
          if(index===next && primary!==reference(cmd,body,old)){
            ref.dataset.oldRef=reference(cmd,body,old);ref.dataset.newRef=primary;
          }
          frag.append(ref);continue;
        }
        if(/^(textbf|textit|emph|textsc|texttt|url|href|textsuperscript|textsubscript)$/.test(cmd)){
          frag.append(span('tex-'+cmd,(other || body).replace(/\\([%_&#$])/g,'$1')));continue;
        }
      }
      frag.append(document.createTextNode(part.replace(/\\(?:normalfont|noindent|bfseries|itshape|raggedright|arraybackslash|displaystyle|protect)\b\s*/g,'')
        .replace(/\\item\b/g,"• ").replace(/\\(?:sep|par)\b/g,' · ').replace(/\\(?:quad|qquad)\b/g,' ')
        .replace(/\\[,;:]/g,' ').replace(/\\([%_&#$])/g,'$1').replace(/~/g,' ')));
    }
    return frag;
  }
  function table(source,index) {
    const wrap=span('table-scroll'), tab=document.createElement('table');
    // A starred tabular specifies width before its (possibly nested) column spec.
    const begin=source.match(/^\\begin\{tabular(\*?)\}/);
    let rows=source.slice(begin[0].length);
    for(let n=begin[1]?2:1;n>0;n--){
      rows=rows.replace(/^\s*(?:\[[^\]]*\]\s*)?/,'');
      if(!rows.startsWith('{'))break;
      let depth=1, i=1;
      for(;i<rows.length&&depth;i++){
        if(rows[i]==='\\'){i++;continue}
        if(rows[i]==='{')depth++;
        if(rows[i]==='}')depth--;
      }
      if(depth)break;
      rows=rows.slice(i);
    }
    const body=rows.replace(/\\end\{tabular\*?\}[\s\S]*/,'')
      .replace(/\\shortstack\{([^{}]*)\}/g,(_,x)=>x.replace(/\\\\/g,' '))
      .replace(/\\(?:hline|toprule|midrule|bottomrule)\b|\\(?:noalign|label)\{[^{}]*\}/g,'');
    for(const line of body.split(/\\\\(?:\[[^\]]*\])?/)){
      if(!line.trim())continue;
      const row=tab.insertRow();
      for(let value of line.split(/(?<!\\)&/)){
        const td=row.insertCell();
        value=value.trim().replace(/^\\multicolumn\{(\d+)\}\{(?:[^{}]|\{\})*\}\{(.*)\}$/s,(_,n,t)=>{td.colSpan=Number(n);return t});
        td.append(prose(value.replace(/^\{?\\raggedright\s+(.+?)\\par\}?$/s,'$1'),index));
      }
    }
    wrap.append(tab);return wrap;
  }
  function algorithm(source,index) {
    const box=span('algo-lines');
    let depth=0;
    for(const line of source.split(/\n(?=\s*\\(?:begin|end|Statex?|Require|Ensure|Return|For|If|Else|End\w+|Procedure|Function|While)\b)/).map(v=>v.replace(/\s*\n\s*/g,' '))){
      const match=line.trim().match(/^\\(\w+)\s*(.*)$/);
      if(!match || ['begin','end'].includes(match[1]))continue;
      const [,key,value]=match;
      if(key.startsWith('End'))depth=Math.max(0,depth-1);
      const row=span('algo-line');
      row.style.paddingInlineStart=(depth*1.15)+'em';
      const label={Require:'Input',Ensure:'Output',For:'for',If:'if',Return:'return',Else:'else',
        Function:'function',EndFunction:'end function',Procedure:'procedure',EndProcedure:'end procedure',EndFor:'end for',EndIf:'end if',While:'while',EndWhile:'end while'}[key];
      if(label)row.append(span('tex-textbf',label+' '));
      let t=value.replace(/\\hspace\{[^{}]*\}/g,'').replace(/\\Comment\{(.*)\}/,'  ▷ $1')
        .replace(/^\\Return\b/,'return ').replace(/^(return\s+)?\\Call\{(.*?)\}\{(.*)\}$/,'$1$2($3)');
      if(key==='Procedure'||key==='Function')t=t.replace(/^\{([^{}]*)\}\{(.*)\}$/,'$1($2)');
      else if(label)t=t.replace(/^\{(.*)\}$/,'$1');
      row.append(prose(t,index));box.append(row);
      if(["Procedure","Function","For","If","While"].includes(key))depth++;
    }
    return box;
  }
  for(const unit of document.querySelectorAll('.paper .unit')){
    const walker=document.createTreeWalker(unit,NodeFilter.SHOW_TEXT),nodes=[];
    while(walker.nextNode())nodes.push(walker.currentNode);
    for(const node of nodes){
      const t=node.data.trim();
      if(!/[\\$~]/.test(t)||node.parentElement.closest('small,.graphic-label'))continue;
      const index=node.parentElement.closest('del,.before,.removed') ? old : next;
      if(/^\\begin\{tabular\*?\}/.test(t)){node.replaceWith(table(t,index));continue}
      if(/^\\begin\{algorithmic\}/.test(t)){node.replaceWith(algorithm(t,index));continue}
      if(/^\\begin\{(?:equation|align(?:at)?|gather|displaymath)\*?\}|^\\\[|^\$\$/.test(t)){
        const body=t.replace(/^(?:\\begin\{(?:equation\*?|displaymath)\}|\\\[|\$\$)/,'')
          .replace(/(?:\\end\{(?:equation\*?|displaymath)\}|\\\]|\$\$)$/,'');
        const block=math(body,true);
        collectDisplay(unit,node,block,t);
        node.replaceWith(block);continue;
      }
      node.replaceWith(prose(node.data,index));
    }
  }
  resolveNumbers('old',old);
  resolveNumbers('new',next);
  displays.forEach(numberDisplay);
  displays.clear();
  document.addEventListener('reviewupdate',()=>{
    const original=document.querySelector('#old:checked');
    for(const n of document.querySelectorAll('.paper [data-old-ref]'))
      n.textContent=original?n.dataset.oldRef:n.dataset.newRef;
  });
})();
