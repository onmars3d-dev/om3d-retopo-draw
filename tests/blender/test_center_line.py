# SPDX-License-Identifier: GPL-3.0-or-later
"""With Mirror on, what you draw stops at the center line. The mirrored half makes the rest, and anything
drawn over the line would lie on top of it."""
import math

import bpy
from mathutils import Vector

import scenes
from test_session import SessionCase

ON = 1e-4  # m: this close to the center line is on it


class CenterLineCase(SessionCase):
    def setUp(self):
        super().setUp()
        self.s.mirror = True
        self.session.start()

    def quad(self, left, right, bottom=-150, top=-110):
        """Something to build on: a quad between these places, in px."""
        for xy in ((left, bottom), (right, bottom), (right, top), (left, top)):
            self.session.click(xy)
        self.session.click(((left + right) / 2, (bottom + top) / 2), shift=True)

    def across(self):
        return [v.co.x for v in self.session.bm.verts]

    def assertOnOneSide(self, side):
        """Every vert is on that side or on the line, and all faces are quads with an area."""
        bm = self.session.bm
        self.assertGreater(len(bm.faces), 0)
        self.assertGreaterEqual(min(v.co.x * side for v in bm.verts), -ON)
        for f in bm.faces:
            self.assertEqual(len(f.verts), 4)
            self.assertGreater(f.calc_area(), 1e-4)
        self.assertFalse([v for v in bm.verts if not v.link_faces])

    def assertOnePiece(self):
        """The mirrored result: no face lies on another one, and it's closed along the center line."""
        self.session._commit()
        obj = self.session.obj
        me = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        try:
            places = [tuple(round(c, 3) for c in p.center) for p in me.polygons]
            self.assertEqual(len(places), len(set(places)))
            faces = {}
            for p in me.polygons:
                for key in p.edge_keys:
                    faces[key] = faces.get(key, 0) + 1
            open_edges = [e for e, n in faces.items() if n == 1]
            self.assertFalse([e for e in open_edges if all(abs(me.vertices[i].co.x) < ON for i in e)])
            return len(me.polygons), len(open_edges)
        finally:
            obj.to_mesh_clear()


class StripTest(CenterLineCase):
    def strip(self, a, b, **keys):
        self.session.drag(a, b, steps=30, alt=True, **keys)

    def test_across_the_line(self):
        """It stays where you began, up to the line. Mirrored, it's as long as you drew it."""
        for start in (-110, 110):
            with self.subTest(start=start):
                self.strip((start, 0), (-start, 0))
                self.assertOnOneSide(math.copysign(1, start))
                self.assertAlmostEqual(max(map(abs, self.across())), 0.55, delta=0.01)
                self.assertEqual(sum(abs(x) < ON for x in self.across()), 2)
                self.assertEqual(self.assertOnePiece(), (6, 14))
                self.tearDown()
                self.setUp()

    def test_it_stays_on_the_side_of_the_mesh(self):
        self.quad(40, 80)
        self.strip((-110, 0), (110, 0))
        self.assertOnOneSide(1)
        self.assertEqual(self.assertOnePiece()[0], 2 + 6)

    def test_down_the_middle(self):
        """No hand keeps exactly to the line. It's one strip (6 quads long), half of it on one side."""
        self.quad(-80, -40)
        self.session.move((4, 100), alt=True)
        self.session.send("LEFTMOUSE", "PRESS", (4, 100), alt=True)
        for i in range(1, 41):
            self.session.move((5 * math.sin(i), 100 - 5 * i), alt=True)
        self.session.send("LEFTMOUSE", "RELEASE", (0, -100), alt=True)
        self.assertOnOneSide(-1)
        self.assertEqual(self.assertOnePiece()[0], 2 + 12)
        self.assertEqual(sum(abs(x) < ON for x in self.across()), 7)

    def test_at_an_angle_it_keeps_its_width(self):
        self.strip((-90, -90), (90, 90))
        self.assertOnOneSide(-1)
        self.assertOnePiece()
        ends = [v.co for v in self.session.bm.verts if abs(v.co.x) < ON]
        self.assertEqual(len(ends), 2)
        self.assertAlmostEqual((ends[0] - ends[1]).length, 0.2 * math.sqrt(2), delta=0.03)  # 40 px, cut at 45 degrees

    def test_in_a_turned_view(self):
        self.session.look(scenes.perspective_view((2.0, -4.0, 1.0)))
        self.strip((-150, 20), (180, -10))
        self.assertOnOneSide(-1)
        self.assertOnePiece()
        self.assertEqual(sum(abs(x) < ON for x in self.across()), 2)

    def test_there_and_back(self):
        """Over the line and back again: both pieces on your side are there."""
        self.session.move((-100, 60), alt=True)
        self.session.send("LEFTMOUSE", "PRESS", (-100, 60), alt=True)
        for a in range(90, -91, -5):
            self.session.move((70 * math.cos(math.radians(a)), 60 * math.sin(math.radians(a))), alt=True)
        self.session.send("LEFTMOUSE", "RELEASE", (-100, -60), alt=True)
        self.session.move((-100, -60))
        self.assertOnOneSide(-1)
        self.assertOnePiece()

    def test_on_the_other_side_you_can_still_draw(self):
        self.quad(-80, -40)
        self.strip((3, 0), (120, 0))
        xs = sorted(set(round(x, 2) for x in self.across()))
        self.assertEqual((xs[0], xs[-1]), (-0.4, 0.6))
        self.assertEqual(sum(abs(x) < ON for x in self.across()), 2)
        self.assertEqual(self.assertOnePiece()[0], 2 + 6)

    def test_without_mirror_nothing_is_cut(self):
        self.s.mirror = False
        self.strip((-110, 0), (110, 0))
        self.assertEqual(len(self.session.bm.faces), 6)
        self.assertAlmostEqual(max(self.across()), 0.55, delta=0.01)


