# SPDX-License-Identifier: GPL-3.0-or-later
"""The Retopo Draw overlay outside Retopo Draw: tinted faces (and edges in Object Mode) on
retopo meshes while you work with Blender's own tools (G, R, S, inset...). In Edit Mode
Blender's own verts, edges and selection are left alone. Retopo Draw draws its mesh with the
same functions (see draw_tint in operator.py)."""
import types

import bmesh
import bpy
import gpu
import numpy as np
from mathutils import Matrix, Vector

from . import draw
from . import mods

from .constants import RETOPO_TAG

_state = {"geo": {}, "handle": None, "err": None}  # geo: object name -> what _build made of its mesh


def forget():
    """Go through every mesh again at the next redraw."""
    _state["geo"] = {}


def _targets(context):
    """Every visible retopo mesh, whichever object is active. The toggle alone decides."""
    s = getattr(context.scene, "om3d_topo", None)
    if s is None or not s.overlay_outside:
        return None, []
    if getattr(context.window_manager, "om3d_topo_running", False):
        return s, []  # Retopo Draw draws its own
    out = []
    for obj in context.view_layer.objects:
        if (obj.type == "MESH" and obj.get(RETOPO_TAG) and obj != s.reference
                and obj.mode in {"EDIT", "OBJECT"} and obj.visible_get()):
            out.append(obj)
    return s, out


def _build(obj, s, bm=None):
    """Go through the mesh once and note what to draw of it, as arrays: its verts in its own
    space, and the vert numbers of the triangles, edges, dots and verts. In plain Edit Mode,
    selected parts are left out so Blender's own selection colors show through. Retopo Draw passes
    its own BMesh, because getting a second one invalidates the verts it works with (Blender 5.2)."""
    session = bm is not None
    edit = obj.mode == "EDIT" and not session
    if edit:
        bm = bmesh.from_edit_mesh(obj.data)
    elif not session:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
    try:
        bm.normal_update()
        bm.verts.index_update()
        bm.faces.index_update()
        tris, tri_face, edges, wire, link_edge, link_face, dots, verts = ([] for _ in range(8))
        for a, b, c in bm.calc_loop_triangles():
            f = a.face
            if not (f.hide or (edit and f.select)):
                tris += (a.vert.index, b.vert.index, c.vert.index)
                tri_face.append(f.index)
        cull = s.cull_backfaces
        for e in bm.edges:
            if not (e.hide or (edit and e.select)):
                if cull:  # which faces it belongs to, only needed for that
                    faces = [f.index for f in e.link_faces]
                    link_edge += [len(wire)] * len(faces)
                    link_face += faces
                    wire.append(not faces)
                a, b = e.verts
                edges += (a.index, b.index)
        for v in bm.verts:
            if not v.hide:
                if not v.link_edges:
                    dots.append(v.index)
                elif edit and not v.select:
                    verts.append(v.index)  # selected ones are left to Blender

        def ints(numbers):
            return np.array(numbers, dtype=np.int32)
        return types.SimpleNamespace(
            mode=obj.mode, mesh=obj.data.name_full, cull=cull, placed=None, views={},
            co=np.array([c for v in bm.verts for c in v.co], dtype=np.float32).reshape(-1, 3),
            no=np.array([c for v in bm.verts for c in v.normal], dtype=np.float32).reshape(-1, 3),
            tris=ints(tris), edges=ints(edges), dots=ints(dots), verts=ints(verts),
            tri_face=ints(tri_face), faces=len(bm.faces), wire=np.array(wire, dtype=bool),
            link_edge=ints(link_edge), link_face=ints(link_face))
    finally:
        if not (edit or session):
            bm.free()


def _apply(m, points):
    m = np.array(m, dtype=np.float32)
    return points @ m[:3, :3].T + m[:3, 3]


def _place(obj, g):
    """Where the mesh is in the scene: its verts in world space, then the same for every mirrored
    copy. The offset and the mirror come from the mesh's own modifiers: the panel may be set up
    for another mesh by now."""
    o, m = obj.modifiers.get(mods.OFFSET), obj.modifiers.get(mods.MIRROR)
    off = o.offset if o is not None and o.show_viewport else 0.0
    mw = obj.matrix_world.copy()
    copies = [Matrix()]
    if m is not None and m.show_viewport:
        centre = (m.mirror_object or obj).matrix_world
        for axis, on in zip(Matrix().to_3x3(), m.use_axis):
            if on:
                flip = centre @ Matrix.Scale(-1.0, 4, axis) @ centre.inverted_safe()
                copies += [flip @ c for c in copies]
    if g.placed == (mw, off, copies):
        return
    g.placed, g.views = (mw, off, copies), {}
    world = _apply(mw, g.co)
    if off:
        no = g.no @ np.array(mw.to_3x3().inverted_safe(), dtype=np.float32)
        world += no * (off / np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-9))
    g.world = np.stack([_apply(c, world) for c in copies])
    ends = world[g.edges].reshape(-1, 2, 3)
    g.edge_len = float(np.linalg.norm(ends[:, 0] - ends[:, 1], axis=1).mean()) if len(ends) else 0.0


