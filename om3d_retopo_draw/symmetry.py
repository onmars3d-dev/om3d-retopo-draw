# SPDX-License-Identifier: GPL-3.0-or-later
"""Mirror constraint and live snapping while dragging."""
import math

import bmesh
import numpy as np
from bpy_extras import view3d_utils
from mathutils import Vector

from . import core

AXES = {"X": 0, "Y": 1, "Z": 2}


class TopoSymmetryMixin:

    # ------------------------------------------------------------ mirror plane
    # The plane is the reference object's local X (Y, Z) = 0 plane, the same one
    # the Mirror modifier uses (its mirror object is the reference).
    def _mirror_init(self):
        self._plane_eps = self.surface.seam_eps

    def _mirror_on(self):
        return self.settings.mirror

    def _axis(self):
        return AXES[self.settings.mirror_axis]

    def _mirror_plane(self):
        return self.settings.mirror_axis if self._mirror_on() else None

    def _plane_coord(self, world):
        return self.surface.plane_coord(world, self._axis())

    def _to_plane(self, world):
        return self.surface.to_plane(world, self._axis())

    def _on_plane(self, v):
        return abs(self._plane_coord(self._to_world(v))) <= self._plane_eps

    def _on_surface(self, v):
        d = self._surface_dist(v)
        return d is not None and d <= self._surf_eps

    def _plane_px(self, world):
        """How many px a point on the surface is away from the center line. Negative on the other side."""
        # compare against the center line as it runs over the surface, not the plane
        # point straight across (in an angled view that one can sit far off on screen)
        c = self._plane_coord(world)
        if abs(c) <= self._plane_eps:
            return 0.0
        a, b = self._screen(world), self._screen(self._snap_in_plane(world))
        return math.copysign((a - b).length if a is not None and b is not None else 1e6, c)

    def _near_plane_px(self, world):
        return abs(self._plane_px(world)) <= self.settings.weld_radius

    def _snap_in_plane(self, world, beside=None):
        """Surface point on the mirror plane near `world`, on the layer that this is on. When it isn't on the
        surface itself, `beside` is a point next to it that is."""
        return self.surface.snap_in_plane(world, self._axis(), self._view_dir, beside)

    def _view_dir(self, world):
        """Direction the viewer looks along at a world point."""
        if self.rv3d.is_perspective:
            eye = self.rv3d.view_matrix.inverted().translation
            return (world - eye).normalized()
        return (self.rv3d.view_rotation @ Vector((0.0, 0.0, -1.0))).normalized()

    def _mirror_fix(self, v, locked=False, side=0.0, near=True):
        """Keep v on its side of the mirror plane, or on the plane itself.

        locked: v started on the plane, so it slides along it.
        side:   sign of v's side when the drag started; crossing over clamps to the plane.
        near:   dropping within the weld radius of the plane snaps onto it.
        """
        if not self._mirror_on() or not v.is_valid:
            return False
        w = self._to_world(v)
        c = self._plane_coord(w)
        onto = locked or (side and c * side < 0.0) or (near and self._near_plane_px(w))
        if onto:
            v.co = self._to_local(self._snap_in_plane(w))
        return onto

    def _mirror_state(self, verts):
        """Per-vert (locked, side) at the start of a drag."""
        out = {}
        if not self._mirror_on():
            return out
        for v in verts:
            c = self._plane_coord(self._to_world(v))
            locked = abs(c) <= self._plane_eps
            out[v] = (locked, 0.0 if locked else (1.0 if c > 0 else -1.0))
        return out

    def _allowed(self, world, locked, side):
        """May a vert with this _mirror_state go here? One on the plane stays on it, the others on their side."""
        if not self._mirror_on():
            return True
        c = self._plane_coord(world)
        return abs(c) <= self._plane_eps if locked else c * side >= -self._plane_eps

    def _mirror_fix_new(self, verts, side=0.0):
        """New geometry (strips, pens, fills): snap verts close to the plane onto it, and those that
        are past it when they belong on one side."""
        if not self._mirror_on():
            return
        for v in verts:
            if v.is_valid:
                self._mirror_fix(v, side=side, near=True)

    # ------------------------------------------------------------ new geometry stops at the plane
    # The mirrored half makes the rest. A face that crosses the plane would lie on top of its own mirror image.
    def _across(self, verts):
        """Are these verts on both sides of the mirror plane?"""
        if not self._mirror_on():
            return False
        away = [self._plane_coord(self._to_world(v)) for v in verts]
        return min(away) < -self._plane_eps and max(away) > self._plane_eps

    def _mesh_side(self):
        """The side of the plane that the mesh is on: 1.0 or -1.0, or 0.0 when it's on both or there is none."""
        sides = {math.copysign(1.0, c) for c in (self._plane_coord(self._to_world(v)) for v in self.bm.verts)
                 if abs(c) > self._plane_eps}
        return sides.pop() if len(sides) == 1 else 0.0

    def _own_side(self, pts, slack, closed=False):
        """What to build of a stroke (screen points). Returns (side, parts). New verts have to stay on that side of
        the plane, 0.0 when it makes no difference. A part is (points, starts on the plane, ends on it).

        A stroke down the middle of a face is never exactly on the line: up to `slack` px past it it doesn't
        count as crossing. One that does cross is kept on the side the mesh is on, or else where it began."""
        whole = [(pts, False, False)]
        hits = [self._ray_ref(p) for p in pts] if self._mirror_on() else []
        off = [self._plane_px(h) if h is not None else None for h in hits]
        last = next((o for o in off if o is not None), None)
        if last is None:
            return 0.0, whole
        off = [last := (last if o is None else o) for o in off]
        sides = {math.copysign(1.0, o) for o in off if abs(o) > slack}
        if len(sides) == 1:
            return sides.pop(), whole
        side = self._mesh_side() or math.copysign(1.0, next((o for o in off if o), 1.0))
        if not sides:
            return side, whole
        off = [o * side for o in off]
        if closed:  # start in the part that goes
            i = off.index(min(off))
            pts, hits, off = (x[i:] + x[:i + 1] for x in (pts, hits, off))

        def crossing(i):
            """The point on the line between i and i + 1, when there's surface."""
            if hits[i] is None or hits[i + 1] is None:
                return []
            return [pts[i].lerp(pts[i + 1], off[i] / (off[i] - off[i + 1]))]

        parts, part, starts, i, n = [], [], False, 0, len(pts)
        while i < n:
            j = i + 1
            while j < n and (off[j] < 0.0) == (off[i] < 0.0):
                j += 1
            if off[i] < 0.0 and min(off[i:j]) < -slack:
                if part:
                    end = crossing(i - 1)
                    parts.append((part + end, starts, bool(end)))
                part = crossing(j - 1) if j < n else []
                starts = bool(part)
            else:
                part += pts[i:j]
            i = j
        if part:
            parts.append((part, starts, False))
        return side, parts

    def _row_on_side(self, row, side, starts, ends):
        """A row of points for new verts, along the stroke. An end that is on the plane goes on until it gets there."""
        if not self._mirror_on():
            return row
        row = list(row)
        for on, end, before in ((starts, 0, 1), (ends, -1, -2)):
            if on and len(row) > 1:
                a, b = self._plane_coord(row[before]), self._plane_coord(row[end])
                t = a / (a - b) if a != b else 1.0
                straight = row[before].lerp(row[end], t if 0.5 < t < 2.0 else 1.0)
                row[end] = self._snap_in_plane(straight, row[end])
        return [self._snap_in_plane(p) if self._plane_coord(p) * side < 0.0 else p for p in row]

    # ------------------------------------------------------------ live snapping
    def _snap_begin(self, moving):
        """Cache what a dragged vert can snap to: the verts in view, and edges not touching it.
        Whether they are visible is only looked up once it gets near them: that takes a ray per vert."""
        moving = set(moving)
        self._project_all()
        verts = {u: c for u, c in self.proj.items() if u not in moving}
        edges = []
        if self.settings.snap_edges:
            for e in self.bm.edges:
                a, b = e.verts
                if a in verts and b in verts and not e.hide:
                    edges.append((e, verts[a], verts[b]))
        self.snap_verts = list(verts.items())
        self.snap_edges = edges
        self.snap_boxes = None
        self.snap_sees = self._sees()
        self.snap_hits = {}
        self.snap_own = {}  # where each moving vert was before it snapped
        self.snap_pts = []
        self.snap_segs = []

    def _snap_near(self, sp):
        """The verts and edges from _snap_begin that may be in reach of screen point sp: their box on screen is.
        That's a quick look at all of them. To measure each one takes far too long when a whole loop moves."""
        if not self.snap_verts:
            return [], []
        if self.snap_boxes is None:
            ends = [(c, c) for _u, c in self.snap_verts] + [(pa, pb) for _e, pa, pb in self.snap_edges]
            xs, ys = (np.array([(a[i], b[i]) for a, b in ends]) for i in (0, 1))
            self.snap_boxes = xs.min(axis=1), xs.max(axis=1), ys.min(axis=1), ys.max(axis=1)
        left, right, bottom, top = self.snap_boxes
        r, n = self.settings.weld_radius + 1.0, len(self.snap_verts)
        near = np.flatnonzero((left < sp.x + r) & (right > sp.x - r) & (bottom < sp.y + r) & (top > sp.y - r)).tolist()
        return [self.snap_verts[i] for i in near if i < n], [self.snap_edges[i - n] for i in near if i >= n]

    def _snap_find(self, sp, mirror, used=()):
        """Snap target for screen point sp: ('vert', u) or ('edge', e, t), or None. mirror: the vert's
        _mirror_state."""
        r, sees = self.settings.weld_radius, self.snap_sees
        verts, edges = self._snap_near(sp)
        near = []
        for u, c in verts:
            d = (c - sp).length
            if d <= r:
                near.append((d, u))
        for _d, u in sorted(near, key=lambda n: n[0]):
            if u.is_valid and u not in used and self._allowed(self._to_world(u), *mirror) and sees(u):
                return ("vert", u)
        near = []
        for e, pa, pb in edges:
            d, t = core.segment_param(sp, pa, pb)
            if d <= r and 0.08 < t < 0.92:
                near.append((d, t, e))
        for _d, t, e in sorted(near, key=lambda n: n[0]):
            if (e.is_valid and self._allowed(self._on_edge(e, t), *mirror)
                    and (sees(e.verts[0]) or sees(e.verts[1]))):
                return ("edge", e, t)
        return None

    def _on_edge(self, e, t):
        return self._to_world(e.verts[0]).lerp(self._to_world(e.verts[1]), t)

    def _snap_beside(self, world, mirror, used=()):
        """The same for a vert that went along the surface, see _slide, and may be out of sight: what
        counts then is what it's next to there, not what you see in front of it."""
        r, sp = self.settings.weld_radius, self._screen(world)
        if sp is None:
            return None
        side = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, sp + Vector((r, 0.0)), world)
        reach = (side - world).length * 2.0  # it can be steep there
        near, near_edges = self._snap_near(sp)
        verts = [((self._to_world(u) - world).length, u) for u, c in near
                 if (c - sp).length <= r and u.is_valid and u not in used
                 and self._allowed(self._to_world(u), *mirror)]
        d, u = min(verts, key=lambda n: n[0], default=(None, None))
        if u is not None and d <= reach:
            return ("vert", u)
        edges = []
        for e, pa, pb in near_edges:
            if core.segment_param(sp, pa, pb)[0] <= r and e.is_valid:
                d, t = core.segment_param(world, *(self._to_world(v) for v in e.verts))
                if d <= reach and 0.08 < t < 0.92 and self._allowed(self._on_edge(e, t), *mirror):
                    edges.append((d, t, e))
        d, t, e = min(edges, key=lambda n: n[0], default=(None, None, None))
        return None if e is None else ("edge", e, t)

    def _snap_apply(self, v, hit):
        """Move v onto its snap target, if it has one. Returns True when snapped."""
        if self.snap_hits.pop(v, None) is None:
            self.snap_own[v] = v.co.copy()
        else:
            v.co = self.snap_own[v]  # let go: with no surface under the mouse it stays there, not on the target
        if hit is None:
            return False
        if hit[0] == "vert":
            v.co = hit[1].co.copy()
            self.snap_pts.append(self._to_world(hit[1]))
        else:
            e, t = hit[1], hit[2]
            a, b = e.verts
            v.co = a.co.lerp(b.co, t)
            self.snap_segs += [self._to_world(a), self._to_world(b)]
            self.snap_pts.append(self._to_world(v))
        self.snap_hits[v] = hit
        return True

    def _snap_reset_marks(self):
        self.snap_pts = []
        self.snap_segs = []

    def _snap_commit(self):
        """Join every snapped vert to its target: a vert, or an edge, which gets cut there."""
        hits, self.snap_hits = getattr(self, "snap_hits", {}), {}
        self._snap_reset_marks()
        bm = self.bm
        merged = 0
        cuts = {}
        for v, hit in hits.items():
            if not (v.is_valid and hit[1].is_valid):
                continue
            if hit[0] == "edge":
                cuts.setdefault(hit[1], []).append((hit[2], v))
            elif v is not hit[1]:
                # the first one stays, and so do its edges: another vert may have snapped to one of them
                bmesh.ops.pointmerge(bm, verts=[hit[1], v], merge_co=hit[1].co.copy())
                merged += 1
        for e, ends in cuts.items():
            # The edge is straight, so between two corners on a round surface it runs below it, and the new
            # vert has to go up. On a part that was built off the surface it stays on the edge.
            up = all(self._on_surface(u) for u in e.verts)
            seam = up and self._mirror_on() and all(self._on_plane(u) for u in e.verts)
            a, length, nv = e.verts[0], 1.0, None
            for t, v in sorted(ends, key=lambda end: -end[0]):  # towards a: e is always the piece that's left
                co = v.co.copy()
                if up:
                    co = self._to_local(self._snap(self._to_world(v), *map(self._to_world, e.verts)))
                if length - t > 1e-4:
                    e, nv = bmesh.utils.edge_split(e, a, t / length)
                    length = t
                bmesh.ops.pointmerge(bm, verts=[nv, v], merge_co=co)
                if seam:
                    self._mirror_fix(nv, locked=True)
                merged += 1
        return merged
