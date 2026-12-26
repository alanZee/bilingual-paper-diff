"""Resolve static figures inside the manuscript tree and preserve them per round."""
import base64
import html
import io
import re
from pathlib import Path
import subprocess

GRAPHIC = re.compile(r'\\(?:includegraphics\*?|begin\{overpic\})\s*(?:\[[^\]]*\]\s*)?\{([^{}]+)\}')
PATHS = re.compile(r'\\graphicspath\s*\{((?:\s*\{[^{}]*\}\s*)+)\}')


def files_for(main, texts, base, prefix):
    if main.suffix.lower() != ".tex":
        return {}
    root = main.parent
    source = "\n".join(re.sub(r'(?<!\\)%[^\n]*', '', s) for s in texts.values())
    search = [""] + [folder for group in PATHS.findall(source) for folder in re.findall(r'\{([^{}]*)\}', group)]
    result = {}
    for raw in dict.fromkeys(GRAPHIC.findall(source)):
        if "\\" in raw or "#" in raw:
            continue
        for folder in search:
            name = Path(folder)/raw
            if name.is_absolute() or ".." in name.parts or not (root/name).resolve().is_relative_to(root):
                raise ValueError("图片须在手稿目录内 · "+raw)
            for suffix in ([""] if name.suffix else [".pdf", ".png", ".jpg", ".jpeg", ".eps"]):
                f = name.as_posix()+suffix
                if base:
                    ref = ("" if base=="index" else base)+":"+prefix+f
                    p = subprocess.run(["git","--no-optional-locks","-C",str(root),"show",ref],capture_output=True)
                    if p.returncode:
                        continue
                    data = p.stdout
                elif (root/f).is_file():
                    data = (root/f).read_bytes()
                else:
                    continue
                result[raw] = (f, data)
                break
            if raw in result:
                break
        if raw not in result:
            raise ValueError("找不到该版本引用的插图 · "+raw)
    return result


def encode(files):
    return {k:[name,base64.b64encode(data).decode()] for k,(name,data) in files.items()}


def decode(files,root):
    result = {}
    for raw,(name,data) in files.items():
        if Path(name).is_absolute() or ".." in Path(name).parts or not (root/name).resolve().is_relative_to(root):
            raise ValueError("起点图片路径无效")
        result[raw]=(name,base64.b64decode(data,validate=True))
    return result


PREVIEW_EDGE = 2800


def preview(asset):
    name, data = asset
    try:
        from PIL import Image
        if name.lower().endswith(".pdf"):
            import pypdfium2 as pdf
            with pdf.PdfDocument(data) as doc:
                page = doc[0]
                img = page.render(scale=min(10,PREVIEW_EDGE/max(page.get_size()))).to_pil().copy()
                page.close()
        elif name.lower().endswith((".png",".jpg",".jpeg",".webp")):
            img = Image.open(io.BytesIO(data))
        else:
            return ""
        img.thumbnail((PREVIEW_EDGE,PREVIEW_EDGE))
        out=io.BytesIO()
        img.save(out, format="PNG")
        return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode()
    except (ImportError, OSError, ValueError):
        return ""


# Preserve the text edit ID when only the width factor changes.
WIDTH = re.compile(r'(?<=[,\[])\s*width\s*=\s*((?:\d+(?:\.\d*)?|\.\d+)?)\s*\\(textwidth|linewidth|columnwidth)\s*(?=[,\]])')
RELATIVE = {"textwidth":"正文宽度","columnwidth":"栏宽","linewidth":"行宽"}
SIZE_STYLE = """
.figure-width {display:block;text-indent:0;text-align:center;font:13px/1.6 var(--sans)}
.figure-width del,.figure-width ins {padding:.1em .4em}
.figure-width del {background:var(--old-block)}
.figure-width ins {background:var(--new-block)}
.graphic-preview.resized {width:var(--new-size);max-height:none;height:auto}
body:has(#old:checked) .graphic-preview.resized {width:var(--old-size)}
body:has(#old:checked,#new:checked) .figure-width,.resolved .figure-width {display:none}
"""


def width_change(a, b):
    """A single static image, otherwise identical instructions and a changed width."""
    if not (GRAPHIC.fullmatch(a) and GRAPHIC.fullmatch(b)):
        return
    old, new = WIDTH.search(a), WIDTH.search(b)
    if not old or not new or old[2] != new[2] or old[1] == new[1]:
        return
    if a[:old.start(1)] != b[:new.start(1)] or a[old.end(1):] != b[new.end(1):]:
        return
    sizes = [float(m[1] or 1)*100 for m in (old,new)]
    if all(0 < n <= 1000 for n in sizes):
        return RELATIVE[old[2]], f"{sizes[0]:g}%", f"{sizes[1]:g}%"


def resized(widths, uid, url):
    """One preview and one review decision shared by both reading columns."""
    ref, old, new = widths
    img = (f'<img class="graphic-preview resized" style="--old-size:{old};--new-size:{new}" '
           f'src="{html.escape(url)}" alt="插图">') if url else "图片预览不可用，请查看原排版"
    return (f'<span class="figure-width">图宽（占{ref}） '
            f'<del data-edit="{uid}">{old}</del> <ins data-edit="{uid}">{new}</ins></span>'+img)


