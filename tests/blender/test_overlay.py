# SPDX-License-Identifier: GPL-3.0-or-later
"""The tint on retopo meshes outside Retopo Draw."""
import unittest

import bpy

import scenes
from om3d_retopo_draw import conform, overlay


class OverlayCase(unittest.TestCase):
    """A quad drawn on a reference that is turned and not at the world origin."""

    def setUp(self):
        self.s = scenes.reset()
        self.ref = scenes.mesh("High", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)])
        self.ref.location = (0.5, 0, 0)
        self.ref.rotation_euler = (1.5707963267948966, 0, 0.4)
        self.s.reference = self.ref
        bpy.context.view_layer.update()
        quad = [self.ref.matrix_world @ v for v in map(scenes.Vector, [(0.2, 0.1, 0), (0.5, 0.1, 0), (0.5, 0.4, 0), (0.2, 0.4, 0)])]
        self.retopo = scenes.mesh("Retopo", quad, [(0, 1, 2, 3)])
        conform.tag(self.retopo, self.ref)
        self.other = scenes.sphere("Other", (4, 0, 0))

    def tearDown(self):
        scenes.mode("OBJECT")

    def with_settings(self, obj, **settings):
        scenes.activate(obj)
        for name, value in settings.items():
            setattr(self.s, name, value)

    def assert_tint_covers_the_mesh(self):
        """The tint has the same corners as the mesh Blender shows, modifiers included."""
        dg = bpy.context.evaluated_depsgraph_get()
        me = self.retopo.evaluated_get(dg).to_mesh()
        shown = {tuple(round(c, 4) + 0.0 for c in self.retopo.matrix_world @ v.co) for v in me.vertices}
        g = overlay._build(self.retopo, self.s)
        tint = {tuple(round(c, 4) + 0.0 for c in p) for p in g.ov_tris + g.ghost_tris}
        self.assertEqual(tint, shown)
        self.assertEqual(len({tuple(p) for p in g.ov_edges + g.ghost_edges}), len(shown))


class MirroredHalfTest(OverlayCase):
    def test_it_is_still_drawn_after_clearing_the_reference(self):
        self.with_settings(self.retopo, mirror=True)
        self.s.reference = None
        self.assert_tint_covers_the_mesh()

    def test_it_follows_the_mesh_when_the_panel_is_set_up_for_another_one(self):
        self.with_settings(self.retopo, mirror=True)
        self.with_settings(self.other, reference=self.other, mirror_axis="Y")
        self.assert_tint_covers_the_mesh()
        self.with_settings(self.other, mirror=False)
        self.assert_tint_covers_the_mesh()

    def test_two_axes_switched_on_in_the_modifier(self):
        self.with_settings(self.retopo, mirror=True)
        self.retopo.modifiers["OM3D Mirror"].use_axis = (True, True, False)
        self.assert_tint_covers_the_mesh()


class OffsetTest(OverlayCase):
    def test_the_tint_sits_at_the_mesh_s_own_offset(self):
        self.with_settings(self.retopo, surface_offset=0.05)
        self.assert_tint_covers_the_mesh()
        self.with_settings(self.other, surface_offset=0.2)
        self.assert_tint_covers_the_mesh()
