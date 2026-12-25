# SPDX-License-Identifier: GPL-3.0-or-later
"""A reference with two layers close together: a helmet with a thin wall, a jacket over a shirt.

A straight line between two verts on the outside runs under it, and so does the middle of a quad. On a thin
wall that is soon nearer to the inside. What you make still has to stay on the outside, and look outwards.
When you work on the inside of the wall it has to stay there. And in a hollow the straight line runs in front of
the surface: then the nearest place is right, and the layer behind it isn't."""
import math
import unittest

import bmesh
import bpy
from mathutils import Matrix, Vector

import scenes
from om3d_retopo_draw import conform, surface
from test_drag import Session

GAP = 0.02      # between the two layers of a ball with a radius of 1 m


def ball(wall, gap=GAP):
    """Two balls in one mesh. wall: the inner one is the inside of the outer one, so it looks inwards."""
    outer, inner = scenes.sphere("Helmet", sub=5), scenes.sphere("Inside", radius=1.0 - gap, sub=5)
    if wall:
        inner.data.flip_normals()
    return joined(outer, inner)


def joined(first, *others):
    """One mesh of them all"""
    scenes.activate(first)
    for obj in others:
        obj.select_set(True)
    bpy.ops.object.join()
    return first


def bowl(wall=True):
    """The far half of that ball. You look at the inside of it, and without a wall at two layers that both look at
    you: a jacket with the shirt behind it, where the back is hollow."""
    ref = ball(wall)
    if not wall:
        ref.data.flip_normals()
    bm = bmesh.new()
    bm.from_mesh(ref.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y < 0.1], context="VERTS")
    bm.to_mesh(ref.data)
    bm.free()
    return ref


def strap(radius=1.05):
    """A narrow band around the ball, right on the center line and a bit off the surface"""
    n = 64
    turns = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
    corners = (-0.01, radius), (0.01, radius), (0.01, radius + 0.01), (-0.01, radius + 0.01)
    return scenes.mesh("Strap", [(x, r * c, r * s) for c, s in turns for x, r in corners],
                       [(4 * i + j, 4 * i + (j + 1) % 4, 4 * ((i + 1) % n) + (j + 1) % 4, 4 * ((i + 1) % n) + j)
                        for i in range(n) for j in range(4)])


def inside_out(ref):
    """All its faces show you their back. Blender doesn't tell, unless you look at Face Orientation."""
    ref.data.flip_normals()
    return ref


class LayersCase(unittest.TestCase):
    """On the outside of a helmet with a thin wall."""
    radius, looks = 1.0, 1.0        # of the layer to work on, and 1 when it looks outwards
    mirror = False

    def reference(self):
        return ball(wall=True)

    def setUp(self):
        self.s = scenes.reset()
        self.s.reference = self.reference()
        self.s.mirror = self.mirror
        self.session = Session()
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"}, self.session.reports)

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")

    def quad(self, left, right, bottom=-50, top=50):
        for xy in ((left, bottom), (right, bottom), (right, top), (left, top)):
            self.session.move(xy)
            if self.session.hover_vert is None:
                self.session.click(xy)
        self.session.click(((left + right) / 2, (bottom + top) / 2), shift=True)

    def assertOnTheLayer(self, verts, faces, mesh=None):
        """So many verts and faces, all on the layer you work on and looking the same way."""
        mesh = mesh or self.session.bm
        self.assertEqual((len(mesh.verts), len(mesh.faces)), (verts, faces))
        own = self.s.reference.matrix_world.inverted()  # there both layers are round, whatever the scale
        heights = [(own @ v.co).length for v in mesh.verts]
        self.assertEqual([round(h, 3) for h in heights if abs(h - self.radius) > GAP / 4], [])
        for f in mesh.faces:
            f.normal_update()
        turned = [f for f in mesh.faces if f.normal.dot(f.calc_center_median()) * self.looks < 0.0]
        self.assertEqual(len(turned), 0, "faces look the wrong way")


