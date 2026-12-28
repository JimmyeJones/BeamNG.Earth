"""The road processes' trees job while a car drives or waits (bug 327 part 4, 2026-12-28).

blockworker.veg_geo_many builds up to 32 trees geotiles in one job. On a first visit a tile whose map cell has no road
plans yet plans the cell there and then: 30 to 147 s a job in the Baltimore drives, one of the four road processes gone
while the car stood for a road tile. Here a job stops after LIMIT_S, and leaves a tile whose cells have no plans to a
later job: the ground blocks, the road tiles and the look-ahead make those plans. A tile left out is None ("not at hand
yet"); its tracker asks again.

Order only: a tile is built by blockworker.veg_geo as before. Outside revisit.source_closure. BNGE_SHORT_TREES=off: the
jobs as before."""
import os
import time

ON = os.environ.get("BNGE_SHORT_TREES", "on").strip().lower() not in ("off", "0", "false", "no")
LIMIT_S = 3.0           # s after which a job starts no further tile
PAD_M = 60.0            # m round a tile whose cells grade its ground (grading's transition + its pad)
AGAIN_S = 2.0           # s the server waits before a tile left out is asked for again


class _Later:
    """A tile left for a later job (its result: picklable, told apart from a tile that has nothing)."""

    def __reduce__(self):
        return (_later, ())


LATER = _Later()


def _later():
    return LATER


def planned(g, gx, gy):
    """Have the map cells that grade geotile (gx, gy)'s ground their road plans (grader g; None: nothing to plan)?"""
    if g is None or getattr(g, "shared", None) is None:
        return True
    import math

    import dmath
    import geotiles
    import mapcells
    _la, lo_, s, w, n, e = geotiles.info(gx, gy)
    pad = PAD_M / 111320.0
    padx = pad / max(0.05, dmath.cos(math.radians((s + n) / 2)))
    return all(g.planned(k) or g.shared.has(k) for k in mapcells.cells_for_bbox(s - pad, w - padx, n + pad, e + padx))


def veg_geo_many(aid, lat, lon, zoom, tiles, out_dir, vfs_dir, flat=False, short=False, clock=time.monotonic):
    """blockworker.veg_geo_many; short: at most LIMIT_S and only tiles whose plans are made, LATER for the others."""
    import blockworker as bw
    if not short:
        return bw.veg_geo_many(aid, lat, lon, zoom, tiles, out_dir, vfs_dir, flat)
    out, t0 = [], clock()
    with bw._abandon_check(out_dir, aid):
        g, _ = bw._s.anchor(aid, lat, lon)
        for gx, gy in tiles:
            if clock() - t0 >= LIMIT_S or not planned(g, gx, gy):
                out.append(LATER)
            else:
                out += bw.veg_geo_many(aid, lat, lon, zoom, [(gx, gy)], out_dir, vfs_dir, flat)
    return out