class PenTest(CenterLineCase):
    def draw(self, points):
        points = list(points)
        self.session.send("D", "PRESS", points[0])
        self.session.move(points[0])
        self.session.send("LEFTMOUSE", "PRESS", points[0])
        for p in points[1:]:
            self.session.move(p)
        self.session.send("LEFTMOUSE", "RELEASE", points[-1])
        self.session.send("D", "RELEASE", points[-1])

    def loop(self, start, middle=0, radius=80):
        """A circle, from `start` degrees on."""
        self.draw((middle + radius * math.cos(math.radians(start + a)), radius * math.sin(math.radians(start + a)))
                  for a in range(0, 358, 4))

    def test_a_loop_around_the_middle(self):
        """A mouth: half of it is made, from the line to the line."""
        for start in (0, 90, 135, 180, 270):
            with self.subTest(start=start):
                self.quad(-80, -40)
                self.loop(start)
                self.assertEqual(self.session.state, "PEN_EDIT")
                shown = self.session.preview_lines
                self.assertLess(max(p.x for p in shown), ON)
                self.session.send("RET")
                self.assertOnOneSide(-1)
                self.assertOnePiece()
                self.assertEqual(sum(abs(x) < ON for x in self.across()), 4)
                self.assertAlmostEqual(min(self.across()), -0.45, delta=0.06)
                self.tearDown()
                self.setUp()

    def test_the_loop_runs_straight_over_the_line(self):
        """Without a corner at the top and the bottom: 12 edges turn 30 degrees each, half of it on either side."""
        self.quad(-80, -40)
        self.loop(180)
        self.session.send("RET")
        bm = self.session.bm
        for v in bm.verts:
            if abs(v.co.x) < ON:
                along = [e.other_vert(v).co - v.co for e in v.link_edges if abs(e.other_vert(v).co.x) > ON]
                self.assertEqual(len(along), 1)
                self.assertAlmostEqual(math.degrees(math.atan2(abs(along[0].z), abs(along[0].x))), 15, delta=4)

    def test_a_loop_next_to_the_line_stays_a_loop(self):
        """An eye. Its outer ring goes over the line a little, and stops at it."""
        self.loop(0, middle=-95)
        self.assertTrue(self.session.pen["closed"])
        self.session.send("RET")
        self.assertOnOneSide(-1)
        self.assertGreater(len(self.session.bm.faces), 5)

    def test_a_stroke_across(self):
        self.draw((x, 0) for x in range(-120, 121, 5))
        self.session.send("RET")
        self.assertOnOneSide(-1)
        self.assertOnePiece()

    def test_a_point_you_drag_over_the_line(self):
        self.loop(180, middle=-120)
        self.assertTrue(self.session.pen["closed"])
        a = min((self.session._screen(c) for c in self.session.pen["ctrl"]), key=lambda c: -c.x)
        a = (a.x - scenes.W / 2, a.y - scenes.H / 2)
        self.session.drag(a, (a[0] + 90, a[1]))
        self.assertLess(max(p.x for p in self.session.preview_lines), ON)
        self.session.send("RET")
        self.assertOnOneSide(-1)


