"""Private handoff for an interactive review, without a browser export."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import review


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.page = ROOT / "examples" / "review.html"
        self.store = review.Store(self.page, self.folder)
        self.first = self.store.read()
        self.note = dict(text="Check units", anchor=dict(quote="temperature"), at=1)

    def write(self, before, field, key, value):
        draft = json.loads(json.dumps(before))
        draft[field][key] = value
        return self.store.write(draft, before)

    def test_concurrent_tabs_delete_restore_and_approval(self):
        a = self.write(self.first, "notes", "comment1", self.note)
        b = self.write(self.first, "approvals", "approval1", dict(at=3, yes=True))
        self.assertEqual(b["notes"], a["notes"])
        c = self.write(a, "notes", "comment1", dict(at=4, deleted=True))
        self.assertTrue(c["approvals"]["approval1"]["yes"])
        self.write(b, "approvals", "approval1", dict(at=5, yes=False))
        with self.assertRaises(review.Conflict):
            self.write(a, "notes", "comment1", dict(self.note, at=7, text="stale"))
        self.assertTrue(self.store.read()["notes"]["comment1"]["deleted"])
        d = self.write(c, "notes", "comment1", dict(self.note, at=8))
        self.assertFalse(d["approvals"]["approval1"]["yes"])
        self.assertEqual(review.Store(self.page, self.folder).read(), d)
        self.assertEqual(self.write(c, "notes", "comment1", dict(self.note, at=8)), d)
        self.assertEqual(self.store.path.stat().st_mode & 0o077, 0)

    def test_legacy_import_once_and_isolation(self):
        old = dict(self.first, notes=dict(comment1=self.note))
        del old["epoch"]
        self.store.write(old)
        self.write(self.store.read(), "notes", "comment1", dict(at=2, deleted=True))
        self.store.write(old)
        self.assertTrue(self.store.read()["notes"]["comment1"]["deleted"])
        for invalid in [dict(old, project="mismatch"), dict(old, epoch="mismatch"),
                        dict(old, notes={"comment1": {}}), dict(old, approvals={"decision": {"at": 3, "yes": "true"}})]:
            with self.assertRaises(ValueError):
                self.store.write(invalid)
        newer = self.folder / "next.html"
        newer.write_text(self.page.read_text().replace(self.first["epoch"], "0"*24))
        self.assertEqual(review.Store(newer, self.folder).read()["notes"], {})

    def test_only_live_page_gets_connection(self):
        page = self.store.html()
        self.assertIn("connect-src 'self'", page)
        self.assertIn("已同步到本机", page)
        self.assertNotIn("已保存到此浏览器", page)
        self.assertNotIn("connect-src", self.page.read_text())

    def test_next_batch_carries_only_current_approvals(self):
        from unittest.mock import patch
        import os
        import subprocess
        with patch.dict(os.environ, BILINGUAL_REVIEW_HOME=str(self.folder / 'records')):
            subprocess.run(['git', 'init', '-q'], cwd=self.folder, check=True)
            entry = self.folder / 'example.md'
            entry.write_text('Some text.\n')

            def run(action, *args):
                return subprocess.check_output([sys.executable, str(ROOT / 'scripts' / 'manuscript.py'),
                                                action, str(entry), '--session', str(self.folder), *args])

            run('start')
            entry.write_text('Updated text.\n')
            run('build')
            html = self.folder / 'review.html'
            store = review.Store(html)
            store.write(dict(store.read(), notes=dict(comment1=self.note),
                             approvals=dict(approval1=dict(yes=True, at=4))))
            run('build')
            config = review.settings(html.read_text())
            self.assertTrue(config['state']['approvals']['approval1']['yes'])
            self.assertFalse(config['state']['notes'])
            self.assertEqual(store.read()['notes']['comment1'], self.note)
            run('start', '--next', '--reviewed', 'yes')
            run('build')
            self.assertNotIn('state', review.settings(html.read_text()))
            with self.assertRaises(review.Conflict):
                store.html()
