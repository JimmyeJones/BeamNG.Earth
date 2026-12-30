"""One set of heights a place and server run: a map cell planned without its lidar stays so for the run.

A cell's lidar arrives seconds after its first plans, and what is made with it lies elsewhere: a bridge's ends metres
off. The terrain block and the bridge's road tile are made apart, in several processes, each from whatever was there by
then, so a road ended 1.6 m over its bridge and a car hit the step at 71 mph (I-64 in Hampton Roads, 2026-12-27: the
plans short at 08:08:53, their lidar in at 08:09:06, the block made at 08:09:46, the tile between them).

The first of the run's processes to plan a cell, or to read its kept plans, says which it is (a file in the run's plan
folder, made once: xproc.decide), and all of them go by it: "rough" cells read no plans, facts, tiles or skins the late
work has made whole meanwhile, and are not built again in the late pool. Those are kept as before, for the next run.
The late pool's processes have a run of their own and are never held. BNGE_ONE_HEIGHT=off: each as it comes.

A cell is mostly decided without its lidar because the plan of a NEIGHBOUR read its roads, minutes before the car comes
and seconds before the lidar does (Atlanta, bug 373: its roads then lay 4-7 m off for the whole run). What must stay is
the answer each deck got, not the cell's: one deck asked twice, in two processes, has one height. So the cell's level
ranges stay on the rule (every reader has them), and its measured HEIGHTS are decided a place at a time (Late): asked
before the lidar is there, a line has none, and its places are written down (held); the first ask that finds the lidar
closes the list, for good and for every process. From then on a line that comes near a held place has none, as was said,
and every other line is measured. A cell's plan also looks at decks far outside it (a kilometre off, Atlanta), and
gives out nothing there: what it is told of a line more than PLAN_REACH_M from its cell is not written down; an answer
the planner keeps that was made on it (far) is made again for a cell within reach of that line. BNGE_LATE_HEIGHTS=off: a cell decided without its lidar has no measured height."""
import contextlib
import functools
import json
import logging
import math
import os
import sys
import threading
import time

import numpy as np

import dmath
import dnp
import xproc

log = logging.getLogger("earthd.oneheight")

ON = os.environ.get("BNGE_ONE_HEIGHT", "on") != "off"
LATE_ON = os.environ.get("BNGE_LATE_HEIGHTS", "on") != "off"
HELD_M = 15.0       # m: a held line's places are squares this wide; a line in one, or in one beside it, is held too
PLAN_REACH_M = 250.0        # m round a cell its plan's answers are held in (an approach's 8 m at 4 % is 200 m long)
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


# ---- the measured heights of a cell decided without its lidar, a place at a time (Late) ----
def places(key, lat, lon):
    """{(i, j, d)}: the squares of HELD_M the line lat, lon (degrees) goes through, counted from cell key's corner, and
    which way it goes there (d: eighths of a half turn, either way along it the same). Pure: the same in every
    process."""
    import mapcells
    lon0, lat0, _lon1, lat1 = mapcells.CellKey(*_cell(key)).bounds()
    m = 111320.0 / HELD_M
    y = (np.asarray(lat, np.float64).reshape(-1) - lat0) * m
    x = (np.asarray(lon, np.float64).reshape(-1) - lon0) * m * max(0.05, dmath.cos(math.radians((lat0 + lat1) / 2)))
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    ok = np.r_[True, (np.diff(x) != 0) | (np.diff(y) != 0)] if len(x) else ok[:0]
    x, y = x[ok], y[ok]
    if len(x) < 2:
        return {(int(i), int(j), d) for i, j in zip(np.floor(x), np.floor(y)) for d in range(8)}
    # (a bridge is often two points: every half square between them)
    dx, dy = np.diff(x), np.diff(y)
    way = np.floor(dnp.arctan2(dy, dx) / math.pi * 8.0 + 0.5).astype(np.int64) % 8
    n = np.maximum(1, np.ceil(2.0 * np.maximum(np.abs(dx), np.abs(dy)))).astype(np.int64)
    k = np.repeat(np.arange(len(n)), n)
    t = (np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n)) / n[k]
    out = set()
    for f in (t, t + 1.0 / n[k]):       # (each step's both ends)
        out.update(zip(np.floor(x[k] + f * dx[k]).astype(np.int64).tolist(),
                       np.floor(y[k] + f * dy[k]).astype(np.int64).tolist(), way[k].tolist()))
    return out


def _near(got, held):
    """Does a place of got lie in one of held, or in a square beside one, along it (a road crossing it over or under
    is another: an eighth of a half turn off at most)?"""
    return any((i + a, j + b, (d + e) % 8) in held for i, j, d in got
               for a in (-1, 0, 1) for b in (-1, 0, 1) for e in (-1, 0, 1))


def _ends(key, lat, lon):
    """The squares of a line's two ends, any way."""
    lat, lon = np.asarray(lat, np.float64).reshape(-1), np.asarray(lon, np.float64).reshape(-1)
    return set().union(*(places(key, lat[e:e + 1] if e == 0 else lat[-1:], lon[e:e + 1] if e == 0 else lon[-1:])
                         for e in (0, -1))) if len(lat) else set()


_tl = threading.local()


@contextlib.contextmanager
def planning(key):
    """This thread makes cell key's plan or road stage: only that cell's heights are given out of it."""
    was = getattr(_tl, "cell", None)
    _tl.cell = _cell(key)
    try:
        yield
    finally:
        _tl.cell = was


