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


def point_to(obj, ref):
    """Let the Mirror and the Offset that the mesh has work with this reference."""
    m, o = obj.modifiers.get(MIRROR), obj.modifiers.get(OFFSET)
    if m is not None:
        m.mirror_object, m.merge_threshold = ref, surface.mirror_merge_threshold(ref)
    if o is not None:
        o.target = ref


def sync(context, obj=None):
    """Make the retopo object's modifier stack match the Retopo Draw settings."""
    s = context.scene.om3d_topo
    obj = obj or retopo_object(context)
    if obj is None:
        return
    ref = ties.reference_of(obj, s)

    m = obj.modifiers.get(MIRROR)
    if s.mirror and ref is not None:
        if m is None:
            m = obj.modifiers.new(MIRROR, "MIRROR")
        m.use_axis = [s.mirror_axis == a for a in "XYZ"]
        m.use_bisect_axis = (False, False, False)
        m.use_clip = True
        m.use_mirror_merge = True
        m.show_in_editmode = True
        m.show_on_cage = False
        _move_to(obj, m, 0)
    elif m is not None:
        obj.modifiers.remove(m)

    o = obj.modifiers.get(OFFSET)
    if s.surface_offset > 0.0 and ref is not None:
        if o is None:
            o = obj.modifiers.new(OFFSET, "SHRINKWRAP")
        o.wrap_method = "NEAREST_SURFACEPOINT"
        o.wrap_mode = "ABOVE_SURFACE"
        o.offset = s.surface_offset
        o.show_in_editmode = True
        o.show_on_cage = False
        _move_to(obj, o, len(obj.modifiers) - 1)  # after the mirror
    elif o is not None:
        obj.modifiers.remove(o)
    if ref is not None:
        point_to(obj, ref)


def on_setting_changed(self, context):
    try:
        sync(context)
    except Exception:
        import traceback
        traceback.print_exc()


def on_reference_changed(self, context):
    """Another Reference was picked. The active mesh only follows when it goes by the panel:
    one that was drawn on keeps the reference it was drawn on."""
    sync_ref_lock(self.id_data)
    obj = retopo_object(context)
    if self.reference is not None and obj is not None and REF_KEY not in obj:
        on_setting_changed(self, context)


# ---------------------------------------------------------------- Lock Reference
LOCK_KEY = "om3d_locked_ref"  # scene prop: the object we made unselectable


def sync_ref_lock(scene):
    """Make the reference unselectable while Lock Reference is on. Only undoes what we did:
    the previous reference is selectable again, unless the artist had already switched that
    off before we came along."""
    s = getattr(scene, "om3d_topo", None)
    if s is None:
        return
    ref = s.reference if s.lock_reference else None
    if scene.get(LOCK_KEY) != ref:
        _unlock(scene)
    if ref is None:
        return
    if not ref.hide_select:
        ref.hide_select = True
        scene[LOCK_KEY] = ref
    try:
        ref.select_set(False)
    except RuntimeError:
        pass  # not in this view layer


def _unlock(scene):
    obj = scene.get(LOCK_KEY)
    if obj is not None:
        obj.hide_select = False
    if LOCK_KEY in scene:
        del scene[LOCK_KEY]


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