def _front(g, cull, to_eye):
    """The vert numbers of the triangles and edges to draw: with Backface Culling only the faces
    turned towards the viewer, and the edges of at least one such face (loose edges always)."""
    if not cull:
        return g.tris, g.edges
    tris = g.tris.reshape(-1, 3)
    a, b, c = (g.world[0][tris[:, i]] for i in range(3))
    out = np.cross(b - a, c - a) * (-1.0 if g.placed[0].is_negative else 1.0)
    facing = np.bincount(g.tri_face, (out * to_eye[0][tris[:, 0]]).sum(axis=1), g.faces) > 0.0
    edge = g.wire.copy()
    edge[g.link_edge[facing[g.link_face]]] = True
    return tris[facing[g.tri_face]].ravel(), g.edges.reshape(-1, 2)[edge].ravel()


def _view(g, rv3d, off, cull):
    """The points to draw in this view. Flat faces dip under a curved high poly, so everything is
    pulled towards the eye, along each point's view ray, so nothing slides on screen."""
    if rv3d.is_perspective:
        to_eye = np.array(rv3d.view_matrix.inverted().translation, dtype=np.float32) - g.world
        lifted = g.world + to_eye * (off / np.maximum(np.linalg.norm(to_eye, axis=2, keepdims=True), 1e-9))
    else:
        toward = np.array(rv3d.view_rotation @ Vector((0.0, 0.0, 1.0)), dtype=np.float32)
        to_eye = np.broadcast_to(toward, g.world.shape)
        lifted = g.world + toward * off
    tris, edges = _front(g, cull, to_eye)
    mesh, ghosts = lifted[0], lifted[1:]
    return {"tris": mesh[tris], "edges": mesh[edges], "dots": mesh[g.dots], "verts": mesh[g.verts],
            "gtris": ghosts[:, g.tris].reshape(-1, 3), "gedges": ghosts[:, g.edges].reshape(-1, 3)}


def _draw():
    context = bpy.context
    try:
        if not context.space_data.overlay.show_overlays:
            return  # off for a clean look or a screenshot
        s, objs = _targets(context)
        if not objs:
            return
        rv3d = context.region_data
        if rv3d is None:
            return
        for obj in objs:
            _draw_obj(context, rv3d, s, obj)
    except ReferenceError:
        pass
    except Exception:
        import traceback
        msg = traceback.format_exc()
        if _state["err"] != msg:
            _state["err"] = msg
            print("OM3D overlay error:\n" + msg)


def _draw_obj(context, rv3d, s, obj):
    g = _state["geo"].get(obj.name_full)
    cull = s.cull_backfaces
    if g is None or (g.mode, g.mesh) != (obj.mode, obj.data.name_full) or (cull and not g.cull):
        g = _state["geo"][obj.name_full] = _build(obj, s)
    draw_mesh(context, rv3d, s, obj, g)


def draw_mesh(context, rv3d, s, obj, g):
    """Draw what _build noted. Returns how far it is lifted towards the viewer."""
    cull = s.cull_backfaces
    _place(obj, g)
    try:
        user_off = context.space_data.overlay.retopology_offset
    except Exception:
        user_off = 0.0
    off = max(user_off, rv3d.view_distance * 0.006, g.edge_len * 0.2)
    key = (rv3d.view_matrix.copy(), rv3d.is_perspective, round(off, 7), cull)
    region = context.region.as_pointer()
    if region not in g.views or g.views[region][0] != key:
        if len(g.views) > 8:
            g.views.clear()  # viewports that were closed
        g.views[region] = (key, _view(g, rv3d, off, cull))
    vc = g.views[region][1]

    op = s.face_opacity
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("LESS_EQUAL")
    gpu.state.depth_mask_set(False)
    if op > 0.0:
        draw._tris(vc["tris"], (*s.face_color, op))
        draw._tris(vc["gtris"], (*s.face_color, op * 0.35))
    if s.edge_opacity > 0.0:
        draw._lines(vc["edges"], 2.0, (*s.edge_color, s.edge_opacity))
        draw._lines(vc["gedges"], 1.0, (*s.edge_color, s.edge_opacity * 0.35))
    # vertex select mode: unselected verts on top of the tint, in Blender's vertex color
    # (not context.tool_settings: with that, Blender 4.2's bpy.context holds on to the scene, even after it's freed)
    if len(vc["verts"]) and context.scene.tool_settings.mesh_select_mode[0]:
        th = context.preferences.themes[0].view_3d
        size = th.vertex_size * 2.0 * context.preferences.system.ui_scale
        draw._points(vc["verts"], max(size, 4.0), (*th.vertex, 1.0))
    draw._points(vc["dots"], 9.0, draw.COL_DOT)
    gpu.state.point_size_set(1.0)
    gpu.state.depth_mask_set(True)
    gpu.state.depth_test_set("NONE")
    gpu.state.blend_set("NONE")
    return off


