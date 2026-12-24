# SPDX-License-Identifier: GPL-3.0-or-later
"""The upgrade from 0.8.4 with the real zips. test_upgrade.py covers the details.

    blender -b --factory-startup --python-exit-code 1 --python tests/blender/upgrade_from_zip.py --
        <0.8.4 zip> <new zip> old-first|new-first

Installs both in that order and restarts them the way Blender does at startup. Then it turns the
old version off in the Preferences, on again, and off with the button in the sidebar. The new
version has to work each time, and read a file saved with the first one. It installs into Blender's
user folder, so point BLENDER_USER_RESOURCES at an empty one. Stops with an error when something
goes wrong.
"""
import contextlib
import io
import os
import sys

import addon_utils
import bmesh
import bpy

OLD, NEW = "bl_ext.user_default.om3d_topo_draw", "bl_ext.user_default.om3d_retopo_draw"
SHARED = ("OM3D_OT_clear_dots", "OM3D_OT_conform_selected", "OM3D_OT_bridge_conform")


def step(label, do, *args):
    """Do it, and allow no error in the console."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        do(*args)
    errors = [line for line in out.getvalue().splitlines() if "Error" in line or "Traceback" in line]
    assert not errors, (label, errors)
    print("ok", label)
    return out.getvalue()


def install(path):
    bpy.ops.extensions.package_install_files(filepath=path, repo="user_default", enable_on_install=True)


def restart():
    """What Blender does when it closes, and then at the next start: every add-on in the
    order of the Preferences."""
    order = [m for m in bpy.context.preferences.addons.keys() if m in (OLD, NEW)]
    for module in order:
        addon_utils.disable(module)
    for module in order:
        addon_utils.enable(module)


def timers():
    """Blender runs its timers all the time, but not in background mode."""
    take_over = sys.modules[NEW]._take_over
    if bpy.app.timers.is_registered(take_over) and take_over() is None:
        bpy.app.timers.unregister(take_over)


def owners():
    """Which of the two add-ons the shared settings and operators belong to."""
    found = [getattr(bpy.types, name) for name in SHARED] + [type(bpy.context.scene.om3d_topo)]
    return {".".join(c.__module__.split(".")[:3]) for c in found}


def old_is_in_use():
    timers()
    assert owners() == {OLD}, owners()
    assert bpy.types.OM3D_PT_retopo_old_version.poll(bpy.context)
    assert not hasattr(bpy.types, "OM3D_OT_retopo_draw")


def new_works():
    timers()
    assert owners() == {NEW}, owners()
    assert not bpy.types.OM3D_PT_retopo_old_version.poll(bpy.context)
    assert bpy.types.OM3D_PT_retopo_draw.poll(bpy.context)
    settings = bpy.context.scene.om3d_topo
    assert (settings.reference, settings.surface_offset) == (high, 0.25), "the settings are gone"
    bpy.context.view_layer.objects.active = low
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(low.data)
    for v in bm.verts:
        v.co *= 1.5
        v.select_set(True)
    bmesh.update_edit_mesh(low.data)
    assert bpy.ops.om3d.conform_selected() == {"FINISHED"}
    assert all(0.98 < v.co.length < 1.01 for v in bmesh.from_edit_mesh(low.data).verts), "not on the reference"
    bpy.ops.object.mode_set(mode="OBJECT")


def saved_file_keeps_its_settings():
    bpy.ops.wm.open_mainfile(filepath=saved)
    settings = bpy.context.scene.om3d_topo
    assert (settings.reference.name, settings.surface_offset) == ("High", 0.25), "the settings are gone"


old_zip, new_zip, order = sys.argv[sys.argv.index("--") + 1:]
saved = os.path.join(bpy.app.tempdir, "upgrade.blend")
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=1.0)
high = bpy.context.object
high.name = "High"
bpy.ops.mesh.primitive_plane_add(size=0.4, location=(0, 0, 0))
low = bpy.context.object
low.data.transform(low.matrix_world.Translation((0, 0, 1.1)))

for i, path in enumerate((old_zip, new_zip) if order == "old-first" else (new_zip, old_zip)):
    printed = step("install %s" % ("the old version" if path == old_zip else "the new version"), install, path)
    if i == 0:
        bpy.context.scene.om3d_topo.reference = high
        bpy.context.scene.om3d_topo.surface_offset = 0.25
        bpy.ops.wm.save_as_mainfile(filepath=saved)
    elif order == "old-first":
        assert "registered before" not in printed, "the new version took names from the old one"
step("the note is shown, the old version works", old_is_in_use) if order == "old-first" else None
step("restart Blender", restart)
step("the note is shown, the old version works", old_is_in_use)
step("turn the old version off in the Preferences", lambda: bpy.ops.preferences.addon_disable(module=OLD))
step("the new version works", new_works)
step("turn the old version on again", lambda: bpy.ops.preferences.addon_enable(module=OLD))
step("turn it off with the button", lambda: bpy.ops.om3d.retopo_turn_off_old())
step("the new version works", new_works)
step("turn the new version off and on", lambda: (addon_utils.disable(NEW), addon_utils.enable(NEW)))
step("the new version works", new_works)
step("open the file saved with the first version", saved_file_keeps_its_settings)
print("UPGRADE OK", order, bpy.app.version_string)
