# SPDX-License-Identifier: GPL-3.0-or-later
"""Live Conform: keep a retopo mesh on the reference while editing in plain Edit Mode.

Two halves work together:
- While you drag with G / R / S, Blender's own snapping (Face Nearest, each vert
  on its own, never onto the mesh itself) keeps verts on the reference live.
- After any other tool (inset, extrude, loop cut, bevel, bridge...), the verts it
  left off the surface are snapped onto it. No undo step is pushed, so Ctrl+Z
  takes back the tool and the conform together.

Only meshes Retopo Draw has worked on (tagged RETOPO_TAG) are touched, so editing
any other mesh in the scene is left alone.
"""
import bmesh
import itertools
import json

import bpy
from . import core
from . import mods
from . import surface
from . import ties

from .ties import is_retopo, reference_of, tag

SNAP_KEYS = ("use_snap", "snap_elements", "use_snap_self", "use_snap_edit", "use_snap_nonedit",
             "use_snap_selectable", "use_snap_translate", "use_snap_rotate", "use_snap_scale",
             "use_snap_project")
SNAP_PROP = "om3d_snap_saved"  # scene: the user's own snapping settings while we override them

_state = {
    "baseline": {},      # object name -> where its verts are that may stay off the surface, see key()
    "baseline_ref": {},  # object name -> session_uid of the reference with that surface
    "pulled": {},        # mesh and reference -> where verts were before they went onto the surface, see pulled()
    "restored": set(),   # where all verts are in the undo step that Ctrl+Z went back to, until the baseline is made
    "edit_obj": None,    # name of the object in Edit Mode at the last update
    "snap_saved": {},    # scene uid -> the user's own snapping settings there, restored when conform lets go
    "running": {},       # operator that is running -> when it showed up, or None, see _tool_at_work
    "busy": False,
}


# ---------------------------------------------------------------- helpers
def _settings(context):
    return getattr(context.scene, "om3d_topo", None)


def _edited(context):
    """The object in Edit Mode, or None. This is what context.edit_object gives, but that one
    doesn't exist without a window: in a script or timer that has just opened a file."""
    obj = context.view_layer.objects.active
    return obj if obj is not None and obj.mode == "EDIT" else None


def _topo_running(context):
    return bool(getattr(context.window_manager, "om3d_topo_running", False))


def _running(context):
    """All operators that are running, by address."""
    return [op.as_pointer() for win in context.window_manager.windows for op in win.modal_operators]


def _tool_at_work(context):
    """Is a tool of Blender or of another add-on busy with the mesh (a G drag, an inset)? Not every operator
    that runs is one: the one of an add-on that shows your keys on screen runs all the time, and only
    listens. A tool showed up in Edit Mode, and nothing else has finished since. Once something has, that
    operator is a listener for good (None): what Blender gives us here can look the same again later."""
    wm, obj = context.window_manager, _edited(context)
    now = (obj.name if obj is not None else None, wm.operators[-1].as_pointer() if wm.operators else 0)
    seen = _state["running"]
    _state["running"] = {op: now if seen.get(op, now) == now else None for op in _running(context)}
    return now in _state["running"].values()


def key(co):
    """A vert is known by where it is: its index, or a reference to it, doesn't outlive a tool or Ctrl+Z."""
    return (round(co.x, 5), round(co.y, 5), round(co.z, 5))


def pulled(obj, ref):
    """Where verts of this mesh were before Live Conform, or the mode, put them on the surface. Blender makes its
    undo steps before that, so Ctrl+Z can show a vert there again, and then it has to go back onto the surface.
    Whatever else is off the surface after Ctrl+Z was left there on purpose."""
    return _state["pulled"].setdefault((obj.session_uid, ref.session_uid), set())


