# SPDX-License-Identifier: GPL-3.0-or-later
"""Which reference a retopo mesh belongs to, in a scene with more than one."""
import contextlib
import io
import os
import tempfile
import unittest

import bmesh
import bpy
from mathutils import Vector

import scenes
from om3d_retopo_draw import conform, mods
from om3d_retopo_draw.constants import REF_KEY


class TwoReferencesCase(unittest.TestCase):
    """A body at the origin with a retopo mesh drawn on it, and boots 3 m to the right."""

    def setUp(self):
        self.s = scenes.reset()
        self.boots = scenes.sphere("Boots", (3, 0, 0), radius=0.5)
        self.body = scenes.sphere("Body")
        self.s.reference = self.body
        self.draw_on_active()
        self.retopo = bpy.context.object
        self.assertNotIn(self.retopo, (self.body, self.boots))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "body.blend")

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

    def delete(self, obj):
        """The way the Delete key does it."""
        self.s.lock_reference = False
        obj.hide_select = False
        scenes.activate(obj)
        bpy.ops.object.delete()

    def look_up_again(self):
        """After an undo, or after opening the file, every object is a new one in Python."""
        self.s = bpy.context.scene.om3d_topo
        self.retopo = bpy.data.objects["Body_retopo"]

    def save_and_open(self):
        bpy.ops.wm.save_as_mainfile(filepath=self.path)
        bpy.ops.wm.open_mainfile(filepath=self.path)
        self.look_up_again()


class TwoReferencesTest(TwoReferencesCase):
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


class DrawingOnTheOtherReferenceTest(TwoReferencesCase):
    """The body's retopo mesh is still the active one, the boots are picked, and Retopo Draw starts."""

    def setUp(self):
        super().setUp()
        self.s.mirror = True
        self.s.surface_offset = 0.01
        self.s.reference = self.boots

    def all_of(self, obj):
        """Everything about the mesh that must stay as it is."""
        verts = [tuple(v.co) for v in obj.data.vertices]
        stack = [(m.name, getattr(m, "mirror_object", None), getattr(m, "target", None)) for m in obj.modifiers]
        return verts, stack, dict(obj.items())

    def test_a_new_mesh_is_made_and_the_old_one_stays_as_it_is(self):
        before = self.all_of(self.retopo)
        for mode in ("OBJECT", "EDIT"):
            scenes.activate(self.retopo)
            scenes.mode(mode)
            session = scenes.Session()
            self.assertEqual(session.start(), {"RUNNING_MODAL"}, session.reports)
            new = session.obj
            self.assertEqual(new.name[:12], "Boots_retopo", mode)
            self.assertEqual(session.reports, ["Body_retopo stays on Body. New mesh for Boots"])
            session.stop()
            bpy.context.view_layer.update()
            conform._pass()
            self.assertEqual(self.retopo.mode, "OBJECT")
            self.assertEqual(self.all_of(self.retopo), before)
            self.assertEqual(conform.reference_of(new, self.s), self.boots)
            self.assertEqual(new.modifiers[mods.MIRROR].mirror_object, self.boots)
            scenes.mode("OBJECT")

    def test_going_back_to_the_body_goes_on_with_its_mesh(self):
        self.draw_on_active()
        self.s.reference = self.body
        scenes.activate(self.retopo)
        self.draw_on_active()
        self.assertEqual(bpy.context.object, self.retopo)


