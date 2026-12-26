"""Mapped road ends and roadside pads (BNE_ROAD_ENDS=on, drivefeat.py): OpenStreetMap's highway=turning_circle /
turning_loop nodes at a road's dead end as a paved bulb, highway=passing_place as a lay-by beside a single-track road,
highway=mini_roundabout as its painted disc (roads.build_tile: mini_discs). The pads ride on the rounded corners'
machinery (roadcorners.py): their outlines are "fills" of pseudo-corners in its entry, so the ground paint, the photo's
asphalt, the near tiles' road mask and the trees' clearance take them as they take the corners'; grading.Grader holds
the ground under each at its road's planned height (grade). The outlines come from earthfast drivefeat.rs drive_pads:
a disc round a dead end's node (none on a through road), a lay-by with tapers on the side traffic keeps to.

Sizes: a mapped diameter=* (6-40 m); else a turning circle's paved radius 13 m in the Americas and Australia (US
cul-de-sacs: 40-50 ft local-street radii), 9 m elsewhere (European turning heads ~16-20 m across), at least the
road's half width + 3 m; a loop 3 m more. A passing place 2.5 m wide, 15 m long with 6 m tapers (Highland Council
single-track road guidance). A mini roundabout's disc: 1/4 of the narrower crossing road's width each side, 1-2 m
radius (TSRGD diagram 1003.4 domes 1-4 m across).
"""
import logging

import numpy as np
import dnp

import drivefeat
import drivetags

log = logging.getLogger("earthd.roadends")

NATIVE = 612
REACH_M = 4.0               # m from a road's end a turning circle node may stand (on its way: usually the end itself)
SEGS = 32                   # a disc's sides
BIG = ("US", "CA", "MX", "AU", "NZ", "BR", "AR", "CL")
R_BIG, R_SMALL, LOOP_EXTRA = 13.0, 9.0, 3.0
PASS_W = 2.5
KIND = {"turning_circle": 1, "turning_loop": 1, "passing_place": 2}


def _diameter(tags):
    try:
        d = float(str(tags.get("diameter", "")).split()[0].replace(",", "."))
    except (ValueError, IndexError):
        return None
    return d if 6.0 <= d <= 40.0 else None


def node_rows(nodes, half_of=None):
    """(m, 5) rows [x, y, kind, radius, side] of the drive nodes [(x, y, tags, id)] that make pads (KIND), in their
    order. half_of(x, y): the half width of the road there (None: not known, 3 m)."""
    import countrybounds
    import europeinfra
    import navgraph
    cb = countrybounds.bundled()
    out = []
    for x, y, tags, _id, la, lo in nodes:
        k = KIND.get(tags.get("highway"))
        if k is None:
            continue
        c = str(cb.at(la, lo) or "").upper()
        if k == 1:
            d = _diameter(tags)
            r = d / 2 if d else (R_BIG if c in BIG else R_SMALL)
            if tags.get("highway") == "turning_loop" and not d:
                r += LOOP_EXTRA
            out.append([x, y, 1.0, r, 0.0])
        else:
            left = c in navgraph.LEFT_HAND or c in europeinfra.LEFT_HAND
            out.append([x, y, 2.0, PASS_W, 1.0 if left else -1.0])
    return np.array(out, np.float64).reshape(-1, 5)


def _nodes_ll(lon0, lat0, lon1, lat1):
    t = drivetags.DEFAULT[0] if drivetags.DEFAULT else None
    if t is None:
        return None
    return t.nodes(lat0, lon0, lat1, lon1)


