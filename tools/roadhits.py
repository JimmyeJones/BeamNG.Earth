#!/usr/bin/env python3
"""roadhits.py LAT LON R --cache DIR [--json OUT] [--dump OUT.pkl] [--rise M]: things a car would hit on the roads round a
place, without the game: every ground road, bridge deck and tunnel floor within R m is driven in lanes LANE_M apart, both
ways, on what the game collides with there: the terrain block as built (graded, raised over low arches, the tunnels'
holes cut: blockworker._build) and the road tiles' decks, tunnels, barriers and sidewalks (blockworker._tile_parts).

A hit: between two samples DS_M apart something stands across the car's front RISE_M (--rise) to CAR_H over the ground it
drives on: a wall, a slab's edge, a kerbed island, a terrain point sticking up through the road. A slope is none until
it is a wall. A void: nothing at all under a lane. Hits within CLUSTER_M are one line:

  kind of road, class, id, lat,lon, heading, what it is (mesh / material), its height, how many of the lines LANE_M apart
  over the whole carriageway, shoulders too, and of a deck's lanes as painted and driven by the AI

Buildings and props (poles, trees, signs) are not looked at: tools/bldroadscan.py. A lane is LANE_IN_M inside the drawn
edge at least, so a parapet or kerb along the road is none. A hit is a place to look at, not proof of a fault: a road
that ends at a wall on the map is one too. Exit status 0 whatever it finds.

--dump: the triangles, the terrain and the roads, for a closer look. The scratch cache must not be the player's."""
import argparse
import json
import logging
import math
import os
import pickle
import queue
import sys
import tempfile
import time

LANE_M = 1.5            # m between the lanes driven
LANE_IN_M = 1.2         # m a lane's line stays inside the drawn carriageway's edge (half a car)
DS_M = 0.5              # m between samples along a lane
RISE_M = 0.3            # m over the car's ground: driven over below it
CAR_H = 1.4             # m: a car passes under anything higher
LEAD_M = 4.0            # m a lane starts and ends beyond its road's own ends where another goes straight on
CLUSTER_M = 8.0
CELL_M = 6.0


class Tris:
    """Triangles (n, 3, 3) with their labels, found by plan position. Pure."""

    def __init__(self, tris, what):
        import numpy as np
        self.t, self.what, self.g = np.asarray(tris, float).reshape(-1, 3, 3), what, {}
        lo = np.floor(self.t[:, :, :2].min(1) / CELL_M).astype(int)
        hi = np.floor(self.t[:, :, :2].max(1) / CELL_M).astype(int)
        for k in range(len(self.t)):
            for a in range(lo[k, 0], hi[k, 0] + 1):
                for b in range(lo[k, 1], hi[k, 1] + 1):
                    self.g.setdefault((a, b), []).append(k)
        self.g = {c: np.asarray(v) for c, v in self.g.items()}

    def near(self, x, y):
        return self.g.get((math.floor(x / CELL_M), math.floor(y / CELL_M)), ())

    def tops(self, x, y):
        """[z] of every triangle over / under (x, y)."""
        import numpy as np
        ks = self.near(x, y)
        if not len(ks):
            return np.zeros(0)
        t = self.t[ks]
        a, v0, v1 = t[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        px, py = x - a[:, 0], y - a[:, 1]
        den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
        ok = np.abs(den) > 1e-9
        den = np.where(ok, den, 1.0)
        u = (px * v1[:, 1] - v1[:, 0] * py) / den
        v = (v0[:, 0] * py - px * v0[:, 1]) / den
        m = ok & (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1 + 1e-7)
        return a[m, 2] + u[m] * v0[m, 2] + v[m] * v1[m, 2]

    def crossed(self, p, q):
        """The index of a triangle the segment p -> q passes through, or None."""
        import numpy as np
        ks = self.near(q[0], q[1])
        kp = self.near(p[0], p[1])
        if len(kp) and kp is not ks:
            ks = np.union1d(ks, kp).astype(int)
        if not len(ks):
            return None
        t = self.t[ks]
        d = q - p
        e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        h = np.cross(d, e2)
        det = (e1 * h).sum(1)
        ok = np.abs(det) > 1e-12
        f = 1.0 / np.where(ok, det, 1.0)
        s = p - t[:, 0]
        u = f * (s * h).sum(1)
        c = np.cross(s, e1)
        v = f * (c @ d)
        w = f * (e2 * c).sum(1)
        m = ok & (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1 + 1e-7) & (w >= 0) & (w <= 1)
        return int(ks[np.flatnonzero(m)[0]]) if m.any() else None


def drive(X, z0, tris, rise=RISE_M):
    """One lane's line X (n, 2) driven from its start on the surface nearest z0[0], z0 (n,) the road's own heights:
    [(sample, height over the car's ground, label or None (a void))]. Pure given tris."""
    import numpy as np
    out, cur, gap = [], None, 0
    for k in range(len(X)):
        zs = tris.tops(*X[k])
        if cur is None:
            cur = float(zs[np.argmin(np.abs(zs - z0[k]))]) if len(zs) else None
            continue
        hit = None
        for up in (rise + 0.05, 0.5 * (rise + CAR_H), CAR_H):
            i = tris.crossed(np.r_[X[k - 1], cur + up], np.r_[X[k], cur + up])
            if i is not None:
                hit = i
                break
        low = zs[zs <= cur + rise]
        if hit is not None:
            on = zs[zs > cur + rise]
            top = float(on.min()) if len(on) and len(on[on < cur + 12.0]) else float(tris.t[hit][:, 2].max())
            out.append((k, top - cur, tris.what[hit]))
            cur = float(zs[np.argmin(np.abs(zs - z0[k]))]) if len(zs) else cur
        elif len(low):
            cur, gap = float(low.max()), 0
        elif gap < 1:               # (one sample on the seam of two pieces is no hole)
            gap += 1
        elif len(zs):
            cur = float(zs[np.argmin(np.abs(zs - z0[k]))])
        else:
            out.append((k, float("nan"), None))
            cur = None
    return out


def _arc(xy):
    import numpy as np
    return np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]