class ToolsTest(LayersCase):
    def test_a_quad(self):
        self.quad(-60, 60)
        self.assertOnTheLayer(4, 1)

    def test_extending_an_edge(self):
        self.quad(-60, 60)
        self.session.drag((60, 0), (150, 0), alt=True)
        self.assertOnTheLayer(6, 2)

    def test_a_quad_strip(self):
        self.s.strip_width = 90
        self.session.drag((-140, 0), (140, 0), steps=30, alt=True)
        self.assertOnTheLayer(8, 3)

    def test_an_inserted_loop(self):
        self.quad(-80, 80)
        self.session.click((0, 50), ctrl=True)
        self.assertOnTheLayer(6, 2)

    def test_an_edge_dropped_on_a_border(self):
        self.quad(-100, 100, -100, 0)
        self.quad(-20, 20, 40, 80)
        self.session.drag((0, 40), (0, 0), steps=8)
        self.assertOnTheLayer(8, 2)

    def test_relax(self):
        for left in (-90, 0):
            self.quad(left, left + 90, -90, 0)
            self.quad(left, left + 90, 0, 90)
        self.session.drag((5, 5), (15, 5), steps=8, shift=True)
        self.assertOnTheLayer(9, 4)

    def test_grid_fill(self):
        at = (-120, -60, 0, 60, 120)
        for i, left in enumerate(at[:-1]):
            for j, bottom in enumerate(at[:-1]):
                if not (0 < i < 3 and 0 < j < 3):
                    self.quad(left, at[i + 1], bottom, at[j + 1])
        self.session.move((30, -60))
        self.session.send("F", "PRESS", (30, -60))
        self.assertEqual(self.session.state, "GRID")
        self.session.send("RET")
        self.assertOnTheLayer(25, 16)

    def test_a_bridge(self):
        self.quad(-140, -100)
        self.quad(100, 140)
        for x in (-100, 100):
            self.session.move((x, 0))
            self.session.send("B", "PRESS", (x, 0))
        self.assertEqual(self.session.state, "BRIDGE")
        self.session.send("RET")
        self.assertOnTheLayer(10, 4)

    def test_a_pen_strip(self):
        self.session.send("D", "PRESS", (-140, 0))
        self.session.drag((-140, 0), (140, 0), steps=30)
        self.session.send("D", "RELEASE", (140, 0))
        self.assertEqual(self.session.state, "PEN_EDIT")
        while self.session.pen["segments"] > 3:
            self.session.send("WHEELDOWNMOUSE", ctrl=True)
        self.session.send("RET")
        self.assertOnTheLayer(8, 3)


class CenterLineTest(LayersCase):
    """With Mirror on, what you take past the center line ends on it. From 15 cm past it, the way straight back
    leads more than 1 cm under the outside, so the inside is nearer there."""
    mirror = True

    def assertOnTheLine(self, on_it, verts, faces):
        self.assertOnTheLayer(verts, faces)
        self.assertEqual(sum(abs(v.co.x) < 1e-4 for v in self.session.bm.verts), on_it)

    def test_extending_an_edge_past_it(self):
        for past in (10, 30, 60, 100):
            for keys in ({"alt": True}, {"alt": True, "ctrl": True}):
                with self.subTest(past=past, keys=keys):
                    self.quad(-120, -50)
                    self.session.drag((-50, 0), (past, 0), **keys)
                    self.assertOnTheLine(2, 6, 2)
                    self.tearDown()
                    self.setUp()

    def test_moving_an_edge_past_it(self):
        self.quad(-120, -50)
        self.session.drag((-50, 0), (60, 0))
        self.assertOnTheLine(2, 4, 1)

    def test_moving_a_vert_past_it(self):
        self.quad(-120, -50)
        self.session.drag((-50, 50), (60, 50))
        self.assertOnTheLine(1, 4, 1)

    def test_a_vert_on_it_slides_along_it(self):
        self.quad(-60, 0)
        self.session.drag((0, 50), (60, 80))
        self.assertOnTheLine(2, 4, 1)

    def test_a_strip_at_an_angle(self):
        self.s.strip_width = 90
        self.session.drag((-140, -100), (60, 100), steps=30, alt=True)
        self.assertOnTheLine(2, 6, 2)

    def test_a_pen_strip_at_an_angle(self):
        self.session.send("D", "PRESS", (-140, -100))
        self.session.drag((-140, -100), (60, 100), steps=30)
        self.session.send("D", "RELEASE", (60, 100))
        while self.session.pen["segments"] > 2:
            self.session.send("WHEELDOWNMOUSE", ctrl=True)
        self.session.send("RET")
        self.assertOnTheLine(2, 6, 2)


