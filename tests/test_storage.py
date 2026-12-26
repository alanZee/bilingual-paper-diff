"""Private storage and retention on disposable projects. No running service needed."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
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
        self.assertFalse(self.hub.exists())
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

    def test_publish_and_keep_notes_without_alias(self):
        self.cli("start")
        self.source.write_text("Two.\n")
        self.cli("build")
        route = gateway.resolve(self.source)
        store, version = gateway.current(self.data.parent, route)
        before = store.read()
        after = dict(before, approvals={"approved": {"yes": True, "at": 1},
                                        "rejected": {"yes": False, "rejected": True, "at": 1}},
                     notes={"comment1": {"text": "Check", "anchor": {"quote": "Two"}, "at": 1}})
        first = store.epoch
        gateway.submit(self.data.parent, route, version, after, before)
        self.assertFalse(self.hub.exists())
        self.assertEqual(gateway.resolve(self.source), route)
        self.assertEqual(gateway.current(self.data.parent, route)[1], version)
        self.assertEqual(store.read(), after)
        self.cli("start", "--next", "--reviewed", "no", "--batch-list", "2")
        self.source.write_text("Three.\n")
        self.cli("build")
        archive = self.data / first / "review.page"
        self.assertTrue(archive.is_file())
        self.assertEqual(gateway.current(self.data.parent, route+"1/")[1], version)
        edited = dict(after, notes={"comment1": {"text":"Edited", "anchor":{"quote":"Two"}, "at": 2}})
        gateway.submit(self.data.parent, route, version, edited, after)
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

    def test_old_location_ignored_and_project_services_isolated(self):
        self.old.mkdir(parents=True)
        (self.old / "round.json").write_text("unrelated")
        self.cli("start")
        self.cli("build")
        self.assertEqual((self.old / "round.json").read_text(), "unrelated")
        self.assertEqual(len(list(self.old.iterdir())), 1)
        root = self.data.parent
        other = self.root.parent / "another" / self.root.name / root.name
        route = gateway.resolve(self.source)
        self.assertIsNone(gateway.current(other, route))
        self.assertNotEqual(gateway.plist(root), gateway.plist(other))
        config = gateway.configuration(root, 49190)
        self.assertEqual(config["ProgramArguments"][-1], str(root))
        self.assertNotIn("EnvironmentVariables", config)
        self.assertNotIn(str(self.hub), str(config))
        for action in ("link", "read"):
            with patch.object(sys, "argv", ["review", action, str(self.source)]), redirect_stdout(StringIO()) as out:
                review.main()
            if action == "link":
                self.assertIn(route, out.getvalue())
            else:
                self.assertEqual(json.loads(out.getvalue())["project"], self.project)

    def test_refuses_linked_manuscript_folder(self):
        self.data.parent.mkdir()
        self.old.mkdir(parents=True)
        self.data.symlink_to(self.old, target_is_directory=True)
        with self.assertRaises(SystemExit):
            self.cli("start")
        self.assertFalse(list(self.old.iterdir()))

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
