"""Piers and docks over the water (the BeamMP test of 2026-12-21, Willoughby Bay 36.9665,-76.2966: "boats lined up in a
row where docks should be"; Smith Mountain Lake's marinas the same).

OpenStreetMap maps a marina's docks as man_made=pier lines and outlines (Overture infrastructure class pier; Willoughby's
two cells have 12 lines and 11 outlines, Bridgewater's 136 and 2). areaprops.marina_rows moors its boats along them, but
only genground painted the pier itself, on the ground: over water that is the carved floor, metres under the surface.

A pier gets a deck where its line or outline is over the water of seacarve (the level the water is drawn at):
- its top over the water: FLOAT_M for a floating one, LAKE_M on a lake, SEA_M on the sea (the tide's room), TALL_M for a
  long lone sea pier (a fishing or pleasure pier: TALL_LEN_M and more, no other pier within LONE_M), BIG_M for a large outline
  (BIG_AREA_M2: a ship's quay, concrete);
- where it meets the shore the deck runs from the shore's ground at GRADE, at most RAMP_MAX_M (above that the bank is a
  wall: steps, a ladder), so a car can drive on. The ramp depends on the distance to the shore ends alone, not on the
  pier it is measured on, so piers that meet are level with one another;
- a line's deck is WIDTH_M wide (its OSM width when mapped), an outline's its own shape; on piles unless it floats;
- none where a road or a walkway's bridge already runs (their own decks), nor on dry land (the ground's paint).

Drawn with the road tile's mesh (blockworker._with_docks) and solid through the stations' lean collider
(blockworker._station_collision). A tile takes the triangles whose centre lies in it; every height is a function of the
map data, the drawn ground and the water, so the pieces of a pier meet. BNE_DOCKS=off: none.
"""
import json
import math
import os

import numpy as np

import dnp
import mapgeom

ON = (os.environ.get("BNE_DOCKS") or "on").strip().lower() not in ("off", "0", "no", "false")
FLOAT_M, LAKE_M, SEA_M, BIG_M, TALL_M = 0.45, 0.7, 1.2, 2.5, 5.0      # m, the deck's top over the water
WIDTH_M, TALL_WIDTH_M = 2.0, 6.0
WIDTH_RANGE_M = (1.0, 30.0)
TALL_LEN_M = 150.0
TALL_ACROSS_M = 25.0    # (a long pier's outline is no wider than this on average)
LONE_M = 100.0          # (a marina's piers stand in rows)
BIG_AREA_M2 = 2500.0
GRADE = 0.15
RAMP_MAX_M = 5.5
REACH_M = 48.0          # m round a tile whose piers are looked at (past RAMP_MAX_M / GRADE and a line's piece, PIECE_N)
STEP_M = 2.0            # m between the points of a line where the water is read
PIECE_N = 4             # points of a line (STEP_M apart at most) in one piece of its deck: a straight level run was one
                        # piece however long, cut at what a tile sees near it (a ramp, a road), so two tiles cut it
                        # at different places and both or neither drew what lay between
RING_STEP_M = 6.0
DECK_D = 0.35           # m, the deck's depth
SEA_LEVEL_M = 0.5       # m: water no higher than this is the sea's
WET_SHARE = 0.4         # of an outline's points over water: less is filled land
PILE_EVERY_M, PILE_HALF_M, PILE_DOWN_M = 6.0, 0.13, 2.5
LIFT_M = 0.006          # m a pier's deck lies over the next one's where they cross (no flicker), by its id
WOOD, CONCRETE = "bne_bld_siding", "bne_bridge_concrete"
SURFACE_CONCRETE = ("concrete", "asphalt", "paved", "paving_stones", "concrete:plates")


class Pier:
    __slots__ = ("fid", "xy", "ring", "width", "floating", "concrete", "area", "long")

    def __init__(self, fid, xy, ring, width, floating, concrete):
        self.fid, self.xy, self.ring = fid, xy, ring
        self.width, self.floating, self.concrete = width, floating, concrete
        x, y = xy[:, 0], xy[:, 1]
        self.area = 0.5 * abs(float(dnp.dot(x, np.roll(y, -1)) - dnp.dot(np.roll(x, -1), y))) if ring else 0.0
        run = float(_len(np.diff(xy, axis=0)).sum()) / (2.0 if ring else 1.0)       # (an outline's: half its way round)
        self.long = run >= TALL_LEN_M and self.area <= run * TALL_ACROSS_M