def _proof_plot(page, side, number):
    """Locate a plot preceding its caption at the top of an archived PDF page."""
    start = page.find(f'<section data-proof="{side}">')
    if start < 0 or not number:
        return
    end = page.find('</section>',start)
    captions = list(re.compile(r'>Fig(?:ure|\.)\s+'+re.escape(str(number))+r'(?=[.:\s])').finditer(page,start,end))
    if len(captions) != 1:
        return
    pos = captions[0].start()
    at = page.rfind('<div class="page-wrap en">',start,pos)
    if at < 0:
        return
    before = page[at:pos]
    image = re.search(r'<img class="facsimile en" [^>]*?width="(\d+)" height="(\d+)" [^>]*?src="(data:image/(?:webp|png);base64,[A-Za-z0-9+/=]+)"',before)
    marks = re.findall(r'<span style="left:([\d.]+)%;top:([\d.]+)%;width:[\d.]+%;height:([\d.]+)%">([^<]+)</span>',before)
    cap = re.search(r'top:([\d.]+)%;[^<>]+$',before)
    if image and cap and len(marks) >= 8:
        return image, marks, float(cap[1])


def _archived_preview(page, info, index, source, widths):
    """Use this review's own PDF only. Never read a newer working-tree figure."""
    meta = info["meta"][index]
    lines = info["sources"][meta["file"]].splitlines()
    at = meta["line"]-1
    if lines[at].strip() != source:
        return ""
    rest = "\n".join(lines[at+1:]).partition(r"\end{figure")[0]
    labels = re.findall(r"\\label\{([^{}]+)\}",rest)
    if len(labels) != 1 or GRAPHIC.search(rest):
        return ""
    def find(side):
        number = info.get("indexes",{}).get(side,{}).get("labels",{}).get(labels[0])
        return _proof_plot(page,side,number)
    old, new = find("old"), find("new")
    if not old or not new or len(old[1]) != len(new[1]):
        return ""
    # Only a single translated and uniformly scaled set of labels may precede the caption.
    ratio = float(widths[2][:-1])/float(widths[1][:-1])
    for a,b in zip(old[1],new[1]):
        if a[3] != b[3]:
            return ""
        for axis in (0, 1):
            before = float(a[axis]) - float(old[1][0][axis])
            after = float(b[axis]) - float(new[1][0][axis])
            if abs(after - ratio*before) > .03:
                return ""
    if ratio == 1:
            return ""
    image, marks, caption = old if ratio < 1 else new
    w, h = int(image[1]), int(image[2])
    bottom = max(float(m[1])+float(m[2]) for m in marks)
    if not 0 < bottom < caption <= 100:
        return ""
    # Preserve the full printable width, including any unlabelled legend symbols.
    left = max(0,min(float(m[0]) for m in marks)-2)
    top = max(0,min(float(m[1]) for m in marks)-2)
    x,y = int(w*left/100),int(h*top/100)
    width,height = w-2*x,int(h*(caption-.3)/100)-y
    if width <= 0 or height <= 0:
        return ""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="{x} {y} {width} {height}"><image width="{w}" height="{h}" href="{image[3]}"/></svg>')
    return "data:image/svg+xml;base64,"+base64.b64encode(svg.encode()).decode()


def archived_widths(page, info):
    """Repair earlier text-only width edits in memory while retaining their original IDs."""
    row = re.compile(r'(<p class="unit text changed" data-key="(\d+)" title="[^"]*">)'
                     r'<span class="inline">(\\includegraphics[^<]*(?:<(?:ins|del) data-edit="[a-f0-9]{32}">[^<]*</(?:ins|del)>[^<]*)+)'
                     r'</span><span class="split">.*?</p>')
    def replace(match):
        inline = match[3]
        keys = set(re.findall(r'data-edit="([a-f0-9]{32})"',inline))
        if len(keys) != 1:
            return match[0]
        def clean(remove):
            text = re.sub(fr'<{remove} [^>]+>[^<]*</{remove}>','',inline)
            return html.unescape(re.sub(r'<[^>]*>', '',text))
        old, new = clean('ins'),clean('del')
        widths = width_change(old, new)
        if not widths:
            return match[0]
        try:
            url = _archived_preview(page,info,int(match[2])-1,new,widths)
        except (IndexError, KeyError, TypeError, ValueError):
            url = ""
        mirrors.add(match[2])
        return match[1]+resized(widths,keys.pop(),url)+'</p>'
    mirrors = set()
    updated = row.sub(replace,page)
    for key in mirrors:
        updated = updated.replace(f'<p class="unit text same empty" data-key="{key}"',
                                  f'<p class="unit mirror" data-key="{key}"',1)
    if mirrors:
        updated = updated.replace("</head>","<style>"+SIZE_STYLE+"</style></head>",1)
    return updated
