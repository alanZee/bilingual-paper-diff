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

    def test_batch_filter_is_explicit_and_survives_next_build(self):
        def mark(action,*nums):
            with patch.object(sys, "argv", ["review", action, str(self.source), "--batch", *map(str,nums)]), \
                 redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                review.main()

        self.cli("start")
        self.cli("build")
        self.assertNotIn('id="hideReviewed"',gateway.current(
            self.data.parent,gateway.resolve(self.source))[0].html())
        self.cli("start", "--next", "--reviewed", "no", "--batch-list", "7")
        self.source.write_text("Two.\n")
        self.cli("build")
        root = self.data.parent
        route = gateway.resolve(self.source)
        old, stamp = gateway.current(root, route+"6/")
        saved = old.read()
        feedback = dict(saved, approvals={"approved": {"yes": True, "at": 1}})
        gateway.submit(root, route+"6/", stamp, feedback, saved)
        self.cli("start", "--next", "--reviewed", "no", "--batch-list", "8")
        files = {p:p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        with self.assertRaises(SystemExit):
            mark("mark-reviewed",6,99)
        self.assertEqual(files[self.data/"active.json"],(self.data/"active.json").read_bytes())
        self.assertFalse(any(c[2] for c in gateway.current(root,route)[0].choices))
        mark("mark-reviewed",6,7)
        for p, contents in files.items():
            if p.name != "active.json":
                self.assertEqual(p.read_bytes(),contents)
        self.source.write_text("Three.\n")
        self.cli("build")
        self.cli("build")
        current = gateway.current(root,route)[0]
        self.assertEqual([c[2] for c in current.choices],[False,True,True])
        html = current.html()
        self.assertLess(html.index('id="hideReviewed"'),html.index('id="batchSelect"'))
        self.assertIn('role="switch" aria-checked="true"',html)
        self.assertEqual(gateway.current(root,route+"6/")[0].read(),feedback)
        mark("mark-pending",7)
        self.assertEqual([c[2] for c in gateway.current(root,route+"6/")[0].choices],
                         [False,False,True])

    def test_retired_split_command_is_not_available(self):
        import rounds
        with patch.object(sys, "argv", ["rounds", "split", "--help"]), \
             redirect_stdout(StringIO()), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as stopped:
            rounds.main()
        self.assertEqual(stopped.exception.code, 2)
        self.assertFalse(self.data.parent.exists())

    def test_add_independent_rounds_without_changing_the_open_start(self):
        import rounds
        def run(*opts):
            with patch.object(sys, "argv", ["rounds", opts[0], str(self.source), *map(str,opts[1:])]), \
                 redirect_stderr(StringIO()), redirect_stdout(StringIO()):
                rounds.main()

        def stage(name, text):
            path=self.root.parent/name/self.source.name
            path.parent.mkdir()
            path.write_text(text)
            return path

        root = self.data.parent
        self.cli("start")
        self.cli("build")
        for number, text in [(8,"Eight.\n"), (9,"Nine.\n")]:
            self.cli("start", "--next", "--reviewed", "no", "--batch-list",str(number))
            self.source.write_text(text)
            self.cli("build")
        route = gateway.resolve(self.source)
        original, version = gateway.current(root, route)
        first=original.read()
        self.cli("start", "--next","--reviewed","no","--batch-list","10")
        saved=(self.data/"round.json").read_bytes()
        gateway.mark_batches(self.source,[7,8],True)
        a=stage("a","Eight.\n")
        b=stage("b","Eight revised.\n")
        c=stage("c","Nine revised.\n")
        def add_seven():
            run("add","--version","7.2","--before",a,"--after",b)
        with patch.object(review,"check_link",side_effect=ValueError("down")):
            with self.assertRaises(SystemExit):
                add_seven()
        self.assertEqual(gateway.current(root,route)[1],version)
        add_seven()
        with self.assertRaises(SystemExit):
            add_seven()
        run("add","--version","8.2","--from-start","--after",c)
        self.assertEqual((self.data/"round.json").read_bytes(),saved)
        self.assertEqual(gateway.current(root,route+"9/")[1],version)
        self.assertEqual(gateway.current(root,route)[1],version)
        self.source.write_text("Ten.\n")
        with self.assertRaises(SystemExit):
            self.cli("build")
        mid=c.read_text()
        c.write_text("newer draft")
        with self.assertRaises(SystemExit):
            self.cli("build","--after-round","8.2")
        c.write_text(mid)
        self.cli("build","--after-round","8.2")
        c.unlink()
        self.cli("build")
        actual=json.loads((self.data/"round.json").read_text())
        self.assertEqual(actual["sources"],json.loads(saved)["sources"])
        def bounds(key):
            store,stamp=gateway.current(root,route+key)
            info=review.settings(store.source(stamp))
            before=manuscript.recover_sources(info["sources"],info["patch"])
            return before[self.source.name],info["sources"][self.source.name]
        nine="Nine.\n"
        self.assertEqual(bounds("7-2/"),(a.read_text(),b.read_text()))
        self.assertEqual(bounds("8-2/"),(nine,mid))
        self.assertEqual(bounds(""),(mid,"Ten.\n"))
        self.assertEqual(bounds("9/"),(a.read_text(),nine))
        gateway.submit(root,route,version,dict(first,approvals={"approval1":{"yes":True,"at":2}}),first)
        self.assertTrue(original.read()["approvals"])
        self.assertFalse(gateway.current(root,route+"7-2/")[0].read()["approvals"])
        choices=gateway.current(root,route)[0].choices
        self.assertEqual(len([c for c in choices if not c[2]]),4)
        gateway.mark_batches(self.source,[7],True,2)
        self.assertEqual(len([c for c in gateway.current(root,route)[0].choices if not c[2]]),3)
        self.cli("status","--list")
        total=stage("total","One.\n")
        run("add","--version","7.2","--total","--before",total,"--after",b)
        self.assertEqual(bounds("7-2-all/"),(total.read_text(),b.read_text()))
        self.assertEqual(bounds("7-2/"),(a.read_text(),b.read_text()))
        self.assertTrue(any("全部差异" in c[0] for c in gateway.current(root,route)[0].choices))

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
