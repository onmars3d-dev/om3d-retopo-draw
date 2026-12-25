# SPDX-License-Identifier: GPL-3.0-or-later
"""A model with retopo all the way round: the tools work on what faces you, and leave what is
behind alone."""
import math
import random
import time
import unittest

import bmesh
import bpy
from mathutils import Vector

import scenes
from om3d_retopo_draw import conform, core, surface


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


class LimbCase(unittest.TestCase):
    """An upright arm or leg, with retopo all the way round it."""
    SIDES, ROUND = 12, 96  # of the retopo, and of the reference
    EXACT = 0.05           # how far a vert may be from its place in the ring: 1 is as far as the next one
    session = None

    def tearDown(self):
        if self.session is not None:
            self.session.stop()
        scenes.mode("OBJECT")

    @staticmethod
    def tube(sides, rings, x=0.0, turn=0.5):
        """(verts, faces) round an upright axis. rings: (height, radius)."""
        verts = [(x + r * math.sin(2 * math.pi * (i + turn) / sides), -r * math.cos(2 * math.pi * (i + turn) / sides), z)
                 for z, r in rings for i in range(sides)]
        faces = [(j * sides + i, j * sides + (i + 1) % sides, (j + 1) * sides + (i + 1) % sides, (j + 1) * sides + i)
                 for j in range(len(rings) - 1) for i in range(sides)]
        return verts, faces

    def start(self, slope, *rings, other=None, view=None, step=0.0, bulge=0.0, wall=None):
        """A limb of 1 m thick that is `slope` wider (or narrower) per metre up, with retopo between these
        heights. step: a ledge 10 cm up, where it is that much wider at once. bulge: like muscles. other: a
        second limb this far to the right. wall: it's hollow, a sleeve this thick."""
        if self.session is not None:
            self.tearDown()
        s = scenes.reset()
        self.radius = lambda z: 0.5 + slope * z + (step if z > 0.1 else 0.0) + bulge * math.sin(5 * z)
        limb = [(i / 20 - 1.5, self.radius(i / 20 - 1.5)) for i in range(61)]
        if step:
            limb = sorted(limb + [(0.1 + 1e-9, self.radius(0.11))])
        verts, faces = self.tube(self.ROUND, limb, turn=0.5 if self.ROUND == self.SIDES else 0.0)
        if other is not None:
            more, their_faces = self.tube(self.ROUND, [(-1.5, 0.5), (1.5, 0.5)], x=other, turn=0.0)
            faces += [[i + len(verts) for i in f] for f in their_faces]
            verts += more
        if wall is not None:
            more, inside = self.tube(self.ROUND, [(z, r - wall) for z, r in limb], turn=0.0)
            faces += [[i + len(verts) for i in reversed(f)] for f in inside]
            verts += more
        s.reference = scenes.mesh("Limb", verts, faces)
        verts, faces = [], []
        for heights in rings:
            more, new = self.tube(self.SIDES, [(z, self.radius(z)) for z in heights])
            faces += [[i + len(verts) for i in f] for f in new]
            verts += more
        retopo = scenes.mesh("Retopo", verts, faces)
        conform.tag(retopo, s.reference)
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        if view is not None:
            self.session.look(view)

    def ring(self, height):
        """The verts at this height, by the side of the limb they are on: {0..11: vert}. Side 0 is in front."""
        found = {}
        for v in self.session.bm.verts:
            if abs(v.co.z - height) < 0.004:
                side = math.atan2(v.co.x, -v.co.y) / (2 * math.pi) * self.SIDES - 0.5
                self.assertAlmostEqual(side, round(side), delta=self.EXACT)
                self.assertLess(self.session.surface.nearest(v.co)[1], 0.002)
                found.setdefault(round(side) % self.SIDES, []).append(v)
        self.assertTrue(all(len(verts) == 1 for verts in found.values()), found)
        return {side: verts[0] for side, verts in found.items()}

    def drag(self, a, b, button="LEFTMOUSE", **keys):
        """From one height to the other, in the middle of the view."""
        spots = [self.session._screen(Vector((0.0, -self.radius(z), z))) - scenes.pixel((0, 0)) for z in (a, b)]
        self.session.move(spots[0], **keys)
        self.session.send(button, "PRESS", spots[0], **keys)
        for i in range(1, 7):
            self.session.move(spots[0].lerp(spots[1], i / 6), **keys)
        self.session.send(button, "RELEASE", spots[1], **keys)


