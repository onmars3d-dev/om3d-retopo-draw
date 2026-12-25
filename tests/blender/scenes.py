# SPDX-License-Identifier: GPL-3.0-or-later
"""Small scenes, and a Retopo Draw session that runs without a window.

Blender has no region data in background mode, so Session borrows the operator's own methods
and gets a stand-in viewport: a front view, orthographic, 1000 x 800 px, 200 px per metre,
with the world origin in the middle. Everything else (scene, meshes, handlers) is real.
"""
import math
import types

import bpy
from mathutils import Matrix, Vector

from om3d_retopo_draw import operator as op_mod

W, H, PX = 1000, 800, 200.0


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene.om3d_topo


def activate(obj):
    for o in bpy.context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


def mode(name):
    if bpy.context.object is not None and bpy.context.object.mode != name:
        bpy.ops.object.mode_set(mode=name)


def sphere(name, loc=(0, 0, 0), radius=1.0, sub=4):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=sub, radius=radius, location=loc)
    bpy.context.object.name = name
    return bpy.context.object


def uv_sphere(name, rings):
    """A unit sphere, rings x 2 rings faces. Built here because Blender's own puts its faces in
    another order on every run."""
    n = 2 * rings
    verts = [(0, 0, 1)]
    for i in range(1, rings):
        z, r = math.cos(math.pi * i / rings), math.sin(math.pi * i / rings)
        verts += [(r * math.cos(math.pi * j / rings), r * math.sin(math.pi * j / rings), z) for j in range(n)]
    verts.append((0, 0, -1))

    def at(i, j):
        return 0 if i == 0 else len(verts) - 1 if i == rings else 1 + (i - 1) * n + j % n
    faces = [tuple(dict.fromkeys((at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1))))
             for i in range(rings) for j in range(n)]
    return mesh(name, verts, faces)


def mesh(name, verts, faces=(), edges=()):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, list(edges), list(faces))
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return activate(obj)


class RETOPO_TEST_OT_running(bpy.types.Operator):
    """An operator that runs on once it is started, like the one of an add-on that shows your keys"""
    bl_idname = "retopo_test.running"
    bl_label = "Running"

    def execute(self, context):
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}


def run_operator():
    """An operator of another add-on starts, and is still running at the end of the test. reset() ends it."""
    if not hasattr(bpy.types, "RETOPO_TEST_OT_running"):
        bpy.utils.register_class(RETOPO_TEST_OT_running)
    bpy.ops.retopo_test.running()
    assert [op.bl_idname for op in bpy.context.window.modal_operators][:1] == ["RETOPO_TEST_OT_running"]


class Context:
    """bpy.context, with some members replaced."""

    def __init__(self, **members):
        self.__dict__.update(members)

    def __getattr__(self, name):
        return getattr(bpy.context, name)


def pixel(xy):
    """Where a point `xy` px from the middle of the viewport is in the region."""
    return Vector((W / 2 + xy[0], H / 2 + xy[1]))


def front_view():
    view = Matrix.Rotation(-1.5707963267948966, 4, "X")  # looking along +Y, Z up
    view.translation.z = -10.0
    # 500 m either way, what Blender makes of a Clip End of 1000 m
    window = Matrix.Diagonal((2 * PX / W, 2 * PX / H, -0.002, 1.0))
    return types.SimpleNamespace(is_perspective=False, view_perspective="ORTHO", view_matrix=view,
                                 perspective_matrix=window @ view, view_distance=10.0,
                                 view_rotation=view.to_quaternion().inverted(), lock_rotation=False)


def perspective_view(eye, target=(0, 0, 0)):
    """What a viewport sees from `eye` with Blender's 50 mm lens."""
    turn = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y")
    view = (Matrix.Translation(eye) @ turn.to_matrix().to_4x4()).inverted()
    near, far, half = 0.01, 1000.0, 0.72  # half: of the width that is in view 1 m away
    window = Matrix(((1 / half, 0, 0, 0), (0, W / H / half, 0, 0),
                     (0, 0, -(far + near) / (far - near), -2 * far * near / (far - near)), (0, 0, -1, 0)))
    return types.SimpleNamespace(is_perspective=True, view_perspective="PERSP", view_matrix=view,
                                 perspective_matrix=window @ view, view_distance=(Vector(eye) - Vector(target)).length,
                                 view_rotation=turn, lock_rotation=False)


