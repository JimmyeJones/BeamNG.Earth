"""Radio telescopes drawn as dishes (the user at Green Bank, 2026-12-23: "green bank is not super accurate": the 100 m
Green Bank Telescope, OSM way 48381034, was a round glass office tower with a box on its roof).

OpenStreetMap maps a radio telescope as man_made=telescope + telescope:type=radio, a node or an outline, sometimes a
building=* as well; Overture keeps the outline of a building only, with nothing that says what it is, and no node. The
index (data/radiodishes.npz, tools/build_radiodishes.py: the whole world's, a few KB) holds the ones drawn, each with
the diameter and height it is drawn at (diameter / height below, decided by the tool), and the buildings among them:
buildings.tile_buildings leaves those out and draws the dishes itself, in every kind of building tile (near, far,
skyline, horizon), as it does the power plants' chimneys.

The dish (build): a paraboloid with its back, on a round concrete base. Every one points at the middle of its sky, the
way an idle array does: ELEVATION up, toward the equator, so an array's dishes all look the same way. From ALIDADE_M
across it stands on a turntable's two A-frames, a smaller one on a pedestal. A dish much taller than it is wide
(OFFSET_RATIO) carries its receivers on an arm that rises from its upper rim (an offset feed: the Green Bank Telescope,
MeerKAT), the others over their middle on four struts. Plain white paint from vertex colours in an existing material.
(c) OpenStreetMap contributors (data/radiodishes.NOTICE.md).
"""
import logging
import math
import os

import numpy as np
import dmath

log = logging.getLogger("earthd.radiodishes")

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "radiodishes.npz")
CLS = "radio_dish"              # (the Spec class)
DISH, LEAVE_OUT = 0, 1          # an entry's kind: drawn; or a building only left out (no dish that can be drawn)

# ------------------------------------------------------------------------------------------- the sizes (the tool's)

MIN_D, MAX_D = 3.0, 120.0       # m across: smaller ones are aerials (Nobeyama's 84 of 0.8 m); a larger one lies fixed in
                                # the ground (FAST, 500 m) or is still being built
OUTLINE_D = (4.0, 33.5)         # m: a round outline with no diameter mapped is a dish this size: larger round ones are
                                # mostly fields of aerials on the ground (LOFAR, the Murchison arrays) and radomes
OUTLINE_ROUND = 0.9             # 4 pi A / P^2 at least
FLAT_RATIO = 0.2                # mapped lower than this share of its width: a field of aerials (LOFAR's 0.7 m)
HEIGHT_K, HEIGHT_C = 1.1, 1.0   # m: height with none mapped, HEIGHT_K x diameter + HEIGHT_C (the VLA's 25 m: 28.5)
LEAVE_OUT_M2 = 1000.0           # a building this large that is a radio telescope but no dish we can draw: nothing


def height(d, mapped=None):
    """The height (m) a dish of diameter d is drawn at: the mapped one within what a steerable dish has, 0.95 to 1.5
    times its diameter (or 8 m over it, a small one on a tall pedestal). Mapped heights from 25 m dishes to 100 m ones
    are within it (27 m for the VLA's 25 m, 19.5 for MeerKAT's 13.5) but Green Bank's: 178 m, really 148 (485 ft, the
    observatory's figure), drawn at 150."""
    if mapped is None or not mapped >= 0.6 * d:
        return HEIGHT_K * d + HEIGHT_C
    return min(max(mapped, 0.95 * d), max(1.5 * d, d + 8.0))


def diameter(tagged, mapped_h=None, outline=None, roundness=0.0, low_frequency=False):
    """The diameter (m) of a telescope, or None (not a dish we can size): the tagged one, else its round outline's.
    low_frequency: observes in the MHz bands (LOFAR, Nançay: wire aerials, never sized by their outline)."""
    if tagged is not None:
        d = tagged
    elif outline is not None and roundness >= OUTLINE_ROUND and not low_frequency \
            and OUTLINE_D[0] <= outline <= OUTLINE_D[1]:
        d = outline
    else:
        return None
    if not MIN_D <= d <= MAX_D or (mapped_h is not None and mapped_h < FLAT_RATIO * d):
        return None
    return float(d)


# ------------------------------------------------------------------------------------------- the index

_data = []