class LoopRoundALimbTest(LimbCase):
    """Dragged by the side you see, every vert of a loop stays on its own side and goes along with the mouse."""

    def test_extending_its_border(self):
        for slope in (0.0, -0.3, 0.3):
            for up in (0.1, 0.3, 0.6):
                with self.subTest(slope=slope, up=up):
                    self.start(slope, (-0.2, 0.0))
                    self.drag(0.0, up, ctrl=True, alt=True)
                    self.assertEqual(len(self.ring(up)), self.SIDES)
                    self.assertEqual(len(self.session.bm.verts), 3 * self.SIDES)
                    for f in self.session.bm.faces:
                        self.assertGreater(f.normal.dot(f.calc_center_median() * Vector((1, 1, 0))), 0.0)

    def test_moving_an_edge_loop(self):
        for slope in (0.0, -0.3, 0.3):
            for to in (-0.3, 0.15):
                with self.subTest(slope=slope, to=to):
                    self.start(slope, (-0.4, 0.0, 0.4))
                    self.drag(0.0, to, "MIDDLEMOUSE", ctrl=True, shift=True)
                    self.assertEqual([len(self.ring(z)) for z in (-0.4, to, 0.4)], [self.SIDES] * 3)

    def test_in_perspective(self):
        view = scenes.perspective_view((0.0, -4.0, 0.8))
        self.start(-0.3, (-0.4, 0.0), view=view)
        self.drag(0.0, 0.3, ctrl=True, alt=True)
        new = [v for v in self.session.bm.verts if v.co.z > 0.05]
        self.assertEqual([v.co.y < 0 for v in new].count(True), self.SIDES / 2)
        self.assertEqual(len(new), self.SIDES)

    def test_it_joins_the_next_part_all_the_way_round(self):
        """The last bit up to retopo that is there already. The ones at the back find theirs too."""
        for slope in (0.0, -0.3, 0.3):
            with self.subTest(slope=slope):
                self.start(slope, (-0.2, 0.0), (0.3, 0.5))
                self.drag(0.0, 0.28, ctrl=True, alt=True)
                self.assertEqual(len(self.session.bm.verts), 4 * self.SIDES)
                self.assertEqual(len(self.session.bm.faces), 3 * self.SIDES)
                self.assertTrue(all(len(v.link_edges) == 4 for v in self.ring(0.3).values()))

    def test_with_a_mirror_both_ends_stay_on_the_centre_line(self):
        self.start(-0.3, (-0.2, 0.0))
        self.session.stop()
        scenes.mode("OBJECT")
        verts, faces = self.tube(self.SIDES, [(z, self.radius(z)) for z in (-0.2, 0.0)], turn=0.0)
        half = [i for i, v in enumerate(verts) if v[0] > -1e-6]
        retopo = scenes.mesh("Half", [verts[i] for i in half],
                             [[half.index(i) for i in f] for f in faces if all(i in half for i in f)])
        s = bpy.context.scene.om3d_topo
        conform.tag(retopo, s.reference)
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        s.mirror = True
        front = min((e for e in self.session.bm.edges if e.is_boundary and all(v.co.z > -0.1 for v in e.verts)),
                    key=lambda e: sum(v.co.y for v in e.verts))
        x = sum(v.co.x for v in front.verts) / 2 * scenes.PX
        self.session.drag((x, 0), (x, 60), ctrl=True, alt=True)
        new = [v for v in self.session.bm.verts if v.co.z > 0.05]
        self.assertEqual(len(new), self.SIDES / 2 + 1)
        self.assertEqual(sorted(v.co.y < 0 for v in new if abs(v.co.x) < 1e-5), [False, True])
        self.assertTrue(all(abs(v.co.xy.length - self.radius(v.co.z)) < 0.01 for v in new))

    def test_a_limb_right_next_to_it_does_not_catch_any(self):
        """Two fingers. The one it's on gets thinner, so the other one is nearer to where a vert was."""
        self.start(-0.2, (-0.2, 0.0), other=1.02)
        self.drag(0.0, 0.6, ctrl=True, alt=True)
        self.assertEqual(len(self.ring(0.6)), self.SIDES)

    def test_over_a_ledge(self):
        """The top of a boot: from the leg down onto it, or up from it."""
        for step in (0.08, -0.08):
            for up in (0.3, 0.6):
                with self.subTest(step=step, up=up):
                    self.start(0.0, (-0.2, 0.0), step=step)
                    self.drag(0.0, up, ctrl=True, alt=True)
                    self.assertEqual(len(self.ring(up)), self.SIDES)

    def test_a_sleeve_is_drawn_on_from_the_outside(self):
        """The inside of the cloth is nearer than what the sleeve gets wider on the way."""
        for slope, bulge in ((0.3, 0.0), (-0.3, 0.0), (0.0, 0.1), (0.0, -0.1)):
            for wall in (0.03, 0.005):
                for up in (0.1, 0.3, 0.6):
                    with self.subTest(slope=slope, bulge=bulge, wall=wall, up=up):
                        self.start(slope, (-0.2, 0.0), bulge=bulge, wall=wall)
                        self.drag(0.0, up, ctrl=True, alt=True)
                        radii = [v.co.xy.length for v in self.ring(up).values()]
                        self.assertEqual(len(radii), self.SIDES)
                        self.assertGreater(min(radii), self.radius(up) - min(0.002, wall / 2))

    def test_past_the_end_of_the_limb_nothing_is_added(self):
        self.start(0.0, (1.3, 1.45))
        self.session.move((0, 290), ctrl=True, alt=True)
        self.session.send("LEFTMOUSE", "PRESS", (0, 290), ctrl=True, alt=True)
        self.session.move((0, 340), ctrl=True, alt=True)
        self.session.send("LEFTMOUSE", "RELEASE", (0, 340), ctrl=True, alt=True)
        self.assertEqual((len(self.session.bm.verts), len(self.session.bm.faces)), (2 * self.SIDES, self.SIDES))


