"""A narrow divided road's median as one raised island (bugs 57 and 55, the testers of 2026-12-26: "all medians look bad").

Each carriageway draws its half (roads.build_tile's median bands). The halves had one width for a whole road and a
sidewalk's sloped back each, at their own carriageway's height: where the gap between the roads changes they lay in each
other, the one's slope through the other's top, and both ended square. Here a half reaches from its own curb to the
middle of the gap as it is there, where both have one height, and an end of the median is a rounded nose.

Halves are found by themselves, each against the other carriageway's curbs: no pair of roads is needed, so a road's split
in the map or a tile's edge changes nothing. Pure but for earthfast's interpolation (dnp). BNE_MEDIAN_SLAB=off: as before.
"""
import math
import os

import numpy as np

import dnp
import dmath

ON = os.environ.get("BNE_MEDIAN_SLAB", "on") != "off"
BAND_M = 0.3            # m: the band a half is cut out with (roads' cut lists), at its curb
STEP_M = 2.0            # m between a half's cross sections
GAP_MIN_M = 0.6         # m between the curbs: a narrower median is none
GAP_OVER_M = 2.5        # m the gap may be wider than the road's own median is taken for
FACING = -0.7           # (cosine between the two curbs' outward directions)
END_ON_M = 0.6          # m a curb reaches past its end (the map's split of a road)
LONE_M = 12.0           # m: an end of a half with no half opposite it, up to this long, goes
NOSE_M = 2.0            # m a nose is long at most (else as long as the half is wide)
NOSE_STEPS = 6
MIN_M = 2.0             # m: a shorter piece is none


def _arc(xy):
    return np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(xy[:, :2], axis=0).T))]


def _at(s, arc, a):
    return np.stack([dnp.interp(s, arc, a[:, k]) for k in range(a.shape[1])], 1)


def _opposite(p, out, lines):
    """(q (n, 2), found (n,), past (n,)): the nearest point of the curbs lines [(xy (k, 2), outward (k, 2))] that face each
    p; past: that curb ends before p."""
    best, q, past = np.full(len(p), np.inf), np.array(p, np.float64), np.zeros(len(p), bool)
    for xy, o in lines:
        a, d = xy[:-1], np.diff(xy, axis=0)
        L2 = np.maximum((d * d).sum(1), 1e-12)
        t = ((p[:, None] - a[None]) * d[None]).sum(2) / L2[None]
        over = END_ON_M / np.sqrt(L2)
        beyond = (t < -1e-6) | (t > 1.0 + 1e-6)
        t = np.where((t < -over) | (t > 1.0 + over), np.nan, np.clip(t, 0.0, 1.0))
        c = a[None] + d[None] * t[:, :, None]
        v = c - p[:, None]
        ok = ((v * out[:, None]).sum(2) > 0.0) & (dnp.matmul(out, o[:-1].T) < FACING)
        r = np.where(ok & np.isfinite(t), (v * v).sum(2), np.inf)
        k = np.argmin(r, 1)
        n = np.arange(len(p))
        hit = r[n, k] < best
        best = np.where(hit, r[n, k], best)
        q[hit] = c[n, k][hit]
        past[hit] = (beyond[n, k] & (((k == 0) & (t[n, k] == 0.0)) | ((k == len(a) - 1) & (t[n, k] == 1.0))))[hit]
    return q, np.isfinite(best), past


def _feet(xy, arc, points):
    """[m along the line xy (arc: _arc's) of the nearest place to each point] within its ends."""
    out = []
    for p in points:
        a, d = xy[:-1], np.diff(xy, axis=0)
        t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0.0, 1.0)
        v = a + d * t[:, None] - p
        k = int(np.argmin((v * v).sum(1)))
        out.append(float(arc[k] + t[k] * (arc[k + 1] - arc[k])))
    return out


def _spans(ok):
    e = np.diff(np.r_[0, ok.astype(np.int64), 0])
    return list(zip(np.flatnonzero(e == 1).tolist(), (np.flatnonzero(e == -1) - 1).tolist()))