def by_chance(sf, mw, v):
    """Is this vert only on the surface by chance? Subdivide and a loop cut leave a new one on the straight line
    between two others. That runs under a round surface, and can just reach the inside of a thin wall there."""
    around = [e.other_vert(v).co for e in v.link_edges]
    return any((a - v.co).normalized().dot((b - v.co).normalized()) < -0.999999
               and any(sf.nearest(mw @ v.co.lerp(a, t))[1] > sf.conform_eps for t in (0.5, 1.0))
               for a, b in itertools.combinations(around, 2))


def conform_verts(context, obj, verts, s=None, respect_baseline=False):
    """Snap the given BMVerts of obj (in Edit Mode) onto the reference. Returns the count moved."""
    s = s or _settings(context)
    ref = reference_of(obj, s) if s is not None else None
    sf = surface.get(context, ref) if ref is not None else None
    if sf is None:
        return 0
    axis = mods.mirror_axis(obj)
    mw = obj.matrix_world.copy()
    inv = mw.inverted_safe()
    exempt = _state["baseline"].get(obj.name, set()) if respect_baseline else set()
    was = pulled(obj, ref) if respect_baseline else set()  # a button has an undo step of its own
    moved, off, on = 0, [], []
    for v in verts:
        if not v.is_valid or v.hide:
            continue
        loc, d = sf.nearest(mw @ v.co)
        if loc is not None and d <= sf.conform_eps:
            on.append(v)
        elif loc is not None and key(v.co) not in exempt:
            off.append(v)
    if off:  # a tool has just made or moved verts, and has them selected
        off += [v for v in on if v.select and by_chance(sf, mw, v)]
    for v, beside in core.from_the_outside_in(off):
        world, place = mw @ v.co, key(v.co)
        target = sf.snap_keep_seam(world, axis, *(mw @ u.co for u in beside))
        # A vert held on the centre line can't always reach the surface. Once it is as
        # close as it gets, leave it: reporting it as moved would start another pass,
        # and another, for as long as the mesh is in Edit Mode.
        if sf.local_distance(world, target) <= sf.conform_eps * 0.01:
            continue
        was.add(place)
        v.co = inv @ target
        moved += 1
    return moved


def _make_baseline(context, obj, s, switched_on=False):
    """Verts already off the surface when editing starts are left where they are, and so is what Ctrl+Z brings
    back. Not a vert that we took from there: only when you switch Live Conform on, all of it is meant."""
    try:
        bm = bmesh.from_edit_mesh(obj.data)
    except Exception:
        return
    ref = reference_of(obj, s)
    sf = surface.get(context, ref)
    if sf is None:
        return
    mw = obj.matrix_world.copy()
    base = set()
    for v in bm.verts:
        loc, d = sf.nearest(mw @ v.co)
        if loc is None or d > sf.conform_eps:
            base.add(key(v.co))
    if switched_on:
        pulled(obj, ref).difference_update(base)
    else:
        base -= pulled(obj, ref)
        if _state["restored"]:
            # Adjust Last Operation goes back a step too, and then does the tool again: that has to be conformed
            base &= _state["restored"]
    _state["restored"] = set()
    _state["baseline"][obj.name], _state["baseline_ref"][obj.name] = base, ref.session_uid


def _check_baseline(context, obj, s):
    """Make the baseline when there is none, after Ctrl+Z, or when the mesh goes by another reference by now: all
    its verts are off that surface, and without this they would be thrown onto it."""
    if (obj.name not in _state["baseline"] or _state["restored"]
            or _state["baseline_ref"].get(obj.name) != reference_of(obj, s).session_uid):
        _make_baseline(context, obj, s)


# ---------------------------------------------------------------- Blender snapping while dragging
def _snap_wanted(context):
    """Only while the reference is in view: Blender doesn't snap to what it doesn't show, so
    the verts would go to whatever else is there."""
    s = _settings(context)
    obj = _edited(context)
    return bool(s is not None and s.live_conform and is_retopo(obj, s) and reference_of(obj, s).visible_get())


def _stored_snapping(scene):
    """The user's snapping settings kept in the scene (they survive save, reopen and a
    restart), or None. The tool settings we override are saved in the .blend, so the
    originals have to be saved there too or a save mid-override would lose them."""
    raw = scene.get(SNAP_PROP)
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return {k: (set(v) if isinstance(v, list) else v) for k, v in data.items() if k in SNAP_KEYS}


