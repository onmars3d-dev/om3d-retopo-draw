# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep Verts on Surface: what Blender's own tools leave off the reference while the mode is on goes back onto it."""
import bpy
from mathutils import Matrix

import scenes
from om3d_retopo_draw import conform
from test_session import SessionCase


class KeepOnSurfaceTest(SessionCase):
    def setUp(self):
        super().setUp()
        self.session.start()
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            self.session.click(xy)
        self.session.click((0, 0), shift=True)
        self.assertEqual(self.off(), [])

    def off(self):
        """The verts that aren't on the sphere."""
        return [v.index for v in self.session.bm.verts if abs(v.co.length - 1.0) > 0.01]

    def grab(self, index, y):
        """G, with one of Blender's tools."""
        for v in self.session.bm.verts:
            v.select = v.index == index
        bpy.ops.transform.translate("EXEC_DEFAULT", True, value=(0, y, 0))
        bpy.context.view_layer.update()

    def switch(self, on):
        """Click the option in the sidebar, and come back with the mouse."""
        bpy.ops.wm.context_set_value("EXEC_DEFAULT", True, data_path="scene.om3d_topo.snap_foreign", value=str(on))
        bpy.context.view_layer.update()
        self.session.move((0, 0))

    def undo(self):
        self.assertEqual(bpy.ops.ed.undo(), {"FINISHED"})
        bpy.context.view_layer.update()
        self.session.move((0, 0))

    def leave(self):
        """End the mode. In plain Edit Mode it's Live Conform that keeps verts on the surface."""
        self.session.stop()
        bpy.context.view_layer.update()
        conform._pass()

    def test_a_vert_that_was_moved_off_it_goes_back(self):
        self.grab(1, -0.5)
        self.assertEqual(self.off(), [1])
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_a_reference_with_its_scale_on_a_parent(self):
        """The way some imports come in."""
        self.session.stop()
        parent = bpy.data.objects.new("Import", None)
        bpy.context.scene.collection.objects.link(parent)
        for scale in (0.01, 100.0):
            with self.subTest(scale=scale):
                self.ref.data.transform(Matrix.Scale(parent.scale.x / scale, 4))
                self.ref.parent, parent.scale = parent, [scale] * 3
                bpy.context.view_layer.update()
                self.session.start()
                self.grab(1, -0.015)
                self.assertEqual(self.off(), [1])
                self.session.move((0, 0))
                self.assertEqual(self.off(), [])
                self.session.stop()

    def test_a_mirrored_reference(self):
        """Scaled by -1 on one axis, the way you turn a left hand into a right one."""
        self.session.stop()
        self.ref.scale.x = -1.0
        bpy.context.view_layer.update()
        self.session.start()
        self.grab(1, -0.5)
        self.assertEqual(self.off(), [1])
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_an_add_on_that_shows_your_keys_does_not_switch_it_off(self):
        self.session.ctx.window = bpy.context.window
        scenes.run_operator()
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_with_the_option_off_it_stays_where_it_is(self):
        self.switch(False)
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.assertEqual(self.off(), [1])

    def test_what_you_made_with_the_option_off_stays_when_you_switch_it_on(self):
        self.switch(False)
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.switch(True)
        self.session.click((0, 120))         # a dot, somewhere else
        self.session.move((0, 0))
        self.assertEqual(self.off(), [1])
        self.grab(2, -0.5)                   # and from now on it works
        self.session.move((0, 0))
        self.assertEqual(self.off(), [1])

    def test_ctrl_z_brings_back_what_you_made_with_the_option_off(self):
        self.switch(False)
        self.grab(1, -0.2)
        self.session.move((0, 0))
        first = self.session.bm.verts[:][1].co.copy()
        self.grab(1, -0.3)
        self.session.move((0, 0))
        self.switch(True)
        self.session.click((0, 120))
        self.undo()                          # the dot
        self.undo()                          # the option
        self.undo()                          # the second G
        self.switch(True)
        self.session.click((0, 120))
        self.session.move((0, 0))
        self.assertLess((self.session.bm.verts[:][1].co - first).length, 1e-5)

    def test_a_ctrl_z_with_the_option_off_makes_no_difference_later(self):
        self.switch(False)
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.undo()
        self.switch(True)
        self.grab(2, -0.5)
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_ctrl_z_does_not_bring_back_what_it_had_put_on_the_surface(self):
        """Blender's undo step was made before that, so the vert is off the surface in it."""
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.session.click((0, 120))
        self.undo()
        self.assertEqual((len(self.session.bm.verts), self.off()), (4, []))
        self.undo()                          # and before the G it was there anyway
        self.assertEqual((len(self.session.bm.verts), self.off()), (4, []))
        self.assertEqual(bpy.ops.ed.redo(), {"FINISHED"})
        bpy.context.view_layer.update()
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_another_value_in_adjust_last_operation(self):
        """Blender takes the tool back for that, and does it again with the new value."""
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.assertEqual(bpy.ops.ed.undo(), {"FINISHED"})
        self.grab(1, -0.6)
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_what_you_made_with_the_option_off_stays_after_you_leave_the_mode(self):
        self.switch(False)
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.leave()
        self.grab(2, -0.5)
        conform._pass()
        self.assertEqual(self.off(), [1])

    def test_ctrl_z_after_you_left_the_mode(self):
        self.grab(1, -0.5)
        self.session.move((0, 0))            # the mode puts it on the surface, after Blender's undo step
        self.session.click((0, 120))
        self.leave()
        self.assertEqual(bpy.ops.ed.undo(), {"FINISHED"})
        bpy.context.view_layer.update()
        conform._pass()
        self.assertEqual((len(self.session.bm.verts), self.off()), (4, []))

    def test_ctrl_z_back_to_before_the_mode_started(self):
        self.leave()
        self.grab(1, -0.5)
        conform._pass()                      # and here Live Conform does
        self.assertEqual(self.off(), [])
        self.session.start()
        self.undo()
        self.assertEqual((len(self.session.bm.verts), self.off()), (4, []))
