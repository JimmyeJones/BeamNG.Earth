"""fbsweep.py cache LAT LON [R_m] [--json OUT]: footbridge concrete standing on road carriageways round (lat, lon).

Finds the road tiles (an anchor at lat, lon) where a walkway bridge piece's footprint (footbridges.parts: its deck's
half width + PARAPET_T) reaches a road's carriageway (footbridges.carriageways), builds each such tile's railway mesh
(railways.tile_mesh on the raw elevation) with neither rule, footbridges.SIDEWALK_SKIP_ON alone, and with TRIM_ON too,
and counts the bridge concrete triangles on a carriageway: within a road's half width of its line and from 1 m under to
3 m over its surface (a ground road: the elevation there; a road bridge: its deck's profile, blockworker._bridges). A
footbridge clearing a road passes over it; one passing under a road deck is under it. Prints per tile and the totals
(none / sidewalk rule / + trim), and how many of the last are footbridges' (the tile again with railways.FOOTBRIDGES_ON
off: the rest is the railways' own decks)."""
import argparse
import json
import os
import queue
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "server"))
import numpy as np  # noqa: E402


def _seg_dist(p, a, b):
    """(dist (n, m), t (n, m)): points p (n, 2) to segments a-b (m, 2)."""
    d = b - a
    L2 = np.maximum((d * d).sum(1), 1e-12)
    t = np.clip(((p[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0., 1.)
    q = a[None] + t[..., None] * d[None]
    return np.hypot(p[:, None, 0] - q[..., 0], p[:, None, 1] - q[..., 1]), t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cache")
    ap.add_argument("lat", type=float)
    ap.add_argument("lon", type=float)
    ap.add_argument("R", type=float, nargs="?", default=1000.0)
    ap.add_argument("--json")
    a = ap.parse_args()
    import blockworker as bw
    import deckseat
    import footbridges
    import geodesy
    import mapcells
    import railways
    import roads
    bw.init(a.cache, False, True, True, True, True, queue.Queue(), 30, bw.AIRPORTS_POINTER, True)
    fr = geodesy.EnuFrame(a.lat, a.lon, 0.)
    W = a.R + 300.0
    la, lo, _ = fr.enu_to_geodetic(np.array([-W, W]), np.array([-W, W]), 0.)
    keys = mapcells.cells_for_bbox(float(la.min()), float(lo.min()), float(la.max()), float(lo.max()))
    cells = [cd.layers.get("roads") for cd in mapcells.load_cells(bw._s.md, keys, ("roads",))]
    box = (-a.R, -a.R, a.R, a.R)
    ways = footbridges.carriageways(fr, cells, (box[0] - 50, box[1] - 50, box[2] + 50, box[3] + 50))
    TS = roads.tile_bbox(1, 0)[0] - roads.tile_bbox(0, 0)[0]
    with_trim, with_skip = footbridges.TRIM_ON, footbridges.SIDEWALK_SKIP_ON
    footbridges.TRIM_ON = footbridges.SIDEWALK_SKIP_ON = False
    pieces = footbridges.parts(fr, cells, box)
    tiles = set()
    if ways is not None:
        for _fid, xy, w, _st in pieces:          # (any orientation, any kind, any layer: the tiles worth building)
            dist, _t = _seg_dist(xy, ways[0], ways[1])
            for p in xy[(dist < ways[2][None] + w / 2.0 + footbridges.PARAPET_T).any(1)]:
                tiles.add((int(np.floor(p[0] / TS)), int(np.floor(p[1] / TS))))
    # the carriageways counted: the ground roads' (footbridges.carriageways' ON_GROUND_ROAD) at the elevation, the road
    # decks' at their profiles
    g, _ = bw._s.anchor(7, a.lat, a.lon)
    el0 = deckseat.tile_elev(fr, bw._s.dem.sample, 16, g, bw.ground)
    D = [[], [], [], [], []]
    for _fid, spec, pxy, pz, _l in bw._bridges(None, fr, el0).parts(cells, (-W, -W, W, W)):
        pxy = np.asarray(pxy, np.float64)[:, :2]
        pz = np.asarray(pz, np.float64)
        if len(pxy) >= 2:
            for v, x in zip(D, (pxy[:-1], pxy[1:], np.full(len(pxy) - 1, float(spec.width) / 2.0), pz[:-1], pz[1:])):
                v.append(x)
    dw = tuple(np.concatenate(v) for v in D) if D[0] else None
    gw = None
    if ways is not None:
        keep = ways[3] == footbridges.ON_GROUND_ROAD
        gw = (ways[0][keep], ways[1][keep], ways[2][keep])
    rground = railways.point_ground(fr, lambda la_, lo_: bw._s.dem.sample(la_, lo_, 16), ("fbsweep", a.lat, a.lon))

    def on_lanes(c, zg):
        hit = np.zeros(len(c), bool)
        for k0 in range(0, len(c), 1000):
            cc = c[k0:k0 + 1000]
            for wv, ground_road in ((gw, True), (dw, False)):
                if wv is None or not len(wv[0]):
                    continue
                dist, t = _seg_dist(cc[:, :2], wv[0], wv[1])
                zs = zg[k0:k0 + 1000, None] if ground_road else wv[3][None] + t * (wv[4] - wv[3])[None]
                over = cc[:, 2:3] - zs
                hit[k0:k0 + 1000] |= ((dist < wv[2][None]) & (over > -1.0) & (over < 3.0)).any(1)
        return hit

    def count(tx, ty):
        x0, y0 = roads.tile_bbox(tx, ty)[:2]
        m = railways.tile_mesh(fr, tx, ty, cells, rground)
        if m is None:
            return 0, 0
        P, T, _uv, mats, M = m[:5]
        P = np.asarray(P, np.float64) + [x0, y0, 0.]
        T = np.asarray(T, np.int64).reshape(-1, 3)
        sel = np.flatnonzero(np.isin(np.asarray(M), [k for k, nm in enumerate(mats) if str(nm).startswith("bne_bridge")]))
        if not len(sel):
            return 0, 0
        c = P[T[sel]].mean(1)
        return int(on_lanes(c, np.asarray(rground(c[:, :2]), np.float64)).sum()), len(sel)

    out = {"tiles": {}, "totals": {}, "footbridge_on_lanes": 0}
    # none: neither rule; off: the along-deck sidewalk rule alone (SIDEWALK_SKIP_ON); on: with TRIM_ON too
    for tag, skip, on in (("none", False, False), ("off", True, False), ("on", True, True)):
        footbridges.TRIM_ON, footbridges.SIDEWALK_SKIP_ON = on, skip
        tot = [0, 0]
        for tx, ty in sorted(tiles):
            n_on, n_all = count(tx, ty)
            t_ = out["tiles"].setdefault("%d,%d" % (tx, ty), {})
            t_[tag] = [n_on, n_all]
            if tag == "on" and n_on:
                railways.FOOTBRIDGES_ON = False
                t_["rail"] = count(tx, ty)[0]
                railways.FOOTBRIDGES_ON = True
                out["footbridge_on_lanes"] += n_on - t_["rail"]
            tot[0] += n_on
            tot[1] += n_all
        out["totals"][tag] = tot
    footbridges.TRIM_ON, footbridges.SIDEWALK_SKIP_ON = with_trim, with_skip
    print("walkway bridge pieces %d, tiles with one near a carriageway %d" % (len(pieces), len(tiles)))
    for k, v in sorted(out["tiles"].items()):
        if v["none"] != v["on"] or v["none"][0]:
            print("  tile %-8s concrete tris on carriageways %4d / %4d / %4d (rail decks' %s)   (all bridge concrete "
                  "%5d / %5d / %5d)" % ((k,) + tuple(v[t][0] for t in ("none", "off", "on")) + (v.get("rail", 0),)
                                        + tuple(v[t][1] for t in ("none", "off", "on"))))
    T_ = out["totals"]
    print("TOTAL (no rule / sidewalk rule / + trim) concrete tris on carriageways %d / %d / %d   (all bridge concrete "
          "%d / %d / %d)" % tuple([T_[t][0] for t in ("none", "off", "on")] + [T_[t][1] for t in ("none", "off", "on")]))
    print("FOOTBRIDGE concrete tris on carriageways with both rules: %d (the rest: the railways' own decks)"
          % out["footbridge_on_lanes"])
    if a.json:
        with open(a.json, "w") as f:
            json.dump(out, f)


if __name__ == "__main__":
    main()
