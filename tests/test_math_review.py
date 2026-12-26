"""Real redlines with synthetic mathematics and reordered floats."""
import re
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import proof
import manuscript


def display(expr,label=''):
    return "\\begin{equation}\n"+(r"\label{"+label+"}\n" if label else "")+expr+"\n\\end{equation}\n"


@unittest.skipUnless(shutil.which("latexdiff"), "requires latexdiff")
class ReviewMath(unittest.TestCase):
    def mark(self, a, b):
        def doc(s):
            return "\\documentclass{article}\n\\usepackage{amsmath}\n\\begin{document}\n"+s+"\\end{document}\n"
        with tempfile.TemporaryDirectory() as folder:
            return proof.redline(Path(folder),doc(a),doc(b),{},{}).split(r"\begin{document}")[-1]

    def test_earlier_labels_must_not_shift_later_displays(self):
        first = "".join(display("x="+str(i)) for i in range(5))
        revised = "".join(display("x="+str(i),"id"+str(i)) for i in range(5))
        same = display("w=0")+r"""\begin{gather}
a=0\label{one}\\
b=2\label{two}
\end{gather}
""" + "".join(display("y="+str(i)) for i in range(6))
        result = self.mark(first+same,revised+same)
        self.assertNotIn("Original equation",result)
        self.assertEqual(result.count(r"\begin{gather}"),1)
        self.assertIn(r"\label{id0}",result)

    def test_only_compiled_math_matters(self):
        a=display(r"\frac{a}{b} = c % previous","old")
        b=display(r"\frac{a}{b}=c % current","new")
        self.assertNotIn("Original equation",self.mark(a,b))
        entries,_,_=manuscript.rows({'m.tex':a},{'m.tex':b},'m.tex','test',({},{}),[])
        self.assertEqual(entries[0]['en'][0],entries[0]['en'][1])
        self.assertIn("Original equation",self.mark(a,b.replace("=c","=d")))
        self.assertIn("Original equation",self.mark(display(r"\text{a b}"),display(r"\text{ab}")))

    def test_colored_math_bodies_and_unchanged_neighbors(self):
        a=display(r"\frac{1}{u_0}","change")+display("f=0")
        b=a.replace("u_0","u_1")
        result=self.mark(a,b)
        self.assertIn(r"\BpdOldLine{\frac{1}{u_0}}",result)
        self.assertIn(r"\BpdNewLine{\frac{1}{u_1}}",result)
        self.assertEqual(result.count("f=0"),1)
        self.assertEqual(result.count(r"\label{change}"),1)

    def test_multirow(self):
        a=r"""\begin{gather}
u=1\label{u}\\[2pt]
v=2\label{v}
\end{gather}
"""
        result=self.mark(a,a.replace("v=2","v=3"))
        self.assertIn(r"\BpdOldLine{v=2}",result)
        self.assertIn(r"\BpdNewLine{v=3}",result)
        self.assertNotIn(r"\BpdOldLine{u=1}",result)
        self.assertNotIn(r"\BpdNewLine{u=1}",result)
        self.assertEqual(result.count(r"\label{u}"),1)

    def test_gather_comment_lines_do_not_become_paragraphs(self):
        a=r"""\begin{gather}
a=0\label{one}\\% first row
  % ignored alignment & \\
b =
    % a discarded term
    % another comment
    c+\mathbf{f}+5\%\label{two}
\end{gather}
"""
        result=self.mark(a,a.replace(r"\mathbf{f}", r"\mathbf{F}"))
        groups=re.findall(r"\\begin\{gather\}(.*?)\\end\{gather\}",result,re.S)
        self.assertEqual(len(groups),2)
        for group in groups:
            self.assertNotRegex(group,r"\n[ \t]*\n")
            self.assertIn(r"5\%",group)
            self.assertNotIn("ignored",group)
        self.assertIn(r"\BpdOldLine{b =",groups[0])
        self.assertIn(r"\BpdNewLine{b =",groups[1])
        for label in ("one","two"):
            self.assertEqual(result.count(r"\label{"+label+"}"),1)

    def test_comment_only_edits_inside_text_math_are_invisible(self):
        a=display("\\text{rate} =\n  5\\%")
        b=a.replace("=\n","=\n  % explanation\n")
        self.assertNotIn("Original equation",self.mark(a,b))

    def test_split_keeps_alignment_in_display_mode(self):
        a=display(r"\begin{split}a&=b\\c&=d_1\end{split}", "eq1")
        result=self.mark(a,a.replace("d_1","d_2"))
        self.assertIn(r"\begin{split}a&=b\\c&\BpdOldLine{{}=d_1}",result)
        self.assertIn(r"\begin{split}a&=b\\c&\BpdNewLine{{}=d_2}",result)

    def test_inserted_math_has_color_without_underline(self):
        for name in ("BpdNewMath", "BpdNewLine"):
            definition=proof.STYLE.split("\\newcommand{\\"+name+"}")[1].split(r"\new")[0]
            self.assertIn(r"\color{BpdGreen}",definition)
            self.assertNotRegex(definition,r"\\(?:uline|rule|BpdNewCell)\b")
        text=self.mark("An observation.\n",r"Take $x_{1}$ and \(y\) instead."+"\n"+display("x=1"))
        self.assertNotIn(r"\uline{Revised equation}",text)
        self.assertIn(r"\BpdInline{$x_{1}$}",text)
        self.assertIn(r"\BpdInline{\(y\)}",text)
        self.assertIn(r"\DIFadd{Take ",text)
