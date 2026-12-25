# SPDX-License-Identifier: GPL-3.0-or-later
"""Starting, running and ending a Retopo Draw session."""
import types
import unittest

import bpy

import scenes


class SessionCase(unittest.TestCase):
    def setUp(self):
        self.s = scenes.reset()
        self.ref = scenes.sphere("High")
        self.s.reference = self.ref
        self.session = scenes.Session()

    def tearDown(self):
        self.session.stop()
        scenes.mode("OBJECT")


class DrawingTest(SessionCase):
    def test_four_dots_and_a_fill_make_a_quad_on_the_surface(self):
        self.assertEqual(self.session.start(), {"RUNNING_MODAL"})
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            self.session.click(xy)
        self.session.click((0, 0), shift=True)
        bm = self.session.bm
        self.assertEqual((len(bm.verts), len(bm.faces)), (4, 1))
        self.assertTrue(all(abs(v.co.length - 1.0) < 0.02 for v in bm.verts))


class ViewportGoneTest(SessionCase):
    def test_a_click_after_switching_workspace_ends_the_mode_and_adds_nothing(self):
        self.session.start()
        self.session.click((0, 0))
        self.session.ctx.screen = types.SimpleNamespace(
            areas=[types.SimpleNamespace(type="IMAGE_EDITOR")])
        result = self.session.send("LEFTMOUSE", "PRESS", (120, 0))
        self.assertEqual(result, {"FINISHED"})
        self.assertFalse(self.session.ctx.window_manager.om3d_topo_running)
        self.assertEqual(len(self.session.bm.verts), 1)
        self.assertIn("ended", "".join(self.session.reports))

    def test_the_status_bar_text_is_removed_from_the_workspace_the_mode_started_in(self):
        texts = {}

        def workspace(name):
            return types.SimpleNamespace(status_text_set=lambda text: texts.__setitem__(name, text))
        self.session.ctx.workspace = workspace("Layout")
        self.session.start()
        self.assertTrue(texts["Layout"])
        self.session.ctx.workspace = workspace("UV Editing")
        self.session.ctx.screen = types.SimpleNamespace(areas=[])
        self.session.move((0, 0))
        self.assertIsNone(texts["Layout"])


class MaximizedTest(SessionCase):
    """Ctrl+Space. All that is in the viewport moves to another area then, on a screen of its own."""

    def setUp(self):
        super().setUp()
        self.window = bpy.context.window_manager.windows[0]
        # the mode starts in Blender's own viewport and stays in it, on the real screen
        self.session.view.spaces.active = self.viewport().spaces.active
        self.session.start()
        del self.session.ctx.screen

    def tearDown(self):
        if self.window.screen.show_fullscreen:
            self.toggle()
        with bpy.context.temp_override(window=self.window):
            super().tearDown()

    def viewport(self):
        return next(a for a in self.window.screen.areas if a.type == "VIEW_3D")

    def move(self):
        """Move the mouse, somewhere outside: without a real window there's no view in the viewport."""
        with bpy.context.temp_override(window=self.window):
            return self.session.move((9000, 0))

    def toggle(self):
        area = self.viewport()
        with bpy.context.temp_override(window=self.window, area=area, region=area.regions[-1]):
            self.assertEqual(bpy.ops.screen.screen_full_area(), {"FINISHED"})

    def test_the_mode_goes_on_in_it_and_after_it(self):
        area = self.viewport()
        for maximized in (True, False):
            with self.subTest(maximized=maximized):
                texts = []      # Blender empties the status bar
                self.session.workspace = types.SimpleNamespace(status_text_set=texts.append)
                self.toggle()
                self.assertEqual(self.window.screen.show_fullscreen, maximized)
                self.assertEqual(self.viewport() != area, maximized)
                self.assertEqual(self.move(), {"PASS_THROUGH"})
                self.assertTrue(bpy.context.window_manager.om3d_topo_running)
                self.assertEqual(self.session.area, self.viewport())
                self.assertEqual(len(texts), 1)

    def test_another_viewport_does_not_take_over(self):
        gone = self.viewport()
        other = next(a for a in self.window.screen.areas if a != gone)
        gone.type, other.type = "IMAGE_EDITOR", "VIEW_3D"
        self.assertEqual(self.move(), {"FINISHED"})
        self.assertIn("ended", "".join(self.session.reports))


class StripWidthTest(SessionCase):
    """Alt+wheel makes no undo step, so Ctrl+Z has to leave the width alone. When it goes back over a step
    with the whole file, Blender brings back the scene as it was in the one before."""

    def setUp(self):
        super().setUp()
        self.session.start()
        self.session.click((0, 100))

    def wheel(self):
        for _ in range(5):
            self.session.send("WHEELUPMOUSE", xy=(0, 0), alt=True)

    def strip_and_back(self, width):
        def state():
            bm = self.session.bm
            return bpy.context.scene.om3d_topo.strip_width, len(bm.verts), len(bm.faces)
        self.session.drag((40, 0), (160, 0), alt=True)
        self.assertEqual(state(), (width, 7, 2))
        bpy.ops.ed.undo()
        self.assertEqual(state(), (width, 1, 0))
        bpy.ops.ed.redo()
        self.assertEqual(state(), (width, 7, 2))
        bpy.ops.ed.undo()

    def test_after_something_new_was_made(self):
        self.wheel()
        bpy.data.images.new("Made by something else", 4, 4)
        self.strip_and_back(71)
        bpy.context.scene.om3d_topo.strip_width = 55    # the slider in the sidebar
        bpy.data.images.new("Another one", 4, 4)
        self.strip_and_back(55)

    def test_after_going_back_over_mirror(self):
        """Blender 5.3 also keeps the whole file when a modifier was added."""
        bpy.ops.wm.context_set_value("EXEC_DEFAULT", True, data_path="scene.om3d_topo.mirror", value="True")
        bpy.ops.ed.undo()
        bpy.ops.ed.redo()
        self.wheel()
        self.strip_and_back(71)


class ClearDotsTest(unittest.TestCase):
    def test_only_on_a_retopo_mesh(self):
        s = scenes.reset()
        s.reference = scenes.sphere("High")
        guide = scenes.mesh("Points of a scan", [(0, 0, 0), (1, 0, 0)])
        self.assertFalse(bpy.ops.om3d.clear_dots.poll())
        guide["om3d_retopo"] = True
        self.assertTrue(bpy.ops.om3d.clear_dots.poll())
        bpy.ops.om3d.clear_dots()
        self.assertEqual(len(guide.data.vertices), 0)
        s.reference = guide
        self.assertFalse(bpy.ops.om3d.clear_dots.poll())
