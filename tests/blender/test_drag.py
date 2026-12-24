# SPDX-License-Identifier: GPL-3.0-or-later
"""Clicking and dragging what the mouse is on: a click that wobbles changes nothing, a drag is one undo step."""
import unittest

from mathutils import Matrix

import scenes
from om3d_retopo_draw import core, draw


class Session(scenes.Session):
    def __init__(self):
        super().__init__()
        self.undo_steps = []

    def _undo_push(self, what):
        self.undo_steps.append(what)


CANCEL = ("ESC", "RIGHTMOUSE")


class DragCase(unittest.TestCase):
    def setUp(self):
        s = scenes.reset()
        s.reference = scenes.sphere("High")
        s.snap_edges = False
        self.session = Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            self.session.click(xy)
        self.session.click((0, 0), shift=True)
        self.assertEqual(len(self.session.bm.faces), 1)
        self.before = self.places()
        self.session.undo_steps.clear()

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def places(self):
        return [v.co.copy() for v in self.session.bm.verts]


class DragTest(DragCase):
    def test_a_click_that_wobbles_leaves_everything_in_place(self):
        for what, xy in (("vert", (60, 60)), ("edge", (60, 0)), ("face", (0, 0))):
            with self.subTest(what):
                self.session.drag(xy, (xy[0] + 2, xy[1] - 2))
                self.assertEqual(self.places(), self.before)
                self.assertEqual(self.session.undo_steps, [])

    def test_a_drag_moves_it_along_and_is_one_undo_step(self):
        for what, xy, moved in (("Move vert", (60, 60), 1), ("Move edge", (60, 0), 2), ("Move face", (0, 0), 4)):
            with self.subTest(what):
                before = self.places()
                self.session.drag(xy, (xy[0] + 10, xy[1]))
                self.assertEqual(sum((a - b).length > 0.03 for a, b in zip(self.places(), before)), moved)
                self.assertEqual(self.session.undo_steps, [what])
                self.session.drag((xy[0] + 10, xy[1]), xy)
                self.session.undo_steps.clear()

    def test_a_new_dot_goes_where_you_press_or_along_with_the_drag(self):
        for end, want in (((122, 119), (120, 120)), ((150, 110), (150, 110))):
            self.session.undo_steps.clear()
            self.session.drag((120, 120), end)
            dot = next(v for v in self.session.bm.verts if not v.link_edges)
            self.assertAlmostEqual(dot.co.x * scenes.PX, want[0], 1)
            self.assertAlmostEqual(dot.co.z * scenes.PX, want[1], 1)
            self.assertEqual(self.session.undo_steps, ["Add dot"])
            self.session.bm.verts.remove(dot)
            self.session._commit()

    def test_a_drag_that_ends_near_its_start_is_still_an_undo_step(self):
        self.session.move((60, 60))
        self.session.send("LEFTMOUSE", "PRESS", (60, 60))
        for xy in ((80, 60), (90, 40), (62, 60)):
            self.session.move(xy)
        self.session.send("LEFTMOUSE", "RELEASE", (62, 60))
        self.assertNotEqual(self.places(), self.before)
        self.assertEqual(self.session.undo_steps, ["Move vert"])

    def test_past_the_edge_of_the_reference_a_dragged_vert_is_not_left_on_another(self):
        """On the way out a vert close by catches it. Further out there is no surface to follow, and it lets go again."""
        bm = self.session.bm
        a, b, near = (bm.verts.new(self.session._ray_ref(scenes.pixel(xy))) for xy in ((180, -40), (180, 40), (186, 40)))
        bm.edges.new((a, b))
        self.session._commit()
        for what, xy in (("vert", (180, 40)), ("edge", (180, 0))):
            with self.subTest(what):
                own = b.co.copy()
                self.session.move(xy)
                self.session.send("LEFTMOUSE", "PRESS", xy)
                self.session.move((xy[0] + 8, xy[1]))
                self.assertEqual(b.co, near.co)
                draw.DIRTY[0] = False  # it was drawn like that
                self.session.move((xy[0] + 24, xy[1]))
                self.assertEqual(b.co, own)
                self.assertTrue(draw.DIRTY[0])  # so now it has to be drawn again
                self.session.send("LEFTMOUSE", "RELEASE", (xy[0] + 24, xy[1]))
                self.assertTrue(b.is_valid and near.is_valid)
                self.assertEqual(b.co, own)


