"""Stable link and page revision tests with no user launch job or real paper."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import review
import gateway
import manuscript
import render


class Active(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict("os.environ", BILINGUAL_REVIEW_HOME=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.page = ROOT/'examples'/'review.html'
        self.store = review.Store(self.page)
        self.page_text = self.page.read_text()
        self.link, self.version = gateway.publish(self.store, self.page_text)

    def test_per_manuscript_not_filename_or_epoch(self):
        newer = self.root / 'revised.html'
        newer.write_text(self.page_text.replace(self.store.epoch,'3'*24))
        link, stamp = gateway.publish(review.Store(newer), newer.read_text())
        self.assertEqual(link, self.link)
        self.assertNotEqual(stamp, self.version)
        self.assertEqual(gateway.current(link)[0].epoch, '3'*24)
        with self.assertRaises(review.Stale):
            gateway.submit(link, self.version, {}, {})
        for path in ('/', link.replace(self.store.project,'9'*24),link[:-7]+'abcdef/', '/../x/'):
            self.assertIsNone(gateway.current(path))

    def test_same_round_stale_page(self):
        first = self.store.read()
        new = dict(first, approvals=dict(approval1=dict(yes=True,at=3)))
        gateway.submit(self.link, self.version, new, first)
        link, stamp = gateway.publish(self.store, self.page_text.replace('<title>', '<title>Revision '))
        self.assertEqual(link,self.link)
        self.assertNotEqual(stamp,self.version)
        store,_ = gateway.current(link)
        self.assertEqual(store.read(), new)
        with self.assertRaises(review.Stale):
            gateway.submit(link,self.version,first,new)
        self.assertEqual(store.read(),new)
        self.assertIn(stamp, store.html(stamp))

    def test_loopback_only(self):
        config = gateway.configuration(49190)
        self.assertEqual(config['Sockets']['Review']['SockNodeName'],'127.0.0.1')
        self.assertNotIn('KeepAlive',config)
        self.assertNotIn('RunAtLoad',config)


class Reading(unittest.TestCase):
    def test_no_phantom_graphics(self):
        before={'main.tex':r"""\begin{document}
% \includegraphics{unused}
% \label{old}
\begin{overpic}{diagram}
\put(3,4){(a)}
\end{overpic}
\caption{Real caption.}
\end{document}"""}
        after={'main.tex':before['main.tex'].replace('% \\includegraphics{unused}','').replace('% \\label{old}','').replace('3,4','4,4')}
        rows,_,_=manuscript.rows(before,after,'main.tex','0'*24,({},{}),[])
        self.assertFalse(any('unused' in str(r) or '\\put' in str(r) for r in rows))
        self.assertTrue(any('Real caption.' in str(r) for r in rows))

    def test_no_file_commands_after_figure(self):
        r = dict(label="figure",kind="text",en=[r"\includegraphics{x}",r"\includegraphics{y}"],
                 zh=["",""],whole=True,pictures=[["data:image/png;base64,a"],["data:image/png;base64,b"]])
        out = render.row_markup(r,set(),"abc")["en"]
        self.assertEqual(out.count('graphic-preview'),2)
        self.assertNotIn('includegraphics',out)

    def test_navigation_and_readable_proofs(self):
        from facsimile import proof_index
        data=proof_index(r"""\@writefile{toc}{\contentsline {subsection}{\numberline {2.1}Fields}{5}{x}}
\newlabel{fig:example}{{3}{7}{Fields}{figure.3}{}}
\bibcite{flow}{{6}{2025}{{Author}}{{}}}""")
        self.assertEqual(data["toc"],[[2,"2.1 Fields",5]])
        self.assertEqual(data["labels"]["fig:example"],"3")
        self.assertEqual(data["citations"]["flow"][0],"6")

    def test_math_comments_and_headings(self):
        files = {"main.tex": r"""\section{Flow}\label{sec:flow}
% 中文：流动
A value of $10\%$. % not printed
\begin{equation}
% \end{equation}
x=2 % note
\end{equation}
"""}
        units = manuscript.parse(files, "main.tex")
        self.assertEqual([(u.en,u.zh) for u in units[:2]], [
            ('Flow','流动'),(r'A value of $10\%$.','')])
        self.assertIn('x=2', units[2].en)
        self.assertNotIn('%', units[2].en)
        self.assertIn('% note', units[2].raw)

    def test_formula_stays_in_one_edit(self):
        before, after = r"A $\frac{a}{b}$.", r"A $\frac{a}{c}$."
        changes = []
        render.diff(before,after,anchor="formula",changes=changes)
        self.assertEqual(len(changes),1)
        self.assertEqual(changes[0][1:3],(before[2:-1],after[2:-1]))
