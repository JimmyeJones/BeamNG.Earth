"""L0 roads: "fake it until it loads" for the ground under the painted roads (docs: the retro optimisation study's
section I, the fast world-gen study's proposal 4; the user, 2026-11-11: "I like the 'Fake it until it loads' idea, as
long as it doesn't slow down actual world gen").

A teleport's provisional block (earthd make_provisional / blockworker.build provisional) is the DEM's ground with the
roads painted in from the cached map cells, no grading: the painted roads carried the elevation data's bumps, a
hillside's side slope and a car or deck left in a lidar model, for the 20-120 s until the graded block (grading.py's
road plans, which wait on the neighbouring cells) replaces it. Here the same roads' corridors are flattened into the
provisional heights from those cells alone (no plans, no neighbour cells): each road's centreline heights in the block
smoothed with the grading's own per-class sigma (grading.profile_sigma, after a running median), its carriageway and
shoulder laid flat across, the ground eased back beyond (grading's T_MIN..T_MAX at 1:SLOPE_RUN). The Rust kernel
(earthfast.l0_flatten) costs tens of ms a block; the corridors' Python here about as much as the road paint's.

Bridges and tunnels are left out (roads.ground_parts, as the paint): a deck over a valley is not laid into it. A deck
the elevation data holds itself (deck_in_ground: the ground goes on from abutment to abutment) is its road's, and pieces
that go on in one another are one line (join_up): a profile is smoothed from one side alone at its ends, and past a bridge of the Baltimore-Washington Parkway it began 1.3 m over the ground, a 40 % ramp in the
fast lane that threw a car over at 62 mph (2026-12-28, 346).
Replaced cleanly: it only changes the provisional block's heights, which the graded block replaces as a whole.
BNGE_L0_ROADS=0 turns it off (the provisional block as before).
"""
import logging
import math
import os
import time

import numpy as np

import fast
import dmath
import dnp

log = logging.getLogger("earthd.l0roads")

ON = os.environ.get("BNGE_L0_ROADS", "1") != "0"
# A teleport's first block whose aerial imagery is not on disk (a cold place) goes with a stand-in photo made from its
# own ground layers (ground_photo) instead of waiting up to earthd.BASE_NO_STANDIN_MAX_S more for the photo; the photo
# follows as block_base. BNGE_L0_GROUND=0: waited for as before
GROUND_ON = os.environ.get("BNGE_L0_GROUND", "1") != "0"
NEED = 219                  # earthfast.l0_flatten, earthfast.ground_photo
STEP_M = 2.0                # m between a road's profile stations
MARGIN_M = 160.0            # m round the block whose roads are read (a road's reach + its smoothing along it)
BLEND_POW = float(os.environ.get("BNGE_L0_BLEND_POW", "2"))   # roads of one class blend by 1 / (1 + (d / BLEND_R)^this)
BLUR_M = float(os.environ.get("BNGE_L0_BLUR_M", "3"))   # m: the targets rounded over this (kinks at junction edges)
JOIN_MAX_DZ_M = 1.5         # m: a road end this near a main road's height takes it (a bigger step: another level, a driveway
                            # ramp, left as it is; the grading's plans know more and snap up to JUNCTION_MAX_M)
ON_COS = 0.9                # two pieces' directions where one goes on in the other
ON_CORE_M = 4.0             # m their core half widths may differ by (the line takes the wider one)
DECK_SAG_M, DECK_RISE_M = 1.0, 2.5      # m the ground under a deck may lie below / above the line between its ends

MOUTH_DOWN, MOUTH_UP = 0.07, 0.04       # grades a tunnel's floor may leave its mouth at
MOUTH_OUT_M = 8.0           # m before a tunnel's end its road's height is read over (the lowest)
MOUTH_REACH_M = 150.0       # m in from it the ground is cut at most
MOUTH_RISE_M = 3.0          # m the ground must rise behind it: less is no hill over a tube
MOUTH_LID_M = 5.0           # m of ground over the road that no car touches
MOUTH_CLEAR_M = 0.3         # m over the lowest floor the ground may stand
MOUTH_SIDE_M = 0.5          # m beside and over the tube cut as well (roads.TUNNEL_HOLE_MARGIN)


