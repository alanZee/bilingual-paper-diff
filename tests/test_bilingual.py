"""双语同处修改只导航一次，独立修改仍可区分。"""
import json
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import render
import manuscript
import proof


class Bilingual(unittest.TestCase):
    def parts(self, en, zh, kind="text"):
        row = dict(label="a", kind=kind, en=en, zh=zh)
        data = dict(version=1, before="原", after="新", title="T", translation="Z", rows=[row])
        page = render.document(data, anchors=["anchor"])
        settings = json.loads(re.search(r'id="settings">(.*?)</script>',page,re.S)[1])
        def groups(col):
            return list(dict.fromkeys(settings.get("groups",{}).get(k,k)
                        for k in re.findall(r'data-edit="([a-f0-9]+)"', col)))
        en, zh = page.split("<main>")[1].split("</article>")[:2]
        return groups(en),groups(zh),settings,en,zh

    def test_reversed_order(self):
        a,b,*_ = self.parts(["Six sites every 30 minutes.", "Six shaded sites every 15 minutes."],
                            ["每隔 30 分钟测量六个地点。", "每隔 15 分钟测量六个遮阴地点。"])
        self.assertEqual(len(a),2)
        self.assertEqual(a,b[::-1])

    def test_fragments_and_single_language(self):
        a,b,*_ = self.parts(["At all six sites.", "At five sites."],["六个地点均有降温。","五个地点出现降温。"])
        self.assertEqual((len(a),a),(1,b))
        a,b,*_ = self.parts(["One.","One."],["一。","二。"])
        self.assertEqual((len(a),len(b)),(0,1))

    def test_distinct_sentences_and_conflicts(self):
        a,b,*_ = self.parts(["Hot days. Wet nights.", "Cool days. Dry nights."],
                            ["白天热。晚上潮湿。","白天冷。晚上干燥。"])
        self.assertEqual((len(a),a),(2,b))
        a,b,*_ = self.parts(["At 30 sites.", "At 15 sites."],["选 30 处。","选 12 处。"])
        self.assertNotEqual(a,b)

    def test_ambiguous(self):
        a,b,info,*_=self.parts(["Hot days and wet nights.", "Cool days and dry nights."],
                               ["白天热、晚上潮湿。","白天冷、晚上干燥。"])
        self.assertEqual(a,b)
        self.assertIn(a[0],info["ambiguous"])

    def test_shared_table(self):
        x = r"\begin{tabular}{lr}Sites & 6 of 6 \\ Mean & 2.4 °C \\ \end{tabular}"
        y = x.replace("6 of 6","5 of 6").replace("2.4","2.1")
        a,b,_,en,zh = self.parts([x,y],["",""],"equation")
        self.assertEqual((len(a),a),(2,b))
        for col in (en,zh):
            self.assertIn('role="table"',col)
            self.assertIn('>6 of 6</del>',col)
            self.assertIn('>5 of 6</ins>',col)
        self.assertEqual(render.diff(x,y,anchor=["anchor","en"],approvals={a[0]}),x.replace("6 of 6","5 of 6"))

    def test_formula(self):
        x = r"\begin{equation}\Delta T = T(-30\,\mathrm{min}).\end{equation}"
        a,b,_,en,zh = self.parts([x,x.replace("30","15")],["",""],"equation")
        self.assertEqual(a,b)
        self.assertIn("Δ",zh)
        self.assertNotIn(r"\begin{equation}",en)

    def test_untranslated_prose_stays_blank(self):
        _,b,_,_,zh=self.parts(["One.","Two."],["",""])
        self.assertFalse(b)
        self.assertNotIn("Two.",zh)

    def test_graphic_preview(self):
        f = {"x.tex":r"\includegraphics{pic.png}"}
        from unittest.mock import patch
        with patch.object(manuscript.graphics,"preview",return_value="data:image/png;base64,AA=="):
            one = {"pic.png":("pic.png",b"one")}
            for other,changed in [(one,False),({"pic.png":("pic.png",b"two")},True)]:
                rows,anchors,_=manuscript.rows(f,f,"x.tex","epoch",(one,other),[])
                page=render.document(dict(version=1, before="原", after="新", title="T", translation="Z", rows=rows),anchors=anchors)
                body=page.split("<main>")[1].split("</main>")[0]
                self.assertIn("graphic-preview",body)
                self.assertEqual('data-edit="' in body,changed)

    def test_width_only_preserves_preview_and_approval(self):
        from unittest.mock import patch
        a = {"x.tex": r"\includegraphics[width=\textwidth]{pic.pdf}"+"\n"}
        b = {"x.tex": a["x.tex"].replace(r"\textwidth",r".84\textwidth")}
        files = {"pic.pdf": ("pic.pdf", b"unchanged")}
        pairs = []
        with patch.object(manuscript.graphics,"preview",return_value="data:image/png;base64,AA==") as preview:
            rows, keys, _ = manuscript.rows(a,b,"x.tex","epoch",(files,files),pairs)
            preview.assert_called_once()
        body = render.row_markup(rows[0],set(),keys[0])
        self.assertNotIn("includegraphics",body["en"])
        self.assertIn("mirror",body["zh"])
        self.assertIn("100%",body["en"])
        self.assertIn("84%",body["en"])
        self.assertEqual(body["en"].count("graphic-preview"),1)
        uid = set(re.findall('data-edit="(.*?)"',body["en"]))
        self.assertEqual(len(uid),1)
        plain, _, _ = manuscript.rows(a,b,"x.tex","epoch",(files,files),[],preview=False)
        self.assertEqual(manuscript.batches.catalog(plain,keys).keys(),uid)
        self.assertEqual(manuscript.batches.catalog(rows,keys).keys(),uid)
        self.assertEqual(manuscript.approved_base(a,(files,files),rows,keys,pairs,uid)[0],b)

    def test_bracketed_displays(self):
        for a,b in ((r"\[",r"\]"),("$$","$$")):
            raw="\n".join((a,"x=4",b,"English."))
            units=manuscript.parse({"x.tex":raw},"x.tex")
            self.assertEqual([u.kind for u in units],["equation","text"])

    def test_math_symbols(self):
        x=r"\begin{equation} F=\alpha t. \label{eq:a1} \end{equation}"
        y=x.replace("F","G").replace(r"\alpha",r"\beta")
        old,new=proof.local_marks(x,y)
        self.assertIn(r"\BpdOldMath{F}",old)
        self.assertIn(r"\BpdNewMath{\beta}",new)
        self.assertIn(r"\label{eq:a1}",new)

    def test_single_variable_keeps_environment_name(self):
        x=r"\begin{equation}a\end{equation}"
        y=r"\begin{equation}b\end{equation}"
        self.assertEqual(proof.local_marks(x,y),
                         (r"\begin{equation}\BpdOldMath{a}\end{equation}",
                          r"\begin{equation}\BpdNewMath{b}\end{equation}"))

    def test_changed_math_table_keeps_both_tables_intact(self):
        x = r"\begin{tabular}{lr}Flow & $L$ \\ A & $2\pi$ \\ \end{tabular}"
        y = x.replace("{lr}", "{ll}").replace("$L$", "Grid").replace(r"$2\pi$", r"$32\times32$")
        a,b,_,en,zh = self.parts([x,y],["",""],"equation")
        self.assertEqual((len(a),a),(1,b))
        for col in (en,zh):
            self.assertIn(x.replace("&","&amp;"),col)
            self.assertIn(y.replace("&","&amp;"),col)
        self.assertEqual(render.diff(x,y,anchor=["anchor","en"],approvals={a[0]}),y)

    def test_changed_table_shape(self):
        x=r"\begin{tabular}{lr}One & 1 \\ \end{tabular}"
        y=x.replace(r"\end",r"Two & 2 \\ \end")
        _,_,_,en,zh=self.parts([x,y],["",""],"equation")
        self.assertIn('role="table"',zh)
        self.assertNotIn(r"\begin{tabular}",en)

    def test_latex_marks(self):
        x = r"\begin{equation} T(-30) \end{equation}"
        old,new=proof.local_marks(x,x.replace("30","15"))
        self.assertIn(r"\BpdOldMath{30}",old)
        self.assertIn(r"\BpdNewMath{15}",new)
        x = r"\begin{table}\begin{tabular}{lr} N & 6 of 6 \\ \end{tabular}\end{table}"
        y=x.replace("6 of 6","5 of 6")
        old,new=proof.local_marks(x,y)
        self.assertIn(r"\BpdOldCell{6 of 6}",old)
        self.assertIn(r"\BpdNewCell{5 of 6}",new)
        for src in (r"\begin{equation}\frac{2}{3}\end{equation}",r"\begin{tabular}{lr}\multicolumn{2}{c}{A}\\\end{tabular}"):
            dst = src.replace("2","4")
            self.assertEqual(proof.local_marks(src,dst),(src,dst))
