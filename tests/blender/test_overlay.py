# SPDX-License-Identifier: GPL-3.0-or-later
"""The tint on retopo meshes, outside Retopo Draw and while it runs.

There is no GPU in background mode, so the draw callback runs in a stand-in viewport (the front
view from scenes.py) and the tests look at what it would have drawn.
"""
import os
import tempfile
import time
import types
import unittest
from unittest import mock

import bmesh
import bpy
import numpy as np

import scenes
from om3d_retopo_draw import conform, draw, overlay


class OverlayCase(unittest.TestCase):
    """A quad drawn on a reference that is turned and not at the world origin."""

    def setUp(self):
        self.s = scenes.reset()
        overlay.reset_state()
        self.view = scenes.front_view()
        self.show_overlays = True
        self.ref = scenes.mesh("High", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)])
        self.ref.location = (0.5, 0, 0)
        self.ref.rotation_euler = (1.5707963267948966, 0, 0.4)
        self.s.reference = self.ref
        bpy.context.view_layer.update()
        corners = ((0.2, 0.1, 0), (0.5, 0.1, 0), (0.5, 0.4, 0), (0.2, 0.4, 0))
        self.retopo = scenes.mesh("Retopo", [self.ref.matrix_world @ scenes.Vector(c) for c in corners], [(0, 1, 2, 3)])
        conform.tag(self.retopo, self.ref)
        self.other = scenes.sphere("Other", (4, 0, 0), sub=2)
        bpy.context.view_layer.update()

    def tearDown(self):
        scenes.mode("OBJECT")

    def draw(self, keep=True):
        """Redraw the viewport. Returns the points of the faces, the edges, and the dots and verts."""
        drawn = types.SimpleNamespace(tris=[], lines=[], points=[], kinds=set())

        def into(points):
            return lambda pts, *_look: (drawn.kinds.add(type(pts)), keep and points.extend(pts))
        space = types.SimpleNamespace(overlay=types.SimpleNamespace(
            retopology_offset=0.0, show_overlays=self.show_overlays))
        ctx = scenes.Context(region_data=self.view, space_data=space, **self.viewport())
        here = types.SimpleNamespace(context=ctx, types=bpy.types, data=bpy.data)
        with mock.patch.multiple(overlay, bpy=here, gpu=mock.MagicMock()), mock.patch.multiple(
                draw, bpy=here, gpu=mock.MagicMock(),
                _tris=into(drawn.tris), _lines=into(drawn.lines), _points=into(drawn.points)):
            self.redraw()
        self.assertIsNone(overlay._state["err"])
        self.assertIsNone(draw.LAST_ERROR[0])
        return drawn

    def viewport(self):
        return {"region": types.SimpleNamespace(as_pointer=lambda: 1, width=scenes.W, height=scenes.H)}

    def redraw(self):
        overlay._draw()

    @staticmethod
    def on_screen(points):
        """Lifting the tint towards the viewer doesn't change these."""
        return {(round(float(p[0]), 4) + 0.0, round(float(p[2]), 4) + 0.0) for p in points}

    def with_settings(self, obj, **settings):
        scenes.activate(obj)
        for name, value in settings.items():
            setattr(self.s, name, value)

    def assert_tint_covers_the_mesh(self):
        """The tint has the same corners as the mesh Blender shows, modifiers included."""
        dg = bpy.context.evaluated_depsgraph_get()
        me = self.retopo.evaluated_get(dg).to_mesh()
        shown = self.on_screen(self.retopo.matrix_world @ v.co for v in me.vertices)
        drawn = self.draw()
        self.assertEqual(self.on_screen(drawn.tris), shown)
        self.assertEqual(self.on_screen(drawn.lines), shown)


class ShowOverlaysTest(OverlayCase):
    def test_the_tint_hides_with_the_other_overlays_of_the_viewport(self):
        self.assert_tint_covers_the_mesh()
        self.show_overlays = False
        drawn = self.draw()
        self.assertEqual((drawn.tris, drawn.lines, drawn.points), ([], [], []))