class MoveToReferenceTest(TwoReferencesCase):
    """The button under Reference, for when a mesh really has to go to another high poly."""

    def setUp(self):
        super().setUp()
        scenes.activate(self.retopo)
        self.s.mirror = True
        self.s.surface_offset = 0.01
        self.retopo.data.vertices[0].co = (0, -1, 0)  # on the centre line
        self.retopo.data.vertices[1].hide = True
        self.s.reference = self.boots
        self.before = self.state()

    def state(self):
        """What the mesh follows, what its Mirror and Offset go by, what the panel shows, and where
        the verts are."""
        self.look_up_again()
        follows = (self.retopo[REF_KEY], self.retopo.modifiers[mods.MIRROR].mirror_object.name,
                   self.retopo.modifiers[mods.OFFSET].target.name, self.s.reference.name)
        return follows, [tuple(round(c, 4) for c in v.co) for v in self.retopo.data.vertices]

    def from_boots(self):
        """How far each vert is from the middle of the boots."""
        return [round((v.co - Vector((3, 0, 0))).length, 2) for v in self.retopo.data.vertices]

    def test_everything_goes_along(self):
        self.assertEqual(bpy.ops.om3d.move_to_reference(), {"FINISHED"})
        self.assertEqual(self.state()[0], ("Boots", "Boots", "Boots", "Boots"))
        self.assertEqual(self.from_boots(), [0.5, 0.5, 0.5, 0.5])
        self.assertAlmostEqual(self.retopo.data.vertices[0].co.x, 3.0, places=5)  # on the new centre line

    def test_one_undo_takes_all_of_it_back(self):
        for mode in ("OBJECT", "EDIT"):
            self.look_up_again()
            self.s.reference = bpy.data.objects["Body"]
            bpy.ops.ed.undo_push(message="Body picked")
            scenes.mode(mode)
            self.s.reference = bpy.data.objects["Boots"]
            bpy.ops.ed.undo_push(message="Boots picked")
            bpy.ops.om3d.move_to_reference("EXEC_DEFAULT", True)
            moved = self.state()
            self.assertNotEqual(moved, self.before, mode)
            bpy.ops.ed.undo()
            self.assertEqual(self.state(), self.before, mode)
            bpy.ops.ed.redo()
            self.assertEqual(self.state(), moved, mode)
            bpy.ops.ed.undo()

    def test_live_conform_goes_on_with_the_new_one(self):
        bpy.ops.om3d.move_to_reference()
        _before, after = self.nudge((0.02, 0, 0.02))
        self.assertAlmostEqual((after - Vector((3, 0, 0))).length, 0.5, delta=0.01)
        scenes.mode("OBJECT")
        self.assertEqual(self.from_boots(), [0.5, 0.5, 0.5, 0.5])

    def test_a_reference_that_is_switched_off_changes_nothing(self):
        self.boots.hide_viewport = True
        scenes.mode("EDIT")
        self.assertEqual(bpy.ops.om3d.move_to_reference(), {"CANCELLED"})  # with a message
        self.assertEqual(self.retopo.mode, "EDIT")
        scenes.mode("OBJECT")
        self.assertEqual(self.state(), self.before)

    def test_only_for_a_retopo_mesh_that_follows_another_one(self):
        wm, possible = bpy.context.window_manager, bpy.ops.om3d.move_to_reference.poll
        self.assertTrue(possible())
        wm.om3d_topo_running = True
        self.assertFalse(possible())
        wm.om3d_topo_running = False
        for ref in (self.body, self.retopo, None):
            self.s.reference = ref
            self.assertFalse(possible())
        self.s.reference = self.boots
        for active in (self.boots, self.body, scenes.mesh("Guide", [(0, 0, 0)])):
            scenes.activate(active)
            self.assertFalse(possible())
        scenes.activate(self.retopo)
        self.assertTrue(possible())
        for gone in (self.boots, self.body):  # picked and deleted, or the mesh's own one
            bpy.context.scene.collection.objects.unlink(gone)
            self.assertFalse(possible())
            self.s.reference = self.boots
            bpy.context.scene.collection.objects.link(gone)
        self.assertTrue(possible())

    def test_not_for_a_mesh_linked_from_another_file(self):
        bpy.ops.wm.save_as_mainfile(filepath=self.path)
        s = scenes.reset()
        scenes.sphere("Body")
        s.reference = scenes.sphere("Boots", (3, 0, 0))
        with bpy.data.libraries.load(self.path, link=True) as (_there, here):
            here.objects = ["Body_retopo"]
        bpy.context.scene.collection.objects.link(here.objects[0])
        scenes.activate(here.objects[0])
        self.assertEqual(conform.reference_of(here.objects[0], s).name, "Body")
        self.assertFalse(bpy.ops.om3d.move_to_reference.poll())


