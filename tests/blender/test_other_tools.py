# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep Verts on Surface: what Blender's own tools leave off the reference while the mode is on goes back onto it."""
import bpy

import scenes
from test_session import SessionCase


class KeepOnSurfaceTest(SessionCase):
    def setUp(self):
        super().setUp()
        self.session.start()
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            self.session.click(xy)
        self.session.click((0, 0), shift=True)
        self.assertEqual(self.off(), [])

    def off(self):
        """The verts that aren't on the sphere."""
        return [v.index for v in self.session.bm.verts if abs(v.co.length - 1.0) > 0.01]

    def grab(self, index, y):
        """G, with one of Blender's tools."""
        for v in self.session.bm.verts:
            v.select = v.index == index
        bpy.ops.transform.translate(value=(0, y, 0))
        bpy.context.view_layer.update()

    def test_a_vert_that_was_moved_off_it_goes_back(self):
        self.grab(1, -0.5)
        self.assertEqual(self.off(), [1])
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_an_add_on_that_shows_your_keys_does_not_switch_it_off(self):
        self.session.ctx.window = bpy.context.window
        scenes.run_operator()
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.assertEqual(self.off(), [])

    def test_with_the_option_off_it_stays_where_it_is(self):
        self.session.settings.snap_foreign = False
        self.grab(1, -0.5)
        self.session.move((0, 0))
        self.assertEqual(self.off(), [1])
