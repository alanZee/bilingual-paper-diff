"""Synthetic revisions of a same-name image, a table, and an equation."""
import re
import json
import shutil
import sys
from pathlib import Path
from importlib.util import find_spec
import unittest
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import manuscript

DOC = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
\section{Results}
A temperature of 30 degrees.

\begin{figure}[ht]
\centering
\includegraphics[width=2cm]{point.png}
\caption{Sample}\label{fig:sample}
\end{figure}
\begin{table}[ht]
\centering
\caption{First result}
\begin{tabular}{lr}
Day & 32\\
\end{tabular}
\end{table}
\begin{equation}
a = 4
\end{equation}
\end{document}
"""


class ObjectTests(unittest.TestCase):
    @unittest.skipUnless(all(shutil.which(p) for p in ("pdflatex", "latexmk", "latexdiff"))
                         and find_spec("PIL") and find_spec("pypdfium2"), "Optional TeX workflow")
    def test_workspace_bookmarks_and_contents_are_not_inputs(self):
        from unittest.mock import patch
        import facsimile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            main = root / "article.v2.tex"
            source = r"""\documentclass{article}
\usepackage{localtest}
\usepackage{hyperref}
\begin{document}
\tableofcontents
\section{Sample}\label{sec:sample}
One observation.
\end{document}
"""
            main.write_text(source)
            (root / "localtest.sty").write_text(r"\ProvidesPackage{localtest}")
            # Freeze an editor's build partway through its bookmark and contents writes.
            main.with_suffix(".out").write_text(r"\BOOKMARK [1][-]{section.1}{Partial")
            main.with_suffix(".toc").write_text(r"\errmessage{Foreign contents}")
            workspace = {p.name: p.read_bytes() for p in root.iterdir()}
            indexes = {}
            with patch.object(facsimile, "image_page", return_value=""):
                facsimile.compile_pages(main, {main.name: source},
                                        {main.name: source.replace("One observation", "Two observations")},
                                        ({}, {}), "pdflatex", indexes=indexes)
            self.assertEqual(set(indexes), {"old", "diff", "new"})
            for index in indexes.values():
                self.assertEqual(index["labels"]["sec:sample"], "1")
            self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, workspace)

    @unittest.skipUnless(find_spec("PIL"), "Optional image previews")
    def test_zoom_preserves_figure_detail(self):
        import base64
        import io
        from PIL import Image
        buf=io.BytesIO()
        Image.new("RGB",(2400,300),"white").save(buf,format="PNG")
        url=manuscript.graphics.preview(("plot.png",buf.getvalue()))
        with Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))) as img:
            self.assertEqual(img.size,(2400,300))

    @unittest.skipUnless(all(shutil.which(p) for p in ("pdflatex","latexmk","latexdiff"))
                         and find_spec("PIL") and find_spec("pypdfium2"), "Optional TeX workflow")
    def test_three_versions(self):
        from PIL import Image
        import base64
        import io
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            subprocess.run(["git","init","-q"], cwd=d, check=True)
            def invoke(verb, *args):
                if verb == "build":
                    args = ("--offline", "--out", "local/review.html", *args)
                command = [sys.executable, manuscript.__file__, verb, "main.tex", *args]
                subprocess.run(command,cwd=d,check=True,stdout=subprocess.DEVNULL)
            entry = path/"main.tex"
            entry.write_text(DOC)
            Image.new("RGB",(20,20),"#703399").save(path/"point.png")
            invoke("start")
            entry.write_text(DOC.replace("30","20").replace("32","42").replace("= 4","= 9"))
            Image.new("RGB",(20,20),"#00bcdb").save(path/"point.png")
            invoke("build","--compile","pdflatex")
            page=(path/"local"/"review.html").read_text()
            parts=re.findall(r'<section data-proof="(\w+)">(.*?)</section>',page,re.S)
            self.assertEqual([k for k,_ in parts],["old","diff","new"])
            for name,body in parts:
                text=re.sub('<[^>]+>','',body)
                for digits,color,current in (("32",(112,51,153),"old"),("42",(0,188,219),"new")):
                    expected=name in (current,"diff")
                    self.assertEqual(digits in text,expected)
                    pics=re.findall(r'base64,([^"]+)',body)
                    self.assertEqual(any(color in {rgb for _,rgb in Image.open(io.BytesIO(base64.b64decode(p))).convert("RGB").getcolors(1000000)} for p in pics),expected)
                for num,current in (("4","old"),("9","new")):
                    self.assertEqual("a="+num in text.replace(" ",""),name in (current,"diff"))
            self.assertTrue('class="graphic-preview"' in page)
            info=json.loads(re.search(r'id="settings">(.*?)</script>',page,re.S)[1])
            approvals={k:dict(at=1,yes=True) for k in re.findall('data-edit="([^"]+)"',page)}
            state=path/"local"/"record.json"
            state.write_text(json.dumps(dict(version=1,project=info["project"],approvals=approvals)))
            invoke("build","--compile","pdflatex","--state",state)
            updated=(path/"local"/"review.html").read_text()
            body=re.search(r'<section data-proof="diff">(.*?)</section>',updated,re.S)[1]
            visible=re.sub('<[^>]+>','',body)
            self.assertNotIn("Original",visible)
            self.assertNotIn("30",visible)
            self.assertIn("42",visible)
            self.assertEqual(set(p.name for p in path.iterdir()),{".git",".bilingual-paper-diff","local","main.tex","point.png"})
