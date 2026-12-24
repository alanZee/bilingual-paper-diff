"""使用合成原版页核对双语页序和输出。"""
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from importlib.util import find_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pages
import render


class PageTests(unittest.TestCase):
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
