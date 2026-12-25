# SPDX-License-Identifier: GPL-3.0-or-later
import time

import bpy
import bmesh
from bpy_extras import view3d_utils
from mathutils import Vector

from . import autosave
from . import conform
from . import core
from . import draw
from .tools import TopoToolsMixin, TOOL_STATES
from .edit import TopoEditMixin
from .quad import TopoQuadMixin, QUAD_STATES
from .symmetry import TopoSymmetryMixin
from . import mods
from . import surface
from . import ties
from . import overlay as ov_mod

NAV_EVENTS = {
    "MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE",
    "TRACKPADPAN", "TRACKPADZOOM", "MOUSEROTATE", "MOUSESMARTZOOM",
    "NDOF_MOTION", "HOME",
}
MOVE_EVENTS = {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}
MOD_KEYS = {"LEFT_SHIFT", "RIGHT_SHIFT", "LEFT_CTRL", "RIGHT_CTRL",
            "LEFT_ALT", "RIGHT_ALT", "OSKEY"}
from .constants import DRAG_THRESHOLD, RETOPO_TAG


def ext_key_name(settings):
    return "Alt" if settings.extend_key == "ALT" else "Tab"


def status_text(settings):
    k = ext_key_name(settings)
    return (f"LMB: dot / move   Shift+LMB: fill   Shift+drag: relax   {k}+drag: extend   "
            f"Ctrl+{k}+drag: extend loop   Ctrl+LMB: insert loop   Ctrl+Shift+LMB: delete   "
            f"F: grid fill hole   B, B: bridge   D+drag: pen loop   "
            f"Ctrl+Z: undo   Esc / Enter / RMB: exit")


def _mark_dirty(_scene=None, _depsgraph=None):
    draw.DIRTY[0] = True
    draw.CHANGES[0] += 1
    draw.EXTERNAL[0] = True


