# SPDX-License-Identifier: GPL-3.0-or-later
"""The part of the retopo mesh that is hidden with H stays as it is, whatever you do next to it."""
import unittest

import bmesh
import bpy

import scenes
from om3d_retopo_draw import conform, core


class HiddenCase(unittest.TestCase):
    def grid(self, across, up, hidden, gone=()):
        """A retopo mesh of 60 px faces around the middle of the view, on a wall. hidden and gone: those that are
        hidden with H and those that aren't there, as (column, row) from the lower left."""
        s = scenes.reset()
        s.reference = scenes.mesh("Wall", [(-3, 0, -3), (3, 0, -3), (3, 0, 3), (-3, 0, 3)], [(0, 1, 2, 3)])
        places = [(i, j) for j in range(up) for i in range(across) if (i, j) not in gone]
        n = across + 1
        retopo = scenes.mesh(
            "Retopo", [(0.3 * i - 0.15 * across, 0, 0.3 * j - 0.15 * up) for j in range(up + 1) for i in range(n)],
            [(a, a + 1, a + n + 1, a + n) for a in (n * j + i for i, j in places)])
        conform.tag(retopo, s.reference)
        scenes.mode("EDIT")
        bpy.ops.mesh.select_mode(type="FACE")
        bm = bmesh.from_edit_mesh(retopo.data)
        core.remove_loose_verts(bm)
        for f, place in zip(bm.faces, places):
            f.select_set(place in hidden)
        self.assertEqual(bpy.ops.mesh.hide(), {"FINISHED"})
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.before = self.hidden()
        self.assertEqual(len(self.before[0]), len(hidden))

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def shown(self):
        return sum(not f.hide for f in self.session.bm.faces)

    def hidden(self):
        """The hidden faces, by size and place, and the hidden verts."""
        def place(co):
            return tuple(round(c, 4) for c in co)
        bm = self.session.bm
        return (sorted((round(f.calc_area(), 5), place(f.calc_center_median_weighted())) for f in bm.faces if f.hide),
                sorted(place(v.co) for v in bm.verts if v.hide))