def _params(spec):
    """(core half width m, sigma m, median window m, rank) of a road spec: the grading's own rules (grading.py)."""
    import grading
    core = float(spec.width) / 2 + grading.shoulder(spec)
    sigma = grading.profile_sigma(spec)
    median = grading.profile_median(spec)
    rank = float(grading.JUNCTION_RANK.get(spec.cls, 0)) - (0.5 if getattr(spec, "link", False) else 0.0)
    return core, float(sigma), float(median), max(rank, 0.0)


def deck_in_ground(p, height):
    """Does the ground (height(x, y)) go on along deck p ((m, 2) ENU) from one end to the other, i.e. does the elevation
    data hold the deck? Where the block ends on it, the part inside."""
    s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(p, axis=0).T))]
    if not s[-1] > 0.0:
        return False
    q = np.linspace(0.0, s[-1], int(s[-1] / STEP_M) + 2)
    z = height(dnp.interp(q, s, p[:, 0]), dnp.interp(q, s, p[:, 1]))
    on = np.flatnonzero(np.isfinite(z))
    if len(on) < 3 or on[-1] - on[0] + 1 != len(on) or (on[0] > 0 and on[-1] < len(z) - 1):
        return False
    q, z = q[on], z[on]
    off = z - (z[0] + (z[-1] - z[0]) * ((q - q[0]) / (q[-1] - q[0])))
    return bool(off.min() >= -DECK_SAG_M and off.max() <= DECK_RISE_M)


def join_up(lines):
    """lines [(xy (m, 2), core, sigma, median, rank)] with those that go on in one another (the straightest
    pair at each point, of one class) made one line each: [(xy, core, sigma, median, rank)]."""
    def way(k, e):          # (the direction out of line k at its end e)
        p = lines[k][0]
        a, b = (p[1], p[0]) if e == 0 else (p[-2], p[-1])
        x, y = float(b[0] - a[0]), float(b[1] - a[1])
        n = max(math.sqrt(x * x + y * y), 1e-9)
        return x / n, y / n
    at = {}
    for k, ln in enumerate(lines):
        for e in (0, 1):
            x, y = ln[0][-e]
            at.setdefault((round(float(x), 1), round(float(y), 1)), []).append((k, e))
    on = {}                 # (line, end) -> the (line, end) it goes on in
    for here in at.values():
        pairs = []
        for n, (k, e) in enumerate(here):
            for m, f in here[n + 1:]:
                if m != k and lines[m][2:5] == lines[k][2:5] and abs(lines[m][1] - lines[k][1]) <= ON_CORE_M:
                    (ax, ay), (bx, by) = way(k, e), way(m, f)
                    c = -(ax * bx + ay * by)
                    if c >= ON_COS:
                        pairs.append((-c, (k, e), (m, f)))
        for _c, a, b in sorted(pairs):
            if a not in on and b not in on:
                on[a], on[b] = b, a
    out, done = [], set()
    for k in range(len(lines)):
        if k in done:
            continue
        a, seen = (k, 0), {k}                   # (back to the first piece of its line; a ring: from here)
        while a in on and on[a][0] not in seen:
            m, f = on[a]
            seen.add(m)
            a = (m, 1 - f)
        m, e = a
        xy, core = [], 0.0
        while m not in done:
            done.add(m)
            p = lines[m][0] if e == 0 else lines[m][0][::-1]
            xy.append(p if not xy else p[1:])
            core = max(core, lines[m][1])
            if (m, 1 - e) not in on:
                break
            m, e = on[m, 1 - e]
        out.append((np.concatenate(xy), core, *lines[k][2:5]))
    return out


def height_of(u, xs, ys):
    """height(x, y) of the lattice u (rows ys, columns xs): bilinear, NaN off it."""
    sq = float(xs[1] - xs[0])

    def height(x, y):
        a, b = (np.asarray(x) - xs[0]) / sq, (np.asarray(y) - ys[0]) / sq
        ok = (a >= 0) & (b >= 0) & (a <= len(xs) - 1) & (b <= len(ys) - 1)
        i = np.clip(np.floor(a).astype(np.int64), 0, len(xs) - 2)
        j = np.clip(np.floor(b).astype(np.int64), 0, len(ys) - 2)
        f, g = a - i, b - j
        z = (u[j, i] * (1 - f) + u[j, i + 1] * f) * (1 - g) + (u[j + 1, i] * (1 - f) + u[j + 1, i + 1] * f) * g
        return np.where(ok, z, np.nan)
    return height