def _len(d):
    return dnp.hypot(d[:, 0], d[:, 1])


def _tags(feats, i):
    raw = feats.attrs.get("tags")
    try:
        t = json.loads(str(raw[i])) if raw is not None and str(raw[i]) else {}
    except ValueError:
        t = {}
    return t if isinstance(t, dict) else {}


def width_of(tags, default=WIDTH_M):
    """A pier line's width: its OSM width= in metres, else default."""
    try:
        w = float(str(tags.get("width", "")).lower().replace("m", "").strip())
    except ValueError:
        return default
    return w if WIDTH_RANGE_M[0] <= w <= WIDTH_RANGE_M[1] else default


def piers_of(feats, frame):
    """[(Pier, box)] of a cell's piers in frame (memoized on the Features)."""
    memo = feats.__dict__.setdefault("_dock_piers", {})
    key = (frame.lat0, frame.lon0, frame.h0)
    got = memo.get(key)
    if got is not None:
        return got
    got = []
    cls = feats.attrs.get("class")
    for i in (np.flatnonzero(np.asarray(cls).astype(str) == "pier").tolist() if cls is not None else ()):
        t = _tags(feats, i)
        kind = int(feats.kind[i])
        if kind not in (mapgeom.LINE, mapgeom.POLYGON):
            continue
        s_ = str(feats.attrs["surface"][i]) if "surface" in feats.attrs else ""
        surface = (s_ or str(t.get("surface") or "")).strip().lower()
        for k, part in enumerate(feats.parts(i)):
            for r, ring in enumerate(part):
                ring = np.asarray(ring, np.float64)
                if len(ring) < 2 or (kind == mapgeom.POLYGON and r):     # (an outline's holes: left covered)
                    continue
                e, n = mapgeom.enu_xy(feats, frame, ring)
                xy = np.column_stack([np.asarray(e, np.float64), np.asarray(n, np.float64)])
                keep = np.r_[True, _len(np.diff(xy, axis=0)) > 0.05]
                xy = xy[keep]
                if kind == mapgeom.POLYGON and len(xy) > 1 and float(_len(xy[:1] - xy[-1:])[0]) <= 0.05:
                    xy = xy[:-1]
                if len(xy) < (3 if kind == mapgeom.POLYGON else 2):
                    continue
                p = Pier(f"{feats.ids[i]}#{k}.{r}", xy, kind == mapgeom.POLYGON, width_of(t),
                         str(t.get("floating", "")).lower() == "yes", surface in SURFACE_CONCRETE)
                got.append((p, np.r_[xy.min(0), xy.max(0)]))
    if len(memo) >= 2:
        memo.pop(next(iter(memo)), None)
    memo[key] = got
    return got


def _keys(frame, box):
    import mapcells
    x0, y0, x1, y1 = (float(v) for v in box)
    la, lo, _ = frame.enu_to_geodetic(np.array([x0, x0, x1, x1]), np.array([y0, y1, y0, y1]), np.zeros(4))
    try:
        return mapcells.cells_for_points(la, lo, max_cells=64)
    except (ValueError, OverflowError):
        return []


def near(frame, md, box):
    """The piers whose box meets box (x0, y0, x1, y1), in id order."""
    out = {}
    for key in _keys(frame, box):
        feats = md.cell(key, layers=("infrastructure",), kind="demand").layers.get("infrastructure")
        if feats is None or len(feats) == 0:
            continue
        for p, b in piers_of(feats, frame):
            if b[2] >= box[0] and b[0] <= box[2] and b[3] >= box[1] and b[1] <= box[3]:
                out.setdefault(p.fid, p)
    return [out[k] for k in sorted(out)]


