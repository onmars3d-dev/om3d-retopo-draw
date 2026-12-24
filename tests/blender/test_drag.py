# SPDX-License-Identifier: GPL-3.0-or-later
"""Clicking and dragging what the mouse is on: a click that wobbles changes nothing, a drag is one undo step."""
import unittest

import scenes


class Session(scenes.Session):
    def __init__(self):
        super().__init__()
        self.undo_steps = []

    def _undo_push(self, what):
        self.undo_steps.append(what)


class DragTest(unittest.TestCase):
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
                self.session.move((xy[0] + 24, xy[1]))
                self.session.send("LEFTMOUSE", "RELEASE", (xy[0] + 24, xy[1]))
                self.assertTrue(b.is_valid and near.is_valid)
                self.assertEqual(b.co, own)
