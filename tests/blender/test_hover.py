# SPDX-License-Identifier: GPL-3.0-or-later
"""What a mouse move costs on a dense retopo mesh, and that it still picks the same things.

Costs are counted, not timed: the slow parts were one ray per vertex, one read of an operator
attribute per vertex, and projecting the whole mesh again for every move."""
import unittest

import bmesh
import bpy

import scenes
from om3d_retopo_draw import conform, core

SPOTS = [(-170, -90), (-60, 35), (3, 4), (40, -120), (77, 61), (150, 90), (190, -20)]
KEYS = {"plain": {}, "shift": {"shift": True}, "ctrl": {"ctrl": True}, "alt": {"alt": True},
        "ctrl+shift": {"ctrl": True, "shift": True}}


class CountingSession(scenes.Session):
    mouse_reads = rays = 0

    @property
    def mouse(self):
        self.mouse_reads += 1
        return self._mouse

    @mouse.setter
    def mouse(self, value):
        self._mouse = value

    def _visible(self, *where):
        self.rays += 1
        return super()._visible(*where)


class HoverCase(unittest.TestCase):
    """A sphere retopo'd all the way round, with holes in it."""

    def setUp(self):
        self.s = scenes.reset()
        self.s.reference = scenes.sphere("High", sub=5)
        self.retopo = scenes.uv_sphere("Retopo", 50)  # 5,000 faces
        conform.tag(self.retopo)
        self.cut_holes()
        self.session = CountingSession()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.assertEqual(self.session.obj, self.retopo)

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def cut_holes(self):
        """A hole of 4 x 4 faces in the middle of the front, the same on the far side, and
        single missing faces here and there. Notes where the ones on the front are."""
        bm = bmesh.new()
        bm.from_mesh(self.retopo.data)
        gone, self.missing = [], []
        for i, f in enumerate(bm.faces):
            c = f.calc_center_median()
            if abs(c.x) < 0.12 and abs(c.z) < 0.12:
                gone.append(f)
            elif i % 37 == 0 and max(abs(c.x), abs(c.z)) > 0.25:
                gone.append(f)
                if c.y < -0.6:
                    self.missing.append((c.x * scenes.PX, c.z * scenes.PX))
        bmesh.ops.delete(bm, geom=gone, context="FACES")
        bm.to_mesh(self.retopo.data)
        bm.free()


class HoverCostTest(HoverCase):
    def test_a_mouse_move_tests_only_a_few_verts_for_visibility(self):
        for name, keys in KEYS.items():
            for xy in SPOTS:
                self.session.move((xy[0] + 1, xy[1]), **keys)
                self.session.rays = 0
                self.session.move(xy, **keys)
                self.assertLess(self.session.rays, 60, (name, xy))

    def test_pointing_at_a_border_for_grid_fill_or_bridge_is_as_cheap(self):
        for xy in SPOTS:
            self.session.move(xy)
            self.session.rays = 0
            self.session._pick_border()
            self.assertLess(self.session.rays, 60, xy)

    def test_a_mouse_move_reads_the_mouse_position_a_few_times_not_once_per_vert(self):
        for name, keys in KEYS.items():
            self.session.mouse_reads = 0
            self.session.move((40, -120), **keys)
            self.assertLess(self.session.mouse_reads, 60, name)

    def test_a_drag_tests_only_the_verts_it_could_snap_to(self):
        for xy, state in (((63, 13), "DRAG_VERT"), ((63, 20), "DRAG_MULTI")):
            self.session.move(xy)
            self.session.rays = 0
            self.session.send("LEFTMOUSE", "PRESS", xy)
            self.assertIn(self.session.state, {"DRAG_VERT", "DRAG_MULTI"}, state)
            for step in (6, 9, 12):
                self.session.move((xy[0] + step, xy[1]))
            self.assertLess(self.session.rays, 60, state)
            self.session.send("LEFTMOUSE", "RELEASE", (xy[0] + 12, xy[1]))


    def test_the_in_between_points_of_a_pen_only_count_during_a_drag(self):
        """A pen sends a lot of them. The newest point comes last, as an ordinary mouse move, and while
        nothing is dragged only that one is ever shown."""
        start = (63, 13)
        self.session.move(start)
        found = self.session.hover_vert
        self.assertIsNotNone(found)
        self.session.rays = 0
        for xy in SPOTS:
            self.assertEqual(self.session.send("INBETWEEN_MOUSEMOVE", "NOTHING", xy), {"PASS_THROUGH"})
        self.assertEqual((self.session.rays, self.session.hover_vert), (0, found))
        self.session.move(start)
        self.session.send("LEFTMOUSE", "PRESS", start)
        before = found.co.copy()
        self.session.send("INBETWEEN_MOUSEMOVE", "NOTHING", (start[0] + 9, start[1]))
        self.assertGreater((found.co - before).length, 0.03)
        self.session.send("LEFTMOUSE", "RELEASE", (start[0] + 9, start[1]))