def header_button(self, context):
    """Viewport header toggle, shown once a reference is picked."""
    s = getattr(context.scene, "om3d_topo", None)
    if s is None or s.reference is None:
        return
    self.layout.prop(s, "overlay_outside", text="", icon="MOD_SHRINKWRAP")


# ---------------------------------------------------------------- Blender's Retopology overlay
_saved = {}  # SpaceView3D pointer -> the user's own show_retopology


def _view_spaces():
    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                yield area, area.spaces.active


def _claimed():
    """(area, viewport, the user's own value) for every viewport where we switched the overlay on, also
    in the workspaces you don't see now."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D" and space.as_pointer() in _saved:
                    yield area, space, _saved[space.as_pointer()]


def _retopo_wanted(context):
    if getattr(context.window_manager, "om3d_topo_running", False):
        return True  # Retopo Draw shows it while the mode is on
    active = context.view_layer.objects.active
    if active is None or active.mode != "EDIT":
        return False  # so nothing is: no need to look through the whole scene four times a second
    s, objs = _targets(context)
    return any(o.mode == "EDIT" for o in objs)


def claim_retopology(space):
    """Retopo Draw starting: save the user's value (once) and switch the overlay on."""
    try:
        key = space.as_pointer()
        if key not in _saved:
            _saved[key] = space.overlay.show_retopology
        space.overlay.show_retopology = True
    except Exception:
        pass


def _sync_retopology():
    """Turn on Blender's Retopology overlay while a retopo mesh is in plain Edit Mode,
    so its own verts, edges and selection draw in front of the reference. The user's
    setting comes back when they leave Edit Mode, turn the toggle off, or start Retopo Draw."""
    try:
        if _retopo_wanted(bpy.context):
            for area, sp in _view_spaces():
                key = sp.as_pointer()
                ov = sp.overlay
                if key not in _saved:
                    _saved[key] = ov.show_retopology
                if not ov.show_retopology:
                    ov.show_retopology = True
                    area.tag_redraw()
        elif _saved:
            _restore_all()
    except Exception:
        pass
    return 0.25


@bpy.app.handlers.persistent
def _before_save(*_file):
    """What gets saved is the user's own value, in a recovery copy too."""
    for _area, space, own in _claimed():
        space.overlay.show_retopology = own


@bpy.app.handlers.persistent
def _after_save(*_file):
    for _area, space, _own in _claimed():
        space.overlay.show_retopology = True


@bpy.app.handlers.persistent
def _give_back(*_file):
    """Before another file is opened, because Blender keeps these viewports when Load UI is off. And
    before Blender quits, because it saves the file for Recover Last Session then."""
    _restore_all()


def reset_state():
    """A new file was loaded: saved overlay values belonged to the old file's viewports."""
    _saved.clear()
    forget()


def _restore_all():
    try:
        for area, space, own in _claimed():
            space.overlay.show_retopology = own
            area.tag_redraw()
    except Exception:
        pass
    _saved.clear()


@bpy.app.handlers.persistent
def _on_depsgraph(scene, depsgraph):
    """A changed mesh is gone through again. That includes a new selection in Edit Mode, and undo.
    Moving things, the retopo mesh too, needs no more than _place, and playback nothing."""
    geo = _state["geo"]
    if geo and depsgraph.id_type_updated("MESH"):
        changed = {u.id.name_full for u in depsgraph.updates if isinstance(u.id, bpy.types.Mesh)}
        _state["geo"] = {name: g for name, g in geo.items() if g.mesh not in changed}


def on_setting_changed(self, context):
    forget()
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


FILE_HANDLERS = [("save_pre", _before_save), ("save_post", _after_save), ("save_post_fail", _after_save),
                 ("load_pre", _give_back), ("exit_pre", _give_back)]
FILE_HANDLERS = [(name, f) for name, f in FILE_HANDLERS if hasattr(bpy.app.handlers, name)]  # old versions lack some


def register():
    if _state["handle"] is None:
        _state["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_VIEW")
    bpy.types.VIEW3D_HT_header.append(header_button)
    if _on_depsgraph not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph)
    for name, handler in FILE_HANDLERS:
        if handler not in getattr(bpy.app.handlers, name):
            getattr(bpy.app.handlers, name).append(handler)
    if not bpy.app.timers.is_registered(_sync_retopology):
        bpy.app.timers.register(_sync_retopology, first_interval=0.25, persistent=True)


def unregister():
    try:
        bpy.types.VIEW3D_HT_header.remove(header_button)
    except Exception:
        pass
    if _state["handle"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_state["handle"], "WINDOW")
        except Exception:
            pass
        _state["handle"] = None
    if _on_depsgraph in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph)
    for name, handler in FILE_HANDLERS:
        if handler in getattr(bpy.app.handlers, name):
            getattr(bpy.app.handlers, name).remove(handler)
    if bpy.app.timers.is_registered(_sync_retopology):
        bpy.app.timers.unregister(_sync_retopology)
    _restore_all()