def lanes_of(roads_, i):
    """(X (n, 2), z (n,), left normal (n, 2), half (n,), shift (n,)) of road i with LEAD_M of what goes straight on at
    each end. Pure."""
    import numpy as np
    r = roads_[i]
    xy, z, half, shift = r["xy"], r["z"], r["half"], r["shift"]
    for end in (0, 1):
        p, t = (xy[-1], xy[-1] - xy[-2]) if end else (xy[0], xy[0] - xy[1])
        t = t / max(float(np.hypot(*t)), 1e-9)
        best = None
        for j, o in enumerate(roads_):
            if j == i:
                continue
            for rev in (False, True):
                a = o["xy"][::-1] if rev else o["xy"]
                if np.hypot(*(a[0] - p)) > 2.5:
                    continue
                u = a[1] - a[0]
                c = float(u @ t) / max(float(np.hypot(*u)), 1e-9)
                if c > 0.9 and (best is None or c > best[0]):
                    best = (c, j, rev)
        if best is None:
            continue
        o = roads_[best[1]]
        a, b, h = (v[::-1] if best[2] else v for v in (o["xy"], o["z"], o["half"]))
        s = _arc(a)
        q = np.arange(0.5, min(LEAD_M, s[-1]) + 1e-6, 0.5)
        if not len(q):
            continue
        e = np.c_[np.interp(q, s, a[:, 0]), np.interp(q, s, a[:, 1])]
        hh = np.minimum(np.interp(q, s, h), half[-1 if end else 0])
        more = (e, np.interp(q, s, b), hh, np.full(len(q), shift[-1 if end else 0]))
        if end:
            xy, z, half, shift = (np.concatenate([v, m]) for v, m in zip((xy, z, half, shift), more))
        else:
            xy, z, half, shift = (np.concatenate([m[::-1], v]) for v, m in zip((xy, z, half, shift), more))
    s = _arc(xy)
    keep = np.r_[True, np.diff(s) > 1e-6]
    s, xy, z, half, shift = s[keep], xy[keep], z[keep], half[keep], shift[keep]
    q = np.arange(0.0, s[-1], DS_M)
    if len(q) < 4:
        return None
    X = np.c_[np.interp(q, s, xy[:, 0]), np.interp(q, s, xy[:, 1])]
    T = np.gradient(X, axis=0)
    T /= np.maximum(np.hypot(*T.T), 1e-9)[:, None]
    return X, np.interp(q, s, z), np.c_[-T[:, 1], T[:, 0]], np.interp(q, s, half), np.interp(q, s, shift)


