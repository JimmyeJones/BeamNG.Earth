"""Tunnel tubes side by side with too little room between them for a wall and a shoulder each (roads._tunnel_chunks).

A tube is its road, roadmesh.TUNNEL_SHOULDER either side and the wall. Two bores nearer each other than two shoulders had
their walls in each other's room, down to in each other's lanes; tubejoins, made for tunnels that merge, then opened the
one to the other: the Fort McHenry Tunnel's four 14 m bores, 12.6-17 m apart with their floors 1-3 m apart in height, had
no wall between them for 260 m at the east end and a mouth's pillar in a lane (39.26364, -76.56650, bug 304, 2026-12-28).
They run beside each other and never merge: each keeps its wall, at the middle of what lies between the two carriageways.

plan(): each tube's line and width along it with its walls moved in where a neighbour is that near. The rule reads only the
point's own place and the lines round it (a line's end eased off over its distance), so a tube goes on from one section of
a tunnel to the next without a step. Two tunnels that share a junction, or whose carriageways overlap so far that the
wall would stand in painted lanes, merge: tubejoins' as before. Two sections of a twin tube that follow each other are one:
no stub tube of either road between them (its wall stood on the yellow line at 39.26318, -76.56822).

BNE_TUBE_WALLS=off: as before. Pure."""
import os

import numpy as np

import dnp
import tubejoins

ON = os.environ.get("BNE_TUBE_WALLS", "on").strip().lower() not in ("0", "off", "false", "no")

STEP_M = 2.0        # m between the stations of a tube's walls
CLEAR_M = 0.05      # m a wall between two overlapping carriageways (their mapped widths are a guess: 14 m of the Fort
                    # McHenry's for two lanes) keeps from the outermost painted line at least: nearer, the two merge
FACE_M = 0.02       # m a wall stands on its own side of the middle
SPARE_M = 0.25      # m of a road's width taken as free of its lanes where it has no painted lines
EASE = 0.1          # m a wall moves out per m past a neighbour's end
END_M = 1.0         # m past its end a line still counts as beside
LEVEL_M = 7.0       # m between two floors at most for their tubes to be in each other's way


def chains(lines, road):
    """The chain (its lowest member's index) of each line [(k, 3)]: lines of one road (road: its id each) and lines going
    straight on from each other's ends are one tunnel."""
    root = list(range(len(lines)))

    def find(i):
        while root[i] != i:
            i = root[i]
        return i
    first = {}
    for i, r in enumerate(road):
        a, b = find(i), find(first.setdefault(r, i))
        root[max(a, b)] = min(a, b)
    for i, a in enumerate(lines):
        for j in range(i + 1, len(lines)):
            if goes_on(a, lines[j]):
                p, q = find(i), find(j)
                root[max(p, q)] = min(p, q)
    return [find(i) for i in range(len(lines))]


def goes_on(a, b):
    """Has b an end where a has one, leaving it the other way?"""
    if len(a) < 2 or len(b) < 2:
        return False
    for ea in (0, 1):
        for eb in (0, 1):
            if dnp.hypot(*(a[-ea, :2] - b[-eb, :2])) <= tubejoins.NODE_M * 2 and \
                    float((tubejoins._way(a, ea) * tubejoins._way(b, eb)).sum()) < 0.0:
                return True
    return False


