# SPDX-License-Identifier: GPL-3.0-or-later
"""Mirror and Surface Offset modifiers on the retopo mesh."""
import bpy
from . import surface
from . import ties

from .constants import REF_KEY, RETOPO_TAG

MIRROR = "OM3D Mirror"
OFFSET = "OM3D Offset"


def retopo_object(context):
    """The mesh Retopo Draw works on: the active mesh that isn't a reference and that
    Retopo Draw has already worked on (tagged). An unrelated mesh that just happens to be
    active never gets the Mirror or Offset modifiers."""
    s = context.scene.om3d_topo
    obj = context.view_layer.objects.active
    if (obj is None or obj.type != "MESH" or not obj.get(RETOPO_TAG)
            or obj in (s.reference, ties.reference_of(obj, s))):
        return None
    return obj


def _move_to(obj, mod, index):
    try:
        obj.modifiers.move(obj.modifiers.find(mod.name), index)
    except Exception:
        pass


def mirror_axis(obj):
    """The axis (0, 1 or 2) the mesh is mirrored on: the first one its Mirror has on. None without one."""
    m = obj.modifiers.get(MIRROR)
    return next((i for i, on in enumerate(m.use_axis) if on), None) if m is not None else None


def point_to(obj, ref):
    """Let the Mirror and the Offset that the mesh has work with this reference."""
    m, o = obj.modifiers.get(MIRROR), obj.modifiers.get(OFFSET)
    if m is not None:
        m.mirror_object, m.merge_threshold = ref, surface.mirror_merge_threshold(ref, obj)
    if o is not None:
        o.target = ref


# ---------------------------------------------------------------- the panel and the mesh
_state = {"reading": False}  # the panel is being set to what a mesh has


def set_panel(s, obj):
    """Set the panel to the Mirror and the Offset of this mesh."""
    axis, o = mirror_axis(obj), obj.modifiers.get(OFFSET)
    offset = o.offset if o is not None else 0.0
    _state["reading"] = True  # else every line below would go straight to the mesh, the next ones still unset
    try:
        s.mirror = axis is not None
        if axis is not None:
            s.mirror_axis = "XYZ"[axis]
        s.surface_offset = offset
    finally:
        _state["reading"] = False


def sync(context, obj):
    """Give a new retopo mesh the Mirror and the Offset that the panel asks for."""
    s = context.scene.om3d_topo
    ref = ties.reference_of(obj, s)
    _write_mirror(obj, s, ref)
    _write_offset(obj, s, ref)


def _write_mirror(obj, s, ref):
    m = obj.modifiers.get(MIRROR)
    if not s.mirror:
        if m is not None:
            obj.modifiers.remove(m)
        return
    if m is None:
        if ref is None:
            return
        m = obj.modifiers.new(MIRROR, "MIRROR")
    m.use_axis = [s.mirror_axis == a for a in "XYZ"]
    m.use_bisect_axis = (False, False, False)
    m.use_clip = True
    m.use_mirror_merge = True
    m.show_in_editmode = True
    m.show_on_cage = False
    _move_to(obj, m, 0)
    if ref is not None:
        point_to(obj, ref)


def _write_offset(obj, s, ref):
    o = obj.modifiers.get(OFFSET)
    if s.surface_offset <= 0.0:
        if o is not None:
            obj.modifiers.remove(o)
        return
    if o is None:
        if ref is None:
            return
        o = obj.modifiers.new(OFFSET, "SHRINKWRAP")
    o.wrap_method = "NEAREST_SURFACEPOINT"
    o.wrap_mode = "ABOVE_SURFACE"
    o.offset = s.surface_offset
    o.show_in_editmode = True
    o.show_on_cage = False
    _move_to(obj, o, len(obj.modifiers) - 1)  # after the mirror
    if ref is not None:
        point_to(obj, ref)


def _write(context, how):
    """A setting was changed by hand: change that one thing on the active retopo mesh. The rest of the
    panel may be set up for another mesh."""
    obj = retopo_object(context)
    if obj is not None and not _state["reading"]:
        s = context.scene.om3d_topo
        how(obj, s, ties.reference_of(obj, s))


def on_mirror_changed(self, context):
    _write(context, _write_mirror)


def on_axis_changed(self, context):
    if self.mirror:
        _write(context, _write_mirror)


def on_offset_changed(self, context):
    _write(context, _write_offset)


def on_reference_changed(self, context):
    """Another Reference was picked. The active mesh only follows when it goes by the panel:
    one that was drawn on keeps the reference it was drawn on."""
    sync_ref_lock(self.id_data)
    obj = retopo_object(context)
    if self.reference is not None and obj is not None and REF_KEY not in obj:
        point_to(obj, self.reference)


# ---------------------------------------------------------------- Lock Reference
LOCK_KEY = "om3d_locked_ref"  # scene prop: the object we made unselectable for this scene


def _locked_by_us(obj):
    return any(scene.get(LOCK_KEY) == obj for scene in bpy.data.scenes)


def sync_ref_lock(scene):
    """Make the reference unselectable while Lock Reference is on. Only undoes what we did:
    the previous reference is selectable again, unless the artist had already switched that
    off before we came along, or another scene has it locked too."""
    s = getattr(scene, "om3d_topo", None)
    if s is None:
        return
    ref = s.reference if s.lock_reference else None
    if scene.get(LOCK_KEY) != ref:
        _unlock(scene)
    if ref is None:
        return
    if not ref.hide_select or _locked_by_us(ref):
        ref.hide_select = True
        scene[LOCK_KEY] = ref
    try:
        ref.select_set(False)
    except RuntimeError:
        pass  # not in this view layer


def _unlock(scene):
    obj = scene.get(LOCK_KEY)
    if LOCK_KEY in scene:
        del scene[LOCK_KEY]
    if obj is not None and not _locked_by_us(obj):
        obj.hide_select = False


def on_lock_changed(self, context):
    """The button next to Reference. Switching it off makes the reference selectable, whoever
    locked it."""
    sync_ref_lock(self.id_data)
    if self.reference is not None and not self.lock_reference:
        self.reference.hide_select = False


def unlock_all():
    """Add-on being disabled: give every locked reference its selectability back,
    so the high poly isn't left unclickable with no button to fix it."""
    for scene in bpy.data.scenes:
        _unlock(scene)
