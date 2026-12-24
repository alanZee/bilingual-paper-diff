"""Keep floats and displayed mathematics intact while latexdiff marks prose."""
from difflib import SequenceMatcher
from pathlib import Path
import re
import subprocess

from graphics import GRAPHIC
from objects import DISPLAY, math_key, TABLE, FORMULA, GREEK, table_parts

OBJECT = re.compile(
    r'(?ms)^[ \t]*(?:(?P<wide>\\twocolumn\s*\[\s*\{\s*\\begin\{minipage\}.*?\\end\{minipage\}\s*\}\s*\])|\\begin\{(?P<env>figure\*?|table\*?|algorithm\*?|equation\*?|'
    r'align(?:at)?\*?|gather\*?|multline\*?|displaymath|tabular\*?|tabularx)\}'
    r'.*?\\end\{(?P=env)\}|\\\[.*?\\\]|\$\$.*?\$\$)')
MARK = re.compile(r'\\BpdReviewObject\{(\d+)\}')
LABEL = re.compile(r'\\label\s*\{([^{}]+)\}')
INCLUDE = re.compile(r'\\(input|include)\s*\{([^{}]+)\}')


def flatten(files, entry):
    """Expand only the static sources already captured by the reader."""
    def insert(match):
        name = Path(match[2])
        if not name.suffix:
            name = name.with_suffix(".tex")
        content = flatten(files,name.as_posix())
        if match[1]=="include":
            return "\\clearpage\n"+content+"\n\\clearpage\n"
        return content
    parts=[]
    for line in files[entry].splitlines(keepends=True):
        comment=re.search(r"(?<!\\)%",line)
        stop=comment.start() if comment else len(line)
        parts.append(INCLUDE.sub(insert,line[:stop])+line[stop:])
    return "".join(parts)


def split(source):
    parts, keys, objects = [], [], []
    end=0
    for m in OBJECT.finditer(source):
        parts.append(source[end:m.start()])
        name="wide" if m["wide"] else (m["env"] or "equation").rstrip("*")
        label=LABEL.search(m[0])
        key=(name,label[1] if label else "")
        keys.append(key)
        objects.append(m[0])
        end=m.end()
    return parts+[source[end:]], keys, objects


STYLE = r"""
\definecolor{BpdRed}{rgb}{0.67,0.15,0.20}
\definecolor{BpdGreen}{rgb}{0.02,0.39,0.26}
\definecolor{BpdOld}{rgb}{1,.945,.94}
\definecolor{BpdNew}{rgb}{.925,.973,.953}
\definecolor{BpdMinus}{rgb}{1,.79,.77}
\definecolor{BpdPlus}{rgb}{.72,.93,.82}
\newcommand{\BpdOldCell}[1]{{\setlength\fboxsep{.5pt}\colorbox{BpdMinus}{\color{BpdRed}\sout{#1}}}}
\newcommand{\BpdNewCell}[1]{{\setlength\fboxsep{.5pt}\colorbox{BpdPlus}{\color{BpdGreen}\uline{#1}}}}
\newcommand{\BpdOldMath}[1]{\mbox{\BpdOldCell{$#1$}}}
\newcommand{\BpdNewMath}[1]{\mbox{\setlength\fboxsep{.5pt}\colorbox{BpdPlus}{\color{BpdGreen}$#1$}}}
\newcommand{\BpdInline}[1]{{\color{BpdGreen}#1}}
\newcommand{\BpdOldLine}[1]{\hbox{\color{BpdRed}%
  \setbox0=\hbox{$\displaystyle #1$}%
  \rlap{\raise.55ex\hbox{\rule{\wd0}{.5pt}}}\box0}}
\newcommand{\BpdNewLine}[1]{\hbox{\color{BpdGreen}$\displaystyle #1$}}
\newsavebox{\BpdBox}
\newenvironment{BpdObject}[1]{\par\smallskip\noindent
  \def\BpdTint{#1}\setlength\fboxsep{4pt}%
  \begin{lrbox}{\BpdBox}\begin{minipage}{\dimexpr\linewidth-2\fboxsep\relax}%
  \setlength\abovedisplayskip{3pt}\setlength\belowdisplayskip{2pt}%
  \setlength\abovecaptionskip{4pt}\setlength\belowcaptionskip{0pt}%
}{\end{minipage}\end{lrbox}\colorbox{\BpdTint}{\usebox{\BpdBox}}\par\smallskip}
"""


