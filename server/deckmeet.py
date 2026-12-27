"""A road tile's bridge decks taken up where the tiles beside it, already shown, end.

Two tiles of one bridge are built apart, seconds from each other, and what is known of the bridge changes in between (its
lidar arrives, a cell's plans): each had the whole bridge right for what it knew, and at their border the deck went on
0.7-1.9 m higher, an open slab end hit at 60-90 mph (I-64 in Hampton Roads, 2026-12-27, seven times in three drives).
A tile built beside shown ones starts at the heights they end at and eases to its own over ease_m, so there is no step
whatever each knew. A deck's end on the ground is never moved: the ease is done before it."""
import math

import numpy as np

import dnp

TOL_M = 0.03            # m two tiles' decks may lie apart and be left as they are
NEAR_M = 1.0            # m between the two tiles' crossings of their border to be one line's
MOST_M = 25.0           # m more apart: not the same deck
EASE_M = 90.0           # m of ease for a metre of difference, with its root (v^2 / r stays about 1.5 m/s^2 at 45 m/s)
EASE_MIN_M, EASE_MAX_M = 8.0, 200.0
JOIN_M = 0.05           # m: two lines' ends this near are one joint


def ease_m(d):
    return min(EASE_MAX_M, max(EASE_MIN_M, EASE_M * math.sqrt(abs(float(d)))))


def crossings(quad, lines):
    """[(line, arc m, x, y, z)] where lines [(xy, z)] cross the tile's border (quad (4, 2))."""
    out = []
    quad = np.asarray(quad, np.float64)
    for n, (xy, z) in enumerate(lines):
        p, z = np.asarray(xy, np.float64)[:, :2], np.asarray(z, np.float64)
        d = np.diff(p, axis=0)
        s = np.r_[0.0, np.cumsum(dnp.hypot(d[:, 0], d[:, 1]))]
        for k in range(4):
            a, e = quad[k], quad[(k + 1) % 4] - quad[k]
            den = d[:, 0] * e[1] - d[:, 1] * e[0]
            w = a - p[:-1]
            with np.errstate(divide="ignore", invalid="ignore"):
                t = (w[:, 0] * e[1] - w[:, 1] * e[0]) / den
                u = (w[:, 0] * d[:, 1] - w[:, 1] * d[:, 0]) / den
            for i in np.flatnonzero((t >= 0) & (t < 1) & (u >= 0) & (u < 1)):
                q = p[i] + t[i] * d[i]
                out.append((n, float(s[i] + t[i] * (s[i + 1] - s[i])), float(q[0]), float(q[1]),
                            float(z[i] + t[i] * (z[i + 1] - z[i]))))
    return out


def _inside(quad, p):
    q = np.asarray(quad, np.float64)
    e = np.roll(q, -1, axis=0) - q
    c = e[:, 0] * (p[1] - q[:, 1]) - e[:, 1] * (p[0] - q[:, 0])
    return bool((c >= 0).all() or (c <= 0).all())


