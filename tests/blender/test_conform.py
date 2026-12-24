# SPDX-License-Identifier: GPL-3.0-or-later
"""Live Conform and its buttons while the reference is switched off or hidden."""
import contextlib
import io
import os
import tempfile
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


class OtherOperatorsTest(ConformCase):
    """Live Conform waits for a tool that's at work on the mesh. An add-on that shows your keys on screen
    keeps an operator running all the time too, but that one only listens."""

    def drag_first_vert(self):
        """G with one of Blender's tools, 0.3 m off the surface, and the check that comes after it.
        Returns where the vert is then."""
        for i, v in enumerate(self.verts()):
            v.select = i == 0
        bpy.ops.transform.translate("EXEC_DEFAULT", True, value=(0, -0.3, 0))
        bpy.context.view_layer.update()
        self.assertTrue(bpy.app.timers.is_registered(conform._pass))
        conform._pass()
        return self.verts()[0].co.y

    def test_an_operator_that_only_listens_does_not_switch_it_off(self):
        for start in ("in Object Mode", "in Edit Mode"):
            with self.subTest(start):
                self.tearDown()
                self.setUp()
                if start == "in Object Mode":
                    scenes.run_operator()
                self.enter_edit_mode()
                if start == "in Edit Mode":
                    scenes.run_operator()
                    self.drag_first_vert()
                self.assertAlmostEqual(self.drag_first_vert(), -1.0, delta=0.02)
                self.assertAlmostEqual(self.verts()[1].co.z, 1.5, places=5)

    def test_it_waits_for_a_tool_that_is_at_work(self):
        self.enter_edit_mode()
        scenes.run_operator()
        self.assertAlmostEqual(self.pull_first_vert(-1.3), -1.3, places=5)
        self.assertAlmostEqual(self.pull_first_vert(-1.4), -1.4, places=5)
        self.assertEqual(conform._pass(), 0.1)   # it looks again after that time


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

    def test_another_scene_keeps_its_own_snapping(self):
        one, two = bpy.context.scene, bpy.data.scenes.new("Two")
        one.tool_settings.snap_elements = {"VERTEX"}
        two.tool_settings.snap_elements = {"INCREMENT"}
        self.enter_edit_mode()
        self.assertTrue(one.tool_settings.use_snap)
        bpy.context.window.scene = two
        bpy.context.view_layer.update()
        conform.on_depsgraph(two, bpy.context.evaluated_depsgraph_get())
        self.assertEqual((two.tool_settings.use_snap, two.tool_settings.snap_elements), (False, {"INCREMENT"}))
        self.assertTrue(one.tool_settings.use_snap)          # its mesh is still in Edit Mode
        bpy.context.window.scene = one
        scenes.mode("OBJECT")
        bpy.context.view_layer.update()
        self.assertEqual((one.tool_settings.use_snap, one.tool_settings.snap_elements), (False, {"VERTEX"}))

    def test_ctrl_z_before_a_save_keeps_your_own_snapping(self):
        """From 5.3 on, Ctrl+Z in Edit Mode takes the scene back too, and with it the note of the
        artist's own settings. The saved file then only had the forced ones."""
        bpy.context.scene.tool_settings.snap_elements = {"VERTEX"}
        bpy.ops.ed.undo_push(message="Start")
        scenes.activate(self.retopo)
        bpy.ops.object.mode_set("EXEC_DEFAULT", True, mode="EDIT")
        bpy.context.view_layer.update()
        self.assertTrue(bpy.context.scene.tool_settings.use_snap)
        bpy.ops.mesh.select_all("EXEC_DEFAULT", True, action="INVERT")
        bpy.ops.ed.undo()
        bpy.context.view_layer.update()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "after_undo.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
            bpy.ops.wm.open_mainfile(filepath=path)
        bpy.context.view_layer.update()
        scenes.mode("OBJECT")
        bpy.context.view_layer.update()
        snap = bpy.context.scene.tool_settings
        self.assertEqual((snap.use_snap, snap.snap_elements), (False, {"VERTEX"}))

    def undo_steps(self, *modes):
        """Go through these modes the way Tab does, each with an undo step, and select in Edit Mode."""
        for name in modes:
            bpy.ops.object.mode_set("EXEC_DEFAULT", True, mode=name)
            bpy.context.view_layer.update()
            if name == "EDIT":
                bpy.ops.mesh.select_all("EXEC_DEFAULT", True, action="INVERT")
                bpy.context.view_layer.update()

    def test_it_snaps_again_after_ctrl_z_back_into_edit_mode(self):
        snap = bpy.context.scene.tool_settings
        snap.snap_elements = {"VERTEX"}
        scenes.activate(self.retopo)
        bpy.ops.ed.undo_push(message="Start")
        self.undo_steps("EDIT", "OBJECT")
        self.assertEqual((snap.use_snap, snap.snap_elements), (False, {"VERTEX"}))
        bpy.ops.ed.undo()
        bpy.context.view_layer.update()
        snap = bpy.context.scene.tool_settings
        self.assertEqual(self.retopo_now().mode, "EDIT")
        self.assertEqual((snap.use_snap, snap.snap_elements), (True, {"FACE_NEAREST"}))
        bpy.ops.ed.redo()
        bpy.context.view_layer.update()
        snap = bpy.context.scene.tool_settings
        self.assertEqual((snap.use_snap, snap.snap_elements), (False, {"VERTEX"}))

    def test_undo_and_redo_leave_a_newer_choice_alone(self):
        """Blender doesn't undo the snapping settings, so the ones picked last count."""
        scenes.activate(self.retopo)
        bpy.context.scene.tool_settings.snap_elements = {"VERTEX"}
        bpy.ops.ed.undo_push(message="Start")
        self.undo_steps("EDIT", "OBJECT")
        bpy.context.scene.tool_settings.snap_elements = {"EDGE"}
        for step in (bpy.ops.ed.undo, bpy.ops.ed.redo):
            step()
            bpy.context.view_layer.update()
        snap = bpy.context.scene.tool_settings
        self.assertEqual((snap.use_snap, snap.snap_elements), (False, {"EDGE"}))

    def retopo_now(self):
        return bpy.context.view_layer.objects.active

    def test_switching_the_add_on_off_gives_every_scene_its_snapping_back(self):
        one, two = bpy.context.scene, bpy.data.scenes.new("Two")
        self.enter_edit_mode()
        bpy.context.window.scene = two
        self.addCleanup(conform.register)
        conform.unregister()
        self.assertEqual((one.tool_settings.use_snap, two.tool_settings.use_snap), (False, False))
        bpy.context.window.scene = one