# 命令参数和标签原样保留。只给独立的数字、拉丁字母和希腊字母加标记。
ATOM = re.compile(r'\\(?:mathrm|label)\{[a-zA-Z:0-9.-]+\}|\\,|[\s.,()=<>*/+-]+|'
                  r'(\d+(?:\.\d+)?|[a-zA-Z]|\\(?:'+'|'.join(GREEK)+r')\b)')


def math_parts(body):
    parts=list(ATOM.finditer(body))
    if "".join(m[0] for m in parts)!=body:
        return [],[]
    return [m[0] if m[1] is None else None for m in parts],[m[0] for m in parts]


def local_marks(old,new):
    """只在结构相同且能确定对应位置时标记单元格或简单数学量。"""
    tables = [list(TABLE.finditer(t)) for t in (old,new)]
    if all(len(matches)==1 for matches in tables):
        a,b=(matches[0] for matches in tables)
        x,y=table_parts(a[0]),table_parts(b[0])
        if x and y and x[::2]==y[::2]:
            for i in range(1,len(x),2):
                if x[i]!=y[i]:
                    x[i]=r"\BpdOldCell{"+x[i]+"}"
                    y[i]=r"\BpdNewCell{"+y[i]+"}"
            return old[:a.start()]+"".join(x)+old[a.end():],new[:b.start()]+"".join(y)+new[b.end():]
    eqs=[FORMULA.fullmatch(t.strip()) for t in (old,new)]
    if all(eqs):
        left,right=(next(v for v in m.groups()[1:] if v is not None) for m in eqs)
        template,x=math_parts(left)
        alt,y=math_parts(right)
        if template and template==alt:
            for i,(v,w) in enumerate(zip(x,y)):
                if v!=w:
                    x[i]=r"\BpdOldMath{"+v+"}"
                    y[i]=r"\BpdNewMath{"+w+"}"
            def fill(source,match,parts):
                start,stop=match.span(match.lastindex)
                offset=len(source)-len(source.lstrip())
                return source[:offset+start]+"".join(parts)+source[offset+stop:]
            return fill(old,eqs[0],x),fill(new,eqs[1],y)
    return old,new


# Keep labels, alignment tabs and row boundaries outside the marked math boxes.
DISPLAY_BODY = re.compile(
    r'(\s*(?:\\begin\{(?:alignat\*?\}\s*\{\d+|[a-z]+\*?)\}|\\\[|\$\$))'
    r'(.*?)(\\end\{[a-z]+\*?\}|\\\]|\$\$)\s*$', re.S)
BREAK = re.compile(r'\\(begin|end)\{[a-zA-Z*]+\}|[{}&]|\\\\\*?(?:\s*\[[^]]*\])?|\\.')
META = re.compile(r'\\(?:label|tag\*?)\s*\{(?:[^{}]|\{[^{}]*\})*\}|\\(?:notag|nonumber)\b')
INNER = re.compile(r'(\s*(?:\\label\s*\{[^{}]*\}\s*)*\\begin\{(aligned|gathered|split)\}(?:\[[tbc]\])?)(.*)(\\end\{\2\}\s*(?:\\label\s*\{[^{}]*\}\s*)*)$',re.S)


def cells(body):
    """Only separate top-level alignment cells, never a nested matrix or argument."""
    depth=start=0
    for m in BREAK.finditer(body):
        if m[1] or m[0] in ('{','}'):
            depth += 1 if m[1]=='begin' or m[0]=='{' else -1
        elif not depth and (m[0]=='&' or m[0].startswith(r'\\')):
            yield body[start:m.start()],m[0]
            start=m.end()
    yield body[start:],''


