# SPDX-License-Identifier: GPL-3.0-or-later
"""Which reference a retopo mesh belongs to, in a scene with more than one."""
import unittest

import bmesh
import bpy
from mathutils import Vector

import scenes
from om3d_retopo_draw import conform, mods


class TwoReferencesTest(unittest.TestCase):
    """A body at the origin with a retopo mesh drawn on it, and boots 3 m to the right."""

    def setUp(self):
        self.s = scenes.reset()
        self.boots = scenes.sphere("Boots", (3, 0, 0), radius=0.5)
        self.body = scenes.sphere("Body")
        self.s.reference = self.body
        self.draw_on_active()
        self.retopo = bpy.context.object
        self.assertNotIn(self.retopo, (self.body, self.boots))

    def tearDown(self):
        scenes.mode("OBJECT")

    def draw_on_active(self):
        session = scenes.Session()
        self.assertEqual(session.start(), {"RUNNING_MODAL"}, session.reports)
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            session.click(xy)
        session.stop()
        scenes.mode("OBJECT")

    def edit(self):
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        bpy.context.view_layer.update()
        bm = bmesh.from_edit_mesh(self.retopo.data)
        bm.verts.ensure_lookup_table()
        return bm

    def nudge(self, offset):
        """Move the first vert the way another tool would, let Live Conform run, and return
        where the vert was and where it is now."""
        bm = self.edit()
        before = bm.verts[0].co.copy()
        bm.verts[0].co += Vector(offset)
        bmesh.update_edit_mesh(self.retopo.data)
        bpy.context.view_layer.update()
        conform._pass()
        return before, bmesh.from_edit_mesh(self.retopo.data).verts[0].co.copy()

    def test_live_conform_keeps_the_mesh_on_the_reference_it_was_drawn_on(self):
        self.s.reference = self.boots
        before, after = self.nudge((0.02, 0, 0.02))
        self.assertLess((after - before).length, 0.05)
        self.assertAlmostEqual(after.length, 1.0, delta=0.02)

    def test_mirror_and_offset_use_the_reference_the_mesh_was_drawn_on(self):
        self.s.reference = self.boots
        scenes.activate(self.retopo)
        self.s.mirror = True
        self.s.surface_offset = 0.01
        self.assertEqual(self.retopo.modifiers[mods.MIRROR].mirror_object, self.body)
        self.assertEqual(self.retopo.modifiers[mods.OFFSET].target, self.body)

    def test_drawing_with_another_reference_moves_the_mesh_to_that_one(self):
        self.s.mirror = True
        self.s.surface_offset = 0.01
        self.s.reference = self.boots
        scenes.activate(self.retopo)
        self.draw_on_active()
        self.assertEqual(bpy.context.object, self.retopo)
        self.assertEqual(conform.reference_of(self.retopo, self.s), self.boots)
        self.assertEqual(self.retopo.modifiers[mods.MIRROR].mirror_object, self.boots)
        self.assertEqual(self.retopo.modifiers[mods.OFFSET].target, self.boots)

    def test_picking_another_reference_changes_nothing_on_the_mesh(self):
        scenes.activate(self.body)
        self.s.mirror = True  # meant for the next mesh, this one is finished
        scenes.activate(self.retopo)
        self.s.reference = self.boots
        self.assertEqual(len(self.retopo.modifiers), 0)

    def test_conform_selected_uses_the_mesh_s_own_reference(self):
        self.s.reference = self.boots
        bm = self.edit()
        for v in bm.verts:
            v.co *= 1.5
            v.select = True
        bpy.ops.om3d.conform_selected()
        radii = [v.co.length for v in bmesh.from_edit_mesh(self.retopo.data).verts]
        self.assertTrue(all(abs(r - 1.0) < 0.02 for r in radii), radii)

    def test_conform_selected_ties_a_mesh_from_elsewhere_to_the_reference_in_the_panel(self):
        other = scenes.mesh("Other", [(0, 0, 2)])
        scenes.mode("EDIT")
        bmesh.from_edit_mesh(other.data).verts.ensure_lookup_table()
        bmesh.from_edit_mesh(other.data).verts[0].select = True
        bpy.ops.om3d.conform_selected()
        self.s.reference = self.boots
        self.assertEqual(conform.reference_of(other, self.s), self.body)

    def test_a_reshaped_reference_is_followed_when_the_panel_shows_another_one(self):
        self.s.reference = self.boots
        self.nudge((0.02, 0, 0.02))
        for v in self.body.data.vertices:
            v.co *= 1.2
        self.body.data.update()
        bpy.context.view_layer.update()
        _before, after = self.nudge((0.02, 0, 0.02))
        self.assertAlmostEqual(after.length, 1.2, delta=0.03)

    def test_a_retopo_mesh_picked_as_the_reference_is_left_alone(self):
        self.s.reference = self.retopo
        scenes.activate(self.retopo)
        self.s.mirror = True
        self.assertEqual(len(self.retopo.modifiers), 0)
        before, after = self.nudge((0.02, 0, 0.02))
        self.assertLess((after - before - Vector((0.02, 0, 0.02))).length, 1e-6)

    def test_a_mesh_whose_reference_was_deleted_is_left_alone(self):
        self.s.reference = self.boots
        bpy.data.objects.remove(self.body)
        before, after = self.nudge((0.02, 0, 0.02))
        self.assertLess((after - before - Vector((0.02, 0, 0.02))).length, 1e-6)


class NoReferenceOfItsOwnTest(unittest.TestCase):
    """A retopo mesh from an earlier version, which goes by the Reference in the panel."""

    def setUp(self):
        self.s = scenes.reset()
        self.a, self.b = scenes.sphere("A"), scenes.sphere("B", (4, 0, 0))
        self.retopo = scenes.mesh("Retopo", [(0, -1, 0), (0.1, -1, 0), (0.1, -1, 0.1), (0, -1, 0.1)], [(0, 1, 2, 3)])
        conform.tag(self.retopo)
        self.s.reference = self.a
        self.s.mirror = True
        self.s.surface_offset = 0.01

    def targets(self):
        return self.retopo.modifiers[mods.MIRROR].mirror_object, self.retopo.modifiers[mods.OFFSET].target

    def test_mirror_and_offset_follow_the_panel_to_another_reference(self):
        self.assertEqual(self.targets(), (self.a, self.a))
        self.s.reference = self.b
        self.assertEqual(self.targets(), (self.b, self.b))

    def test_mirror_and_offset_stay_when_the_reference_is_cleared(self):
        self.s.reference = None
        self.assertEqual(self.targets(), (self.a, self.a))
