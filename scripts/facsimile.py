"""只在显式指定编译器时运行。可信 LaTeX 在私有目录重新编译，绝不读取旧主稿 PDF。"""
import os
from pathlib import Path
import subprocess
import tempfile

from pages import image_page


def compile_pages(main, files, engine):
    try:
        import pypdfium2 as pdfium
        import PIL.Image
    except ImportError as exc:
        raise ValueError("原排版需要 pypdfium2 和 Pillow") from exc
    if main.suffix.lower() != ".tex":
        raise ValueError("只有 LaTeX 可用 --compile")
    option = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}[engine]
    with tempfile.TemporaryDirectory() as work:
        for name, text in files.items():
            dest = Path(work, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(text.encode("utf-8"))
        env = os.environ.copy()
        for k in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS"):
            env[k] = os.pathsep.join((".", str(main.parent), env.get(k, "")))
        env["openout_any"] = "p"
        cmd = ["latexmk", "-norc", option, "-no-shell-escape", "-interaction=nonstopmode",
               "-halt-on-error", "./"+main.name]
        proc = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=200)
        output = Path(work, main.stem + ".pdf")
        if proc.returncode or not output.exists():
            log = proc.stdout.decode(errors="replace")
            reason = [line for line in log.splitlines() if line.startswith(("!", "l."))]
            raise ValueError("原排版编译失败，未引用旧 PDF。\n"+("\n".join(reason[:5]) or log[-800:]))
        result = ['<section id="typeset" aria-label="当前手稿原排版">']
        with pdfium.PdfDocument(str(output)) as doc:
            for i, page in enumerate(doc, 1):
                result.append(image_page(page, "en", "手稿", i, 1.65))
                page.close()
        return "".join(result)+"</section>"
