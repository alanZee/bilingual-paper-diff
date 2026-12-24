"""Build the interactive example in a disposable Git repository with synthetic data."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


DRAFT = r"""\documentclass[11pt]{article}\usepackage{graphicx}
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
\input{sampling}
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


SAMPLING = r"""\clearpage
\section*{Sampling and temperature change}
% 中文：采样与温度变化

Rainfall began at time zero. The last reading before the shower defines the reference temperature.
% 中文：以降雨开始时刻为零时刻，降雨前最后一次读数为参考温度。

\begin{figure}[!ht]
\centering
\includegraphics[width=.78\linewidth]{interval.pdf}
\caption{Sampling times relative to the onset of rain.}
% 中文：以降雨开始时刻为基准的采样时刻。
\end{figure}

\begin{equation}
\Delta T(t) = T(t) - T(-30\,\mathrm{min}).
\end{equation}

\begin{table}[!ht]
\centering
\caption{Leaf temperature in the first hour.}
% 中文：第一个小时的叶温变化。
\begin{tabular}{lr}
\hline
Sites with cooling & 6 of 6 \\
Mean decrease at those sites & 2.4 °C \\
\hline
\end{tabular}
\end{table}
"""


def sampling(root, step):
    """Use a fixed filename so the example exercises binary revisions too."""
    text = SAMPLING
    if step == 15:
        text = text.replace("-30", "-15").replace("6 of 6", "5 of 6").replace("2.4", "2.1")
    (root/"sampling.tex").write_text(text, encoding="utf-8")
    points = "\n".join(
        rf"\put({120+3*t},27){{\circle*{{5}}}}\put({120+3*t},14){{\makebox(0,0){{${t}$}}}}"
        for t in range(-30,31,step))
    graphic = r"""\documentclass[border=2pt]{standalone}
\usepackage{xcolor}
\begin{document}
\begin{picture}(240,45)
\color[RGB]{29,88,107}
\put(20,27){\vector(1,0){201}}
\put(120,39){\makebox(0,0){\sffamily Time from rainfall onset (min)}}
""" + points + r"""
\end{picture}
\end{document}
"""
    (root/"interval.tex").write_text(graphic, encoding="utf-8")
    subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode",
                    "-halt-on-error", "interval.tex"], cwd=root, check=True, stdout=subprocess.DEVNULL)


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

        sampling(root, 30)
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
        sampling(root, 15)
        run("build", "--offline", "--compile", "pdflatex")
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            f.write((root/"private"/"review-offline.html").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="A new HTML file")
    demo(parser.parse_args().out)