def offsets(quad, lines, meets):
    """(dz per line [(k,)], [(x, y, z)] the lines' heights at the tile's border with them, is any moved): meets
    [(x, y, z)]: the shown neighbours' decks at the border."""
    cr = crossings(quad, lines)
    dz = [np.zeros(len(xy)) for xy, _z in lines]
    want = []                   # (crossing, m it is moved by)
    for c in cr:
        near = [m[2] - c[4] for m in meets or () if math.hypot(m[0] - c[2], m[1] - c[3]) <= NEAR_M]
        d = min(near, key=abs) if near else None
        want.append(d if d is not None and abs(d) <= MOST_M else None)
    if not any(d is not None and abs(d) > TOL_M for d in want):
        return dz, [c[2:5] for c in cr], False
    P = [np.asarray(xy, np.float64)[:, :2] for xy, _z in lines]
    S = [np.r_[0.0, np.cumsum(dnp.hypot(np.diff(p[:, 0]), np.diff(p[:, 1])))] for p in P]
    ends = [(n, e, P[n][e]) for n in range(len(P)) for e in (0, -1)]
    joined = {(n, e): [(m, f) for m, f, q in ends if (m, f) != (n, e) and math.hypot(*(q - p)) <= JOIN_M]
              for n, e, p in ends}

    def reach(c):
        """{line: m from crossing c to its points along the decks joined to it}, 0 on the far side of the border."""
        n, at = c[0], c[1]
        inner = _point(P[n], S[n], min(at + 0.5, S[n][-1]))
        up = _inside(quad, inner)                       # (the tile lies toward the line's end)
        got = {n: np.maximum(S[n] - at if up else at - S[n], 0.0)}
        todo = [(n, 0), (n, -1)]
        while todo:
            m, e = todo.pop()
            for k, f in joined[m, e]:
                if k not in got:
                    got[k] = got[m][e] + (S[k] if f == 0 else S[k][-1] - S[k])
                    todo.append((k, -1 if f == 0 else 0))
        return got
    far = [reach(c) for c in cr]
    z_at = [c[4] for c in cr]
    for i, c in enumerate(cr):
        d = want[i]
        if d is None or abs(d) <= TOL_M:
            continue
        L = ease_m(d)
        for j, o in enumerate(cr):          # (another border whose neighbour is shown: done before it)
            if j != i and want[j] is not None and o[0] in far[i]:
                r = float(dnp.interp(np.array([o[1]]), S[o[0]], far[i][o[0]])[0])
                if r > 0.0:
                    L = min(L, r)
        for n, e, p in ends:                # (an end on the ground: it stays)
            if not joined[n, e] and n in far[i] and _inside(quad, p):
                L = min(L, float(far[i][n][e]))
        if L < EASE_MIN_M:
            continue
        for n, r in far[i].items():
            u = np.minimum(r / L, 1.0)
            dz[n] = dz[n] + d * (1.0 - u * u * (3.0 - 2.0 * u))
        for j, o in enumerate(cr):
            if o[0] in far[i]:
                u = min(1.0, float(dnp.interp(np.array([o[1]]), S[o[0]], far[i][o[0]])[0]) / L)
                z_at[j] += d * (1.0 - u * u * (3.0 - 2.0 * u))
    return dz, [(c[2], c[3], z) for c, z in zip(cr, z_at)], True


def _point(p, s, at):
    return np.array([float(dnp.interp(np.array([at]), s, p[:, 0])[0]), float(dnp.interp(np.array([at]), s, p[:, 1])[0])])


def _key(xy):
    return len(xy), *(round(float(v), 3) for v in (*xy[0][:2], *xy[-1][:2]))


def view_of(view, quad, cells, meets):
    """(roads.ChainView view with its decks eased to meets [(x, y, z)], or view itself where they meet already;
    [(x, y, z)] its decks at the tile's border; is it eased). quad, meets: in view's frame."""
    import roads
    quad = np.asarray(quad, np.float64)
    box = (*(quad.min(0) - 10.0).tolist(), *(quad.max(0) + 10.0).tolist())
    lines = [(p[2], p[3]) for p in view.parts(cells, box) if len(p[2]) >= 2 and np.isfinite(p[3]).all()]
    dz, edges, met = offsets(quad, lines, meets)
    if not met:
        return view, edges, False

    class Eased(roads.ChainView):
        def _map(self, st, got):
            out = []
            for part in super()._map(st, got):
                d = moved.get(_key(part[2])) if len(part[2]) >= 2 else None
                if d is not None:
                    z = part[3]
                    part = (*part[:3], (np.asarray(z, np.float64) + d).view(type(z)), *part[4:])
                out.append(part)
            return out

        def piers_in(self, box):
            return [(*q[:4], q[4] + _lift(q[0], q[1], q[4]), *q[5:]) for q in super().piers_in(box)]

        def beams_in(self, box):
            out = []
            for b in super().beams_in(box):
                a, c = np.array(b[0], np.float64), np.array(b[1], np.float64)
                a[2] += _lift(a[0], a[1], a[2])
                c[2] += _lift(c[0], c[1], c[2])
                out.append((a, c, *b[2:]))
            return out
    moved = {_key(xy): d for (xy, _z), d in zip(lines, dz) if d.any()}
    pts = [np.c_[np.asarray(xy, np.float64)[:, :2], z, d] for (xy, z), d in zip(lines, dz)]
    pts = np.concatenate(pts)

    def _lift(x, y, z):         # (the deck over it or beside it: the nearest line, a storey off counting as far)
        far = dnp.hypot(pts[:, 0] - x, pts[:, 1] - y)
        k = int(np.argmin(far + 2.0 * np.abs(pts[:, 2] - z)))
        return float(pts[k, 3]) if far[k] <= 30.0 else 0.0
    got = object.__new__(Eased)
    got.__dict__.update(view.__dict__)
    return got, edges, True
