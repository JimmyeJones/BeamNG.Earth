#!/usr/bin/env python3
"""floorholes.py SCAN.pkl [SCAN.pkl ...] [--before SCAN.pkl] [--min M2]: holes in the floors of tunnels and in the ground cut
for them, in places recorded with tools/roadhits.py --dump. No game, no server: only what is in the recording.

roadhits.py drives lanes 1.5 m apart; a slot beside them, or one narrower than a car, is not on its way. Here every
CELL_M of the area is looked at:

  lane      a tunnel's carriageway with no surface within BELOW_M under its floor (or ABOVE_M over it), and a ground
            road's where the terrain is cut away
  ground    a cut terrain square with no surface at all under it: one looks, or falls, out of the world

One line a hole (cells that touch): kind, m2, lat,lon, road. --before: a recording of the same place without a change
(BNE_TUBE_JOINS=off); only what is no hole in it is listed. Exit status 1 with a hole left to list."""
import argparse
import math
import pickle
import sys

import numpy as np

CELL_M = 0.25
BELOW_M = 2.0           # m under a road's floor another surface is taken for its floor (a step, not a hole)
ABOVE_M = 1.0           # ... or over it (more: the ceiling of a tube below)
BANK_M = 2.5            # ... the terrain: a bank in the lane is roadhits.py's to say
SLACK_M = 0.5           # --before: a floor this near those limits was none either (a step that grew by a few cm)
EDGE_M = 0.1            # m inside the drawn carriageway's edge
MIN_M2 = 0.15           # smaller: a crack between two meshes' rounded corners


