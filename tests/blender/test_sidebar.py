# SPDX-License-Identifier: GPL-3.0-or-later
"""The texts in the sidebar have room at its default width, so Blender doesn't cut them off."""
import types
import unittest
from unittest import mock

import blf
import bpy

import om3d_retopo_draw as addon
import scenes
from om3d_retopo_draw import conform

WIDTH = 224  # of a panel's content when the sidebar is 280 px wide, at Resolution Scale 1
SCALES = 1.0, 1.25, 1.5, 2.0
SPARE = 2.5  # Blender cuts a label off when it has 1.3 px to spare, and shows it with 3.7 (seen at scale 1.5)


def pixels(text):
    """The width of a text, at the scale where it needs the most room next to everything else."""
    widths = []
    for scale in SCALES:
        blf.size(0, 11 * scale)
        widths.append(blf.dimensions(0, text)[0] / scale)
    return max(widths)


class Layout:
    """Stands in for a panel's layout and shares out the width the way Blender does."""

    def __init__(self, kind="column", columns=1, factor=0.0, gap=0):
        self.kind, self.columns, self.factor, self.gap, self.parts = kind, columns, factor, gap, []

    def _add(self, *how):
        self.parts.append(Layout(*how))
        return self.parts[-1]

    def column(self, **_look):
        return self._add()

    def box(self):
        return self._add("box")

    def row(self, align=False):
        return self._add("row", None, 0.0, 0 if align else 8)

    def split(self, factor=0.5, align=False):
        return self._add("split", 2, factor, 0 if align else 8)

    def grid_flow(self, columns=2, **_look):
        return self._add("grid", columns, 0.0, 8)

    def separator(self):
        pass

    def label(self, text="", icon="NONE"):
        self.parts.append((text, pixels(text) + 20 * (icon != "NONE") + SPARE))

    def operator(self, idname, text=None, icon="NONE", **_look):
        if text is None:
            text = getattr(bpy.ops.om3d, idname.split(".")[1]).get_rna_type().name
        self.parts.append((text, pixels(text) + 20 * (icon != "NONE") + 5))

    def prop(self, data, name, text=None, **_look):
        prop = data.bl_rna.properties[name]
        text = prop.name if text is None else text
        # the name in front of a pointer field only gets about a quarter of the place
        self.parts.append((text, pixels(text) * 4 if prop.type == "POINTER" else pixels(text) + 20))

    def texts(self):
        return [text for part in self.parts
                for text in (part.texts() if isinstance(part, Layout) else [part[0]])]

    def cut_off(self, width):
        """The texts that don't fit when this part of the panel is so many pixels wide."""
        if self.kind == "box":
            width -= 10
        columns = self.columns or len(self.parts)
        width -= self.gap * (columns - 1)
        shares = [width / columns] * len(self.parts)
        if self.kind == "split":
            shares = [width * self.factor, width * (1.0 - self.factor)]
        out = []
        for part, share in zip(self.parts, shares):
            if isinstance(part, Layout):
                out += part.cut_off(share)
            elif part[1] > share:
                out.append(part[0])
        return out


class SidebarTest(unittest.TestCase):
    def drawn(self, panel):
        layout = Layout()
        panel.draw(types.SimpleNamespace(layout=layout), bpy.context)
        self.assertTrue(layout.parts)
        return layout

    def cut_off(self, panel):
        return self.drawn(panel).cut_off(WIDTH)

    def test_the_panel(self):
        s, wm = bpy.context.scene.om3d_topo, bpy.context.window_manager
        for s.extend_key in ("TAB", "ALT"):
            for wm.om3d_topo_running in (True, False):
                self.assertEqual(self.cut_off(addon.OM3D_PT_retopo_draw), [])

    def test_the_line_about_a_mesh_that_follows_another_reference(self):
        s = scenes.reset()
        body, boots = scenes.sphere("Body", sub=1), scenes.sphere("Boots", sub=1)
        retopo = scenes.mesh("Retopo", [(0, -1, 0)])
        conform.tag(retopo, body)
        fixed = ["This mesh follows", "Move to This Reference"]
        for s.reference, there in ((body, False), (boots, True)):
            panel = self.drawn(addon.OM3D_PT_retopo_draw)
            self.assertEqual([text in panel.texts() for text in fixed], [there, there])
            self.assertEqual(panel.cut_off(WIDTH), [])
        self.assertIn("Body", panel.texts())
        body.name = "SM_Character_Body_HighPoly_v012_final"
        self.assertEqual(self.cut_off(addon.OM3D_PT_retopo_draw), [body.name])  # and nothing else
        scenes.activate(body)
        self.assertNotIn("This mesh follows", self.drawn(addon.OM3D_PT_retopo_draw).texts())

    def test_the_note_about_the_old_version(self):
        with mock.patch.object(addon, "old_version", return_value="om3d_topo_draw"):
            self.assertEqual(self.cut_off(addon.OM3D_PT_retopo_old_version), [])
        bpy.app.timers.unregister(addon._take_over)