class SnapTest(CenterLineCase):
    """What a dragged vert snaps to doesn't take it off the line, or over it."""

    def setUp(self):
        super().setUp()
        self.quad(-60, 0, 60, 110)
        self.s.weld_radius = 4      # so these get a place next to the line
        self.quad(-60, -9, -80, -30)
        self.session.click((9, 0))
        self.s.weld_radius = 12
        self.assertEqual(self.on_the_line(), [60, 110])

    def on_the_line(self):
        """The height of the verts that are on it, in px."""
        return sorted(round(v.co.z * scenes.PX) for v in self.session.bm.verts if abs(v.co.x) < ON)

    def test_a_vert_on_the_line_stays_on_it(self):
        self.session.drag((0, 60), (0, -25))
        self.assertEqual(self.on_the_line(), [-25, 110])
        self.session.drag((0, -25), (0, 3))          # the same with the dot on the other side
        self.assertEqual(self.on_the_line(), [3, 110])

    def test_nor_next_to_an_edge(self):
        self.session.drag((0, 60), (0, -55))
        self.assertEqual(self.on_the_line(), [-55, 110])

    def test_an_edge_you_move_or_extend(self):
        for keys, there in (({}, [-25, 110]), ({"alt": True}, [-25, 60, 110])):
            with self.subTest(**keys):
                self.session.drag((-30, 60), (-30, -25), **keys)
                self.assertEqual(self.on_the_line(), there)
                self.tearDown()
                self.setUp()

    def test_a_vert_next_to_the_line_does_not_go_over_it(self):
        self.session.drag((-60, 60), (13, 0))
        self.assertEqual(self.on_the_line(), [0, 60, 110])

    def test_on_the_line_verts_still_join(self):
        self.session.drag((-9, -30), (-4, 58))
        self.assertEqual(self.on_the_line(), [60, 110])
        self.assertEqual(len(self.session.bm.verts), 4 + 3 + 1)
        self.session.drag((0, 60), (0, 104))
        self.assertEqual(self.on_the_line(), [110])


