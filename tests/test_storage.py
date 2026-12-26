"""Private storage and retention on disposable projects. No running service needed."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from threading import Event, Thread
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gateway
import manuscript
import review
import storage


class ProjectStorage(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name).resolve() / "project with spaces"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.source = self.root / "sub" / "main.tex"
        self.source.parent.mkdir()
        self.source.write_text("One.\n")
        self.project = manuscript.digest(str(self.source))
        self.data = self.root / ".bilingual-paper-diff" / self.project
        self.hub = self.root.parent / "hub"
        self.old = self.hub / self.project
        for context in (patch.dict(os.environ, BILINGUAL_REVIEW_HOME=str(self.hub)),
                        patch.object(gateway, "installed", return_value=True),
                        patch.object(gateway, "port_number", return_value=58001),
                        patch.object(review, "check_link")):
            context.start()
            self.addCleanup(context.stop)

    def cli(self, verb, *extra):
        with patch.object(sys, "argv", ["manuscript", verb, str(self.source), *extra]), \
             redirect_stderr(StringIO()), redirect_stdout(StringIO()) as out:
            manuscript.main()
            return out.getvalue()

    def test_new_project(self):
        self.assertIn("first", self.cli("status"))
        self.assertFalse(self.data.parent.exists())
        self.cli("start")
        self.source.write_text("Two.\n")
        self.cli("build")
        self.assertTrue((self.data / "round.json").is_file())
        self.assertTrue((self.data / "current.page").is_file())
        self.assertTrue(self.old.samefile(self.data))
        self.assertEqual(len(list(self.data.glob("*/review-state.json"))), 1)
        self.assertEqual(subprocess.check_output(["git","ls-files","-o","--exclude-standard"],
                                                cwd=self.root).splitlines(), [b"sub/main.tex"])
        self.assertFalse(subprocess.check_output(["git","ls-files","--stage"], cwd=self.root))
        first = self.data / "current.page"
        page = first.read_bytes()
        self.source = self.root / "second.tex"
        self.source.write_text("Other paper.\n")
        self.cli("start")
        self.cli("build", "--offline")
        self.assertEqual(first.read_bytes(), page)
        self.assertEqual(len(list(self.data.parent.glob("*/review-offline.html"))), 1)

    def test_migrate_active_and_keep_notes(self):
        # Use the legacy layout for a full, live page.
        self.cli("start", "--session", str(self.old))
        self.source.write_text("Two.\n")
        self.cli("build", "--session", str(self.old))
        route = gateway.resolve(self.source)
        store, version = gateway.current(route)
        before = store.read()
        after = dict(before, approvals={"approved": {"yes": True, "at": 1},
                                        "rejected": {"yes": False, "rejected": True, "at": 1}},
                     notes={"comment1": {"text": "Check", "anchor": {"quote": "Two"}, "at": 1}})
        first = store.epoch
        # A writer using the old URL must see the same lock and state after the swap.
        entered = Event()
        def writer():
            entered.set()
            gateway.submit(route, version, after, before)

        exchange = storage._exchange
        thread = Thread(target=writer)
        def while_locked(old, new):
            thread.start()
            self.assertTrue(entered.wait(3))
            exchange(old, new)

        with patch.object(storage, "_exchange", side_effect=while_locked):
            self.cli("migrate")
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.cli("migrate")
        self.assertTrue(self.old.is_symlink())
        self.assertEqual(gateway.resolve(self.source), route)
        self.assertEqual(gateway.current(route)[1], version)
        self.assertEqual(store.read(), after)
        self.cli("start", "--next", "--reviewed", "no", "--batch-list", "2")
        self.source.write_text("Three.\n")
        self.cli("build")
        archive = self.data / first / "review.page"
        self.assertTrue(archive.is_file())
        self.assertEqual(gateway.current(route+"1/")[1], version)
        edited = dict(after, notes={"comment1": {"text":"Edited", "anchor":{"quote":"Two"}, "at": 2}})
        gateway.submit(route, version, edited, after)
        self.assertEqual(store.read(), edited)
        export = archive.with_name("saved.html")
        export.write_text("independent")
        other = self.data / ("f"*24) / "review.page"
        review.save(other, "unrelated")
        wrong = self.data / ("c" * 24)
        wrong.mkdir()
        (wrong / "review.page").write_bytes(archive.read_bytes())
        (wrong / "review-state.json").write_text(json.dumps(dict(edited, epoch=wrong.name)))
        self.cli("start", "--next", "--reviewed", "yes")
        with patch.object(review, "check_link", side_effect=ValueError("unavailable")):
            with self.assertRaises(SystemExit):
                self.cli("build")
        self.assertTrue(archive.exists())
        active = json.loads((self.data / "active.json").read_text())
        with patch.object(gateway, "versions", side_effect=KeyError("bad manifest")), redirect_stderr(StringIO()):
            self.assertEqual(storage.prune(self.data, self.project, active["version"]), 0)
        self.assertTrue(archive.exists())
        self.cli("build")
        self.assertFalse(archive.exists())
        self.assertTrue((wrong / "review.page").exists())
        self.assertEqual(export.read_text(), "independent")
        self.assertEqual(other.read_text(), "unrelated")
        self.assertEqual(json.loads((archive.parent/"review-state.json").read_text()), edited)
        self.assertTrue((self.data/"current.page").is_file())

    def test_interrupted_move_is_recoverable(self):
        self.cli("start", "--session", str(self.old))
        saved = (self.old / "round.json").read_bytes()
        with patch.object(storage, "_exchange", side_effect=OSError("failed move")):
            with self.assertRaises(SystemExit):
                self.cli("migrate")
        self.assertFalse(self.data.is_symlink())
        self.assertEqual((self.old / "round.json").read_bytes(), saved)
        # Simulate termination immediately before the atomic exchange.
        self.data.symlink_to(self.data, target_is_directory=True)
        self.cli("migrate")
        self.assertTrue(self.old.samefile(self.data))
        self.assertEqual((self.data / "round.json").read_bytes(), saved)

    def test_conflicting_storage_not_merged(self):
        self.old.mkdir(parents=True)
        self.data.mkdir(parents=True)
        for folder in (self.data, self.old):
            (folder/"marker").write_text(str(folder))
        with self.assertRaises(SystemExit):
            self.cli("start")
        for folder in (self.data, self.old):
            self.assertEqual((folder/"marker").read_text(), str(folder))

    def test_untrusted_location(self):
        elsewhere = self.root.parent/"elsewhere"
        elsewhere.mkdir()
        self.data.parent.symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaises(SystemExit):
            self.cli("start")
        self.assertFalse(list(elsewhere.iterdir()))
        self.data.parent.unlink()
        self.data.parent.mkdir()
        marker = self.data.parent / "tracked"
        marker.write_text("unrelated")
        subprocess.run(["git","add","--",str(marker)],cwd=self.root,check=True)
        with self.assertRaises(SystemExit):
            self.cli("start")
        self.assertFalse(self.data.exists())