def surfaces(tris, want, x0, y0):
    """(cell, z) of every surface of tris (n, 3, 3) over the wanted cells (want [iy, ix] bool; CELL_M, from x0, y0),
    sorted by cell. Pure."""
    ny, nx = want.shape
    lo = np.floor((tris[:, :, :2].min(1) - (x0, y0)) / CELL_M - 0.5).astype(int)
    hi = np.ceil((tris[:, :, :2].max(1) - (x0, y0)) / CELL_M - 0.5).astype(int)
    seen = np.pad(want, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    lo, hi = np.maximum(lo, 0), np.minimum(hi, (nx - 1, ny - 1))
    ok = (lo <= hi).all(1)
    ix0, iy0, ix1, iy1 = lo[:, 0].clip(0, nx), lo[:, 1].clip(0, ny), (hi[:, 0] + 1).clip(0, nx), (hi[:, 1] + 1).clip(0, ny)
    ok &= seen[iy1, ix1] - seen[iy0, ix1] - seen[iy1, ix0] + seen[iy0, ix0] > 0
    cells, zs = [np.zeros(0, np.int64)], [np.zeros(0)]
    for k in np.flatnonzero(ok):
        a, b, c = tris[k]
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-9:
            continue                    # (upright: no floor)
        iy, ix = np.nonzero(want[iy0[k]:iy1[k], ix0[k]:ix1[k]])
        iy, ix = iy + iy0[k], ix + ix0[k]
        px, py = x0 + (ix + 0.5) * CELL_M - c[0], y0 + (iy + 0.5) * CELL_M - c[1]
        u = ((b[1] - c[1]) * px + (c[0] - b[0]) * py) / d
        v = ((c[1] - a[1]) * px + (a[0] - c[0]) * py) / d
        on = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        cells.append(iy[on] * nx + ix[on])
        zs.append(u[on] * a[2] + v[on] * b[2] + (1 - u[on] - v[on]) * c[2])
    cells, zs = np.concatenate(cells), np.concatenate(zs)
    k = np.lexsort((zs, cells))
    return cells[k], zs[k]


def between(cells, zs, at, lo, hi):
    """Whether a surface lies from lo to hi (k,) over each cell at (k,) of the sorted (cells, zs). Pure."""
    out = np.zeros(len(at), bool)
    i, j = np.searchsorted(cells, at), np.searchsorted(cells, at, "right")
    for n in range(int((j - i).max()) if len(at) else 0):
        k = np.flatnonzero(i + n < j)
        z = zs[i[k] + n]
        out[k] |= (z >= lo[k]) & (z <= hi[k])
    return out


def carriageway(road, shape, x0, y0):
    """(cells (k,), the road's height there (k,)) of a recorded road's carriageway. Pure."""
    xy, z, half = np.asarray(road["xy"], float), np.asarray(road["z"], float), np.asarray(road["half"], float)
    shift = np.asarray(road.get("shift", np.zeros(len(z))), float)
    ny, nx = shape
    best = {}
    for i in range(len(xy) - 1):
        d = xy[i + 1] - xy[i]
        L = math.hypot(*d)
        if L < 1e-6 or not np.isfinite([z[i], z[i + 1]]).all():
            continue
        d /= L
        r = max(half[i], half[i + 1]) + abs(shift[i]) + CELL_M
        lo = np.floor((np.minimum(xy[i], xy[i + 1]) - r - (x0, y0)) / CELL_M).astype(int).clip(0, (nx, ny))
        hi = np.ceil((np.maximum(xy[i], xy[i + 1]) + r - (x0, y0)) / CELL_M).astype(int).clip(0, (nx, ny))
        if (hi <= lo).any():
            continue
        ix, iy = (v.ravel() for v in np.meshgrid(np.arange(lo[0], hi[0]), np.arange(lo[1], hi[1])))
        q = np.c_[x0 + (ix + 0.5) * CELL_M, y0 + (iy + 0.5) * CELL_M] - xy[i]
        s, o = (q * d).sum(1), -q[:, 0] * d[1] + q[:, 1] * d[0]
        f = s / L
        w = half[i] + f * (half[i + 1] - half[i]) - EDGE_M
        on = (f >= 0) & (f <= 1) & (np.abs(o - shift[i]) <= w)
        for c, zz in zip((iy[on] * nx + ix[on]).tolist(), (z[i] + f[on] * (z[i + 1] - z[i])).tolist()):
            best.setdefault(c, zz)
    return np.fromiter(best.keys(), np.int64, len(best)), np.fromiter(best.values(), float, len(best))


def groups(at, nx):
    """The cells at (k,) in lists of those that touch. Pure."""
    left, out = set(at.tolist()), []
    while left:
        todo, got = [left.pop()], []
        while todo:
            c = todo.pop()
            got.append(c)
            for q in (c - 1, c + 1, c - nx, c + nx, c - nx - 1, c - nx + 1, c + nx - 1, c + nx + 1):
                if q in left:
                    left.remove(q)
                    todo.append(q)
        out.append(got)
    return out


def holes(scan, least=MIN_M2, before=None):
    """[(kind, m2, x, y, road id)] of a recording (roadhits.py --dump); before: open_cells() of one of the same place, those
    cells (and the ones that touch them) left out. Pure."""
    found, nx, x0, y0 = open_cells(scan)
    out = []
    for (kind, rid), at in found.items():
        if before is not None:
            had = np.concatenate([a for (k, _r), a in before[0].items() if k == kind] or [np.zeros(0, np.int64)])
            at = at[~np.isin(at, (had[:, None] + np.array([dy * nx + dx for dy in (-1, 0, 1) for dx in (-1, 0, 1)])).ravel())]
        for g in groups(at, nx):
            if len(g) * CELL_M ** 2 >= least:
                g = np.array(g)
                out.append((kind, len(g) * CELL_M ** 2, x0 + (float((g % nx).mean()) + 0.5) * CELL_M,
                            y0 + (float((g // nx).mean()) + 0.5) * CELL_M, rid))
    return sorted(out, key=lambda h: -h[1])


def open_cells(scan, slack=0.0):
    """({(kind, road): its cells (k,) without a floor}, cells in a row, x0, y0) of a recording; slack: m the floor must
    lie nearer than BELOW_M / ABOVE_M. Pure."""
    xs, ys, gz, cut = (np.asarray(v) for v in scan["terrain"][:4])
    step = float(xs[1] - xs[0])
    per = int(round(step / CELL_M))
    x0, y0 = float(xs[0]), float(ys[0])
    m = min(gz.shape[0] - 1, cut.shape[0]), min(gz.shape[1] - 1, cut.shape[1])
    cut = cut[:m[0], :m[1]].astype(bool)
    shape = m[0] * per, m[1] * per
    nx = shape[1]
    fine = cut.repeat(per, 0).repeat(per, 1)
    lanes, want = [], fine.copy()
    for r in scan["roads"]:
        if r["kind"] not in ("tunnel", "ground"):
            continue
        at, z = carriageway(r, shape, x0, y0)
        if r["kind"] == "ground":           # (elsewhere it is the terrain itself)
            k = fine.ravel()[at]
            at, z = at[k], z[k]
        if len(at):
            lanes.append((r, at, z))
            want.ravel()[at] = True
    tris = np.asarray(scan["tris"], float)
    what = np.asarray(scan["what"]).astype(str)
    cells, zs = surfaces(tris[what != "terrain"], want, x0, y0)

    def ground(at):
        iy, ix = at // nx, at % nx
        j, i = iy // per, ix // per
        fy, fx = (iy % per + 0.5) / per, (ix % per + 0.5) / per
        z = (gz[j, i] * (1 - fx) + gz[j, i + 1] * fx) * (1 - fy) + (gz[j + 1, i] * (1 - fx) + gz[j + 1, i + 1] * fx) * fy
        return np.where(cut[j, i], np.nan, z)

    out = {}
    for r, at, z in lanes:
        g = ground(at)
        ok = between(cells, zs, at, z - BELOW_M + slack, z + ABOVE_M - slack) | (g >= z - BELOW_M + slack) & (g <= z + BANK_M)
        key = "lane", f"{r['kind']} {r['id']}"
        out[key] = np.union1d(out.get(key, np.zeros(0, np.int64)), at[~ok])
    at = np.flatnonzero(fine.ravel())
    top = np.maximum(np.maximum(gz[:-1, :-1], gz[1:, 1:]), np.maximum(gz[1:, :-1], gz[:-1, 1:]))[:m[0], :m[1]]
    ok = between(cells, zs, at, np.full(len(at), -np.inf), top[(at // nx) // per, (at % nx) // per] + 0.5)
    out["ground", ""] = at[~ok]
    return out, nx, x0, y0


def latlon(scan, x, y):
    f = math.radians(scan["lat"])
    return (scan["lat"] + y / (111132.95 - 559.85 * math.cos(2 * f)),
            scan["lon"] + x / (111412.84 * math.cos(f) - 93.5 * math.cos(3 * f)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scans", nargs="+")
    ap.add_argument("--before")
    ap.add_argument("--min", type=float, default=MIN_M2)
    args = ap.parse_args()

    def load(p):
        with open(p, "rb") as f:
            return pickle.load(f)           # (our own recordings only)
    old = open_cells(load(args.before), SLACK_M) if args.before else None
    left = 0
    for p in args.scans:
        scan = load(p)
        if old and open_cells(scan)[1:] != old[1:]:
            ap.error(f"{p}: not the same area as --before")
        got = holes(scan, args.min, old)
        print(f"{p}: {len(got)} holes{' that were none before' if old else ''}, {sum(h[1] for h in got):.1f} m2")
        for kind, m2, x, y, rid in got:
            print("  %-6s %6.2f m2  %.6f,%.6f  %s" % (kind, m2, *latlon(scan, x, y), rid))
        left += len(got)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