def _seg_dist(pts, a, b):
    """Distance (k, m) of points to segments."""
    d = b - a
    L2 = np.maximum((d * d).sum(1), 1e-12)
    t = np.clip(((pts[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0.0, 1.0)
    off = pts[:, None, :] - (a[None] + t[..., None] * d[None])
    return dnp.hypot(off[..., 0], off[..., 1])


def _segs(p):
    return (p.xy, np.roll(p.xy, -1, axis=0)) if p.ring else (p.xy[:-1], p.xy[1:])


def _lone(frame, md, p):
    """No other pier within LONE_M of p (read from the cells round p itself: the same answer in every tile)."""
    b = np.r_[p.xy.min(0) - LONE_M, p.xy.max(0) + LONE_M]
    a0, b0 = _segs(p)
    for q in near(frame, md, b):
        if q.fid != p.fid and (_seg_dist(q.xy, a0, b0).min() < LONE_M or _seg_dist(p.xy, *_segs(q)).min() < LONE_M):
            return False
    return True


def _resample(xy, step, ring=False):
    """xy with points no more than step apart, its own kept."""
    src = np.vstack([xy, xy[:1]]) if ring else xy
    out = []
    for a, b in zip(src[:-1], src[1:]):
        n = max(1, int(math.ceil(float(dnp.hypot(b[0] - a[0], b[1] - a[1])) / step)))
        out.append(a + (b - a) * (np.arange(n) / n)[:, None])
    if not ring:
        out.append(src[-1:])
    return np.vstack(out)


def _fill(lv, wet):
    """lv with each dry point the level of the nearest wet one along the line."""
    k = np.flatnonzero(wet)
    i = np.arange(len(lv))
    j = np.clip(np.searchsorted(k, i), 0, len(k) - 1)
    prev = np.maximum(j - 1, 0)
    return lv[np.where(np.abs(k[prev] - i) <= np.abs(k[j] - i), k[prev], k[j])]


def layout(frame, md, water, elev, box):
    """[(Pier, pts (k, 2), z (k,), level (k,), keep (k,))] of the piers near box over the water: the deck's top z and the
    water's level z (frame), keep: where the deck is drawn. water(lat, lon) -> (depth, level) as SeaCarver.water;
    elev(lat, lon) the drawn ground."""
    want = (box[0] - REACH_M, box[1] - REACH_M, box[2] + REACH_M, box[3] + REACH_M)
    piers = _off_streets(frame, md, near(frame, md, want))
    if not piers:
        return []
    # (an outline is one shape across the tiles it lies in: its corners' heights are found the same in each of them, from
    # the shore round all of it)
    looks = [want]
    for p in piers:
        b = np.r_[p.xy.min(0), p.xy.max(0)]
        if p.ring and b[2] >= box[0] and b[0] <= box[2] and b[3] >= box[1] and b[1] <= box[3]:
            looks.append((b[0] - REACH_M, b[1] - REACH_M, b[2] + REACH_M, b[3] + REACH_M))
    if len(looks) > 1:
        have = {p.fid: p for p in piers}
        more = {q.fid: q for b in looks[1:] for q in near(frame, md, b) if q.fid not in have}
        have.update((q.fid, q) for q in _off_streets(frame, md, [more[k] for k in sorted(more)]))
        piers = [have[k] for k in sorted(have)]
    pts = [_resample(p.xy, RING_STEP_M if p.ring else STEP_M, p.ring) for p in piers]
    allp = np.concatenate(pts)
    la, lo, _ = frame.enu_to_geodetic(allp[:, 0], allp[:, 1], np.zeros(len(allp)))
    depth, level = water(la, lo)
    wet = (np.asarray(depth, np.float64) > 0) & np.isfinite(level)
    if not wet.any():
        return []
    sea = np.asarray(level, np.float64) <= SEA_LEVEL_M
    lz = np.asarray(frame.geodetic_to_enu(la, lo, np.where(wet, level, 0.0))[2], np.float64)
    # (the ground only at the dry points near the tile and its outlines: farther out it would have the grader plan more
    # cells, and no shore there reaches the tile's decks)
    gz = np.full(len(allp), np.inf)
    dry = np.flatnonzero(~wet & np.any([(allp >= b[:2]).all(1) & (allp <= b[2:]).all(1) for b in looks], axis=0))
    if len(dry):
        gz[dry] = frame.geodetic_to_enu(la[dry], lo[dry], np.asarray(elev(la[dry], lo[dry]), np.float64))[2]
    rows, k = [], 0
    root_p, root_d = [], []
    for p, q in zip(piers, pts):
        sl = slice(k, k + len(q))
        k += len(q)
        w = wet[sl]
        if not w.any() or (p.ring and w.mean() < WET_SHARE):
            continue
        lv, g = _fill(lz[sl], w), gz[sl]
        if p.floating:
            over = FLOAT_M
        elif (sea[sl] & w).any() and p.long and _lone(frame, md, p):
            over = TALL_M
        elif p.ring and p.area >= BIG_AREA_M2:
            over = BIG_M
        elif not (sea[sl] & w).any():
            over = LAKE_M
        else:
            over = SEA_M
        base = lv + over
        shore = ~w & (np.r_[w[1:], w[:1] if p.ring else False] | np.r_[w[-1:] if p.ring else False, w[:-1]])
        d = g[shore] - base[shore]
        ok = np.abs(d) <= RAMP_MAX_M
        root_p.append(q[shore][ok])
        root_d.append(d[ok])
        rows.append((p, q, base, lv, g, w, shore, over))
    if not rows:
        return []
    rp, rd = np.concatenate(root_p), np.concatenate(root_d)
    out = []
    for p, q, base, lv, g, w, shore, over in rows:
        z = base.copy()
        if len(rp):
            dist = dnp.hypot(q[:, None, 0] - rp[None, :, 0], q[:, None, 1] - rp[None, :, 1])
            left = np.maximum(np.abs(rd)[None] - GRADE * dist, 0.0) * np.sign(rd)[None]
            z += np.maximum(left.max(1), 0.0) + np.minimum(left.min(1), 0.0)
        z = np.maximum(z, lv + 0.2)
        z = np.where(w, z, np.where(np.abs(g - base) <= RAMP_MAX_M, g + 0.03, z))
        z += LIFT_M * (sum(p.fid.encode()) % 5)
        out.append((p, q, z, lv, np.ones(len(q), bool) if p.ring else w | shore, over))
    return _off_roads(frame, md, want, out)


def _ways(frame, md, span):
    """(the carriageways, the walkways' bridges' lines) in the box span."""
    import footbridges
    import railways
    cells = [md.cell(k, layers=("roads",), kind="demand").layers.get("roads") for k in _keys(frame, span)]
    ways = footbridges.carriageways(frame, cells, span)
    walks = [xy for _f, xy, _w, _s in footbridges.parts(frame, cells, span)] if railways.FOOTBRIDGES_ON else []
    return ways, walks


def _off_streets(frame, md, piers):
    """piers without the outlines a road or a walkway's bridge runs over (a naval pier's streets: the ground's), judged
    over the whole outline: by the roads near the tile, the tiles by the street left theirs out and the next ones drew
    the rest of it."""
    rings = [p.xy for p in piers if p.ring]
    if not rings:
        return piers
    # (read once for all of them: a road past an outline's own box touches nothing of it)
    ways, walks = _ways(frame, md, np.r_[np.min([r.min(0) for r in rings], axis=0), np.max([r.max(0) for r in rings], axis=0)])
    out = []
    for p in piers:
        if p.ring:
            q = _resample(p.xy, RING_STEP_M, True)
            if (ways is not None and ((_seg_dist(q, ways[0], ways[1]) < ways[2][None]).any()
                                      or _inside(p.xy, (ways[0] + ways[1]) / 2).any())) \
                    or any((_seg_dist(q, xy[:-1], xy[1:]) < 1.5).any() for xy in walks):
                continue
        out.append(p)
    return out


def _off_roads(frame, md, box, rows):
    """rows without the lines' points on a road's carriageway or a walkway's bridge (they have their own decks)."""
    lines = [q for p, q, *_ in rows if not p.ring]
    if not lines:
        return rows
    lo, hi = np.min([q.min(0) for q in lines], axis=0), np.max([q.max(0) for q in lines], axis=0)
    ways, walks = _ways(frame, md, (max(lo[0], box[0] - 100), max(lo[1], box[1] - 100), min(hi[0], box[2] + 100),
                                    min(hi[1], box[3] + 100)))
    out = []
    for p, q, z, lv, keep, over in rows:
        if not p.ring:
            hit = np.zeros(len(q), bool)
            if ways is not None:
                hit |= (_seg_dist(q, ways[0], ways[1]) < ways[2][None] + p.width / 2).any(1)
            for xy in walks:
                hit |= (_seg_dist(q, xy[:-1], xy[1:]) < 1.5).any(1)
            keep = keep & ~hit
        if keep.any():
            out.append((p, q, z, lv, keep, over))
    return out


def _inside(ring, pts):
    a, b = ring, np.roll(ring, -1, axis=0)
    y = pts[:, 1][:, None]
    cross = (a[None, :, 1] > y) != (b[None, :, 1] > y)
    dy = b[:, 1] - a[:, 1]
    xi = a[None, :, 0] + (y - a[None, :, 1]) * ((b[:, 0] - a[:, 0]) / np.where(dy == 0, 1e-12, dy))[None]
    return ((cross & (pts[:, 0][:, None] < xi)).sum(1) % 2) == 1


def _quads(mesh, mat, a0, a1, b0, b1, u0, u1, v):
    """A strip between the lines (a at u0, b at u1), each (k, 3) already split into the starts and ends of its pieces."""
    n = len(a0)
    if not n:
        return
    P = np.concatenate([a0, a1, b1, b0])
    v0, v1 = np.broadcast_to(v[0], n), np.broadcast_to(v[1], n)
    UV = np.c_[np.repeat([float(u0), float(u0), float(u1), float(u1)], n), np.concatenate([v0, v1, v1, v0])]
    i = np.arange(n)
    T = np.concatenate([np.c_[i, i + n, i + 2 * n], np.c_[i, i + 2 * n, i + 3 * n]])
    mesh.add(mat, P, UV, T)


def _line(mesh, p, q, z, lv, keep, over, collide):
    """A line pier: the deck strip with its sides, underside and ends, and its piles."""
    d = np.diff(q, axis=0)
    t = d / np.maximum(_len(d), 1e-9)[:, None]
    tv = np.vstack([t[:1], t[:-1] + t[1:], t[-1:]])
    n2 = np.maximum(_len(tv), 0.7)[:, None]             # (a mitre no longer than ~1.4 of the half width)
    nrm = np.c_[-tv[:, 1], tv[:, 0]] / n2
    nrm *= np.clip(2.0 / np.maximum(n2, 1e-9), 1.0, 1.4) if len(t) > 1 else 1.0
    nrm[0], nrm[-1] = (-t[0, 1], t[0, 0]), (-t[-1, 1], t[-1, 0])
    half = p.width / 2 if over != TALL_M else max(p.width, TALL_WIDTH_M) / 2
    left, right = q + nrm * half, q - nrm * half
    s = np.r_[0.0, np.cumsum(_len(d))]
    # (only the points where the line bends or its slope changes: a straight level run is one piece)
    on = keep[:-1] & keep[1:]
    if not on.any():
        return
    turn = np.ones(len(q), bool)
    if len(q) > 2:
        dz = np.diff(z) / np.maximum(_len(d), 1e-9)
        straight = (np.abs(t[1:, 0] * t[:-1, 1] - t[1:, 1] * t[:-1, 0]) < 1e-4) & (np.abs(np.diff(dz)) < 1e-4)
        turn[1:-1] = ~straight | (on[1:] != on[:-1]) | (np.arange(1, len(q) - 1) % PIECE_N == 0)
    st = np.flatnonzero(turn)
    i, j = st[:-1], st[1:]
    ok = on[i]
    i, j = i[ok], j[ok]
    mat = CONCRETE if p.concrete or over in (TALL_M, BIG_M) else WOOD
    v = (s[i] / 2.0, s[j] / 2.0)
    top = lambda e, k, dz_=0.0: np.c_[e[k], z[k] - dz_]                                          # noqa: E731
    _quads(mesh, mat, top(right, i), top(right, j), top(left, i), top(left, j), 0.0, half, v)
    _quads(mesh, mat, top(left, i), top(left, j), top(left, i, DECK_D), top(left, j, DECK_D), 0.0, 0.2, v)
    _quads(mesh, mat, top(right, i, DECK_D), top(right, j, DECK_D), top(right, i), top(right, j), 0.0, 0.2, v)
    for k, a, b in [(int(k), left, right) for k in i if k == 0 or not on[k - 1]] + \
                   [(int(k), right, left) for k in j if k == len(q) - 1 or not on[k]]:
        kk = np.array([k])
        _quads(mesh, mat, top(b, kk, DECK_D), top(a, kk, DECK_D), top(b, kk), top(a, kk), 0.0, 0.2, (0.0, half))
    if collide:
        return
    _quads(mesh, mat, top(left, i, DECK_D), top(left, j, DECK_D), top(right, i, DECK_D), top(right, j, DECK_D), 0.0,
           half, v)
    if p.floating:
        return
    at = np.arange(PILE_EVERY_M / 2, s[-1], PILE_EVERY_M)
    seg = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(d) - 1)
    at, seg = at[on[seg]], seg[on[seg]]
    ph = PILE_HALF_M * (2.0 if over == TALL_M else 1.0)
    for sg in (1.0, -1.0):
        _piles(mesh, mat, at, s, q, z, lv, t[seg], sg * (half - ph), ph)


def _piles(mesh, mat, at, s, q, z, lv, t, off, ph):
    """Square piles (half ph) at the stations at of the line q (stations s), off to the left of it (t its direction
    there), from under the water to the deck's underside."""
    n = np.c_[-t[:, 1], t[:, 0]]
    c = np.column_stack([dnp.interp(at, s, q[:, a]) for a in (0, 1)]) + off * n
    z1, z0 = dnp.interp(at, s, z) - DECK_D, dnp.interp(at, s, lv) - PILE_DOWN_M
    ring = [c + ph * (a * t + b * n) for a, b in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
    for a, b in zip(ring, ring[1:] + ring[:1]):
        _quads(mesh, mat, np.c_[a, z0], np.c_[b, z0], np.c_[a, z1], np.c_[b, z1], 0.0, 1.0, (0.0, 2 * ph))


def _outline(mesh, p, q, z, lv, over, collide):
    """An outline pier: its shape at the deck's height, walls round it (to under the water for a large one)."""
    import buildings
    x, y = q[:, 0], q[:, 1]
    if float(dnp.dot(x, np.roll(y, -1)) - dnp.dot(np.roll(x, -1), y)) < 0:
        q, z, lv = q[::-1], z[::-1], lv[::-1]
    T = np.asarray(buildings.triangulate(q), np.int64).reshape(-1, 3)
    if not len(T):
        return
    mat = CONCRETE if p.concrete or over in (TALL_M, BIG_M) else WOOD
    mesh.add(mat, np.c_[q, z], q / 2.0, T)
    low = np.minimum(lv, z) - 0.6 if over == BIG_M else z - DECK_D
    j = np.roll(np.arange(len(q)), -1)
    s = np.r_[0.0, np.cumsum(_len(np.roll(q, -1, axis=0) - q))]
    _quads(mesh, mat, np.c_[q, low], np.c_[q[j], low[j]], np.c_[q, z], np.c_[q[j], z[j]], 0.0, 0.2,
           (s[:-1] / 2.0, s[1:] / 2.0))
    if collide or p.floating or over == BIG_M:
        return
    q1, z1, l1 = np.vstack([q, q[:1]]), np.r_[z, z[:1]], np.r_[lv, lv[:1]]
    d = np.diff(q1, axis=0)
    at = np.arange(PILE_EVERY_M / 2, s[-1], PILE_EVERY_M)
    seg = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(d) - 1)
    ph = PILE_HALF_M * (2.0 if over == TALL_M else 1.0)
    _piles(mesh, mat, at, s, q1, z1, l1, (d / np.maximum(_len(d), 1e-9)[:, None])[seg], 2 * ph, ph)


def mesh(frame, md, water, elev, box, origin, overlap=False, collide=False):
    """The docks of tile box (x0, y0, x1, y1) as a road-mesh tuple (busstationmesh._Mesh.result), or None."""
    if not ON or md is None or water is None:
        return None
    import busstationmesh
    m = busstationmesh._Mesh()
    for p, q, z, lv, keep, over in layout(frame, md, water, elev, tuple(float(v) for v in box)):
        if p.ring:
            _outline(m, p, q, z, lv, over, collide)
        else:
            _line(m, p, q, z, lv, keep, over, collide)
    return m.result(box, origin, overlap=overlap)


def collision(frame, md, water, elev, box, origin):
    """(mesh, boxes) as railstationmesh.collision: the decks and their sides, no piles; (None, []) without any."""
    got = mesh(frame, md, water, elev, box, origin, collide=True)
    if got is None or not len(got[1]):
        return None, []
    P, T = np.asarray(got[0], np.float64), np.asarray(got[1], np.int64)
    tri = P[T] + np.asarray(origin, np.float64)
    keys = np.floor(tri[:, :, :2].mean(1) / 20.0).astype(np.int64)
    boxes = []
    for k in np.unique(keys, axis=0):
        v = tri[(keys[:, 0] == k[0]) & (keys[:, 1] == k[1])].reshape(-1, 3)
        boxes.append([round(float(c), 2) for c in np.r_[v.min(0) - 0.5, v.max(0) + 0.5]])
    return got, boxes
