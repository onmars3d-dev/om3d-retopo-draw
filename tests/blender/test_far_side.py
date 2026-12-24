# SPDX-License-Identifier: GPL-3.0-or-later
"""A model with retopo all the way round, seen in an orthographic front view: the tools work on
what faces you, and leave what is behind alone."""
import unittest

import bpy
from mathutils import Vector

import scenes
from om3d_retopo_draw import conform, surface


class RayTest(unittest.TestCase):
    def test_a_ray_that_is_a_hair_off_an_axis_meets_the_front(self):
        """An orthographic view turned with the numpad has rays like this. They slipped between two faces."""
        scenes.reset()
        surf = surface.get(bpy.context, scenes.sphere("High", sub=5))
        for off in (-9e-8, -4e-8, 4e-8, 9e-8):
            direction = Vector((off, 1.0, off))
            for i in range(-150, 151):
                for aim in (Vector((i / 200, 0.0, 0.0)), Vector((0.0, 0.0, i / 200))):
                    hit = surf.ray(aim - direction * 10.0, direction)
                    self.assertIsNotNone(hit, (off, aim))
                    self.assertLess(hit.y, 0.0, (off, aim))

    def test_a_reference_that_gets_its_size_from_its_parent(self):
        """Like an FBX import: a small mesh under an Empty with a large scale."""
        scenes.reset()
        ref = scenes.sphere("High", radius=0.005)
        ref.parent = bpy.data.objects.new("Import", None)
        bpy.context.scene.collection.objects.link(ref.parent)
        ref.parent.scale = (1000.0, 1000.0, 1000.0)
        bpy.context.view_layer.update()
        surf = surface.get(bpy.context, ref)
        eye = Vector((0.3, -500.0, 0.2))
        hit = surf.ray(eye, Vector((0.0, 1.0, 0.0)))
        self.assertLess(hit.y, -4.9)
        self.assertTrue(surf.visible(hit, eye, 0.01))
        self.assertFalse(surf.visible(Vector((0.3, -hit.y, 0.2)), eye, 0.01))


class FarSideTest(unittest.TestCase):
    def setUp(self):
        s = scenes.reset()
        s.reference = scenes.sphere("High", sub=5)
        self.retopo = scenes.uv_sphere("Retopo", 10)
        self.retopo.rotation_euler.z = 0.1  # so nothing is exactly behind something in front
        conform.tag(self.retopo, s.reference)
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.far = [v for v in self.session.bm.verts if self.depth(v.co) > 0.3]
        self.near = [v for v in self.session.bm.verts if self.depth(v.co) < -0.3]

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def depth(self, co):
        """Behind the middle of the sphere is positive."""
        return (self.retopo.matrix_world @ co).y

    def on_screen(self, co):
        """From the middle of the viewport, in px."""
        world = self.retopo.matrix_world @ co
        return world.x * scenes.PX, world.z * scenes.PX

    def test_the_mouse_always_meets_the_front_of_the_reference(self):
        """Also exactly on an edge of it, which is where a symmetrical model has its centre lines."""
        for i in range(-150, 151):
            for xy in ((i, 0), (0, i), (i, i / 3)):
                hit = self.session._ray_ref(scenes.pixel(xy))
                self.assertIsNotNone(hit, xy)
                self.assertLess(hit.y, 0.0, xy)
                self.assertAlmostEqual(hit.x * scenes.PX, xy[0], 3)
                self.assertAlmostEqual(hit.z * scenes.PX, xy[1], 3)

    def test_the_mouse_finds_nothing_on_the_far_side(self):
        for v in self.far:
            self.session.move(self.on_screen(v.co))
            hovered = self.session.hover_vert
            self.assertTrue(hovered is None or self.depth(hovered.co) < 0.0)

    def test_the_mouse_still_finds_everything_in_front(self):
        for v in self.near:
            self.session.move(self.on_screen(v.co))
            self.assertEqual(self.session.hover_vert, v)

    def test_a_hidden_face_does_not_block_the_one_in_front(self):
        self.session.settings.pick_radius = 4  # so the edges around a face don't get in the way
        for f in self.session.bm.faces:
            middle = f.calc_center_median()
            if self.depth(middle) < -0.5:
                self.session.move(self.on_screen(middle))
                self.assertEqual(self.session.hover_face, f)

    def test_a_hidden_edge_does_not_block_the_one_in_front(self):
        for e in self.session.bm.edges:
            middle = (e.verts[0].co + e.verts[1].co) / 2
            if self.depth(middle) < -0.5:
                self.session.move(self.on_screen(middle))
                self.assertEqual(self.session.hover_edge, e)

    def test_dragging_to_delete_takes_the_faces_in_front(self):
        front = {f for f in self.session.bm.faces if self.depth(f.calc_center_median()) < 0.0}
        behind = len(self.session.bm.faces) - len(front)
        row = sorted((f for f in front if abs(self.on_screen(f.calc_center_median())[1] - 31) < 5),
                     key=lambda f: f.calc_center_median().x)[2:-2]
        spots = [self.on_screen(f.calc_center_median()) for f in row]
        self.assertGreater(len(row), 3)
        edge = (row[0].verts[0].co + row[0].verts[1].co) / 2
        self.session.move(self.on_screen(edge), ctrl=True, shift=True)
        self.session.send("LEFTMOUSE", "PRESS", self.on_screen(edge), ctrl=True, shift=True)
        for xy in spots[:1] + spots:  # the first move only starts the drag
            self.session.move(xy, ctrl=True, shift=True)
        self.session.send("LEFTMOUSE", "RELEASE", spots[-1], ctrl=True, shift=True)
        self.assertFalse(any(f.is_valid for f in row))
        left = [f for f in self.session.bm.faces if self.depth(f.calc_center_median()) > 0.0]
        self.assertEqual(len(left), behind)

    def test_relax_leaves_the_far_side_alone(self):
        before = [v.co.copy() for v in self.far]
        front = [v.co.copy() for v in self.near]
        self.session.settings.relax_radius = 300
        self.session.drag((-60, 0), (60, 20), shift=True)
        self.assertNotEqual([v.co for v in self.near], front)
        self.assertEqual([v.co for v in self.far], before)

    def test_a_dragged_vert_does_not_join_the_far_side(self):
        self.session.settings.snap_edges = False
        count = len(self.session.bm.verts)
        spots = {v: self.on_screen(v.co) for v in self.near}
        behind = min(self.far, key=lambda v: sum(c * c for c in self.on_screen(v.co)))
        target = self.on_screen(behind.co)
        moved = min(spots, key=lambda v: (spots[v][0] - target[0]) ** 2 + (spots[v][1] - target[1]) ** 2)
        self.session.drag(spots[moved], target)
        self.assertEqual(len(self.session.bm.verts), count)
        self.assertLess(self.depth(moved.co), 0.0)
        for have, want in zip(self.on_screen(moved.co), target):
            self.assertAlmostEqual(have, want, 0)
