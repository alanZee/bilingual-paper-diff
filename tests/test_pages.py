"""使用合成原版页核对双语页序和输出。"""
import base64
from io import BytesIO
import re
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from importlib.util import find_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pages
import render


class PageTests(unittest.TestCase):
    def test_interactive_example(self):
        page = (Path(__file__).resolve().parents[1] / "examples" / "review.html").read_text(
            encoding="utf-8")
        for anchor in ['id="settings"', 'id="typeset"', 'id="printProof"', 'id="only"',
                       'id="undoDelete"', 'id="noteNotice"', 'id="position"', 'data-proof="old"',
                       'data-proof="diff"', 'data-proof="new"', 'class="graphic-preview"',
                       'class="page-text en"', 'data-edit="', 'id="createNote"', 'results.tex',
                       '本轮修改前', 'Synthetic data', '雨后叶温']:
            self.assertTrue(anchor in page, anchor)

    @unittest.skipUnless(shutil.which("xelatex") and find_spec("PIL") and find_spec("pypdfium2"),
                         "可选 XeLaTeX 原版模板")
    def test_typeset_pages_have_visible_marks(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(__file__).resolve().parents[1] / "examples" / "typeset.py"
            subprocess.run([sys.executable, str(path), "--out", str(Path(tmp)/"review")],
                           check=True, stdout=subprocess.DEVNULL)
            html = (Path(tmp)/"review.html").read_text(encoding="utf-8")
        expected = {"inline": {"fff0ef", "e4f7ed"},
                    "block": {"fff1f0", "ecf8f3", "ffc9c5", "b7ecd0"}}
        palette = set.union(*expected.values())
        for view in ("old", "inline", "block", "new"):
            section = html.split(f'<section class="source {view}">', 1)[1].split("</section>", 1)[0]
            pages = re.findall('src="data:image/png;base64,([^"]+)"', section)
            self.assertEqual(len(pages), 2)
            for page in pages:
                with Image.open(BytesIO(base64.b64decode(page))) as im:
                    colors = {bytes(rgb).hex() for n, rgb in im.convert("RGB").getcolors(65536) if n > 100}
                self.assertTrue(expected.get(view, set()) <= colors)
                if view not in expected:
                    self.assertFalse(colors & palette)

    def test_pairs(self):
        self.assertEqual(pages.page_pairs(None, 2, 2), [[1, 1], [2, 2]])
        valid = [[1, 1], [None, 2], [2, 3]]
        self.assertEqual(pages.page_pairs(valid, 2, 3), valid)
        for pairs in [None, [[1, 1]], [[2, 1], [1, 2], [None, 3]],
                      [[1, 1], [2, 2], [2, 3]], [[1, True], [2, 2], [None, 3]],
                      [[None, None]] + valid]:
            with self.assertRaises(ValueError):
                pages.page_pairs(pairs, 2, 3)

    def test_source(self):
        for path in ("../other.pdf", "/tmp/x.pdf", "x.txt", "http://example.org/paper.pdf", None):
            with self.assertRaises(ValueError):
                pages.source(Path.cwd(), path)

    @unittest.skipUnless(all(find_spec(p) for p in ("pypdf", "pypdfium2", "PIL")), "可选 PDF 组件")
    def test_original_pages(self):
        import pypdf
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for lang, count in (("en", 2), ("zh", 1)):
                writer = pypdf.PdfWriter()
                for i in range(count):
                    writer.add_blank_page(width=170, height=220)
                writer.write(str(root / (lang + ".pdf")))
            pair = {"en": "en.pdf", "zh": "zh.pdf", "pairs": [[1, 1], [2, None]]}
            data = dict(version=1, title="Example", translation="示例", before="1", after="2",
                        pages={"inline": pair, "block": pair})
            out = pages.native(data, root, "block", ("html", "pdf"), render.shell)
            html = out["html"].decode()
            self.assertEqual(html.count('src="data:image/png;base64,'), 6)
            self.assertIn('id="block" checked', html)
            self.assertNotIn('id="old"', html)
            self.assertNotIn(str(root), html)
            pdf = pypdf.PdfReader(BytesIO(out["pdf"]))
            self.assertEqual(len(pdf.pages), 2)
            self.assertGreaterEqual(pdf.pages[1].mediabox.width, 340)
            del data["pages"]["inline"]
            with self.assertRaises(ValueError):
                pages.native(data, root, "block", ("html",), render.shell)
