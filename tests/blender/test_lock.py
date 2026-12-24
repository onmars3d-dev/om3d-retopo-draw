# SPDX-License-Identifier: GPL-3.0-or-later
"""Lock Reference: the high poly can't be clicked, and gets back what the artist had set."""
import os
import unittest

import bpy

import scenes
from om3d_retopo_draw import mods


class LockTest(unittest.TestCase):
    def setUp(self):
        self.s = scenes.reset()
        self.a, self.b = scenes.sphere("A", sub=1), scenes.sphere("B", (3, 0, 0), sub=1)

    def unselectable(self):
        return [o.name for o in (self.a, self.b) if o.hide_select]

    def test_only_the_reference_is_locked(self):
        self.s.reference = self.a
        self.assertEqual(self.unselectable(), ["A"])
        self.s.reference = self.b
        self.assertEqual(self.unselectable(), ["B"])
        self.s.reference = None
        self.assertEqual(self.unselectable(), [])

    def test_it_is_unlocked_after_you_renamed_it(self):
        self.s.reference = self.a
        self.a.name = "Body_high"
        self.s.reference = self.b
        self.assertEqual(self.unselectable(), ["B"])

    def test_it_is_unlocked_after_saving_and_opening_the_file(self):
        self.s.reference = self.a
        self.a.name = "Body_high"
        path = os.path.join(bpy.app.tempdir, "locked.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        self.assertTrue(bpy.data.objects["Body_high"].hide_select)
        bpy.context.scene.om3d_topo.reference = bpy.data.objects["B"]
        self.assertFalse(bpy.data.objects["Body_high"].hide_select)

    def test_one_you_made_unselectable_yourself_stays_that_way(self):
        self.a.hide_select = True
        self.s.reference = self.a
        self.s.reference = self.b
        self.assertEqual(self.unselectable(), ["A", "B"])
        self.s.reference = self.a
        self.s.reference = None
        self.assertEqual(self.unselectable(), ["A"])

    def test_disabling_the_add_on_puts_both_back(self):
        self.b.hide_select = True
        for ref in (self.a, self.b):
            self.s.reference = ref
            mods.unlock_all()
            self.assertEqual(self.unselectable(), ["B"])

    def test_switching_the_lock_off_makes_it_selectable_whoever_locked_it(self):
        self.b.hide_select = True
        for ref in (self.a, self.b):
            self.s.lock_reference = True
            self.s.reference = ref
            self.s.lock_reference = False
            self.assertFalse(ref.hide_select)

    def test_with_the_lock_off_picking_a_reference_leaves_it_as_it_is(self):
        self.s.lock_reference = False
        self.a.hide_select = True
        self.s.reference = self.a
        self.s.reference = self.b
        self.assertEqual(self.unselectable(), ["A"])