def _write_note(scene, saved):
    """Keep these settings in the scene, so a file that is saved now has them. None takes the note away."""
    note = None if saved is None else json.dumps({k: (sorted(v) if isinstance(v, set) else v)
                                                  for k, v in saved.items()})
    try:
        if note is None:
            if SNAP_PROP in scene:
                del scene[SNAP_PROP]
        elif scene.get(SNAP_PROP) != note:
            scene[SNAP_PROP] = note
    except (TypeError, AttributeError):
        pass  # scene not writable right now; the in-memory copy still works


def _apply_snapping(scene, on):
    """Switch the forced snapping of one scene on, or give it its own settings back. Every scene
    has its own: after a switch to another scene, the first one's mesh is still in Edit Mode."""
    ts, uid = scene.tool_settings, scene.session_uid
    # a file saved (or loaded) while the override was on: pick the originals back up
    saved = _state["snap_saved"].get(uid) or _stored_snapping(scene)
    if on and saved is None:
        saved = {}
        for k in SNAP_KEYS:
            if hasattr(ts, k):
                v = getattr(ts, k)
                saved[k] = set(v) if isinstance(v, set) else v
        _state["snap_saved"][uid] = saved
        _write_note(scene, saved)
        # set once, when the override starts: the user can still change snapping afterwards
        ts.use_snap = True
        ts.snap_elements = {"FACE_NEAREST"}
        ts.use_snap_self = False
        ts.use_snap_edit = True
        ts.use_snap_nonedit = True
        ts.use_snap_translate = True
        ts.use_snap_rotate = True
        ts.use_snap_scale = True
        if hasattr(ts, "use_snap_selectable"):
            ts.use_snap_selectable = False  # a locked (unselectable) reference must still snap
    elif not on and saved is not None:
        for k, v in saved.items():
            try:
                setattr(ts, k, v)
            except (AttributeError, TypeError, ValueError):
                pass
        _state["snap_saved"].pop(uid, None)
        _write_note(scene, None)
    elif on:
        _state["snap_saved"][uid] = saved  # the note came with the file


@bpy.app.handlers.persistent
def _after_undo(scene, _depsgraph=None):
    """Ctrl+Z takes the scene back and our note with it, in Edit Mode too from Blender 5.3 on. The
    snapping settings stay as they are, so what we know about them is still right."""
    _write_note(scene, _state["snap_saved"].get(scene.session_uid))
    _state["restored"] = set()
    context = bpy.context
    _state["running"] = dict.fromkeys(_running(context))  # listeners: a tool at work keeps Ctrl+Z to itself
    s, obj = _settings(context), _edited(context)
    if s is not None and s.live_conform and is_retopo(obj, s) and not _topo_running(context):
        _state["restored"] = {key(v.co) for v in bmesh.from_edit_mesh(obj.data).verts}
        _plan_pass()


# ---------------------------------------------------------------- the deferred conform pass
def _plan_pass():
    if not bpy.app.timers.is_registered(_pass):
        bpy.app.timers.register(_pass, first_interval=0.05)


def _pass():
    context = bpy.context
    try:
        if _tool_at_work(context) and not _topo_running(context):
            return 0.1  # wait for it to finish
        s = _settings(context)
        obj = _edited(context)
        if (s is None or not s.live_conform or _topo_running(context) or not is_retopo(obj, s)):
            return None
        _state["busy"] = True
        _check_baseline(context, obj, s)
        bm = bmesh.from_edit_mesh(obj.data)
        if conform_verts(context, obj, bm.verts, s, respect_baseline=True):
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=False)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        _state["busy"] = False
    return None


