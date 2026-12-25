# SPDX-License-Identifier: GPL-3.0-or-later
import math

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

MODE_BLUE = (0.45, 0.78, 1.0)
COL_FACE = (0.05, 0.38, 1.0)
COL_FACE_EDGE = (0.70, 0.90, 1.0, 1.0)
COL_DOT = (0.25, 0.85, 1.0, 1.0)
COL_HOVER = (1.0, 0.8, 0.1, 1.0)
COL_DELETE = (1.0, 0.25, 0.2, 1.0)
COL_FILL = (0.3, 1.0, 0.45, 0.30)
COL_FILL_EDGE = (0.3, 1.0, 0.45, 1.0)
COL_EXTEND = (1.0, 0.55, 0.1, 1.0)
COL_RING = (1.0, 0.9, 0.2, 1.0)
COL_PREVIEW = (0.95, 0.97, 1.0, 0.95)
COL_MARK = (0.2, 1.0, 0.95, 1.0)
COL_SNAP = (1.0, 0.35, 0.85, 1.0)

DIRTY = [True]  # set by the operator and a depsgraph handler when the mesh changes
CHANGES = [0]  # goes up with every mesh change; screen positions are kept until it does
EXTERNAL = [False]  # set on any depsgraph update; Retopo Draw then checks for off-surface verts
LAST_ERROR = [None]  # last draw exception, printed once instead of every frame

_cache = {}


def _shader(name, fallback="UNIFORM_COLOR"):
    if name not in _cache:
        try:
            _cache[name] = gpu.shader.from_builtin(name)
        except Exception:
            _cache[name] = gpu.shader.from_builtin(fallback)
    return _cache[name]


def _points(coords, size, color):
    if not len(coords):  # a list, or an array from overlay.py
        return
    sh = _shader("POINT_UNIFORM_COLOR")
    gpu.state.point_size_set(size)
    batch = batch_for_shader(sh, "POINTS", {"pos": coords})
    sh.uniform_float("color", color)
    batch.draw(sh)


def _lines(coords, width, color):
    if not len(coords):
        return
    sh = _shader("POLYLINE_UNIFORM_COLOR")
    region = bpy.context.region
    try:
        sh.uniform_float("viewportSize", (region.width, region.height))
        sh.uniform_float("lineWidth", width)
    except Exception:
        pass
    batch = batch_for_shader(sh, "LINES", {"pos": coords})
    sh.uniform_float("color", color)
    batch.draw(sh)


def _tris(coords, color):
    if not len(coords):
        return
    sh = _shader("UNIFORM_COLOR")
    batch = batch_for_shader(sh, "TRIS", {"pos": coords})
    sh.uniform_float("color", color)
    batch.draw(sh)


def _quad_fill(quad, color):
    _tris([quad[0], quad[1], quad[2], quad[0], quad[2], quad[3]], color)


def _loop_lines(pts):
    out = []
    for i in range(len(pts)):
        out += [pts[i], pts[(i + 1) % len(pts)]]
    return out


# ---------------------------------------------------------------- 3D overlay
def _report(exc):
    import traceback
    msg = traceback.format_exc()
    if LAST_ERROR[0] != msg:
        LAST_ERROR[0] = msg
        print("OM3D Retopo Draw overlay error:\n" + msg)


def draw_view(op):
    try:
        _draw_view(op)
    except ReferenceError:
        pass  # operator already gone
    except Exception as exc:
        _report(exc)


