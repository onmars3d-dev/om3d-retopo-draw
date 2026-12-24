# SPDX-License-Identifier: GPL-3.0-or-later
"""Mirror and Surface Offset belong to the mesh they were made for, whatever the panel is set to for
the next one."""
import unittest

import bmesh
import bpy

import scenes
from om3d_retopo_draw import conform, mods, surface


class MirrorCase(unittest.TestCase):
    """A body whose surface is not the same left and right, with a retopo mesh that has seven dots on
    the centre line. Another retopo mesh stands next to it."""

    def setUp(self):
        self.s = scenes.reset()
        self.ref = scenes.sphere("Body")
        for v in self.ref.data.vertices:
            v.co *= 1.0 + 0.1 * v.co.x + 0.05 * v.co.z
        self.ref.data.update()
        bpy.context.view_layer.update()
        self.s.reference = self.ref
        self.s.mirror = True
        self.retopo = self.draw([(0, z) for z in range(-90, 91, 30)])
        self.other = scenes.mesh("Other_retopo", [(0, -1, 0)])
        conform.tag(self.other, self.ref)
        scenes.activate(self.retopo)

    def tearDown(self):
        scenes.mode("OBJECT")

    def draw(self, dots=()):
        session = scenes.Session()
        self.assertEqual(session.start(), {"RUNNING_MODAL"}, session.reports)
        for xy in dots:
            session.click(xy)
        session.stop()
        scenes.mode("OBJECT")
        return session.obj

    def set_up_panel_for_the_other(self, **settings):
        scenes.activate(self.other)
        for name, value in settings.items():
            setattr(self.s, name, value)
        scenes.activate(self.retopo)

    def panel(self):
        return self.s.mirror, self.s.mirror_axis, round(self.s.surface_offset, 4)

    def stack(self, obj=None):
        """(mirrored axes, offset) of a mesh, None for a modifier it doesn't have."""
        m, o = ((obj or self.retopo).modifiers.get(n) for n in (mods.MIRROR, mods.OFFSET))
        return (m and "".join(a for a, on in zip("XYZ", m.use_axis) if on)), (o and round(o.offset, 4))


class CentreLineTest(MirrorCase):
    def pull_away(self):
        """Pull all verts off the surface like another tool would, let Live Conform run, and return
        how far they are from the centre line."""
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        bpy.context.view_layer.update()
        bm = bmesh.from_edit_mesh(self.retopo.data)
        for v in bm.verts:
            v.co.y *= 1.2
        bmesh.update_edit_mesh(self.retopo.data)
        bpy.context.view_layer.update()
        conform._pass()
        sf = surface.get(bpy.context, self.ref)
        verts = bmesh.from_edit_mesh(self.retopo.data).verts
        self.assertEqual(len(verts), 7)
        self.assertLess(max(sf.nearest(v.co)[1] for v in verts), 0.001)
        return max(abs(v.co.x) for v in verts)

    def test_it_stays_on_the_plane_when_the_panel_s_mirror_is_off(self):
        self.set_up_panel_for_the_other(mirror=False)
        self.assertEqual(self.pull_away(), 0.0)

    def test_it_stays_on_the_plane_when_the_panel_has_another_axis(self):
        self.set_up_panel_for_the_other(mirror_axis="Z")
        self.assertEqual(self.pull_away(), 0.0)

    def test_a_mesh_without_mirror_has_none(self):
        self.s.mirror = False
        self.set_up_panel_for_the_other(mirror=True)
        self.assertGreater(self.pull_away(), 0.001)


class StartTest(MirrorCase):
    """Starting Retopo Draw on a mesh: does the panel go by the mesh, or the mesh by the panel?"""

    def test_the_panel_takes_over_what_the_mesh_has(self):
        self.s.mirror_axis = "Y"
        self.s.surface_offset = 0.02
        self.set_up_panel_for_the_other(mirror=False, mirror_axis="Z", surface_offset=0.0)
        self.draw()
        self.assertEqual(self.panel(), (True, "Y", 0.02))
        self.assertEqual(self.stack(), ("Y", 0.02))

    def test_also_when_the_mesh_has_neither(self):
        self.s.mirror = False
        self.set_up_panel_for_the_other(mirror=True, surface_offset=0.02)
        self.draw()
        self.assertEqual(self.panel()[::2], (False, 0.0))
        self.assertEqual(self.stack(), (None, None))
        self.assertEqual(self.stack(self.other), ("X", 0.02))

    def test_a_second_axis_you_switched_on_yourself_stays_on(self):
        self.retopo.modifiers[mods.MIRROR].use_axis = (True, True, False)
        self.set_up_panel_for_the_other(mirror=False)
        self.draw()
        self.assertEqual((self.panel()[:2], self.stack()), ((True, "X"), ("XY", None)))

    def test_a_new_mesh_gets_what_the_panel_says(self):
        self.s.mirror_axis = "Y"
        self.s.surface_offset = 0.02
        scenes.activate(self.ref)
        new = self.draw()
        self.assertNotIn(new, (self.retopo, self.other))
        self.assertEqual((self.panel(), self.stack(new)), ((True, "Y", 0.02), ("Y", 0.02)))


class OneSettingTest(MirrorCase):
    """A change in the panel with the mesh active: only what you change, changes."""

    def test_the_offset_does_not_take_the_mirror_away(self):
        self.set_up_panel_for_the_other(mirror=False)
        self.s.surface_offset = 0.02
        self.assertEqual(self.stack(), ("X", 0.02))

    def test_the_mirror_does_not_take_the_offset_away(self):
        self.s.surface_offset = 0.02
        self.set_up_panel_for_the_other(surface_offset=0.0, mirror_axis="Z")
        self.assertEqual(self.stack(), ("X", 0.02))
        self.s.mirror_axis = "Y"
        self.assertEqual(self.stack(), ("Y", 0.02))

    def test_the_axis_counts_for_nothing_while_the_panel_s_mirror_is_off(self):
        self.set_up_panel_for_the_other(mirror=False)
        self.s.mirror_axis = "Y"
        self.assertEqual(self.stack(), ("X", None))

    def test_switched_off_here_they_go(self):
        self.s.surface_offset = 0.02
        self.s.mirror = False
        self.assertEqual(self.stack(), (None, 0.02))
        self.s.surface_offset = 0.0
        self.assertEqual(self.stack(), (None, None))

    def test_no_reference_at_all_is_no_reason_to_remove_them(self):
        self.s.surface_offset = 0.02
        self.s.reference = None
        bpy.data.objects.remove(self.ref)
        self.s.mirror_axis = "Y"
        self.s.surface_offset = 0.03
        self.assertNotIn(None, self.stack())