def _nearest(p, line):
    """(vector from each point p (n, 2) to the polyline line (k, 3), the height there)."""
    c = max(tubejoins.ONTO_CELLS // max(len(line), 1), 1)       # (long tunnels: a block of points at a time)
    if len(p) > c:
        got = [_nearest(p[s:s + c], line) for s in range(0, len(p), c)]
        return tuple(np.concatenate(v) for v in zip(*got))
    a, d = line[:-1, :2], np.diff(line[:, :2], axis=0)
    t = np.clip(((p[:, None] - a[None]) * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-12), 0.0, 1.0)
    w = a[None] + t[..., None] * d[None] - p[:, None]
    j = (w * w).sum(2).argmin(1)
    i = np.arange(len(p))
    return w[i, j], line[j, 2] + t[i, j] * (line[j + 1, 2] - line[j, 2])


def _edges(p, u, members):
    """(left, right) m from the line's points p (left normal u) to the outer edges of the carriageways members
    [(line (k, 3), width)]."""
    left, right = np.full(len(p), -np.inf), np.full(len(p), -np.inf)
    for line, w in members:
        o = (_nearest(p, line)[0] * u).sum(1)
        left, right = np.maximum(left, o + w / 2), np.maximum(right, w / 2 - o)
    return left, right


def plan(tubes, lines, road, shoulder, junctions=()):
    """(walls, apart). tubes: [{"line" (k, 3), "of": its roads (indices into lines), "force": its walls by its roads' edges
    even with no neighbour near}]; lines: [((k, 3), width, m of it outside its painted lines)] every tunnel part, open
    section and the road out of a mouth round the tubes, road: each one's road id; junctions: sets of lines that meet in
    three ways or more.
    walls: per tube None (as it was) or {"line" (n, 3), "w" (n,), "edge" (n, 2): m from the line to the road's edges, "room"
    (n, 2): m from the road's edge to the middle, inf where none is near}. apart: the pairs of tubes (i < j) that stay
    apart (tubejoins.plan leaves them). """
    chain = chains([ln for ln, _w, _m in lines], road)
    met = {frozenset((chain[a], chain[b])) for js in junctions for a in js for b in js if chain[a] != chain[b]}
    lo = [ln[:, :2].min(0) - w / 2 for ln, w, _m in lines]
    hi = [ln[:, :2].max(0) + w / 2 for ln, w, _m in lines]
    rows, near = [], []
    for t in tubes:
        p, _s = tubejoins._resampled(np.asarray(t["line"], np.float64), STEP_M)
        if len(p) < 2:
            rows.append(None)
            near.append({})
            continue
        u = tubejoins._left(p)
        el, er = _edges(p[:, :2], u, [lines[m][:2] for m in t["of"]])
        rows.append((p, u, el, er))
        own = {chain[m] for m in t["of"]}
        free = min(lines[m][2] for m in t["of"])
        got = {}
        reach = float(max(el.max(), er.max())) + 2 * shoulder + 1.0
        a, b = p[:, :2].min(0) - reach, p[:, :2].max(0) + reach
        for j, (ln, w, spare) in enumerate(lines):
            if chain[j] in own or len(ln) < 2 or (lo[j] > b).any() or (hi[j] < a).any():
                continue
            v, z = _nearest(p[:, :2], ln)
            o = (v * u).sum(1)
            past = np.abs(v[:, 0] * u[:, 1] - v[:, 1] * u[:, 0])
            gap = np.abs(o) - w / 2 - np.where(o > 0.0, el, er)
            on = np.abs(z - p[:, 2]) < LEVEL_M
            # (two tunnels that run into each other: one room, whatever they do elsewhere)
            if (on & (past < END_M) & (gap < -2 * (min(free, spare) - CLEAR_M))).any():
                met.update(frozenset((c, chain[j])) for c in own)
            eased = np.where(on, gap + EASE * np.maximum(past - END_M, 0.0), np.inf)
            # (never beside the tube, only ahead of its points and in its painted lanes: a road that starts on this one's
            # own line, no neighbour. Fort Pitt's mouth was turned 48 degrees and its wall stood 3 m in the lanes for a
            # 3 m service tunnel mapped from the motorway's axis, 9 m over its floor, 40.43746, -80.01380)
            if not (on & (past < END_M)).any() and (eased < -2 * (min(free, spare) - CLEAR_M)).any():
                continue
            got[j] = (eased, o > 0.0)
        near.append(got)
    walls, apart = [], set()
    for n, t in enumerate(tubes):
        if rows[n] is None:
            walls.append(None)
            continue
        p, u, el, er = rows[n]
        own = {chain[m] for m in t["of"]}
        room = np.full((len(p), 2), np.inf)
        for j, (gap, left) in near[n].items():
            if any(frozenset((c, chain[j])) in met for c in own):
                continue
            for k, side in ((0, left), (1, ~left)):
                room[side, k] = np.minimum(room[side, k], gap[side] / 2)
        if not t.get("force") and not (room < shoulder).any():
            walls.append(None)
            continue
        out = np.minimum(room - FACE_M, shoulder)
        wl, wr = el + out[:, 0], er + out[:, 1]
        line = p.copy()
        line[:, :2] += u * ((wl - wr) / 2)[:, None]
        half = (wl + wr) / 2
        walls.append({"line": line, "w": 2 * (half - shoulder),
                      "edge": np.minimum(np.c_[half - out[:, 0], half - out[:, 1]], half[:, None] - 1e-3), "room": room})
    for i in range(len(tubes)):
        for j in range(i + 1, len(tubes)):
            a, b = {chain[m] for m in tubes[i]["of"]}, {chain[m] for m in tubes[j]["of"]}
            if not (a & b) and not any(frozenset((x, y)) in met for x in a for y in b):
                apart.add((i, j))
    return walls, apart


def at(wall, pts, key):
    """wall's values key at the points pts (k, >=2) of its line."""
    line = wall["line"]
    a, d = line[:-1, :2], np.diff(line[:, :2], axis=0)
    out = []
    v = np.asarray(wall[key], np.float64)
    for q in np.asarray(pts, np.float64)[:, :2]:
        t = np.clip(((q - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0.0, 1.0)
        j = int(np.argmin(dnp.sq(a + t[:, None] * d - q).sum(1)))
        out.append(v[j] if t[j] == 0.0 else v[j + 1] if t[j] == 1.0 else v[j] + t[j] * (v[j + 1] - v[j]))
    return np.asarray(out)


def followed_by(twins, parts):
    """{(twin, end 0 | 1): the twin going on from it there} of twins [(i, j, midline, width)], both of whose roads go on as
    the other's two. parts: [(k, 3)]."""
    out = {}
    for a, (i, j, ma, _w) in enumerate(twins):
        for b, (k, m, mb, _v) in enumerate(twins):
            if a == b or len(ma) < 2 or len(mb) < 2:
                continue
            if not ((goes_on(parts[i], parts[k]) and goes_on(parts[j], parts[m]))
                    or (goes_on(parts[i], parts[m]) and goes_on(parts[j], parts[k]))):
                continue
            d = [(float(dnp.hypot(*(np.asarray(ma)[-e, :2] - np.asarray(mb)[-f, :2]))), e, f)
                 for e in (0, 1) for f in (0, 1)]
            out[a, min(d)[1]] = (b, min(d)[2])
    return out
