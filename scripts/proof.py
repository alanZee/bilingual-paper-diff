"""Keep floats and displayed mathematics intact while latexdiff marks prose."""
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
import re
import subprocess

from graphics import GRAPHIC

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


def tagged(text, name, old, number, labels=()):
    kind = {"wide":"Figure","figure":"Figure","table":"Table","tabular":"Table","tabularx":"Table",
            "algorithm":"Algorithm"}.get(name,"Equation")
    tag = ("Original" if old else "Revised")+" "+kind.lower()
    color = "BpdRed" if old else "BpdGreen"
    banner = r"\par\noindent{\color{"+color+r"}\normalfont\sffamily\small\bfseries "+tag+r"}\par"+"\n"
    counter = "equation" if kind=="Equation" else kind.lower()
    if old:
        text=LABEL.sub(lambda m:r"\relax{}" if m[1] in labels else m[0],text)
    if name=="wide":
        text=re.sub(r'(\\begin\{minipage\}\{[^{}]*\})',lambda m:m[1]+"\n"+banner,text,count=1)
    elif name in ("figure","table","algorithm"):
        text=re.sub(r'(\\begin\{[a-z]+\*?\}(?:[ \t]*\[[^\]]*\])?)',
                    lambda m: m[1]+"\n"+banner,text,count=1)
    else:
        text=banner+text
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
    colors=r"\definecolor{BpdRed}{rgb}{0.67,0.15,0.20}\definecolor{BpdGreen}{rgb}{0.02,0.39,0.26}"
    diff=re.sub(r"(?m)^[ \t]*\\begin\{document\}",lambda m:colors+"\n"+m[0],diff,count=1)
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
