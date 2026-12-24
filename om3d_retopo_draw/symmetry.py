# SPDX-License-Identifier: GPL-3.0-or-later
"""Mirror constraint and live snapping while dragging."""
import bmesh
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

    def _plane_coord(self, world):
        return self.surface.plane_coord(world, self._axis())

    def _to_plane(self, world):
        return self.surface.to_plane(world, self._axis())

    def _on_plane(self, v):
        return abs(self._plane_coord(self._to_world(v))) <= self._plane_eps

    def _near_plane_px(self, world):
        # compare against the center line as it runs over the surface, not the plane
        # point straight across (in an angled view that one can sit far off on screen)
        if abs(self._plane_coord(world)) <= self._plane_eps:
            return True
        a, b = self._screen(world), self._screen(self._snap_in_plane(world))
        return a is not None and b is not None and (a - b).length <= self.settings.weld_radius

    def _snap_in_plane(self, world):
        """Surface point on the mirror plane near `world` (a point on the plane)."""
        return self.surface.snap_in_plane(world, self._axis(), self._view_dir)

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

    def _mirror_fix_new(self, verts):
        """New geometry (strips, pens, fills): snap verts close to the plane onto it."""
        if not self._mirror_on():
            return
        for v in verts:
            if v.is_valid:
                self._mirror_fix(v, near=True)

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
        self.snap_verts = verts
        self.snap_edges = edges
        self.snap_sees = self._sees()
        self.snap_hits = {}
        self.snap_own = {}  # where each moving vert was before it snapped
        self.snap_pts = []
        self.snap_segs = []

    def _snap_find(self, sp, used=()):
        """Snap target for screen point sp: ('vert', u) or ('edge', e, t), or None."""
        r, sees = self.settings.weld_radius, self.snap_sees
        near = []
        for u, c in self.snap_verts.items():
            d = (c - sp).length
            if d <= r:
                near.append((d, u))
        for _d, u in sorted(near, key=lambda n: n[0]):
            if u.is_valid and u not in used and sees(u):
                return ("vert", u)
        near = []
        for e, pa, pb in self.snap_edges:
            d, t = core.segment_param(sp, pa, pb)
            if d <= r and 0.08 < t < 0.92:
                near.append((d, t, e))
        for _d, t, e in sorted(near, key=lambda n: n[0]):
            if e.is_valid and (sees(e.verts[0]) or sees(e.verts[1])):
                return ("edge", e, t)
        return None

    def _snap_beside(self, world, used=()):
        """The same for a vert that went along the surface, see _slide, and may be out of sight: what
        counts then is what it's next to there, not what you see in front of it."""
        r, sp = self.settings.weld_radius, self._screen(world)
        if sp is None:
            return None
        side = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, sp + Vector((r, 0.0)), world)
        reach = (side - world).length * 2.0  # it can be steep there
        verts = [((self._to_world(u) - world).length, u) for u, c in self.snap_verts.items()
                 if (c - sp).length <= r and u.is_valid and u not in used]
        d, u = min(verts, key=lambda n: n[0], default=(None, None))
        if u is not None and d <= reach:
            return ("vert", u)
        edges = []
        for e, pa, pb in self.snap_edges:
            if core.segment_param(sp, pa, pb)[0] <= r and e.is_valid:
                d, t = core.segment_param(world, *(self._to_world(v) for v in e.verts))
                if d <= reach and 0.08 < t < 0.92:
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
            a, length, nv = e.verts[0], 1.0, None
            for t, v in sorted(ends, key=lambda end: -end[0]):  # towards a: e is always the piece that's left
                if length - t > 1e-4:
                    e, nv = bmesh.utils.edge_split(e, a, t / length)
                    length = t
                bmesh.ops.pointmerge(bm, verts=[nv, v], merge_co=v.co.copy())
                merged += 1
        return merged