def lane_mids(roads, spec):
    """[m left of its line] of a road's lanes' middles, as painted and driven by the AI."""
    left, right = roads.outer_lane_mid(spec)
    n = roads.lane_layout(spec)[1]
    return [-right + (left + right) * k / max(n - 1, 1) for k in range(n)]


def scan(roads_, tris, R, rise=RISE_M):
    """The hits of every road within R m of (0, 0), clustered: [{road, x, y, heading, what, rise, lanes, of}]. Pure."""
    import numpy as np
    out = []
    for i, r in enumerate(roads_):
        if np.hypot(*r["xy"].T).min() > R:
            continue
        got = lanes_of(roads_, i)
        if got is None:
            continue
        X, z, N, half, shift = got
        w = float(np.max(half)) - LANE_IN_M
        offs = np.arange(-math.floor(max(w, 0) / LANE_M), math.floor(max(w, 0) / LANE_M) + 1) * LANE_M
        hits, mids = [], r.get("mids")
        for off in offs if mids is None else [*offs, *mids]:
            Y = X + N * (shift + off)[:, None]
            ok = (np.abs(off) <= np.maximum(half - LANE_IN_M, 0.0)) & (np.hypot(*X.T) <= R)
            idx = np.flatnonzero(ok)
            for run in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1):
                if len(run) < 4:
                    continue
                for sgn in (1, -1):
                    rr = run[::sgn]
                    for k, up, what in drive(Y[rr], z[rr], tris, rise):
                        t = (Y[rr[k]] - Y[rr[k - 1]])
                        hits.append((Y[rr[k]], math.degrees(math.atan2(t[0], t[1])) % 360, what, up, off, sgn))
        real = set(mids or ())
        while hits:
            p, hd, what, up, off, sgn = hits[0]
            near = [h for h in hits if np.hypot(*(h[0] - p)) <= CLUSTER_M and h[5] == sgn and (h[2] is None) == (what is None)]
            top = max(near, key=lambda h: h[3] if h[3] == h[3] else 0.0)
            hits = [h for h in hits if not any(h is n for n in near)]
            out.append(dict(kind=r["kind"], cls=r["cls"], id=r["id"], x=float(top[0][0]), y=float(top[0][1]),
                            heading=round(top[1]), what=top[2] or "void", rise=round(float(top[3]), 2),
                            lanes=len({h[4] for h in near if h[4] in offs}), of=len(offs),
                            driven=None if mids is None else len({h[4] for h in near if h[4] in real}), have=len(real)))
    return out