def corridors(frame, feats_list, urban_fn, lat, lon, height=None):
    """The ground roads of feats_list (the "roads" Features of the cells round the block, as surface.paint_roads takes
    them) near the block's points (lat, lon): (pts (m, 2) ENU of frame, starts (k + 1,), core, sigma, median, rank (k,)),
    or None when there are none. height(x, y): the block's ground, for the decks it holds (deck_in_ground; None: none)."""
    import roads as roadsmod
    import surface as surfacemod
    la0, la1 = float(np.min(lat)), float(np.max(lat))
    lo0, lo1 = float(np.min(lon)), float(np.max(lon))
    m_lat = MARGIN_M / 111320.0
    m_lon = m_lat / max(dmath.cos(math.radians((la0 + la1) / 2)), 1e-6)
    la0, la1, lo0, lo1 = la0 - m_lat, la1 + m_lat, lo0 - m_lon, lo1 + m_lon
    rings, params, decks = [], [], []
    seen = set()
    for feats in feats_list:
        if feats is None or len(feats) == 0:
            continue
        specs = roadsmod.road_specs(feats, urban_fn, None)
        box = surfacemod._lonlat_boxes(feats)
        near = np.flatnonzero((box[:, 1] >= lo0) & (box[:, 0] <= lo1) & (box[:, 3] >= la0) & (box[:, 2] <= la1))
        ids = feats.ids
        for i in near.tolist():
            sp = specs[i]
            if sp is None:
                continue
            fid = str(ids[i])
            if fid in seen:
                continue
            seen.add(fid)
            prm = None
            parts = [(p, False) for p in roadsmod.ground_parts(feats, i)]       # (not bridges / tunnels)
            if height is not None:
                parts += [(p, True) for p in roadsmod.bridge_parts(feats, i)]   # (but see deck_in_ground)
            for ring, deck in parts:
                ring = np.asarray(ring, np.float64)
                if len(ring) < 2:
                    continue
                if prm is None:
                    prm = _params(sp)
                rings.append(ring[:, :2])
                params.append(prm)
                decks.append(deck)
    if not rings:
        return None
    ll = np.concatenate(rings)
    e, n, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], np.zeros(len(ll)))
    en = np.stack([np.asarray(e, np.float64), np.asarray(n, np.float64)], axis=1)
    lines = []
    for p, prm, deck in zip(np.split(en, np.cumsum([len(r) for r in rings])[:-1]), params, decks):
        if not deck or deck_in_ground(p, height):
            lines.append((p, *prm))
    if not lines:
        return None
    lines = join_up(lines)
    pts = np.ascontiguousarray(np.concatenate([ln[0] for ln in lines]))
    starts = np.zeros(len(lines) + 1, np.int64)
    starts[1:] = np.cumsum([len(ln[0]) for ln in lines])
    p = np.asarray([ln[1:] for ln in lines], np.float64)
    return (pts, starts, np.ascontiguousarray(p[:, 0]), np.ascontiguousarray(p[:, 1]), np.ascontiguousarray(p[:, 2]),
            np.ascontiguousarray(p[:, 3]))


def flatten_grid(u, xs, ys, cor):
    """u ([row = ys index, col = xs index], heights on the regular lattice xs, ys) with the corridors cor (corridors())
    flattened in, in place. Returns (samples changed, largest change m, road ends joined to a higher class's road)."""
    import grading
    fast.require(NEED, "l0_flatten")
    import earthfast
    if cor is None:
        return 0, 0.0, 0
    pts, starts, core, sigma, median, rank = cor
    sq = float(xs[1] - xs[0]) if len(xs) > 1 else 1.0
    return earthfast.l0_flatten(u, float(xs[0]), float(ys[0]), sq, pts, starts, core, sigma, median, rank,
                                float(grading.T_MIN), float(grading.T_MAX), float(grading.SLOPE_RUN), STEP_M,
                                float(grading.JUNCTION_REACH_M), JOIN_MAX_DZ_M,
                                float(grading.JUNCTION_EASE_GRADE), float(grading.JUNCTION_TAPER_M),
                                float(grading.JUNCTION_EASE_MIN_M), float(grading.BLEND_R), BLEND_POW, BLUR_M)