def anywhere(fn):
    """fn, whose answer is no one cell's (a chain kept for the run): what it asks counts wherever it lies."""
    @functools.wraps(fn)
    def run(*a, **k):
        was = getattr(_tl, "cell", None)
        _tl.cell = None
        try:
            return fn(*a, **k)
        finally:
            _tl.cell = was
    return run


@contextlib.contextmanager
def far():
    """What this thread is told inside of lines out of its plan's reach, unwritten: a set of their (s, w, n, e)."""
    stack = _tl.__dict__.setdefault("far", [])
    stack.append(set())
    try:
        yield stack[-1]
    finally:
        stack.pop()


def far_add(boxes):
    """An answer made on boxes (far) goes into what this thread is making."""
    stack = getattr(_tl, "far", None)
    if boxes and stack:
        stack[-1].update(boxes)


def far_now():
    """What the answer this thread is making was told so far (far), or None."""
    stack = getattr(_tl, "far", None)
    return stack[-1] if stack else None


def far_counts(boxes):
    """Does one of boxes (far) lie within the reach of what this thread makes now?"""
    if not boxes:
        return False
    b = np.array(list(boxes), np.float64)
    r = _reach()
    return r is None or not bool(np.all((b[:, 2] < r[0]) | (b[:, 0] > r[2]) | (b[:, 3] < r[1]) | (b[:, 1] > r[3])))


def _out_of_reach(lat, lon):
    """Does the line lat, lon lie wholly more than PLAN_REACH_M from the cell this thread plans? False when it plans
    none (a tile, a block, a deck chain: what they ask, they show)."""
    r = _reach()
    if r is None:
        return False
    lat, lon = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
    return bool(lat.max() < r[0] or lat.min() > r[2] or lon.max() < r[1] or lon.min() > r[3])


def _reach():
    """(s, w, n, e) of the cell this thread plans and PLAN_REACH_M round it, or None: it plans none."""
    key = getattr(_tl, "cell", None)
    if key is None:
        return None
    import mapcells
    w, s, e, n = mapcells.CellKey(*key).bounds()
    dy = PLAN_REACH_M / 111320.0
    dx = dy / max(0.05, dmath.cos(math.radians((s + n) / 2)))
    return s - dy, w - dx, n + dy, e + dx


class Late:
    """The held places of the cells decided without their lidar, in folder root (the run's), for its processes."""

    def __init__(self, root):
        self.root = root
        self.closed = {}        # cell -> (its held places, the ground stretches' ends), closed (never changes again)
        self.mine = {}          # cell -> places this process wrote down or read in the open list
        self.lock = threading.Lock()

    def _path(self, key):
        return os.path.join(self.root, "late_%d_%d_%d.json" % key)

    def _closed(self, key):
        got = self.closed.get(key)
        if got is None:
            ok, d = xproc.decided(self._path(key))
            if ok:
                got = self.closed[key] = tuple(frozenset((int(i), int(j), int(w)) for i, j, w in d.get(n, ()))
                                               for n in ("held", "ends"))
        return got

    def _open_list(self, key):
        """The places written down so far (under the guard)."""
        out = set()
        try:
            with open(self._path(key) + ".open", encoding="utf-8") as fh:
                for row in fh:
                    try:
                        out.update((int(i), int(j), int(w)) for i, j, w in json.loads(row))
                    except (ValueError, TypeError):
                        continue        # (its writer died in the middle, so it said nothing of it)
        except FileNotFoundError:
            pass
        return out

    def held(self, key, lat, lon, ready):
        """Has the line lat, lon no measured height for want of cell key's lidar, this whole run? ready() -> None (the
        lidar is not there), or the elevated stretches [(lat, lon)] the run's level ranges left on the ground: a line
        that ends at an end of one has no height either. None: it could not be told (nothing written down)."""
        key = _cell(key)
        want = places(key, lat, lon)
        shut = self._closed(key)
        if shut is None:
            also = ready()
            if also is None and _out_of_reach(lat, lon):
                la, lo = np.asarray(lat, np.float64), np.asarray(lon, np.float64)
                far_add([(float(la.min()), float(lo.min()), float(la.max()), float(lo.max()))])
                return True
            with self.lock:
                if also is None and want <= self.mine.get(key, set()):
                    if self._closed(key) is None:
                        return True         # (written down before, the list still open)
                try:
                    for _try in range(3):
                        shut = self._ask(key, want, also)
                        if shut is not ...:
                            break
                except OSError as e:
                    log.debug("late heights of cell %s: %s", key, e)
                    return None
                if shut is None:
                    return True
                if shut is ...:
                    return None
        return _near(want, shut[0]) or bool(shut[1]) and _near(_ends(key, lat, lon), shut[1])

    def _ask(self, key, want, also):
        """One step for all the run's processes: the closed list; closed now (also given); or None, want written down
        in the open one. ...: the guard was not had."""
        p = self._path(key)
        os.makedirs(self.root, exist_ok=True)
        with xproc._guard(p) as g:
            if not g.ok:
                return ...
            shut = self._closed(key)
            if shut is not None:
                return shut
            if os.path.exists(p):           # (closed, not to be read now)
                return ...
            if also is None:
                with open(p + ".open", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(sorted(want)) + "\n")
                self.mine.setdefault(key, set()).update(want)
                return None
            held = self._open_list(key)
            ends = set().union(*(_ends(key, la, lo) for la, lo in also))
            xproc.decide(p, {"held": sorted(held), "ends": sorted(ends)})
            shut = self._closed(key)
            if shut is None:                # (not kept: the others would not know)
                return ...
        note("lidar: there after all, its heights taken but at the %d places given out before and at %d stretches on the "
             "ground" % (len(held), len(also)), key)
        return shut