class HiddenHalfTest(HiddenCase):
    """The right half of a grid of 6 x 2 is hidden."""
    HALF = [(i, j) for i in (3, 4, 5) for j in (0, 1, 2)]

    def setUp(self):
        self.grid(6, 2, self.HALF[::3] + self.HALF[1::3])

    def assertHiddenPartIsTheSame(self):
        self.assertEqual(self.hidden(), self.before)
        bm = self.session.bm
        self.assertFalse([v for v in bm.verts if v.co.x > 0.001 and not v.hide])
        self.assertFalse([e for e in bm.edges if sum(v.co.x for v in e.verts) > 0.001 and not e.hide])

    def test_insert_a_loop(self):
        self.session.click((-120, -30), ctrl=True)
        self.assertEqual(self.shown(), 9)
        self.assertHiddenPartIsTheSame()

    def test_delete_a_loop(self):
        self.session.click((-150, 0), ctrl=True, shift=True)
        self.assertEqual(self.shown(), 3)
        self.assertHiddenPartIsTheSame()

    def test_move_a_loop(self):
        s = self.session
        s.move((-150, 0), ctrl=True, shift=True)
        s.send("MIDDLEMOUSE", "PRESS", (-150, 0), ctrl=True, shift=True)
        s.move((-150, 10), ctrl=True, shift=True)
        s.move((-150, 20), ctrl=True, shift=True)
        s.send("MIDDLEMOUSE", "RELEASE", (-150, 20), ctrl=True, shift=True)
        self.assertEqual(sorted(round(v.co.x, 2) for v in s.bm.verts if abs(v.co.z - 0.1) < 0.001),
                         [-0.9, -0.6, -0.3, 0.0])
        self.assertEqual(self.hidden()[1], self.before[1])

    def test_extend_a_border(self):
        self.session.drag((-150, -60), (-150, -100), alt=True, ctrl=True)
        self.assertEqual(self.shown(), 9)
        self.assertHiddenPartIsTheSame()

    def test_bridge_two_borders(self):
        self.tearDown()
        self.grid(6, 3, self.HALF[::3] + self.HALF[2::3], gone=[(i, 1) for i in range(6)])
        for xy, key in (((-150, -30), "B"), ((-150, 30), "B"), ((-150, 30), "RET")):
            self.session.move(xy)
            self.session.send(key, "PRESS", xy)
        self.assertEqual(self.shown(), 9)
        self.assertHiddenPartIsTheSame()

    def test_the_loop_it_begins_with_is_a_border(self):
        """On screen the mesh ends there."""
        self.session.click((0, 30), ctrl=True, shift=True)
        self.assertEqual(self.shown(), 4)
        self.assertHiddenPartIsTheSame()

    def test_delete_a_vert_it_begins_with(self):
        for y, left in ((60, 5), (0, 4)):
            self.session.click((0, y), ctrl=True, shift=True)
            self.assertEqual(self.shown(), left)
            self.assertHiddenPartIsTheSame()

    def delete_next_to_it(self):
        """You still see the edges where it begins then, and only hidden faces are left on them."""
        for y in (-30, 30):
            self.session.click((-30, y), ctrl=True, shift=True)

    def assertItStays(self, **keys):
        """Click on such an edge with these keys: nothing happens, and the hint says why."""
        self.session.click((0, 30), **keys)
        self.assertEqual(self.shown(), 4)
        self.assertHiddenPartIsTheSame()
        self.assertEqual({len(f.verts) for f in self.session.bm.faces}, {4})
        self.assertIn("Alt+H", self.session.hint)

    def test_delete_an_edge_with_only_hidden_faces(self):
        self.delete_next_to_it()
        self.assertItStays(ctrl=True, shift=True)

    def test_cut_an_edge_with_only_hidden_faces(self):
        self.delete_next_to_it()
        self.assertItStays(ctrl=True)

    def test_an_edge_with_only_hidden_faces_after_blenders_own_delete(self):
        for f in self.session.bm.faces:
            f.select_set(not f.hide and f.calc_center_median().x > -0.3)
        bpy.ops.mesh.delete(type="FACE")
        self.assertItStays(ctrl=True, shift=True)
        self.assertItStays(ctrl=True)

    def test_draw_on_from_an_edge_with_only_hidden_faces(self):
        self.delete_next_to_it()
        self.session.drag((0, 30), (-60, 30), alt=True)
        self.assertEqual(self.shown(), 5)
        self.assertHiddenPartIsTheSame()


class HoleNextToItTest(HiddenCase):
    """On one side of the hole the faces are hidden, and with them that part of its border."""

    def assertFilled(self, *places):
        """New faces there, that you see and can work on."""
        for xy in places:
            self.session.move(xy)
            self.assertIsNotNone(self.session.hover_face, xy)
        for f in self.session.bm.faces:
            if not f.hide:
                self.assertFalse(any(x.hide for x in (*f.edges, *f.verts)))
        self.assertEqual(self.hidden()[0], self.before[0])

    def test_shift_fill(self):
        self.grid(3, 3, hidden=[(2, 1)], gone=[(1, 1)])
        self.session.click((0, 0), shift=True)
        self.assertEqual(self.shown(), 8)
        self.assertFilled((0, 0))

    def test_grid_fill(self):
        self.grid(4, 4, hidden=[(3, 1), (3, 2)], gone=[(1, 1), (2, 1), (1, 2), (2, 2)])
        self.session.move((-58, 20))
        self.session.send("F", "PRESS", (-58, 20))
        self.session.send("RET", "PRESS", (-58, 20))
        self.assertEqual(self.shown(), 14)
        self.assertFilled((-30, -30), (30, -30), (30, 30), (-30, 30))
