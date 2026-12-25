# SPDX-License-Identifier: GPL-3.0-or-later
"""Ctrl+Shift+click deletes a vert or a face with all that belonged only to it, and nothing else."""
import unittest

import scenes


class DeleteCase(unittest.TestCase):
    def grid(self, across, up, extra=()):
        """A retopo mesh of 40 px faces on a wall, its lower left corner in the middle of the view.
        Extra verts, in px, make a row of edges that goes on from its lower right corner."""
        s = scenes.reset()
        s.reference = scenes.mesh("Wall", [(-3, 0, -3), (3, 0, -3), (3, 0, 3), (-3, 0, 3)], [(0, 1, 2, 3)])
        n = across + 1
        verts = [(0.2 * i, 0, 0.2 * j) for j in range(up + 1) for i in range(n)]
        faces = [(a, a + 1, a + n + 1, a + n) for j in range(up) for a in range(n * j, n * j + across)]
        row = [across] + [len(verts) + i for i in range(len(extra))]
        retopo = scenes.mesh("Retopo", verts + [(x / scenes.PX, 0, z / scenes.PX) for x, z in extra], faces,
                             edges=zip(row, row[1:]))
        retopo["om3d_retopo"] = True
        scenes.mode("EDIT")
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.assertEqual(self.session.obj.name, "Retopo")

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def delete(self, x, y):
        self.session.click((x, y), ctrl=True, shift=True)

    def counts(self):
        bm = self.session.bm
        return len(bm.verts), len(bm.edges), len(bm.faces)


class DeleteVertTest(DeleteCase):
    def test_a_corner(self):
        self.grid(2, 1)
        self.delete(80, 40)
        self.assertEqual(self.counts(), (4, 4, 1))

    def test_one_in_the_middle(self):
        self.grid(3, 3)
        self.delete(40, 40)
        self.assertEqual(self.counts(), (12, 16, 5))
        self.assertFalse([e for e in self.session.bm.edges if not e.link_faces])

    def test_a_row_of_edges_stays_when_it_is_not_part_of_the_face(self):
        """The pen makes one, with its rings at 0."""
        self.grid(1, 1, extra=((80, -20), (120, -40)))
        self.delete(0, 40)
        self.assertEqual(self.counts(), (3, 2, 0))
        self.delete(40, 0)          # its end
        self.assertEqual(self.counts(), (2, 1, 0))

    def test_a_dot(self):
        self.grid(1, 1)
        self.session.click((-80, 0))
        self.assertEqual(self.counts(), (5, 4, 1))
        self.delete(-80, 0)
        self.assertEqual(self.counts(), (4, 4, 1))
