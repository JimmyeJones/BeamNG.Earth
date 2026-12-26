"""A roundabout mapped in pieces drawn as one ring (the play test of 2026-12-23, Westlake VA, 37.1277,-79.7509: "trees in
the middle of it, not 2 lane, and should be a perfect circle").

OpenStreetMap cuts a roundabout at every entry and exit, and each piece carries its own lanes: at Westlake three pieces
of six are taken for two lanes, two of them with "lanes=2" and no oneway (left from a two-way road's reading), so the
ring went 5.7 - 10 - 5.7 m wide round a true circle. Here the pieces that join end to end round one circle (rings) and
differ in their lanes get one lane, and the ring width of the circle all of them lie on, where
- no road meeting the ring brings more than one lane a direction (nobody can enter a second lane), and
- every piece mapped as one-way with its lanes says one: a one-way piece of two lanes is the map's word (Riva del Garda's
  Via Gardesana), so its ring stays, as do turbo and spiral rings and any with a mapped width.
discs: the small North American rings' whole circles, for the trees' clearance (vegetation): the canopy model's trees
there are from before the roundabout, or would stand in the sight lines (NCHRP 672, 9.4: low planting only)."""
import numpy as np

import dmath
import dnp

TREE_FREE_R_M = 25.0        # a ring up to this radius keeps no trees inside
TREE_FREE = ("US", "CA")
FIT_M = 0.15                # the pieces' points within this share of the radius of one circle
R_M = (6.0, 80.0)
TURN_MIN = 0.75             # the share of the circle the pieces go round


def _line(f, i):
    p = [np.asarray(part[0], np.float64)[:, :2] for part in f.parts(i) if part and len(part[0]) >= 2]
    return np.vstack(p) if p else None


def _key(p):
    return (round(float(p[0]), 7), round(float(p[1]), 7))


def _circle(q):
    """(centre, radius) of the circle through points q (n, 2) in metres, least squares; None: no circle."""
    m = q.mean(axis=0)
    d = q - m
    x, y = d[:, 0], d[:, 1]
    A = np.column_stack((2 * x, 2 * y, np.ones(len(d))))
    c, *_ = dnp.lstsq(A, x * x + y * y, rcond=None)
    r2 = float(c[2] + c[0] * c[0] + c[1] * c[1])
    if not r2 > 0.0:
        return None
    r = float(np.sqrt(r2))
    c = np.array([float(c[0]), float(c[1])])
    if not R_M[0] <= r <= R_M[1] or float(np.abs(dnp.hypot(*(d - c).T) - r).max()) > FIT_M * r:
        return None
    return m + c, r


def rings(f):
    """[(pieces, (lon, lat) of the middle, radius m, {the points' keys})] of layer f's roundabouts, kept on it."""
    got = f.__dict__.get("_even_rings")
    if got is not None:
        return got
    import roads
    out = []
    if f.attrs.get("osm_junction") is not None:
        lines = {i: _line(f, i) for i in range(len(f)) if roads.is_ring(f, i)}
        lines = {i: p for i, p in lines.items() if p is not None}
        group = {i: i for i in lines}

        def find(i):
            while group[i] != i:
                i = group[i]
            return i
        at = {}
        for i, p in lines.items():
            for e in (p[0], p[-1]):
                j = at.setdefault(_key(e), i)
                a, b = find(i), find(j)
                if a != b:
                    group[max(a, b)] = min(a, b)
        sets = {}
        for i in lines:
            sets.setdefault(find(i), []).append(i)
        for ids in sets.values():
            ll = np.vstack([lines[i] for i in ids])
            k = np.array([111320.0 * dmath.cos(np.radians(float(ll[0, 1]))), 110574.0])
            fit = _circle((ll - ll[0]) * k)
            if fit is None:
                continue
            c, r = fit
            n = sum(float(dnp.hypot(*(np.diff(lines[i], axis=0) * k).T).sum()) for i in ids)
            if n < TURN_MIN * 2 * np.pi * r:
                continue
            m = ll[0] + c / k
            out.append((ids, (float(m[0]), float(m[1])), r, {_key(p) for p in ll}))
    f.__dict__["_even_rings"] = out
    return out


def adjust_specs(f, specs):
    """specs (roads.road_specs' list) with each roundabout's pieces of one lane count and width (a new list), or specs."""
    got = rings(f)
    if not got:
        return specs
    import mapgeom
    import roads
    ends = {}
    line = np.asarray(f.kind) == mapgeom.LINE
    keys = set().union(*(q[3] for q in got))
    for i in np.flatnonzero(line):
        i = int(i)
        if specs[i] is None or roads.is_ring(f, i) or specs[i].kind not in roads.BUILT:
            continue
        p = _line(f, i)
        for e in ((p[0], p[-1]) if p is not None else ()):
            if _key(e) in keys:
                ends.setdefault(_key(e), []).append(i)
    out = list(specs)
    mapped = f.attrs.get("osm_lanes")
    for ids, _m, r, pts in got:
        sp = [specs[i] for i in ids]
        if any(s is None for s in sp) or any(roads.mapped_rule_width(f, i) is not None
                                             or roads.mapped_osm_width(f, i, *roads.OSM_WIDTH_M) is not None for i in ids):
            continue
        lanes = {int(s.lanes or 1) for s in sp}
        meet = [specs[j] for k in pts for j in ends.get(k, ())]
        brings = max([int(s.lanes or 1) if s.oneway else (int(s.lanes or 2) + 1) // 2 for s in meet], default=0)
        one = brings == 1
        said = {int(mapped[i]) for i, s in zip(ids, sp) if s.dir and mapped is not None and mapped[i] > 0}
        if not one or len(lanes) == 1 or said != {1}:
            continue
        w = roads.ring_width(1, r)
        for i in ids:
            out[i] = out[i]._replace(lanes=1, width=w)
    return out


def discs(f):
    """[((lon, lat), radius)] of the rings whose inside keeps no trees."""
    small = [(m, r) for _ids, m, r, _p in rings(f) if r <= TREE_FREE_R_M]
    if not small:
        return []
    import countrybounds
    cb = countrybounds.bundled()
    if isinstance(cb, countrybounds.Absent):    # (the border data not there yet: these trees are not kept)
        import revisit
        revisit.fault(here=True)
        return []
    return [(m, r) for m, r in small if str(cb.at(m[1], m[0]) or "").upper() in TREE_FREE]