def _load():
    """The index's columns (sorted by latitude), empty ones when it is missing or unreadable."""
    if not _data:
        try:
            with np.load(PATH, allow_pickle=False) as z:
                d = {k: np.asarray(z[k]) for k in ("lat", "lon", "id", "type", "kind", "building", "diam_cm", "height_cm")}
            if len({len(v) for v in d.values()}) != 1 or (np.diff(d["lat"].astype(np.int64)) < 0).any():
                raise ValueError("columns of different lengths, or not sorted")
        except Exception as ex:
            log.warning("radio dishes: %s: %s: %s", PATH, type(ex).__name__, ex)
            d = {k: np.zeros(0, np.int64) for k in ("lat", "lon", "id", "type", "kind", "building", "diam_cm",
                                                    "height_cm")}
        _data.append(d)
    return _data[0]


class Dish:
    __slots__ = ("x", "y", "lat", "lon", "d", "h", "osm", "outline", "roof")

    def __init__(self, x, y, lat, lon, d, h, osm):
        self.x, self.y, self.lat, self.lon, self.d, self.h, self.osm = x, y, lat, lon, d, h, osm
        self.roof = False           # (stands on a building: Tile.covers)


class Tile:
    """The telescopes reaching a tile, in its frame: records {"w123"} the buildings that are telescopes themselves,
    dishes [Dish]."""

    def __init__(self, records=frozenset(), dishes=()):
        self.records, self.dishes = records, list(dishes)

    def covers(self, ring, ml):
        """Is the building outline ring (n, 2; the frame's) a dish's own base or its photo's outline (left out)? A
        larger mapped building round a dish keeps standing, and the dish on its roof is not drawn (Dish.roof)."""
        lo, hi = ring.min(0), ring.max(0)
        for t in self.dishes:
            if not (lo[0] <= t.x <= hi[0] and lo[1] <= t.y <= hi[1]):
                continue
            if max(hi - lo) <= 1.2 * t.d:
                return True
            from polygon import Path
            if not ml and Path(ring).contains_points(np.array([[t.x, t.y]]))[0]:
                t.roof = True
        return False


def in_tile(frame, x0, y0, x1, y1, margin=60.0):
    """The Tile of box (x0, y0)-(x1, y1) of frame."""
    z = _load()
    if not len(z["lat"]):
        return Tile()
    m = margin
    la, lo, _ = frame.enu_to_geodetic(np.array([x0 - m, x1 + m, x0 - m, x1 + m], np.float64),
                                      np.array([y0 - m, y0 - m, y1 + m, y1 + m], np.float64), np.zeros(4))
    la, lo = np.asarray(la, np.float64), np.asarray(lo, np.float64)
    i0, i1 = np.searchsorted(z["lat"], [math.floor(la.min() * 1e7), math.ceil(la.max() * 1e7)])
    off = (lo - lo[0] + 180.0) % 360.0 - 180.0              # (east of the first corner: the antimeridian too)
    at = (z["lon"][i0:i1] * 1e-7 - lo[0] + 180.0) % 360.0 - 180.0
    rows = np.flatnonzero((at >= off.min()) & (at <= off.max())) + i0
    if not len(rows):
        return Tile()
    lat, lon = z["lat"][rows] * 1e-7, z["lon"][rows] * 1e-7
    e, n, _ = frame.geodetic_to_enu(lat, lon, np.zeros(len(rows)))
    records, dishes = set(), []
    for k, i in enumerate(rows.tolist()):
        osm = "nwr"[int(z["type"][i])] + str(int(z["id"][i]))
        if z["building"][i]:
            records.add(osm)
        if z["kind"][i] == DISH:
            dishes.append(Dish(float(np.asarray(e)[k]), float(np.asarray(n)[k]), float(lat[k]), float(lon[k]),
                               float(z["diam_cm"][i]) / 100.0, float(z["height_cm"][i]) / 100.0, osm))
    return Tile(frozenset(records), dishes)


# ------------------------------------------------------------------------------------------- the model

