# SPDX-License-Identifier: GPL-3.0-or-later
"""The reference surface: the high poly the retopo mesh is drawn on.

One place for everything that asks "where is the surface": nearest point, normal,
ray hits, visibility, the mirror plane, and the tolerances that decide when a point
counts as on the surface or on the centre line. The modal tool and Live Conform both
use it, so they share one BVH tree and one set of rules.

Points and directions go in and come out in world space. Distances and tolerances
are in the reference's own (local) units, because that is the space the tree lives in.

The mirror plane is the reference's local X (Y, Z) = 0 plane, the same one the Mirror
modifier uses (its mirror object is the reference). `axis` is 0, 1 or 2, or None
when Mirror is off.
"""
import math
from functools import cached_property

from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def _diagonal(ref, space=Matrix()):
    bb = [space @ Vector(c) for c in ref.bound_box]
    return (bb[6] - bb[0]).length


def _scale(matrix):
    """The largest scale in it. Blender gives negative ones for an object that is mirrored."""
    return max(abs(c) for c in matrix.to_scale())


def _ray_direction(v):
    """`v` normalized, for ray_cast. When the tree picks the faces to test, it takes a ray that is
    less than 1e-7 off an axis as exactly along it, but not when it tests them. An orthographic view
    turned with the numpad has such rays, and they slip through between two faces. So make it exact."""
    return Vector([0.0 if abs(c) < 1.2e-7 else c for c in v.normalized()])


def mirror_merge_threshold(ref, obj):
    """Merge distance for the Mirror modifier on this retopo mesh: a small part of the reference's size in the
    scene. The modifier measures it in the units of its own mesh, and an import often has a scale of 0.01."""
    return max(_diagonal(ref, ref.matrix_world) * 1e-4, 1e-6) / max(_scale(obj.matrix_world), 1e-9)


def conform_eps(ref):
    """Live Conform: a vert that is further away is off the surface, or not on the mirror plane."""
    return max(_diagonal(ref) * 1e-4, 1e-7)