class HoverProjectionTest(HoverCase):
    def test_moving_the_mouse_does_not_project_the_mesh_again(self):
        self.session.move((10, 10))
        before = self.session.proj
        self.session.move((40, 20))
        self.session.move((60, 20), shift=True)
        self.assertTrue(self.session.proj is before)

    def on_screen(self):
        self.session.move((150, 90))
        bm = self.session.bm
        want = {}
        for v in bm.verts:
            co = self.session._screen(self.session._to_world(v))
            if 0 <= co.x <= scenes.W and 0 <= co.y <= scenes.H and not v.hide:
                want[v] = co
        self.assertTrue(set(want) == set(self.session.proj))
        self.assertLess(max((want[v] - co).length for v, co in self.session.proj.items()), 0.01)

    def test_it_is_projected_again_after_the_view_or_the_object_changed(self):
        self.on_screen()
        self.session.rv3d.perspective_matrix[0][3] += 0.2
        self.on_screen()
        self.session.region.width = 900
        self.on_screen()
        self.retopo.location.x = 0.1
        bpy.context.view_layer.update()
        self.on_screen()

    def test_it_is_projected_again_after_the_mesh_changed(self):
        self.session.drag((150, 90), (170, 100))  # our own tools
        self.on_screen()
        bm = self.session.bm
        list(bm.verts)[0].hide = True             # another tool
        list(bm.verts)[1].co *= 1.1
        bmesh.update_edit_mesh(self.retopo.data)
        bpy.context.view_layer.update()
        self.on_screen()

    def test_it_is_projected_again_when_blender_has_not_reported_the_change_yet(self):
        bm = self.session.bm
        dot = bm.verts.new((0.0, -1.0, 0.5))
        self.on_screen()
        bm.verts.new((0.2, -1.0, 0.5))            # as many verts as before
        bm.verts.remove(dot)
        self.on_screen()
        bmesh.ops.delete(bm, geom=list(bm.faces)[:50], context="FACES")
        self.on_screen()


class HoverPicksTest(HoverCase):
    """The same picks as testing every vert in reach, which is what the tool did before."""

    def spots(self):
        return SPOTS + self.missing[:4] + [(x * 23 - 180, x * 17 - 120) for x in range(15)]

    def visible_near(self, radius):
        near = {v: co for v, co in self.session.proj.items() if (co - self.session.mouse).length <= radius}
        return {v: co for v, co in near.items() if self.session._visible(self.session._to_world(v), co)}

    def distance(self, e, near):
        a, b = near.get(e.verts[0]), near.get(e.verts[1])
        return core.segment_param(self.session.mouse, a, b)[0] if a and b else float("inf")

    def test_edges_for_insert_loop_and_extend(self):
        found = {"ctrl": 0, "alt": 0}
        for xy in self.spots():
            for name in found:
                self.session.move(xy, **KEYS[name])
                near = self.visible_near(self.s.fill_radius)
                reach = self.s.pick_radius * (2 if name == "ctrl" else 1)
                hits = core.edges_near(near, self.session.mouse, reach, open_only=name == "alt")
                want = hits[0][2] if hits else None
                if name == "ctrl":
                    ring = self.session.hover_ring  # the picked edge and the ones it cuts with it
                    got = min(ring[0], key=lambda e: self.distance(e, near)) if ring else None
                else:
                    got = self.session.ext_edge
                self.assertEqual(got is None, want is None, (name, xy))
                if want is not None:
                    self.assertAlmostEqual(self.distance(got, near), self.distance(want, near), places=4)
                    found[name] += 1
        self.assertTrue(all(found.values()), found)

    def test_holes_and_quads_for_shift_fill(self):
        kinds = set()
        for xy in self.spots():
            self.session.move(xy, shift=True)
            got = (self.session.fill_quad, self.session.fill_hole)
            near = self.visible_near(self.s.fill_radius)
            hole = self.session._hole_under_mouse(near)
            accept = None if hole is None else (lambda vs, reuse: reuse >= 3 or any(not v.link_edges for v in vs))
            quad = core.find_fill_quad(self.session.bm, near, self.session.mouse, self.s.fill_radius, accept=accept)
            if quad is None and hole is not None and len(hole) == 4:
                quad = hole
            want = (quad, hole if quad is None else None)
            self.assertEqual([x and {v.index for v in x} for x in got], [x and {v.index for v in x} for x in want], xy)
            kinds.add("quad" if quad else "hole" if hole else "none")
        self.assertEqual(kinds, {"quad", "hole", "none"})