def corner_pads(rows, frame):
    """roadcorners' pseudo-corners [{"fills": [outline (k, 3)], "drive_pad": kind, "fid", "centre"}] of the road-end
    and passing-place nodes on rows [(fid, spec, pts (k, 3), lon)] (roadcorners._rows, in frame); [] when off, none or
    the shards cannot be had."""
    if not drivefeat.ENDS or not rows or frame is None:
        return []
    import fast
    fast.require(NATIVE, "drive_pads")
    xy = np.vstack([np.asarray(r[2], np.float64)[:, :2] for r in rows])
    x0, y0 = xy.min(axis=0) - 20.0
    x1, y1 = xy.max(axis=0) + 20.0
    la, lo, _ = frame.enu_to_geodetic(np.array([x0, x1, x0, x1]), np.array([y0, y0, y1, y1]), np.zeros(4))
    got = _nodes_ll(float(np.min(lo)), float(np.min(la)), float(np.max(lo)), float(np.max(la)))
    if not got:
        return []
    got = [g for g in got if g[3].get("highway") in KIND]
    if not got:
        return []
    ll = np.array([[g[1], g[2]] for g in got], np.float64)
    e, n, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], np.zeros(len(ll)))
    nodes = [(float(a), float(b), g[3], g[0], float(g[2]), float(g[1])) for a, b, g in zip(np.asarray(e), np.asarray(n), got)]
    import roads
    paved = [r for r in rows if r[1].kind in roads.BUILT]
    if not paved:
        return []
    nr = node_rows(nodes)
    lines = [np.ascontiguousarray(np.asarray(r[2], np.float64)[:, :2]) for r in paved]
    half = [float(r[1].width) / 2 for r in paved]
    out = []
    for poly, li, c in fast._ef.drive_pads(lines, half, np.ascontiguousarray(nr), REACH_M, SEGS):
        p = np.asarray(poly, np.float64)
        kind = 1 if len(p) == SEGS else 2
        if kind == 1:                   # (a bulb no narrower than its own road + 3 m each side)
            r = float(np.max(dnp.hypot(*(p - np.asarray(c)).T)))
            want = half[li] + 3.0
            if r < want:
                p = np.asarray(c) + (p - np.asarray(c)) * (want / r)
        out.append({"fills": [np.c_[p, np.zeros(len(p))]], "drive_pad": kind, "fid": paved[li][0],
                    "centre": np.asarray(c, np.float64)})
    return out


STRIPS = 5                  # a turning circle's ground: strips along its road's direction
FAR_SLOPE = 0.05            # the steepest its far side goes on past the road's end
MEET_SLOPE = 0.08           # the most a driveway's grade changes to meet the circle at its rim
MEET_M = 15.0               # m a driveway takes at least to come back to its own heights


def _surface(p, c, r):
    """(u, height(xy)) of a turning circle of radius r round c at the end of road Plan p: the road's own profile along
    its last r metres (u: the unit vector back along it), level across, going on past the end at the road's slope
    (FAR_SLOPE at most). None: p does not end there."""
    xy, z = np.asarray(p.xy, np.float64)[:, :2], np.asarray(p.z, np.float64)
    d0, d1 = float(dnp.hypot(*(xy[0] - c))), float(dnp.hypot(*(xy[-1] - c)))
    if min(d0, d1) > REACH_M + 1.0 or len(xy) < 2:
        return None
    if d1 < d0:
        xy, z = xy[::-1], z[::-1]
    s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]
    if s[-1] < 1.0:
        return None
    far = min(r, float(s[-1]))
    u = np.array([dnp.interp(far, s, xy[:, 0]), dnp.interp(far, s, xy[:, 1])]) - xy[0]
    n = float(dnp.hypot(*u))
    if n < 0.5:
        return None
    u = u / n
    half = min(r / 2, float(s[-1]))
    g = float(np.clip((float(dnp.interp(half, s, z)) - z[0]) / half, -FAR_SLOPE, FAR_SLOPE))
    o = xy[0]

    def height(q):
        d = np.asarray(q, np.float64)[:, :2] - o
        t = d[:, 0] * u[0] + d[:, 1] * u[1]
        return np.where(t >= 0.0, dnp.interp(np.maximum(t, 0.0), s, z), z[0] + g * t)
    return u, height


def _meet(p, c, r, height):
    """The lower road's Plan p (a driveway) put on the circle's surface inside it, and eased back to its own heights
    outside (in place)."""
    xy, z = np.asarray(p.xy, np.float64)[:, :2], np.asarray(p.z, np.float64)
    inside = dnp.hypot(*(xy - c).T) <= r
    if not inside.any() or any(p.abut):
        return
    s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]
    want = height(xy) - z
    k = np.flatnonzero(inside)
    out = np.where(inside, want, 0.0)
    for i, way in ((int(k[0]), -1), (int(k[-1]), 1)):
        room = float(s[i] if way < 0 else s[-1] - s[i])
        if room <= 0.0:
            continue
        run = min(max(MEET_M, abs(float(want[i])) / MEET_SLOPE), room)
        w = np.clip(1.0 - (s - s[i]) * way / run, 0.0, 1.0)
        side = (s < s[i]) if way < 0 else (s > s[i])
        out = np.where(side & ~inside, want[i] * w, out)
    mid = (np.arange(len(s)) > k[0]) & (np.arange(len(s)) < k[-1])
    p.z = z + np.where(mid, want, out)


