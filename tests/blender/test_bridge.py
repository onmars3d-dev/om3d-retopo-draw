# SPDX-License-Identifier: GPL-3.0-or-later
"""B over a border, B over the one that faces it, and what you do in between."""
import unittest

import scenes


class BridgeMarkTest(unittest.TestCase):
    """Two columns of 2 faces, 100 px high each, with a gap of 120 px in the middle."""
    LEFT, RIGHT = -60, 60

    def setUp(self):
        s = scenes.reset()
        s.reference = scenes.mesh("Wall", [(-3, 0, -3), (3, 0, -3), (3, 0, 3), (-3, 0, 3)], [(0, 1, 2, 3)])
        verts = [(x / scenes.PX, 0, z / scenes.PX) for z in (-100, 0, 100) for x in (-150, -60, 60, 150)]
        retopo = scenes.mesh("Retopo", verts, [(a, a + 1, a + 5, a + 4) for a in (0, 2, 4, 6)])
        retopo["om3d_retopo"] = True
        scenes.mode("EDIT")
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.press_b(self.LEFT, 50)
        self.assertIsNotNone(self.session.mark_lines)

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def press_b(self, x, y):
        self.session.move((x, y))
        self.session.send("B", "PRESS", (x, y))

    def across_the_gap(self):
        """The faces between the two columns. Each edge of those is a border, or has a face on both sides."""
        bm = self.session.bm
        self.assertLessEqual(max(len(e.link_faces) for e in bm.edges), 2)
        faces = [f for f in bm.faces if abs(f.calc_center_median().x) < 0.3]
        for f in faces:
            for e in f.edges:
                if all(abs(v.co.x) > 0.29 for v in e.verts) and abs(e.verts[0].co.x - e.verts[1].co.x) < 0.01:
                    self.assertEqual(len(e.link_faces), 2)
        return len(faces)

    def test_nothing_in_between(self):
        self.press_b(self.RIGHT, 50)
        self.assertEqual(self.session.state, "BRIDGE")
        self.session.send("RET", "PRESS", (0, 50))
        self.assertEqual(self.across_the_gap() % 2, 0)

    def test_a_loop_cut_through_the_marked_edge(self):
        self.session.click((self.LEFT, 50), ctrl=True)
        self.press_b(self.RIGHT, 50)
        self.assertEqual(self.session.state, "BRIDGE")
        self.session.send("RET", "PRESS", (0, 50))
        self.assertGreater(self.across_the_gap(), 0)

    def test_a_loop_cut_through_the_edge_next_to_it(self):
        self.session.click((self.LEFT, -50), ctrl=True)
        self.press_b(self.RIGHT, 50)
        self.assertEqual(self.session.state, "BRIDGE")
        self.session.send("RET", "PRESS", (0, 50))
        self.assertGreater(self.across_the_gap(), 0)

    def test_the_marked_edge_is_no_border_any_more(self):
        self.session.drag((self.LEFT, 50), (-20, 50), alt=True)
        self.assertEqual(len(self.session.bm.faces), 5)
        self.press_b(self.RIGHT, 50)                                # so this one is the first
        self.assertEqual(self.session.state, "IDLE")
        self.press_b(-20, 50)
        self.assertEqual(self.session.state, "BRIDGE")
        self.session.send("RET", "PRESS", (0, 50))
        self.across_the_gap()