def _draw_view(op):
    ctx = bpy.context
    if ctx.area != op.area or ctx.region != op.region:
        return
    if op.obj.mode != "EDIT":
        return  # left Edit Mode; the modal finishes on its next event
    off = op.draw_tint(ctx)

    # the previews are lifted as far as the mesh, along each point's view ray
    rv3d = ctx.region_data
    persp = rv3d.is_perspective
    eye = rv3d.view_matrix.inverted().translation
    toward = rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))

    def lifted(pts):
        if persp:
            return [p + (eye - p).normalized() * off for p in pts]
        return [p + toward * off for p in pts]

    gpu.state.blend_set("ALPHA")
    gpu.state.depth_mask_set(False)
    gpu.state.depth_test_set("NONE")
    hover_col = COL_DELETE if op.delete_mode else COL_HOVER

    if op.draw_quad:
        q = lifted(op.draw_quad)
        _quad_fill(q, COL_FILL)
        _lines(_loop_lines(q), 2.0, COL_FILL_EDGE)
    if op.draw_face:
        f = lifted(op.draw_face)
        fcol = COL_DELETE if op.delete_mode else COL_HOVER
        if len(f) == 4:
            _quad_fill(f, (*fcol[:3], 0.35 if op.delete_mode else 0.2))
        _lines(_loop_lines(f), 3.0, fcol)
    if op.draw_lines:
        col = {"RING": COL_RING, "HOVER": COL_HOVER, "DELETE": COL_DELETE}.get(op.draw_lines_kind, COL_EXTEND)
        _lines(lifted(op.draw_lines), 3.0, col)
    if op.draw_vert is not None:
        _points(lifted([op.draw_vert]), 14.0, hover_col)
    if getattr(op, "snap_segs", None):
        _lines(lifted(op.snap_segs), 4.0, COL_SNAP)
    if getattr(op, "snap_pts", None):
        _points(lifted(op.snap_pts), 18.0, COL_SNAP)

    # grid fill / bridge / pen previews
    if getattr(op, "mark_lines", None):
        _lines(lifted(op.mark_lines), 4.0, COL_MARK)
    if getattr(op, "preview_lines", None):
        _lines(lifted(op.preview_lines), 2.0, COL_PREVIEW)
    if getattr(op, "preview_pts", None):
        _points(lifted(op.preview_pts), 12.0, COL_EXTEND)
    if getattr(op, "preview_hot", None) is not None:
        _points(lifted([op.preview_hot]), 17.0, COL_HOVER)

    gpu.state.point_size_set(1.0)
    gpu.state.depth_mask_set(True)
    gpu.state.blend_set("NONE")


# ---------------------------------------------------------------- 2D overlay
def free_part(area, region):
    """(left, bottom, right, top) of what the sidebar, the toolbar and the headers leave free of a
    viewport, in its own pixels. Worked out the way Blender does it (region_visible_rect_calc)."""
    left, bottom, right, top = region.x, region.y, region.x + region.width, region.y + region.height
    for r in area.regions:
        x0, y0, x1, y1 = r.x, r.y, r.x + r.width, r.y + r.height
        if (r.type in {"WINDOW", "HUD"} or min(r.width, r.height) <= 1  # 1 px: switched off
                or x0 >= right or x1 <= left or y0 >= top or y1 <= bottom):
            continue
        if r.type in {"UI", "TOOLS"}:
            if abs(x0 - left) < 2:
                left = x1
            elif abs(x1 - right) < 2:
                right = x0
        elif abs(y0 - bottom) < 2:
            bottom = y1
        elif abs(y1 - top) < 2:
            top = y0
    return left - region.x, bottom - region.y, right - region.x, top - region.y


def draw_px(op):
    try:
        _draw_px(op)
    except ReferenceError:
        pass
    except Exception as exc:
        _report(exc)


def _rect_lines(x0, y0, x1, y1):
    pts = [(x0, y0), (x1, y0), (x1, y0), (x1, y1), (x1, y1), (x0, y1), (x0, y1), (x0, y0)]
    return [(x, y, 0.0) for x, y in pts]


