"""The centre line of a two-way road that splits into a divided one's two sides (bug 55, the testers of 2026-12-26: "the
change of road type is not smooth"; Old Franklin Turnpike in Rocky Mount VA, 37.0082, -79.8749).

Every road's lines stop where another road lies, and at a split the three lie on each other: the double line ended 5 m
before the joint and the sides' inner lines began 20 m after it, at the median. Here each side's inner line runs on, over
the joint, to its half of the double line. Pure but for earthfast's interpolation (dnp)."""
import math

import numpy as np

import dmath
import dnp

JOIN_M = 0.3            # m two roads' ends lie apart at most at one joint
TURN_DEG = 35.0         # between the two-way road and each side there
MINOR = ("service", "track", "unknown")     # what else may join there: the centre line runs past it
REACH_M = 60.0          # m from the joint the lines are looked for
HALF_GAP_M = 0.1        # m from the middle of a double centre line to each of its lines
STEP_M = 0.5
OVER_M = 2.5            # m a new line runs over the end of each line it joins (cut_outside's points are 2 m apart)


def _away(pts, end):
    """pts (k, >= 2) from its end (0 or -1) on, for REACH_M, a point every STEP_M."""
    p = np.asarray(pts, np.float64)[::1 if end == 0 else -1]
    s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(p[:, :2], axis=0).T))]
    at = np.arange(0.0, min(float(s[-1]), REACH_M), STEP_M)
    return np.stack([dnp.interp(at, s, p[:, k]) for k in range(p.shape[1])], 1)


def _off(p, line):
    """(n,) m from each point p (n, 2) to the line (k, 2)."""
    a, d = line[:-1], np.diff(line, axis=0)
    v = p[:, None] - a[None]
    t = np.clip((v * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-12)[None], 0.0, 1.0)
    r = v - d[None] * t[:, :, None]
    return np.sqrt((r * r).sum(2).min(1))


def _heading(p):
    k = min(len(p) - 1, int(10.0 / STEP_M))
    d = p[k, :2] - p[0, :2]
    return d / max(float(dnp.hypot(*d)), 1e-9)


def splits(roads):
    """[{"two": (fid, end), "sides": ((fid, end), (fid, end))}] of roads [(fid, spec, pts, lon)]: where a two-way road goes
    on as two one-way roads of its class, one each way; end: 0 or -1, the road's end there."""
    at = {}
    for n, (_fid, _sp, pts, _lon) in enumerate(roads):
        if len(pts) >= 2:
            for e in (0, -1):
                at.setdefault((math.floor(pts[e][0]), math.floor(pts[e][1])), []).append((n, e))
    out = []
    for n, (fid, sp, pts, _lon) in enumerate(roads):
        if len(pts) < 2 or sp.oneway or sp.link:
            continue
        for e in (0, -1):
            x, y = float(pts[e][0]), float(pts[e][1])
            cx, cy = math.floor(x), math.floor(y)
            here = [(m, f) for gx in (cx - 1, cx, cx + 1) for gy in (cy - 1, cy, cy + 1) for m, f in at.get((gx, gy), ())
                    if (m, f) != (n, e) and math.hypot(roads[m][2][f][0] - x, roads[m][2][f][1] - y) <= JOIN_M]
            sides = [(m, f) for m, f in here if roads[m][1].cls not in MINOR]
            if len(sides) != 2 or sides[0][1] == sides[1][1] or any(
                    not roads[m][1].oneway or roads[m][1].link or roads[m][1].cls != sp.cls for m, _ in sides):
                continue
            u = _heading(_away(pts, e))
            if any(float((u * _heading(_away(roads[m][2], f))).sum()) > -dmath.cos(math.radians(TURN_DEG)) for m, f in sides):
                continue
            out.append({"two": (fid, e), "sides": tuple((roads[m][0], f) for m, f in sides)})
    return out


def inner_side(line, other):
    """+1 / -1: the side of the road line (from its joint: _away's) the road other lies on, its left or right as walked
    from the joint."""
    k = len(line) - 1
    p, d = line[k, :2], line[k, :2] - line[k - 1, :2]
    v = other[-1, :2] - p
    return 1 if d[0] * v[1] - d[1] * v[0] > 0 else -1


def joined(two, side, other, inner, left, margin):
    """(k, 3) the line from the two-way road's centre line to where the side's inner line goes on, or None (no gap).
    two, side, other: ((k, 3) the road's line from the joint on: _away's, its half width); inner: the side's inner line,
    the same way; left: its half of the double line is the left one, walked towards the sides; margin: m clear of a road
    its lines stop. It lies over the ends of both for OVER_M (they stop at a point of their own)."""
    end = _off(two[0][:, :2], side[0][:, :2]) > side[1] + margin
    end &= _off(two[0][:, :2], other[0][:, :2]) > other[1] + margin
    go = _off(inner[:, :2], other[0][:, :2]) > other[1] + margin
    if not end.any() or not go.any() or go[0]:
        return None
    a, b, k = int(np.argmax(end)), int(np.argmax(go)), int(OVER_M / STEP_M)
    first, last = two[0][a:a + k + 1][::-1].copy(), inner[b:b + k + 1]
    if len(first) < 2 or len(last) < 2:
        return None
    u = first[-1, :2] - first[0, :2]
    u = u / max(float(dnp.hypot(*u)), 1e-9)
    first[:, :2] += np.array([-u[1], u[0]]) * (HALF_GAP_M if left else -HALF_GAP_M)
    return np.concatenate((first, last))


def lines(roads, edges, centred, margin):
    """[(look, w, (k, 3))] the new lines of roads. edges: {(fid, side): (look, w, line)} the roads' edge lines, side +1 left
    / -1 right of the road's own direction; centred: the fids with a centre line."""
    by = {fid: (sp, pts) for fid, sp, pts, _ in roads}
    out = []
    for s in splits(roads):
        fid, e = s["two"]
        if fid not in centred:
            continue
        two = (_away(by[fid][1], e), by[fid][0].width / 2)
        legs = [(f, end, _away(by[f][1], end), by[f][0].width / 2) for f, end in s["sides"]]
        if min(len(two[0]), len(legs[0][2]), len(legs[1][2])) < 4:
            continue
        for (f, end, line, hw), (_g, _e, other, ohw) in (legs, legs[::-1]):
            n = min(len(line), len(other))
            to = inner_side(line[:n], other[:n])
            got = edges.get((f, to if end == 0 else -to))
            if got is None:
                continue
            run = joined(two, (line, hw), (other, ohw), _away(got[2], end), to < 0, margin)
            if run is not None:
                out.append((got[0], got[1], run))
    return out
