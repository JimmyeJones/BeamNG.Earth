"""Slender steel structures mapped as buildings, drawn as beams rather than as walls round their footprints
(buildings.py; Launch Complex 39B in Florida, OSM 3D, the user's report 2026-12-28).

STRUT: a leg. OSM maps a water tower's sloping leg as a strip a few decimetres wide, from the ground to the tank, under
a one-way sloped roof (skillion) that rises by the leg's whole height along it: the leg is its sloping edge.

LATTICE: a tall slender steel footprint under a pyramidal roof of (nearly) its whole height: a lattice tower, its feet
the footprint's corners and its top the roof's. The pad's three 146 m lightning towers, 22-24 m wide at the foot, were
solid white pyramids. A leg from each corner to the top, a ring and a diagonal on each side every bay, a bay about as
high as the tower is wide there."""
import math

import numpy as np

import dmath

STRUT = "bne_strut"
LATTICE = "bne_lattice"
CLASSES = (STRUT, LATTICE)
STRUT_RISE_SHARE = 0.8      # of the height at least: a skillion rising this much is a leg, not a roof
STRUT_MIN_HALF_M = 0.15     # m: half of a leg's thickness at least
LATTICE_ROOF_SHARE = 0.8    # of the height at least: the pyramid is the tower
LATTICE_MIN_H = 40.0        # m
LATTICE_MIN_M2 = 20.0       # m2: a smaller footprint is a spire, a solid one as before
LATTICE_CORNERS = 6         # a footprint of more corners: its oriented box's four
LATTICE_TOP_SHARE = 0.03    # the top's size over the foot's
LATTICE_LEG_SHARE = 1.0 / 60.0      # a leg's half thickness over the foot's width, ...
LATTICE_LEG_M = (0.15, 0.4)         # ... within these m; the bracing LATTICE_BRACE of it
LATTICE_BRACE = 0.5
LATTICE_BAYS = 14           # at most


def is_strut(attrs, h):
    """Whether a slender footprint (buildings.slender_mapped) h m high is a sloping leg."""
    rh, d = attrs.get("roof_height"), attrs.get("roof_direction")
    return ((attrs.get("roof_shape") or "").lower() == "skillion" and rh is not None and np.isfinite(rh)
            and float(rh) >= STRUT_RISE_SHARE * h and d is not None and np.isfinite(d))


def is_lattice(attrs, h, area):
    """Whether a slender steel building h m high on area m2 (plan's mast) is a lattice tower."""
    rh = attrs.get("roof_height")
    return ((attrs.get("roof_shape") or "").lower() == "pyramidal" and rh is not None and np.isfinite(rh)
            and float(rh) >= LATTICE_ROOF_SHARE * h and h >= LATTICE_MIN_H and area >= LATTICE_MIN_M2)


def beam(m, a, b, half, tok, uv=(0.0, 0.0), u=None):
    """A straight beam from a to b (x, y, z; b the higher), its level cross-section a square of half size half along u
    (a unit x, y; its own way without one): four sides, a top and a bottom."""
    d = np.array([b[0] - a[0], b[1] - a[1]], np.float64)
    if u is None:
        n = math.sqrt(float(d[0] * d[0] + d[1] * d[1]))
        u = d / n if n > 1e-6 else np.array([1.0, 0.0])
    v = np.array([-u[1], u[0]])
    off = [(-u - v) * half, (u - v) * half, (u + v) * half, (v - u) * half]
    lo = [(float(a[0] + o[0]), float(a[1] + o[1]), float(a[2])) for o in off]
    hi = [(float(b[0] + o[0]), float(b[1] + o[1]), float(b[2])) for o in off]
    for i in range(4):
        j = (i + 1) % 4
        m.quad(lo[i], lo[j], hi[j], hi[i], uv, uv, uv, uv, tok)
    m.quad(hi[0], hi[1], hi[2], hi[3], uv, uv, uv, uv, tok)
    m.quad(lo[3], lo[2], lo[1], lo[0], uv, uv, uv, uv, tok)