def _watch_reference(depsgraph):
    """The reference changed shape (a sculpt stroke, an edit): its tree is out of date."""
    obj_name, mesh_name = surface.source()
    if obj_name is None:
        return
    for u in depsgraph.updates:
        if u.is_updated_geometry and u.id.name == (
                mesh_name if isinstance(u.id, bpy.types.Mesh) else obj_name):
            surface.forget()
            return


@bpy.app.handlers.persistent
def on_depsgraph(scene, depsgraph):
    _watch_reference(depsgraph)
    if _state["busy"]:
        return
    context = bpy.context
    try:
        _tool_at_work(context)  # so it knows when each operator showed up
        ties.watch()
        s = _settings(context)
        obj = _edited(context)
        name = obj.name if obj is not None else None
        # entering Edit Mode on a mesh, or leaving Retopo Draw: note which verts already sit off the
        # surface. With the reference switched off that has to wait until it is back
        if name != _state["edit_obj"] or _topo_running(context):
            _state["edit_obj"] = name
            _state["baseline"].pop(name, None)
        if s is not None and s.live_conform and is_retopo(obj, s) and not _topo_running(context):
            _check_baseline(context, obj, s)
        _apply_snapping(context.scene, _snap_wanted(context) and not _topo_running(context))
        if obj is None or s is None or not s.live_conform or _topo_running(context) or not is_retopo(obj, s):
            return
        if not any(u.id.original == obj.data or u.id.original == obj for u in depsgraph.updates):
            return
        _plan_pass()
    except Exception:
        import traceback
        traceback.print_exc()


def on_setting_changed(self, context):
    """Live Conform toggled: rebuild the baseline and switch Blender's snapping."""
    obj = _edited(context)
    if self.live_conform and is_retopo(obj, self):
        _make_baseline(context, obj, self, switched_on=True)
    _apply_snapping(context.scene, _snap_wanted(context) and not _topo_running(context))


def reset_state():
    """A new file was loaded: nothing remembered about the old one applies any more."""
    _state["baseline"], _state["baseline_ref"] = {}, {}
    _state["pulled"], _state["restored"] = {}, set()
    _state["edit_obj"] = None
    _state["running"] = {}
    _state["snap_saved"] = {}   # the new file's own stored copies (if any) are picked up later
    _state["busy"] = False
    surface.forget()


def _handlers():
    on = bpy.app.handlers
    return ((on.depsgraph_update_post, on_depsgraph), (on.undo_post, _after_undo), (on.redo_post, _after_undo))


def register():
    for handlers, function in _handlers():
        if function not in handlers:
            handlers.append(function)


def unregister():
    for handlers, function in _handlers():
        if function in handlers:
            handlers.remove(function)
    if bpy.app.timers.is_registered(_pass):
        bpy.app.timers.unregister(_pass)
    try:
        for scene in bpy.data.scenes:
            _apply_snapping(scene, False)
    except Exception:
        pass


# ---------------------------------------------------------------- operators
def _tie(context, obj, ref):
    """From now on the mesh belongs to this reference, and so do its Mirror and Offset."""
    if ties.own_reference(obj, context.scene) != ref:
        tag(obj, ref)
        mods.point_to(obj, ref)


def follows_another(context):
    """The reference the active retopo mesh follows, when another one in the scene is picked in the panel."""
    s, obj = _settings(context), mods.retopo_object(context)
    if (obj is None or obj.library is not None or obj.data.library is not None
            or s.reference is None or s.reference.name not in context.scene.objects):
        return None
    return ties.other_reference(obj, s.reference, context.scene)