class LineOnTheModelTest(SessionCase):
    """Dots next to the center line go onto it, and there they are on the surface."""

    def start(self, verts, faces, eye, turn=(0, 0, 0), scale=1.0):
        self.tearDown()
        self.s = scenes.reset()
        self.ref = self.s.reference = scenes.mesh("Head", [[c / scale for c in v] for v in verts], faces)
        self.ref.scale, self.ref.rotation_euler = [scale] * 3, turn
        self.ref.select_set(False)
        bpy.context.view_layer.update()
        self.s.mirror, self.s.pick_radius = True, 4      # so the dots can be close together
        self.session = scenes.Session()
        self.session.start()
        self.session.look(scenes.perspective_view(eye))

    def dots(self, *places):
        """Click 4 px to the right of these places on the reference. Returns where the dots are, on the unscaled one."""
        to_world, scale = self.ref.matrix_world, self.ref.scale.x
        for co in places:
            there = self.session._screen(to_world @ (Vector(co) / scale)) - scenes.pixel((0, 0))
            self.session.click(there + Vector((4, 0)))
        return [(to_world.inverted() @ v.co) * scale for v in self.session.bm.verts]

    def test_on_a_ridge_of_a_reference_that_is_turned(self):
        """The bridge of a nose, with a row of edges of the reference along it."""
        verts = [(x, abs(x), -1.2 + 0.1 * j) for j in range(25) for x in (-1, 0, 1)]
        faces = [(3 * j + i, 3 * j + i + 1, 3 * j + i + 4, 3 * j + i + 3) for j in range(24) for i in (0, 1)]
        for turn in ((0.4, 0.3, 0.5), (0.5, 0.0, 0.3), (0.0, 0.2, 0.0)):
            for eye in ((0, -4, 0), (1.5, -3.5, 1.0), (-1.0, -3.5, -1.2)):
                with self.subTest(turn=turn, eye=eye):
                    self.start(verts, faces, eye, turn)
                    dots = self.dots(*((0, 0, i / 28) for i in range(-30, 31)))
                    self.assertGreater(len(dots), 55)
                    self.assertEqual([d for d in dots if max(abs(d.x), abs(d.y)) > ON], [])

    def test_with_the_nose_in_front(self):
        """Seen from the side. In the plane of the line the nose is in front of the lip, in whatever units."""
        box = [(x, y, z) for x in (-0.1, 0.1) for y in (-0.5, -0.3) for z in (-0.5, 0.5)]
        verts = [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)] + box
        faces = [(0, 1, 2, 3)] + [tuple(4 + i for i in f) for f in (
            (0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
        for scale in (1.0, 0.01, 0.001):
            with self.subTest(scale=scale):
                self.start(verts, faces, (3, -3, 0), scale=scale)
                dots = self.dots(*((0, 0, z / 10) for z in (-4, -2, 0, 2, 4)))
                self.assertEqual(len(dots), 5)
                self.assertEqual([d for d in dots if max(abs(d.x), abs(d.y)) > ON], [])


class ExtendTest(CenterLineCase):
    def test_a_border_on_the_line_is_closed_already(self):
        """By the mirrored half. A new face there could only lie flat on the line."""
        self.quad(-60, 0, 0, 50)
        for keys in ({}, {"ctrl": True}):
            self.session.drag((0, 25), (30, 45), alt=True, **keys)
            self.assertEqual((len(self.session.bm.verts), len(self.session.bm.faces)), (4, 1))
            self.assertIn("center line", self.session.reports.pop())

    def test_a_row_of_edges_on_the_line_goes_to_either_side(self):
        """The pen makes one, with its rings at 0."""
        for x in (-40, 40):
            with self.subTest(x=x):
                bm = self.session.bm
                low, high = (bm.verts.new(self.session._ray_ref(scenes.pixel(xy))) for xy in ((0, 0), (0, 50)))
                bm.edges.new((low, high))
                self.session._commit()
                self.session.drag((0, 25), (x, 25), alt=True)
                self.assertOnOneSide(math.copysign(1, x))
                self.assertAlmostEqual(max(map(abs, self.across())), 0.2, delta=0.01)
                self.tearDown()
                self.setUp()


class FillTest(CenterLineCase):
    def test_dots_on_both_sides(self):
        """There's no face between them, and it says why."""
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            self.session.click(xy)
        self.session.move((-20, 0), shift=True)
        self.assertIsNone(self.session.draw_quad)
        self.assertIn("center line", self.session.hint)
        self.session.click((-20, 0), shift=True)
        self.assertEqual(len(self.session.bm.faces), 0)
        for xy in ((0, -60), (0, 60)):       # and with dots on the line there is
            self.session.click(xy)
        self.session.click((-20, 0), shift=True)
        self.assertEqual(len(self.session.bm.faces), 1)
        self.assertEqual(max(v.co.x for f in self.session.bm.faces for v in f.verts), 0.0)

    def test_a_hole_over_the_line(self):
        self.s.mirror = False
        for x, z in ((-90, -90), (-30, -90), (30, -90), (90, -90), (-90, -30), (-30, -30), (30, -30), (90, -30),
                     (-90, 30), (-30, 30), (30, 30), (90, 30), (-90, 90), (-30, 90), (30, 90), (90, 90)):
            self.session.click((x, z))
        for x in (-60, 0, 60):
            for z in (-60, 0, 60):
                if (x, z) != (0, 0):
                    self.session.click((x, z), shift=True)
        self.assertEqual(len(self.session.bm.faces), 8)
        self.s.mirror = True
        self.session.click((5, 5), shift=True)
        self.assertEqual(len(self.session.bm.faces), 8)
        self.assertIn("center line", self.session.hint)
        self.session.move((29, 5))
        self.session.send("F", "PRESS", (29, 5))
        self.assertEqual((self.session.state, len(self.session.bm.faces)), ("IDLE", 8))
        self.assertIn("center line", self.session.reports[-1])

    def test_a_bridge_over_the_line(self):
        self.s.mirror = False
        self.quad(-100, -40, -30, 30)
        self.quad(40, 100, -30, 30)
        self.s.mirror = True
        self.session.move((-40, 0))
        self.session.send("B", "PRESS", (-40, 0))
        self.session.move((40, 0))
        self.session.send("B", "PRESS", (40, 0))
        self.assertEqual(self.session.state, "IDLE")
        self.assertIn("center line", self.session.reports[-1])