class LoopRoundABoxTest(LimbCase):
    """The same with four hard corners, and a vert on each. Where the box gets wider they come off the
    corner a bit, on the side you see as well."""
    SIDES, ROUND, EXACT = 4, 4, 0.15

    def test_extending_its_border(self):
        for slope, step in ((0.0, 0.0), (-0.3, 0.0), (0.3, 0.0), (0.0, 0.08), (0.0, -0.08)):
            for up in (0.3, 0.6):
                with self.subTest(slope=slope, step=step, up=up):
                    self.start(slope, (-0.2, 0.0), step=step)
                    self.drag(0.0, up, ctrl=True, alt=True)
                    self.assertEqual(len(self.ring(up)), self.SIDES)


class DenseLimbTest(LimbCase):
    """A loop has a lot of verts, and on every mouse move each of them looks for something to snap to."""
    SIDES = 64

    def extend(self, rows):
        """Start to extend the upper border of a retopo with this many rows, each 2 cm high."""
        self.start(0.0, [-0.02 * i for i in range(rows, -1, -1)])
        self.session.move((0, 0), alt=True, ctrl=True)
        self.session.send("LEFTMOUSE", "PRESS", (0, 0), alt=True, ctrl=True)
        self.session.move((0, 20), alt=True, ctrl=True)
        self.assertEqual((self.session.state, len(self.session.ext["new"])), ("EXTEND", self.SIDES))

    def test_a_mouse_move_takes_no_longer_on_a_dense_mesh(self):
        def seconds(rows):
            self.extend(rows)
            best = float("inf")
            for i in range(4):
                start = time.perf_counter()
                self.session.move((0, 30 + i), alt=True, ctrl=True)
                best = min(best, time.perf_counter() - start)
            return best
        few = seconds(2)
        self.assertLess(seconds(60), few * 3)

    def test_nothing_in_reach_is_left_out(self):
        self.extend(10)
        reach, places = self.session.settings.weld_radius, random.Random(1)
        found = set()
        for _ in range(300):
            at = scenes.pixel((places.uniform(-120, 120), places.uniform(-60, 20)))

            def measured(verts, edges):
                return ([v for v, c in verts if (c - at).length <= reach],
                        [e for e, a, b in edges if core.segment_param(at, a, b)[0] <= reach])
            near = measured(*self.session._snap_near(at))
            self.assertEqual(near, measured(self.session.snap_verts, self.session.snap_edges))
            found.update(*near)
        self.assertGreater(len(found), 500)


class CameraViewTest(FarSideTest):
    """The same through an orthographic camera."""

    def setUp(self):
        super().setUp()
        self.session.look(scenes.camera_view(view_distance=1000.0))

    def test_you_draw_on_what_you_see_through_the_camera(self):
        """With a Clip Start of 5 m you look into the sphere, at the inside of its back."""
        corners = [(-60, -40), (60, -40), (60, 40), (-60, 40)]
        for clip_start, side in ((0.1, -1), (5.0, 1)):
            self.session.look(scenes.camera_view(clip_start))
            self.session.bm.clear()
            self.session._commit()
            for xy in corners:
                self.session.click(xy)
            self.session.click((0, 0), shift=True)
            dots = self.session.bm.verts
            self.assertEqual([tuple(round(c) for c in self.on_screen(v.co)) for v in dots], corners)
            self.assertTrue(all(self.depth(v.co) * side > 0.9 for v in dots), clip_start)
            self.assertEqual(len(self.session.bm.faces), 1)


