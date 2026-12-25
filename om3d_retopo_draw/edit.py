# SPDX-License-Identifier: GPL-3.0-or-later
"""Edge / face picking and dragging, edge delete, and keeping verts on the surface."""
import bmesh
from bpy_extras import view3d_utils
from mathutils import Vector
from mathutils.geometry import intersect_line_plane, normal

from . import conform
from . import core
from . import draw

SAME_SPOT = 2.0  # px: verts or edges this close together on screen lie over each other


class TopoEditMixin:

    # ------------------------------------------------------------ picking
    def _near(self, radius):
        mouse = self.mouse  # read once: reading an attribute of a running operator is slow
        return {v: co for v, co in self.proj.items() if (co - mouse).length <= radius}

    def _sees(self):
        """A function telling whether a projected vert is visible. It casts one ray per vert it
        is asked about, so ask about the verts that matter, not about every vert in reach."""
        known = {}

        def sees(v):
            if v not in known:
                known[v] = self._visible(self._to_world(v), self.proj[v])
            return known[v]
        return sees

    def _pick_visible_edge(self, radius, open_only=False):
        """Nearest edge with both ends visible. Returns (edge, t)."""
        sees = self._sees()
        near = self._near(self.settings.fill_radius)
        return self._front_edge(core.edges_near(near, self.mouse, radius, open_only),
                                lambda e: sees(e.verts[0]) and sees(e.verts[1]))

    def _front_edge(self, hits, visible):
        """(edge, t) of the visible edge nearest to the mouse. Where another one lies over it on screen,
        the one nearest to the eye."""
        def spot(hit, place):
            """The spot on the edge that is nearest to the mouse."""
            _d, t, e = hit
            return place(e.verts[0]).lerp(place(e.verts[1]), t)

        nearest = next((h for h in hits if visible(h[2])), None)
        if nearest is None:
            return None, 0.5
        here, ends = spot(nearest, self.proj.get), set(nearest[2].verts)
        over = [h for h in hits if (spot(h, self.proj.get) - here).length <= SAME_SPOT
                and not ends & set(h[2].verts) and visible(h[2])]
        _d, t, e = min([nearest, *over], key=lambda h: self._depth(spot(h, self._to_world)))
        return e, t

    def _middle_visible(self, elem):
        """Is an edge or face visible? Between its verts it is flat, so it dips under a curved surface:
        that may be in front of its middle, up to half the length of its longest edge."""
        pts = [self._to_world(v) for v in elem.verts]
        middle = sum(pts, Vector()) / len(pts)
        on_screen = self._screen(middle)
        slack = 0.5 * max((a - b).length for a, b in zip(pts, pts[1:] + pts[:1]))
        return on_screen is not None and self._visible(middle, on_screen, slack, pts)

    def _depth(self, world):
        """How far a point under the mouse is from the eye."""
        origin, direction = self._view_ray(self.mouse)
        return (world - origin).dot(direction)

    def _face_depth(self, f):
        """How far a face under the mouse is from the eye, there where the mouse is."""
        pts = [self._to_world(v) for v in f.verts]
        middle = sum(pts, Vector()) / len(pts)
        origin, direction = self._view_ray(self.mouse)
        there = intersect_line_plane(origin, origin + direction, middle, normal(pts))
        return self._depth(middle if there is None else there)

    def _pick_visible_face(self, near):
        """The visible face under the mouse that is nearest to the eye."""
        faces = sorted(core.faces_under(near, self.mouse), key=self._face_depth)
        return next((f for f in faces if self._middle_visible(f)), None)

    def _pick_any(self):
        """Visible vert under the mouse, else edge, else face. Returns (vert, edge, face)."""
        s = self.settings
        mouse, sees = self.mouse, self._sees()
        near = self._near(s.pick_radius)
        v = next((v for v in sorted(near, key=lambda v: (near[v] - mouse).length) if sees(v)), None)
        if v is not None:  # where another one lies over it on screen, the one nearest to the eye
            v = min((u for u in near if (near[u] - near[v]).length <= SAME_SPOT and sees(u)),
                    key=lambda u: self._depth(self._to_world(u)))
        wide = self._near(s.fill_radius)
        e, t = self._front_edge(core.edges_near(wide, mouse, s.pick_radius), self._middle_visible)
        # the middle half of a short edge still grabs the edge, not its end vert
        if e is not None and (v is None or 0.25 <= t <= 0.75):
            return None, e, None
        if v is not None:
            return v, None, None
        return None, None, self._pick_visible_face(wide)

    # ------------------------------------------------------------ dragging several verts
    def _starts(self, verts, screen):
        """Where these verts are now, when some are out of sight, like the far half of a loop round an arm.
        They have to go along the surface then, see _slide. None when you can see them all."""
        starts = [self._to_world(v) for v in verts]
        hidden = any(s is not None and not self._visible(w, s) for w, s in zip(starts, screen))
        return starts if hidden else None

    def _slide(self, world, delta):
        """Where a point on the surface goes when you drag it by delta px, or None when the surface doesn't go
        that far. A ray from the eye only finds the near side. Along the surface everything stays on its own
        side, and a loop keeps its shape where the arm gets thinner."""
        steps = min(8, 1 + int(delta.length / 20.0))  # small ones, or it could land on the next finger
        done = 0
        for i in range(1, steps + 1):
            here = self._screen(world)
            if here is None:
                return None
            goal = view3d_utils.region_2d_to_location_3d(self.region, self.rv3d,
                                                         here + delta * ((i - done) / steps), world)
            place = self.surface.along(world, goal)
            if place is not None:  # or else it's a ledge: try to get past it with the next step
                world, done = place, i
        return world if done == steps else None

    def _drag_verts(self, verts, screen, starts, mirror, delta):
        """Move every vert delta px from its place on screen: onto what it snaps to there, or else onto the
        surface under it. With starts they go along the surface instead."""
        self._snap_reset_marks()
        used = set()
        for i, (v, s, (locked, side)) in enumerate(zip(verts, screen, mirror)):
            if s is None or not v.is_valid:
                continue
            if starts is None:
                hit, target = None, self._snap_find(s + delta, (locked, side), used)
            else:
                hit = self._slide(starts[i], delta)
                target = None if hit is None else self._snap_beside(hit, (locked, side), used)
            if self._snap_apply(v, target):
                if target[0] == "vert":
                    used.add(target[1])
                continue
            if starts is None:
                hit = self._ray_ref(s + delta)
            if hit is not None:
                v.co = self._to_local(hit)
                self._mirror_fix(v, locked=locked, side=side, near=not locked)
        self._commit(topology=False)

    # ------------------------------------------------------------ edge / face drag
    def _start_multi_drag(self, verts, kind):
        self.drag_multi = list(verts)
        self.drag_kind = kind
        self.drag_screen = [self._screen(self._to_world(v)) for v in self.drag_multi]
        self.drag_starts = self._starts(self.drag_multi, self.drag_screen)
        self.press_mouse = self.mouse.copy()
        self.dragged = False
        self.start_cos = {v: v.co.copy() for v in self.drag_multi}
        state = self._mirror_state(self.drag_multi)
        self.multi_mirror = [state.get(v, (False, 0.0)) for v in self.drag_multi]
        if kind == "edge":
            self._snap_begin(self.drag_multi)  # an edge's ends snap like single verts
        else:
            self.snap_verts, self.snap_edges, self.snap_hits = [], [], {}
        self.state = "DRAG_MULTI"

    def _multi_move(self):
        if not self._is_drag():
            return
        self._drag_verts(self.drag_multi, self.drag_screen, self.drag_starts, self.multi_mirror,
                         self.mouse - self.press_mouse)
        pts = [self._to_world(v) for v in self.drag_multi if v.is_valid]
        if self.drag_kind == "edge":
            self.draw_lines, self.draw_lines_kind = pts, "HOVER"
            self.draw_face = None
        elif self.drag_kind == "edge loop":
            segs = []
            for x in getattr(self, "drag_loop_edges", []):
                if x.is_valid:
                    segs += [self._to_world(x.verts[0]), self._to_world(x.verts[1])]
            self.draw_lines, self.draw_lines_kind = segs, "HOVER"
            self.draw_face = None
        else:
            self.draw_face = pts
            self.draw_lines = None

    def _multi_end(self):
        kind = self.drag_kind
        if self.dragged:
            self._snap_commit()
        else:
            self.snap_hits = {}
            self._snap_reset_marks()
        self._commit()
        self.state = "IDLE"
        self.drag_multi = None
        self.multi_button = None
        if self.dragged:
            self._undo_push("Move " + kind)

    # ------------------------------------------------------------ delete edge
    def _delete_edge(self, e):
        bm = self.bm
        if len(e.link_faces) == 2:
            # interior edge: dissolve it so the two faces merge (Quad Draw style);
            # verts left on a straight run of two edges dissolve too
            bmesh.ops.dissolve_edges(bm, edges=[e], use_verts=True, use_face_split=False)
        elif e.link_faces:
            # border edge: remove its face and anything left dangling
            core.delete_face_clean(bm, e.link_faces[0])
        else:
            verts = list(e.verts)
            bm.edges.remove(e)
            for v in verts:
                if v.is_valid and not v.link_edges:
                    bm.verts.remove(v)

    # ------------------------------------------------------------ keep verts on the surface
    def _surface_dist(self, v):
        _loc, d = self.surface.nearest(self.obj.matrix_world @ v.co)
        return d

    def _surface_guard_init(self):
        self._surf_eps = self.surface.guard_eps
        self._pulled = conform.pulled(self.obj, self.ref)
        self._exempt_what_is_off()

    def _exempt_what_is_off(self):
        """Leave the verts alone that are off the surface now: when the mode starts, and when the option is
        switched on."""
        self._keeping = self.settings.snap_foreign
        self._restored = set()  # where all verts are in the undo step that Ctrl+Z went back to
        draw.EXTERNAL[0] = False
        self._exempt = set()
        for v in self.bm.verts:
            d = self._surface_dist(v)
            if d is None or d > self._surf_eps:
                self._exempt.add(conform.key(v.co))
        self._pulled -= self._exempt

    def _check_foreign(self):
        """Snap verts that another tool (knife, loop cut, grab...) left off the surface."""
        if self.settings.snap_foreign and not self._keeping:
            self._exempt_what_is_off()
        self._keeping = self.settings.snap_foreign
        # Our own actions keep every vert on the surface, so a pass after them finds
        # nothing to move; only verts made or moved by other tools get snapped.
        if not draw.EXTERNAL[0]:
            return
        draw.EXTERNAL[0] = False
        restored, self._restored = self._restored, set()
        if not self._keeping:
            return
        off, on = [], []
        for v in self.bm.verts:
            if v.hide:
                continue
            d = self._surface_dist(v)
            if d is None or d <= self._surf_eps:
                on.append(v)
                continue
            place = conform.key(v.co)
            if place in restored and place not in self._pulled:
                self._exempt.add(place)  # it was left off the surface
            if place in self._exempt:
                continue
            self._pulled.add(place)
            off.append(v)
        if off:  # that tool has the verts it made selected
            mw = self.obj.matrix_world
            off += [v for v in on if v.select and conform.by_chance(self.surface, mw, v)]
        for v, beside in core.from_the_outside_in(off):
            on_seam = self._mirror_on() and self._on_plane(v)
            v.co = self._to_local(self._snap(self._to_world(v), *map(self._to_world, beside)))
            if on_seam:
                self._mirror_fix(v, locked=True)
        if off:
            self._commit(topology=False)
