"""Road and deck heights over whole drives, one rule set against another: run it before every change of PLANS_FORMAT.

    python tools/height_sweep.py run CACHE OUT.npz (--drive DMG10HZ.txt | --at "lat,lon,radius_m;...") [--budget S]
                                                [--first-visit]
    python tools/height_sweep.py compare NEW.npz OLD.npz [--over M]
    python tools/height_sweep.py bends FILE.npz [--mph 105] [--worst N]
    python tools/height_sweep.py kerbs FILE.npz [--step 0.15] [--worst N]

run (a switch in the environment, BNE_FAST_MEASURED=off, gives the other side): on every road tile a drive's log passes,
each ground road's graded height every 6 m, each deck's height every 4 m with what the lidar measured there, and the
line over each end of a motorway's or trunk's deck, 60 m either way. --first-visit: every cell planned and built without
its lidar, as a server run does that has not fetched it yet (most of a first drive: 129 of 130 cells near Baltimore);
the lidar is still what it is measured against. compare: the places that moved, the elevation data
or the lidar beside them. bends: the vertical acceleration at those ends. kerbs:
decks running side by side, edge to edge or overlapping in plan, whose heights differ by a step. It reads and fills CACHE as the server does:
never give it a cache a server is using. One process; Baltimore's 60 tiles take 2 minutes."""
import argparse
import logging
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))
ROAD_M, DECK_M, END_M, G105 = 6.0, 4.0, 60.0, 0.44704
FAST = ("motorway", "trunk")


def tile(la, lo):
    return (int((lo + 180) / 360 * 2 ** 17),
            int((1 - np.arcsinh(np.tan(np.radians(la))) / np.pi) / 2 * 2 ** 17))


