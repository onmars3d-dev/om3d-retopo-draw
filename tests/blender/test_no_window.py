# SPDX-License-Identifier: GPL-3.0-or-later
"""A script or a timer that has just opened a file runs without a window. Until it returns,
context.edit_object and context.active_object don't exist. Everything of ours that can run in
that moment has to do without them."""
import contextlib
import io
import unittest

import bmesh
import bpy

import om3d_retopo_draw
import scenes
from om3d_retopo_draw import conform, operator, overlay


class NoWindowTest(unittest.TestCase):
    def setUp(self):
        self.s = scenes.reset()
        conform.reset_state()
        self.other = scenes.sphere("Other", (4, 0, 0), sub=1)
        self.ref = scenes.sphere("High")
        self.s.reference = self.ref
        self.retopo = scenes.mesh("Retopo", [(0, -1, 0)])
        conform.tag(self.retopo, self.ref)
        self.printed = io.StringIO()

    def tearDown(self):
        scenes.mode("OBJECT")

    def vert(self):
        return next(iter(bmesh.from_edit_mesh(self.retopo.data).verts))

    @contextlib.contextmanager
    def no_window(self):
        with bpy.context.temp_override(window=None), contextlib.redirect_stderr(self.printed):
            self.assertFalse(hasattr(bpy.context, "edit_object"))
            yield

    def script(self):
        """What a script may do in that moment, and every handler and timer that can run then."""
        self.other.location.z += 1
        bpy.context.view_layer.update()
        for name, value in (("live_conform", False), ("live_conform", True), ("mirror", True), ("mirror_axis", "Y"),
                            ("surface_offset", 0.01), ("lock_reference", False), ("lock_reference", True),
                            ("reference", self.other), ("reference", self.ref), ("overlay_outside", False),
                            ("overlay_outside", True)):
            setattr(self.s, name, value)
            bpy.context.view_layer.update()
        conform._pass()
        operator._mark_dirty()
        overlay._sync_retopology()
        return overlay._retopo_wanted(bpy.context)  # _sync_retopology keeps its errors to itself

    def test_nothing_goes_wrong_in_object_mode(self):
        with self.no_window():
            self.assertFalse(self.script())
            om3d_retopo_draw._on_load_post()
        self.assertEqual(self.printed.getvalue(), "")

    def test_live_conform_works_all_the_same_in_edit_mode(self):
        """A file that was saved in Edit Mode opens in Edit Mode."""
        snap = bpy.context.scene.tool_settings
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        om3d_retopo_draw._on_load_post()
        with self.no_window():
            self.assertTrue(self.script())
            self.assertEqual((snap.use_snap, snap.snap_elements), (True, {"FACE_NEAREST"}))
            self.vert().co.y = -1.3
            bmesh.update_edit_mesh(self.retopo.data)
            conform._pass()
            self.assertAlmostEqual(self.vert().co.y, -1.0, delta=0.02)
        self.assertEqual(self.printed.getvalue(), "")
