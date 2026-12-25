# SPDX-License-Identifier: GPL-3.0-or-later
"""What is around the drawing: Blender's own panels and gizmos in the viewport, Quad View, the
status bar, and an undo that reads the whole file state again."""
import math
import types
import unittest
from unittest import mock

import blf
import bpy

import scenes
from om3d_retopo_draw import draw
from test_session import SessionCase


class ViewportCase(SessionCase):
    def setUp(self):
        super().setUp()
        self.texts = []
        self.session.ctx.workspace = types.SimpleNamespace(status_text_set=self.texts.append)

    def verts(self):
        return len(self.session.bm.verts)

    def region(self, kind, x, y, width, height):
        region = types.SimpleNamespace(type=kind, x=x, y=y, width=width, height=height,
                                       data=scenes.front_view() if kind == "WINDOW" else None)
        self.session.view.regions.append(region)
        return region


class LastOperationPanelTest(ViewportCase):
    def test_a_click_on_it_goes_to_blender(self):
        self.session.start()
        self.region("HUD", 460, 380, 160, 25)
        self.assertEqual(self.session.send("LEFTMOUSE", "PRESS", (0, 0)), {"PASS_THROUGH"})
        self.assertEqual(self.session.send("LEFTMOUSE", "RELEASE", (0, 0)), {"PASS_THROUGH"})
        self.assertEqual(self.verts(), 0)
        self.session.click((0, 60))
        self.assertEqual(self.verts(), 1)


class NavigationGizmoTest(ViewportCase):
    BALL, ZOOM, PERSPECTIVE = (450, 350), (478, 295), (478, 205)   # with the default size, no sidebar

    def setUp(self):
        super().setUp()
        self.space = types.SimpleNamespace(show_gizmo=True, show_gizmo_navigate=True)
        self.session.view.spaces.active = self.space
        self.session.start()

    def goes_to_blender(self, xy):
        result = self.session.send("LEFTMOUSE", "PRESS", xy)
        self.session.send("LEFTMOUSE", "RELEASE", xy)
        return result == {"PASS_THROUGH"}

    def test_the_ball_and_the_buttons_under_it_work(self):
        for where in (self.BALL, (450 + 38, 350), self.ZOOM, self.PERSPECTIVE):
            self.assertTrue(self.goes_to_blender(where), where)
        for where in ((450 - 45, 350), (450, 295), (478, 185), (478, 160)):
            self.assertFalse(self.goes_to_blender(where), where)

    def test_it_sits_next_to_the_sidebar_and_under_the_headers(self):
        self.region("HEADER", 0, 774, 1000, 26)
        self.region("TOOL_HEADER", 0, 748, 1000, 26)
        self.region("TOOLS", 0, 0, 56, 748)
        self.region("UI", 720, 0, 280, 748)
        for x, y in (self.BALL, self.ZOOM, self.PERSPECTIVE):
            self.assertTrue(self.goes_to_blender((x - 280, y - 52)))
            self.assertFalse(self.goes_to_blender((x - 380, y - 52)))

    def test_only_what_is_shown(self):
        self.session.region.data.lock_rotation = True     # Quad View: no camera and perspective buttons
        self.assertTrue(self.goes_to_blender(self.ZOOM))
        self.assertFalse(self.goes_to_blender(self.PERSPECTIVE))
        self.space.show_gizmo_navigate = False
        self.assertFalse(self.goes_to_blender(self.BALL))
        self.assertFalse(self.goes_to_blender(self.ZOOM))


class PreviewCase(ViewportCase):
    def setUp(self):
        super().setUp()
        self.session.start()

    def pen(self):
        ring = [(80 * math.cos(math.radians(a)), 80 * math.sin(math.radians(a))) for a in range(0, 360, 10)]
        self.session.send("D", "PRESS", ring[0])
        self.session.send("LEFTMOUSE", "PRESS", ring[0])
        for xy in ring:
            self.session.move(xy)
        self.session.send("LEFTMOUSE", "RELEASE", ring[-1])
        self.session.send("D", "RELEASE", ring[-1])
        self.assertEqual(self.session.state, "PEN_EDIT")

    def grid_fill(self):
        self.pen()
        self.session.send("RET", "PRESS", (0, 0))
        self.session.click((0, 0), shift=True)
        self.assertEqual(self.session.state, "GRID")


