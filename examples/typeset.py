"""Build the self-contained, synthetic XeLaTeX example. Run from any directory."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def build(out, options):
    with TemporaryDirectory() as work:
        pages = {}
        for i, mode in enumerate(("old", "inline", "block", "new")):
            pages[mode] = {}
            for lang in ("en", "zh"):
                name = f"{mode}-{lang}"
                language = r"\def\zh{}" if lang == "zh" else ""
                tex = r"\def\ReviewMode{%s}%s\input{paper.tex}" % (i, language)
                subprocess.run([
                    "xelatex", "-no-shell-escape", "-interaction=nonstopmode",
                    "-halt-on-error", "-output-directory=" + work, "-jobname=" + name, tex,
                ], cwd=HERE, check=True)
                pages[mode][lang] = name + ".pdf"
        data = dict(version=1, title="Leaf temperature after rainfall · 雨后叶温",
                    before="Draft 1", after="Draft 2", translation="示例译文，文字与数据均为虚构",
                    pages=pages)
        manifest = Path(work) / "pages.json"
        manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        subprocess.run([sys.executable, str(HERE.parent / "scripts" / "render.py"),
                        str(manifest), "--out", out, *options], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    args, options = parser.parse_known_args()
    build(args.out, options)