def mouth_mask(tubes, u, xs, ys):
    """The lattice squares (u's shape; u: heights, rows ys, columns xs) of a provisional block to leave open for its
    tunnels tubes [(xy (m, 2) ENU, half width m)]: from each end that lies on ground (not where two go on in one another)
    inward, where the ground stands across the tube, until it is MOUTH_LID_M over its floor (no car reaches it). The tube's floor is not known before the
    plans: anywhere between MOUTH_DOWN and MOUTH_UP from the ground at its end. Ground lower than that stays (a floor
    under the car), and an end with no rise behind it (the elevation data without the road's cut) keeps all of its."""
    import roadmesh
    sq = float(xs[1] - xs[0])
    mask = np.zeros(u.shape, bool)
    height = height_of(u, xs, ys)
    lines = join_up([(np.asarray(p, np.float64)[:, :2], float(hw), 0.0, 0.0, 0.0) for p, hw in tubes if len(p) > 1])
    top = np.maximum(np.maximum(u[:-1, :-1], u[1:, :-1]), np.maximum(u[:-1, 1:], u[1:, 1:]))
    low = np.minimum(np.minimum(u[:-1, :-1], u[1:, :-1]), np.minimum(u[:-1, 1:], u[1:, 1:]))
    ends = [e for ln in lines for e in (ln[0][0], ln[0][-1])]
    for xy, hw, *_ in lines:
        half = hw + roadmesh.TUNNEL_SHOULDER + MOUTH_SIDE_M
        for p in (xy, xy[::-1]):
            s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(p, axis=0).T))]
            if not s[-1] > 0.0:
                continue
            q = np.arange(-MOUTH_OUT_M, min(float(s[-1]), MOUTH_REACH_M) + 1e-9, STEP_M)
            d = (p[1] - p[0]) / max(float(s[1]), 1e-9)
            line = np.c_[dnp.interp(q, s, p[:, 0]), dnp.interp(q, s, p[:, 1])]
            line[q < 0] = p[0] + q[q < 0][:, None] * d
            z = height(line[:, 0], line[:, 1])
            if not np.isfinite(z[q <= 0]).all() or sum(float(np.abs(e - p[0]).max()) < 1.0 for e in ends) > 1:
                continue                            # (off the block; a fork under the ground: no mouth)
            z0 = float(z[q <= 0].min())
            over = np.flatnonzero((q > 0) & (z > z0 + MOUTH_UP * q + MOUTH_LID_M))
            if len(over):
                end = float(q[over[0]]) + half          # (its slope across the whole width)
            elif np.nanmax(z[q > 0], initial=-np.inf) > z0 + MOUTH_RISE_M:
                end = float(q[-1])
            else:
                continue
            i0, i1 = np.searchsorted(xs, [line[:, 0].min() - half - sq, line[:, 0].max() + half + sq])
            j0, j1 = np.searchsorted(ys, [line[:, 1].min() - half - sq, line[:, 1].max() + half + sq])
            i1, j1 = min(int(i1), len(xs) - 1), min(int(j1), len(ys) - 1)
            if i1 <= i0 or j1 <= j0:
                continue
            X, Y = np.meshgrid(xs[i0:i1] + sq / 2, ys[j0:j1] + sq / 2)
            best, arc = np.full(X.shape, np.inf), np.zeros(X.shape)
            keep = q >= 0
            pts, qs = line[keep], q[keep]
            for a, b, sa in zip(pts[:-1], pts[1:], qs[:-1]):
                e = b - a
                ln = max(float(dnp.hypot(e[0], e[1])), 1e-9)
                t = ((X - a[0]) * e[0] + (Y - a[1]) * e[1]) / (ln * ln)
                tc = np.clip(t, 0.0, 1.0)
                r = dnp.hypot(X - a[0] - tc * e[0], Y - a[1] - tc * e[1])
                r = np.where((sa == 0.0) & (t < 0.0), np.inf, r)        # (nothing before the mouth)
                m = r < best
                best[m], arc[m] = r[m], (sa + tc * ln)[m]
            cut = ((best <= half) & (arc <= end)
                   & (top[j0:j1, i0:i1] > z0 - MOUTH_DOWN * arc + MOUTH_CLEAR_M)
                   & (low[j0:j1, i0:i1] < z0 + MOUTH_UP * arc + roadmesh.TUNNEL_H + MOUTH_SIDE_M))
            mask[j0:j1, i0:i1] |= cut
    return mask


