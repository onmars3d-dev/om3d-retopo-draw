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

    def two_scenes(self):
        """Both have A as their locked Reference. Returns the settings of each."""
        two = bpy.data.scenes.new("Two")
        two.collection.objects.link(self.a)
        for s in (self.s, two.om3d_topo):
            s.reference = self.a
        self.assertEqual(self.unselectable(), ["A"])
        return self.s, two.om3d_topo

    def test_it_stays_locked_until_the_last_scene_lets_go(self):
        both = self.two_scenes()
        for first, last in (both, both[::-1]):
            first.reference = self.b
            self.assertEqual(self.unselectable(), ["A", "B"])
            last.reference = None
            self.assertEqual(self.unselectable(), ["B"])
            first.reference = None
            for s in both:
                s.reference = self.a

    def test_a_scene_that_is_deleted_does_not_keep_it_locked(self):
        for deleted in (0, 1):
            both = self.two_scenes()
            other = both[1 - deleted]
            bpy.data.scenes.remove(both[deleted].id_data)
            other.reference = None
            self.assertEqual(self.unselectable(), [])
            self.setUp()

    def test_two_scenes_and_one_you_made_unselectable_yourself(self):
        self.a.hide_select = True
        for s in self.two_scenes():
            s.reference = None
            self.assertEqual(self.unselectable(), ["A"])

    def test_disabling_the_add_on_with_two_scenes(self):
        self.two_scenes()
        mods.unlock_all()
        self.assertEqual(self.unselectable(), [])

    def test_the_lock_button_works_whatever_another_scene_says(self):
        one, _two = self.two_scenes()
        one.lock_reference = False
        self.assertEqual(self.unselectable(), [])
        one.lock_reference = True
        self.assertEqual(self.unselectable(), ["A"])

    def test_with_the_lock_off_picking_a_reference_leaves_it_as_it_is(self):
        self.s.lock_reference = False
        self.a.hide_select = True
        self.s.reference = self.a
        self.s.reference = self.b
        self.assertEqual(self.unselectable(), ["A"])
