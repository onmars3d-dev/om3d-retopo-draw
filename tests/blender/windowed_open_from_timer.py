# SPDX-License-Identifier: GPL-3.0-or-later
"""A timer that opens a file and goes on changing things, the way a script sent from outside does.
Blender has no window in its context until the timer returns.

This needs a real window, so it isn't part of run_blender_tests.py (test_no_window.py covers the
same without one). It opens Blender for about three seconds:

    blender --factory-startup --no-window-focus --python tests/blender/windowed_open_from_timer.py

Exits 0 when nothing was printed and Live Conform works afterwards, 1 otherwise.
"""
import io
import os
import shutil
import sys
import traceback

import bmesh
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]

import om3d_retopo_draw
import scenes
from om3d_retopo_draw import conform

PATH = os.path.join(bpy.app.tempdir, "open_from_timer.blend")
problems, printed, screen = [], io.StringIO(), sys.stdout


def check(what, ok):
    print("%s %s" % ("ok  " if ok else "FAIL", what), file=screen, flush=True)
    if not ok:
        problems.append(what)


def snapping():
    ts = bpy.context.scene.tool_settings
    return ts.use_snap, set(ts.snap_elements)


def vert():
    return next(iter(bmesh.from_edit_mesh(bpy.data.objects["Retopo"].data).verts))


def save_a_file():
    """A retopo mesh in Edit Mode, next to its reference."""
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    scenes.sphere("Other", (4, 0, 0), sub=1)
    bpy.context.scene.om3d_topo.reference = scenes.sphere("High")
    conform.tag(scenes.mesh("Retopo", [(0, -1, 0)]), bpy.data.objects["High"])
    scenes.mode("EDIT")
    bpy.ops.wm.save_as_mainfile(filepath=PATH)


def start_a_session():
    win = bpy.context.window
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    with bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == "WINDOW")):
        bpy.ops.om3d.retopo_draw("INVOKE_DEFAULT")
    check("a session is running", bpy.context.window_manager.om3d_topo_running)


def open_it_and_change_things():
    bpy.ops.wm.open_mainfile(filepath=PATH)
    check("there is no window at this point", bpy.context.window is None)
    check("the session has ended", not bpy.context.window_manager.om3d_topo_running)
    s = bpy.context.scene.om3d_topo
    for _ in range(3):
        bpy.data.objects["Other"].location.z += 1
        bpy.context.view_layer.update()
    s.live_conform = False
    s.live_conform = True
    bpy.data.objects.new("Added", None)
    bpy.context.view_layer.update()


def pull_the_vert():
    check("there is a window again", bpy.context.window is not None)
    check("snapping is on for the mesh in Edit Mode", snapping() == (True, {"FACE_NEAREST"}))
    vert().co.y = -1.3
    bmesh.update_edit_mesh(bpy.data.objects["Retopo"].data)


def see_it_back_on_the_surface():
    check("Live Conform put the vert back", abs(vert().co.y + 1.0) < 0.02)
    bpy.ops.object.mode_set(mode="OBJECT")


def see_snapping_handed_back():
    check("the user's own snapping is back", snapping()[0] is False)
    check("nothing was printed", "Traceback" not in printed.getvalue())


STEPS = [save_a_file, start_a_session, open_it_and_change_things, pull_the_vert, see_it_back_on_the_surface,
         see_snapping_handed_back]


def run():
    try:
        STEPS.pop(0)()
    except Exception:
        check(traceback.format_exc(), False)
        STEPS.clear()
    if STEPS:
        return 0.5
    print(printed.getvalue()[-1500:], file=screen, flush=True)
    shutil.rmtree(bpy.app.tempdir, ignore_errors=True)
    os._exit(1 if problems else 0)  # a normal exit replaces the user's Recover Last Session file


bpy.context.preferences.view.show_splash = False
om3d_retopo_draw.register()
sys.stdout = sys.stderr = printed
bpy.app.timers.register(run, first_interval=0.5, persistent=True)
