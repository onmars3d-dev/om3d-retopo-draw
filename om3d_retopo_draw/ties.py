# SPDX-License-Identifier: GPL-3.0-or-later
"""Which reference a retopo mesh was drawn on.

The mesh keeps the name of its reference. Not the object itself: Blender would then take the high
poly along wherever the low poly goes (append, copy and paste) and never let go of a deleted one.

A name stops being right when the reference is renamed. So while Blender is open we also know which
object a name stands for, by its session_uid. That number stays the same through a rename and undo,
but every session has its own, so it is never saved. After a rename, update() corrects the mesh.
"""
import bpy

from .constants import REF_KEY, RETOPO_TAG

_refs = {}   # (session_uid of a mesh, the name it keeps) -> session_uid of its reference
_names = {}  # session_uid of a reference -> its name at the last update()
_state = {"count": None}  # how many objects the file had at the last update()


def own_reference(obj, scene):
    """The reference the mesh was drawn on, or None when that isn't in this scene."""
    name = obj.get(REF_KEY)
    if not isinstance(name, str):
        return None
    ref, uid = scene.objects.get(name), _refs.get((obj.session_uid, name))
    if uid is not None and (ref is None or ref.session_uid != uid):  # renamed a moment ago, or gone
        ref = next((o for o in scene.objects if o.session_uid == uid), ref)
    return ref if ref is not None and ref.type == "MESH" and ref != obj else None


def reference_of(obj, s):
    """The mesh this retopo mesh was drawn on. The panel's Reference only counts for a mesh that was
    never tied to one, or whose own reference isn't in the scene any more: deleted, replaced by a new
    version, joined into another part."""
    return own_reference(obj, s.id_data) or s.reference


def other_reference(obj, ref, scene):
    """The reference this mesh was drawn on, if that is another one than `ref` and still in the scene."""
    own = own_reference(obj, scene) if obj is not None else None
    return own if own != ref else None


def is_retopo(obj, s):
    if obj is None or obj.type != "MESH" or s is None or not obj.get(RETOPO_TAG):
        return False
    return obj != s.reference and reference_of(obj, s) not in (None, obj)


def tag(obj, ref=None):
    """Mark a mesh as retopo, drawn on `ref`."""
    if obj is not None and obj.type == "MESH":
        obj[RETOPO_TAG] = True
        if ref is not None:
            _tie(obj, ref)


def _tie(obj, ref):
    if obj.get(REF_KEY) != ref.name and obj.library is None:
        obj[REF_KEY] = ref.name
    _refs[obj.session_uid, obj[REF_KEY]] = ref.session_uid
    _names[ref.session_uid] = ref.name


# ---------------------------------------------------------------- keeping the names right
def update():
    """Go through the retopo meshes: correct the name of a reference that was renamed, and note which
    object the name on a new mesh (from a file that was opened, an append, a copy) stands for."""
    meshes = [o for o in bpy.data.objects if isinstance(o.get(REF_KEY), str)]
    objects = {o.session_uid: o for o in bpy.data.objects} if meshes else {}
    _state["count"] = len(bpy.data.objects)
    _names.clear()
    for obj in meshes:
        name = obj[REF_KEY]
        ref = objects.get(_refs.get((obj.session_uid, name))) or bpy.data.objects.get(name)
        if ref is not None:
            _tie(obj, ref)


def watch():
    """Called after every change in the scene. Cheap: it only looks for objects that came or went,
    and for references that no longer go by their name."""
    names = bpy.data.objects
    if len(names) != _state["count"] or any(
            getattr(names.get(name), "session_uid", None) != uid for uid, name in _names.items()):
        update()


@bpy.app.handlers.persistent
def _on_save(_path=None, _other=None):
    update()  # a rename that Blender hasn't told us about yet


def reset_state():
    """A new file was loaded: every object in it has a new session_uid."""
    _refs.clear()
    update()


def register():
    if _on_save not in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.append(_on_save)


def unregister():
    if _on_save in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(_on_save)