class MirroredHalfTest(OverlayCase):
    def test_it_is_still_drawn_after_clearing_the_reference(self):
        self.with_settings(self.retopo, mirror=True)
        self.s.reference = None
        self.assert_tint_covers_the_mesh()

    def test_it_follows_the_mesh_when_the_panel_is_set_up_for_another_one(self):
        self.with_settings(self.retopo, mirror=True)
        self.with_settings(self.other, reference=self.other, mirror_axis="Y")
        self.assert_tint_covers_the_mesh()
        self.with_settings(self.other, mirror=False)
        self.assert_tint_covers_the_mesh()

    def test_two_axes_switched_on_in_the_modifier(self):
        self.with_settings(self.retopo, mirror=True)
        self.retopo.modifiers["OM3D Mirror"].use_axis = (True, True, False)
        self.assert_tint_covers_the_mesh()


class OffsetTest(OverlayCase):
    def test_the_tint_sits_at_the_mesh_s_own_offset(self):
        self.with_settings(self.retopo, surface_offset=0.05)
        self.assert_tint_covers_the_mesh()
        self.with_settings(self.other, surface_offset=0.2)
        self.assert_tint_covers_the_mesh()


class RebuildTest(OverlayCase):
    """Going through the mesh is slow, so that only happens when it changed."""

    def builds(self, change):
        """How often the mesh is gone through in two redraws after `change`."""
        bpy.context.view_layer.update()
        self.draw()
        with mock.patch.object(overlay, "_build", side_effect=overlay._build) as build:
            change()
            bpy.context.view_layer.update()
            self.draw()
            self.draw()
        return build.call_count

    def test_not_when_something_else_changes(self):
        self.with_settings(self.retopo, mirror=True)
        self.other.keyframe_insert("location", frame=1)
        self.other.location.x = 5
        self.other.keyframe_insert("location", frame=10)
        self.assertEqual(self.builds(lambda: bpy.context.scene.frame_set(5)), 0)
        self.assertEqual(self.builds(lambda: setattr(self.other.location, "z", 1)), 0)
        self.assertEqual(self.builds(lambda: scenes.activate(self.other)), 0)
        scenes.mode("EDIT")
        self.assertEqual(self.builds(lambda: bpy.ops.transform.translate(value=(0, 0, 1))), 0)

    def test_not_when_the_retopo_mesh_or_its_reference_is_only_moved(self):
        self.with_settings(self.retopo, mirror=True)
        self.assertEqual(self.builds(lambda: setattr(self.retopo.location, "z", 0.1)), 0)
        self.assert_tint_covers_the_mesh()
        self.assertEqual(self.builds(lambda: setattr(self.ref.location, "x", 0.6)), 0)
        self.assert_tint_covers_the_mesh()

    def test_once_when_the_mesh_changed(self):
        def change():
            self.retopo.data.vertices[0].co.x -= 0.1
            self.retopo.data.update()
        self.assertEqual(self.builds(change), 1)
        self.assert_tint_covers_the_mesh()


class FollowTest(OverlayCase):
    """Whatever happens to the mesh, the tint is where the mesh is."""

    def test_it_follows_the_object(self):
        self.with_settings(self.retopo, mirror=True)
        self.draw()
        self.retopo.rotation_euler.y = 0.3
        self.retopo.scale = (1.5, 1, 1.2)
        self.assert_tint_covers_the_mesh()
        self.retopo.parent = self.other
        self.assert_tint_covers_the_mesh()
        self.other.location.z = 0.5
        self.assert_tint_covers_the_mesh()
        self.retopo.name = "Body_low"
        self.assert_tint_covers_the_mesh()

    def test_it_follows_the_modifiers(self):
        self.with_settings(self.retopo, mirror=True, surface_offset=0.03)
        mirror, offset = self.retopo.modifiers["OM3D Mirror"], self.retopo.modifiers["OM3D Offset"]
        for owner, name, value in ((offset, "offset", 0.1), (offset, "show_viewport", False),
                                   (mirror, "use_axis", (False, True, False)), (mirror, "show_viewport", False)):
            self.draw()
            setattr(owner, name, value)
            self.assert_tint_covers_the_mesh()

    def test_it_follows_undo_and_redo(self):
        scenes.activate(self.retopo)
        bpy.ops.ed.undo_push(message="before")
        self.retopo.data.vertices[0].co.x -= 0.1
        self.retopo.data.update()
        bpy.ops.ed.undo_push(message="after")
        self.assert_tint_covers_the_mesh()
        for step in (bpy.ops.ed.undo, bpy.ops.ed.redo):
            step()
            self.retopo = bpy.data.objects["Retopo"]
            self.assert_tint_covers_the_mesh()

    def test_it_follows_another_mesh_put_in_the_object(self):
        self.draw()
        me = self.retopo.data.copy()
        me.vertices[0].co.x -= 0.1
        self.retopo.data = me
        self.assert_tint_covers_the_mesh()

    def test_edit_mode_leaves_out_what_is_selected_or_hidden(self):
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        bpy.ops.mesh.select_all(action="DESELECT")
        self.assert_tint_covers_the_mesh()
        bm = bmesh.from_edit_mesh(self.retopo.data)
        bm.verts.ensure_lookup_table()
        bm.verts[0].co.x -= 0.1
        bmesh.update_edit_mesh(self.retopo.data)
        bpy.context.view_layer.update()
        drawn = self.draw()
        corners = self.on_screen(v.co for v in bm.verts)
        for points in (drawn.tris, drawn.lines, drawn.points):
            self.assertEqual(self.on_screen(points), corners)
        bpy.ops.mesh.select_all(action="SELECT")
        self.assertEqual(self.draw().tris, [])
        bpy.ops.mesh.hide()
        drawn = self.draw()
        self.assertEqual((drawn.tris, drawn.lines, drawn.points), ([], [], []))

    def test_it_leaves_nothing_behind_in_the_context(self):
        """Blender 4.2 keeps the scene in bpy.context once its tool_settings were read. After opening
        another file that is freed memory, and the next evaluated_get() could crash Blender."""
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        bpy.ops.mesh.select_all(action="DESELECT")
        self.assertTrue(self.draw().points)
        self.assertIsNone(bpy.context.id_data)


