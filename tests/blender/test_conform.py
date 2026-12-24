# SPDX-License-Identifier: GPL-3.0-or-later
"""Live Conform and its buttons while the reference is switched off or hidden."""
import contextlib
import io
import unittest

import bmesh
import bpy

import scenes
from om3d_retopo_draw import conform


class ConformCase(unittest.TestCase):
    """A retopo mesh with one vert on the sphere and one left 0.5 m above it on purpose."""

    def setUp(self):
        self.s = scenes.reset()
        conform.reset_state()
        self.ref = scenes.sphere("High")
        self.s.reference = self.ref
        self.retopo = scenes.mesh("Retopo", [(0, -1, 0), (0, 0, 1.5)])
        conform.tag(self.retopo, self.ref)
        self.printed = io.StringIO()

    def tearDown(self):
        scenes.mode("OBJECT")

    def verts(self):
        bm = bmesh.from_edit_mesh(self.retopo.data)
        bm.verts.ensure_lookup_table()
        return bm.verts

    def enter_edit_mode(self):
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        bpy.context.view_layer.update()

    def pull_first_vert(self, y):
        """Move a vert the way another tool would, let Live Conform run, and return where it is."""
        self.verts()[0].co.y = y
        bmesh.update_edit_mesh(self.retopo.data)
        with contextlib.redirect_stderr(self.printed):
            bpy.context.view_layer.update()
            conform._pass()
        return self.verts()[0].co.y


class SwitchedOffTest(ConformCase):
    def test_editing_goes_on_without_errors(self):
        self.ref.hide_viewport = True
        with contextlib.redirect_stderr(self.printed):
            self.enter_edit_mode()
        self.assertAlmostEqual(self.pull_first_vert(-1.3), -1.3, places=5)
        self.assertEqual(self.printed.getvalue(), "")

    def test_it_picks_up_again_when_the_reference_is_back(self):
        self.enter_edit_mode()                       # an earlier visit
        scenes.mode("OBJECT")
        self.retopo.data.vertices[1].co.z = 1.7
        self.ref.hide_viewport = True
        with contextlib.redirect_stderr(self.printed):
            self.enter_edit_mode()
        self.ref.hide_viewport = False
        bpy.context.view_layer.update()
        self.assertAlmostEqual(self.pull_first_vert(-1.3), -1.0, delta=0.02)
        self.assertAlmostEqual(self.verts()[1].co.z, 1.7, places=5)  # was off the surface already

    def test_conform_selected_and_bridge_selected_say_so(self):
        self.enter_edit_mode()
        self.ref.hide_viewport = True
        conform.surface.forget()
        for v in self.verts():
            v.select = True
        self.assertEqual(bpy.ops.om3d.conform_selected(), {"CANCELLED"})
        self.assertEqual(bpy.ops.om3d.bridge_conform(), {"CANCELLED"})
        self.assertEqual([tuple(v.co) for v in self.verts()], [(0, -1, 0), (0, 0, 1.5)])


class SnappingWhileDraggingTest(ConformCase):
    """Blender only snaps to what it shows. With the reference hidden, forced snapping would
    put the vert on whatever else is in view."""

    def test_it_is_only_forced_while_the_reference_can_be_seen(self):
        snap = bpy.context.scene.tool_settings
        self.assertFalse(snap.use_snap)
        self.ref.hide_set(True)
        self.enter_edit_mode()
        self.assertFalse(snap.use_snap)
        self.ref.hide_set(False)
        bpy.context.view_layer.update()
        self.assertTrue(snap.use_snap)
        self.ref.hide_viewport = True
        bpy.context.view_layer.update()
        self.assertFalse(snap.use_snap)

    def test_a_hidden_reference_is_still_conformed_to(self):
        self.ref.hide_set(True)
        self.enter_edit_mode()
        self.assertAlmostEqual(self.pull_first_vert(-1.3), -1.0, delta=0.02)
