"""Compile three versions of trusted TeX in isolated work directories."""
import os
from pathlib import Path
import subprocess
import tempfile

from pages import image_page
from proof import flatten, redline


def populate(root, texts, pictures):
    for name, text in texts.items():
        dest=root/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode("utf-8"))
    for name, data in pictures.values():
        dest=root/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def compile_pages(main, before, after, assets, engine, accepted=None):
    try:
        import pypdfium2 as pdfium
        import PIL.Image
    except ImportError as exc:
        raise ValueError("原排版需要 pypdfium2 和 Pillow") from exc
    option = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}[engine]
    env = os.environ.copy()
    for k in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS"):
        env[k] = os.pathsep.join((".", str(main.parent), env.get(k, "")))
    env["openout_any"] = "p"
    cmd = ["latexmk", "-norc", option, "-no-shell-escape", "-interaction=nonstopmode",
           "-halt-on-error", "./"+main.name]
    previous,current=assets
    result=['<section id="typeset" aria-label="手稿原排版">']
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        original,pictures=accepted or (before,previous)
        marked=redline(root,flatten(original,main.name),flatten(after,main.name),pictures,current)
        for version,title,files,images in (
            ("old","原稿",before,previous), ("diff","差异稿",{main.name:marked},current),
            ("new","修订后稿",after,current)):
            work=root/version
            populate(work,files,images)
            if version=="diff":
                populate(work/"bpd-original",{},pictures)
            proc = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=200)
            output = work/(main.stem+".pdf")
            if proc.returncode or not output.exists():
                log = proc.stdout.decode(errors="replace")
                reason = [line for line in log.splitlines() if line.startswith(("!", "l."))]
                raise ValueError(title+"编译失败，未引用旧 PDF。\n"+("\n".join(reason[:6]) or log[-800:]))
            result.append(f'<section data-proof="{version}">')
            with pdfium.PdfDocument(str(output)) as doc:
                for i,page in enumerate(doc,1):
                    result.append(image_page(page,"en",title,i,1.65))
                    page.close()
            result.append("</section>")
    return "".join(result)+"</section>"
