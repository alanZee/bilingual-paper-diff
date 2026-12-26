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
        self.page = ROOT/'examples'/'review.html'
        self.store = review.Store(self.page, self.root)
        self.page_text = self.page.read_text()
        self.link, self.version = gateway.publish(self.store, self.page_text)

    def test_per_manuscript_not_filename_or_epoch(self):
        newer = self.root / 'revised.html'
        newer.write_text(self.page_text.replace(self.store.epoch,'3'*24))
        link, stamp = gateway.publish(review.Store(newer, self.root), newer.read_text())
        self.assertEqual(link, self.link)
        self.assertNotEqual(stamp, self.version)
        self.assertEqual(gateway.current(self.root, link)[0].epoch, '3'*24)
        with self.assertRaises(review.Stale):
            gateway.submit(self.root, link, self.version, {}, {})
        for path in ('/', link.replace(self.store.project,'9'*24),link[:-7]+'abcdef/', '/../x/'):
            self.assertIsNone(gateway.current(self.root, path))

    def test_same_round_stale_page(self):
        first = self.store.read()
        new = dict(first, approvals=dict(approval1=dict(yes=True,at=3)))
        gateway.submit(self.root, self.link, self.version, new, first)
        link, stamp = gateway.publish(self.store, self.page_text.replace('<title>', '<title>Revision '))
        self.assertEqual(link,self.link)
        self.assertNotEqual(stamp,self.version)
        store,_ = gateway.current(self.root, link)
        self.assertEqual(store.read(), new)
        with self.assertRaises(review.Stale):
            gateway.submit(self.root, link,self.version,first,new)
        self.assertEqual(store.read(),new)
        self.assertIn(stamp, store.html(stamp))

    def test_two_live_batches(self):
        old = self.store.read()
        new_file = self.root / 'new.html'
        new_file.write_text(self.page_text.replace(self.store.epoch,'3'*24))
        with patch.dict("os.environ", BILINGUAL_REVIEW_BATCH="6"):
            link, version = gateway.publish(review.Store(new_file, self.root), new_file.read_text())
        self.assertEqual(link,self.link)
        previous = link + '5/'
        store, stamp = gateway.current(self.root, previous)
        self.assertEqual(stamp,self.version)
        self.assertIn("第 5 批",store.html(stamp))
        self.assertIn("第 6 批",gateway.current(self.root, link)[0].html(version))
        self.assertIsNone(gateway.current(self.root, link+"4/"))
        self.assertIsNone(gateway.current(self.root, link.replace(store.project,'2'*24)+"5/"))
        # A tab opened before publishing the next batch still saves to the old epoch.
        first = dict(old, approvals=dict(approval1=dict(yes=True,at=3)))
        gateway.submit(self.root, link,stamp,first,old)
        self.assertEqual(store.read(),first)
        latest = gateway.current(self.root, link)[0].read()
        self.assertEqual(latest["approvals"],{})
        with self.assertRaises(review.Stale):
            gateway.submit(self.root, previous,version,latest,latest)
        gateway.submit(self.root, link,version,dict(latest,approvals=dict(approval1=dict(yes=False,at=6))),latest)
        self.assertEqual(store.read(),first)
        self.assertEqual(gateway.current(self.root, link)[0].read()["approvals"]["approval1"]["at"],6)
        gateway.publish(review.Store(new_file, self.root),new_file.read_text())
        self.assertEqual(gateway.current(self.root, previous)[0].read(),first)

    def test_feedback_with_parallel_unreviewed_batch(self):
        def publish(n, **env):
            file = self.root / (str(n)+'.html')
            file.write_text(self.page_text.replace(self.store.epoch,str(n)*24))
            with patch.dict('os.environ', **env):
                return gateway.publish(review.Store(file, self.root), file.read_text())
        link, six = publish(6, BILINGUAL_REVIEW_BATCH='6')
        before = gateway.current(self.root, link)[0].read()
        url, response = publish(7, BILINGUAL_REVIEW_FEEDBACK='5')
        self.assertEqual(url,link)
        for path, rev, target in (('',response,'6/'),('5/',response,'../6/'),('6/',six,'../')):
            store, stamp = gateway.current(self.root, link+path)
            self.assertEqual(rev,stamp)
            html = store.html(stamp)
            self.assertIn('第 5 批 · 批注处理新增差异',html)
            self.assertIn('第 6 批 · 新增差异',html)
            self.assertIn('value="'+target+'"',html)
            self.assertNotIn('第 7 批',html)
        self.assertIsNone(gateway.current(self.root, link+'7/'))
        with self.assertRaises(review.Stale):
            gateway.submit(self.root, link+'5/',self.version,{}, {})
        saved = dict(before,approvals=dict(approval1=dict(yes=True,at=3)))
        gateway.submit(self.root, link,six,saved,before)
        self.assertEqual(gateway.current(self.root, link+'6/')[0].read(),saved)
        self.assertEqual(gateway.current(self.root, link)[0].read()['approvals'],{})
        publish(7)
        self.assertEqual(gateway.current(self.root, link+'6/')[1],six)
        self.assertIn('批注处理新增差异',gateway.current(self.root, link)[0].html(response))

    def test_existing_feedback_link_survives_another_batch(self):
        # Older gateways stored one previous entry and a separate feedback number.
        folder = self.store.path.parent.parent
        config = folder / 'active.json'
        active = json.loads(config.read_text())
        previous = self.page_text.replace(self.store.epoch, '6'*24)
        path = folder / ('6'*24) / 'review.page'
        review.save(path, previous)
        from hashlib import sha256
        active.update(batch=6, feedback=5, previous=dict(
            epoch='6'*24, page_id='6'*24, version=sha256(previous.encode()).hexdigest()))
        review.save(config, json.dumps(active))
        self.assertEqual(gateway.current(self.root, self.link+'5/')[1], self.version)
        self.assertEqual(gateway.current(self.root, self.link+'6/')[0].source(), previous)
        new = self.root / 'next.html'
        new.write_text(self.page_text.replace(self.store.epoch, '7'*24))
        with self.assertRaises(ValueError):
            gateway.publish(review.Store(new, self.root), new.read_text(), dict(number=8, previous=self.store.epoch))
        link, stamp = gateway.publish(review.Store(new, self.root), new.read_text(),
                                      dict(number=7, previous=self.store.epoch))
        html = gateway.current(self.root, link)[0].html(stamp)
        self.assertIn('第 5 批 · 批注处理新增差异', html)
        self.assertEqual(gateway.current(self.root, link+'5/')[1], self.version)
        self.assertEqual(gateway.current(self.root, link+'6/')[0].source(), previous)
        self.assertEqual(gateway.current(self.root, link+'7/')[1], stamp)

    def test_loopback_only(self):
        config = gateway.configuration(self.root, 49190)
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