def camera_view(clip_start=0.1, view_distance=10.0):
    """The same as front_view, seen through an orthographic camera (Numpad 0). Blender doesn't touch the
    view distance then, so that still is the one of the last view without the camera."""
    data = bpy.data.cameras.new("Camera")
    data.type, data.ortho_scale, data.clip_start = "ORTHO", W / PX, clip_start
    camera = bpy.data.objects.new("Camera", data)
    bpy.context.scene.collection.objects.link(camera)
    camera.location.y, camera.rotation_euler.x = -5.0, math.pi / 2
    bpy.context.view_layer.update()
    view = camera.matrix_world.inverted()
    window = camera.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=W, y=H)
    return types.SimpleNamespace(is_perspective=False, view_perspective="CAMERA", view_matrix=view,
                                 perspective_matrix=window @ view, view_distance=view_distance,
                                 view_rotation=camera.matrix_world.to_quaternion(), lock_rotation=False)


class WindowManager:
    """bpy.context.window_manager for a Session, which Blender doesn't take for a running operator."""
    windows = ()
    om3d_topo_running = property(lambda self: bpy.context.window_manager.om3d_topo_running,
                                 lambda self, on: setattr(bpy.context.window_manager, "om3d_topo_running", on))

    def modal_handler_add(self, op):
        pass


class Session(*op_mod.OM3D_OT_retopo_draw.__mro__[1:5]):
    """A running Retopo Draw session. send() plays one event, the way Blender does."""

    def __init__(self):
        self.reports = []
        region = types.SimpleNamespace(type="WINDOW", x=0, y=0, width=W, height=H, data=front_view())
        self.view = types.SimpleNamespace(type="VIEW_3D", regions=[region], tag_redraw=lambda: None,
                                          spaces=types.SimpleNamespace(active=None))
        self.ctx = Context(area=self.view, screen=types.SimpleNamespace(areas=[self.view]),
                           window_manager=WindowManager(), window=types.SimpleNamespace(modal_operators=[]))

    def report(self, kind, text):
        self.reports.append(text)

    def start(self):
        return self.invoke(self.ctx, self.event("MOUSEMOVE", "NOTHING", (0, 0)))

    def look(self, view):
        """Look at the scene another way, see front_view, perspective_view and camera_view."""
        self.region.data = self.rv3d = view

    @staticmethod
    def event(kind, value, xy, ctrl=False, shift=False, alt=False):
        return types.SimpleNamespace(type=kind, value=value, mouse_x=W / 2 + xy[0], mouse_y=H / 2 + xy[1],
                                     ctrl=ctrl, shift=shift, alt=alt)

    def send(self, kind, value="PRESS", xy=(0, 0), **keys):
        return self._modal(self.ctx, self.event(kind, value, xy, **keys))

    def move(self, xy, **keys):
        return self.send("MOUSEMOVE", "NOTHING", xy, **keys)

    def click(self, xy, **keys):
        self.move(xy, **keys)
        self.send("LEFTMOUSE", "PRESS", xy, **keys)
        return self.send("LEFTMOUSE", "RELEASE", xy, **keys)

    def drag(self, a, b, steps=6, **keys):
        self.move(a, **keys)
        self.send("LEFTMOUSE", "PRESS", a, **keys)
        for i in range(1, steps + 1):
            self.move((a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps), **keys)
        return self.send("LEFTMOUSE", "RELEASE", b, **keys)

    def stop(self):
        self._finish(self.ctx)


for _name, _value in vars(op_mod.OM3D_OT_retopo_draw).items():
    if isinstance(_value, (types.FunctionType, property)) and not _name.startswith("__"):
        setattr(Session, _name, _value)
Session.NAV_EVENTS, Session.MOVE_EVENTS = op_mod.NAV_EVENTS, op_mod.MOVE_EVENTS