def open_mouths(idx, info, keep, surface, frame, cx, cy, size):
    """A provisional block's holes hook (earthfast.build_block): idx with its tunnels' mouths open (mouth_mask), from the
    cached roads alone (never waits); info["mouthsOpen"]: every road cell was here, none is left shut, so the mod need not stop a car before them
    (core.lua roughAt). The hill closed the Fort McHenry Tunnel's tube, there already, until the graded block came, and
    a car drove into it (39.26417,-76.58980, 2026-12-28, 349)."""
    if not ON or surface is None:
        return idx
    try:
        import heightmap
        import roads as roadsmod
        xs, ys = heightmap.sample_coords(cx, cy, size)
        feats, whole = surface.roads(keep["lat"], keep["lon"])
        tubes, seen = [], set()
        for f in feats:
            f = roadsmod.standin_layer(f)
            specs = roadsmod.tunnel_specs(f)
            for i, sp in enumerate(specs):
                if sp is None or str(f.ids[i]) in seen:
                    continue
                seen.add(str(f.ids[i]))
                for ring in roadsmod.tunnel_parts(f, i):
                    ring = np.asarray(ring, np.float64)
                    e, n, _z = frame.geodetic_to_enu(ring[:, 1], ring[:, 0], np.zeros(len(ring)))
                    tubes.append((np.c_[np.asarray(e), np.asarray(n)], sp.width / 2))
        holes = mouth_mask(tubes, np.asarray(keep["u"], np.float64), xs, ys) if tubes else None
    except fast.NativeMissing:
        raise
    except Exception as e:          # the block as before rather than none
        log.warning("tunnel mouths of provisional block (%s, %s): %s: %s", cx, cy, type(e).__name__, e)
        return idx
    if whole:                       # (a road cell not here yet: the mod stops the car as before)
        info["mouthsOpen"] = True
    if holes is None or not holes.any():
        return idx
    idx = np.zeros(holes.shape, np.uint8) if idx is None else idx
    idx[holes] = heightmap.TER_HOLE
    info["tunnelHoles"] = int(holes.sum())
    return idx


def post_for(frame, surface, cx, cy, size, stages=None):
    """heightmap.generate's post hook of a provisional block: its roads (surface.Surface.roads: the cached cells only,
    never waits) flattened into its heights u. stages (a dict) gets "l0roads" (s) and "l0Samples". None when L0 roads
    are off or there is no surface (no roads read)."""
    if not ON or surface is None:
        return None
    import heightmap

    def post(u, keep):
        t0 = time.perf_counter()
        try:
            import roads as roadsmod
            feats, _ = surface.roads(keep["lat"], keep["lon"])
            feats = [roadsmod.standin_layer(f) for f in feats]      # (never waits: a stand-in block's)
            xs, ys = heightmap.sample_coords(cx, cy, size)
            cor = (corridors(frame, feats, surface.urban, keep["lat"], keep["lon"], height_of(u, xs, ys)) if feats
                   else None)
            n, dmax, joins = flatten_grid(u, xs, ys, cor) if cor is not None else (0, 0.0, 0)
        except fast.NativeMissing:
            raise
        except Exception as e:      # the block as before rather than none
            log.warning("L0 roads of block (%s, %s): %s: %s", cx, cy, type(e).__name__, e)
            n, dmax, joins = 0, 0.0, 0
        if stages is not None:
            stages["l0roads"] = time.perf_counter() - t0
            stages["l0Samples"] = float(n)
            stages["l0MaxDz"] = float(dmax)
            stages["l0Joins"] = float(joins)
        return u
    return post