class LeftAloneTest(TwoReferencesCase):
    """Live Conform leaves verts alone that were off the surface when editing began. When the mesh goes
    by another reference all of a sudden, that means the surface of the new one."""

    def change_while_editing(self, change):
        self.edit()
        before = [tuple(v.co) for v in bmesh.from_edit_mesh(self.retopo.data).verts]
        change()
        self.assertEqual(conform.reference_of(self.retopo, self.s), self.boots)
        conform._pass()                    # even when Blender didn't report the change
        bpy.context.view_layer.update()
        conform._pass()
        self.assertEqual([tuple(v.co) for v in bmesh.from_edit_mesh(self.retopo.data).verts], before)

    def test_another_one_picked_in_the_panel(self):
        del self.retopo[REF_KEY]  # drawn with an earlier version, so it goes by the panel
        self.change_while_editing(lambda: setattr(self.s, "reference", self.boots))

    def test_the_mesh_was_tied_to_another_one(self):
        self.s.reference = self.boots
        self.change_while_editing(lambda: conform.tag(self.retopo, self.boots))

    def test_its_own_reference_was_deleted(self):
        self.s.reference = self.boots
        self.change_while_editing(lambda: bpy.data.objects.remove(self.body))

    def test_the_first_vert_you_move_after_that_goes_to_the_new_one(self):
        self.edit()
        conform.tag(self.retopo, self.boots)
        self.s.reference = self.boots
        bpy.context.view_layer.update()
        _before, after = self.nudge((0.02, 0, 0.02))
        self.assertAlmostEqual((after - self.boots.location).length, 0.5, delta=0.01)


class ReferenceByNameTest(TwoReferencesCase):
    """The mesh keeps the name of its reference, not the object: Blender would take the high poly
    along wherever the low poly goes. The panel shows the boots, so what is found is the mesh's own."""

    def setUp(self):
        super().setUp()
        self.s.reference = self.boots

    def reference(self):
        return conform.reference_of(self.retopo, self.s)

    def test_a_mesh_appended_to_another_file_comes_alone(self):
        bpy.ops.wm.save_as_mainfile(filepath=self.path)
        scenes.reset()
        with bpy.data.libraries.load(self.path) as (_there, here):
            here.objects = ["Body_retopo"]
        self.assertEqual([o.name for o in bpy.data.objects], ["Body_retopo"])

    def test_a_deleted_reference_can_be_purged(self):
        self.delete(self.body)
        bpy.data.orphans_purge()
        self.assertNotIn("Body", bpy.data.objects)

    def test_a_renamed_reference_is_still_found(self):
        self.body.name = "Torso"
        self.assertEqual(self.reference(), self.body)
        self.boots.name = "Body"
        self.assertEqual(self.reference(), self.body)
        bpy.context.view_layer.update()
        self.assertEqual(self.reference(), self.body)

    def test_a_rename_is_saved_with_the_file(self):
        self.save_and_open()
        bpy.data.objects["Body"].name = "Torso"
        self.save_and_open()
        self.assertEqual(self.reference(), bpy.data.objects["Torso"])

    def test_a_rename_made_while_saving_is_saved_too(self):
        def tidy_names(*_):  # what a studio's own script may do
            self.body.name = "SM_Body_high"
        bpy.app.handlers.save_pre.insert(0, tidy_names)  # Blender drops it when it opens the file
        self.save_and_open()
        self.assertEqual(self.reference(), bpy.data.objects["SM_Body_high"])

    def test_a_copy_of_the_mesh_follows_a_rename_too(self):
        scenes.activate(self.retopo)
        bpy.ops.object.duplicate()
        copy = bpy.context.object
        bpy.context.view_layer.update()
        self.body.name = "Torso"
        self.assertEqual(conform.reference_of(copy, self.s), self.body)
        bpy.context.view_layer.update()
        self.assertEqual([o[REF_KEY] for o in (self.retopo, copy)], ["Torso", "Torso"])

    def test_undo_and_redo_of_a_rename(self):
        bpy.ops.ed.undo_push(message="before")
        self.body.name = "Torso"
        bpy.ops.ed.undo_push(message="Rename")
        bpy.context.view_layer.update()
        for step, name in ((bpy.ops.ed.undo, "Body"), (bpy.ops.ed.redo, "Torso")):
            step()
            self.look_up_again()
            self.assertEqual(self.reference(), bpy.data.objects[name])
            bpy.context.view_layer.update()
            self.assertEqual(self.reference(), bpy.data.objects[name])

    def test_a_mesh_never_counts_as_its_own_reference(self):
        self.delete(self.body)
        bpy.data.orphans_purge()
        self.retopo.name = "Body"
        self.assertNotEqual(self.reference(), self.retopo)

    def test_a_reference_that_was_joined_into_the_one_in_the_panel(self):
        self.s.lock_reference = False
        scenes.activate(self.boots)
        self.body.select_set(True)
        bpy.ops.object.join()
        self.assertEqual([o.name for o in bpy.context.scene.objects], ["Boots", "Body_retopo"])
        self.assertEqual(self.reference(), self.boots)

    def test_an_object_kept_by_a_build_from_before_this_is_no_problem(self):
        self.retopo[REF_KEY] = self.body
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            self.nudge((0.02, 0, 0.02))
            scenes.mode("OBJECT")
            self.body.name = "Torso"
            bpy.context.view_layer.update()
            self.save_and_open()
            self.assertEqual(self.reference(), self.s.reference)
        self.assertEqual(printed.getvalue(), "")