def _tag_all(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


# The running session and its draw handlers. They are kept here, on the module, and not only on
# the operator: Blender can drop the operator without warning (file load, add-on disabled),
# and then only the module is left to clean up.
_SESSION = {"h_view": None, "h_px": None, "op": None}


# The settings of the mode that you can change without an undo step: the strip width with the wheel, and before Blender 5.3
# all of them, as a click in the sidebar makes none in Edit Mode there. Not Mirror and the others that come with something
# in the scene, an object or a modifier. Those go back together.
NO_STEP = ["strip_width"]
if bpy.app.version < (5, 3, 0):
    NO_STEP += ["extend_key", "pick_radius", "fill_radius", "weld_radius", "relax_radius", "relax_strength", "relax_border",
                "snap_edges", "snap_foreign", "cull_backfaces", "face_color", "face_opacity", "edge_color", "edge_opacity"]


def _no_step(settings):
    values = {name: getattr(settings, name) for name in NO_STEP}
    return {name: tuple(v) if name.endswith("_color") else v for name, v in values.items()}


def _before_undo(_scene=None, _depsgraph=None):
    if _SESSION["op"] is not None:
        _SESSION["op"].no_step = _no_step(_SESSION["op"].settings)


def _after_undo(_scene=None, _depsgraph=None):
    if _SESSION["op"] is not None:
        _SESSION["op"]._reconnect()
        _mark_dirty()


HANDLERS = (("depsgraph_update_post", _mark_dirty), ("undo_pre", _before_undo), ("redo_pre", _before_undo),
            ("undo_post", _after_undo), ("redo_post", _after_undo))


def _remove_handlers():
    _SESSION["op"] = None
    for name, handler in HANDLERS:
        if handler in getattr(bpy.app.handlers, name):
            getattr(bpy.app.handlers, name).remove(handler)
    for key in ("h_view", "h_px"):
        h = _SESSION[key]
        if h is not None:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
            except (ValueError, RuntimeError):
                pass
            _SESSION[key] = None


def shutdown_session():
    """End a running session from outside the operator (add-on disabled, file loaded)."""
    _remove_handlers()
    try:
        wm = bpy.context.window_manager
        if getattr(wm, "om3d_topo_running", False):
            wm.om3d_topo_running = False
            for win in wm.windows:
                win.workspace.status_text_set(None)
    except (AttributeError, RuntimeError):
        pass


def old_version():
    """The module of version 0.8.4 or older, if that is switched on. It has another extension id, so
    Blender keeps it next to this one, and its settings and operators have the same names. Only
    one of the two can be on: see _take_over in __init__.py."""
    return next((m for m in bpy.context.preferences.addons.keys() if m.split(".")[-1] == "om3d_topo_draw"), None)


def _is_prop(obj):
    """A mesh with faces that was never a retopo mesh. Not when it is in Edit Mode: starting
    from there says it is the one to draw on."""
    return (obj is not None and obj.type == "MESH" and obj.mode != "EDIT"
            and not obj.get(RETOPO_TAG) and len(obj.data.polygons) > 0)


class OM3D_OT_retopo_draw(TopoSymmetryMixin, TopoQuadMixin, TopoEditMixin, TopoToolsMixin, bpy.types.Operator):
    """Toggle Retopo Draw mode: draw retopology on the reference mesh"""
    bl_idname = "om3d.retopo_draw"
    bl_label = "Retopo Draw"
    bl_options = {"REGISTER"}  # undo steps are pushed per action, see _undo_push
    NAV_EVENTS = NAV_EVENTS
    MOVE_EVENTS = MOVE_EVENTS

    # ------------------------------------------------------------ setup
    def invoke(self, context, event):
        if old_version() is not None:
            self.report({"WARNING"}, "Turn off the old version of Retopo Draw first")
            return {"CANCELLED"}
        wm = context.window_manager
        if wm.om3d_topo_running:
            # Button clicked again: ask the running session to exit.
            wm.om3d_topo_running = False
            _tag_all(context)
            return {"FINISHED"}

        if context.area is None or context.area.type != "VIEW_3D":
            self.report({"WARNING"}, "Run Retopo Draw from the 3D Viewport")
            return {"CANCELLED"}
        settings = context.scene.om3d_topo
        ref = settings.reference
        if ref is None or ref.type != "MESH":
            self.report({"WARNING"}, "Pick a reference mesh in the OM3D sidebar tab first")
            return {"CANCELLED"}
        if context.active_object == ref and ref.mode != "OBJECT" and not ref.hide_viewport:
            bpy.ops.object.mode_set(mode="OBJECT")  # so the tree has its latest edits
        # always a new tree at the start of a session; Live Conform then shares it
        self.surface = surface.get(context, ref, fresh=True)
        if self.surface is None or ref.name not in context.view_layer.objects:
            self.report({"WARNING"}, surface.problem(context, ref))
            return {"CANCELLED"}

        self.area = context.area
        self.space = self.area.spaces.active
        self.region = next(r for r in self.area.regions if r.type == "WINDOW")
        self.rv3d = self.region.data
        self.settings = settings
        self.ref = ref
        active = context.active_object
        own = ties.other_reference(active, ref, context.scene)
        if active != ref and own is not None:
            self.report({"INFO"}, f"{active.name} stays on {own.name}. New mesh for {ref.name}")
        elif active != ref and _is_prop(active):
            self.report({"INFO"}, f"Drawing on a new mesh. To draw on '{active.name}', start from its Edit Mode")
        self.obj = self._get_or_create_retopo(context, ref)
        if self.obj is None:
            self.report({"WARNING"}, f"'{active.name}' is switched off in the Outliner (monitor icon). "
                                     "Switch it on first")
            return {"CANCELLED"}
        self.uids = context.scene.session_uid, self.obj.session_uid  # they stay the same through undo
        drawn_before = self.obj.get(RETOPO_TAG)
        ties.tag(self.obj, ref)
        mods.sync_ref_lock(context.scene)
        try:
            if drawn_before:  # Mirror and Surface Offset: the panel goes by the mesh
                mods.set_panel(settings, self.obj)
                mods.point_to(self.obj, ref)
            else:             # and a new mesh goes by the panel
                mods.sync(context, self.obj)
        except Exception:
            import traceback
            traceback.print_exc()

        self._bm = None
        self.state = "IDLE"
        self.tab_held = False
        self.no_step = {}
        self.mouse = self._event_mouse(event)
        self.proj = {}
        self.proj_key = None
        self.hint = ""
        self.show_brush = False
        self.ext = None
        self.relax_moved = False
        self._clear_hover()
        self._tools_init()
        self.drag_multi = None
        self._surface_guard_init()
        self._mirror_init()
        self.snap_hits, self.snap_own = {}, {}
        self.start_cos, self.start_new = {}, []  # what this drag moved (vert -> its place before) and made
        self.snap_pts = []
        self.snap_segs = []
        self.snap_verts, self.snap_edges, self.snap_boxes = [], [], None
        self.snap_sees = None
        self.ext_button = None
        self.autosaved_at = time.monotonic()

        self.tint = None  # what to draw of the mesh, worked out again when it changed
        draw.DIRTY[0] = True

        # one owner for Blender's Retopology overlay: overlay.py saves the user's value
        # and gives it back once neither Retopo Draw nor plain Edit Mode needs it
        ov_mod.claim_retopology(self.area.spaces.active)

        try:
            _remove_handlers()  # never two sets, even after an unclean exit
            _SESSION["h_view"] = bpy.types.SpaceView3D.draw_handler_add(
                draw.draw_view, (self,), "WINDOW", "POST_VIEW")
            _SESSION["h_px"] = bpy.types.SpaceView3D.draw_handler_add(
                draw.draw_px, (self,), "WINDOW", "POST_PIXEL")
            for name, handler in HANDLERS:
                getattr(bpy.app.handlers, name).append(handler)
            _SESSION["op"] = self

            wm.om3d_topo_running = True
            self.workspace = context.workspace  # the text is stored on it, even after a switch
            self.keys_shown = None
            self._show_keys()
            self._refresh(event)
            _tag_all(context)
        except Exception:
            # anything going wrong here must not leave handlers or the running flag behind
            import traceback
            traceback.print_exc()
            self._finish(context)
            self.report({"ERROR"}, "Retopo Draw couldn't start. See the system console.")
            return {"CANCELLED"}
        # an undo step for "the session has started": without it the first Ctrl+Z after
        # the first action goes back to before the retopo object existed
        self._undo_push("Start")
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def cancel(self, context):
        # Blender calls this when it ends the operator itself (file load, window closed, quit)
        self._finish(context)

    def _get_or_create_retopo(self, context, ref):
        """The mesh to draw on, in Edit Mode. None when Blender can't change the mode of the active
        object, because its monitor icon is off."""
        obj = context.active_object
        # never draw into the reference: not the object, not a linked duplicate sharing its
        # mesh, and not library data (edits there are lost on reload). Nor into a prop that
        # just happens to be active, nor into the retopo mesh of another reference
        unusable = (obj is None or obj == ref or obj.type != "MESH" or obj.data == ref.data
                    or obj.library is not None or obj.data.library is not None or _is_prop(obj)
                    or ties.other_reference(obj, ref, context.scene) is not None)
        if obj is not None and obj.hide_viewport and obj.mode != ("OBJECT" if unusable else "EDIT"):
            return None
        if obj is not None and obj.mode != "OBJECT" and unusable:
            bpy.ops.object.mode_set(mode="OBJECT")
        if unusable:
            me = bpy.data.meshes.new(ref.name + "_retopo")
            obj = bpy.data.objects.new(me.name, me)
            coll = context.collection or context.scene.collection
            coll.objects.link(obj)
            for o in context.selected_objects:
                o.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj
        if obj.mode != "EDIT":
            bpy.ops.object.mode_set(mode="EDIT")
        return obj

    def _reconnect(self):
        """Blender's undo list also holds steps with the whole file, one for every time something was
        made or deleted (Separate, or another add-on), and from 5.3 on when Mirror was switched too.
        Undo and redo past such a step replace the scene and the mesh, so get them again."""
        scene, obj = self.uids
        for s in bpy.data.scenes:
            if s.session_uid == scene:
                self.settings = s.om3d_topo
                now = _no_step(self.settings)
                for name, value in self.no_step.items():  # Ctrl+Z is for the mesh, see NO_STEP
                    if now[name] != value:
                        setattr(self.settings, name, value)
        for o in bpy.data.objects:
            if o.session_uid == obj:
                self.obj = o
                if o.mode == "EDIT":
                    self._restored = {conform.key(v.co) for v in self.bm.verts}

    # ------------------------------------------------------------ helpers
    @property
    def bm(self):
        # Keep ONE BMesh wrapper for the session. Since Blender 5.2 each fresh
        # from_edit_mesh() call invalidates element refs from the previous one.
        # A native undo replaces the edit mesh, which makes the wrapper invalid,
        # so it gets re-acquired here.
        bm = self._bm
        if bm is None or not bm.is_valid:
            bm = self._bm = bmesh.from_edit_mesh(self.obj.data)
            draw.CHANGES[0] += 1
        return bm

    def _commit(self, topology=True):
        bmesh.update_edit_mesh(self.obj.data, loop_triangles=topology, destructive=topology)
        draw.DIRTY[0] = True
        draw.CHANGES[0] += 1

    def _undo_push(self, what):
        try:
            bpy.ops.ed.undo_push(message="Retopo Draw: " + what)
        except Exception:
            pass

    def _event_mouse(self, event):
        return Vector((event.mouse_x - self.region.x, event.mouse_y - self.region.y))

    def _ext_held(self, event):
        if self.settings.extend_key == "ALT":
            return event.alt
        return self.tab_held

    def _alt_click(self, event):
        """Alt and a mouse button, when the mode doesn't need Alt itself. That's for Blender: some keymaps
        turn and zoom the view with it."""
        return event.alt and event.type in {"LEFTMOUSE", "RIGHTMOUSE"} and self.settings.extend_key != "ALT"

    def _clear_hover(self):
        self.hover_vert = None
        self.hover_edge = None
        self.hover_face = None
        self.hover_chain = None
        self.ext_edge = None
        self.hover_ring = None
        self.fill_quad = None
        self.fill_hole = None
        self.delete_mode = False
        self.draw_vert = None
        self.draw_face = None
        self.draw_quad = None
        self.draw_lines = None     # list of world-space segment endpoints
        self.draw_lines_kind = None

    def _to_world(self, v):
        return self.obj.matrix_world @ v.co

    def _to_local(self, world):
        return self.obj.matrix_world.inverted_safe() @ world

    def _view_ray(self, co2d):
        origin = view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, co2d)
        direction = view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, co2d)
        if self.rv3d.view_perspective == "CAMERA" and not self.rv3d.is_perspective:
            # Blender gives a point halfway the camera's clip range, so behind the model: go to its start
            origin -= self.rv3d.perspective_matrix.inverted_safe().col[2].xyz
        return origin, direction

    def _ray_ref(self, co2d):
        """World-space hit on the reference surface under a screen point."""
        origin, direction = self._view_ray(co2d)
        return self.surface.ray(origin, direction)

    def _snap(self, world, *ends):
        return self.surface.snap(world, *ends)

    def _surface_normal(self, world):
        return self.surface.normal(world)

    def _screen(self, world):
        return view3d_utils.location_3d_to_region_2d(self.region, self.rv3d, world)

    def _visible(self, world, co2d, slack=None, corners=()):
        origin, _ = self._view_ray(co2d)
        if slack is None and not self.rv3d.is_perspective:
            # the origin is out at the clip end, so go by the zoom: 0.35% of the width of the view
            slack = 0.007 / self.rv3d.perspective_matrix.row[0].xyz.length
        return self.surface.visible(world, origin, slack, corners)

    def _project_all(self):
        """Screen position of every vert in view. Kept until the mesh, the object or the view
        changes, so call _commit after moving verts."""
        bm = self.bm
        w, h = self.region.width, self.region.height
        view, mw = self.rv3d.perspective_matrix.copy(), self.obj.matrix_world.copy()
        # the counts and is_valid catch verts made or removed since the last _commit
        key = (draw.CHANGES[0], len(bm.verts), len(bm.edges), len(bm.faces), w, h, view, mw)
        if key == self.proj_key and all(v.is_valid for v in self.proj):
            return
        self.proj_key = key
        proj = {}
        # view3d_utils.location_3d_to_region_2d, without reading the region again per vert
        full = view @ mw
        for v in bm.verts:
            if v.hide:
                continue
            p = full @ v.co.to_4d()
            if p.w <= 0.0:
                continue
            x, y = (1.0 + p.x / p.w) * w * 0.5, (1.0 + p.y / p.w) * h * 0.5
            if 0 <= x <= w and 0 <= y <= h:
                proj[v] = Vector((x, y))
        self.proj = proj

    def draw_tint(self, context):
        """Draw the mesh the way overlay.py does outside the mode. The draw callback calls this."""
        s = self.settings
        if draw.DIRTY[0] or self.tint is None:  # any change in the scene sets DIRTY
            self.tint = ov_mod._build(self.obj, s, self.bm)
            draw.DIRTY[0] = False
        return ov_mod.draw_mesh(context, context.region_data, s, self.obj, self.tint)

    # ------------------------------------------------------------ hover
    def _segments(self, verts, closed):
        pts = [self._to_world(v) for v in verts]
        segs = []
        n = len(pts)
        for i in range(n if closed else n - 1):
            segs += [pts[i], pts[(i + 1) % n]]
        return segs

    def _unless_hidden(self, edge):
        """The edge, or None when all its faces are hidden with H: deleting or cutting it would change those.
        You still see such an edge where the faces next to a hidden part were deleted."""
        if edge is None or not edge.link_faces or core.seen_faces(edge):
            return edge
        self.hint = "The faces of this edge are hidden with H (Alt+H shows them)"
        return None

    def _refresh(self, event):
        self._clear_hover()
        self._project_all()
        self._refresh_mark()
        s = self.settings
        ctrl, shift, ext = event.ctrl, event.shift, self._ext_held(event)
        k = ext_key_name(s)
        self.show_brush = False
        self.show_strip = False

        if ctrl and shift:
            self.delete_mode = True
            self.hint = "DELETE: click or drag across faces   click an edge: whole loop"
            self.hover_vert, edge, self.hover_face = self._pick_any()
            self.hover_edge = self._unless_hidden(edge)
            if self.hover_edge is not None:
                info = self._loop_info(self.hover_edge)
                self.draw_lines = self._loop_lines(info)
                self.draw_lines_kind = "DELETE"
                if info[2]:
                    self.hint = (f"DELETE BORDER LOOP: click removes its {core.counted(len(info[2]), 'face')}   "
                                 f"LMB drag: delete faces   MMB drag: move loop")
                else:
                    self.hint = (f"DELETE EDGE LOOP ({core.counted(len(info[0]), 'edge')}): click   "
                                 f"LMB drag: delete faces   MMB drag: move loop")
        elif ext:
            edge, _t = self._pick_visible_edge(s.pick_radius, open_only=True)
            if edge is not None:
                self.ext_edge = edge
                if ctrl:
                    verts, closed = core.boundary_chain(edge)
                    self.hint = f"EXTEND LOOP: drag ({core.counted(len(verts) - (0 if closed else 1), 'edge')})"
                else:
                    verts, closed = list(edge.verts), False
                    self.hint = "EXTEND: LMB drag the edge   MMB drag: the whole border loop"
                self.hover_chain = (verts, closed)
                self.draw_lines = self._segments(verts, closed)
                self.draw_lines_kind = "EXTEND"
            else:
                self.show_strip = True
                self.hint = (f"{k}+drag: draw a quad strip ({s.strip_width}px)   {k}+Wheel: strip width   "
                             f"hover a border edge to extend")
        elif ctrl:
            edge, t = self._pick_visible_edge(s.pick_radius * 2)
            self.hint = "INSERT LOOP: hover an edge, click to cut"
            edge = self._unless_hidden(edge)
            if edge is not None:
                t = min(max(t, 0.05), 0.95)
                if abs(t - 0.5) < 0.12:  # snap to the middle near the center
                    t = 0.5
                    self.hint = "INSERT LOOP (centered): click to cut"
                edges, faces, closed = core.edge_ring(edge)
                A, B = core.ring_sides(edges, faces, edge.verts[0], edges.index(edge))
                self.hover_ring = (edges, faces, closed, A, B, t)
                mw = self.obj.matrix_world
                pts = [mw @ a.co.lerp(b.co, t) for a, b in zip(A, B)]
                if len(pts) == 1:
                    self.draw_vert = pts[0]
                segs = []
                n = len(pts)
                for i in range(len(faces)):
                    segs += [pts[i], pts[(i + 1) % n]]
                self.draw_lines = segs
                self.draw_lines_kind = "RING"
        elif shift:
            self.hint = "FILL: click   RELAX: drag"
            near, sees = self._near(s.fill_radius), self._sees()
            hole, across = self._hole_under_mouse(near, sees), []
            if hole is not None and self._across(hole):
                hole, across = None, [hole]

            def accept(vs, reuse):
                # inside a bigger hole only quads that clearly belong win over the hole
                # fill: one using your dot, or one closing a notch (3 border edges + 1 new)
                if hole is not None and reuse < 3 and all(v.link_edges for v in vs):
                    return False
                if self._across(vs):
                    across.append(vs)
                    return False
                return True

            quad = core.find_fill_quad(self.bm, near, self.mouse, s.fill_radius, accept=accept, visible=sees)
            if quad is not None:
                self.fill_quad = quad
            elif hole is not None and len(hole) == 4:
                self.fill_quad = hole
            elif hole is not None:
                # never patch part of a bigger hole with a stray quad
                self.fill_hole = hole
                pts = [self._to_world(v) for v in hole]
                self.draw_lines = self._poly_segments(pts, True)
                self.draw_lines_kind = "HOVER"
                n = len(hole)
                self.hint = (f"FILL HOLE ({n} edges): click to grid fill   RELAX: drag" if n % 2 == 0
                             else f"HOLE HAS {n} EDGES: grid fill needs an even count   RELAX: drag")
            elif across:
                self.hint = "With Mirror on, a face can't cross the center line: put dots on it   RELAX: drag"
        else:
            self.hint = ""
            self.hover_vert, self.hover_edge, self.hover_face = self._pick_any()
            e = self.hover_edge
            if e is not None:
                self.draw_lines = [self._to_world(v) for v in e.verts]
                self.draw_lines_kind = "HOVER"
                if core.is_open_edge(e):
                    self.hint = f"BORDER EDGE: drag to move   F: grid fill   B: bridge   {k}+drag: extend"
                else:
                    self.hint = "EDGE: drag to move"
            elif self.hover_face is not None:
                self.hint = "FACE: drag to move"

        if self.hover_vert is not None:
            self.draw_vert = self._to_world(self.hover_vert)
        if self.hover_face is not None:
            self.draw_face = [self._to_world(v) for v in self.hover_face.verts]
        if self.fill_quad is not None:
            self.draw_quad = [self._to_world(v) for v in self.fill_quad]
        if self.d_held:
            self.hint = "PEN: drag on the surface to draw a loop or strip"
        elif self.bridge_a is not None and not self.hint:
            self.hint = "BRIDGE: press B over the second border (Esc cancels)"
        self.area.tag_redraw()

    # ------------------------------------------------------------ dots / verts
    def _place_dot(self):
        hit = self._ray_ref(self.mouse)
        if hit is None:
            return False
        v = self.bm.verts.new(self._to_local(hit))
        self._mirror_fix(v, near=True)
        self._commit()
        self.start_new = [v]
        self._start_vert_drag(v, new=True)
        return True

    def _is_drag(self):
        """Nothing moves until the mouse has gone DRAG_THRESHOLD px, so a click may wobble a little."""
        self.dragged = self.dragged or (self.mouse - self.press_mouse).length > DRAG_THRESHOLD
        return self.dragged

    def _start_vert_drag(self, v, new=False):
        self.drag_vert = v
        self.drag_new = new
        co = self._screen(self._to_world(v))
        self.drag_offset = (co - self.mouse) if co is not None else Vector((0.0, 0.0))
        self.press_mouse = self.mouse.copy()
        self.dragged = False
        self.start_cos = {v: v.co.copy()}
        # a fresh dot can go anywhere (it snaps onto the center line when near it);
        # an existing vert that sits on the center line slides along it
        self.drag_mirror = (False, 0.0) if new else self._mirror_state([v]).get(v, (False, 0.0))
        self._snap_begin([v])
        self.state = "DRAG_VERT"

    def _drag_vert_move(self):
        v = self.drag_vert
        if v is None or not v.is_valid or not self._is_drag():
            return
        sp = self.mouse + self.drag_offset
        self._snap_reset_marks()
        if not self._snap_apply(v, self._snap_find(sp, self.drag_mirror)):
            hit = self._ray_ref(sp)
            if hit is not None:
                v.co = self._to_local(hit)
                locked, side = self.drag_mirror
                self._mirror_fix(v, locked=locked, side=side, near=not locked)
        self._commit(topology=False)  # also with no surface under the mouse: it may have let go of a snap
        self.draw_vert = self._to_world(v)

    def _weld(self, v, exclude):
        """Merge v into a nearby visible vert. Returns the vert it merged into."""
        self._project_all()
        co = self.proj.get(v)
        if co is None:
            return None
        r = self.settings.weld_radius
        cands = {u: c for u, c in self.proj.items()
                 if u not in exclude and u is not v
                 and (c - co).length <= r
                 and self._visible(self._to_world(u), c)}
        target = core.pick_vert(cands, co, r)
        if target is not None:
            bmesh.ops.pointmerge(self.bm, verts=[v, target], merge_co=target.co.copy())
        return target

    def _drag_vert_end(self):
        v = self.drag_vert
        if v is not None and v.is_valid and self.dragged:
            self._snap_commit()
        else:
            self.snap_hits = {}
            self._snap_reset_marks()
        self._commit()
        self.state = "IDLE"
        self.drag_vert = None
        if self.drag_new:
            self._undo_push("Add dot")
        elif self.dragged:
            self._undo_push("Move vert")

    # ------------------------------------------------------------ fill / delete
    def _fill(self, verts):
        if not verts or not all(v.is_valid for v in verts) or self._new_face(verts) is None:
            return
        self._commit()
        self._undo_push("Fill quad")

    def _delete(self, push=True):
        bm = self.bm
        if self.hover_vert is not None and self.hover_vert.is_valid:
            core.delete_vert_clean(bm, self.hover_vert)
        elif self.hover_edge is not None and self.hover_edge.is_valid:
            self._delete_edge(self.hover_edge)
        elif self.hover_face is not None and self.hover_face.is_valid:
            core.delete_face_clean(bm, self.hover_face)
        else:
            return False
        self._commit()
        if push:
            self._undo_push("Delete")
        return True

    # ------------------------------------------------------------ extend
    def _extend_start(self):
        if self.hover_chain is None:
            return
        verts, closed = self.hover_chain
        if not all(v.is_valid for v in verts) or len(verts) < 2:
            return
        st = self._mirror_state(verts)
        if st and all(locked for locked, _side in st.values()):  # on the center line
            if self.ext_edge.link_faces:
                self._warn("EXTEND: with Mirror on, the mirrored half goes on from the center line")
                return
            st = {}  # a loose row of edges
        res = core.extrude_chain(self.bm, verts, closed)
        if res is None:
            return
        new, faces = res
        screen = [self._screen(self._to_world(v)) for v in verts]
        self.ext = {
            "base": verts, "new": new, "faces": faces, "closed": closed,
            "screen": screen, "starts": self._starts(verts, screen),
        }
        self.press_mouse = self.mouse.copy()
        self.start_new = new
        self.ext["mirror"] = [st.get(v, (False, 0.0)) for v in verts]
        self._snap_begin(set(verts) | set(new))
        self._commit()
        self.state = "EXTEND"

    def _extend_move(self):
        ext = self.ext
        self._drag_verts(ext["new"], ext["screen"], ext["starts"], ext["mirror"], self.mouse - self.press_mouse)
        self.draw_lines = self._segments([n for n in ext["new"] if n.is_valid], ext["closed"])
        self.draw_lines_kind = "EXTEND"

    def _extend_end(self):
        ext, self.ext = self.ext, None
        bm = self.bm
        self.state = "IDLE"
        # new verts that found no surface, past the outline of the model for example, are still on the old ones
        still = {n: v for n, v in zip(ext["new"], ext["base"]) if n.is_valid and v.is_valid and n not in self.snap_hits
                 and self.surface.local_distance(self._to_world(n), self._to_world(v)) <= self.surface.seam_eps}
        if (self.mouse - self.press_mouse).length <= DRAG_THRESHOLD or len(still) == len(ext["new"]):
            self.snap_hits = {}
            self._snap_reset_marks()
            for n in ext["new"]:
                if n.is_valid:
                    bm.verts.remove(n)
            self._commit()
            return
        for f in ext["faces"]:
            if f.is_valid:
                self._orient(f)
        # new verts that snapped onto existing verts or edges while dragging merge into them
        self._snap_commit()
        bmesh.ops.weld_verts(bm, targetmap=still)
        self._commit()
        self._undo_push("Extend loop" if len(ext["base"]) > 2 else "Extend")

    # ------------------------------------------------------------ edge loop insert
    def _insert_loop(self):
        if self.hover_ring is None:
            return
        edges, faces, closed, A, B, t = self.hover_ring
        if not all(e.is_valid for e in edges) or not all(f.is_valid for f in faces):
            return
        seam = [self._mirror_on() and self._on_plane(a) and self._on_plane(b) for a, b in zip(A, B)]
        new = core.insert_loop(self.bm, edges, faces, A, B, t)
        beside = [*zip(A, B)]
        for v in new[len(A):]:  # where the loop crosses itself
            beside.append([e.other_vert(v) for e in v.link_edges])
            seam.append(False)
        mw = self.obj.matrix_world
        inv = mw.inverted_safe()
        for v, ends, on_seam in zip(new, beside, seam):
            v.co = inv @ self._snap(mw @ v.co, *(mw @ end.co for end in ends))
            if on_seam:
                self._mirror_fix(v, locked=True)
        self._commit()
        self._undo_push("Insert loop")

    # ------------------------------------------------------------ relax
    def _relax_step(self):
        s = self.settings
        r = float(s.relax_radius)
        self._project_all()
        weights = {}
        mouse, strength = self.mouse, s.relax_strength
        for v, co in self._near(r).items():
            if not v.link_edges or not self._visible(self._to_world(v), co):
                continue
            f = 1.0 - (co - mouse).length / r
            weights[v] = f * f * (3.0 - 2.0 * f) * strength
        new = core.relax_positions(weights, s.relax_border)
        if not new:
            return
        mw = self.obj.matrix_world
        inv = mw.inverted_safe()
        st = self._mirror_state(new.keys())
        for v, co in new.items():
            self.start_cos.setdefault(v, v.co.copy())
            v.co = inv @ self._snap(mw @ co, mw @ v.co)
            locked, side = st.get(v, (False, 0.0))
            self._mirror_fix(v, locked=locked, side=side, near=False)
        self._commit(topology=False)
        self.relax_moved = True

    # ------------------------------------------------------------ cancel
    def _cancel_drag(self):
        """Esc or a right click with the button still down: as if the drag never started. Only what a
        delete stroke has deleted by then stays deleted, as one undo step."""
        if self.state == "DEL_DRAG":
            self._quad_release()
            return
        for v, co in self.start_cos.items():
            if v.is_valid:
                v.co = co
        for v in self.start_new:
            if v.is_valid:
                self.bm.verts.remove(v)
        self.snap_hits = {}
        self._snap_reset_marks()
        self.drag_vert = self.drag_multi = self.multi_button = None
        self.ext = self.ext_button = self.stroke = self.press_hole = None
        self.state = "IDLE"
        self._commit()

    # ------------------------------------------------------------ modal
    def _viewport_there(self, context):
        """Is the viewport still on screen? Maximizing it (Ctrl+Space) and going back puts all that's in
        it in another area, so then the session moves along."""
        for a in context.screen.areas:
            if a.type == "VIEW_3D" and (a == self.area or a.spaces.active == self.space):
                if a != self.area:
                    self.area, self.keys_shown = a, None  # Blender emptied the status bar
                return True
        return False

    def _in_viewport(self, event):
        """Is the mouse on the drawing, and not on one of Blender's panels or its navigation gizmo?
        Only asked between two actions, so the session also moves on to the view the mouse is in:
        Quad View has four, and closing it removes three of them."""
        x, y = event.mouse_x, event.mouse_y
        under = [r for r in self.area.regions if r.x <= x < r.x + r.width and r.y <= y < r.y + r.height]
        if not under or any(r.type != "WINDOW" for r in under):
            return False
        if self.region != under[0]:
            self.region, self.rv3d = under[0], under[0].data
        return not self._on_gizmo(event)

    def _on_gizmo(self, event):
        """Blender's navigation gizmo at the top right: the ball with the axes, and the buttons under
        it. They are laid out here the way Blender does it (view3d_gizmo_navigate.cc)."""
        space, prefs = self.area.spaces.active, bpy.context.preferences
        if space is None or not (space.show_gizmo and space.show_gizmo_navigate):
            return False
        view, scale = prefs.view, prefs.system.ui_scale or 1.0
        _left, _bottom, right, top = draw.free_part(self.area, self.region)
        mouse, axes = self._event_mouse(event), view.mini_axis_type
        radius, step = view.gizmo_size_navigate_v3d / 2 * scale, 30.0 * scale
        away = radius + 10.0 * scale
        if axes == "GIZMO" and (mouse - Vector((right - away, top - away))).length <= radius:
            return True
        if not view.show_navigate_ui:
            return False
        first = top - {"GIZMO": away * 2.1, "NONE": step * 0.75}.get(
            axes, 50.0 * scale + 2.0 * view.mini_axis_size * prefs.system.pixel_size)
        last = first - step * (1 if self.rv3d.lock_rotation else 3)  # zoom and pan, then camera and perspective
        return (abs(mouse.x - (right - step * 0.75)) <= 14.0 * scale
                and last - 14.0 * scale <= mouse.y <= first + 14.0 * scale)

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception:
            import traceback
            traceback.print_exc()
            try:
                self.report({"ERROR"}, "Retopo Draw hit an error and stopped. See the system console.")
            except Exception:
                pass
            return self._finish(context)

    def _modal(self, context, event):
        wm = context.window_manager
        if not self._viewport_there(context):
            self.report({"INFO"}, "Retopo Draw has ended: its viewport isn't on screen any more")
            return self._finish(context)
        try:
            alive = (self.obj.mode == "EDIT" and wm.om3d_topo_running
                     and context.view_layer.objects.active == self.obj)
        except ReferenceError:
            alive = False
        if not alive:
            return self._finish(context)
        if self.state in TOOL_STATES and self._tool_alive():
            return self._modal_tool(event)
        if self.state == "IDLE" and event.type == "MOUSEMOVE":
            # The knife, a loop cut or a G drag keeps the mouse moves to itself until it's done, so none is
            # at work now. An add-on that runs all the time and only listens (a key display) passes them on.
            self._show_keys()
            self._check_foreign()
            self._autosave(context)

        if (event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"} and self.state == "IDLE"
                and self._ext_held(event) and self._in_viewport(event)):
            s = self.settings
            f = 1.1 if event.type == "WHEELUPMOUSE" else 1 / 1.1
            s.strip_width = max(8, min(400, round(s.strip_width * f) + (1 if f > 1 else -1)))
            self.mouse = self._event_mouse(event)
            self._refresh(event)
            return {"RUNNING_MODAL"}
        if self.state == "IDLE" and event.value == "PRESS" and event.type in {"LEFTMOUSE", "MIDDLEMOUSE"}:
            self.start_cos, self.start_new = {}, []
        if event.type == "MIDDLEMOUSE":
            # Ctrl+Shift+MMB drag on an edge moves its edge loop (Maya)
            if (event.value == "PRESS" and self.state == "IDLE" and event.ctrl and event.shift
                    and self._in_viewport(event)):
                self.mouse = self._event_mouse(event)
                self._refresh(event)
                if self._cs_mmb_press():
                    self.area.tag_redraw()
                    return {"RUNNING_MODAL"}
            elif (event.value == "RELEASE" and self.state == "DRAG_MULTI"
                    and getattr(self, "multi_button", None) == "MIDDLEMOUSE"):
                self.mouse = self._event_mouse(event)
                self._multi_end()
                self._refresh(event)
                return {"RUNNING_MODAL"}
            # extend key + MMB drag on a border edge extends its whole border loop (Maya)
            if (event.value == "PRESS" and self.state == "IDLE" and self._ext_held(event)
                    and self._in_viewport(event)):
                self.mouse = self._event_mouse(event)
                self._refresh(event)
                e = self.ext_edge
                if e is not None and e.is_valid:
                    self.hover_chain = core.boundary_chain(e)
                    self.ext_button = "MIDDLEMOUSE"
                    self._extend_start()
                    if self.state == "EXTEND":
                        self.area.tag_redraw()
                        return {"RUNNING_MODAL"}
                    self.ext_button = None
            elif event.value == "RELEASE" and self.state == "EXTEND" and self.ext_button == "MIDDLEMOUSE":
                self.mouse = self._event_mouse(event)
                self.ext_button = None
                self._extend_end()
                self._refresh(event)
                return {"RUNNING_MODAL"}
        if event.type in NAV_EVENTS or (event.type.startswith("NUMPAD_")
                                        and event.type != "NUMPAD_ENTER"):
            return {"PASS_THROUGH"}
        idle = self.state == "IDLE"
        if idle and not self._in_viewport(event):
            self.show_brush = False
            if event.value == "PRESS":
                self.keys_shown = None
            # a key let go outside the viewport must not stay "held"
            if event.value == "RELEASE":
                if event.type == "TAB":
                    self.tab_held = False
                elif event.type == "D":
                    self.d_held = False
            return {"PASS_THROUGH"}
        if idle and self._alt_click(event):
            self.keys_shown = None
            return {"PASS_THROUGH"}

        self.mouse = self._event_mouse(event)

        if event.type == "TAB" and self.settings.extend_key == "TAB":
            if event.value == "PRESS":
                self.tab_held = True
            elif event.value == "RELEASE":
                self.tab_held = False
            if idle:
                self._refresh(event)
            return {"RUNNING_MODAL"}

        if event.type in MOD_KEYS:
            if idle:
                self._refresh(event)
            return {"PASS_THROUGH"}

        if event.type == "D" and idle:
            if event.value == "RELEASE":
                self.d_held = False
            elif event.ctrl or event.shift or event.alt:
                return {"PASS_THROUGH"}  # Shift+D, Alt+D... are Blender's own shortcuts
            elif event.value == "PRESS":
                self.d_held = True
            self._refresh(event)
            return {"RUNNING_MODAL"}

        if event.type in MOVE_EVENTS:
            if self.state == "DRAG_VERT":
                self._drag_vert_move()
            elif self.state == "DRAG_MULTI":
                self._multi_move()
            elif self.state in QUAD_STATES:
                self._quad_move()
            elif self.state == "EXTEND":
                self._extend_move()
            elif self.state == "SHIFT_PRESS":
                if (self.mouse - self.press_mouse).length > DRAG_THRESHOLD:
                    self.state = "RELAX"
                    self.fill_quad = self.draw_quad = None
                    self.press_hole = None
                    self._relax_step()
            elif self.state == "RELAX":
                self._relax_step()
            else:
                if event.type == "MOUSEMOVE":  # the points of a pen in between are never shown
                    self._refresh(event)
                return {"PASS_THROUGH"}
            self.area.tag_redraw()
            return {"RUNNING_MODAL"}

        if event.type == "LEFTMOUSE":
            if event.value == "PRESS" and idle:
                ext = self._ext_held(event)
                if self.d_held:
                    self._pen_begin()
                    return {"RUNNING_MODAL"}
                elif event.ctrl and event.shift:
                    self._cs_press()
                elif ext:
                    if self.hover_chain is not None:
                        self.ext_button = "LEFTMOUSE"
                        self._extend_start()
                    else:
                        self._strip_begin()
                elif event.ctrl:
                    self._insert_loop()
                elif event.shift:
                    self.press_mouse = self.mouse.copy()
                    self.press_quad = self.fill_quad
                    self.press_hole = self.fill_hole
                    self.relax_moved = False
                    self.state = "SHIFT_PRESS"
                elif self.hover_vert is not None and self.hover_vert.is_valid:
                    self._start_vert_drag(self.hover_vert)
                elif self.hover_edge is not None and self.hover_edge.is_valid:
                    self._start_multi_drag(self.hover_edge.verts, "edge")
                elif self.hover_face is not None and self.hover_face.is_valid:
                    self._start_multi_drag(self.hover_face.verts, "face")
                else:
                    self._place_dot()
            elif event.value == "RELEASE":
                if self.state == "DRAG_VERT":
                    self._drag_vert_end()
                elif self.state == "DRAG_MULTI":
                    self._multi_end()
                elif self.state in QUAD_STATES:
                    self._quad_release()
                elif self.state == "EXTEND":
                    self._extend_end()
                elif self.state == "SHIFT_PRESS":
                    self.state = "IDLE"
                    hole = getattr(self, "press_hole", None)
                    self.press_hole = None
                    if hole is not None:
                        if len(hole) % 2 == 0 and all(v.is_valid for v in hole):
                            self._grid_start(hole)
                            return {"RUNNING_MODAL"}
                    else:
                        self._fill(self.press_quad)
                elif self.state == "RELAX":
                    self.state = "IDLE"
                    self._commit()
                    if self.relax_moved:
                        self._undo_push("Relax")
            if self.state == "IDLE":
                self._refresh(event)
            return {"RUNNING_MODAL"}

        if not idle:  # no other keys during a drag
            if event.value == "PRESS" and event.type in {"ESC", "RIGHTMOUSE"}:
                self._cancel_drag()
                self._refresh(event)
            return {"RUNNING_MODAL"}

        if event.type == "RIGHTMOUSE" and event.value == "PRESS" and event.ctrl and event.shift:
            try:
                bpy.ops.wm.call_panel(name="OM3D_PT_retopo_options", keep_open=True)
            except Exception:
                pass
            return {"RUNNING_MODAL"}

        plain = not (event.ctrl or event.shift or event.alt)
        if event.value == "PRESS" and plain:
            if event.type == "F" and self._grid_start():
                self.area.tag_redraw()
                return {"RUNNING_MODAL"}
            if event.type == "B" and self._bridge_key():
                self.area.tag_redraw()
                return {"RUNNING_MODAL"}
            if event.type == "ESC" and self.bridge_a is not None:
                self.bridge_a = None
                self.mark_lines = None
                self.hint = ""
                self.area.tag_redraw()
                return {"RUNNING_MODAL"}

        if event.value == "PRESS" and (
                event.type in {"ESC", "RET", "NUMPAD_ENTER"} or (event.type == "RIGHTMOUSE" and plain)):
            return self._finish(context)

        # Everything else (Ctrl+Z, K, Ctrl+R, G, E, X...) goes to Blender as usual.
        if event.value == "PRESS":
            self.keys_shown = None
        return {"PASS_THROUGH"}

    def _show_keys(self):
        """The mode's keys in the status bar. Written again when the extend key was changed, and after
        a press that went to Blender (keys_shown is None then): its tools clear the text at their end."""
        text = status_text(self.settings)
        if text != self.keys_shown:
            self.workspace.status_text_set(text)
            self.keys_shown = text

    def _autosave(self, context):
        now = time.monotonic()
        if not autosave.due(context, now - self.autosaved_at):
            return
        self.autosaved_at = now
        try:
            autosave.save(context)
        except (RuntimeError, OSError) as e:
            self.report({"WARNING"}, f"Retopo Draw couldn't write its recovery copy: {e}")

    def _finish(self, context):
        _remove_handlers()
        try:
            self.workspace.status_text_set(None)
        except Exception:
            pass
        try:
            context.window_manager.om3d_topo_running = False
        except Exception:
            pass
        try:
            if self.obj.mode == "EDIT":
                self._commit()
        except Exception:
            pass
        self._bm = None
        _tag_all(context)
        return {"FINISHED"}


class OM3D_OT_clear_dots(bpy.types.Operator):
    """Delete every loose dot (vert with no edges) on the retopo mesh"""
    bl_idname = "om3d.clear_dots"
    bl_label = "Clear Dots"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if (obj is None or obj.type != "MESH" or not obj.get(RETOPO_TAG)
                or obj == context.scene.om3d_topo.reference):
            cls.poll_message_set("Select a mesh you drew with Retopo Draw")
            return False
        return True

    def execute(self, context):
        obj = context.active_object
        if obj.mode == "EDIT":
            bm = bmesh.from_edit_mesh(obj.data)
            n = core.remove_loose_verts(bm)
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
        else:
            bm = bmesh.new()
            bm.from_mesh(obj.data)
            n = core.remove_loose_verts(bm)
            bm.to_mesh(obj.data)
            bm.free()
            obj.data.update()
        draw.DIRTY[0] = True
        self.report({"INFO"}, f"Cleared {core.counted(n, 'dot')}")
        return {"FINISHED"}