def halves(runs, geometry):
    """runs (roads.build_tile's runs_near) with every median half cut out with BAND_M (its "slab": m the road's median is
    wide) as its cross sections: "sec" (k, 6), the curb's, the inner edge's and the opposite curb's x, y, "lone" (k,)
    bool: nothing opposite, and "pts", "w" the half's middle line and mean width. The others as they are.
    geometry: sidewalks.run_geometry."""
    idx = [n for n, r in enumerate(runs) if r.get("slab")]
    if not ON or not idx:
        return runs
    curbs = {}
    for n in idx:
        c, o = geometry(runs[n]["pts"], runs[n]["side"], runs[n]["w"])
        o = np.asarray(o, np.float64)
        curbs[n] = (c[:, :2], o / np.maximum(dnp.hypot(*o.T), 1e-9)[:, None], np.asarray(runs[n]["pts"])[:, 2:3])
    out = []
    for n, rn in enumerate(runs):
        if n not in curbs:
            out.append(rn)
            continue
        xy, o, z = curbs[n]
        arc = _arc(xy)
        if arc[-1] < MIN_M:
            continue
        other = [(curbs[m][0], curbs[m][1]) for m in idx if m != n and len(curbs[m][0]) > 1]
        # (a section where a curb opposite ends too: the halves end together)
        feet = _feet(xy, arc, [c[e] for c, _ in other for e in (0, -1)])
        s = np.unique(np.r_[np.linspace(0.0, arc[-1], max(2, int(math.ceil(arc[-1] / STEP_M)) + 1)), arc, feet])
        s = s[np.r_[True, np.diff(s) > 1e-3]]
        p, d = _at(s, arc, xy), _at(s, arc, o)
        q, got, past = _opposite(p, d, other)
        for k in (range(len(s)), range(len(s) - 1, -1, -1)):
            for i in k:                 # (past the other half's end, at this one's: nothing opposite)
                if not past[i]:
                    break
                got[i] = False
        gap = dnp.hypot(*(q - p).T)
        got &= gap <= rn["slab"] + GAP_OVER_M
        # nothing opposite: the half the map's median gives it, in full only where that goes on
        ok = ~got | (gap >= GAP_MIN_M)
        if got.any():
            for a, b in _spans(~got):
                if (a == 0 or b == len(s) - 1) and s[b] - s[a] < LONE_M:
                    ok[a:b + 1] = False
        q = np.where(got[:, None], q, p + d * rn["slab"])
        inner = (p + q) / 2
        for a, b in _spans(ok):
            if s[b] - s[a] < MIN_M:
                continue
            ends = []
            for k, last in ((a, a == 0), (b, b == len(s) - 1)):
                on = last and (not rn["open"][0 if k == a else 1] or any(
                    float(dnp.hypot(*(curbs[m][0][e] - p[k]))) < END_ON_M for m in idx if m != n for e in (0, -1)))
                ends.append(not on)
            out.append({**rn, **_noses(np.c_[p, inner, q][a:b + 1], ~got[a:b + 1], s[a:b + 1] - s[a], ends),
                        "j": (False, False), "zline": (xy, z)})
    return [_middle(r) if "sec" in r else r for r in out]


def _noses(sec, lone, s, ends):
    """sec with its free ends (ends: (start, end) bool) rounded: the curb drawn in to the inner edge on a quarter of an
    ellipse, the opposite one with it."""
    half = dnp.hypot(sec[:, 2] - sec[:, 0], sec[:, 3] - sec[:, 1])
    reach = [min(NOSE_M, float(half[k]), 0.45 * float(s[-1])) if e else 0.0 for k, e in zip((0, -1), ends)]
    # (dense where the ellipse is steep: at the tip)
    t = np.array([1.0 - dmath.cos(math.pi / 2 * k / NOSE_STEPS) for k in range(NOSE_STEPS + 1)])
    at = np.unique(np.r_[s, t * reach[0], s[-1] - t * reach[1]])
    at = at[np.r_[True, np.diff(at) > 1e-4]]
    out = _at(at, s, sec)
    f = np.ones(len(at))
    for L, d in ((reach[0], at), (reach[1], s[-1] - at)):
        if L > 0.0:
            u = np.clip(1.0 - d / L, 0.0, 1.0)
            f = np.minimum(f, np.sqrt(np.maximum(1.0 - u * u, 0.0)))
    for c in (0, 4):
        out[:, c:c + 2] = out[:, 2:4] + (out[:, c:c + 2] - out[:, 2:4]) * f[:, None]
    return {"sec": out, "lone": dnp.interp(at, s, lone.astype(np.float64)) > 0.5}


def _middle(rn):
    """rn's pts (the half's middle line, its road's height) and w (its mean width)."""
    sec = rn["sec"]
    xy, z = rn.pop("zline")
    v = sec[:, None, :2] - xy[None]
    d = (v * v).sum(2)
    w = dnp.hypot(sec[:, 2] - sec[:, 0], sec[:, 3] - sec[:, 1])
    return {**rn, "pts": np.c_[(sec[:, :2] + sec[:, 2:4]) / 2, z[np.argmin(d, 1)]], "w": max(0.1, float(np.median(w)))}


ISLAND_MAX_M = 4.0      # m: an island wider than this over half its length, or ...
ISLAND_WIDEST_M = 8.0   # ... this anywhere, keeps its curb's band and the ground inside
ISLAND_STEP_M = 1.0
ACROSS_M = 0.1