class Surface:
    def __init__(self, ref, depsgraph):
        self.bvh = BVHTree.FromObject(ref, depsgraph)
        self.mw = ref.matrix_world.copy()
        self.inv = self.mw.inverted_safe()
        self.nmat = self.mw.to_3x3().inverted_safe().transposed()
        diag = _diagonal(ref)
        # Tolerances. They differ between the two callers and are kept as they were:
        # changing one changes which verts weld to the centre line or get pulled back.
        self.seam_eps = (diag or 1.0) * 1e-5       # modal tool: on the mirror plane
        self.conform_eps = conform_eps(ref)
        self.guard_eps = max(max(ref.dimensions) / max(_scale(self.mw), 1e-9) * 1e-4, 1e-6)  # modal tool: off the surface
        corners = [self.mw @ Vector(c) for c in ref.bound_box]
        self._middle = sum(corners, Vector()) / 8.0
        self._reach = max((c - self._middle).length for c in corners) * 4.0 + 1.0  # longer than any ray across the reference

    # ------------------------------------------------------------ the surface
    def nearest(self, world):
        """(nearest surface point, distance to it), or (None, None) when there is no surface."""
        loc, _n, _i, d = self.bvh.find_nearest(self.inv @ world)
        return (None, None) if loc is None else (self.mw @ loc, d)

    def _at(self, world):
        """(nearest surface point, surface normal there), or (None, None) when there is no surface."""
        loc, n, _i, _d = self.bvh.find_nearest(self.inv @ world)
        return (None, None) if loc is None else (self.mw @ loc, (self.nmat @ n).normalized())

    def snap(self, world, *ends):
        """The nearest point on the surface (the point itself when there is no surface).

        ends: points on the surface next to `world`, such as the two verts of the edge that it is on. That edge
        runs under a round surface, and then the inside of a thin wall can be nearer to it than the outside,
        or the shirt than the jacket over it. With `ends` it stays on the side that they are on."""
        goal = self.inv @ world
        near, near_out, _i, _d = self.bvh.find_nearest(goal)
        if near is None:
            return world
        return self.mw @ (self._next_to(goal, near, near_out, [self.inv @ end for end in ends]) if ends else near)

    # From here to _walk all points are local: "nearest" means something else in an unevenly scaled world.
    def _next_to(self, goal, near, near_out, ends):
        """The place nearest to `goal` on the layer that `ends` are on. near: the nearest one of all."""
        ends.sort(key=lambda end: (end - goal).length_squared)
        half = (ends[0] - goal).length
        gap = self._gap(near, near_out, (near - goal).length + half)
        if gap is None:
            return near  # there's no other layer that it could be on
        place, out = self._walk(ends[0], goal, gap)
        through = place - near
        if abs(through.dot(near_out)) <= through.length * 0.8:
            return near  # the same place, or one that isn't straight across a wall or a gap from it
        # Another layer, then. Only believe that when it isn't under the nearest one, when it looks the same way as
        # where this began, and when the way from the other end leads there too, or with one end the way back.
        first, first_out, _i, _d = self.bvh.find_nearest(ends[0])
        if through.dot(out) * self._outwards < 0.0 or out.dot(first_out) <= 0.0:
            return near

        def joined(start, end, up):
            apart = self._walk(start, end, gap)[0] - end
            return apart.length <= half * 0.1 and abs(apart.dot(up)) <= through.length * 0.25
        if not (joined(ends[1], place, out) if len(ends) > 1 else joined(place, first, first_out)):
            return near
        # The rim of a blade is on both sides, and from there the way leads to either: then the nearest is right.
        return near if joined(near, first, first_out) else place

    def _gap(self, place, out, reach):
        """How far it is from a point on the surface to the next layer in front of it or behind it. None when
        there's none within `reach`."""
        tiny = reach * 1e-4
        hits = [self.bvh.ray_cast(place + way * tiny, way, reach) for way in (out, -out)]
        return min((d + tiny for loc, _n, _i, d in hits if loc is not None), default=None)

    def _walk(self, start, goal, gap):
        """Go along the surface from `start` until there's nowhere nearer to `goal`. Gives the point and the
        surface normal there. The next layer is `gap` away: the steps are short enough not to end up on that."""
        place, out, _i, _d = self.bvh.find_nearest(start.lerp(goal, 0.02))
        close = gap * 0.1
        done, step = 0.02, 1.0
        while done < 1.0:
            to = min(done + step, 1.0)
            level = start.lerp(goal, to)
            guess = level + out * out.dot(place - level)  # straight on
            there, ahead, _i, off = self.bvh.find_nearest(guess)
            if out.dot(ahead) > 0.0:
                up = (out + ahead).normalized()
                along = level + up * up.dot(place - level)  # the surface bends: this is where it goes
                if (along - guess).length > close:
                    there, ahead, _i, off = self.bvh.find_nearest(along)
            if step > 0.0625 and (off > close or out.dot(ahead) <= 0.0):
                step *= 0.5  # it's too far to tell, or this went through the wall
                continue
            place, out, done, step = there, ahead, to, step * 2.0
        for _ in range(6):
            before = place
            place, out, _i, _d = self.bvh.find_nearest(goal + out * out.dot(place - goal))
            if (place - before).length < (goal - start).length * 1e-3:
                break
        return place, out

    @cached_property
    def _outwards(self):
        """1 when the normals point out of the reference and -1 when it is inside out. Seen from all around, its
        faces show their front or their back. 0 for an open sheet, where you see some of both."""
        fronts, backs = 0, 0
        for i in range(64):
            z, turn = (i + 0.5) / 32.0 - 1.0, i * 2.4  # spread evenly over a ball
            flat = math.sqrt(1.0 - z * z)
            look = Vector((math.cos(turn) * flat, math.sin(turn) * flat, z))
            _loc, n, _i, _d = self.bvh.ray_cast(self.inv @ (self._middle - look * self._reach), self.inv.to_3x3() @ look)
            if n is not None and n.dot(self.inv.to_3x3() @ look) < 0.0:
                fronts += 1
            elif n is not None:
                backs += 1
        return 1.0 if fronts > backs * 9 else -1.0 if backs > fronts * 9 else 0.0

    def normal(self, world):
        """Surface normal at the point nearest to `world`."""
        _loc, n = self._at(world)
        return Vector((0.0, 0.0, 1.0)) if n is None else n

    def ray(self, origin, direction):
        """First hit of a ray on the surface, or None."""
        direction = direction.normalized()
        # an orthographic view starts its rays hundreds of metres out: come up to the reference first
        away = (self._middle - origin).dot(direction) - self._reach
        o = self.inv @ (origin + direction * max(away, 0.0))
        d = _ray_direction(self.inv.to_3x3() @ direction)
        loc, _n, _i, _d = self.bvh.ray_cast(o, d)
        return None if loc is None else self.mw @ loc

    def along(self, start, goal):
        """Go from a point on the surface to the one level with `goal`, which is a bit off the surface. It
        works on the far side of the model too. None when the surface doesn't go that far."""
        way, length = (goal - start).normalized(), (goal - start).length
        if length < 1e-9:
            return start
        p, out = start, None
        for _ in range(7):
            loc, n, _i, _d = self.bvh.find_nearest(self.inv @ p)
            if loc is None:
                return None
            loc, n = self.mw @ loc, (self.nmat @ n).normalized()
            if out is None:
                out = n
            elif n.dot(out) < 0.0:  # the inside of a sleeve: through to the outside of it
                outside = self.ray(loc + out * (length * 1e-3), out)
                if outside is not None and (outside - loc).length < length:
                    loc, n = outside, -n
            short = (goal - loc).dot(way)
            if abs(short) <= length * 0.005:
                return loc
            slope = way - n * n.dot(way)  # the way, laid down on the surface
            if slope.length_squared < 0.05:
                return None  # it stands across: the end of the model, or a ledge
            p = loc + slope * (short / slope.length_squared)
        return None

    def visible(self, world, eye, slack=None, corners=()):
        """True when nothing on the surface sits between `eye` and `world`. The surface may be up
        to `slack` in front of the point: half a percent of the distance when left out.
        For the middle of an edge or face, give its `corners`: see _under_a_layer."""
        dist = (world - eye).length
        if dist < 1e-9:
            return True
        # look from the point towards the eye, which is hundreds of metres away in an orthographic view
        o = self.inv @ world
        to_eye = self.inv @ eye - o
        dist_local = to_eye.length
        start = dist_local * (0.005 if slack is None else slack / dist) + 1e-5
        if start >= dist_local:
            return True
        d = _ray_direction(to_eye)
        if self.bvh.ray_cast(o + d * start, d, dist_local - start)[0] is not None:
            return False
        return not (corners and self._under_a_layer(o, d, start, [self.inv @ c for c in corners]))

    def _under_a_layer(self, middle, to_eye, slack, corners):
        """The surface may be in front of the middle of an edge or face, because that is flat and dips under
        a curved surface. But when that slack is more than a part is thick, it could just as well be on the
        back of it. Then the surface at its corners is under the front too, and here half of them is
        enough. The same goes for a shirt under a jacket. All points are local."""
        tiny = self.conform_eps
        _loc, out, _i, _d = self.bvh.ray_cast(middle + to_eye * tiny, to_eye, slack)
        if out is None:
            return False  # nothing in front of it
        if out.dot(to_eye) < 0.0:
            out = -out  # a reference can have faces that are inside out
        places = [self.bvh.find_nearest(c)[0] for c in corners]
        under = [p for p in places if self.bvh.ray_cast(p + out * tiny, out, slack)[0] is not None]
        return len(under) * 2 >= len(places)

    # ------------------------------------------------------------ the mirror plane
    def plane_coord(self, world, axis):
        """Signed distance from the mirror plane."""
        return (self.inv @ world)[axis]

    def to_plane(self, world, axis):
        w = self.inv @ world
        w[axis] = 0.0
        return self.mw @ w

    def reflect(self, world, axis):
        w = self.inv @ world
        w[axis] = -w[axis]
        return self.mw @ w

    def snap_in_plane(self, world, axis, view_dir, beside=None):
        """Surface point on the mirror plane near `world`, as seen by the viewer.

        view_dir: function giving the viewing direction at a world point. The search
        runs along that direction inside the plane, so the result is the centre-line
        point the artist is looking at, not one on the far side of the reference.

        beside: a point on the surface near there, `world` itself when left out. The result is on the same
        layer: the outside of a thin wall, or the jacket and not the shirt."""
        p = self.to_plane(world, axis)
        e = Vector((0.0, 0.0, 0.0))
        e[axis] = 1.0
        nw = (self.nmat @ e).normalized()
        d = view_dir(p).normalized()
        dp = d - nw * d.dot(nw)
        if dp.length < 1e-4:
            sn = self.normal(p)
            dp = -(sn - nw * sn.dot(nw))
        if dp.length < 1e-6:
            return p
        dp.normalize()
        # From here on all points are local. Those on the plane are exactly on it: a tiny bit next to it, a ray
        # can slip through between the faces on both sides.
        at, here = self.inv @ p, self.inv @ (world if beside is None else beside)
        far = self.inv.to_3x3() @ (dp * self._reach)
        at[axis] = far[axis] = 0.0
        hits = self._hits(at, far)
        if not hits:
            return p
        return self.mw @ self._same_layer(hits, at, here, far)[1]

    def _hits(self, point, far):
        """Where the line through a point meets the surface: [(how far behind the point, place, normal)], all local
        and seen along `far`, which leads from the point to outside the reference."""
        way, start, hits = _ray_direction(far), point - far, []
        for _ in range(64):
            loc, n, _i, _d = self.bvh.ray_cast(start, way)
            if loc is None:
                break
            hits.append(((loc - point).dot(way), loc, n))
            start = loc + way * self.conform_eps  # past this face, in whatever units the reference is
        return hits

    def _same_layer(self, hits, at, here, far):
        """Which of these hits on the line through `at`, a point on the mirror plane, is on the layer that `here` is
        on? Under a round surface `at` is soon nearer to the inside of a thin wall, or to the shirt than the jacket."""
        def nearest(some, depth):
            return min(some, key=lambda hit: abs(hit[0] - depth))
        over, first = here - at, nearest(hits, 0.0)
        near = [hit for hit in hits if abs(hit[0] - first[0]) <= over.length]
        if len(near) == 1:
            return first  # there's no other layer that it could be on
        way, out = far.normalized(), self.bvh.find_nearest(here)[1]
        if self._outwards:  # it looks the same way there
            near = [hit for hit in near if hit[2].dot(way) * out.dot(way) > 0.0] or near
        # The surface crosses the plane at a right angle, so it gets about half as far as the slope at `here` leads.
        aim = (over.dot(way) + over.dot(out) / (out.dot(way) or 1e-9)) / 2.0
        # As many layers are in front of it as in front of `here`, and as many behind it. That gives two of them
        # when a loose part is in the way on one of the lines, and with more in the way it tells nothing.
        own = self._hits(here, far)
        if own:
            i = own.index(nearest(own, 0.0))
            counted = [hits[n] for n in (i, i + len(hits) - len(own)) if 0 <= n < len(hits)]
            if counted and all(hit in near for hit in counted):
                near = counted
        return nearest(near, aim)

    def snap_keep_seam(self, world, axis, *ends):
        """Nearest surface point, see snap; a point that is on the mirror plane stays on it.
        No view needed, so this is the one Live Conform uses."""
        on_seam = axis is not None and abs((self.inv @ world)[axis]) <= self.conform_eps
        loc = self.inv @ self.snap(world, *ends)
        if on_seam:
            for _ in range(3):  # settle onto the surface while staying on the plane
                loc = loc.copy()
                loc[axis] = 0.0
                nxt, _n, _i, _d = self.bvh.find_nearest(loc)
                if nxt is None:
                    break
                loc = nxt
            loc = loc.copy()
            loc[axis] = 0.0
        return self.mw @ loc

    def local_distance(self, a, b):
        """Distance between two world points, in the reference's own units."""
        return (self.inv @ a - self.inv @ b).length