class BackfaceCullingTest(OverlayCase):
    def in_view(self, points):
        """Where the points are in the viewport. Being lifted towards the viewer doesn't show."""
        p = np.array([self.view.view_matrix @ scenes.Vector(co) for co in points])
        return p[:, :2] / p[:, 2:] if self.view.is_perspective else p[:, :2]

    def test_faces_and_edges_that_point_away_are_left_out(self):
        bpy.data.objects.remove(self.retopo)
        self.retopo = scenes.uv_sphere("Retopo", 10)
        self.retopo.scale = (1, 1, -1.2)  # turned inside out by its scale, still seen from outside
        conform.tag(self.retopo, self.ref)
        bpy.context.view_layer.update()
        me, mw = self.retopo.data, self.retopo.matrix_world
        normals = mw.to_3x3().inverted().transposed()
        from_the_front = self.view.view_matrix
        for self.view.is_perspective in (False, True):
            self.s.cull_backfaces = False
            self.assertEqual(len(self.draw().lines), 2 * len(me.edges))
            self.s.cull_backfaces = True
            for turned in (0.0, 0.8):
                self.view.view_matrix = from_the_front @ scenes.Matrix.Rotation(turned, 4, "Z")
                self.view.view_rotation = self.view.view_matrix.to_quaternion().inverted()
                eye = self.view.view_matrix.inverted().translation
                to_eye = self.view.view_rotation @ scenes.Vector((0, 0, 1))
                front = [f for f in me.polygons if (normals @ f.normal).dot(
                    eye - mw @ f.center if self.view.is_perspective else to_eye) > 0]
                self.assertIn(len(front), range(20, 101))  # of 200
                drawn = self.draw()
                self.assertEqual(len(drawn.tris), 3 * sum(len(f.vertices) - 2 for f in front))
                self.assertEqual(len(drawn.lines), 2 * len({key for f in front for key in f.edge_keys}))
                shown = self.in_view(drawn.tris)
                corners = self.in_view(mw @ me.vertices[i].co for f in front for i in f.vertices)
                apart = np.abs(shown[:, None] - corners[None]).max(axis=2)
                self.assertLess(max(apart.min(axis=0).max(), apart.min(axis=1).max()), 1e-4)


class DenseMeshTest(OverlayCase):
    def test_turning_the_view_costs_far_less_than_going_through_the_mesh(self):
        bpy.data.objects.remove(self.retopo)
        self.retopo = scenes.uv_sphere("Retopo", 106)  # 22,472 faces
        conform.tag(self.retopo, self.ref)
        self.view.is_perspective = True
        self.assertEqual(self.draw(keep=False).kinds, {np.ndarray})  # what the GPU takes as it is

        def seconds(change):
            best = float("inf")
            for _ in range(3):
                change()
                start = time.perf_counter()
                self.draw(keep=False)
                best = min(best, time.perf_counter() - start)
            return best

        def turn():
            self.view.view_matrix = self.view.view_matrix @ scenes.Matrix.Rotation(0.02, 4, "Z")

        def edit():
            self.retopo.data.update()
            bpy.context.view_layer.update()
        self.assertLess(seconds(turn), seconds(edit) / 4)