ELEVATION = math.radians(60.0)
SIN, COS = dmath.sin(ELEVATION), dmath.cos(ELEVATION)
FOCUS = 0.4                     # (everything below in diameters) the focal length, ...
VERTEX = 0.10                   # ... the dish's middle in front of the axle it tilts on, ...
RIM = VERTEX + 0.25 / (4.0 * FOCUS)     # ... and its rim (z = VERTEX + r^2 / 4f)
RIM_TOP = RIM * SIN + 0.5 * COS         # the rim's highest point over the axle
OFFSET_RATIO, OFFSET_MIN_D = 1.3, 10.0  # taller than this times its diameter: an offset feed (from this diameter)
OFFSET_AXLE = 0.5               # its axle's height
ALIDADE_M = 20.0                # m across: on a turntable's A-frames from here
BASE_ALIDADE, BASE_PEDESTAL = 0.34, 0.20        # the concrete base's radius
BASE_UP_M, BASE_DOWN_M = 0.3, 1.0       # m it stands over its highest ground and reaches under its lowest
PAINT, STEEL, CONCRETE = (238, 239, 240, 255), (204, 207, 210, 255), (158, 156, 150, 255)


def shape(d, h, lat):
    """(diameter, height, the axle's height, the feed arm's length or 0, the sign of north: where it looks) in m."""
    side = -1.0 if lat >= 0 else 1.0
    if d >= OFFSET_MIN_D and h > OFFSET_RATIO * d:
        # (the arm's tip, a little inside the rim, at the mapped height)
        arm = (h / d - OFFSET_AXLE - RIM * SIN - 0.45 * COS) / SIN
        return float(d), float(h), OFFSET_AXLE * d, float(min(max(arm, 0.2), 0.7)) * d, side
    return float(d), float(h), max(h - RIM_TOP * d, 0.42 * d), 0.0, side


def base_radius(d):
    return d * (BASE_ALIDADE if d >= ALIDADE_M else BASE_PEDESTAL)


def _circle(n):
    a = [2.0 * math.pi * k / n for k in range(n)]
    return [(dmath.cos(t), dmath.sin(t)) for t in a]