def _bays(width, h):
    """The heights (shares of h, from 0 to 1) of a tower's rings: a bay as high as the tower is wide at its foot,
    LATTICE_BAYS at most, and the last the slender top's."""
    out, z = [0.0], 0.0
    while len(out) < LATTICE_BAYS:
        z += max(width * (1.0 - z / h), h / LATTICE_BAYS / 2)
        if z >= 0.95 * h:
            break
        out.append(z / h)
    return out + [1.0]


def _lattice(m, spec, z_ground, z_top, tok, uv, legs_only):
    import buildings
    r = np.asarray(spec.ring, np.float64)[:, :2]
    if len(r) > LATTICE_CORNERS:
        c, u, hl, hw = buildings.oriented_box(r)
        v = np.array([-u[1], u[0]])
        r = np.array([c - u * hl - v * hw, c + u * hl - v * hw, c + u * hl + v * hw, c - u * hl + v * hw])
    c = r.mean(0)
    n, h = len(r), z_top - z_ground
    side = [r[(i + 1) % n] - r[i] for i in range(n)]
    width = max(math.sqrt(float(s[0] * s[0] + s[1] * s[1])) for s in side)
    half = min(max(width * LATTICE_LEG_SHARE, LATTICE_LEG_M[0]), LATTICE_LEG_M[1])

    def at(i, t):
        p = c + (r[i % n] - c) * (1.0 - t * (1.0 - LATTICE_TOP_SHARE))
        return float(p[0]), float(p[1]), z_ground + t * h
    for i in range(n):
        beam(m, at(i, 0.0), at(i, 1.0), half, tok, uv)
    if legs_only:
        return
    b = half * LATTICE_BRACE
    bays = _bays(width, h)
    for k, (t0, t1) in enumerate(zip(bays[:-1], bays[1:])):
        for i in range(n):
            j = i + 1
            beam(m, *((at(i, t0), at(j, t1)) if k % 2 else (at(j, t0), at(i, t1))), b, tok, uv)
            p, q = at(i, t1), at(j, t1)
            _bar(m, p, q, b, tok, uv)


def _bar(m, p, q, half, tok, uv):
    """A level bar from p to q (at one height), 2 half across and high: a closed box."""
    d = np.array([q[0] - p[0], q[1] - p[1]])
    n = math.sqrt(float(d[0] * d[0] + d[1] * d[1]))
    if n < 4 * half:            # (at the narrow top the legs meet)
        return
    v = np.array([-d[1], d[0]]) / n * half
    ends = []
    for e in (p, q):
        ends.append([(float(e[0] + sv * v[0]), float(e[1] + sv * v[1]), e[2] + sz * half)
                     for sv, sz in ((1, -1), (-1, -1), (-1, 1), (1, 1))])
    a, b = ends
    for i in range(4):
        j = (i + 1) % 4
        m.quad(a[j], a[i], b[i], b[j], uv, uv, uv, uv, tok)
    m.quad(a[0], a[1], a[2], a[3], uv, uv, uv, uv, tok)
    m.quad(b[3], b[2], b[1], b[0], uv, uv, uv, uv, tok)


def build(m, spec, z_ground, z_top, tok, uv=(0.0, 0.0), legs_only=False):
    """spec (one of CLASSES) into m, from z_ground (under its lowest ground) to z_top. legs_only: a lattice without
    its bracing (physics, the skyline)."""
    if spec.cls == LATTICE:
        _lattice(m, spec, z_ground, z_top, tok, uv, legs_only)
        return
    r = np.asarray(spec.ring, np.float64)[:, :2]
    s = math.radians(float(spec.slope_dir))
    up = np.array([-dmath.sin(s), -dmath.cos(s)])       # (roof:direction: the way the slope faces, down it)
    t = r[:, 0] * up[0] + r[:, 1] * up[1]
    w = r[:, 1] * up[0] - r[:, 0] * up[1]
    half = max(float(w.max() - w.min()) / 2, STRUT_MIN_HALF_M)
    mid = float(w.max() + w.min()) / 2
    t0, t1 = float(t.min()) + half, float(t.max()) - half
    if t1 < t0:
        t0 = t1 = (t0 + t1) / 2
    side = np.array([-up[1], up[0]]) * mid
    a, b = up * t0 + side, up * t1 + side
    beam(m, (a[0], a[1], z_ground), (b[0], b[1], z_top), half, tok, uv, up)