class OM3D_OT_move_to_reference(bpy.types.Operator):
    """Move the active retopo mesh to this Reference. Verts go to the nearest point, Mirror and Offset go along"""
    bl_idname = "om3d.move_to_reference"
    bl_label = "Move to This Reference"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if _topo_running(context):
            cls.poll_message_set("Exit Retopo Draw first")
            return False
        return follows_another(context) is not None

    def execute(self, context):
        obj, old, ref = context.view_layer.objects.active, follows_another(context), _settings(context).reference
        sf = surface.get(context, ref)
        if sf is None:
            self.report({"WARNING"}, surface.problem(context, ref))
            return {"CANCELLED"}
        if obj.mode != "OBJECT":
            # In Edit Mode an undo step only holds the verts, and Ctrl+Z has to bring back all of it
            bpy.ops.object.mode_set(mode="OBJECT")
            bpy.ops.ed.undo_push(message="Object Mode")
        axis, middle = mods.mirror_axis(obj), surface.conform_eps(old)
        to_old, mw = old.matrix_world.inverted_safe(), obj.matrix_world.copy()
        inv = mw.inverted_safe()
        for v in obj.data.vertices:
            world = mw @ v.co
            if axis is not None and abs((to_old @ world)[axis]) <= middle:
                world = sf.to_plane(world, axis)  # from the old centre line to the new one
            v.co = inv @ sf.snap_keep_seam(world, axis)
        obj.data.update()
        _tie(context, obj, ref)
        self.report({"INFO"}, f"{obj.name} is on {ref.name} now")
        return {"FINISHED"}


class OM3D_OT_conform_selected(bpy.types.Operator):
    """Snap the selected verts, edges or faces onto the reference surface"""
    bl_idname = "om3d.conform_selected"
    bl_label = "Conform Selected"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        s = _settings(context)
        obj = _edited(context)
        return obj is not None and obj.type == "MESH" and s is not None \
            and reference_of(obj, s) not in (None, obj)

    def execute(self, context):
        s = _settings(context)
        obj = _edited(context)
        ref = reference_of(obj, s)
        if surface.get(context, ref) is None:
            self.report({"WARNING"}, surface.problem(context, ref))
            return {"CANCELLED"}
        bm = bmesh.from_edit_mesh(obj.data)
        verts = [v for v in bm.verts if v.select]
        if not verts:
            self.report({"WARNING"}, "Nothing selected")
            return {"CANCELLED"}
        _tie(context, obj, ref)
        _state["busy"] = True
        try:
            n = conform_verts(context, obj, verts, s)
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=False)
        finally:
            _state["busy"] = False
        self.report({"INFO"}, f"Conformed {n} of {len(verts)} selected verts")
        return {"FINISHED"}


class OM3D_OT_bridge_conform(bpy.types.Operator):
    """Bridge the selected edge loops and lay the new divisions on the reference surface"""
    bl_idname = "om3d.bridge_conform"
    bl_label = "Bridge Selected"
    bl_options = {"REGISTER", "UNDO"}

    cuts: bpy.props.IntProperty(name="Divisions", default=2, min=0, max=64,
                                description="Edge loops added across the bridge")
    smoothness: bpy.props.FloatProperty(name="Smoothness", default=1.0, min=0.0, max=2.0,
                                        description="How much the bridge curves before it is conformed")

    @classmethod
    def poll(cls, context):
        return OM3D_OT_conform_selected.poll(context)

    def execute(self, context):
        s = _settings(context)
        obj = _edited(context)
        ref = reference_of(obj, s)
        if surface.get(context, ref) is None:
            self.report({"WARNING"}, surface.problem(context, ref))
            return {"CANCELLED"}
        bm = bmesh.from_edit_mesh(obj.data)
        before = {key(v.co) for v in bm.verts}  # element refs don't survive the bridge op
        _state["busy"] = True
        try:
            try:
                bpy.ops.mesh.bridge_edge_loops(number_cuts=self.cuts, interpolation="SURFACE",
                                               smoothness=self.smoothness)
            except RuntimeError as e:
                self.report({"WARNING"}, str(e).strip().splitlines()[-1])
                return {"CANCELLED"}
            _tie(context, obj, ref)
            bm = bmesh.from_edit_mesh(obj.data)
            new = [v for v in bm.verts if key(v.co) not in before]
            n = conform_verts(context, obj, new, s)
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=False)
        finally:
            _state["busy"] = False
        self.report({"INFO"}, f"Bridged with {self.cuts} divisions, {n} new verts conformed")
        return {"FINISHED"}
