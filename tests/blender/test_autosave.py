# SPDX-License-Identifier: GPL-3.0-or-later
"""The recovery copy Retopo Draw writes, because Blender's own autosave waits while it runs.

The timing itself (a real minute with the mode on) needs a window and is checked by hand."""
import os
import tempfile
import time
import unittest

import bpy

import scenes


class AutosaveTest(unittest.TestCase):
    def setUp(self):
        self.s = scenes.reset()
        self.s.reference = scenes.sphere("High")
        self.dir = tempfile.TemporaryDirectory()
        self.temp = os.path.join(self.dir.name, "temp")
        self.work = os.path.join(self.dir.name, "work")
        os.makedirs(self.temp)
        os.makedirs(self.work)
        self.prefs = bpy.context.preferences.filepaths
        self.prefs.temporary_directory = self.temp
        self.prefs.use_auto_save_temporary_files = True
        self.prefs.auto_save_time = 1
        self.own = os.path.join(self.work, "body.blend")
        bpy.ops.wm.save_as_mainfile(filepath=self.own)
        self.session = scenes.Session()
        self.session.start()
        self.session.click((0, 0))

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")
        self.prefs.temporary_directory = ""
        self.dir.cleanup()

    def wait(self, seconds):
        """Pretend that much time went by, then move the mouse."""
        self.session.autosaved_at = getattr(self.session, "autosaved_at", time.monotonic()) - seconds
        self.session.move((10, 10))

    def copies(self):
        return sorted(f for f in os.listdir(self.temp) if ".blend" in f)

    def test_a_copy_with_the_drawing_in_it_is_written_when_the_interval_has_passed(self):
        self.wait(50)
        self.assertEqual(self.copies(), [])
        self.wait(20)
        copies = self.copies()
        self.assertEqual(len(copies), 1, copies)
        self.assertRegex(copies[0], r"^body_\d+_retopo_autosave.*\.blend$")
        with bpy.data.libraries.load(os.path.join(self.temp, copies[0])) as (src, dst):
            dst.meshes = [m for m in src.meshes if "retopo" in m]
        self.assertEqual([len(m.vertices) for m in dst.meshes], [1])

    def test_the_open_file_is_left_alone(self):
        before = open(self.own, "rb").read()
        self.wait(70)
        self.assertEqual(len(self.copies()), 1)
        self.assertEqual(open(self.own, "rb").read(), before)
        self.assertEqual(os.path.normpath(bpy.data.filepath), os.path.normpath(self.own))
        self.assertEqual(os.listdir(self.work), ["body.blend"])

    def test_it_follows_the_autosave_preference(self):
        self.prefs.use_auto_save_temporary_files = False
        self.wait(600)
        self.assertEqual(self.copies(), [])
        self.prefs.use_auto_save_temporary_files = True
        self.prefs.auto_save_time = 5
        self.session.autosaved_at = time.monotonic()
        self.wait(70)
        self.assertEqual(self.copies(), [])
        self.wait(240)
        self.assertEqual(len(self.copies()), 1)

    def test_the_next_copy_replaces_the_one_before(self):
        self.wait(70)
        first = self.copies()
        self.session.click((150, 0))
        self.wait(70)
        self.assertEqual(len(self.copies()), 1, self.copies())
        self.assertNotEqual(self.copies(), first)

    def test_a_recovery_copy_the_artist_went_on_working_in_is_never_replaced(self):
        self.wait(70)
        theirs = os.path.join(self.temp, self.copies()[0])
        with open(theirs, "ab") as f:  # what saving into it does: other content, a later time
            f.write(b"their work")
        os.utime(theirs, ns=(1, 1))
        for _ in range(3):
            self.wait(70)
        with open(theirs, "rb") as f:
            self.assertTrue(f.read().endswith(b"their work"))
        self.assertEqual(len(self.copies()), 2, self.copies())

    def test_an_add_on_that_shows_your_keys_does_not_keep_the_copy_away(self):
        self.session.ctx.window = bpy.context.window
        scenes.run_operator()
        self.wait(70)
        self.assertEqual(len(self.copies()), 1)

    def test_nothing_is_written_during_another_tool_or_a_drag(self):
        """One of Blender's tools keeps the mouse moves to itself until it's done. The knife lets the wheel and
        the middle mouse button through, and a timer can come along with every tool."""
        self.session.autosaved_at -= 70
        for kind, value in (("WHEELUPMOUSE", "PRESS"), ("MIDDLEMOUSE", "PRESS"), ("TIMER", "NOTHING"),
                            ("TIMER_REPORT", "NOTHING")):
            self.session.send(kind, value, (0, 0))
        self.assertEqual(self.copies(), [])
        self.session.send("LEFTMOUSE", "PRESS", (0, 0))
        self.wait(70)
        self.assertEqual(self.copies(), [])
        self.session.send("LEFTMOUSE", "RELEASE", (10, 10))
        self.wait(0)
        self.assertEqual(len(self.copies()), 1)
