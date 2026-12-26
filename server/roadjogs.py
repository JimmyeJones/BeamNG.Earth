"""A main road's sideways jog at a driveway made straight (the play test of 2026-12-23: VA 40 in Rocky Mount VA,
37.0150,-79.8656, "road is not straight").

A road's line has a vertex at every junction, and OpenStreetMap's mappers now and then drew one a metre or three beside
the road: VA 40 turned 9 degrees left, 17 right and 8 left again within 40 m, the yellow line with it. roadsmooth keeps
a junction's vertex where it is, so the jog stayed. Here, before the bends are rounded, a through road's vertices within
REACH_M of such a junction are moved onto the line between its vertices before and after them, and the minor roads'
vertices on them move along.

Only where the road goes the same way before and after (NET_DEG: a real bend stays), the junction is OFF_M beside the
line, every other road there is a minor one (MINOR), nothing there is a bridge or tunnel, and every road that would move
lies wholly within the cell: no other cell has any of them, so none sees another line."""
import os

import numpy as np

import dmath
import dnp

VERSION = 1
ON = os.environ.get("BNE_ROAD_JOGS", "on") not in ("off", "0", "false")
MAIN = {"trunk", "primary", "secondary", "tertiary"}
MINOR = {"service", "unknown", "track", "driveway"}
REACH_M = 15.0
AHEAD_M = 25.0              # the road's heading is taken over this much beyond those
OFF_M = (1.2, 4.0)
GAP_M = 90.0               # the two vertices beside the jog at most this far apart
NET_DEG = 12.0


def _at(q, s, t):
    return np.array([dnp.interp(t, s, q[:, 0]), dnp.interp(t, s, q[:, 1])])


def _along(q):
    return np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(q, axis=0).T))]


def straightened(q, v):
    """(vertex indices, their new points) of line q (n, 2) with the jog at its vertex v taken out; None: no jog. The
    vertices within REACH_M of v go onto the line between the last one before them and the first after, bowed as far
    as the road's headings beyond those two differ."""
    s = _along(q)
    near = np.abs(s - s[v]) < REACH_M
    k = np.flatnonzero(near)
    i, j = int(k[0]) - 1, int(k[-1]) + 1
    if i < 0 or j >= len(q) or s[i] < AHEAD_M or s[-1] - s[j] < AHEAD_M:
        return None
    p1, p2 = np.array(q[i]), np.array(q[j])
    a, b, d = p1 - _at(q, s, s[i] - AHEAD_M), _at(q, s, s[j] + AHEAD_M) - p2, p2 - p1
    la, lb, ld = (float(dnp.hypot(*w)) for w in (a, b, d))
    if min(la, lb) < 0.98 * AHEAD_M or ld > GAP_M or ld < 1.0:      # (a bend within either stretch; too far to say)
        return None
    cos_net = dmath.cos(np.radians(NET_DEG))
    for x, y, lx, ly in ((a, b, la, lb), (a, d, la, ld), (d, b, ld, lb)):
        if float(x[0] * y[0] + x[1] * y[1]) < cos_net * lx * ly:
            return None
    w = ((q[k, 0] - p1[0]) * d[0] + (q[k, 1] - p1[1]) * d[1]) / (ld * ld)
    if not ((np.diff(np.r_[0.0, w, 1.0]) > 0).all()):
        return None
    bow = (a / la - b / lb) * ld / 8        # (the middle of the curve joining both headings)
    new = p1[None] + w[:, None] * d[None] + (4 * w * (1 - w))[:, None] * bow[None]
    off = float(dnp.hypot(*(new - q[k]).T).max())
    return (k, new) if OFF_M[0] <= off <= OFF_M[1] else None


def _raised(f):
    """The features with a bridge or tunnel stretch."""
    t = f.rules.get("flags")
    if t is None or not len(t.feature):
        return set()
    return {int(i) for i, v in zip(t.feature, t.value) if "bridge" in str(v) or "tunnel" in str(v)}


def apply(f, frame, bounds):
    """The roads layer f (en localized in frame) without those jogs, in place; bounds: the cell's (lon0, lat0, lon1, lat1)."""
    if not ON or f is None or not len(f) or f.en is None or "class" not in f.attrs:
        return f
    con = f.rules.get("connectors")
    if con is None or not len(con.feature):
        return f
    po, ro, co = (np.asarray(x, np.int64) for x in (f.part_off, f.ring_off, f.coord_off))
    cls = [str(c) for c in f.attrs["class"]]
    lo, hi = co[ro[po[:-1]]], co[ro[po[1:]]]
    main = [i for i in range(len(f)) if cls[i] in MAIN and po[i + 1] - po[i] == 1 and hi[i] - lo[i] >= 4]
    if not main:
        return f
    ll = np.asarray(f.lonlat)
    at = {}                     # a point's (feature, vertex)s, of the main roads' interior points
    for i in main:
        for v in range(int(lo[i]) + 1, int(hi[i]) - 1):
            at[(ll[v, 0], ll[v, 1])] = []
    owner = np.repeat(np.arange(len(f)), hi - lo)
    if len(owner) != len(ll):
        return f
    for v, p in enumerate(zip(ll[:, 0], ll[:, 1])):
        if p in at:
            at[p].append(v)
    raised, inside, moved = None, {}, {}

    def whole(j):
        if j not in inside:
            q = ll[lo[j]:hi[j]]
            inside[j] = bool((q[:, 0] > bounds[0]).all() and (q[:, 0] < bounds[2]).all()
                             and (q[:, 1] > bounds[1]).all() and (q[:, 1] < bounds[3]).all())
        return inside[j]
    for i in main:
        a, b = int(lo[i]), int(hi[i])
        for v in range(a + 1, b - 1):
            if len(at[(ll[v, 0], ll[v, 1])]) < 2 or v in moved:
                continue
            got = straightened(np.asarray(f.en[a:b], np.float64), v - a)
            if got is None:
                continue
            move = {}
            for k, p in zip(got[0].tolist(), got[1]):
                for u in at.get((ll[a + k, 0], ll[a + k, 1]), [a + k]):
                    move[u] = p
            roads = {int(owner[u]) for u in move}
            raised = _raised(f) if raised is None else raised
            if (any(u in moved for u in move) or raised & roads or not all(whole(j) for j in roads)
                    or any(cls[j] not in MINOR for j in roads - {i})):
                continue
            moved.update(move)
    if moved:
        k = np.array(sorted(moved))
        f.en, f.lonlat = np.array(f.en), np.array(f.lonlat)
        en = np.array([moved[u] for u in k.tolist()], np.float64)
        lat, lon, _ = frame.enu_to_geodetic(en[:, 0], en[:, 1], 0.0)
        f.en[k] = en
        f.lonlat[k, 0], f.lonlat[k, 1] = lon, lat
        for key in ("_xy_in", "_centres", "_boxes", "_boxes_in", "_ll_boxes", "_lonlat_boxes", "_feature_boxes"):
            f.__dict__.pop(key, None)
    return f
