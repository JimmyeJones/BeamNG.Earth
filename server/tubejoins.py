"""Tunnel tubes that run into each other: where two tunnels merge or split underground each part got a whole tube of its
own (roadmesh.tunnel), so the wall of the one stood across the lanes of the other until the two had parted by a tube's
width (Pittsburgh, ba39f86a at 40.44024, -79.99334: a wall down the middle of the lanes; 2026-12-23).

plan() (roads._tunnel_chunks): which tubes and open sections of a tile's tunnels each tube is opened to ("joins" on its
chunk) and which of its ends is a junction ("cap"). A pure reading of the whole parts, the same in every tile.
opened() (roadmesh.tunnel): a tube's triangles without what lies inside the tubes it joins, cut on their inner faces, so
what is left of them all is the inside of the one room they make: no wall in it, and closed all round. A tube's end at a
junction gets a wall where no other tube goes on from it. A tube whose walls stand in no other's lanes is left as it was.

BNE_TUBE_JOINS=off: as before."""
import math
import os

import numpy as np

import dnp

ON = os.environ.get("BNE_TUBE_JOINS", "on").strip().lower() not in ("0", "off", "false", "no")

STEP_M = 1.0            # m between the points of a wall looked at (plan)
LANE_IN_M = 0.1         # m a wall stands inside another's carriageway at least to be in its lanes
NODE_M = 0.5            # m: ends this near (and NODE_DZ_M in height) are one junction
NODE_DZ_M = 1.5
STRAIGHT_COS = 0.7      # two ends leaving a junction of two nearer to straight on than this: one tube going on
UNDER_M = 2.0           # m: a tube this much over another's floor keeps its walls (the other passes under it)
SHOULDER_DZ_M = 0.6     # m: ... and this much its shoulders where they lie over the other's shoulders, not its lanes
CAR_H = 4.5             # m over a floor a wall is in the way of a lorry
REACH_M = 30.0          # m past a chunk's own box the joined lines are kept on it
OPEN_H = 4.4            # m over an open section's road that a tube beside it is cut away ...
OPEN_OVER_M = 1.0       # ... where that road lies this much over its floor at most (higher: a road over the tunnel, its
                        # tube stays: without it that road had a hole down to the tunnel in it)
APPROACH_M = 80.0       # m of the road out of a tunnel's mouth looked at beside the other tunnels ...
APPROACH_JOIN_M = 1.0   # ... an end of it this near the mouth, or the last one's far end
APPROACH_STEP_M = 4.0
APPROACH_GRADE = 0.06
MOUTH_DZ_M = 1.5        # ... the ground this near the tunnel's end there (a street over the hill can end over it)
FILL_REACH_M = 4.0      # m past a tube's wall an open road's lanes get a floor where the tube is cut away for them (the
                        # terrain's hole round the tube reaches past its wall) ...
CURTAIN_M = 0.25        # m over that road the ground is in its way (curtain)
FILL_UNDER_M = 0.06     # ... this far under the road
BED_UNDER_M = 0.12      # m the bed lies under the lowest floor there (bed) ...
BED_STEP_M = 4.0
OPEN_SIDE_M = 0.3       # ... and past its carriageway's edges
EPS_M = 0.03            # m the cut keeps past the other's face: the two tubes' faces overlap, no crack between them
FLOOR_EPS_M = 0.08      # m under the other's floor its walls are cut down to
CAP_REACH_M = 1.0       # m a tube is taken on past its end where another's end is walled up
SEAM_LANE_M = 2.4       # m of floor a narrower tube keeps from its centre line to the seam with a wider one (seams)
TIE_MIN_M = 0.05        # m of height between two tunnels' floors in each other's lanes made one (lowered) ...
TIE_M = 2.0             # ... up to this: more is one passing over the other
TIE_DEEP_M = 6.0        # ... or up to this where the lower one is buried under a city (subsea.buried, "deep"): no room for a
                        # tube over its own, and no road goes over it there but at the ground
PASS_M = 3.0            # two that come this far apart while their lanes still overlap: a ramp going over, none of it lowered
TIE_EASE_M = 8.0        # m the lowering is eased over
TIE_GRADE = 0.06        # the most the lower floor's way down adds to its slope
TIE_ROUNDS = 12
MIN_AREA = 1e-5
ONTO_CELLS = 1 << 18    # points x segments looked at in one go (_onto): a block's squares against a long tunnel at once
                        # took 30 GB in each of three workers (Hampton Roads, 2026-12-27)
TILE_N = 16             # squares a side of the tiles curtain leaves out whole where they are too far from the road


def _arc(p):
    return np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(p[:, :2], axis=0).T))]


def _resampled(line, step):
    s = _arc(line)
    if s[-1] < 1e-6:
        return line[:1], s[:1]
    q = np.linspace(0.0, s[-1], max(2, int(math.ceil(s[-1] / step)) + 1))
    return np.stack([dnp.interp(q, s, line[:, k]) for k in range(3)], 1), q


