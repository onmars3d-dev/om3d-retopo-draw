# SPDX-License-Identifier: GPL-3.0-or-later
"""Coming from 0.8.4 or older. Those have another extension id (om3d_topo_draw), so Blender keeps
them next to this version, with settings and operators that have the same names.

A small stand-in plays the old version. upgrade_from_zip.py does the same with the real zips.
"""
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

import addon_utils
import bmesh
import bpy

import om3d_retopo_draw as addon
import scenes
from om3d_retopo_draw import conform, overlay

OLD = "om3d_topo_draw"
SHARED = ("OM3D_OT_clear_dots", "OM3D_OT_conform_selected", "OM3D_OT_bridge_conform")
OLD_SOURCE = '''
import bpy
bl_info = {"name": "OM3D Retopo Draw", "blender": (4, 2, 0), "category": "Mesh"}

class OM3D_TopoSettings(bpy.types.PropertyGroup):
    reference: bpy.props.PointerProperty(type=bpy.types.Object)
    lock_reference: bpy.props.BoolProperty(default=True)
    live_conform: bpy.props.BoolProperty(default=True)
    overlay_outside: bpy.props.BoolProperty(default=True)
    mirror_axis: bpy.props.EnumProperty(items=[(c, c, "") for c in "XYZ"])

def operator(name):
    return type("OM3D_OT_" + name, (bpy.types.Operator,), {
        "bl_idname": "om3d." + name, "bl_label": name, "__module__": __name__})

classes = [OM3D_TopoSettings] + [operator(n) for n in ("topo_draw", "clear_dots", "conform_selected", "bridge_conform")]

def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.om3d_topo = bpy.props.PointerProperty(type=OM3D_TopoSettings)
    bpy.types.WindowManager.om3d_topo_running = bpy.props.BoolProperty(default=False)

def unregister():
    del bpy.types.WindowManager.om3d_topo_running
    del bpy.types.Scene.om3d_topo
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
'''


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        scenes.reset()
        self.ref = scenes.sphere("High")
        corners = ((-0.2, -0.2), (0.2, -0.2), (0.2, 0.2), (-0.2, 0.2))
        self.retopo = scenes.mesh("Low", [(x, -1.1, z) for x, z in corners], [(0, 1, 2, 3)])
        self.folder = tempfile.mkdtemp()
        with open(os.path.join(self.folder, OLD + ".py"), "w", encoding="utf-8") as fh:
            fh.write(OLD_SOURCE)
        sys.path.insert(0, self.folder)
        addon.unregister()

    def tearDown(self):
        scenes.mode("OBJECT")
        if self.old_is_on():
            addon_utils.disable(OLD, default_set=True)
        if addon.OM3D_PT_retopo_old_version.is_registered:
            addon.unregister()
        addon.register()
        sys.path.remove(self.folder)
        sys.modules.pop(OLD, None)
        shutil.rmtree(self.folder)

    # ------------------------------------------------------------ what the artist does
    def old_is_on(self):
        return OLD in bpy.context.preferences.addons

    def switch_on(self, *order):
        """Both versions, in this order. The first one gets the settings."""
        for which in order:
            if which == "old":
                self.assertIsNotNone(addon_utils.enable(OLD, default_set=True))
            else:
                addon.register()
            if which == order[0]:
                bpy.context.scene.om3d_topo.reference = self.ref
                bpy.context.scene.om3d_topo.mirror_axis = "Y"

    def switch_off_old_in_the_preferences(self):
        bpy.ops.preferences.addon_disable(module=OLD)  # an error in there comes out here
        self.timers()

    def click_the_button(self):
        self.assertEqual(bpy.ops.om3d.retopo_turn_off_old(), {"FINISHED"})

    def timers(self):
        """Blender runs its timers all the time, but not in background mode."""
        if bpy.app.timers.is_registered(addon._take_over) and addon._take_over() is None:
            bpy.app.timers.unregister(addon._take_over)

    def sidebar(self):
        """Draw this add-on's panels. Returns the texts and the operators in them."""
        layout = mock.MagicMock()
        for name in ("OM3D_PT_retopo_old_version", "OM3D_PT_retopo_draw"):
            panel = getattr(bpy.types, name, None)
            if panel is not None and panel.poll(bpy.context):
                panel.draw(types.SimpleNamespace(layout=layout), bpy.context)
        calls = [(name.split(".")[-1], args, kw) for name, args, kw in layout.mock_calls]
        return ([kw["text"] for name, _args, kw in calls if name == "label"],
                [args[0] for name, args, _kw in calls if name == "operator"])

    # ------------------------------------------------------------ what should come out
    def owners(self):
        """Which of the two add-ons the shared settings and operators belong to."""
        found = [getattr(bpy.types, name, None) for name in SHARED]
        found.append(type(getattr(bpy.context.scene, "om3d_topo", None)))
        return {getattr(c, "__module__", "").split(".")[0] for c in found}

    def assert_only_the_note_is_shown(self):
        self.assertEqual(self.sidebar(), (["The old Retopo Draw is still on"], ["om3d.retopo_turn_off_old"]))
        # what Blender puts at the top of a tab, above the long panel of the old version
        self.assertEqual(bpy.types.OM3D_PT_retopo_old_version.bl_options, {"HIDE_HEADER"})

    def assert_this_version_works(self):
        self.assertFalse(self.old_is_on())
        self.assertEqual(self.owners(), {"om3d_retopo_draw"})
        settings = bpy.context.scene.om3d_topo
        self.assertEqual((settings.reference, settings.mirror_axis), (self.ref, "Y"))
        self.assertIn("om3d.retopo_draw", self.sidebar()[1])
        self.assertNotIn("om3d.retopo_turn_off_old", self.sidebar()[1])
        self.assertEqual(bpy.app.handlers.depsgraph_update_post.count(conform.on_depsgraph), 1)
        self.assertEqual(bpy.types.VIEW3D_HT_header.draw._draw_funcs.count(overlay.header_button), 1)
        scenes.activate(self.retopo)
        scenes.mode("EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        self.assertEqual(bpy.ops.om3d.conform_selected(), {"FINISHED"})
        for v in bmesh.from_edit_mesh(self.retopo.data).verts:
            self.assertAlmostEqual(v.co.length, 1.0, 2)

    # ------------------------------------------------------------ tests
    def test_the_old_version_keeps_working_until_it_is_turned_off(self):
        self.switch_on("old", "new")
        self.timers()
        self.assertEqual(self.owners(), {OLD})
        self.assertIsNone(getattr(bpy.types, "OM3D_OT_retopo_draw", None))
        self.assert_only_the_note_is_shown()

    def test_turned_off_in_the_preferences(self):
        self.switch_on("old", "new")
        self.switch_off_old_in_the_preferences()
        self.assert_this_version_works()

    def test_turned_off_with_the_button(self):
        self.switch_on("old", "new")
        self.click_the_button()
        bpy.context.window_manager.om3d_topo_running = True  # already drawing
        self.timers()
        self.assertTrue(bpy.context.window_manager.om3d_topo_running)
        self.assert_this_version_works()

    def test_the_button_waits_for_a_session_of_the_old_version_to_end(self):
        self.switch_on("old", "new")
        bpy.context.window_manager.om3d_topo_running = True
        self.assertFalse(bpy.ops.om3d.retopo_turn_off_old.poll())
        bpy.context.window_manager.om3d_topo_running = False
        self.assertTrue(bpy.ops.om3d.retopo_turn_off_old.poll())

    def test_old_version_switched_on_later(self):
        for turn_off in (self.click_the_button, self.switch_off_old_in_the_preferences):
            with self.subTest(turn_off.__name__):
                self.switch_on("new", "old")
                session = scenes.Session()
                self.assertEqual(session.start(), {"CANCELLED"})
                self.assertEqual(session.reports, ["Turn off the old version of Retopo Draw first"])
                self.assert_only_the_note_is_shown()
                self.timers()
                self.assertEqual(self.owners(), {OLD})
                turn_off()
                self.assert_this_version_works()
                scenes.mode("OBJECT")
                addon.unregister()

    def test_old_version_switched_on_and_off_with_the_sidebar_closed(self):
        self.switch_on("new", "old")
        self.switch_off_old_in_the_preferences()
        self.sidebar()  # opened again
        self.timers()
        self.assert_this_version_works()

    def test_turning_this_one_off_leaves_the_old_version_alone(self):
        for order in (("old", "new"), ("new", "old")):
            with self.subTest(order):
                self.switch_on(*order)
                addon.unregister()
                self.assertFalse(bpy.app.timers.is_registered(addon._take_over))
                self.assertEqual(self.owners(), {OLD})
                bpy.ops.preferences.addon_disable(module=OLD)