def build(m, spec, gmin, gmax, mat, uv, lite=False):
    """The dish of spec (pp: shape() + its (x, y)) into Mesh m, all of material index mat sampled at uv (nearly white:
    the vertex colours are its colours). lite: from afar and for physics, ~1/3 of the triangles."""
    d, h, axle, arm, side, cx, cy = spec.pp
    paint, steel, concrete = (mat, PAINT), (mat, STEEL), (mat, CONCRETE)
    foot = gmax + BASE_UP_M
    c = np.array([cx, cy, foot - BASE_UP_M + axle])
    s = np.array([-side, 0.0, 0.0])                     # along the axle, ...
    t = np.array([0.0, -side * SIN, COS])               # ... up the dish's face, ...
    p = np.array([0.0, side * COS, SIN])                # ... and where it looks (s x t)

    def quad(a, b, e, f, tok):
        m.quad(tuple(a), tuple(b), tuple(e), tuple(f), uv, uv, uv, uv, tok)

    def at(x, y, z):                                    # (a point on the dish's own axes, in diameters)
        return c + (s * x + t * y + p * z) * d

    def lathe(profile, n, tok, o=c, axes=(s, t, p), k=d):
        """A surface round the axis: profile [(radius, along)] in k, from the axis out over its top (or in under it)."""
        ring = _circle(n)
        pts = [[o + (axes[0] * x * r + axes[1] * y * r + axes[2] * z) * k for x, y in ring] for r, z in profile]
        for a, b in zip(pts[:-1], pts[1:]):
            for i in range(n):
                j = (i + 1) % n
                if (a[i] == a[j]).all():
                    m.tri(tuple(a[i]), tuple(b[i]), tuple(b[j]), uv, uv, uv, tok)
                elif (b[i] == b[j]).all():
                    m.tri(tuple(a[i]), tuple(b[i]), tuple(a[j]), uv, uv, uv, tok)
                else:
                    quad(a[i], b[i], b[j], a[j], tok)

    def bar(a, b, w0, w1, tok):
        """A square bar from a to b, w0 wide there and w1 here, closed at its ends."""
        v = b - a
        v = v / math.sqrt(float((v * v).sum()))
        q = np.cross(v, (0.0, 0.0, 1.0) if abs(v[2]) < 0.9 else (1.0, 0.0, 0.0))
        q = q / math.sqrt(float((q * q).sum()))
        r = np.cross(v, q)
        ends = [[e + (q * x + r * y) * w / 2.0 for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                for e, w in ((a, w0), (b, w1))]
        for i in range(4):
            j = (i + 1) % 4
            quad(ends[0][i], ends[0][j], ends[1][j], ends[1][i], tok)
        quad(ends[0][3], ends[0][2], ends[0][1], ends[0][0], tok)
        quad(*ends[1], tok)

    big = d >= ALIDADE_M
    n = 12 if lite else 32 if big else 20
    # the dish: its face (from its middle out) and its back (from the rim in to the hub on the axle)
    face = [0.0, 0.28, 0.5] if lite else [0.0, 0.15, 0.3, 0.41, 0.5] if big else [0.0, 0.2, 0.36, 0.5]
    lathe([(r, VERTEX + r * r / (4.0 * FOCUS)) for r in face], n, paint)
    lathe([(0.5, RIM), (0.1, 0.0), (0.0, 0.0)] if lite else [(0.5, RIM), (0.32, 0.085), (0.1, 0.0), (0.0, 0.0)],
          n, steel)
    # its receivers
    w = 0.012
    if arm:
        a, top = at(0.0, 0.47, RIM - 0.10), at(0.0, 0.45, RIM + arm / d)
        knee = at(0.0, 0.53, RIM + 0.45 * arm / d)
        bar(a, knee, 0.07 * d, 0.055 * d, steel)
        bar(knee, top, 0.055 * d, 0.045 * d, steel)
        bar(top - (p * 0.05 + t * 0.03) * d, top - (p * 0.05 + t * 0.12) * d, 0.08 * d, 0.05 * d, paint)
    else:
        tip = VERTEX + 0.95 * FOCUS
        r0 = 0.32
        for x, y in ((r0, 0.0), (0.0, r0), (-r0, 0.0), (0.0, -r0))[:: 2 if lite else 1]:
            bar(at(x, y, VERTEX + r0 * r0 / (4.0 * FOCUS)), at(x * 0.1, y * 0.1, tip), w * d, w * d, steel)
        bar(at(0.0, 0.0, tip - 0.02), at(0.0, 0.0, tip + 0.03), 0.09 * d, 0.06 * d, paint)
    # the axle, the counterweight behind it, and what carries them
    b = 0.24 if big else 0.17
    bar(at(-b - 0.02, 0.0, 0.0), at(b + 0.02, 0.0, 0.0), 0.05 * d, 0.05 * d, steel)
    bar(at(0.0, 0.0, 0.0), at(0.0, 0.0, -0.2 if big else -0.12), 0.05 * d, 0.13 * d, steel)
    base = np.array([cx, cy, 0.0])
    world = (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]))
    rb = base_radius(d)
    lathe([(0.0, foot), (rb, foot), (rb, gmin - BASE_DOWN_M)], 12 if lite else 24, concrete, base, world, 1.0)
    if big:
        f = 0.21 * d
        mid = foot + 0.45 * (c[2] - foot)
        for sx in (-1.0, 1.0):
            top = c + s * sx * b * d
            feet = [np.array([top[0], cy + sy * f, foot - 0.1]) for sy in (-1.0, 1.0)]
            for q in feet:
                bar(q, top, 0.035 * d, 0.03 * d, steel)
            bar(feet[0] + (0.0, 0.0, 0.03 * d), feet[1] + (0.0, 0.0, 0.03 * d), 0.03 * d, 0.03 * d, steel)
            if not lite:
                e0, e1 = [q + (top - q) * ((mid - q[2]) / (top[2] - q[2])) for q in feet]
                bar(e0, e1, 0.02 * d, 0.02 * d, steel)
        for sy in (-1.0, 1.0):
            lo = np.array([cx, cy + sy * f, foot + 0.02 * d])
            bar(lo - (b * d, 0.0, 0.0), lo + (b * d, 0.0, 0.0), 0.03 * d, 0.03 * d, steel)
    else:
        neck = c[2] - 0.16 * d
        lathe([(0.0, neck), (0.09 * d, neck), (0.13 * d, foot - 0.1)], 8 if lite else 12, steel, base, world, 1.0)
        for sx in (-1.0, 1.0):
            bar(np.array([cx + sx * 0.05 * d, cy, neck - 0.04 * d]), c + s * -side * sx * b * d, 0.06 * d, 0.05 * d, steel)