def _clear(p, poly, sides):
    """(n,) m each point p lies clear of the carriageways sides [(line (k, 2), half width, or (k,) one at each of its
    points)]; under 0 on one, or outside the loop poly."""
    a, b = poly, np.roll(poly, -1, 0)
    dy = b[:, 1] - a[:, 1]
    cross = (a[None, :, 1] > p[:, None, 1]) != (b[None, :, 1] > p[:, None, 1])
    x = a[None, :, 0] + (p[:, None, 1] - a[None, :, 1]) * ((b[:, 0] - a[:, 0]) / np.where(dy == 0.0, 1.0, dy))[None]
    inside = (cross & (p[:, None, 0] < x)).sum(1) % 2 == 1
    out = np.full(len(p), np.inf)
    for line, hw in sides:
        q, d = line[:-1, :2], np.diff(line[:, :2], axis=0)
        v = p[:, None] - q[None]
        t = np.clip((v * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-12)[None], 0.0, 1.0)
        r = v - d[None] * t[:, :, None]
        if np.ndim(hw):                 # (a tapered road: roads.road_tapers)
            out = np.minimum(out, (np.sqrt((r * r).sum(2)) - hw[:-1] - t * np.diff(hw)).min(1))
        else:
            out = np.minimum(out, np.sqrt((r * r).sum(2).min(1)) - hw)
    return np.where(inside, out, np.minimum(out, -ACROSS_M))


def island(poly, sides):
    """[{"sec", "lone", "w"}] the two halves of a traffic island mostly at most ISLAND_MAX_M wide, along its longest way, or None
    (wider, or too small). poly: the loop's centreline (k, 2); sides: its roads [(line, half width: _clear)]. The island's curb
    went round inside as a band 1.2 m wide with a sloped back: in a narrow one the band lay in itself (Old Franklin
    Turnpike, 37.0083 N 79.8746 W)."""
    poly = np.asarray(poly, np.float64)[:, :2]
    if not ON or len(poly) < 3:
        return None
    d = poly[:, None] - poly[None]
    i, j = divmod(int(np.argmax((d * d).sum(2))), len(poly))
    a, b = sorted((tuple(poly[i].tolist()), tuple(poly[j].tolist())))
    a, b = np.asarray(a), np.asarray(b)
    L = float(dnp.hypot(*(b - a)))
    area = abs(float((poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)).sum())) / 2
    if L < MIN_M or area / L > ISLAND_WIDEST_M + 2 * max(float(np.max(hw)) for _, hw in sides):
        return None
    t = (b - a) / L
    n = np.array([-t[1], t[0]])
    off = ((poly - a) * n).sum(1)
    x = np.linspace(0.0, L, int(math.ceil(L / ISLAND_STEP_M)) + 1)
    y = np.linspace(float(off.min()), float(off.max()), int(math.ceil(float(off.max() - off.min()) / ACROSS_M)) + 2)
    c = _clear((a + x[:, None, None] * t + y[None, :, None] * n).reshape(-1, 2), poly,
               [(np.asarray(ln, np.float64), np.asarray(hw, np.float64) if np.ndim(hw) else float(hw)) for ln, hw in sides]).reshape(len(x), len(y))
    lo, hi = np.zeros(len(x)), np.zeros(len(x))
    for k, row in enumerate(c):
        best = max(_spans(row > 0.0), key=lambda s: s[1] - s[0], default=None)
        if best is None or best[0] == 0 or best[1] == len(y) - 1:
            continue
        p, q = best                     # (the carriageway's edge itself: between two samples)
        lo[k] = y[p] - (y[p] - y[p - 1]) * row[p] / (row[p] - row[p - 1])
        hi[k] = y[q] + (y[q + 1] - y[q]) * row[q] / (row[q] - row[q + 1])
    w = hi - lo
    wide = w[w >= GAP_MIN_M]
    if not len(wide) or float(np.median(wide)) > ISLAND_MAX_M or float(w.max()) > ISLAND_WIDEST_M:
        return None
    spans = [s for s in _spans(w >= GAP_MIN_M) if x[s[1]] - x[s[0]] >= MIN_M]
    if not spans:
        return None
    out = []
    for p, q in spans:
        xs = x[p:q + 1]
        left, mid, right = (a + xs[:, None] * t + v[p:q + 1, None] * n for v in (hi, (lo + hi) / 2, lo))
        for sec in (np.c_[left, mid, right], np.c_[right, mid, left]):
            half = _noses(sec, np.zeros(len(xs), bool), xs - xs[0], (True, True))
            out.append({**half, "w": max(0.1, float(np.median(w[p:q + 1])) / 2)})
    return out


