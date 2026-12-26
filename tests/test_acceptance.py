"""用合成手稿检验出稿验收，不访问用户服务。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import manuscript
import review


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.before = {"a.md": "10\n"}
        self.now = {"a.md": "12\n"}
        self.info = dict(project="a"*24, epoch="b"*24, sources=self.now,
                         patch=manuscript.patch(self.before, self.now))

    def check(self, *, previous=None, proof=""):
        page = proof + '<script type="application/json" id="settings">' + json.dumps(self.info) + '</script>'
        manuscript.check_page(page, "a"*24, "b"*24, self.before, self.now, previous, bool(proof))

    def test_wrong_epoch_sources_and_baseline(self):
        self.check()
        for key, value in (("epoch", "c"*24), ("project", "f"*24), ("sources", self.before),
                           ("patch", manuscript.patch({"a.md": "9\n"}, self.now))):
            with self.subTest(key=key), patch.dict(self.info, {key:value}), self.assertRaises(ValueError):
                self.check()

    def test_carry_checks_both_differences(self):
        start = {"a.md": "11\n"}
        self.info["reviewPatch"] = self.info["patch"]
        self.info["patch"] = manuscript.patch(start, self.now)
        self.check(previous=start)
        with self.assertRaises(ValueError):
            self.check()
        for key in ("patch", "reviewPatch"):
            with patch.dict(self.info, {key:""}), self.assertRaises(ValueError):
                self.check(previous=start)

    def test_empty_compiled_version(self):
        self.info['facsimile'] = True
        self.info['indexes'] = {v:{} for v in ("old","diff","new")}
        pages = ['<section data-proof="'+v+'"><div class="page-wrap en"></div></section>'
                 for v in ("old","diff","new")]
        self.check(proof="".join(pages))
        with self.assertRaises(ValueError):
            self.check(proof="".join(pages).replace('<div class="page-wrap en"></div>', '', 1))

    def test_only_changed_objects(self):
        rows = [dict(en=["x","x"]), dict(en=["a","b"]), dict(en=["c","d"]),
                dict(en=["e","f"]), dict(en=["plot","plot"],whole=True)]
        meta = [dict(role=v) for v in ("gather","text","tabular*","algorithmic","code")]
        self.assertEqual(set(manuscript.changed_objects(rows,meta)), {"表格","算法","插图"})
        rows[0]["en"][1]="y"
        self.assertIn("公式", manuscript.changed_objects(rows,meta))

    def test_live_probe_rejects_wrong_version_and_http_errors(self):
        with patch.object(review, "HTTPConnection") as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.getheader.return_value = '"abc"'
            review.check_link("http://127.0.0.1:4567/test/", "abc")
            conn.return_value.request.assert_called_once_with("HEAD", "/test/")
            with self.assertRaises(ValueError):
                review.check_link("http://127.0.0.1:4567/test/", "old")
            reply.status = 404
            with self.assertRaises(ValueError):
                review.check_link("http://127.0.0.1:4567/test/", "abc")
            conn.return_value.request.side_effect=TimeoutError()
            with self.assertRaises(ValueError):
                review.check_link("http://127.0.0.1:4567/test/", "abc")