def _draw_label(hint, scale, left, right, top):
    """The name of the mode, and under it what a click does here. Both follow Blender's Resolution Scale,
    as long as they leave the navigation gizmo free. A hint that's too long gets smaller by itself."""
    font, title = 0, "RETOPO DRAW MODE"
    room = right - left - 236 * scale  # on both sides 100 for the gizmo and 18 for the box

    def fitted(text, size, scale):
        """(font size, width) of a text, never smaller than at scale 1"""
        blf.size(font, size)
        size *= min(scale, max(room / max(blf.dimensions(font, text)[0], 1.0), 1.0))
        blf.size(font, size)
        return size, blf.dimensions(font, text)[0]

    title_size, title_width = fitted(title, 18, scale)
    scale = title_size / 18
    hint_size, hint_width = fitted(hint, 12, scale)
    cx, y = (left + right) * 0.5, top - 34 * scale
    # dark box behind the label so it reads on any background
    half = max(title_width, hint_width) * 0.5 + 18 * scale
    x0, x1 = cx - half, cx + half
    y0, y1 = y - (28 if hint else 6) * scale, y + 24 * scale
    _tris([(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y0, 0), (x1, y1, 0), (x0, y1, 0)], (0.03, 0.08, 0.15, 0.75))

    blf.enable(font, blf.SHADOW)
    blf.shadow(font, 3, 0.0, 0.0, 0.0, 0.8)
    blf.size(font, title_size)
    blf.color(font, *MODE_BLUE, 1.0)
    blf.position(font, cx - title_width * 0.5, y, 0)
    blf.draw(font, title)
    if hint:
        blf.size(font, hint_size)
        blf.color(font, 1.0, 1.0, 1.0, 0.9)
        blf.position(font, cx - hint_width * 0.5, y - 20 * scale, 0)
        blf.draw(font, hint)
    blf.disable(font, blf.SHADOW)


def _draw_px(op):
    ctx = bpy.context
    if ctx.area != op.area or ctx.region != op.region:
        return
    region = ctx.region
    w, h = region.width, region.height
    x0, _bottom, x1, top = free_part(op.area, region)

    gpu.state.blend_set("ALPHA")
    sh = _shader("POLYLINE_UNIFORM_COLOR")
    try:
        sh.uniform_float("viewportSize", (w, h))
        sh.uniform_float("lineWidth", 4.0)
    except Exception:
        pass
    pad = 2
    batch = batch_for_shader(sh, "LINES", {"pos": _rect_lines(x0 + pad, pad, x1 - pad, h - pad)})
    sh.uniform_float("color", (*MODE_BLUE, 0.9))
    batch.draw(sh)

    _draw_label(op.hint, ctx.preferences.system.ui_scale, x0, x1, top)

    # pen stroke being drawn
    stroke = getattr(op, "stroke", None)
    if stroke and len(stroke) > 1:
        try:
            sh.uniform_float("lineWidth", 3.0)
        except Exception:
            pass
        pts = []
        for i in range(len(stroke) - 1):
            pts += [(stroke[i].x, stroke[i].y, 0.0), (stroke[i + 1].x, stroke[i + 1].y, 0.0)]
        batch = batch_for_shader(sh, "LINES", {"pos": pts})
        sh.uniform_float("color", COL_EXTEND)
        batch.draw(sh)

    # quad strip width
    if getattr(op, "show_strip", False) or op.state == "STRIP_STROKE":
        r = float(op.settings.strip_width) * 0.5
        m = op.mouse
        pts = []
        for i in range(32):
            a0 = 2 * math.pi * i / 32
            a1 = 2 * math.pi * (i + 1) / 32
            pts += [(m.x + r * math.cos(a0), m.y + r * math.sin(a0), 0.0),
                    (m.x + r * math.cos(a1), m.y + r * math.sin(a1), 0.0)]
        try:
            sh.uniform_float("lineWidth", 1.5)
        except Exception:
            pass
        batch = batch_for_shader(sh, "LINES", {"pos": pts})
        sh.uniform_float("color", (*COL_EXTEND[:3], 0.8))
        batch.draw(sh)

    # relax brush
    if op.state == "RELAX":
        r = float(op.settings.relax_radius)
        m = op.mouse
        n = 48
        pts = []
        for i in range(n):
            a0 = 2 * math.pi * i / n
            a1 = 2 * math.pi * (i + 1) / n
            pts += [(m.x + r * math.cos(a0), m.y + r * math.sin(a0), 0.0),
                    (m.x + r * math.cos(a1), m.y + r * math.sin(a1), 0.0)]
        try:
            sh.uniform_float("lineWidth", 1.5)
        except Exception:
            pass
        batch = batch_for_shader(sh, "LINES", {"pos": pts})
        alpha = 0.95 if op.state == "RELAX" else 0.45
        sh.uniform_float("color", (1.0, 1.0, 1.0, alpha))
        batch.draw(sh)

    gpu.state.blend_set("NONE")
