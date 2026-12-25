# SPDX-License-Identifier: GPL-3.0-or-later
"""Ctrl+click: a new edge loop across a ring of faces."""
import unittest

from mathutils import Vector

import scenes
from test_layers import ball


class RingCase(unittest.TestCase):
    """A strip of faces that goes round a hole, on a sphere."""
    INNER = [(-1, -1), (-1, 1), (1, 1), (1, -1)]
    OUTER, FACES, ABOVE = [], [], []

    def reference(self):
        return scenes.sphere("High", sub=6)

    def setUp(self):
        s = scenes.reset()
        s.reference = self.reference()
        on_sphere = [Vector((x * 0.2, -1.0, z * 0.2)).normalized() for x, z in self.INNER + self.OUTER]
        above = [on_sphere[i] * 1.2 for i in self.ABOVE]
        retopo = scenes.mesh("Retopo", on_sphere + above, self.FACES)
        retopo["om3d_retopo"] = True
        scenes.mode("EDIT")
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def edge(self, a, b, t):
        """A place on the edge between two corners, in px from the middle of the view."""
        corners = self.INNER + self.OUTER
        a, b = (Vector((x * 0.2, -1.0, z * 0.2)).normalized() for x, z in (corners[a], corners[b]))
        p = a.lerp(b, t)
        return p.x * scenes.PX, p.z * scenes.PX


class CrossingRingTest(RingCase):
    """And then over its own beginning."""
    OUTER = [(-2, -1), (-2, 2), (2, 2), (2, -2), (-1, -2), (-2, -2)]
    FACES = [(9, 8, 0, 4), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 8, 7)]  # the first one it passes twice

    def test_the_cut_crosses_itself_too(self):
        for t in (0.5, 0.2, 0.8):
            for a, b in ((9, 8), (2, 6), (4, 9)):       # where it begins, halfway and where it ends
                with self.subTest(t=t, edge=(a, b)):
                    self.tearDown()
                    self.setUp()
                    self.session.click(self.edge(a, b, t), ctrl=True)
                    bm = self.session.bm
                    self.assertEqual((len(bm.verts), len(bm.faces)), (18, 12))
                    self.assertEqual({len(f.verts) for f in bm.faces}, {4})
                    inside = [v for v in bm.verts if all(len(e.link_faces) == 2 for e in v.link_edges)]
                    self.assertEqual([len(v.link_edges) for v in inside], [4] * 6)  # on 5 edges, and the crossing
                    self.assertTrue(all(f.normal.y < -0.5 and f.calc_area() > 0.0005 for f in bm.faces))
                    self.assertTrue(all(abs(v.co.length - 1.0) < 0.002 for v in bm.verts))


class CrossingRingOnAThinWallTest(CrossingRingTest):
    """The middle of a face, where the two cuts meet, is nearer to the inside of the wall than to the outside."""

    def reference(self):
        return ball(wall=True, gap=0.012)


class ThirdFaceTest(RingCase):
    """With one more face standing on one of the edges between two faces."""
    OUTER = [(-2, -2), (-2, 2), (2, 2), (2, -2)]
    ABOVE = [0, 4]
    FACES = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 0, 8, 9)]

    def test_the_cut_goes_all_the_way_round(self):
        for a, b in ((1, 5), (2, 6), (3, 7)):
            with self.subTest(edge=(a, b)):
                self.tearDown()
                self.setUp()
                self.session.click(self.edge(a, b, 0.5), ctrl=True)
                bm = self.session.bm
                self.assertEqual((len(bm.verts), len(bm.faces)), (14, 9))
                self.assertEqual(sorted(len(f.verts) for f in bm.faces), [4] * 8 + [5])