class ReferenceReplacedTest(TwoReferencesCase):
    """The body's high poly was deleted, and a new version of it (bigger here) was imported and picked."""

    def setUp(self):
        super().setUp()
        self.s.mirror = True
        self.s.surface_offset = 0.01
        self.delete(self.body)
        self.new = scenes.sphere("Body, version 2", radius=1.2)

    def select_all(self):
        for v in self.edit().verts:
            v.select = True

    def radii(self):
        return [round(v.co.length, 1) for v in bmesh.from_edit_mesh(self.retopo.data).verts]

    def check_tied_to(self, ref):
        """The panel shows another one now, so what is found is the mesh's own."""
        self.s.reference = self.boots
        self.assertEqual(conform.reference_of(self.retopo, self.s), ref)
        self.assertEqual(self.retopo.modifiers[mods.MIRROR].mirror_object, ref)
        self.assertEqual(self.retopo.modifiers[mods.OFFSET].target, ref)

    def test_live_conform_goes_by_the_panel(self):
        self.s.reference = self.new
        _before, after = self.nudge((0.02, 0, 0.02))
        self.assertAlmostEqual(after.length, 1.2, delta=0.02)
        self.assertEqual(self.radii()[1:], [1.0, 1.0, 1.0])  # not touched, so left where they are

    def test_conform_selected_moves_the_mesh_to_the_new_one_for_good(self):
        self.s.reference = self.new
        self.select_all()
        self.assertEqual(bpy.ops.om3d.conform_selected(), {"FINISHED"})
        self.assertEqual(self.radii(), [1.2, 1.2, 1.2, 1.2])
        self.check_tied_to(self.new)

    def test_bridge_selected_does_the_same(self):
        self.s.reference = self.new
        bm = self.edit()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.1)
        for v in bm.verts:
            v.select = True
        bmesh.update_edit_mesh(self.retopo.data)
        bpy.ops.om3d.bridge_conform()
        self.check_tied_to(self.new)

    def test_conform_selected_with_nothing_selected_changes_nothing(self):
        self.s.reference = self.new
        before = dict(self.retopo.items()), self.retopo.modifiers[mods.MIRROR].mirror_object
        for v in self.edit().verts:
            v.select = False
        self.assertEqual(bpy.ops.om3d.conform_selected(), {"CANCELLED"})
        self.assertEqual((dict(self.retopo.items()), self.retopo.modifiers[mods.MIRROR].mirror_object), before)

    def test_retopo_draw_goes_on_with_the_mesh(self):
        self.s.reference = self.new
        scenes.activate(self.retopo)
        self.draw_on_active()
        self.assertEqual(bpy.context.object, self.retopo)
        self.check_tied_to(self.new)

    def test_picking_the_new_one_changes_nothing_on_the_mesh_yet(self):
        scenes.activate(self.retopo)
        self.s.reference = self.boots
        self.assertNotEqual(self.retopo.modifiers[mods.MIRROR].mirror_object, self.boots)
        self.assertNotEqual(self.retopo.modifiers[mods.OFFSET].target, self.boots)

    def test_a_panel_that_still_shows_the_deleted_one(self):
        self.assertEqual(self.s.reference, bpy.data.objects["Body"])
        before, after = self.nudge((0.02, 0, 0.02))
        self.assertLess((after - before - Vector((0.02, 0, 0.02))).length, 1e-6)
        self.select_all()
        self.assertEqual(bpy.ops.om3d.conform_selected(), {"CANCELLED"})  # with a message
        self.assertLess(((after - self.edit().verts[0].co)).length, 1e-6)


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
