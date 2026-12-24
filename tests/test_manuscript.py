"""用临时 Git 稿件检查起点、批次和工作区隔离。"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "manuscript.py"
sys.path.insert(0,str(SCRIPT.parent))
import manuscript


class Session(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.main = self.root / "main.tex"
        self.part = self.root / "part.tex"
        self.out = self.root / "private" / "review.html"
        self.git("init", "-q")
        self.main.write_text("\\section{One}\n\nOriginal text.\n\n\\input{part}\n% \\input{ignore}\n")
        self.part.write_text("Staged.\n")
        self.git("add", "main.tex", "part.tex")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "draft")
        self.part.write_text("In the index.\n")
        self.git("add", "part.tex")
        self.part.write_text("Before this round.\n% 中文：本轮之前。\n")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root)

    def run_tool(self, verb, *args, ok=True):
        if verb == "build":
            args = ("--offline", "--out", "private/review.html", *args)
        r = subprocess.run([sys.executable, str(SCRIPT), verb, "main.tex", "--session", "private",
                            *args], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(r.returncode == 0, ok, r.stderr[-550:])
        return r.stdout if ok else r.stderr

    def build(self, *args):
        self.run_tool("build", *args)
        return self.out.read_text()

    def test_round(self):
        index = self.git("ls-files", "--stage")
        self.assertIn("start", self.run_tool("build", ok=False))
        self.run_tool("start")
        self.run_tool("start", ok=False)
        self.part.write_text("After this round.\n% 中文：本轮之后。\n")
        one = self.build()
        self.assertIn("Original text.", one)
        self.assertIn("Before this round.", one)
        self.assertNotIn("In the index.", one)
        self.assertNotIn("Staged.", one)
        self.assertIn("本轮之后。", one)
        self.assertNotIn(str(self.root), one)
        ids = set(re.findall('data-edit="([^"]+)"', one))
        self.assertEqual(len(ids), 2)
        self.part.write_text("After this round.\n% 中文：本轮之后。\n\nMore.\n")
        self.assertTrue(ids < set(re.findall('data-edit="([^"]+)"', self.build())))
        self.assertEqual(index, self.git("ls-files", "--stage"))
        self.assertIn("In the index.", self.build("--base", "index"))
        self.assertIn("Staged.", self.build("--base", "HEAD"))
        self.run_tool("start", "--next")
        self.assertNotIn('data-edit="', self.build())

    def test_duplicates_and_edit_identity(self):
        self.part.write_text("At 10 m in spring.\n\nAt 10 m in spring.\n")
        self.run_tool("start")
        self.part.write_text("At 20 m in spring.\n\nAt 20 m in spring.\n")
        ids = set(re.findall('data-edit="([^"]+)"', self.build()))
        self.assertEqual(len(ids), 2)
        self.part.write_text("At 30 m in spring.\n\nAt 20 m in spring.\n")
        self.assertEqual(len(ids & set(re.findall('data-edit="([^"]+)"', self.build()))), 1)

    def test_layout_and_untranslated_body(self):
        self.main.write_text(r"""\documentclass{article}
\hypersetup{hidelinks}
\title{Manuscript}
\begin{document}
\author[1]{A. Writer}
\begin{abstract}
Untranslated text.
\end{abstract}
\end{document}
""")
        self.run_tool("start")
        page = self.build()
        body = page.split("<main>")[1].split("</main>")[0]
        self.assertNotIn("hypersetup", body)
        self.assertIn("hypersetup", page)
        self.assertIn("A. Writer", body)
        self.assertIn("unit abstract", body)
        self.assertIn('id="english" checked', page)

    def test_unchanged_approval_id_after_insertion(self):
        self.part.write_text("The recorded duration was 30 minutes.\n\nCooling persisted overnight.\n")
        self.run_tool("start")
        self.part.write_text("The recorded duration was 15 minutes.\n\nCooling persisted overnight.\n")
        ids = set(re.findall('data-edit="([^"]+)"', self.build()))
        self.part.write_text("Independent site.\n\nThe recorded duration was 15 minutes.\n\nPlants grow here.\n")
        page = self.build()
        self.assertTrue(ids < set(re.findall('data-edit="([^"]+)"', page)))
        self.assertIn("unit text removed", page)
        self.assertIn("unit text added", page)

    def test_missing_and_outside(self):
        self.main.write_text("\\input{../outside}")
        self.run_tool("start", ok=False)
        self.main.write_text("\\include{absent}")
        self.run_tool("start", ok=False)

    def test_insert_remove_and_chinese_only(self):
        self.run_tool("start")
        self.part.write_text("Before this round.\n% 中文：仅改中文。\n")
        self.assertIn('data-edit="', self.build())
        self.main.write_text("\\section{One}\n\\input{new}")
        (self.root / "new.tex").write_text("Untracked section.\n")
        page = self.build()
        self.assertIn("Untracked section.", page)
        self.assertIn("Before this round.", page)
        self.assertIn("part.tex", page)


class TranslationNotes(unittest.TestCase):
    def test_formatting_comment_before_translation_in_both_versions(self):
        tex=r"""\begin{equation}
x=0
\end{equation}
The next identity follows.
% \emph{identity}
% 中文：由此可得下式。
\begin{equation}
y=1
\end{equation}
"""
        files={"main.tex":tex}
        rows,_,meta=manuscript.rows(files,files,"main.tex","test",({},{}),[])
        self.assertEqual([r['line'] for r in meta],[1,4,7])
        self.assertEqual(rows[1]["zh"],["由此可得下式。"]*2)
        self.assertEqual(rows[1]["en"],["The next identity follows."]*2)

    def test_note_does_not_split_a_paragraph_or_shift_its_translation(self):
        tex=r"""\begin{abstract}
First sentence.
% TODO check notation
Second sentence.
% 中文：第一句。第二句。
\end{abstract}
\section{Next}
% NOTE revise heading
% 中文：下节
"""
        units=manuscript.parse({"main.tex":tex},"main.tex")
        self.assertEqual([(u.en,u.zh) for u in units],[
            ("First sentence. Second sentence.","第一句。第二句。"),("Next","下节")])
        self.assertIn("TODO",units[0].raw)

    def test_never_attach_inactive_paragraph_or_cross_break(self):
        tex=r"""Printed.
% A different draft.
% 中文：不显示。
Text.
% 中文：正文。
% Another draft.
% 中文：不显示。
Last sentence.
% NOTE pending

% 中文：不显示。
"""
        units=manuscript.parse({"main.tex":tex},"main.tex")
        self.assertEqual([(u.en,u.zh) for u in units],[
            ("Printed.",""),("Text.","正文。"),("Last sentence.","")])


if __name__ == "__main__":
    unittest.main()