class ExtendTest(DragCase):
    """Alt+drag on a border edge, past the outline of the reference (a circle of 200 px)."""

    def quad(self, *corners):
        """Four dots and a fill. Returns the count of verts and faces."""
        for xy in corners:
            self.session.click(xy)
        self.session.click([sum(c) / 4 for c in zip(*corners)], shift=True)
        self.assertEqual([len(f.verts) for f in self.session.bm.faces], [4, 4])
        self.session.undo_steps.clear()

    def test_an_edge_that_finds_no_surface_adds_nothing(self):
        self.quad((150, -20), (196, -20), (196, 20), (150, 20))
        before = self.places()
        for button, keys in (("LEFTMOUSE", {}), ("MIDDLEMOUSE", {})):
            self.session.move((196, 0), alt=True)
            self.session.send(button, "PRESS", (196, 0), alt=True)
            for x in (205, 220, 240):
                self.session.move((x, 0), alt=True)
            self.assertEqual(self.session.state, "EXTEND")
            self.session.send(button, "RELEASE", (240, 0), alt=True)
            self.assertEqual((self.places(), len(self.session.bm.faces)), (before, 2))
            self.assertEqual(self.session.undo_steps, [])

    def test_when_one_end_finds_no_surface_you_get_a_triangle(self):
        self.quad((120, -100), (150, -100), (196, 20), (150, 20))
        before = self.places()
        self.session.drag((173, -40), (188, -40), alt=True)
        self.assertEqual([len(f.verts) for f in self.session.bm.faces], [4, 4, 3])
        self.assertEqual(self.places()[:8], before)
        self.assertEqual(len(self.places()), 9)
        for f in self.session.bm.faces:
            self.assertGreater(f.normal.dot(f.calc_center_median()), 0.0)
            self.assertGreater(f.calc_area(), 0.001)
        self.assertEqual(self.session.undo_steps, ["Extend"])