def mark_display(text,old,other=None):
    """Color actual formulae. Do not decorate unchanged cells or their equation numbers."""
    def unpack(src):
        src=re.sub(r'(?m)(?<!\\)((?:\\\\)*)%[^\n]*',r'\1',src)
        match=DISPLAY_BODY.fullmatch(src)
        head,body,tail=match.groups()
        inner=INNER.fullmatch(body)
        if inner:
            head,body,tail=head+inner[1],inner[3],inner[4]+tail
        return head,list(cells(body)),tail

    head,parts,tail=unpack(text)
    peer=unpack(other)[1] if other else []
    same_shape=[sep[:1] for _,sep in peer]==[sep[:1] for _,sep in parts]
    command=r"\BpdOldLine" if old else r"\BpdNewLine"
    result=[head]
    for i,(cell,sep) in enumerate(parts):
        body=META.sub('',cell).strip()
        if (not body or (same_shape and math_key(cell)==math_key(peer[i][0]))
                or r"\BpdOldMath{" in body or r"\BpdNewMath{" in body):
            result.append(cell)
        else:
            # In amsmath a right-hand cell starts with an implicit empty atom.
            if i and parts[i-1][1]=='&':
                body='{}'+body
            result.append(command+'{'+body+'}')
            result.extend(m[0] for m in META.finditer(cell))
        result.append(sep)
    return ''.join(result)+tail


def tagged(text, name, old, number, labels=(), other=None):
    kind = {"wide":"Figure","figure":"Figure","table":"Table","tabular":"Table","tabularx":"Table",
            "algorithm":"Algorithm"}.get(name,"Equation")
    tag = ("Original" if old else "Revised")+" "+kind.lower()
    color = "BpdRed" if old else "BpdGreen"
    tint = "BpdOld" if old else "BpdNew"
    sign = "$-$ " if old else "$+$ "
    mark = r"\sout" if old else ("" if kind=="Equation" else r"\uline")
    banner = (r"\par\noindent{\color{"+color+r"}\normalfont\sffamily\small\bfseries "
              +sign+mark+"{"+tag+r"}}\par"+"\n")
    begin = r"\begin{BpdObject}{"+tint+"}\n"+banner
    end = "\n"+r"\end{BpdObject}"+"\n"
    counter = "equation" if kind=="Equation" else kind.lower()
    if kind=="Equation":
        text=mark_display(text,old,other)
        # A standalone removal has no revised equation number. Reusing the next
        # new number here would label several unrelated removals identically.
        if old and other is None and name=="equation" and not LABEL.search(text) and r"\tag" not in text:
            text=re.sub(r'(\\(?:begin|end))\{equation\}',r'\1{displaymath}',text)
    if old:
        text=LABEL.sub(lambda m:r"\relax{}" if m[1] in labels else m[0],text)
    if name in ("figure","table","algorithm"):
        # 浮动体本身留在外层，不能嵌套进盒子。横跨双栏的对象保留原宽度。
        m=re.match(r'\s*\\begin\{[a-z]+\*?\}(?:[ \t]*\[[^\]]*\])?',text)
        stop=text.rfind(r"\end{")
        text=text[:m.end()]+"\n"+begin+text[m.end():stop]+end+text[stop:]
    elif name in ("equation","displaymath","tabular","tabularx"):
        text=begin+text+end
    else:
        # 跨页对齐环境保留断页能力。
        label = r"\noindent\colorbox{"+tint+r"}{\parbox{\dimexpr\linewidth-2\fboxsep\relax}{"+banner+"}}"+r"\par"+"\n"
        if name=="wide":
            text=re.sub(r'(\\begin\{minipage\}\{[^{}]*\})',lambda m:m[1]+"\n"+label,text,count=1)
        else:
            text=label+text
    if not old:
        return text
    # Keep counters, cross-references and labels of the revised document.
    return (r"\begingroup\edef\BpdSaved{\arabic{"+counter+r"}}"
            r"\expandafter\def\csname theH"+counter+r"\endcsname{old."+str(number)+r".\arabic{"+counter+r"}}"+"\n"
            +text+"\n"+r"\setcounter{"+counter+r"}{\BpdSaved}\endgroup")


def visual(name,text):
    if name in DISPLAY:
        return math_key(text)
    return re.sub(r'(?m)^[ \t]*%[^\n]*\n?', '', text).strip()


def matches(a,b,before,after):
    """Match intact objects first. Only pair replacements in the intervening gaps."""
    def signatures(keys,items):
        return [(name,visual(name,body)) for (name,_),body in zip(keys,items)]
    anchors=SequenceMatcher(None,signatures(a,before),signatures(b,after),autojunk=False)
    for op,i,j,k,l in anchors.get_opcodes():
        if op!='replace':
            yield op,i,j,k,l
            continue
        # Changed objects with a common label, or anonymous objects locally in order.
        for kind,x,y,u,v in SequenceMatcher(None,a[i:j],b[k:l],autojunk=False).get_opcodes():
            yield kind,i+x,i+y,k+u,k+v


