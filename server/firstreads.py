"""What the road plans of a teleport's first map cells will read, fetched ahead (earthd.Server.first_reads).

Planning a cell reads its inputs as it comes to them, one after another: at a small town never visited before (Chatham
VA, 2026-12-23) the first cell's plans waited 19 of their 46 s for elevation tiles (16 reads, most of one tile) and 4 s
for 28 land cover cells, each asked for once the one before was in. Both follow from the cell's roads alone, which are
in seconds after the teleport:
  - the elevation tiles (grading.PROFILE_ZOOM) under its roads, up to DEM_MARGIN_M past its edge: every one of them was
    read by the plans of Chatham's and Farmville's first cells, and they were 55-70 % of the tiles those read;
  - the land cover cells of its roads' town test (grading._town_specs: the same warped points, the same rule).
Only files are made, those planning would ask for by itself, through the same calls, locks and host limits: the plans
read the same bytes whoever fetched them, and a fetch that fails or is late costs the head start alone. Few at once
(DEM_BATCH tiles, COVER_THREADS cells), and none begins once the place is left."""
import logging
import math
import threading
import time

import numpy as np

import dmath
import mapcells

log = logging.getLogger("earthd.firstreads")

DEM_MARGIN_M = 300.0    # m past a cell's edge its roads' tiles are fetched (its plans' ground, its decks' ends)
DEM_BATCH = 12          # tiles a batch: planning waits for a batch that holds its tile, so not all in one
COVER_THREADS = 3       # land cover cells at once (its host's limit: 4, netfetch)


def road_tiles(feats, key, zoom):
    """The elevation tiles (zoom, x, y) under the points of the roads layer feats within cell key and DEM_MARGIN_M
    around it, those of one map cell together (neighbours: one range read)."""
    ll = np.asarray(feats.lonlat, np.float64).reshape(-1, 2)
    lon0, lat0, lon1, lat1 = (float(v) for v in key.bounds())
    dlat = DEM_MARGIN_M / 111320.0
    dlon = dlat / max(0.05, dmath.cos(math.radians(0.5 * (lat0 + lat1))))
    ll = ll[(ll[:, 0] >= lon0 - dlon) & (ll[:, 0] <= lon1 + dlon) & (ll[:, 1] >= lat0 - dlat) & (ll[:, 1] <= lat1 + dlat)]
    out = {}
    for lo, la in ll.tolist():
        x, y = mapcells.tile_xy(la, lo, zoom)
        out[(zoom, int(x) % 2 ** zoom, int(y))] = None
    sh = max(0, zoom - int(key.z))
    own = (int(key.x), int(key.y))
    return sorted(out, key=lambda t: ((t[1] >> sh, t[2] >> sh) != own, t[1] >> sh, t[2] >> sh, t[1], t[2]))


def cover_cells(feats):
    """The land cover cells the town test of the roads layer feats reads (grading._town_specs)."""
    import surface
    ll = np.asarray(feats.lonlat, np.float64).reshape(-1, 2)
    return list(mapcells.cells_for_points(*surface.warp(ll[:, 1], ll[:, 0]))) if len(ll) else []


def run(mapdata, dem, keys, zoom, gone, cover=True):
    """Fetch ahead for the map cells keys, in their order, in this thread and COVER_THREADS more; returns once all is
    in (tiles, land cover cells asked for). gone(): the place is left, nothing more is begun."""
    import netfetch
    todo, seen, lock, asked = [], set(), threading.Lock(), [0, 0]
    ready = threading.Event()       # (every cell's land cover listed)

    def covers():
        with netfetch.stale_ok():   # (a head start that fails is no build's missing input: its own read decides)
            while not gone():
                with lock:
                    k = todo.pop(0) if todo else None
                if k is None:
                    if ready.is_set():
                        return
                    ready.wait(0.2)
                    continue
                try:
                    if not mapdata.has(k, "landcover"):
                        mapdata.layer_arrays(k, "landcover", "demand")
                        with lock:
                            asked[1] += 1
                except Exception as e:
                    log.debug("land cover %s ahead: %s: %s", k, type(e).__name__, e)
    threads = [threading.Thread(target=covers, name="first-cover", daemon=True)
               for _ in range(COVER_THREADS if cover else 0)]
    for t in threads:
        t.start()
    t0, tiles = time.monotonic(), set()
    try:
        with netfetch.stale_ok():
            for key in keys:
                if gone():
                    break
                try:
                    feats = mapdata.cell(key, layers=("roads",), kind="demand").layers.get("roads")
                    if feats is None or not len(feats):
                        continue
                    if cover:
                        new = [k for k in cover_cells(feats) if str(k) not in seen]
                        seen.update(str(k) for k in new)
                        with lock:
                            todo.extend(new)
                    want = [t for t in road_tiles(feats, key, zoom) if t not in tiles] if dem is not None else []
                    tiles.update(want)
                    for i in range(0, len(want), DEM_BATCH):
                        if gone():
                            break
                        dem.raw_ahead(want[i:i + DEM_BATCH])
                        asked[0] += len(want[i:i + DEM_BATCH])
                except Exception as e:
                    log.debug("cell %s ahead: %s: %s", key, type(e).__name__, e)
    finally:
        ready.set()
    for t in threads:
        t.join()
    log.info("first cells' reads ahead: %d elevation tiles, %d land cover cells in %.1f s%s", asked[0], asked[1],
             time.monotonic() - t0, " (the place was left)" if gone() else "")
    return tuple(asked)
