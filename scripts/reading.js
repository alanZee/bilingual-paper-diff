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
    const expr=input.replace(/\\(?:label|color)\{[^{}]*\}|\\(?:notag|nonumber)\b/g,'')
      .replace(/\\Call\{([^{}]*)\}\{(.*)\}\s*$/,'\\operatorname{$1}($2)')
      .replace(/\\begin\{(align|gather)\*?\}/,'\\begin{$1ed}')
      .replace(/\\end\{(align|gather)\*?\}/,'\\end{$1ed}').trim();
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
        if(/ref|cite/.test(cmd)){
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
      if(/^\\begin\{(?:equation|align|gather|displaymath)\*?\}|^\\\[|^\$\$/.test(t)){
        const body=t.replace(/^(?:\\begin\{(?:equation\*?|displaymath)\}|\\\[|\$\$)/,'')
          .replace(/(?:\\end\{(?:equation\*?|displaymath)\}|\\\]|\$\$)$/,'');
        const block=math(body,true);
        const tag=t.match(/\\label\{([^}]+)\}/)?.[1];
        if(index.labels?.[tag])block.append(span('eq-number','('+index.labels[tag]+')'));
        node.replaceWith(block);continue;
      }
      node.replaceWith(prose(node.data,index));
    }
  }
  document.addEventListener('reviewupdate',()=>{
    const original=document.querySelector('#old:checked');
    for(const n of document.querySelectorAll('.paper [data-old-ref]'))
      n.textContent=original?n.dataset.oldRef:n.dataset.newRef;
  });
})();
