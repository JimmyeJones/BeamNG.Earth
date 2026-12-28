"""Slender steel structures mapped as buildings, drawn as beams rather than as walls round their footprints (buildings.py;
Launch Complex 39B in Florida, OSM 3D, the user's report 2026-12-28).

STRUT: a leg. OSM maps a water tower's sloping leg as a strip a few decimetres wide, from the ground to the tank, under
a one-way sloped roof (skillion) that rises by the leg's whole height along it: the leg is its sloping edge."""
import math

import numpy as np

import dmath

STRUT = "bne_strut"
CLASSES = (STRUT,)
STRUT_RISE_SHARE = 0.8      # of the height at least: a skillion rising this much is a leg, not a roof
STRUT_MIN_HALF_M = 0.15     # m: half of a leg's thickness at least


def is_strut(attrs, h):
    """Whether a slender footprint (buildings.slender_mapped) h m high is a sloping leg."""
    rh, d = attrs.get("roof_height"), attrs.get("roof_direction")
    return ((attrs.get("roof_shape") or "").lower() == "skillion" and rh is not None and np.isfinite(rh)
            and float(rh) >= STRUT_RISE_SHARE * h and d is not None and np.isfinite(d))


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


def build(m, spec, z_ground, z_top, tok, uv=(0.0, 0.0)):
    """spec (one of CLASSES) into m, from z_ground (under its lowest ground) to z_top."""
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
