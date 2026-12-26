"""在可核对的简单结构内标注。复杂 TeX 保留原结构。"""
import re

TABLE = re.compile(r'\\begin\{tabular\}\s*\{([lrc]+)\}(.*?)\\end\{tabular\}',re.S)
SEP = re.compile(r'\\\\|&|\\(?:hline|toprule|midrule|bottomrule)\b')
FORMULA = re.compile(r'\\begin\{(equation\*?|displaymath)\}(.*?)\\end\{\1\}|\\\[(.*?)\\\]|\$\$(.*?)\$\$',re.S)
GREEK = dict(zip("alpha beta gamma delta epsilon theta lambda mu nu pi rho sigma tau phi omega Gamma Delta Theta Lambda Pi Sigma Phi Omega".split(),
                 "αβγδεθλμνπρστφωΓΔΘΛΠΣΦΩ"))


def cells(text):
    """返回普通 tabular 的单元格在原字符串中的起止位置。"""
    tab = TABLE.fullmatch(text.strip())
    if not tab:
        return []
    start = text.index(tab[0]) + tab.start(2)
    end = start + len(tab[2])
    grid, row = [], []
    for sep in SEP.finditer(text,start,end):
        part = text[start:sep.start()]
        if re.search(r'[\\{}$#%_^~]',part):
            return []
        if sep[0] in (r"\\","&"):
            if not part.strip():
                return []
            row.append((start + len(part)-len(part.lstrip()),start+len(part.rstrip())))
            if sep[0] == r"\\":
                if len(row)!=len(tab[1]):
                    return []
                grid.append(row)
                row=[]
        elif part.strip():
            return []
        start=sep.end()
    return grid if not row and not text[start:end].strip() else []


def table_parts(text):
    """未变化的分隔符与单元格交替排列，避免重复数字造成相邻单元格错配。"""
    parts=[]
    p=0
    for row in cells(text):
        for i,j in row:
            parts.extend((text[p:i],text[i:j]))
            p=j
    return parts+[text[p:]] if parts else []


def readable(markup):
    """只转换已转义的文本和生成器插入的差异标签。"""
    if markup.startswith(("<del","<ins")):
        return re.sub(r'(<(del|ins)\b[^>]*>)(.*?)(</\2>)',
                      lambda m:m[1]+readable(m[3])+m[4],markup,flags=re.S)
    table=TABLE.fullmatch(markup.strip())
    if table:
        rows = re.split(r'\\\\',re.sub(r'\\(?:hline|toprule|midrule|bottomrule)\b','',table[2]))
        return '<span class="data-table" role="table">'+''.join(
            '<span role="row">'+''.join('<span role="cell">'+cell.strip()+'</span>'
            for cell in row.split('&amp;'))+'</span>' for row in rows if row.strip())+'</span>'
    eq=FORMULA.fullmatch(markup.strip())
    if not eq:
        return markup
    body=next(x for x in eq.groups()[1:] if x is not None).strip()
    body=re.sub(r'\\mathrm\{([a-zA-Z]+)\}',r'\1',body).replace(r'\,',' ')
    body=re.sub(r'\\([a-zA-Z]+)',lambda m:GREEK.get(m[1],m[0]),body)
    if re.search(r'[\\{}_^$%#~]',body):
        return markup
    return '<span class="math-line">'+re.sub(r'-(?=[0-9])','−',body)+'</span>'


DISPLAY = {"equation","displaymath","align","alignat","gather","multline"}
LABEL = re.compile(r'\\label\s*\{[^{}]*\}')


def strip_math_comments(source):
    """Remove whole comment lines with their newline so amsmath sees no paragraph."""
    source = re.sub(r'(?m)^[ \t]*%[^\n]*\n?', '', source)
    return re.sub(r'(?<!\\)((?:\\\\)*)%[^\n]*', r'\1', source)


def math_key(source):
    """Compare TeX math tokens, keeping explicit spacing and text but not labels."""
    body = strip_math_comments(source)
    body = LABEL.sub("",body).strip()
    if re.search(r'\\(?:text\w*|mbox|hbox|operatorname)\b',body):
        return body
    return tuple(re.findall(r'\\[A-Za-z@]+|\\.|[^\s]',body))