class SessionCase(OverlayCase):
    """While Retopo Draw runs it draws the tint itself."""

    def start(self):
        scenes.activate(self.retopo)
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.session.region.as_pointer = lambda: 1
        self.view = self.session.rv3d

    def stop(self):
        self.session.stop()
        self.session = None
        scenes.mode("OBJECT")

    def tearDown(self):
        if self.session is not None:
            self.stop()

    def viewport(self):
        return {"region": self.session.region, "area": self.session.area} if self.session else super().viewport()

    def redraw(self):
        draw.draw_view(self.session) if self.session else super().redraw()


class SessionTest(SessionCase):
    def setUp(self):
        super().setUp()
        self.start()

    def assert_same_tint_outside_the_mode(self):
        inside = self.draw()
        self.stop()
        outside = self.draw()
        self.start()
        self.assertTrue(outside.tris and outside.lines)
        for a, b in ((inside.tris, outside.tris), (inside.lines, outside.lines), (inside.points, outside.points)):
            self.assertEqual(len(a), len(b))
            self.assertEqual(self.on_screen(a), self.on_screen(b))

    def test_the_whole_mesh_is_tinted(self):
        self.assert_same_tint_outside_the_mode()
        bpy.ops.mesh.select_all(action="SELECT")  # Blender's own selection doesn't show here
        self.assert_same_tint_outside_the_mode()

    def test_with_mirror_and_offset(self):
        self.s.mirror = True
        self.assert_same_tint_outside_the_mode()
        self.s.surface_offset = 0.05
        self.assert_same_tint_outside_the_mode()

    def test_show_overlays_does_not_take_it_away_while_you_draw(self):
        """Outside the mode it does, see ShowOverlaysTest."""
        self.show_overlays = False
        self.assertNotEqual(self.draw().tris, [])

    def test_with_a_dot_and_a_hidden_face(self):
        self.session.click((-60, 20))
        self.session.move((-300, -300))  # a vert under the mouse gets a mark too
        self.assertEqual(len(self.draw().points), 1)
        self.assert_same_tint_outside_the_mode()
        for f in self.session.bm.faces:
            f.hide_set(True)
        self.session._commit()
        self.assertEqual(self.draw().tris, [])

    def test_a_dragged_vert_takes_its_faces_along_and_stays_the_same_vert(self):
        v = min(self.session.bm.verts, key=lambda v: v.co.x)
        p = self.session._screen(self.session._to_world(v))
        a = (p.x - scenes.W / 2, p.y - scenes.H / 2)
        self.session.move(a)
        self.session.send("LEFTMOUSE", "PRESS", a)
        for i in range(1, 4):
            self.session.move((a[0] - 10 * i, a[1]))
            drawn = self.draw()
            self.assertTrue(v.is_valid)
            corners = self.on_screen(self.session._to_world(u) for u in self.session.bm.verts)
            self.assertEqual(self.on_screen(drawn.tris), corners)
            self.assertLess(abs((self.session._screen(self.session._to_world(v)).x - scenes.W / 2) - a[0] + 10 * i), 0.1)
        self.session.send("LEFTMOUSE", "RELEASE", (a[0] - 30, a[1]))

    def test_backface_culling_switched_on_while_it_runs(self):
        for f in self.session.bm.faces:
            f.normal_flip()
        self.session._commit()
        bpy.context.view_layer.update()
        self.assertNotEqual(self.draw().tris, [])
        self.assertFalse(draw.DIRTY[0])
        self.s.cull_backfaces = True
        facing = [f for f in self.session.bm.faces
                  if (self.retopo.matrix_world.to_3x3() @ f.normal).dot(self.view.view_rotation @ scenes.Vector((0, 0, 1))) > 0]
        self.assertEqual(len(self.draw().tris), 6 * len(facing))


class DenseSessionTest(SessionCase):
    def setUp(self):
        super().setUp()
        bpy.data.objects.remove(self.retopo)
        self.ref = self.s.reference = scenes.sphere("Round", sub=5)
        self.retopo = scenes.uv_sphere("Retopo", 70)  # 9,800 faces
        conform.tag(self.retopo, self.ref)
        self.start()

    def test_a_redraw_during_a_drag_costs_no_more_than_outside_the_mode(self):
        def seconds(change):
            best = float("inf")
            for _ in range(3):
                change()
                start = time.perf_counter()
                self.draw(keep=False)
                best = min(best, time.perf_counter() - start)
            return best
        inside = seconds(lambda: self.session._commit(topology=False))
        self.stop()

        def edit():
            self.retopo.data.update()
            bpy.context.view_layer.update()
        self.assertLess(inside, seconds(edit) * 2)