# The ground stand-in's colours by terrain material (aerial-photo tones: a summer photo's grass is olive, not the
# material's own green); the level's dirt by climate where the land cover is not on disk yet (all of it dirt then:
# "the entire ground now turns brown", the imagery's fallback over a whole block, 2026-10-30)
GROUND_RGB = {
    "bngEarthGroundAsphalt": (78, 78, 80), "bngEarthGroundGrass": (92, 106, 64), "bngEarthGroundDusty": (156, 141, 112),
    "bngEarthGroundLoose": (146, 136, 118), "bngEarthGroundRock": (122, 118, 110), "bngEarthGroundSnow": (232, 236, 240),
    "bngEarthGroundMud": (96, 88, 72), "bngEarthGroundCobble": (116, 110, 102), "bngEarthGroundLawn": (88, 112, 62),
    "bngEarthGroundGolfRough": (86, 108, 58), "bngEarthGroundGolfFairway": (96, 128, 66),
    "bngEarthGroundGolfGreen": (100, 136, 70), "bngEarthGroundGolfBunker": (214, 200, 160),
    "bngEarthGroundBush": (62, 70, 42), "beamngEarthDirt": (126, 118, 102),
}
DIRT_BY_CLIMATE = {"A": (86, 104, 62), "B": (170, 148, 112), "C": (100, 108, 72), "D": (98, 104, 74), "E": (220, 224, 228)}
GROUND_SHADE = 0.6          # the slope shading's strength (1: plain Lambert)


def ground_palette(names, lat, lon, land_known):
    """(k, 3) uint8: the stand-in colour of each of a .ter's materials (names); the level's dirt by the Koppen class at
    (lat, lon) when the land cover is not known (land_known False)."""
    import climate
    dirt = GROUND_RGB["beamngEarthDirt"]
    if not land_known:
        k = climate.koppen_at(lat, lon)
        dirt = DIRT_BY_CLIMATE["A" if 1 <= k <= 3 else "B" if k <= 7 else "C" if k <= 16 else "D" if k <= 28 else
                               "E" if k <= 30 else "C"]
    out = [dirt if (nm == "beamngEarthDirt") else GROUND_RGB.get(nm, dirt) for nm in names]
    return np.asarray(out or [dirt], np.uint8)


def read_ter(path):
    """(heights u16 (n, n), layer indices u8 (n, n), material names) of a .ter (heightmap.write_ter), rows as there
    (row 0 = south)."""
    import struct
    with open(path, "rb") as f:
        data = f.read()
    n = struct.unpack_from("<I", data, 1)[0]
    h = np.frombuffer(data, np.uint16, n * n, 5).reshape(n, n)
    off = 5 + 2 * n * n
    lay = np.frombuffer(data, np.uint8, n * n, off).reshape(n, n)
    o = off + n * n
    names = []
    cnt = struct.unpack_from("<I", data, o)[0]
    o += 4
    for _ in range(cnt):
        ln = data[o]
        names.append(data[o + 1:o + 1 + ln].decode())
        o += 1 + ln
    return h, lay, names


def ground_photo(ter_path, q, lat, lon, land_known, px, square):
    """The stand-in photo (px, px, 3) uint8, row 0 = north, of a block from its .ter: each sample's material colour,
    slope-shaded (earthfast.ground_photo). The .ter's holes (its edge ring) take their neighbour's colour."""
    fast.require(NEED, "ground_photo")
    import earthfast
    h, lay, names = read_ter(ter_path)
    pal = ground_palette(names, lat, lon, land_known)
    edge = np.array(lay)
    edge[0, :], edge[-1, :], edge[:, 0], edge[:, -1] = edge[1, :], edge[-2, :], edge[:, 1], edge[:, -2]
    z = np.ascontiguousarray(h.astype(np.float32) * np.float32(q))
    return earthfast.ground_photo(np.ascontiguousarray(edge), z, pal, float(square), int(px), GROUND_SHADE)