class PreviewTest(PreviewCase):
    """You go from a preview to Blender's panels, and back."""
    PANEL = (400, 0)

    def setUp(self):
        super().setUp()
        self.region("UI", 720, 0, 280, 748)

    def test_the_mouse_works_there(self):
        for preview in (self.pen, self.grid_fill):
            with self.subTest(preview.__name__):
                preview()
                before = self.session.state, self.verts()
                for event in (("MOUSEMOVE", "NOTHING"), ("LEFTMOUSE", "PRESS"), ("LEFTMOUSE", "RELEASE"),
                              ("RIGHTMOUSE", "PRESS"), ("RIGHTMOUSE", "RELEASE")):
                    self.assertEqual(self.session.send(*event, self.PANEL), {"PASS_THROUGH"}, event)
                self.assertEqual(self.session.send("WHEELUPMOUSE", "PRESS", self.PANEL, ctrl=True), {"PASS_THROUGH"})
                self.assertEqual((self.session.state, self.verts()), before)
                self.session.send("RET", "PRESS", self.PANEL)       # keys are for the preview
                self.assertEqual(self.session.state, "IDLE")
                self.assertGreater(self.verts(), before[1])

    def test_what_it_builds_on_is_gone(self):
        self.grid_fill()
        self.assertEqual(bpy.ops.ed.undo(), {"FINISHED"})           # Edit > Undo
        self.session.send("WHEELUPMOUSE", "PRESS", (0, 0), ctrl=True)
        self.assertEqual((self.session.state, self.session.preview_lines), ("IDLE", None))
        self.session.click((0, 0))
        self.assertEqual(self.verts(), 1)

    def test_mirror_was_switched(self):
        """A pen loop over the center line isn't what you want any more."""
        for name, value in (("mirror", True), ("mirror_axis", "Z")):
            with self.subTest(name):
                self.pen()
                setattr(self.s, name, value)
                self.session.move(self.PANEL)
                self.assertEqual((self.session.state, self.session.preview_lines), ("IDLE", None))
                self.assertIn("Mirror", self.session.reports.pop())


class AltNavigationTest(PreviewCase):
    """In the Industry Compatible keymap you turn the view with Alt and the left mouse button, and zoom with Alt
    and the right one. For that the extend key can be Tab."""

    def goes_to_blender(self, button, xy, **keys):
        self.session.move(xy, **keys)
        results = [self.session.send(button, value, xy, **keys) for value in ("PRESS", "RELEASE")]
        return results == [{"PASS_THROUGH"}] * 2 and self.session.ctx.window_manager.om3d_topo_running

    def test_with_tab_as_extend_key(self):
        self.s.extend_key = "TAB"
        self.session.click((0, 0))
        for where in ((0, 0), (60, 0)):                             # on a vert, and next to it
            for button in ("LEFTMOUSE", "RIGHTMOUSE"):
                self.assertTrue(self.goes_to_blender(button, where, alt=True), (button, where))
        self.assertEqual(self.verts(), 1)

    def test_during_a_preview(self):
        self.s.extend_key = "TAB"
        for preview in (self.pen, self.grid_fill):
            preview()
            state = self.session.state
            for button in ("LEFTMOUSE", "RIGHTMOUSE"):
                self.assertTrue(self.goes_to_blender(button, (80, 0), alt=True), (button, state))
            self.assertEqual(self.session.state, state)
            self.session.send("ESC", "PRESS", (0, 0))

    def test_alt_during_a_drag_changes_nothing(self):
        self.s.extend_key = "TAB"
        self.session.click((0, 0))
        self.session.send("LEFTMOUSE", "PRESS", (0, 0))
        self.session.move((60, 0), alt=True)
        self.session.send("LEFTMOUSE", "RELEASE", (60, 0), alt=True)
        self.assertEqual(self.session.state, "IDLE")
        self.assertAlmostEqual(self.session.bm.verts[:][0].co.x, 0.3, places=2)

    def test_only_a_plain_right_click_ends_the_mode(self):
        for key in ("ALT", "TAB"):
            self.s.extend_key = key
            for held in ("shift", "ctrl", "alt"):                   # Shift: the 3D cursor
                self.assertTrue(self.goes_to_blender("RIGHTMOUSE", (0, 0), **{held: True}), (key, held))
        self.assertEqual(self.session.send("RIGHTMOUSE", "PRESS", (0, 0)), {"FINISHED"})


