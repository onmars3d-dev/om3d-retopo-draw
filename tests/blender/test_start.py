# SPDX-License-Identifier: GPL-3.0-or-later
"""Which mesh a session draws into, and when it refuses to start."""
import unittest

import bpy

import scenes
from om3d_retopo_draw import mods
from om3d_retopo_draw.constants import RETOPO_TAG


class StartCase(unittest.TestCase):
    def setUp(self):
        self.s = scenes.reset()
        self.ref = scenes.sphere("High")
        self.s.reference = self.ref
        self.session = scenes.Session()

    def tearDown(self):
        if self.session.ctx.window_manager.om3d_topo_running:
            self.session.stop()
        scenes.mode("OBJECT")


class TargetMeshTest(StartCase):
    def start_with(self, obj, mode="OBJECT"):
        scenes.activate(obj)
        scenes.mode(mode)
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        return self.session.obj

    def test_a_prop_that_happens_to_be_active_is_left_alone(self):
        self.s.mirror = True
        for mode in ("OBJECT", "SCULPT"):
            prop = scenes.sphere("Prop " + mode, (5, 0, 0), sub=2)
            drawn_on = self.start_with(prop, mode)
            self.assertEqual(drawn_on.name[:11], "High_retopo", mode)
            self.assertNotIn(RETOPO_TAG, prop)
            self.assertEqual(len(prop.modifiers), 0)
            self.assertIn(mods.MIRROR, drawn_on.modifiers)
            self.assertIn(prop.name, " ".join(self.session.reports))
            self.session.stop()
            scenes.mode("OBJECT")

    def test_a_mesh_from_elsewhere_is_used_when_you_are_in_its_edit_mode(self):
        started = scenes.sphere("Started by hand", (0, 0, 0), sub=1)
        self.assertEqual(self.start_with(started, "EDIT"), started)
        self.session.stop()
        scenes.mode("OBJECT")
        self.assertEqual(self.start_with(started), started)  # from now on also from Object Mode
        self.assertEqual(self.session.reports, [])

    def test_a_mesh_without_faces_is_used(self):
        for name, verts in (("Empty", []), ("Dots", [(0, -1, 0), (0.1, -1, 0)])):
            obj = scenes.mesh(name, verts)
            self.assertEqual(self.start_with(obj), obj)
            self.session.stop()
            scenes.mode("OBJECT")
        self.assertEqual(self.session.reports, [])
