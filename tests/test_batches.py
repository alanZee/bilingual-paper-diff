"""Exercise the agent workflow against temporary working copies and review records."""
import json
import os
from importlib.util import find_spec
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import review


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.entry = self.root / "paper.tex"
        self.page = self.root / "test.html"
        self.home = self.root / "state"
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.entry.write_text("On day 1 we used 10 samples and 20 controls.\n")

    def cli(self, verb, *args, fail=False):
        p = subprocess.run([sys.executable, str(SCRIPTS / "manuscript.py"), verb,
                            str(self.entry), *args], cwd=self.root, text=True,
                           env=dict(os.environ, BILINGUAL_REVIEW_HOME=str(self.home)),
                           capture_output=True)
        self.assertEqual(bool(p.returncode), fail, p.stderr[-500:])
        return p.stderr if fail else p.stdout

    def build(self, text=None, *args):
        if text is not None:
            self.entry.write_text(text)
        self.cli("build", "--offline", "--out", self.page, *args)
        page = self.page.read_text()
        self.info = review.settings(page)
        self.store = review.Store(self.page, self.home)
        self.ids = {s: k for k, s in re.findall(r'<ins data-edit="(\w+)">([^<]+)</ins>', page)}
        return page.split('<main>')[1].split('</main>')[0]

    def next(self, answer, *args):
        self.cli("start", "--next", "--reviewed", answer, *args)

    def test_opt_in_keeps_increments_independent(self):
        import gateway
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        with patch.dict(os.environ, BILINGUAL_REVIEW_HOME=str(self.home)), \
             patch.object(gateway, 'installed', return_value=True), \
             patch.object(gateway, 'port_number', return_value=50001), \
             patch.object(review, 'check_link') as probe:
            def run(verb, *args):
                import manuscript
                with redirect_stdout(StringIO()), patch.object(sys, 'argv', ['manuscript', verb, str(self.entry), *args]):
                    manuscript.main()

            run('start')
            self.entry.write_text("On day 1 we used 12 samples and 20 controls.\n")
            run('build')
            link = gateway.resolve(self.entry)
            first, version = gateway.current(link)
            probe.assert_called_once_with('http://127.0.0.1:50001'+link, version)
            self.assertNotIn('id="batchSelect"', first.html(version))
            state = first.read()
            run('start', '--next', '--reviewed', 'no', '--batch-list', '6')
            # While the next batch is being edited, keep the old page live.
            self.assertEqual(gateway.current(link)[1], version)
            self.entry.write_text("On day 1 we used 12 samples and 24 controls.\n")
            run('build')
            second, stamp = gateway.current(link)
            html = second.html(stamp)
            self.assertIn('id="batchSelect"', html)
            self.assertNotIn('reviewPatch', review.settings(html))
            self.assertRegex(html, r'<ins data-edit="\w+">24</ins>')
            self.assertNotRegex(html, r'<ins data-edit="\w+">12</ins>')
            self.assertIn("ask", self.cli("status"))
            run('build')
            self.assertEqual(gateway.current(link+'5/')[1], version)
            run('start', '--next', '--reviewed', 'no', '--batch-list', '7')
            self.entry.write_text("On day 1 we used 13 samples and 24 controls.\n")
            run('build')
            for number in (5, 6, 7):
                store, stamp = gateway.current(link + str(number) + '/')
                html = store.html(stamp)
                self.assertEqual(html.count('<option '), 3)
                self.assertRegex(html, f'selected>第 {number} 批')
                self.assertNotIn('id="batchSelect"', store.source(stamp))
            updated = dict(state, approvals=dict(approval1=dict(yes=True, at=11)))
            gateway.submit(link, version, updated, state)
            self.assertEqual(gateway.current(link+'5/')[0].read(), updated)
            self.assertFalse(gateway.current(link)[0].read()['approvals'])
            old = subprocess.check_output([sys.executable, str(SCRIPTS/'review.py'), 'read',
                                           str(self.entry), '--batch', '5'])
            self.assertEqual(json.loads(old), updated)
            run('start', '--next', '--reviewed', 'no')
            run('build')
            current, stamp = gateway.current(link)
            self.assertNotIn('id="batchSelect"', current.html(stamp))
            self.assertIn('reviewPatch', review.settings(current.source(stamp)))
            self.assertIsNone(gateway.current(link+'5/'))
            with self.assertRaisesRegex(ValueError, "合并稿"):
                gateway.prepare_batch(current.project, current.epoch, 9)

    def test_list_requires_a_live_previous_batch(self):
        self.cli("start")
        self.build("On day 1 we used 12 samples and 20 controls.\n")
        args = ("start", "--next", "--reviewed", "no", "--batch-list")
        self.assertIn('本机', self.cli(*args, '6', fail=True))
        self.assertIn('ask', self.cli('status'))

    def test_ask_and_rebuild(self):
        self.assertIn("first", self.cli("status"))
        self.cli("start")
        self.assertIn("open", self.cli("status"))
        self.build("On day 1 we used 12 samples and 20 controls.\n")
        self.assertIn("ask", self.cli("status"))
        self.assertIn("--reviewed", self.cli("start", "--next", fail=True))
        self.assertIn("data-edit", self.build())
        self.next("yes")
        self.assertNotIn("data-edit", self.build())
        self.assertIn("ask", self.cli("status"))
        self.next("always")
        self.build("On day 1 we used 14 samples and 20 controls.\n")
        self.assertIn("always", self.cli("status"))
        self.cli("start", "--next")
        self.assertNotIn("data-edit", self.build())
        self.assertIn("ask", self.cli("status", "--ask-again"))
        self.entry = self.root / "other.tex"
        self.entry.write_text("Other.\n")
        self.page = self.root / "other.html"
        self.cli("start")
        self.build()
        self.assertIn("ask", self.cli("status"))

    def test_cherry_pick_feedback_and_revise(self):
        a = "On day 1 we used 10 samples and 20 controls. Scores were 30 and 40.\n"
        b = "On day 2 we used 11 samples and 21 controls. Scores were 31 and 41.\n"
        self.entry.write_text(a)
        self.cli("start")
        self.build(b)
        state = self.store.read()
        state["approvals"] = {self.ids["2"]: dict(yes=True, at=10),
                              self.ids["11"]: dict(yes=False, rejected=True, at=11),
                              self.ids["41"]: dict(yes=False, at=12)}
        state["notes"] = dict(comment01=dict(at=12, text="check",
                                anchor=dict(quote="21", edits=[self.ids["21"]])),
                              comment02=dict(deleted=True, at=14))
        self.store.write(state)
        prior = self.store.path.read_bytes()
        self.assertIn(self.ids["31"], self.cli("status", "--list"))
        self.cli("start", "--next", "--reviewed", "no", "--named", "bad-id", fail=True)
        self.next("no", "--named", self.ids["31"])
        body = self.build(b.replace("11 samples", "16 samples"))
        self.assertEqual(set(self.ids), {"16", "41"})
        self.assertIn(">11</del>", body)
        self.assertIn(">40</del>", body)
        self.assertNotIn(">10</del>", body)
        self.assertNotIn("40.", self.info["patch"])
        self.assertIn("40.", self.info["reviewPatch"])
        self.assertEqual(prior, (self.home / state["project"] / state["epoch"] / "review-state.json").read_bytes())
        self.assertNotIn("state", self.info)
        self.assertEqual(self.info["sources"]["paper.tex"], self.entry.read_text())
        self.assertEqual(subprocess.check_output(["git","ls-files"], cwd=self.root), b"")

    def test_carry_twice_then_revert(self):
        self.cli("start")
        b = "On day 1 we used 12 samples and 20 controls.\n"
        self.build(b)
        self.next("no")
        self.build(b.replace("20", "24"))
        self.assertEqual(set(self.ids), {"12", "24"})
        self.next("no")
        self.build()
        self.assertEqual(set(self.ids), {"12", "24"})
        body = self.build(b.replace("12", "10").replace("20", "24"))
        self.assertEqual(set(self.ids), {"10", "24"})
        self.assertIn(">12</del>", body)
        self.next("yes")
        self.assertNotIn("data-edit", self.build())

    def test_bilingual_note_and_epoch(self):
        a = "We saw 10 birds and 30 fish.\n% 中文：观察到10只鸟和30条鱼。\n"
        self.entry.write_text(a)
        self.cli("start")
        self.build(a.replace("10","12").replace("30","35"))
        state = self.store.read()
        state["notes"]["comment1"] = dict(at=1, text="check", anchor=dict(
            label="paper.tex · L1", lang="zh", quote="12只鸟"))
        exported = self.root/"state.json"
        exported.write_text(json.dumps(dict(state, epoch="c"*24)))
        self.cli("start", "--next", "--reviewed", "no", "--state", exported, fail=True)
        exported.write_text(json.dumps(state))
        self.next("no", "--state", exported)
        self.build()
        self.assertEqual(set(self.ids), {"35"})

    @unittest.skipUnless(find_spec("PIL"), "Optional image previews")
    def test_new_image_and_intervening_edit(self):
        from PIL import Image
        image = self.root / "pic.png"
        def color(c):
            Image.new("RGB", (12,12), c).save(image)
        self.entry.write_text(self.entry.read_text() + "\n\\includegraphics{pic.png}\n")
        color("blue")
        self.cli("start")
        color("red")
        self.build(self.entry.read_text().replace("10","11"))
        self.entry.write_text("Personal edit.\n\n" + self.entry.read_text())
        self.next("no")
        body = self.build()
        self.assertIn('class="graphic-pair"', body)
        self.assertEqual(set(self.ids), {"11"})
        self.assertEqual(self.info["changedObjects"], [])
        color("blue")
        body = self.build()
        self.assertEqual(self.info["changedObjects"], ["插图"])
        self.assertIn('class="graphic-pair"', body)

    def test_carried_formula_does_not_trigger_repeat_check(self):
        self.entry.write_text("First sentence.\n\n\\[x=1\\]\n")
        self.cli("start")
        self.build("First sentence.\n\n\\[x=2\\]\n")
        self.assertEqual(self.info["changedObjects"], ["公式"])
        self.next("no")
        self.build("New sentence.\n\n\\[x=2\\]\n")
        self.assertIn("reviewPatch", self.info)
        self.assertEqual(self.info["changedObjects"], [])

    def test_mixed_add_delete_and_one_comment(self):
        a = "Header.\n\nRed only.\n\nGreen only.\n\nFooter.\n"
        b = "Header.\n\nGreen only.\n\nFooter.\n\nA new paragraph.\n"
        self.entry.write_text(a)
        self.cli("start")
        self.build(b)
        self.next("no", "--named", self.ids["A new paragraph."])
        body = self.build()
        self.assertIn(">Red only.</del>", body)
        self.assertFalse(self.ids)
        self.assertIn("A new paragraph.", body)

    def test_first_insert_is_inside_document(self):
        a = "\\documentclass{article}\n\\begin{document}\nFirst draft.\n\\end{document}\n"
        b = a.replace("First draft.", "New preface.\n\nFirst draft revised.")
        self.entry.write_text(a)
        self.cli("start")
        self.build(b)
        self.next("no", "--named", self.ids["New preface."])
        body = self.build()
        self.assertNotIn(">New preface.</ins>", body)
        self.assertIn("New preface.", body)
        self.assertNotIn("-New preface.", self.info["reviewPatch"])
        self.assertNotIn("+New preface.", self.info["reviewPatch"])

    def test_note_does_not_hide_ambiguous_siblings(self):
        a = "Hot days and wet nights.\n% 中文：白天热、晚上潮湿。\n"
        self.entry.write_text(a)
        self.cli("start")
        self.build("Cool days and dry nights.\n% 中文：白天冷、晚上干燥。\n")
        state = self.store.read()
        state["notes"]["comment1"] = dict(at=1, text="check", anchor=dict(
            label="paper.tex · L1", lang="en", quote="Cool", edits=[self.ids["Cool"]]))
        self.store.write(state)
        self.next("no")
        self.build()
        self.assertNotIn("Cool", self.ids)
        self.assertIn("dry", self.ids)

    def test_same_old_edit_and_new_edits_in_another_file(self):
        self.entry.write_text("\\input{part}\n")
        child = self.root/"part.tex"
        child.write_text("Sample 10, temperature 22.\n")
        self.cli("start")
        child.write_text("Sample 11, temperature 23.\n")
        self.build()
        self.next("no", "--named", self.ids["11"])
        child.write_text("Sample 13, temperature 23.\n")
        body = self.build()
        self.assertIn(">11</del>", body)
        self.assertIn(">22</del>", body)
        self.assertEqual(set(self.ids), {"13","23"})


    def test_migrated_live_page_without_round(self):
        import gateway
        from contextlib import redirect_stdout
        from io import StringIO
        self.cli("start")
        self.build("On day 2 we used 11 samples and 20 controls.\n")
        folder = self.home / self.info["project"]
        gateway.publish(self.store, self.page.read_text())
        (folder/"round.json").unlink()
        self.assertIn("ask", self.cli("status"))
        self.next("no", "--named", self.ids["11"])
        self.build()
        self.assertEqual(set(self.ids), {"2"})

    def test_disjoint_new_paragraph_and_adjacent_old_additions(self):
        self.cli("start")
        self.build(self.entry.read_text() + "\nFirst added line.\n\nSecond added line.\n")
        self.next("no")
        body = self.build(self.entry.read_text().replace("First added", "First revised"))
        self.assertIn(">Second added line.</ins>", body)
        self.assertIn(">revised</ins>", body)

    def test_new_prefix_keeps_old_word_edit(self):
        self.entry.write_text("Early rain was measured.\n")
        self.cli("start")
        self.build("Late rain was measured.\n")
        self.next("no")
        body = self.build("Here, Late rain was measured.\n")
        self.assertIn(">Early</del>", body)

if __name__ == "__main__":
    unittest.main()