class QuadViewTest(ViewportCase):
    def test_a_dot_lands_under_the_mouse_in_every_view(self):
        self.session.start()
        self.region("WINDOW", 1000, 0, scenes.W, scenes.H)
        self.session.click((60, 40))
        self.session.click((1000 + 60, 80))
        self.session.click((60, 120))
        self.assertEqual([[round(c, 2) for c in (v.co.x, v.co.z)] for v in self.session.bm.verts],
                         [[0.3, 0.2], [0.3, 0.4], [0.3, 0.6]])

    def test_a_drag_stays_in_the_view_it_started_in(self):
        self.session.start()
        self.region("WINDOW", 1000, 0, scenes.W, scenes.H)
        self.session.click((0, 0))
        self.session.send("LEFTMOUSE", "PRESS", (0, 0))
        self.session.move((100, 0))
        self.session.move((600, 0))      # over the second view, past the edge of the reference
        vert, = self.session.bm.verts
        self.assertAlmostEqual(vert.co.x, 0.5, places=2)
        self.session.send("LEFTMOUSE", "RELEASE", (600, 0))

    def test_a_preview_goes_along(self):
        self.session.start()
        self.region("WINDOW", 1000, 0, scenes.W, scenes.H)
        self.session.send("D", "PRESS", (-100, 0))
        self.session.drag((-100, 0), (100, 0))
        self.assertEqual(self.session.state, "PEN_EDIT")
        ends = self.session.pen["ctrl"]
        self.session.drag((1000 + 100, 0), (1000 + 100, 60))        # the same place in the second view
        self.assertAlmostEqual(ends[-1].z, 0.3, places=2)

    def test_a_view_that_was_closed_is_not_used_again(self):
        self.session.start()
        self.session.click((0, 0))
        gone = self.session.view.regions.pop()
        self.region("WINDOW", 0, 0, scenes.W, scenes.H)
        for name in list(vars(gone)):    # reading a region Blender has freed can crash it
            delattr(gone, name)
        self.session.click((60, 0))
        self.assertEqual(self.verts(), 2)


class StatusBarTest(ViewportCase):
    def test_it_names_the_extend_key_that_is_set(self):
        self.session.start()
        self.assertIn("Alt+drag: extend", self.texts[-1])
        self.s.extend_key = "TAB"
        self.session.move((10, 0))
        self.assertIn("Tab+drag: extend", self.texts[-1])

    def test_it_comes_back_after_a_tool_of_blender(self):
        self.session.start()
        self.texts.clear()
        self.assertEqual(self.session.send("R", "PRESS", (0, 0), ctrl=True), {"PASS_THROUGH"})
        self.session.send("TIMER", "NOTHING", (0, 0))
        self.assertEqual(self.texts, [])     # the tool shows its own keys, and keeps the mouse moves until it's done
        self.session.move((10, 0))
        self.assertEqual(len(self.texts), 1)
        self.assertIn("LMB: dot / move", self.texts[0])

    def test_it_shows_next_to_an_add_on_that_shows_your_keys(self):
        self.session.ctx.window = bpy.context.window
        scenes.run_operator()
        self.session.start()
        self.assertEqual(len(self.texts), 1)
        self.session.send("R", "PRESS", (0, 0), ctrl=True)
        self.session.move((10, 0))
        self.assertEqual(len(self.texts), 2)

    def test_moving_the_mouse_does_not_write_it_again(self):
        self.session.start()
        self.texts.clear()
        for x in range(5):
            self.session.move((x, 0))
        self.session.click((0, 0))
        self.assertEqual(self.texts, [])


class Texts:
    """Stands in for blf and keeps what is drawn: the size, the left and right end and the height of each text."""
    SHADOW = blf.SHADOW
    dimensions = staticmethod(blf.dimensions)

    def __init__(self):
        self.drawn = {}

    def size(self, font, size):
        self.now = size
        blf.size(font, size)

    def position(self, _font, x, y, _z):
        self.x, self.y = x, y

    def draw(self, font, text):
        self.drawn[text] = self.now, self.x, self.x + blf.dimensions(font, text)[0], self.y

    def look(self, *_):
        pass

    enable = disable = shadow = color = look