class ToolsOnAJacketTest(ToolsTest):
    """Over a shirt. Both look outwards."""

    def reference(self):
        return ball(wall=False)


class CenterLineOnAJacketTest(CenterLineTest):
    reference = ToolsOnAJacketTest.reference


class ToolsWithUnevenScaleTest(ToolsTest):
    """The helmet is scaled to twice its depth, and that isn't applied."""

    def reference(self):
        ref = ball(wall=True)
        ref.scale.y = 2.0
        bpy.context.view_layer.update()
        return ref


class CenterLineWithUnevenScaleTest(CenterLineTest):
    reference = ToolsWithUnevenScaleTest.reference


class ToolsOnTheInsideTest(ToolsTest):
    """On the inside of the helmet."""
    radius, looks = 1.0 - GAP, -1.0

    def reference(self):
        return bowl()


class CenterLineOnTheInsideTest(CenterLineTest):
    radius, looks = ToolsOnTheInsideTest.radius, ToolsOnTheInsideTest.looks
    reference = ToolsOnTheInsideTest.reference


class ToolsInAHollowTest(ToolsTest):
    """Two layers where the model is hollow. Both look at you."""
    radius, looks = 1.0 - GAP, -1.0

    def reference(self):
        return bowl(wall=False)


class CenterLineInAHollowTest(CenterLineTest):
    radius, looks = ToolsInAHollowTest.radius, ToolsInAHollowTest.looks
    reference = ToolsInAHollowTest.reference


class CenterLineUnderAStrapTest(LayersCase):
    """There's one more layer on the center line than next to it, in front and behind."""
    mirror = True

    def reference(self):
        return joined(ball(wall=True), strap())

    def test_extending_an_edge_past_it(self):
        self.quad(-120, -50)
        self.session.drag((-50, 0), (100, 0), alt=True)
        self.assertOnTheLayer(6, 2)


class CenterLineBehindANoseGuardTest(CenterLineUnderAStrapTest):
    """The same on the inside of the helmet, with the strap in front of the opening."""
    radius, looks = ToolsOnTheInsideTest.radius, ToolsOnTheInsideTest.looks

    def reference(self):
        return joined(bowl(), strap())


class CenterLineOfANeckTest(LayersCase):
    """With a shirt and a jacket on. Near its outline you're past the skin, so there are fewer layers than in the
    middle."""
    mirror, radius = True, 0.3

    def reference(self):
        return joined(*(scenes.sphere("Neck", radius=r, sub=5) for r in (0.3, 0.28, 0.26)))

    def test_extending_an_edge_past_it(self):
        self.quad(-50, -20, -15, 15)
        self.session.drag((-20, 0), (54, 0), alt=True)
        self.assertOnTheLayer(6, 2)


class ToolsOnAHelmetThatIsInsideOutTest(ToolsTest):
    looks = -1.0            # a new face looks the way of the reference

    def reference(self):
        return inside_out(ball(wall=True))


class ToolsInAHollowThatIsInsideOutTest(ToolsInAHollowTest):
    looks = 1.0

    def reference(self):
        return inside_out(bowl(wall=False))


