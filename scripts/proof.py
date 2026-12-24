"""Keep floats and displayed mathematics intact while latexdiff marks prose."""
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
import re
import subprocess

from graphics import GRAPHIC
from objects import TABLE, FORMULA, GREEK, table_parts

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
    counts = Counter()
    end=0
    for m in OBJECT.finditer(source):
        parts.append(source[end:m.start()])
        name="wide" if m["wide"] else (m["env"] or "equation").rstrip("*")
        label=LABEL.search(m[0])
        key=(name,label[1] if label else "")
        counts[key]+=1
        key=(*key,counts[key])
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
\newcommand{\BpdNewMath}[1]{\mbox{\BpdNewCell{$#1$}}}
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


def tagged(text, name, old, number, labels=()):
    kind = {"wide":"Figure","figure":"Figure","table":"Table","tabular":"Table","tabularx":"Table",
            "algorithm":"Algorithm"}.get(name,"Equation")
    tag = ("Original" if old else "Revised")+" "+kind.lower()
    color = "BpdRed" if old else "BpdGreen"
    tint = "BpdOld" if old else "BpdNew"
    sign = "$-$ " if old else "$+$ "
    banner = (r"\par\noindent{\color{"+color+r"}\normalfont\sffamily\small\bfseries "
              +sign+(r"\sout{" if old else r"\uline{")+tag+r"}}\par"+"\n")
    begin = r"\begin{BpdObject}{"+tint+"}\n"+banner
    end = "\n"+r"\end{BpdObject}"+"\n"
    counter = "equation" if kind=="Equation" else kind.lower()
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


def redline(directory, old, new, previous, current):
    def visual(text):
        return re.sub(r'(?m)^[ \t]*%[^\n]*\n?', '', text).strip()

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
    for op,i,j,k,l in SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if op=="equal":
            for x,y in zip(range(i,j),range(k,l)):
                old_text,new_text=before[x],after[y]
                value=new_text
                if visual(old_text)!=visual(new_text):
                    old_text,new_text=local_marks(old_text,new_text)
                    value=(tagged(old_text,a[x][0],True,x,labels)+"\n"+
                           tagged(new_text,b[y][0],False,y))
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
    diff=proc.stdout.decode()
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