class JoinTest(unittest.TestCase):
    """Dragging or extending an edge onto a border. Every end with a snap mark becomes part of it."""
    radius, mirror = 12, False

    def reference(self):
        return scenes.mesh("Wall", [(-3, 0, -3), (3, 0, -3), (3, 0, 3), (-3, 0, 3)], [(0, 1, 2, 3)])

    def setUp(self):
        s = scenes.reset()
        s.reference = self.reference()
        s.weld_radius, s.mirror = self.radius, self.mirror
        self.session = Session()

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def join(self, *quads, start, end, lift=0.0, **keys):
        """Draw these quads, lift the first one off the surface, drag from start to end, and return how many
        snap marks there were just before the release, and how many corners every face has now."""
        self.tearDown()
        self.setUp()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        for left, bottom, right, top in quads:
            for xy in ((left, bottom), (right, bottom), (right, top), (left, top)):
                self.session.move(xy)
                if self.session.hover_vert is None:
                    self.session.click(xy)
            self.session.click(((left + right) / 2, (bottom + top) / 2), shift=True)
        self.assertEqual([len(f.verts) for f in self.session.bm.faces], [4] * len(quads))
        for v in list(self.session.bm.faces)[0].verts:
            v.co.y -= lift
        self.session._commit()
        self.session.move(start, **keys)
        self.session.send("LEFTMOUSE", "PRESS", start, **keys)
        for i in range(1, 9):
            self.session.move([a + (b - a) * i / 8 for a, b in zip(start, end)], **keys)
        marks = len(self.session.snap_pts)
        self.session.send("LEFTMOUSE", "RELEASE", end, **keys)
        return marks, sorted(len(f.verts) for f in self.session.bm.faces)

    def loose(self):
        """Verts that lie on an edge or on another vert without being part of it: it looks closed, but isn't."""
        found = []
        for v in self.session.bm.verts:
            for e in self.session.bm.edges:
                if v not in e.verts:
                    d, _t = core.segment_param(v.co, *(x.co for x in e.verts))
                    if d < 1e-4:
                        found.append(tuple(round(c * scenes.PX) for c in v.co.xz))
        return found

    LONG, SMALL = (-150, -100, 150, 0), (-40, 40, 40, 100)

    def test_both_ends_on_one_longer_edge(self):
        for keys, corners in (({}, [4, 6]), ({"alt": True}, [4, 4, 6])):
            with self.subTest(keys):
                self.assertEqual(self.join(self.LONG, self.SMALL, start=(0, 40), end=(0, 0), **keys), (2, corners))
                self.assertEqual(self.loose(), [])

    def test_one_end_on_a_vert_and_one_on_the_edge_next_to_it(self):
        pair = (-150, -100, 0, 0), (0, -100, 150, 0)
        for left in (0, -70):
            for keys, corners in (({}, [4, 4, 5]), ({"alt": True}, [4, 4, 4, 5])):
                with self.subTest((left, keys)):
                    self.assertEqual(self.join(*pair, (left, 40, left + 70, 100), start=(left + 35, 40),
                                               end=(left + 35, 0), **keys), (2, corners))
                    self.assertEqual(self.loose(), [])

    def test_a_whole_border_loop_on_verts_and_edges(self):
        """Seven ends: four on verts, one on the first edge and two on the second."""
        below = [(x, -100, x + 100, 0) for x in (-150, -50, 50)]
        ends = (-150, -90, -50, -20, 20, 50, 150)
        above = [(a, 40, b, 100) for a, b in zip(ends, ends[1:])]
        self.assertEqual(self.join(*below, *above, start=(0, 40), end=(0, 0), ctrl=True, alt=True),
                         (7, [4] * 13 + [5, 6]))
        self.assertEqual(self.loose(), [])

    def test_a_short_edge_across_the_border_closes_on_one_spot(self):
        """Both its ends are within reach of the border, and nearest to the same place on it."""
        self.radius = 20
        self.assertEqual(self.join(self.LONG, (0, 20, 60, 56), start=(0, 38), end=(0, 0)), (2, [3, 5]))
        self.assertEqual(self.loose(), [])

    def off_the_surface(self):
        """How far the vert that is furthest off lies off the reference."""
        return max(self.session._surface_dist(v) for v in self.session.bm.verts)

    def test_on_a_round_reference_they_land_on_its_surface(self):
        """The border runs straight from corner to corner, so in between it lies under the surface."""
        self.reference = lambda: scenes.sphere("Ball")
        for keys, corners in (({}, [4, 6]), ({"alt": True}, [4, 4, 6])):
            with self.subTest(keys):
                self.assertEqual(self.join((-30, -60, 30, 0), (-15, 30, 15, 60), start=(0, 30), end=(0, 0), **keys),
                                 (2, corners))
                self.assertLess(self.off_the_surface(), self.session._surf_eps)

    def test_a_dot_dropped_on_the_centre_line_lands_on_the_surface_and_stays_on_the_line(self):
        def leaning():      # the nearest point on its surface is not on the centre line
            ball = scenes.sphere("Ball")
            ball.data.transform(Matrix.Translation((0.6, 0, 0)))
            return ball
        self.reference, self.mirror = leaning, True
        self.assertEqual(self.join((-60, -30, 0, 30), start=(60, 40), end=(0, 4)), (1, [5]))
        self.assertLess(self.off_the_surface(), self.session._surf_eps)
        self.assertEqual(sum(self.session._on_plane(v) for v in self.session.bm.verts), 3)

    def test_on_a_part_that_was_built_off_the_surface_they_stay_on_its_edge(self):
        for keys, corners in (({}, [4, 6]), ({"alt": True}, [4, 4, 6])):
            with self.subTest(keys):
                self.assertEqual(self.join(self.LONG, self.SMALL, start=(0, 40), end=(0, 0), lift=0.2, **keys),
                                 (2, corners))
                self.assertEqual(self.loose(), [])
                self.assertEqual(sum(abs(v.co.y + 0.2) < 1e-5 for v in self.session.bm.verts), 6)


