"""用合成片段检查对齐、可逆差分、离线输出及拒绝覆盖。"""
import json
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render  # noqa: E402


class Versions(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = None
        self.parts = ["", ""]

    def handle_starttag(self, tag, attrs):
        self.skip = {"ins": 0, "del": 1}[tag]

    def handle_endtag(self, tag):
        self.skip = None

    def handle_data(self, data):
        for i in (0, 1):
            if i != self.skip:
                self.parts[i] += data


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.sample = ROOT / "examples" / "review.json"
        self.doc = json.loads(self.sample.read_text(encoding="utf-8"))

    def test_recover_versions(self):
        pairs = [
            ["", "Entirely new."], ["删去全段。", ""], ["无变化", "无变化"],
            ["−3.12e-4 ± 0.1", "−3.22e-4 ± 0.1"], ["不能等同于", "可以等同于"],
            [" A < B\n\n C & D  ", " B > A\n C & D "], ["p < 0.01", "p < 0.05"],
            ["<script>'", "</script>"], ["测量 30 次。", "重复测量 30 次。"],
            ["The temperature fell.", "The air temperature rose."],
        ]
        pairs.extend(r[lang] for r in self.doc["rows"] for lang in ("en", "zh"))
        for old, new in pairs:
            for whole in (True, False):
                parser = Versions()
                parser.feed(render.diff(old, new, whole))
                self.assertEqual(parser.parts, [old, new])

    def test_number_and_markup(self):
        self.assertIn("<del>0.01</del>", render.diff("p < 0.01", "p < 0.05"))
        self.assertIn("<ins>0.05</ins>", render.diff("p < 0.01", "p < 0.05"))
        self.assertIn("<del>−1.0</del>", render.diff("−1.0 °C", "1.0 °C"))
        self.assertEqual(render.diff("未改变", "未改变"), "未改变")

    def test_invalid_pairs(self):
        for change in ({"en": ["", ""]}, {"zh": ["译文", ""]}, {"zh": ["只有一个"]},
                       {"zh": [None, None]}, {"label": " "}, {"kind": "unknown"},
                       {"typo": "oops"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                render.document(dict(self.doc, rows=[dict(self.doc["rows"][0], **change)]))
        with self.assertRaises(ValueError):
            render.document(dict(self.doc, rows=self.doc["rows"] * 2))

    def test_escape_all_user_text(self):
        bad = '</style><img src="https://example.invalid/"><script>'
        self.doc["rows"][0].update(label=bad, note=bad, en=[bad, bad])
        html = render.document(dict(self.doc, title=bad))
        self.assertNotIn('src="https://example.invalid/', html)
        self.assertNotIn(bad, html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("Content-Security-Policy", html)

    def test_article_and_views(self):
        page = render.document(self.doc)
        self.assertNotIn("<table", page)
        self.assertNotIn("仅看改动", page)
        self.assertEqual(page.count("<article "), 2)
        self.assertIn("<h1", page)
        jump = page.split('<div class="jump">', 1)[1].split("</div>", 1)[0]
        self.assertRegex(jump, r'(?s)id="prev".*<output id="position".*id="next"')
        self.assertIn("行内修订", page)
        self.assertIn("分块对照", page)
        self.assertIn('id="inline" checked', page)
        self.assertIn('id="block" checked', render.document(self.doc, "block"))
        self.assertNotIn("2.1</th>", page)

    def test_split_marks_only_changed_words(self):
        old, new = "Samples from five sites.", "Samples from six sites."
        proof = render.passage(old, new)
        self.assertIn("Samples from <del>five</del><ins>six</ins> sites.", proof)
        self.assertIn("Samples from <del>five</del> sites.", proof)
        self.assertIn("Samples from <ins>six</ins> sites.", proof)
        self.assertEqual(render.passage(old, old).count(old), 1)
        self.assertNotIn("<del>", render.passage("", new))
        self.assertNotIn("<ins>", render.passage(old, ""))

    def test_one_pair_per_paragraph(self):
        pair = render.passage("At six sites. Every 30 min.", "At five sites. Every 15 min.")
        self.assertEqual(pair.count('class="before"'), 1)
        self.assertEqual(pair.count('class="after"'), 1)
        self.assertIn("At <del>six</del> sites. Every <del>30</del> min.", pair)
        self.assertIn("At <ins>five</ins> sites. Every <ins>15</ins> min.", pair)
        for a, b in [("删去一段。", ""), ("", "新增一段。")]:
            self.assertNotIn('class="split"', render.passage(a, b))

    def test_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "proof"
            cmd = [sys.executable, render.__file__, str(self.sample), "--out", str(path)]
            subprocess.run(cmd, check=True, capture_output=True)
            saved = path.with_suffix(".html")
            self.assertEqual(saved.read_text(encoding="utf-8"), render.document(self.doc))
            self.assertFalse(path.with_suffix(".pdf").exists())
            saved.write_text("保留", encoding="utf-8")
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(saved.read_text(encoding="utf-8"), "保留")


if __name__ == "__main__":
    unittest.main()
