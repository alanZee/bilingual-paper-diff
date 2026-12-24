"""Resolve static figures inside the manuscript tree and preserve them per round."""
import base64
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