class ThinPartTest(unittest.TestCase):
    """On a thin part the back is nearer than a flat face may dip under a curved surface."""

    VIEWS = {"front": scenes.front_view(), "above": scenes.perspective_view((0.5, -4.0, 1.5)),
             "side": scenes.perspective_view((-3.0, -3.0, 0.3))}
    session = None

    def tearDown(self):
        if self.session is not None:
            self.session.stop()
        scenes.mode("OBJECT")

    def new_scene(self):
        self.tearDown()
        scenes.reset()

    def start(self, reference, retopo):
        bpy.context.scene.om3d_topo.reference = reference
        conform.tag(scenes.activate(retopo), reference)
        self.session = scenes.Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)
        self.assertEqual(self.session.obj, retopo)

    @staticmethod
    def sheets(name, *sheets, columns=4, leaf=False):
        """Upright sheets, 1.6 m wide and 6 quads of 40 cm high. Each is (y, 1 or -1): a -1 faces the
        viewer. As a leaf they are curved, and meet in a sharp rim on both sides."""
        verts, faces = [], []
        for y, way in sheets:
            n, row = len(verts), columns + 1
            for j in range(7):
                for x in (2 * i / columns - 1 for i in range(row)):
                    verts.append((0.8 * x, y * (1 - x * x) if leaf else y, 0.4 * j - 1.2))
            quads = [(n + row * j + i, n + row * j + i + 1, n + row * (j + 1) + i + 1, n + row * (j + 1) + i)
                     for j in range(6) for i in range(columns)]
            faces += quads if way < 0 else [q[::-1] for q in quads]
        return scenes.mesh(name, verts, faces)

    def panel(self, thick):
        """A bit larger than the sheets: from above or the side you can see the back along its rim."""
        x, y, z = 1.0, thick / 2, 1.4
        verts = [(a * x, b * y, c * z) for b in (-1, 1) for c in (-1, 1) for a in (-1, 1)]
        return scenes.mesh("Panel", verts, [(0, 1, 3, 2), (5, 4, 6, 7), (4, 0, 2, 6), (1, 5, 7, 3), (2, 3, 7, 6),
                                            (4, 5, 1, 0)])

    def hovered(self):
        """What the mouse finds on a walk over the part: {kind: [where the first vert of it is]}."""
        found = {"vert": [], "edge": [], "face": [], "loop": [], "border": []}
        for x in range(-150, 151, 19):
            for y in range(-230, 231, 23):
                self.session.move((x, y))
                found["vert"].append(self.session.hover_vert)
                found["edge"].append(self.session.hover_edge)
                found["face"].append(self.session.hover_face)
                self.session.move((x, y), ctrl=True)
                found["loop"].append(self.session.hover_ring and self.session.hover_ring[0][0])
                self.session.move((x, y), alt=True)
                found["border"].append(self.session.ext_edge)
        return {kind: [(what if kind == "vert" else what.verts[0]).co.copy() for what in items if what is not None]
                for kind, items in found.items()}

    def test_the_mouse_takes_the_side_you_see(self):
        for thick in (0.08, 0.03):
            for order in ((-1, 1), (1, -1)):  # made first or last, that must not matter
                self.new_scene()
                self.start(self.panel(thick), self.sheets("Retopo", *((way * thick / 2, way) for way in order)))
                for name, view in self.VIEWS.items():
                    self.session.look(view)
                    for kind, spots in self.hovered().items():
                        self.assertTrue(spots, (kind, name))
                        behind = sum(co.y > 0 for co in spots)
                        self.assertEqual(behind, 0, f"{kind}, {name}, {thick} m: {behind} of {len(spots)}")

    def test_with_the_back_done_you_can_still_draw_the_front(self):
        self.new_scene()
        self.start(self.panel(0.08), self.sheets("Retopo", (0.04, 1)))
        for name, view in self.VIEWS.items():
            self.session.look(view)
            self.assertEqual({kind: len(found) for kind, found in self.hovered().items()},
                             {"vert": 0, "edge": 0, "face": 0, "loop": 0, "border": 0}, name)
        before = len(self.session.bm.verts)
        for xy in ((-60, -100), (40, -20), (10, 90)):
            self.session.click(xy)
        self.assertEqual(len(self.session.bm.verts), before + 3)

    def test_a_side_that_is_done_up_to_a_sharp_rim(self):
        """You can see its verts on the rim from the other side too."""
        for way in (-1, 1):
            self.new_scene()
            self.start(self.sheets("Leaf", (-0.06, -1), (0.06, 1), columns=64, leaf=True),
                       self.sheets("Retopo", (way * 0.06, way), leaf=True))
            count = len(self.hovered()["face"])
            self.assertTrue(count > 50 if way < 0 else count == 0, (way, count))

    def test_a_very_coarse_mesh(self):
        """A ball of 6 triangles. The surface is far in front of them, and seen from the side it even is
        in front of a corner."""
        self.new_scene()
        ring = [(math.cos(a), math.sin(a), 0) for a in (0, 2 * math.pi / 3, 4 * math.pi / 3)]
        self.start(scenes.sphere("High", sub=5),
                   scenes.mesh("Retopo", [*ring, (0, 0, 1), (0, 0, -1)],
                               [(0, 1, 3), (1, 2, 3), (2, 0, 3), (1, 0, 4), (2, 1, 4), (0, 2, 4)]))
        self.session.settings.fill_radius = 1500
        for turn in range(12):
            eye = Vector((4 * math.cos(turn / 2), 4 * math.sin(turn / 2), 1.5))
            self.session.look(scenes.perspective_view(eye))
            for f in self.session.bm.faces:
                f.normal_update()
                middle = f.calc_center_median()
                if (eye - middle).angle(f.normal) < math.radians(60):
                    self.session.mouse = self.session._screen(middle)
                    self.session._project_all()
                    self.assertEqual(self.session._pick_visible_face(self.session.proj), f, turn)

    def test_a_reference_with_some_faces_inside_out(self):
        """Common in CAD data. It makes no difference for what you can grab."""
        found = []
        for inside_out in (False, True):
            self.new_scene()
            reference = scenes.sphere("High", sub=5)
            if inside_out:
                bm = bmesh.new()
                bm.from_mesh(reference.data)
                bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f.index % 2])
                bm.to_mesh(reference.data)
                bm.free()
            self.start(reference, scenes.uv_sphere("Retopo", 10))
            found.append(self.hovered())
        self.assertGreater(len(found[0]["face"]), 50)
        self.assertEqual(*found)

    def test_a_mesh_that_lies_a_bit_under_the_surface(self):
        """Made by hand or by another tool. Its verts are out of reach, its edges and faces aren't."""
        self.new_scene()
        reference, retopo = scenes.sphere("High", sub=5), scenes.uv_sphere("Retopo", 10)
        retopo.scale = (0.94, 0.94, 0.94)
        bpy.context.view_layer.update()
        self.start(reference, retopo)
        found = self.hovered()
        self.assertGreater(len(found["edge"]), 150)
        self.assertGreater(len(found["face"]), 30)

    def test_of_two_layers_that_face_you_the_front_one_is_taken(self):
        """A jacket over a shirt."""
        for order in ((-0.02, 0.02), (0.02, -0.02)):
            self.new_scene()
            layers = [(y, -1) for y in order]
            self.start(self.sheets("Clothes", *layers), self.sheets("Retopo", *layers))
            self.session.look(self.VIEWS["front"])
            found = self.hovered()
            for kind in ("edge", "face"):
                self.assertTrue(found[kind])
                self.assertEqual(sum(co.y > 0 for co in found[kind]), 0, kind)

    def test_a_wall_thinner_than_the_faces_dip(self):
        """A tube with a wall of 6 mm. The retopo has 16 sides, so its flat faces cut the corner by 17 mm:
        from inside the tube you see the ones for the outside as well, right behind the others."""
        def tube(name, sides, rows):
            verts, faces = [], []
            for r, way in ((0.9, -1), (0.894, 1)):
                n = len(verts)
                turn = 2 * math.pi / sides
                verts += [(r * math.cos(turn * i), r * math.sin(turn * i), 2.4 * j / rows - 1.2)
                          for j in range(rows + 1) for i in range(sides)]
                for j in range(n, n + rows * sides, sides):
                    quads = [(j + i, j + (i + 1) % sides, j + sides + (i + 1) % sides, j + sides + i)
                             for i in range(sides)]
                    faces += quads if way < 0 else [q[::-1] for q in quads]
            return scenes.mesh(name, verts, faces)
        self.new_scene()
        self.start(tube("Tube", 128, 1), tube("Retopo", 16, 8))
        self.session.settings.fill_radius = 500  # so all of a face is in reach
        for view, outside in ((self.VIEWS["side"], True), (scenes.perspective_view((0, 0, 0), (0, -1, 0)), False)):
            self.session.look(view)
            found = self.hovered()
            for kind in ("edge", "face"):
                self.assertGreater(len(found[kind]), 10)
                self.assertEqual({co.xy.length > 0.897 for co in found[kind]}, {outside}, kind)