class OtherToolsTest(LayersCase):
    """The same after one of Blender's own tools, which leaves its new verts under the surface."""

    def subdivide(self, cuts=1):
        for v in self.session.bm.verts:
            v.select = True
        self.session.bm.select_flush(True)
        bpy.ops.mesh.subdivide("EXEC_DEFAULT", True, number_cuts=cuts)
        bpy.context.view_layer.update()

    def test_keep_verts_on_surface(self):
        self.quad(-60, 60)
        self.subdivide()
        self.session.move((200, 200))
        self.assertOnTheLayer(9, 4)

    def test_live_conform(self):
        self.quad(-60, 60)
        self.session.stop()
        bpy.context.view_layer.update()
        conform._pass()
        self.subdivide()
        conform._pass()
        self.assertOnTheLayer(9, 4, bmesh.from_edit_mesh(bpy.context.object.data))

    # A quad of the first size has its middle 2 cm under the outside, so right on the inside of the wall. The others
    # have the middle of their edges there, or the verts at a quarter of them. With the last one, halfway to the next
    # vert is close enough to the inside as well.
    CHANCES = (27.9, 1), (39.8, 1), (39.8, 3), (46.0, 3), (40.06, 5)

    def test_new_verts_that_happen_to_be_on_the_other_layer_keep_verts_on_surface(self):
        for half, cuts in self.CHANCES:
            with self.subTest(half=half, cuts=cuts):
                self.quad(-half, half, -half, half)
                self.subdivide(cuts)
                self.session.move((200, 200))
                self.assertOnTheLayer((cuts + 2) ** 2, (cuts + 1) ** 2)
            self.tearDown()
            self.setUp()

    def test_new_verts_that_happen_to_be_on_the_other_layer_live_conform(self):
        for half, cuts in self.CHANCES:
            with self.subTest(half=half, cuts=cuts):
                self.quad(-half, half, -half, half)
                self.session.stop()
                bpy.context.view_layer.update()
                conform._pass()
                self.subdivide(cuts)
                conform._pass()
                self.assertOnTheLayer((cuts + 2) ** 2, (cuts + 1) ** 2, bmesh.from_edit_mesh(bpy.context.object.data))
            self.tearDown()
            self.setUp()


class OtherToolsOnAJacketTest(OtherToolsTest):
    reference = ToolsOnAJacketTest.reference


class OtherToolsOnTheInsideTest(OtherToolsTest):
    radius, looks = ToolsOnTheInsideTest.radius, ToolsOnTheInsideTest.looks
    reference = ToolsOnTheInsideTest.reference


class OtherToolsInAHollowTest(OtherToolsTest):
    radius, looks = ToolsInAHollowTest.radius, ToolsInAHollowTest.looks
    reference = ToolsInAHollowTest.reference


class OtherToolsOnAHelmetThatIsInsideOutTest(OtherToolsTest):
    looks = ToolsOnAHelmetThatIsInsideOutTest.looks
    reference = ToolsOnAHelmetThatIsInsideOutTest.reference


class RimTest(unittest.TestCase):
    """A vert on the rim of a blade is on both of its sides, so it doesn't tell which one is meant. Here it is a
    hair past the rim, seen from the side that you work on."""

    def test_next_to_a_vert_on_the_rim_the_nearest_side_is_right(self):
        s = scenes.reset()
        s.reference = blade = scenes.sphere("Blade", sub=5)
        blade.data.transform(Matrix.Diagonal((1.0, 0.01, 0.3, 1.0)))
        sf = surface.get(bpy.context, blade, fresh=True)
        for side in (-1.0, 1.0):
            for x in (-0.6, -0.2, 0.1, 0.5):
                rim = sf.snap(Vector((x, -side * 0.0004, 0.3 * (1.0 - x * x) ** 0.5)))
                face = sf.snap(Vector((x, side, rim.z - 0.2)))
                with self.subTest(side=side, x=x):
                    self.assertTrue(-0.001 < rim.y * side < 0.0 and face.y * side > 0.003, (rim, face))
                    self.assertGreater(sf.snap((rim + face) / 2, rim).y * side, 0.003)