# ------------------------------------------------------------ one shared tree
_cache = {"key": None, "surface": None}


def _key(ref):
    return (ref.name, ref.data.name, len(ref.data.polygons),
            tuple(round(x, 6) for row in ref.matrix_world for x in row))


def get(context, ref, fresh=False):
    """The Surface for this reference. It is rebuilt when the reference is replaced or
    moved, when forget() was called, or when fresh is True. None when the reference was deleted, or
    when Blender has no mesh for it because it is switched off (hidden with H is fine): see problem()."""
    if ref.name not in context.scene.objects or ref.type != "MESH":
        return None  # the panel can still hold a deleted one, or one that was converted to a curve
    key = _key(ref)
    if fresh or _cache["surface"] is None or _cache["key"] != key:
        try:
            _cache["surface"] = Surface(ref, context.evaluated_depsgraph_get())
        except (ValueError, SystemError):   # SystemError: Blender 4.2
            return None
        _cache["key"] = key
    return _cache["surface"]


def problem(context, ref):
    """What to tell the artist when there is no Surface for the reference."""
    if ref.name not in context.scene.objects:
        return f"The reference '{ref.name}' isn't in this scene any more. Pick it again"
    if ref.type != "MESH":
        return f"The reference '{ref.name}' isn't a mesh any more. Pick another one"
    return f"The reference '{ref.name}' is switched off in the Outliner (monitor icon or collection). Switch it on first"


def source():
    """Names of the object and mesh the cached tree was made from, or (None, None)."""
    return _cache["key"][:2] if _cache["key"] is not None else (None, None)


def forget():
    """The reference changed shape, or another file was loaded: build a new tree next time."""
    _cache["key"] = None
    _cache["surface"] = None