# 仅在 latexdiff 的新增文字内分离行内公式，保留公式两侧正文的下划线。
INLINE_TOKEN = re.compile(
    r"(?<!\$)\$(?!\$)(?:\\.|[^$\\])+\$|\\\(.*?\\\)|"
    r"\\.|%[^\n]*|[{}]", re.S)


def separate_math(diff):
    result=[]
    start=0
    for opening in re.finditer(r"\\DIFadd(?:FL)?\{",diff):
        depth=1
        for m in INLINE_TOKEN.finditer(diff,opening.end()):
            token=m[0]
            if token=="{":
                depth+=1
            elif token=="}":
                depth-=1
                if not depth:
                    break
            elif depth==1 and token.startswith(("$",r"\(")):
                result.extend((diff[start:m.start()],r"}\BpdInline{",token,"}",opening[0]))
                start=m.end()
    return "".join(result)+diff[start:]


def redline(directory, old, new, previous, current):
    # Distinct filenames matter even when an author replaces a PDF in place.
    def old_resource(m):
        name=m[1]
        if name not in previous or previous[name]==current.get(name):
            return m[0]
        return m[0][:m.start(1)-m.start()]+ "bpd-original/"+previous[name][0]+"}"
    old=GRAPHIC.sub(old_resource,old)
    left, a, before=split(old)
    right, b, after=split(new)
    rendered={}
    labels=set(LABEL.findall(new))
    removed=set()
    def token(value):
        index=len(rendered)
        rendered[index]=value
        return r"\BpdReviewObject{"+str(index)+"}\n"
    # Matched objects share a placeholder. Never split an alignment,
    # caption or tabular environment into incomplete old/new token sequences.
    for op,i,j,k,l in matches(a,b,before,after):
        if op=="equal":
            for x,y in zip(range(i,j),range(k,l)):
                old_text,new_text=before[x],after[y]
                value=new_text
                if visual(a[x][0],old_text)!=visual(b[y][0],new_text):
                    old_text,new_text=local_marks(old_text,new_text)
                    value=(tagged(old_text,a[x][0],True,x,labels,new_text)+"\n"+
                           tagged(new_text,b[y][0],False,y,other=old_text))
                label=token(value)
                left[x]+=label
                right[y]+=label
        else:
            for x in range(i,j):
                removed.add(len(rendered))
                left[x]+=token(tagged(before[x],a[x][0],True,x,labels))
            for y in range(k,l):
                right[y]+=token(tagged(after[y],b[y][0],False,y))
    (directory/"before.tex").write_text("".join(left),encoding="utf-8")
    (directory/"after.tex").write_text("".join(right),encoding="utf-8")
    proc=subprocess.run(["latexdiff","--encoding=utf8","--math-markup=whole","--graphics-markup=both",
                         "--append-mboxsafecmd=ref,eqref,pageref,autoref",
                         "before.tex","after.tex"],cwd=directory,timeout=120,capture_output=True)
    if proc.returncode:
        raise ValueError("latexdiff 失败 · "+proc.stderr.decode(errors="replace")[-500:])
    diff=separate_math(proc.stdout.decode())
    diff="\n".join(line.replace(r"\color{blue}",r"\color{BpdGreen}").replace(
        r"\color{red}",r"\color{BpdRed}").replace(r"\uwave{",r"\uline{")
        if "%DIF PREAMBLE" in line else line for line in diff.splitlines())+"\n"
    diff=re.sub(r"(?m)^[ \t]*\\begin\{document\}",lambda m:STYLE+"\n"+m[0],diff,count=1)
    used=[]
    def expand(m):
        ix=int(m[1])
        if "%" in diff[diff.rfind("\n",0,m.start())+1:m.start()]:
            if ix not in removed:
                return ""
            used.append(ix)
            return "\n"+rendered[ix]+"\n%"
        used.append(ix)
        return "\n"+rendered[ix]+"\n"
    output=MARK.sub(expand,diff)
    def order(ids):
        return [i for i in ids if i in removed], [i for i in ids if i not in removed]
    if order(used) != order(rendered):
        raise ValueError("图表或公式的顺序未能与手稿对应，请检查源文")
    return output
