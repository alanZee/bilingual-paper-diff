"""Build the interactive example in a disposable Git repository with synthetic data."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


DRAFT = r"""\documentclass[11pt]{article}
\usepackage[margin=25mm]{geometry}
\title{Leaf temperature after rainfall}
% 中文：雨后叶温
\author{Illustrative manuscript · Synthetic data}
% 中文：示例论文　虚构数据
\date{}
\begin{document}
\maketitle
\begin{abstract}
We measured leaf temperature before and after a summer shower at six sites. Leaves cooled at all six sites, with the largest drop in the first hour.
% 中文：我们在六个地点测量了夏季一场阵雨前后的叶温。六个地点的叶温均有下降，降幅最大的是降雨后的第一个小时。
\end{abstract}

\section*{1. Introduction}
% 中文：1. 引言

Leaves in the same canopy can differ in temperature even when they grow close together. We asked whether a single shower cooled leaves to the same extent across sites.
% 中文：同一树冠内相距很近的叶片也可能有不同的温度。我们想了解，一场阵雨过后，不同地点的叶温降幅是否相近。

\section*{2. Measurements}
% 中文：2. 测量方法

We measured leaf temperature at six sites every 30 minutes. At each site, a sensor was attached to the underside of a mature leaf.
% 中文：我们每隔 30 分钟测量六个地点的叶温。每个地点选取一片成熟叶片，将传感器固定在叶片背面。

We used the last reading before the rain as the reference temperature.
% 中文：以降雨前最后一次测得的叶温作为参考温度。

\input{results}
\end{document}
"""
RESULTS = r"""\section*{3. Results}
% 中文：3. 结果

In the first hour, mean leaf temperature fell by 2.4 °C across all six sites.
% 中文：在第一个小时内，全部六个地点的平均叶温下降了 2.4 °C。

The cooling persisted overnight.
% 中文：降温持续了一整夜。

\section*{4. Discussion}
% 中文：4. 讨论

The observations cover a single rainfall event. Additional observations would be needed to compare seasons.
% 中文：本次观测只覆盖一场降雨。比较不同季节的叶温变化还需要更多观测。
"""


def demo(out):
    script = Path(__file__).resolve().parents[1] / 'scripts' / 'manuscript.py'
    with TemporaryDirectory() as work:
        root = Path(work)
        entry, results = root/"main.tex", root/"results.tex"
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        entry.write_text(DRAFT, encoding="utf-8")
        results.write_text(RESULTS, encoding="utf-8")

        def run(action, *args):
            subprocess.run([sys.executable, str(script), action, entry, "--session", root/"private",
                            *args], check=True, cwd=root)

        run("start")
        entry.write_text(DRAFT.replace("all six sites", "five sites").replace(
            "六个地点的叶温均有", "五个地点的叶温出现").replace("Measurements", "Field measurements")
            .replace("测量方法", "野外测量方法").replace("30", "15").replace("at six sites every",
            "at six shaded sites every").replace("测量六个地点", "测量六个遮阴地点"), encoding="utf-8")
        new = RESULTS.replace("2.4", "2.1").replace("all six", "five").replace("全部六个", "五个")
        new = new.replace("The cooling persisted overnight.\n% 中文：降温持续了一整夜。\n\n", "")
        new = new.replace(r"\section*{4.", "At the sixth site, leaf temperature changed by less than 0.2 °C.\n"
                          "% 中文：第六个地点的叶温变化小于 0.2 °C。\n\n"+r"\section*{4.")
        results.write_text(new, encoding="utf-8")
        run("build", "--compile", "pdflatex")
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            f.write((root/"private"/"review.html").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="A new HTML file")
    demo(parser.parse_args().out)