def built(lat, lon, R, cache, offline=False):
    """(frame, roads, Tris, terrain (ax, ay, u, holes)) round a place as the server builds it."""
    import numpy as np
    import blockworker as bw
    import deckseat
    import geodesy
    import heightmap
    import mapcells
    import revisit
    import roadmesh
    import roads
    import sidewalks
    bw.init(cache, offline, True, True, True, True, queue.Queue(), logging.ERROR, bw.AIRPORTS_POINTER, True)
    s = bw._s
    aid = 7
    fr = geodesy.EnuFrame(lat, lon, 0.0)
    g, _ = s.anchor(aid, lat, lon)
    # the terrain block, its grid and holes taken as they are made
    got = {}
    gen, holes = heightmap.generate, bw._tunnel_holes

    def keep_grid(*a, **k):
        info = gen(*a, **k)
        got["keep"] = k["keep"]
        return info

    def keep_holes(*a, **k):
        idx = holes(*a, **k)
        got["hole"] = None if idx is None else np.asarray(idx) == heightmap.TER_HOLE
        return idx
    sq = heightmap.SQUARE
    size = 128
    while size * sq / 2 < R + 24.0:
        size *= 2
    heightmap.generate, bw._tunnel_holes = keep_grid, keep_holes
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bw._build(aid, lat, lon, heightmap_zoom(lat), heightmap.Q_DEFAULT, 0.0, 0.0, size, tmp, "b.png", "b.ter")
    finally:
        heightmap.generate, bw._tunnel_holes = gen, holes
    u = np.asarray(got["keep"]["u"], float)
    ax = (np.arange(size) - size // 2) * sq
    hole = got.get("hole")
    hole = np.zeros(u.shape, bool) if hole is None else hole
    # (a square goes with its south-west sample, as the engine's; its diagonal by TorqueScript's chequerboard)
    n = size - 1
    ix, iy = (v.ravel() for v in np.meshgrid(np.arange(n), np.arange(n)))
    sel = (~hole[iy, ix]) & (np.hypot(ax[ix], ax[iy]) < R + 20.0)
    ix, iy = ix[sel], iy[sel]
    P = [np.c_[ax[ix + a], ax[iy + b], u[iy + b, ix + a]] for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
    odd = ((ix + iy) % 2 == 1)[:, None]
    ter = np.concatenate([np.stack([P[0], P[1], np.where(odd, P[3], P[2])], 1),
                          np.stack([np.where(odd, P[1], P[0]), P[2], P[3]], 1)])
    tris, what = [ter], ["terrain"] * len(ter)
    W = R + 60.0
    la, lo, _ = fr.enu_to_geodetic(np.array([-W, W, -W, W]), np.array([-W, -W, W, W]), 0.0)
    feats = [cd.layers.get("roads") for cd in mapcells.load_cells(
        s.md, mapcells.cells_for_bbox(float(la.min()), float(lo.min()), float(la.max()), float(lo.max())), ("roads",))]
    out = []
    b = revisit.begin()                 # (the lines of the roads, decks and tunnels: one build)

    def add(kind, rid, cls, xy, z, half, shift=None, spec=None):
        xy, z = np.asarray(xy, float)[:, :2], np.asarray(z, float)
        if len(xy) >= 2 and np.isfinite(z).all():
            m = len(xy)
            out.append(dict(kind=kind, id=str(rid), cls=str(cls), xy=xy, z=z, half=np.broadcast_to(half, (m,)).astype(float),
                            shift=np.zeros(m) if shift is None else np.broadcast_to(shift, (m,)).astype(float),
                            mids=None if spec is None else lane_mids(roads, spec)))
    for p in g.plans(la, lo, roads_only=True):
        if p.rank >= 0:
            add("ground", p.rid, p.rank, p.xy, p.z, drawn_half(p))
    el0 = deckseat.tile_elev(fr, s.dem.sample, 16, g, bw.ground)
    shift_of = roads.deck_shift_fn(fr, feats, s.surface.urban if s.surface is not None else None, s.widths, False)
    width_of = roads.deck_width_fn(fr, feats)
    for fid, spec, xy, z, _ in bw._bridges(None, fr, el0).parts(feats, (-W, -W, W, W)):
        w = width_of(fid, np.asarray(xy, float))
        add("deck", fid, spec.cls, xy, z, (spec.width if w is None else np.asarray(w, float)) / 2.0,
            shift_of(fid, np.asarray(xy, float)), spec)
    tun = bw.tunnel_profiles(None, fr, el0, g)
    for part in list(tun.parts(feats, (-W, -W, W, W))) + list(tun.open_parts(feats, (-W, -W, W, W))):
        fid, spec, xy, z = part[:4]
        add("tunnel", fid, spec.cls, xy, z, spec.width / 2.0)
    revisit.end(b)
    T = roads.TILE
    q = heightmap.Q_DEFAULT
    m = math.ceil(R / T)
    for tx in range(-m, m):
        for ty in range(-m, m):
            x0, y0, x1, y1 = roads.tile_bbox(tx, ty)[:4]
            if math.hypot(max(x0, -x1, 0.0), max(y0, -y1, 0.0)) > R:
                continue
            with revisit.scope():       # (a build of its own, as the server's)
                B = bw._tile_parts(lambda *a, **k: None, fr, (tx, ty), 16, g, False, False, True, False, 0.0, None,
                                   "US", None, (aid, lat, lon), (lat, lon))
            b = sidewalks.Builder((x0, y0, 0.0), collision=True,
                                  ground=lambda x, y: roadmesh.drawn_ground(fr, B.drawn, np.c_[x, y], q))
            for wk in B.walks or ():
                b.add_walk(wk, roads.SIDEWALK["w"])
            meshes = [("deck", B.dmesh), ("tunnel", B.tmesh), ("barrier", B.barrier_mesh)]
            if not b.empty():
                Pw, Tw, _uv, Mw = b.col.arrays()
                meshes.append(("sidewalk", (Pw, Tw, _uv, [""], Mw)))
            for nm, mesh in meshes:
                if mesh is None or not len(mesh[0]):
                    continue
                V = np.asarray(mesh[0], float) + np.array([x0, y0, 0.0])
                tr = V[np.asarray(mesh[1], np.int64).reshape(-1, 3)]
                mats = mesh[3] if len(mesh) > 4 else [""]
                mi = np.asarray(mesh[4], int).ravel() if len(mesh) > 4 and mesh[4] is not None else np.zeros(len(tr), int)
                tris.append(tr)
                what += [f"{nm} {mats[k] if k < len(mats) else ''}".strip() for k in mi]
    return fr, out, Tris(np.concatenate(tris), what), (ax, ax, u, hole)


def drawn_half(plan):
    """Half the carriageway a ground road's plan is drawn with (grading.Plan.fit: heights and clearances are planned with
    the widest its class can have, road_half: 21.6 m for a road drawn 12 m wide beside a ramp in Houston, whose deck then
    counted as an edge in a lane)."""
    fit = getattr(plan, "fit", None)
    return float(plan.road_half) if fit is None or fit[1] is None else float(fit[1])


def heightmap_zoom(lat):
    """The DEM zoom of the terrain block at a latitude (earthd's)."""
    import dem
    return dem.zoom_for(lat, 1.25, dem.FINE_ZOOM)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("r", type=float)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--server", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))
    ap.add_argument("--json")
    ap.add_argument("--dump")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--rise", type=float, default=RISE_M)
    args = ap.parse_args()
    if os.path.realpath(args.cache) == os.path.realpath(os.path.expanduser("~/.cache/beamng-earth")):
        sys.exit("not the user's cache")
    sys.path.insert(0, args.server)
    if os.environ.get("ROADHITS_FORMAT"):       # (code being changed: its plans never read as another version's)
        import plancache
        plancache.PLANS_FORMAT = int(os.environ["ROADHITS_FORMAT"])
    import numpy as np
    t0 = time.time()
    fr, roads_, tris, ter = built(args.lat, args.lon, args.r, args.cache, args.offline)
    t1 = time.time()
    if args.dump:
        with open(args.dump, "wb") as f:
            pickle.dump(dict(lat=args.lat, lon=args.lon, roads=roads_, tris=tris.t, what=tris.what, terrain=ter), f)
    hits = scan(roads_, tris, args.r, args.rise)
    for h in hits:
        la, lo, _ = fr.enu_to_geodetic(np.array([h["x"]]), np.array([h["y"]]), 0.0)
        h["lat"], h["lon"] = round(float(la[0]), 6), round(float(lo[0]), 6)
    hits.sort(key=lambda h: (-(h["driven"] or 0), -h["lanes"], -h["rise"] if h["rise"] == h["rise"] else 0.0))
    km = sum(float(_arc(r["xy"])[-1]) for r in roads_) / 1000.0
    for h in hits:
        print("%-6s %-12s %-10s %.6f,%.6f hd %3d  %-34s %5.2f m  %d of %d lanes%s" % (
            h["kind"], h["cls"], h["id"][:10], h["lat"], h["lon"], h["heading"], h["what"], h["rise"], h["lanes"], h["of"],
            "" if h["driven"] is None else "  AI lanes %d of %d" % (h["driven"], h["have"])))
    print("RESULT %d places on %.1f km of roads (%d on tunnels and decks), built in %.0f s, driven in %.0f s" % (
        len(hits), km, sum(h["kind"] != "ground" for h in hits), t1 - t0, time.time() - t1))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(hits, f, indent=0, default=float)


if __name__ == "__main__":
    main()