class FarSideHoleTest(HoverCase):
    def cut_holes(self):
        """4 x 4 faces missing in front and 2 x 2 on the far side. A gap in the reference shows
        a corner of the far hole."""
        for obj, gone in ((self.retopo, lambda c: abs(c.x) < 0.12 and abs(c.z) < 0.12
                           and (c.y < 0 or max(abs(c.x), abs(c.z)) < 0.05)),
                          (self.s.reference, lambda c: c.y < 0 and abs(c.x - 0.063) + abs(c.z - 0.063) < 0.06)):
            bm = bmesh.new()
            bm.from_mesh(obj.data)
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if gone(f.calc_center_median())], context="FACES")
            bm.to_mesh(obj.data)
            bm.free()

    def test_a_smaller_hole_on_the_far_side_does_not_win_from_the_one_in_front(self):
        self.session.move((3, 4), shift=True)
        far = [v for v in self.session.bm.verts if v.co.y > 0 and v.is_boundary]
        seen = [v for v in far if self.session._visible(self.session._to_world(v), self.session.proj[v])]
        self.assertEqual(len(far), 8)
        self.assertIn(len(seen), (1, 2, 3))
        hole = self.session.fill_hole
        self.assertEqual(len(hole), 16)
        self.assertTrue(all(v.co.y < 0 for v in hole))


class HiddenTest(unittest.TestCase):
    """Two faces next to each other in a grid of 4 x 3, hidden with H, and with them the edge in between.
    Their verts are still there, those belong to the faces around them too."""

    FACES, EDGE = ((-40, 5), (40, 5)), (0, 5)

    def setUp(self):
        s = scenes.reset()
        s.reference = scenes.mesh("Wall", [(-3, 0, -3), (3, 0, -3), (3, 0, 3), (-3, 0, 3)], [(0, 1, 2, 3)])
        retopo = scenes.mesh("Retopo", [(0.4 * i - 0.8, 0, 0.4 * j - 0.6) for j in range(4) for i in range(5)],
                             [(a, a + 1, a + 6, a + 5) for j in range(3) for a in range(5 * j, 5 * j + 4)])
        conform.tag(retopo, s.reference)
        scenes.mode("EDIT")
        bpy.ops.mesh.select_mode(type="FACE")
        for f in bmesh.from_edit_mesh(retopo.data).faces:
            f.select_set(f.calc_center_median().length < 0.3)
        self.assertEqual(bpy.ops.mesh.hide(), {"FINISHED"})
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.assertEqual((sum(f.hide for f in self.session.bm.faces), sum(e.hide for e in self.session.bm.edges),
                          sum(v.hide for v in self.session.bm.verts)), (2, 1, 0))
        self.before = self.counts()

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def counts(self):
        bm = self.session.bm
        return len(bm.verts), len(bm.edges), len(bm.faces)

    def test_the_mouse_does_not_find_them(self):
        for xy in (*self.FACES, self.EDGE):
            for name, keys in KEYS.items():
                self.session.move(xy, **keys)
                self.assertEqual((self.session.hover_face, self.session.hover_edge, self.session.hover_ring,
                                  self.session.fill_quad, self.session.fill_hole), (None,) * 5, (name, xy))
        self.session.move((-120, 5))
        self.assertIsNotNone(self.session.hover_face)

    def test_they_are_not_deleted(self):
        for xy in (*self.FACES, self.EDGE):
            self.session.click(xy, ctrl=True, shift=True)
            self.assertEqual(self.counts(), self.before)

    def test_a_dragged_dot_does_not_join_the_hidden_edge(self):
        for end, joins in ((self.EDGE, False), ((-120, 38), True)):
            self.session.click((200, 0))
            self.assertEqual(self.counts()[0], self.before[0] + 1)
            self.session.drag((200, 0), end)
            loose = [v for v in self.session.bm.verts if not v.link_edges]
            self.assertEqual(len(loose), 0 if joins else 1)
            for v in loose:
                self.session.bm.verts.remove(v)
            self.session._commit()
        self.assertEqual(self.counts()[0], self.before[0] + 1)


class StripWeldTest(unittest.TestCase):
    def test_a_strip_that_ends_on_the_mesh_joins_it(self):
        s = scenes.reset()
        s.reference = scenes.sphere("High", sub=5)
        session = scenes.Session()
        session.start()
        for xy in ((0, -20), (60, -20), (60, 20), (0, 20)):
            session.click(xy)
        session.click((30, 0), shift=True)
        session.drag((-120, 0), (0, 0), steps=20, alt=True)
        bm = session.bm
        self.assertEqual(len(bm.faces), 4)
        self.assertEqual(len(bm.verts), 4 + 6)  # its last two verts are the quad's own
        session.stop()
        scenes.mode("OBJECT")
