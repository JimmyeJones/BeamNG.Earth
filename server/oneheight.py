"""One set of heights a place and server run: a map cell planned without its lidar stays so for the run.

A cell's lidar arrives seconds after its first plans, and what is made with it lies elsewhere: a bridge's ends metres
off. The terrain block and the bridge's road tile are made apart, in several processes, each from whatever was there by
then, so a road ended 1.6 m over its bridge and a car hit the step at 71 mph (I-64 in Hampton Roads, 2026-12-27: the
plans short at 08:08:53, their lidar in at 08:09:06, the block made at 08:09:46, the tile between them).

The first of the run's processes to plan a cell, or to read its kept plans, says which it is (a file in the run's plan
folder, made once: xproc.decide), and all of them go by it: "rough" cells read no plans, facts, tiles or skins the late
work has made whole meanwhile, and are not built again in the late pool. Those are kept as before, for the next run.
The late pool's processes have a run of their own and are never held. BNGE_ONE_HEIGHT=off: each as it comes."""
import logging
import os
import sys
import threading
import time

import xproc

log = logging.getLogger("earthd.oneheight")

ON = os.environ.get("BNGE_ONE_HEIGHT", "on") != "off"
RING = 2            # cells round one whose lidar its plans read (their facts read their neighbours')
SRC = ("lidar", "hk")


def _run():
    """This server run's id; None outside one, in a late process, and with it off."""
    run = os.environ.get("BNGE_PLAN_RUN")       # (plancache.RUN_ENV: named here for test_plan_neutral's guard)
    if not ON or not run or run.endswith("-late"):
        return None
    return run


def _cell(key):
    """(z, x, y) of a cell key, or of its name "z/x/y" (a layer's _bnge_cell); None for any other name (a test's)."""
    try:
        z, x, y = key.split("/") if isinstance(key, str) else key
        return int(z), int(x), int(y)
    except ValueError:
        return None


def _file(cache_dir, key):
    run, key = _run(), _cell(key)
    if run is None or key is None or not cache_dir:
        return None
    import plancache
    return os.path.join(plancache.frames_dir(os.path.join(cache_dir, "plans", run)), "heights",
                        f"{key[0]}_{key[1]}_{key[2]}.json")


_PASS = ("oneheight", "roadz", "roads", "gradesep", "xproc", "revisit", "mapdata", "threading", "thread", "jobtrace",
         "runtimeprofiler", "contextlib", "plancache")


def asker():
    """Who asks, for the log: the process and thread, the first callers outside the roads' own code, and the map cell
    being planned, if one is."""
    f, names, cell = sys._getframe(1), [], None
    while f is not None:
        mod = os.path.splitext(os.path.basename(f.f_code.co_filename))[0]
        if mod == "grading" and cell is None and "cell" in f.f_code.co_name:
            k = f.f_locals.get("key")
            cell = _cell(k) if isinstance(k, (str, tuple)) else None
        if mod not in _PASS and len(names) < 3:
            names.append(f"{mod}.{f.f_code.co_name}")
        f = f.f_back
    return "%s%s, process %d %s" % ("planning %d/%d/%d: " % cell if cell else "", " < ".join(names) or "-",
                                    os.getpid(), threading.current_thread().name)


def since_start():
    """s since this server run began (its id's time), or 0."""
    try:
        return time.time() - float((_run() or "").split("_")[1])
    except (IndexError, ValueError):
        return 0.0


def note(what, key):
    """One line of what was settled for cell key: the race between its lidar and its first plan (bug 373)."""
    try:
        log.info("cell %s %s at %.1f s, asked by %s", "/".join(str(int(v)) for v in key), what, since_start(), asker())
    except Exception as e:      # (a log line stops no plan)
        log.debug("oneheight note: %s", e)


def rough(cache_dir, key):
    """Does this run keep cell key on the heights it has without its lidar?"""
    p = _file(cache_dir, key)
    got = xproc.decided(p)[1] if p is not None else None
    return bool(got and got.get("rough"))


def settle(cache_dir, key, is_rough):
    """Say cell key is rough or not, unless a process has said so before. -> is it rough?"""
    p = _file(cache_dir, key)
    if p is None:
        return False
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
    except OSError:
        return False
    new = not os.path.exists(p)
    got = bool(xproc.decide(p, {"rough": bool(is_rough)}).get("rough"))
    if new:
        note("settled ROUGH" if got else "settled with its lidar", _cell(key))
    return got


def ruled(key, ring=RING):
    """Has this run decided to go without the lidar of a cell within ring of key (roadz.gap_answers)?"""
    import mapcells
    import roadz
    prov, key = roadz.PROVIDER, _cell(key)
    if _run() is None or key is None or prov is None or not hasattr(prov, "_committed"):
        return False
    z, x, y = key
    return any(prov._committed(src, mapcells.CellKey(z, x + i, y + j)) is None
               for i in range(-ring, ring + 1) for j in range(-ring, ring + 1) for src in SRC)


def tile_rough(cache_dir, gx, gy):
    """rough of the map cell road geotile (gx, gy) lies in."""
    import geotiles
    import mapcells
    n = geotiles.Z - mapcells.ZOOM
    return rough(cache_dir, (mapcells.ZOOM, int(gx) >> n, int(gy) >> n))