def tiles_of(args):
    if args.drive:
        rows = [ln.split() for ln in open(args.drive)]
        return list(dict.fromkeys(tile(float(r[2]), float(r[3])) for r in rows if len(r) == 11 and r[0][0].isdigit()))
    out = []
    for w in args.at.split(";"):
        la, lo, r = map(float, w.split(","))
        d = r / 111320.0
        x0, y1 = tile(la - d, lo - d * 1.2)
        x1, y0 = tile(la + d, lo + d * 1.2)
        out += [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    return list(dict.fromkeys(out))


def along(xy, step, most=None):
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    at = np.arange(0.0, (s[-1] if most is None else min(s[-1], most)) + 1e-6, step)
    return at, np.c_[np.interp(at, s, xy[:, 0]), np.interp(at, s, xy[:, 1])], s


def over_end(xy, z, lines, height):
    """(heights every DECK_M from END_M on the deck to END_M on the road that goes straightest on from its first point,
    those points) or None: no road goes on there."""
    p, s = xy[0], np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
    w = (xy[1] - p) / max(float(np.hypot(*(xy[1] - p))), 1e-9)
    best = None
    for ln in lines:
        for q in (ln, ln[::-1]):
            if np.hypot(*(q[0] - p)) < 2.5:
                u = (q[1] - q[0]) / max(float(np.hypot(*(q[1] - q[0]))), 1e-9)
                if best is None or float(u @ w) < best[0]:
                    best = float(u @ w), q
    if best is None or best[0] > -0.8:
        return None
    _at, on, _s = along(best[1], DECK_M, END_M)
    d = np.arange(DECK_M, min(END_M, s[-1]) + 1e-6, DECK_M)
    h = np.full(2 * int(END_M / DECK_M) + 1, np.nan)
    k = int(END_M / DECK_M)
    h[k - len(d):k] = np.interp(d, s, z)[::-1]
    h[k:k + len(on)] = height(on)
    p = np.full((len(h), 2), np.nan)
    p[k - len(d):k] = np.c_[np.interp(d, s, xy[:, 0]), np.interp(d, s, xy[:, 1])][::-1]
    p[k:k + len(on)] = on
    return h, p


def without_lidar(roadz):
    """Every question of a build whether its cells have their lidar answered as on a first visit: no, the rule, and a
    fault (roadz.gap_answers' own answer then). -> the provider's observed() as it is, for measuring against."""
    import mapcells
    import revisit
    prov = roadz.PROVIDER
    asked, looking = prov.gap_answers, []

    def gap_answers(keys, src="lidar"):
        if looking or src != "lidar":
            return asked(keys, src)
        out = roadz.GapAnswers()
        for k in keys:
            k = mapcells.CellKey(int(k[0]), int(k[1]), int(k[2]))
            out[k] = None if src in prov.lidar_sources(k) else []
            if out[k] is None:
                revisit.fault(lidar=True)
        return out
    prov.gap_answers = gap_answers

    def look(*a):
        looking.append(1)
        try:
            return prov.observed(*a)
        finally:
            looking.pop()
    return look


def run(args):
    if args.first_visit:
        os.environ["BNE_SWEEP_FIRST_VISIT"] = "1"       # (a key of its own: plans kept with their lidar are not read)
    import blockworker
    import geotiles
    import grading
    import mapcells
    import roads
    import roadz
    blockworker.init(args.cache, False, True, True, True, False, None, logging.ERROR, False, True)
    s, t0, ts = blockworker._s, time.time(), tiles_of(args)
    measured = None if roadz.PROVIDER is None else without_lidar(roadz) if args.first_visit else roadz.PROVIDER.observed
    ground, gid, deck, did, ends, told, eid, seen, n, bad = [], [], [], [], [], [], [], set(), 0, 0
    for gx, gy in ts:
        if time.time() - t0 > args.budget:
            break
        try:
            f = geotiles.frame(gx, gy)
            g = blockworker._frame_grader(f)

            def height(la, lo):
                return np.asarray(g.apply(la, lo, blockworker.ground(f, la, lo, s.dem.sample(la, lo, 15)),
                                          grading.ROAD_LIFT), np.float64)

            def height_xy(p):
                la, lo, _ = f.enu_to_geodetic(p[:, 0], p[:, 1], 0.0)
                return height(np.asarray(la), np.asarray(lo)) - (p ** 2).sum(1) / 1.2742e7
            q = np.asarray(geotiles.quad(f, gx, gy), np.float64)
            la, lo, _ = f.enu_to_geodetic(q[:, 0], q[:, 1], 0.0)
            la, lo = np.asarray(la), np.asarray(lo)
            pts, names, lines, feats = [], [], [], []
            for c in mapcells.cells_for_bbox(la.min(), lo.min(), la.max(), lo.max()):
                ft = s.md.cell(c, layers=("roads",), kind="demand").layers.get("roads")
                feats.append(ft)
                sp = roads.road_specs(ft, None, None)
                for i in range(len(ft)):
                    if sp[i] is None or sp[i].width < 4:
                        continue
                    for r in roads.ground_parts(ft, i):
                        r = np.asarray(r, np.float64)
                        x, y, _ = f.geodetic_to_enu(r[:, 1], r[:, 0], 0.0)
                        xy = np.c_[x, y]
                        lines.append(xy)
                        at, _p, arc = along(xy, ROAD_M)
                        a, o = np.interp(at, arc, r[:, 1]), np.interp(at, arc, r[:, 0])
                        m = (a >= la.min()) & (a < la.max()) & (o >= lo.min()) & (o < lo.max())
                        if m.any():
                            pts.append(np.c_[a[m], o[m]])
                            names += ["%s %s" % (str(ft.ids[i])[:8], sp[i].cls)] * int(m.sum())
            if pts:
                p = np.vstack(pts)
                ground.append(np.c_[p, height(p[:, 0], p[:, 1]), np.asarray(s.dem.sample(p[:, 0], p[:, 1], 15), np.float64)])
                gid += names
            el = lambda u, v: height(np.asarray(u), np.asarray(v))  # noqa: E731
            box = (*q.min(0), *q.max(0))
            for part in blockworker._bridges(None, f, el).parts(feats, box):
                xy, z = np.asarray(part[2], np.float64)[:, :2], np.asarray(part[3], np.float64)
                if len(xy) < 2 or part[1].width < 4:
                    continue
                la1, lo1, _ = f.enu_to_geodetic(xy[[0, -1], 0], xy[[0, -1], 1], 0.0)
                name = "%s %s" % (str(part[0])[:8], part[1].cls)
                key = (name, round(float(la1[0]), 6), round(float(lo1[0]), 6))
                if key in seen:
                    continue
                seen.add(key)
                at, p, arc = along(xy, DECK_M)
                a, o, _ = f.enu_to_geodetic(p[:, 0], p[:, 1], 0.0)
                lid = measured(f, p, grading.OBS_HALF_M, 1) if measured is not None else None
                up = (p ** 2).sum(1) / 1.2742e7
                deck.append(np.c_[np.asarray(a), np.asarray(o), np.interp(at, arc, z) + up,
                                  np.full(len(p), np.nan) if lid is None else np.asarray(lid, np.float64) + up,
                                  np.full(len(p), part[1].width), np.full(len(p), len(deck))])
                did += [name] * len(p)
                if part[1].cls in FAST:
                    for k, (x_, z_) in enumerate(((xy, z), (xy[::-1], z[::-1]))):
                        got = over_end(x_, z_, lines, height_xy)
                        if got is not None:
                            h, on = got
                            ends.append(np.r_[float(la1[k]), float(lo1[k]), h])
                            # (the same line as measured: the lidar's on the deck, the elevation data's on the road)
                            j, m, t = int(END_M / DECK_M), np.isfinite(on[:, 0]), np.full(len(h), np.nan)
                            on_deck, on_road = m & (np.arange(len(h)) < j), m & (np.arange(len(h)) >= j)
                            if on_deck.sum() > 1 and measured is not None:
                                lid = measured(f, on[on_deck], grading.OBS_HALF_M, 1)
                                if lid is not None:
                                    t[on_deck] = lid
                            a, o, _ = f.enu_to_geodetic(on[on_road, 0], on[on_road, 1], 0.0)
                            t[on_road] = np.asarray(s.dem.sample(np.asarray(a), np.asarray(o), 15), np.float64) \
                                - (on[on_road] ** 2).sum(1) / 1.2742e7
                            told.append(t)
                            eid.append(name)
            n += 1
        except Exception as e:      # a tile the cache lacks: counted, said, the others go on
            bad += 1
            print("tile", gx, gy, type(e).__name__, str(e)[:120], flush=True)
    wide = 2 + 2 * int(END_M / DECK_M) + 1
    np.savez(args.out, ground=np.vstack(ground or [np.zeros((0, 4))]), gid=np.array(gid), deck=np.vstack(deck or [np.zeros((0, 6))]),
             did=np.array(did), ends=np.vstack(ends or [np.zeros((0, wide))]),
             told=np.vstack(told or [np.zeros((0, wide - 2))]), eid=np.array(eid))
    print("%s: %d of %d tiles, %d failed; %d road points, %d deck points, %d fast deck ends, %.0f s" % (
        args.out, n, len(ts), bad, len(gid), len(did), len(eid), time.time() - t0))


def compare(args):
    a, b = np.load(args.new), np.load(args.old)
    for what, name, side in (("ground", "gid", "data"), ("deck", "did", "lidar")):
        old = {(i, round(r[0], 6), round(r[1], 6)): r for i, r in zip(b[name], b[what])}
        rows = [(i, r, old[i, round(r[0], 6), round(r[1], 6)]) for i, r in zip(a[name], a[what])
                if (i, round(r[0], 6), round(r[1], 6)) in old]
        d = np.array([r[2] - o[2] for _i, r, o in rows])
        print("\n%s: %d points in both (%d new, %d old), moved over 0.3 m: %d, over %g m: %d" % (
            what, len(rows), len(a[name]), len(b[name]), (np.abs(d) > 0.3).sum(), args.over, (np.abs(d) > args.over).sum()))
        if not len(rows):
            continue
        p = np.array([[r[1] * 111320.0 * np.cos(np.radians(r[0])), r[0] * 111320.0] for _i, r, _o in rows])
        used = np.zeros(len(rows), bool)
        for j in np.argsort(-np.abs(d)):
            if abs(d[j]) <= args.over:
                break
            if used[j]:
                continue
            m = (np.hypot(*(p - p[j]).T) < 60.0) & (np.abs(d) > args.over)
            used |= m
            i, r, o = rows[j]
            print("  %.5f,%.5f %+.2f m (%.1f -> %.1f, %s %.1f) %d points: %s" % (
                r[0], r[1], d[j], o[2], r[2], side, r[3], m.sum(), ", ".join(sorted({rows[k][0] for k in np.flatnonzero(m)}))[:150]))


def accel(h, mph):
    """m/s2 at mph over heights h every DECK_M, read over 8 m either way (a car's wheels do not feel less)."""
    c = np.abs(h[4:] - 2 * h[2:-2] + h[:-4]) / (2 * DECK_M) ** 2
    return c * (mph * G105) ** 2


def bends(args):
    f = np.load(args.file)
    worst = []
    for i, r, t in zip(f["eid"], f["ends"], f["told"]):
        c = accel(r[2:], args.mph)
        if np.isfinite(c).any():
            k = int(np.nanargmax(c))
            m = accel(t, args.mph)[max(0, k - 2):k + 3]       # (as measured, within 8 m of the worst place)
            seen = float(np.nanmax(m)) if np.isfinite(m).any() else np.nan
            worst.append((float(c[k]), (k + 2) * DECK_M - END_M, i, r, t, seen))
    worst.sort(key=lambda w: -w[0])
    v = np.array([w[0] for w in worst])
    print("%s: %d fast deck ends at %g mph: over 9.8 m/s2 %d, over 6 %d, over 3 %d; median %.1f" % (
        args.file, len(v), args.mph, (v > 9.8).sum(), (v > 6).sum(), (v > 3).sum(), np.median(v) if len(v) else np.nan))
    for c, at, i, r, t, seen in worst[:args.worst]:
        k = int(END_M / DECK_M)
        print("  %.5f,%.5f %s: %.1f m/s2 at %+.0f m (+: road), as measured there %.1f" % (r[0], r[1], i, c, at, seen))
        for name, h in (("built   ", r[2:]), ("measured", t)):
            print("     %s deck %s | road %s" % (name, " ".join("%.2f" % x for x in h[k - 10:k]),
                                                 " ".join("%.2f" % x for x in h[k:k + 11])))


def kerbs(args):
    f = np.load(args.file)
    d, name = f["deck"], f["did"]
    if not len(d):
        return print("no decks")
    p = np.c_[d[:, 1] * 111320.0 * np.cos(np.radians(d[:, 0].mean())), d[:, 0] * 111320.0]
    parts = [np.flatnonzero(d[:, 5] == k) for k in np.unique(d[:, 5])]
    parts = [q for q in parts if len(q) > 1]
    lo, hi = np.array([p[q].min(0) for q in parts]), np.array([p[q].max(0) for q in parts])
    rows, beside = [], 0
    for i, q in enumerate(parts):
        for j in np.flatnonzero((lo <= hi[i] + 40).all(1) & (hi >= lo[i] - 40).all(1)):
            r = parts[j]
            if i == j:
                continue
            a, e = p[r][:-1], np.diff(p[r], axis=0)
            t = np.clip(((p[q][:, None] - a) * e).sum(2) / np.maximum((e * e).sum(1), 1e-9), 0, 1)
            off = np.hypot(*np.moveaxis(a + t[:, :, None] * e - p[q][:, None], 2, 0))
            k = off.argmin(1)
            n = np.arange(len(q))
            inside = ~((k == 0) & (t[n, k] <= 0) | (k == len(e) - 1) & (t[n, k] >= 1))    # (beside it, not past its end)
            u = np.gradient(p[q], axis=0)
            c = np.abs((u * e[k]).sum(1)) / np.maximum(np.hypot(*u.T) * np.hypot(*e[k].T), 1e-9)
            gap = off[n, k] - (d[q, 4] + d[r[0], 4]) / 2
            z = d[r][k, 2] + t[n, k] * (d[r][k + 1, 2] - d[r][k, 2])
            m = inside & (c > 0.94) & (gap < 1.0) & (np.abs(d[q, 2] - z) < 3.0)     # (more: one deck over the other)
            beside += int(m.sum())
            rows += [(abs(d[q[x], 2] - z[x]), q[x], name[q[x]], name[r[0]], gap[x]) for x in np.flatnonzero(m)
                     if abs(d[q[x], 2] - z[x]) > args.step]
    print("%s: %d deck points beside another deck within 1 m, %d with a step over %g m, %d over 0.5 m" % (
        args.file, beside, len(rows), args.step, sum(r[0] > 0.5 for r in rows)))
    rows.sort(key=lambda r: -r[0])
    used, shown = [], 0
    for h, x, a, b, gap in rows:
        if shown >= args.worst or any(np.hypot(*(p[x] - u)) < 60 for u in used):
            continue
        used.append(p[x])
        shown += 1
        print("  %.5f,%.5f %.2f m between %s and %s, edges %.1f m apart" % (d[x, 0], d[x, 1], h, a, b, gap))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("cache")
    p.add_argument("out")
    w = p.add_mutually_exclusive_group(required=True)
    w.add_argument("--drive")
    w.add_argument("--at")
    p.add_argument("--budget", type=float, default=600.0)
    p.add_argument("--first-visit", action="store_true")
    p = sub.add_parser("compare")
    p.add_argument("new")
    p.add_argument("old")
    p.add_argument("--over", type=float, default=1.0)
    p = sub.add_parser("bends")
    p.add_argument("file")
    p.add_argument("--mph", type=float, default=105.0)
    p.add_argument("--worst", type=int, default=10)
    p = sub.add_parser("kerbs")
    p.add_argument("file")
    p.add_argument("--step", type=float, default=0.15)
    p.add_argument("--worst", type=int, default=10)
    a = ap.parse_args()
    {"run": run, "compare": compare, "bends": bends, "kerbs": kerbs}[a.cmd](a)