class ModeLabelTest(unittest.TestCase):
    TITLE = "RETOPO DRAW MODE"
    HINT = "DELETE EDGE LOOP (12 edges): click   LMB drag: delete faces   MMB drag: move loop"
    PEN = ("PEN LOOP: 24 segments, 2 rings, outside   Ctrl/Shift/Alt+Wheel: segments/rings/width   C: side   "
           "drag points, Ctrl+LMB add, Ctrl+Shift+LMB remove   Enter: bake   Esc: cancel")

    def label(self, scale, width=1600, hint=HINT):
        """The two texts and the corners of the box behind them, in a view that is `width` pixels wide."""
        texts, box = Texts(), []
        with mock.patch.object(draw, "blf", texts), mock.patch.object(draw, "_tris", lambda corners, _color: box.extend(corners)):
            draw._draw_label(hint, scale, 0, width, 1000)
        return texts.drawn, box

    def test_it_is_as_big_as_the_interface(self):
        for scale, title, hint in ((1.0, 18, 12), (1.5, 27, 18), (2.0, 36, 24)):
            texts, _box = self.label(scale)
            self.assertEqual((texts[self.TITLE][0], texts[self.HINT][0]), (title, hint), scale)

    def test_a_line_that_is_too_long_gets_smaller_and_leaves_the_navigation_gizmo_free(self):
        for hint, width, scale in ((self.HINT, 1100, 2.0), (self.PEN, 1600, 1.5), (self.PEN, 2000, 2.0)):
            texts, box = self.label(scale, width, hint)
            self.assertEqual(texts[self.TITLE][0], 18 * scale)
            self.assertTrue(12 < texts[hint][0] < 12 * scale, (width, texts[hint]))
            self.assertLess(max(x for x, _y, _z in box), width - 95 * scale)  # 100, but letters come in whole pixels

    def test_in_a_small_view_it_is_as_big_as_at_scale_1(self):
        texts, _box = self.label(2.0, 600)
        self.assertEqual((texts[self.TITLE][0], texts[self.HINT][0]), (18, 12))

    def test_the_title_stays_the_same_whatever_the_hint_says(self):
        for width in (600, 750, 900, 1100, 1600):
            sizes = {self.label(2.0, width, hint)[0][self.TITLE] for hint in ("", "MOVE EDGE LOOP", self.HINT, self.PEN)}
            self.assertEqual(len(sizes), 1, (width, sizes))

    def test_the_box_goes_around_both_lines(self):
        for scale in (1.0, 1.5, 2.0):
            for hint in (self.HINT, ""):
                texts, box = self.label(scale, hint=hint)
                xs, ys = [x for x, _y, _z in box], [y for _x, y, _z in box]
                for size, left, right, y in (drawn for text, drawn in texts.items() if text):
                    self.assertTrue(min(xs) < left and right < max(xs), (scale, hint, left, right))
                    self.assertTrue(min(ys) < y and y + size * 0.75 < max(ys), (scale, hint, y))
                self.assertLess(max(ys), 1000)


class HintTest(ViewportCase):
    def test_one_edge_and_one_face_are_counted_as_one(self):
        self.session.start()
        for xy in ((-60, -60), (60, -60), (60, 60), (-60, 60)):
            self.session.click(xy)
        self.session.click((0, 0), shift=True)
        self.session.move((0, 60), ctrl=True, shift=True)      # the border of a single quad
        hints = [self.session.hint]
        self.session.move((0, 60), ctrl=True, alt=True)
        hints.append(self.session.hint)
        self.session.drag((60, 0), (150, 0), alt=True)         # a second quad, so the edge between them is a loop of one
        self.session.move((60, 0), ctrl=True, shift=True)
        hints.append(self.session.hint)
        for hint in hints:
            self.assertRegex(hint, r"\b\d+ (edge|face)s?\b")
            self.assertNotRegex(hint, r"\b1 (edges|faces)\b")


class UndoOverNewDataTest(ViewportCase):
    """Separate, or another add-on that makes something, puts a step in Blender's undo list that
    holds the whole file. Going back over it replaces every object."""

    def test_the_session_goes_on_with_the_same_mesh(self):
        self.session.start()
        self.session.click((0, 0))
        bpy.data.images.new("Made by something else", 4, 4)
        self.session.click((60, 0))
        name = self.session.obj.name
        bpy.ops.ed.undo()
        self.assertEqual(self.session.move((0, 60)), {"PASS_THROUGH"})
        self.assertTrue(self.session.ctx.window_manager.om3d_topo_running)
        self.assertEqual((self.session.obj.name, self.verts()), (name, 1))
        self.assertEqual(self.session.settings, bpy.context.scene.om3d_topo)
        self.session.click((0, 60))
        self.assertEqual(self.verts(), 2)

    def test_it_ends_when_the_mesh_is_gone(self):
        bpy.ops.ed.undo_push(message="before")
        self.session.start()
        name = self.session.obj.name
        while name in bpy.data.objects:
            self.assertEqual(bpy.ops.ed.undo(), {"FINISHED"})
        self.assertEqual(self.session.move((0, 0)), {"FINISHED"})
        self.assertFalse(self.session.ctx.window_manager.om3d_topo_running)