def _bulb(pd, plans, fid, r):
    """[(fid, Plan)] of a turning circle's ground: strips on its road's surface (_surface), the lower roads meeting it at
    the rim (_meet); [] when no road ends there."""
    import grading
    c = pd["centre"]
    near = []
    for f, p in plans:
        xy = np.asarray(p.xy, np.float64)[:, :2]
        d = dnp.hypot(*(xy - c).T)
        if float(d.min()) <= r:
            near.append((min(float(d[0]), float(d[-1])), f, p))
    ends = [q for q in near if q[0] <= REACH_M + 1.0]
    if not ends:
        return []
    main = min(ends, key=lambda q: (-q[2].rank, q[1] != pd["fid"], q[0], q[1]))[2]
    got = _surface(main, c, r)
    if got is None:
        return []
    u, height = got
    for d, _f, p in near:
        if p is not main and (p.rank < main.rank or (p.rank == main.rank and d <= REACH_M + 1.0)):
            _meet(p, c, r, height)
    v = np.array([-u[1], u[0]])
    out = []
    h = r / STRIPS
    for k in range(STRIPS):
        off = -r + h * (2 * k + 1)
        near_ = max(abs(off) - h, 0.0)              # (the strip's side nearest the middle: the whole circle covered)
        reach = float(np.sqrt(r * r - near_ * near_))
        n = max(3, int(np.ceil(2 * reach / 2.0)) + 1)
        line = c + v * off + np.linspace(-reach, reach, n)[:, None] * u
        q = grading.Plan(line, height(line), h + 0.3, road_half=0.0)
        q.rid = grading.road_id(fid)
        out.append((fid, q))
    return out


def grade(pads, plans, frame=None):
    """[(fid, Plan)] holding the ground under each pad at its road's planned height (plans [(fid, Plan)] of the cell):
    a disc on its road's own slope, the driveways meeting it at the rim (_bulb: one level disc at the road's end height
    was a bowl under a road coming down into it, ridges where driveways crossed it, 37.1425,-79.7121, 2026-12-23), else
    (its road ends short of it) as one closed ring Plan of half its radius round its centre, level; a lay-by as a Plan
    along its middle. The level ones' height: the nearest planned point of their road."""
    import grading
    out = []
    by = {}
    for fid, p in plans:
        by.setdefault(fid, []).append(p)
    for k, pd in enumerate(pads):
        ps = by.get(pd["fid"])
        if not ps:
            continue
        c = pd["centre"]
        fid = "drivepad:" + repr((pd["fid"], tuple(np.round(c, 1).tolist())))
        if pd["drive_pad"] == 1:
            r = float(np.max(dnp.hypot(*(np.asarray(pd["fills"][0], np.float64)[:, :2] - c).T)))
            got = _bulb(pd, plans, fid, r)
            if got:
                out.extend(got)
                continue
        best = None
        for p in ps:
            xy = np.asarray(p.xy, np.float64)[:, :2]
            d = dnp.hypot(*(xy - c).T)
            i = int(np.argmin(d))
            if best is None or d[i] < best[0]:
                best = (float(d[i]), float(np.asarray(p.z)[i]))
        z = best[1]
        poly = np.asarray(pd["fills"][0], np.float64)[:, :2]
        if pd["drive_pad"] == 1:
            r = float(np.max(dnp.hypot(*(poly - c).T)))
            t = np.linspace(0.0, 2 * np.pi, 25)
            ring = np.c_[c[0] + 0.5 * r * dnp.cos(t), c[1] + 0.5 * r * dnp.sin(t)]
            q = grading.Plan(ring, np.full(len(ring), z), 0.5 * r + 0.3, road_half=0.0)
        else:
            u = poly[3] - poly[2] if len(poly) == 4 else poly[1] - poly[0]
            u = u / max(float(dnp.hypot(*u)), 1e-9)
            h = 0.5 * 15.0 + 3.0
            line = np.array([c - u * h, c + u * h], np.float64)
            q = grading.Plan(line, np.full(2, z), 0.5 * PASS_W + 0.3, road_half=0.0)
        q.rid = grading.road_id(fid)
        out.append((fid, q))
    return out


def rows_of(parts, frame):
    """junctions-style rows [(fid, spec, pts (k, 3), lon)] of a grading cell's parts [(fid, spec, lon/lat ring)]."""
    got = [(fid, sp, np.asarray(r, np.float64)) for fid, sp, r in parts if len(r) >= 2]
    if not got:
        return []
    ll = np.concatenate([r for _f, _s, r in got])
    e, n, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], np.zeros(len(ll)))
    out, k = [], 0
    for fid, sp, r in got:
        out.append((fid, sp, np.c_[np.asarray(e)[k:k + len(r)], np.asarray(n)[k:k + len(r)], np.zeros(len(r))],
                    float(np.mean(r[:, 0]))))
        k += len(r)
    out.sort(key=lambda row: (row[0], tuple(np.round(row[2][0, :2], 3))))
    return out
