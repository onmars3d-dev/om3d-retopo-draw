# SPDX-License-Identifier: GPL-3.0-or-later
"""Which mesh a session draws into, and when it refuses to start."""
import unittest

import bmesh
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


class ReferenceSwitchedOffTest(StartCase):
    """Off in the Outliner: the monitor icon of the object or its collection, or the checkbox
    of the collection."""

    def setUp(self):
        super().setUp()
        self.coll = bpy.data.collections.new("High poly")
        bpy.context.scene.collection.children.link(self.coll)
        bpy.context.collection.objects.unlink(self.ref)
        self.coll.objects.link(self.ref)
        layer = bpy.context.view_layer.layer_collection.children["High poly"]
        self.switches = ((self.ref, "hide_viewport"), (self.coll, "hide_viewport"), (layer, "exclude"))

    def test_you_get_a_message_and_nothing_is_made(self):
        before = set(bpy.data.objects)
        for owner, switch in self.switches:
            setattr(owner, switch, True)
            self.assertEqual(self.session.start(), {"CANCELLED"}, switch)
            self.assertIn("'High' is switched off in the Outliner", self.session.reports[-1])
            self.assertEqual(set(bpy.data.objects), before)
            self.assertEqual(bpy.context.mode, "OBJECT")
            setattr(owner, switch, False)
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"})

    def test_also_when_you_were_sculpting_it(self):
        scenes.mode("SCULPT")
        self.ref.hide_viewport = True
        self.assertEqual(self.session.start(), {"CANCELLED"})
        self.assertIn("'High' is switched off in the Outliner", self.session.reports[-1])
        self.ref.hide_viewport = False

    def test_a_reference_that_was_deleted_gets_another_message(self):
        self.s.surface_offset = 0.01  # its modifier keeps the deleted object in use
        self.session.start()
        self.session.stop()
        scenes.mode("OBJECT")
        self.s.lock_reference = False
        scenes.activate(self.ref)
        bpy.ops.object.delete()
        self.assertEqual(self.session.start(), {"CANCELLED"})
        self.assertIn("'High' isn't in this scene any more", self.session.reports[-1])

    def test_edits_made_just_before_starting_count(self):
        scenes.activate(self.ref)
        scenes.mode("EDIT")
        bm = bmesh.from_edit_mesh(self.ref.data)
        for v in bm.verts:
            v.co *= 1.5
        bmesh.update_edit_mesh(self.ref.data)
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.session.click((0, 0))
        self.assertAlmostEqual(list(self.session.bm.verts)[0].co.length, 1.5, delta=0.03)

    def test_a_reference_hidden_with_h_still_works(self):
        self.ref.hide_set(True)
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.session.click((0, 0))
        self.assertAlmostEqual(list(self.session.bm.verts)[0].co.length, 1.0, delta=0.02)


class MeshSwitchedOffTest(StartCase):
    """The same with the monitor icon of the mesh that is active. Blender can't change its mode then."""

    def start_and_switch_on(self, obj):
        before = set(bpy.data.objects)
        self.assertEqual(self.session.start(), {"CANCELLED"})
        self.assertIn(f"'{obj.name}' is switched off in the Outliner", self.session.reports[-1])
        self.assertEqual(set(bpy.data.objects), before)
        self.assertFalse(self.session.ctx.window_manager.om3d_topo_running)
        obj.hide_viewport = False
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)

    def test_a_retopo_mesh(self):
        for mode in ("OBJECT", "SCULPT"):
            retopo = scenes.mesh("Retopo " + mode, [(0, -1, 0)])
            scenes.mode(mode)
            retopo.hide_viewport = True
            self.start_and_switch_on(retopo)
            self.assertEqual(self.session.obj, retopo)
            self.session.stop()
            scenes.mode("OBJECT")

    def test_another_prop_only_matters_while_you_are_sculpting_it(self):
        prop = scenes.sphere("Prop", (5, 0, 0), sub=2)
        prop.hide_viewport = True
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.assertEqual(self.session.obj.name, "High_retopo")
        self.session.stop()
        scenes.mode("OBJECT")
        prop.hide_viewport = False
        scenes.activate(prop)
        scenes.mode("SCULPT")
        prop.hide_viewport = True
        self.start_and_switch_on(prop)
        self.assertNotEqual(self.session.obj, prop)