def clipped(rn, clip):
    """The pieces of rn (halves') inside a box: clip(line (k, D)) gives a line's pieces there."""
    sec = np.asarray(rn["sec"], np.float64)
    line = np.c_[rn["pts"][:, :2], rn["pts"][:, 2], sec, rn["lone"].astype(np.float64)]
    return [{**rn, "pts": c[:, :3], "sec": c[:, 3:9], "lone": c[:, 9] > 0.5} for c in clip(line) if len(c) >= 2]


def heights(sec, lone, u):
    """(k, 3) the ground at the curb, the inner edge's level over it (both roads' mean) and the ground at the inner
    edge, of u (3k,): the ground at the sections' curbs, inner edges and opposite curbs."""
    a, b, c = np.asarray(u, np.float64).reshape(3, -1)
    return np.c_[a, np.where(lone, (a + b) / 2, (a + c) / 2), b]


def mesh(sec, lone, z, h, origin, sink, curb_w, nose, v, repeat, europe, brick):
    """((positions, tris, uvs, materials), the collision's): face, nose, curb top and slab of a half; nothing opposite:
    its back down to the ground. v: the curbs' sheet's (low, light, top) and the slab's (in, out); repeat: m of curb and
    slab per texture width, brick's (or 0)."""
    sec = np.asarray(sec, np.float64)
    o = np.asarray(origin, np.float64)
    k = len(sec)
    s = _arc((sec[:, :2] + sec[:, 2:4]) / 2)
    across = sec[:, 2:4] - sec[:, :2]
    w = dnp.hypot(*across.T)
    u = across / np.maximum(w, 1e-9)[:, None]

    def row(x, top):
        return np.c_[sec[:, :2] + u * x[:, None], top] - o
    cw = np.minimum(curb_w, 0.6 * w)
    nw = np.minimum(nose[0], 0.3 * w)
    hi, lo = z[:, 0] + h, z[:, 1] + h
    along = np.where(w > 1e-6, cw / np.maximum(w, 1e-9), 0.0)
    rows = [row(0 * w, z[:, 0] - sink), row(0 * w, hi - nose[1]), row(nw, hi), row(cw, hi + (lo - hi) * along),
            row(w, lo), row(w, z[:, 2] - sink)]
    vl, vm, vt, si, so = v
    full, lean = [], []

    def strip(to, a, b, va, vb, mat, keep=None):
        i = np.arange(k - 1)
        if keep is not None:
            i = i[keep[:-1] | keep[1:]]
        P = np.concatenate((rows[a], rows[b]))
        T = np.concatenate((np.c_[i, i + 1, k + i + 1], np.c_[i, k + i + 1, k + i]))
        # outwards: up, or (a wall) away from the half's middle
        nrm = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        way = np.concatenate((u[i], u[i])) * (1.0 if a == 4 else -1.0)
        flat = a in (2, 3) or (a, b) == (1, 2)
        sign = nrm[:, 2] if flat else (nrm[:, :2] * way).sum(1)
        if sign.sum() < 0:          # (the strip one way round: at a nose's tip the curb runs along u)
            T = T[:, ::-1]
        T = T[(nrm * nrm).sum(1) > 1e-12]
        if not len(T):
            return
        if mat and (brick or europe):
            r = brick if brick else 2.0
            UV = (P[:, :2] / r)
        else:
            us = s * (1.0 if europe and not mat else 1.0 / repeat[1 if mat else 0])
            UV = np.c_[np.r_[us, us], np.r_[np.broadcast_to(va, (k,)), np.broadcast_to(vb, (k,))]]
        to.append((P, T.astype(np.int64), UV, np.full(len(T), mat, np.int64)))
    strip(full, 0, 1, vl, vm, 0)
    strip(full, 1, 2, vm, vt - 0.02, 0)
    strip(full, 2, 3, vt - 0.02, vt, 0)
    strip(full, 3, 4, si, np.minimum(so, si + (so - si) * (w - cw) / 2.35), 1)
    strip(lean, 0, 2, 0.0, 0.0, 0)
    strip(lean, 2, 4, 0.0, 0.0, 0)
    if lone.any():
        strip(full, 4, 5, vm, vl, 0, lone)
        strip(lean, 4, 5, 0.0, 0.0, 0, lone)
    return full, lean


def without_corners(walks, runs, reach):
    """walks without the curb returns that start or end at a median half's end (reach m): its nose is drawn here."""
    ends = [np.asarray(r["pts"], np.float64)[e, :2] for r in runs if r.get("slab") for e in (0, -1)]
    if not ON or not ends:
        return walks
    E = np.asarray(ends)

    def near(wk):
        arc = np.asarray(wk["corner"]["arc"], np.float64)
        return len(arc) >= 2 and any(float(dnp.hypot(*(E - arc[e, :2]).T).min()) < reach for e in (0, -1))
    return [wk for wk in walks if "corner" not in wk or not near(wk)]