class CancelTest(DragCase):
    """Esc or a right click with the button still down: the drag never happened, and the mode goes on."""

    def interrupted(self, key, start, *path, button="LEFTMOUSE", **keys):
        """Press, move along the path, cancel, and only then let the button go."""
        s = self.session
        s.undo_steps.clear()
        s.move(start, **keys)
        s.send(button, "PRESS", start, **keys)
        for xy in path:
            s.move(xy, **keys)
        self.assertNotEqual(s.state, "IDLE")
        moved = self.places()
        self.assertEqual(s.send(key, "PRESS", path[-1], **keys), {"RUNNING_MODAL"})
        s.send(key, "RELEASE", path[-1], **keys)
        self.assertEqual(s.state, "IDLE")
        s.move((path[-1][0] + 5, path[-1][1]))
        s.send(button, "RELEASE", path[-1])
        return moved

    def test_moving_a_vert_an_edge_or_a_face(self):
        for key in CANCEL:
            for start in ((60, 60), (60, 0), (0, 0)):
                moved = self.interrupted(key, start, (start[0] + 10, start[1]), (start[0] + 20, start[1] + 9))
                self.assertNotEqual(moved, self.before)
                self.assertEqual(self.places(), self.before)
                self.assertEqual(self.session.undo_steps, [])

    def test_an_edge_loop(self):
        for key in CANCEL:
            self.interrupted(key, (60, 0), (80, 0), button="MIDDLEMOUSE", ctrl=True, shift=True)
            self.assertEqual(self.places(), self.before)
            self.session.move((60, 0), ctrl=True, shift=True)
            self.session.send("MIDDLEMOUSE", "PRESS", (60, 0), ctrl=True, shift=True)     # and the next drag works
            self.session.move((80, 0), ctrl=True, shift=True)
            self.session.send("MIDDLEMOUSE", "RELEASE", (80, 0), ctrl=True, shift=True)
            self.assertNotEqual(self.places(), self.before)
            self.assertEqual(self.session.undo_steps, ["Move edge loop"])
            for v, co in zip(self.session.bm.verts, self.before):
                v.co = co
            self.session._commit()

    def test_a_new_dot_is_gone_again(self):
        for key in CANCEL:
            self.assertEqual(len(self.interrupted(key, (120, 120), (140, 110))), 5)
            self.assertEqual(self.places(), self.before)
            self.assertEqual(self.session.undo_steps, [])

    def test_extending_a_border(self):
        for key in CANCEL:
            for button, keys in (("LEFTMOUSE", {}), ("MIDDLEMOUSE", {}), ("LEFTMOUSE", {"ctrl": True})):
                moved = self.interrupted(key, (60, 0), (90, 0), (110, 0), button=button, alt=True, **keys)
                self.assertGreater(len(moved), 4)
                self.assertEqual((self.places(), len(self.session.bm.faces)), (self.before, 1))
                self.assertEqual(self.session.undo_steps, [])

    def test_a_relax_stroke(self):
        self.session.settings.relax_border = True
        self.session.click((60, 20), ctrl=True)          # an edge loop across, not in the middle
        self.assertEqual(len(self.session.bm.verts), 6)
        self.before = self.places()
        for key in CANCEL:
            moved = self.interrupted(key, (20, 0), (30, 10), (40, 0), (30, 10), shift=True)
            self.assertNotEqual(moved, self.before)
            self.assertEqual(self.places(), self.before)
            self.assertEqual(self.session.undo_steps, [])

    def test_a_strip_a_pen_stroke_and_a_click_on_a_loop(self):
        for key in CANCEL:
            self.interrupted(key, (150, -120), (150, 0), (150, 120), alt=True)
            self.assertEqual(self.places(), self.before)
            self.session.send("D", "PRESS", (150, -120))
            self.interrupted(key, (150, -120), (150, 0), (150, 120))
            self.session.send("D", "RELEASE", (150, -120))
            self.assertEqual((self.places(), self.session.preview_lines), (self.before, None))
            self.interrupted(key, (60, 0), (61, 0), ctrl=True, shift=True)
            self.assertEqual((self.places(), len(self.session.bm.faces)), (self.before, 1))
            self.assertEqual(self.session.undo_steps, [])

    def test_a_delete_stroke_stops_and_is_one_undo_step(self):
        self.interrupted("ESC", (0, 0), (10, 0), ctrl=True, shift=True)
        self.assertEqual((len(self.session.bm.faces), self.session.undo_steps), (0, ["Delete"]))