class RetopologyOverlayTest(OverlayCase):
    """Four times a second a timer asks if Blender's own Retopology overlay has to be on."""

    def test_the_objects_are_only_looked_through_while_something_is_in_edit_mode(self):
        with mock.patch.object(overlay, "_targets", wraps=overlay._targets) as looked:
            scenes.activate(self.retopo)
            self.assertFalse(overlay._retopo_wanted(bpy.context))
            looked.assert_not_called()
            scenes.mode("EDIT")
            self.assertTrue(overlay._retopo_wanted(bpy.context))

    def test_a_retopo_mesh_edited_together_with_another_mesh_counts(self):
        scenes.activate(self.other)
        self.retopo.select_set(True)
        scenes.mode("EDIT")
        self.assertEqual((self.retopo.mode, bpy.context.object), ("EDIT", self.other))
        self.assertTrue(overlay._retopo_wanted(bpy.context))


class ArtistsOwnValueTest(OverlayCase):
    """What the artist has set for that overlay comes back when it doesn't have to be on any more, and
    a file saved in the meantime has it too."""

    OWN = {"Layout": False, "Modeling": False, "Sculpting": True}  # Layout is the workspace you see
    ON = dict.fromkeys(OWN, True)

    def setUp(self):
        super().setUp()
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, "a.blend")
        for name, own in self.OWN.items():
            self.viewport_in(name).overlay.show_retopology = own
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        for name in ("Modeling", "Sculpting"):
            overlay.claim_retopology(self.viewport_in(name))  # Retopo Draw was started there
        overlay._sync_retopology()
        self.assertEqual(self.shown(), self.ON)

    def tearDown(self):
        super().tearDown()
        self.folder.cleanup()

    @staticmethod
    def viewport_in(workspace):
        return next(a.spaces.active for a in bpy.data.screens[workspace].areas if a.type == "VIEW_3D")

    def shown(self):
        return {name: self.viewport_in(name).overlay.show_retopology for name in self.OWN}

    def test_in_a_file_that_is_saved_while_it_is_on(self):
        for copy in (True, False):  # True is how the recovery copies are written
            bpy.ops.wm.save_as_mainfile(filepath=self.path, copy=copy)
            self.assertEqual(self.shown(), self.ON)  # and you go on
            os.rename(self.path, self.path + str(copy))
        for copy in (True, False):
            bpy.ops.wm.open_mainfile(filepath=self.path + str(copy))
            self.assertEqual((bpy.context.mode, self.shown()), ("EDIT_MESH", self.OWN))

    def test_you_go_on_after_a_save_that_failed(self):
        with self.assertRaises(RuntimeError):
            bpy.ops.wm.save_as_mainfile(filepath=os.path.join(self.folder.name, "no such folder", "a.blend"))
        self.assertEqual(self.shown(), self.ON)
        scenes.mode("OBJECT")
        overlay._sync_retopology()
        self.assertEqual(self.shown(), self.OWN)

    def test_after_edit_mode_also_in_a_workspace_you_do_not_see(self):
        scenes.mode("OBJECT")
        overlay._sync_retopology()
        self.assertEqual(self.shown(), self.OWN)

    def test_when_the_add_on_is_turned_off(self):
        overlay.unregister()
        self.assertEqual(self.shown(), self.OWN)
        overlay.register()

    def test_when_another_file_is_opened_that_keeps_these_viewports(self):
        """Load UI off in the preferences or in the file browser."""
        bpy.data.libraries.write(self.path, {bpy.context.scene})
        bpy.ops.wm.open_mainfile(filepath=self.path, load_ui=False)
        self.assertEqual(self.shown(), self.OWN)

    @unittest.skipUnless(hasattr(bpy.app.handlers, "exit_pre"), "this version doesn't tell when it quits")
    def test_when_blender_quits(self):
        """After this it writes the file for File > Recover > Last Session."""
        for handler in list(bpy.app.handlers.exit_pre):
            handler(True, None)
        self.assertEqual(self.shown(), self.OWN)