def _left(p):
    t = np.gradient(p[:, :2], axis=0)
    t = t / np.maximum(dnp.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
    return np.c_[-t[:, 1], t[:, 0]]


def _onto(q, line):
    """Per point q (k, 2): (m to the polyline line (n, 3), its height there, whether that is beside it (not past an
    end))."""
    c = max(ONTO_CELLS // max(len(line), 1), 1)
    if len(q) <= c:
        return _onto_some(q, line)
    parts = [_onto_some(q[s:s + c], line) for s in range(0, len(q), c)]
    return tuple(np.concatenate(v) for v in zip(*parts))


def _onto_near(q, line, limit, side):
    """_onto of the points q less than limit m from the line, the same bits; the others' distance is inf. Tile by tile
    (side m), each against the segments near it only: 5 s of a block beside the Hampton Roads tunnels were every square
    against 2 km of tube (2026-12-27)."""
    out = np.full(len(q), np.inf), np.zeros(len(q)), np.zeros(len(q), bool)
    if not len(q):
        return out
    t = np.floor(q / side).astype(np.int64)
    order = np.lexsort((t[:, 0], t[:, 1]))
    t = t[order]
    cuts = np.flatnonzero((np.diff(t, axis=0) != 0).any(1)) + 1
    starts, stops = np.r_[0, cuts], np.r_[cuts, len(q)]
    mid = (t[starts] + 0.5) * side
    a, d = line[:-1, :2], np.diff(line[:, :2], axis=0)
    L2 = np.maximum((d * d).sum(1), 1e-12)
    reach = limit + 0.71 * side + 0.01          # (a point is at most half a tile's diagonal from its middle)
    c = max(ONTO_CELLS // max(len(line), 1), 1)
    for s in range(0, len(mid), c):
        g = mid[s:s + c, None] - a[None]
        f = np.clip((g * d[None]).sum(2) / L2, 0.0, 1.0)
        g = g - f[..., None] * d[None]
        near = (g * g).sum(2) <= reach * reach
        for n in np.flatnonzero(near.any(1)):
            i = order[starts[s + n]:stops[s + n]]
            for o, v in zip(out, _onto_some(q[i], line, np.flatnonzero(near[n]))):
                o[i] = v
    return out


def _onto_some(q, line, segs=None):
    """_onto of a few points: every one against every segment (segs: against these only, ascending)."""
    a, d = line[:-1, :2], np.diff(line[:, :2], axis=0)
    last = len(d) - 1
    if segs is not None:
        a, d = a[segs], d[segs]
    L2 = np.maximum((d * d).sum(1), 1e-12)
    t = ((q[:, None] - a[None]) * d[None]).sum(2) / L2
    f = np.clip(t, 0.0, 1.0)
    g = q[:, None] - a[None] - f[..., None] * d[None]
    dist = dnp.hypot(g[..., 0], g[..., 1])
    j = dist.argmin(1)
    i = np.arange(len(q))
    at = j if segs is None else segs[j]
    past = ((at == 0) & (t[i, j] < 0.0)) | ((at == last) & (t[i, j] > 1.0))
    return dist[i, j], line[at, 2] + f[i, j] * (line[at + 1, 2] - line[at, 2]), ~past


def junctions(lines):
    """[(xyz, [(line index, end 0 | 1 | None where it goes through)])] of the lines [(k, 3)] with an end where another
    has an end or passes. Pure."""
    nodes = []
    ends = [(n, e, ln[0 if e == 0 else -1]) for n, ln in enumerate(lines) if len(ln) >= 2 for e in (0, 1)]
    for n, e, p in ends:
        for nd in nodes:
            if dnp.hypot(*(nd[0][:2] - p[:2])) <= NODE_M and abs(nd[0][2] - p[2]) <= NODE_DZ_M:
                nd[1].append((n, e))
                break
        else:
            nodes.append((p, [(n, e)]))
    for p, at in nodes:
        here = {n for n, _e in at}
        for m, ln in enumerate(lines):
            if m in here or len(ln) < 2 or (ln[:, :2].min(0) > p[:2] + NODE_M).any() or (ln[:, :2].max(0) < p[:2] - NODE_M).any():
                continue
            d, z, _b = _onto(p[None, :2], ln)
            if d[0] <= NODE_M and abs(float(z[0]) - p[2]) <= NODE_DZ_M:
                at.append((m, None))
    return [nd for nd in nodes if len(nd[1]) > 1]


def _way(line, e):
    t = line[1, :2] - line[0, :2] if e == 0 else line[-2, :2] - line[-1, :2]
    return t / max(float(dnp.hypot(*t)), 1e-9)


def _in_lanes(x, y, skip, shoulder):
    """Does a wall of tube x stand in y's carriageway (points of it within the circles skip [(xy, r)] aside)?"""
    p, _s = _resampled(x["line"], STEP_M)
    if len(p) < 2:
        return False
    u, half = _left(p), x["w"] / 2 + shoulder
    for sg in (1.0, -1.0):
        q = p[:, :2] + u * sg * half
        ok = np.ones(len(q), bool)
        for c, r in skip:
            ok &= dnp.hypot(q[:, 0] - c[0], q[:, 1] - c[1]) > r
        if not ok.any():
            continue
        d, z, beside = _onto(q, y["line"])
        ok &= beside & (d < y["w"] / 2 - LANE_IN_M)
        ok &= ((p[:, 2] < z + UNDER_M) & (p[:, 2] > z - OPEN_OVER_M) if y["open"]
               else (p[:, 2] < z + CAR_H) & (p[:, 2] + x["h"] > z))
        if ok.any():
            return True
    return False


def plan(tubes, parts, shoulder, apart=()):
    """[(joined, (start is a junction, end is one))] of each tube: joined the indices into tubes it is opened to. tubes:
    [{"line" (k, 3), "w" (its road's), "h", "of" (the parts it is round, indices into parts), "open" (an open section:
    a road between banks, no tube)}]; parts: [(k, 3)] the parts' own lines; apart: the pairs (i < j) side by side with a
    wall between them (tubewalls). Pure."""
    n = len(tubes)
    joined = [set() for _ in range(n)]
    caps = [[False, False] for _ in range(n)]
    if n < 2:
        return [(j, tuple(c)) for j, c in zip(joined, caps)]
    nodes = junctions(parts)
    big = []                    # (the junctions of three or more ways)
    on = {}                     # part -> [(junction's point, its other part)] where it goes straight on as another
    for p, at in nodes:
        ways = sum(2 if e is None else 1 for _m, e in at)
        if ways >= 3:
            big.append((p, {m for m, _e in at}))
        elif len(at) == 2:
            (a, ea), (b, eb) = at
            if float(dnp.matmul(_way(parts[a], ea), _way(parts[b], eb))) < -STRAIGHT_COS:
                on.setdefault(a, []).append((p, b))
                on.setdefault(b, []).append((p, a))
    lo = [t["line"][:, :2].min(0) - t["w"] / 2 - shoulder for t in tubes]
    hi = [t["line"][:, :2].max(0) + t["w"] / 2 + shoulder for t in tubes]
    for i in range(n):
        for j in range(i + 1, n):
            x, y = tubes[i], tubes[j]
            if (i, j) in apart or (x["open"] and y["open"]) or (lo[i] > hi[j]).any() or (lo[j] > hi[i]).any():
                continue
            if set(x["of"]) & set(y["of"]):
                continue                    # (a pair's shared tube and what one of them has past it)
            r = (x["w"] + y["w"]) / 2 + 2 * shoulder
            skip = [(p, r) for a in x["of"] for p, b in on.get(a, ()) if b in y["of"]]
            meet = any(ps & set(x["of"]) and ps & set(y["of"]) for _p, ps in big)
            if (meet or (not x["open"] and _in_lanes(x, y, skip, shoulder))
                    or (not y["open"] and _in_lanes(y, x, skip, shoulder))):
                joined[i].add(j)
                joined[j].add(i)
    for i, t in enumerate(tubes):
        if t["open"]:
            continue
        for e, at in ((0, 0), (1, -1)):
            p = t["line"][at]
            for c, ps in big:
                if ps & set(t["of"]) and dnp.hypot(*(p[:2] - c[:2])) <= NODE_M and abs(p[2] - c[2]) <= NODE_DZ_M:
                    caps[i][e] = True
    return [(j, tuple(c)) for j, c in zip(joined, caps)]


def near(line, box):
    """(the run of line's points round box (x0, y0, x1, y1), whether its first / last is line's own end) or None: every
    segment with a point within REACH_M of the box. Pure."""
    x0, y0, x1, y1 = box
    a, b = np.minimum(line[:-1, :2], line[1:, :2]), np.maximum(line[:-1, :2], line[1:, :2])
    hit = np.flatnonzero((a[:, 0] <= x1 + REACH_M) & (b[:, 0] >= x0 - REACH_M)
                         & (a[:, 1] <= y1 + REACH_M) & (b[:, 1] >= y0 - REACH_M))
    if not len(hit):
        return None
    i, j = int(hit[0]), int(hit[-1]) + 1
    return line[i:j + 1], (i == 0, j == len(line) - 1)


def approaches(parts, grounds, mouths=None):
    """The first APPROACH_M of the roads that go on from the parts' ends [(k, 3)] outside (mouths: per part whether its
    start and its end are at the ground; None: all), of the ground roads grounds
    [(half width, xy (n, 2))], and of those they lead to: [(half width, xy)] every APPROACH_STEP_M at most, those that
    come beside a part they do not start from alone. Pure."""
    ends = [(ln[at, :2], n, 0.0) for n, ln in enumerate(parts) if len(ln) >= 2 for at in (0, -1)
            if mouths is None or mouths[n][at]]
    tips = [(k, e, xy[0 if e == 0 else -1]) for k, (_h, xy) in enumerate(grounds) for e in (0, 1)]
    if not ends or not tips:
        return []
    at = np.array([t[2] for t in tips])
    out, seen = [], set()
    while ends:
        p, n, gone = ends.pop()
        for i in np.flatnonzero(dnp.hypot(at[:, 0] - p[0], at[:, 1] - p[1]) <= APPROACH_JOIN_M):
            k, e, _q = tips[int(i)]
            if (k, n) in seen:
                continue
            seen.add((k, n))
            half, xy = grounds[k]
            q = xy if e == 0 else xy[::-1]
            line, s = _resampled(np.c_[q, np.zeros(len(q))], APPROACH_STEP_M)
            keep = s <= APPROACH_M - gone
            if keep.sum() < 2:
                continue
            line = line[keep, :2]
            if keep.all():
                ends.append((q[-1], n, gone + float(s[-1])))
            out.append((n, half, line))
    return out


def followed(xy, z, z0):
    """z (k,) of a road (k, 2) going on from the height z0, no steeper than APPROACH_GRADE from point to point. Pure."""
    out = np.array(z, np.float64)
    out[0] = z0
    for i, ds in enumerate(dnp.hypot(*np.diff(xy, axis=0).T), 1):
        out[i] = min(max(out[i], out[i - 1] - APPROACH_GRADE * ds), out[i - 1] + APPROACH_GRADE * ds)
    return out


def _plane(pts, inside):
    """(unit normal out of the side `inside` is on, offset) of the plane through the quad pts (4, 3), or None."""
    n = np.cross(pts[3] - pts[0], pts[2] - pts[1])
    L = math.sqrt(float((n * n).sum()))
    if L < 1e-9:
        return None
    n = n / L
    d = float((n * pts.mean(0)).sum())
    if float((n * inside).sum()) > d:
        n, d = -n, -d
    return [float(v) for v in n] + [d]


def cells(mid, u, z, sec, scale, th, ends=(0.0, 0.0)):
    """The inside of a tube as convex blocks, one a row to the next: [{"z" (its two floors), "side": planes of its walls
    and vault, "ends": of its two ends, "lo", "hi"}] (a plane: (nx, ny, nz, d), out is n . p > d). sec: the section
    (m, 2) from one shoulder's edge round to the other's; ends: m its first / last block is taken on past its end."""
    out = []
    k, m = len(mid), len(sec)
    rows = np.empty((m, k, 3))
    for j, (off, h) in enumerate(sec):
        rows[j, :, :2] = mid + u * (off * scale)[:, None]
        rows[j, :, 2] = z + h
    for i in range(k - 1):
        c = np.r_[(mid[i] + mid[i + 1]) / 2, (z[i] + z[i + 1]) / 2 + th / 2]
        side = [_plane(np.array([rows[j, i], rows[j, i + 1], rows[j + 1, i], rows[j + 1, i + 1]]), c)
                for j in range(1, m - 2)]
        fl = _plane(np.array([rows[1, i], rows[1, i + 1], rows[m - 2, i], rows[m - 2, i + 1]]), c)
        cut = []
        for at, more in ((i, ends[0] if i == 0 else 0.0), (i + 1, ends[1] if i == k - 2 else 0.0)):
            nx, ny = -float(u[at, 1]), float(u[at, 0])
            L = max(math.sqrt(nx * nx + ny * ny), 1e-9)
            nx, ny = nx / L, ny / L
            d = nx * float(mid[at, 0]) + ny * float(mid[at, 1])
            if nx * c[0] + ny * c[1] > d:
                nx, ny, d = -nx, -ny, -d
            cut.append([nx, ny, 0.0, d + more])
        if fl is None or any(q is None for q in side):
            continue
        pts = rows[:, i:i + 2].reshape(-1, 3)
        grow = max(ends) + 0.1
        out.append({"mid": (mid[i], mid[i + 1]), "z": (float(z[i]), float(z[i + 1])), "side": side, "floor": fl, "ends": cut,
                    "lo": pts.min(0) - grow, "hi": pts.max(0) + grow})
    return out


def fill(line, half, mid, hw, lanes, lower=()):
    """The floor of an open road (its line (k, 3), half width) beside a tube (its rows mid (m, 2), hw m to its walls)
    where the tube is cut away for it: [polygon ((x, y, z, u, v), ...)], none over the tube's own slab (lanes: its
    cells()) nor over the lanes of a road under it (lower: the other roads' cells()): there it is a bed under them, as
    those floors can end short of their whole width (bed). Pure."""
    if len(line) < 2 or len(mid) < 2:
        return []
    d, _z, beside = _onto(line[:, :2], np.c_[mid, np.zeros(len(mid))])
    on = beside & (d < hw + half + FILL_REACH_M)
    on = on[:-1] | on[1:]
    u = _left(line)
    a, b = line[:, :2] + u * (half + OPEN_SIDE_M), line[:, :2] - u * (half + OPEN_SIDE_M)
    s, z = _arc(line), line[:, 2] - FILL_UNDER_M
    out = []
    for i in np.flatnonzero(on):
        quad = [(*b[i], z[i], 0.0, s[i]), (*b[i + 1], z[i + 1], 0.0, s[i + 1]),
                (*a[i + 1], z[i + 1], 2 * half, s[i + 1]), (*a[i], z[i], 2 * half, s[i])]
        polys, deep = [[tuple(float(v) for v in p) for p in quad]], None
        lo, hi = np.minimum(a[i:i + 2].min(0), b[i:i + 2].min(0)), np.maximum(a[i:i + 2].max(0), b[i:i + 2].max(0))
        for c in lanes:
            if (c["lo"][:2] <= hi).all() and (c["hi"][:2] >= lo).all():
                polys = _less(polys, [(q, q[3]) for q in (c["side"][0], c["side"][-1], *c["ends"])])
                if abs(min(c["z"]) - min(z[i], z[i + 1])) <= UNDER_M + 0.5:
                    deep = min(*c["z"], z[i], z[i + 1], *(() if deep is None else (deep,)))
        for c in lower:
            if (c["lo"][:2] <= hi).all() and (c["hi"][:2] >= lo).all() and c["lo"][2] < min(z[i], z[i + 1]):
                polys = _less(polys, [(q, q[3]) for q in (c["side"][0], c["side"][-1], *c["ends"])])
                if abs(min(c["z"]) - min(z[i], z[i + 1])) <= UNDER_M + 0.5:
                    deep = min(*c["z"], z[i], z[i + 1], *(() if deep is None else (deep,)))
        if deep is not None:
            out.append([(float(p[0]), float(p[1]), deep - BED_UNDER_M, float(p[3]), float(p[4])) for p in quad])
        out += [p for p in polys if _area(p) >= MIN_AREA]
    return out


def bed(rows, half, floors):
    """[polygon ((x, y, z, u, v), ...)] a floor over the whole width of a tube (its rows (k, 3), half (k,) m to its walls)
    for as far as another floor lies beside or in it (floors: [(line (m, 3), half width)]), under the lowest of them all:
    in nobody's way and out of sight under the floors, but where the pulled-in edges of three floors, or of a floor and
    an open road's, do not meet (seams, fill) there is this and not the hole in the terrain (8 m2 in the lanes at the
    Porte Maillot, 48.878164, 2.280169). Pure."""
    if len(rows) < 2:
        return []
    p, s = _resampled(rows, BED_STEP_M)
    w = dnp.interp(s, _arc(rows), half)
    low, on = p[:, 2].copy(), np.zeros(len(p), bool)
    for line, o in floors:
        if len(line) < 2:
            continue
        d, z, _b = _onto(p[:, :2], line)
        k = (d < w + o + BED_STEP_M) & (np.abs(z - p[:, 2]) <= UNDER_M + 0.5)
        on |= k
        low[k] = np.minimum(low[k], z[k])
    low = np.minimum(low, np.minimum(np.r_[low[1:], low[-1]], np.r_[low[0], low[:-1]])) - BED_UNDER_M
    u = _left(p)
    a, b = p[:, :2] + u * w[:, None], p[:, :2] - u * w[:, None]
    return [[(float(b[i, 0]), float(b[i, 1]), float(low[i]), 0.0, float(s[i])),
             (float(b[j, 0]), float(b[j, 1]), float(low[j]), 0.0, float(s[j])),
             (float(a[j, 0]), float(a[j, 1]), float(low[j]), float(2 * w[j]), float(s[j])),
             (float(a[i, 0]), float(a[i, 1]), float(low[i]), float(2 * w[i]), float(s[i]))]
            for i, j in zip(range(len(p) - 1), range(1, len(p))) if on[i] or on[j]]


def seams(left, right, z, joins, cut, dz_min, gap):
    """cut ((k, 2): m a tunnel floor's left and right edges are pulled in beside another floor at another height, both
    to halfway between their centre lines: roadmesh.trim_overlaps) with the edges beside the floors it joins at the
    middle of the overlap instead: halfway between the lines, a 14 m carriageway's edge beside an 8 m ramp's lay in its
    outer lane, a 0.8 m step there. The narrower keeps SEAM_LANE_M of its floor; left, right (k, 2), z (k,): the floor's rows. Pure."""
    mid = (left + right) / 2
    hw = dnp.hypot(*(left - right).T) / 2
    u = (left - right) / np.maximum(2 * hw, 1e-9)[:, None]
    want = np.full(cut.shape, np.inf)
    for q in joins:
        if q["open"] or not q.get("solo"):
            continue
        ln = np.asarray(q["n"], np.float64)
        d, zq, beside = _onto(mid, ln)
        o = q["w"] / 2
        ahead, _z, _b = _onto(mid + u * 0.1, ln)
        side = np.where(ahead < d, 0, 1)
        on = beside & (np.abs(zq - z) > dz_min) & (d < hw + o)
        at = np.where(hw >= o, np.maximum(np.minimum((hw - o + d) / 2, d - SEAM_LANE_M), d / 2),
                      d - np.maximum(np.minimum((o - hw + d) / 2, d - SEAM_LANE_M), d / 2))
        k = np.flatnonzero(on)
        c = np.maximum(hw - at + gap, 0.0)
        have = np.where(np.isfinite(want[k, side[k]]), want[k, side[k]], 0.0)
        want[k, side[k]] = np.maximum(have, c[k])
    return np.where(np.isfinite(want), want, cut)


def _cone(s, need, grade):
    """The least height over need (k,) at s that falls off no steeper than grade. Pure."""
    out = np.array(need, np.float64)
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] - grade * (s[i] - s[i - 1]))
    for i in range(len(out) - 2, -1, -1):
        out[i] = max(out[i], out[i + 1] - grade * (s[i + 1] - s[i]))
    return out


def _widened(s, v):
    """At s the most of v (k,) within TIE_EASE_M. Pure."""
    return np.array([v[np.abs(s - x) <= TIE_EASE_M + 1e-9].max() for x in s])


def _eased(s, v):
    """v (k,) at s averaged over TIE_EASE_M each way (a triangle), its ends kept. Pure."""
    if len(s) < 2 or not v.any() or s[-1] < 1e-6:
        return v
    n = max(int(np.ceil(s[-1])), 2)
    g = np.linspace(0.0, s[-1], n + 1)
    step = s[-1] / n
    k = int(TIE_EASE_M / step)
    off = np.arange(-k, k + 1)
    w = 1.0 - np.abs(off) * step / TIE_EASE_M
    at = np.arange(n + 1)[:, None] + off[None]
    f = dnp.interp(g, s, v)
    got = np.where(at < 0, 2 * f[0] - f[np.clip(-at, 0, n)], np.where(at > n, 2 * f[-1] - f[np.clip(2 * n - at, 0, n)],
                                                                      f[np.clip(at, 0, n)]))
    return dnp.interp(s, g, np.maximum((got * w).sum(1) / w.sum(), 0.0))


def _merging(on, dz, most=PASS_M):
    """on (k,) without its runs where one part comes to pass over the other (more than most). Pure."""
    out, i = on.copy(), 0
    while i < len(on):
        j = i
        while j < len(on) and on[j]:
            j += 1
        if j > i and np.abs(dz[i:j]).max() > most:
            out[i:j] = False
        i = j + 1
    return out


def lowered(parts):
    """[(k,) m each part's floor goes down] so tunnels whose lanes run into each other lie at one height there: each
    part's floor is the hull of the ground along its own line, and two that merge between their ends met with a step of
    a metre across the lanes (under the Porte Maillot). The higher one comes down (never up: the cover stays), at
    TIE_GRADE at most besides its own slope, eased over TIE_EASE_M. parts: [{"xy" (k, 2), "z" (k,), "shut" (k,) bool: a tube there, "w": its
    width, "level", "ends": (node, node), "free": (its start may move, its end), "deep": TIE_DEEP_M for TIE_M over it}]; the
    ends at one node move as one.
    Not where another part passes under it with no room for it. Pure."""
    n = len(parts)
    arcs = [_arc(np.asarray(p["xy"], np.float64)[:, :2]) for p in parts]
    low = [np.zeros(len(p["z"])) for p in parts]
    near = []
    for i, a in enumerate(parts):
        xa = np.asarray(a["xy"], np.float64)[:, :2]
        for j, b in enumerate(parts):
            xb = np.asarray(b["xy"], np.float64)[:, :2]
            reach = (a["w"] + b["w"]) / 2
            if i == j or len(xa) < 2 or len(xb) < 2 or not np.isfinite(b["z"]).all() or \
                    not np.isfinite(a["z"]).all() or (xa.min(0) - reach > xb.max(0)).any() or \
                    (xa.max(0) + reach < xb.min(0)).any():
                continue
            d, z, beside = _onto(xa, np.c_[xb, b["z"]])
            shut = _onto(xa, np.c_[xb, np.asarray(b["shut"], np.float64)])[1] > 0.5
            on = beside & (d < reach - 2 * LANE_IN_M)
            if on.any():
                near.append((i, j, xa, xb, on, shut | np.asarray(a["shut"], bool), np.asarray(a["z"]) - z))
    most = [TIE_DEEP_M if parts[q[1]].get("deep") and not parts[q[0]].get("deep") else TIE_M for q in near]
    ties = [_merging(on, dz, max(PASS_M, m)) & sh & (dz > TIE_MIN_M) & (dz <= m) & (parts[i]["level"] == parts[j]["level"])
            for (i, j, _xa, _xb, on, sh, dz), m in zip(near, most)]
    if not any(m.any() for m in ties):
        return low
    room = [np.full(len(z), np.inf) for z in low]
    for (i, j, _xa, _xb, on, _sh, dz), m in zip(near, most):
        under = on & (dz > m)
        room[i][under] = np.minimum(room[i][under], np.maximum(dz[under] - OPEN_H - 1.5, 0.0))
    for i, p in enumerate(parts):
        for e in (0, 1):
            if not p["free"][e] and len(room[i]):
                room[i][-e] = 0.0
    room = [-_widened(a, -v) if len(v) else v for a, v in zip(arcs, room)]
    nodes = {}
    for i, p in enumerate(parts):
        for e in (0, 1):
            if len(low[i]):
                nodes.setdefault(p["ends"][e], []).append((i, -e))

    def spread(vals, sign):
        for _ in range(TIE_ROUNDS):
            vals = [sign * _cone(arcs[i], sign * v, TIE_GRADE) if len(v) else v for i, v in enumerate(vals)]
            moved = False
            for at in nodes.values():
                best = sign * max(sign * vals[i][e] for i, e in at)
                for i, e in at:
                    moved |= abs(vals[i][e] - best) > 1e-9 if np.isfinite(best) else False
                    vals[i][e] = best
            if not moved:
                break
        return vals

    room = spread(room, -1.0)
    for _ in range(3):
        need = [v.copy() for v in low]
        for (i, j, xa, xb, _on, _sh, dz), m in zip(near, ties):
            if m.any():
                need[i][m] = np.maximum(need[i][m], dz[m] + _onto(xa[m], np.c_[xb, low[j]])[1])
        need = spread([_widened(a, v) if len(v) else v for a, v in zip(arcs, need)], 1.0)
        new = [_eased(a, np.minimum(v, b)) for a, v, b in zip(arcs, need, room)]
        done = all(np.allclose(a, b, atol=0.01) for a, b in zip(new, low))
        low = new
        if done:
            break
    return low


def curtain(u, line, half, tube, reach, x0, y0, square):
    """(iy, ix) of the squares of a terrain block (heights u [iy, ix] at x0 + ix * square, y0 + iy * square) whose ground
    stands in the clear space of an open road (line (k, 3), its half width) beside or in a tube (its line (m, 3), reach m
    to its walls) at the road's own height: not one passing over or under it. Pure."""
    n = u.shape[0]
    lo, hi = line[:, :2].min(0) - half - square, line[:, :2].max(0) + half + square
    i0, i1 = np.maximum(np.floor((lo - (x0, y0)) / square), 0).astype(int), \
        np.minimum(np.ceil((hi - (x0, y0)) / square), n - 2).astype(int)
    none = np.zeros(0, np.int64), np.zeros(0, np.int64)
    if (i1 < i0).any():
        return none
    room = half + OPEN_SIDE_M + reach + FILL_REACH_M        # (every road is asked against every tube: most are far apart)
    if (tube[:, :2].min(0) > line[:, :2].max(0) + room).any() or (tube[:, :2].max(0) < line[:, :2].min(0) - room).any():
        return none
    ix, iy = (v.ravel() for v in np.meshgrid(np.arange(i0[0], i1[0] + 1), np.arange(i0[1], i1[1] + 1)))
    # (whole tiles first: a square is at most half a tile's diagonal nearer to the road than its tile's middle)
    ty, tx = (v.ravel() for v in np.meshgrid(np.arange(i0[1] // TILE_N, i1[1] // TILE_N + 1),
                                             np.arange(i0[0] // TILE_N, i1[0] // TILE_N + 1), indexing="ij"))
    side = TILE_N * square
    far = _onto(np.c_[x0 + (tx + 0.5) * side, y0 + (ty + 0.5) * side], line)[0] > half + OPEN_SIDE_M + 0.71 * side
    near = np.zeros((i1[1] // TILE_N + 1, i1[0] // TILE_N + 1), bool)
    near[ty[~far], tx[~far]] = True
    k = near[iy // TILE_N, ix // TILE_N]
    iy, ix = iy[k], ix[k]
    if not len(iy):
        return none
    q = np.c_[x0 + (ix + 0.5) * square, y0 + (iy + 0.5) * square]
    d, z, beside = _onto_near(q, line, half + OPEN_SIDE_M, side)
    k = np.flatnonzero(beside & (d < half + OPEN_SIDE_M - 0.71 * square))
    if not len(k):
        return none
    dt, zt, bt = _onto_near(q[k], tube, reach + FILL_REACH_M, side)
    k = k[bt & (dt < reach + FILL_REACH_M - 1.5 * square) & (z[k] - zt < OPEN_OVER_M) & (zt - z[k] < OPEN_OVER_M)]
    c = np.stack([u[iy[k] + a, ix[k] + b] for a in (0, 1) for b in (0, 1)])
    k = k[(c.max(0) > z[k] + CURTAIN_M) & (c.min(0) < z[k] + OPEN_H)]
    return iy[k], ix[k]


def _split(poly, q, d):
    """(what of the convex polygon poly ([(x, y, z, u, v)]) is out of the plane q at offset d, what is in it)."""
    s = [q[0] * p[0] + q[1] * p[1] + q[2] * p[2] - d for p in poly]
    if min(s) >= -1e-9:
        return poly, None
    if max(s) <= 1e-9:
        return None, poly
    out, inn = [], []
    for k in range(len(poly)):
        a, b, sa, sb = poly[k], poly[(k + 1) % len(poly)], s[k], s[(k + 1) % len(poly)]
        if sa >= 0.0:
            out.append(a)
        if sa <= 0.0:
            inn.append(a)
        if (sa > 0.0 and sb < 0.0) or (sa < 0.0 and sb > 0.0):
            f = sa / (sa - sb)
            c = tuple(x + f * (y - x) for x, y in zip(a, b))
            out.append(c)
            inn.append(c)
    return (out if len(out) >= 3 else None), (inn if len(inn) >= 3 else None)


def _less(polys, planes):
    """The convex polygons polys without what is inside every plane [(q, d)]."""
    out = []
    for poly in polys:
        if any(min(q[0] * p[0] + q[1] * p[1] + q[2] * p[2] for p in poly) >= d - 1e-9 for q, d in planes):
            out.append(poly)
            continue
        for q, d in planes:
            rest, poly = _split(poly, q, d)
            if rest is not None:
                out.append(rest)
            if poly is None:
                break
    return out


def _area(poly):
    n = [0.0, 0.0, 0.0]
    a = poly[0]
    for b, c in zip(poly[1:-1], poly[2:]):
        e, f = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
        n[0] += e[1] * f[2] - e[2] * f[1]
        n[1] += e[2] * f[0] - e[0] * f[2]
        n[2] += e[0] * f[1] - e[1] * f[0]
    return 0.5 * math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])


def _floor_near(own, x, y):
    """A tube's floor (own: (mid, z)) at its row nearest (x, y)."""
    d = dnp.sq(own[0][:, 0] - x) + dnp.sq(own[0][:, 1] - y)
    return float(own[1][int(d.argmin())])


def _planes(cell, other, kind, own):
    """The planes [(q, d)] of what a tube's faces of a kind ("wall", "floor", "cap"; "lane") lose to a block of a tube or open
    section it joins, or None (nothing)."""
    x, y = (float(v) for v in (cell["mid"][0] + cell["mid"][1]) / 2)
    dz = _floor_near(own, x, y) - (cell["z"][0] + cell["z"][1]) / 2
    if dz > UNDER_M or (other["open"] and dz < -OPEN_OVER_M):
        return None                         # (the other passes under this one; an open one over it)
    ends = [(q, q[3]) for q in cell["ends"]]
    fl = cell["floor"]
    if kind == "lane":                      # (the shoulder over the other's own slab)
        return [(q, q[3]) for q in cell["side"]] + ends + [(fl, fl[3] + 0.3)]
    if kind != "floor":
        return [(q, q[3] - EPS_M) for q in cell["side"]] + ends + [(fl, fl[3] + FLOOR_EPS_M)]
    if dz > SHOULDER_DZ_M:
        return None
    if other["open"]:                       # (its road is the ground's: the shoulder may be all there is beside it)
        return [(q, q[3] - EPS_M) for q in cell["side"]] + ends + [(fl, fl[3] - 0.05)]
    return [(q, q[3] - EPS_M) for q in cell["side"]] + ends + [(fl, fl[3] - 0.02)]


def opened(P, T, UV, kinds, own, others):
    """(P, T, UV, which of T's rows each triangle is from) without what lies inside the others. P (n, 3), T (t, 3), UV
    (n, 2); kinds (t,): "wall", "floor" (the shoulders) or "cap"; own: the tube's (mid (k, 2), floor z (k,)); others:
    [{"open", "cells" (cells()), "cap" (the same taken on past its ends), "lane" (cells of its slab)}]. Pure."""
    T = np.asarray(T, np.int64)
    V = P[T]
    lo, hi = V.min(1), V.max(1)
    cut = {}                                # (triangle -> its polygons left)
    for o in others:
        for kind, key in (("wall", "cells"), ("floor", "cells"), ("floor", "lane"), ("cap", "cap")):
            rows = np.flatnonzero(kinds == kind)
            if not len(rows) or not o.get(key):
                continue
            for cell in o[key]:
                hit = rows[((lo[rows] <= cell["hi"]) & (hi[rows] >= cell["lo"])).all(1)]
                if not len(hit):
                    continue
                planes = _planes(cell, o, "lane" if key == "lane" else kind, own)
                if planes is None:
                    continue
                Q = np.array([q[:3] for q, _d in planes])
                D = np.array([d for _q, d in planes])
                s = (V[hit][:, :, None, :] * Q[None, None]).sum(3) - D
                for t in hit[~(s.min(1) >= -1e-9).any(1)]:
                    t = int(t)
                    polys = cut.get(t)
                    if polys is None:
                        polys = [[tuple(float(v) for v in P[i]) + tuple(float(v) for v in UV[i]) for i in T[t]]]
                    cut[t] = _less(polys, planes)
    if not cut:
        return P, T, UV, np.arange(len(T))
    keep = np.ones(len(T), bool)
    keep[list(cut)] = False
    newP, newUV, newT, src = [], [], [], []
    nv = len(P)
    for t in sorted(cut):
        for poly in cut[t]:
            if _area(poly) < MIN_AREA:
                continue
            newP += [p[:3] for p in poly]
            newUV += [p[3:] for p in poly]
            newT += [(nv, nv + i, nv + i + 1) for i in range(1, len(poly) - 1)]
            src += [t] * (len(poly) - 2)
            nv += len(poly)
    T2 = np.concatenate([T[keep], np.asarray(newT, np.int64).reshape(-1, 3)])
    src = np.concatenate([np.flatnonzero(keep), np.asarray(src, np.int64)])
    P2 = np.concatenate([P, np.asarray(newP, np.float64).reshape(-1, 3)])
    UV2 = np.concatenate([UV, np.asarray(newUV, np.float64).reshape(-1, 2)])
    used, inv = np.unique(T2, return_inverse=True)
    return P2[used], inv.reshape(-1, 3), UV2[used], src
