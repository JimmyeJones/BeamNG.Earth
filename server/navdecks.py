"""The bridge decks solved by the processes of one server run, for the readers that draw nothing (bug 354).

The AI road graph (blockworker.navgraph) is made again every 400 m for a square of 2.2 km, in whichever road process is
free, and reads the heights of every bridge deck in it. Each process solved those chains itself: 28-55 s for a process's
first graph of a place where the process that made the last one needs 5 (2026-12-28, Baltimore), and the car ran out of
graph. Now a job writes the decks it solved to the run's folder, and the next job reads them, whichever process has it.

Two kinds of files (_KINDS), a JSON of the new parts of one store region (geotiles.CHAIN_Z, in that region's frame) each:
"n", the decks the graph's own store solved (on the ground of the cells planned by then), and "d", those the road tiles'
store solved (the drawn ones: they come before the graph's own). Of a deck two tiles drew, in two processes or again
after a new solve, the one drawn LAST counts: a tile says which decks it draws (begin), its file has the time in its name,
and it is written again when another process has shared decks of the region since. A deck solved with its chain but in no
tile yet counts only while no tile has drawn it.

What is shared is what such a reader takes from a solved part: its spec, line, heights, longitude and structural depth.
Never the piers and trusses: the store the parts go into is the graph's alone ("nav_bridges"), no road tile, block or plan
reads it. A part whose solve read something short is shared WITH its note (BridgeProfiles._note_short), never as a final
one: its reader is short too, as a second reader in the solving process is. Nothing is kept past the run."""
import glob
import itertools
import json
import logging
import os
import threading
import time

import numpy as np

log = logging.getLogger("earthd.navdecks")

ON = os.environ.get("BNE_NAV_DECKS", "on").lower() not in ("off", "0", "false", "no")
FORMAT = 2
_KINDS = ("d", "n")             # (in the order they are read: the drawn decks first)
_SERIAL = itertools.count()


def _folder():
    """(the run's folder of decks, the hash of what the heights depend on in its file names) or None: no server run."""
    import revisit
    import roads
    run = os.environ.get("BNGE_PLAN_RUN")
    if not ON or not run or revisit.CACHE_DIR is None or not revisit.ON:
        return None
    import hashlib
    h = hashlib.sha1(repr((FORMAT, bool(roads.LIDAR_GAPS_ON), revisit.code_key())).encode()).hexdigest()[:12]
    return os.path.join(revisit.CACHE_DIR, "plans", run, "decks"), h


def _name(kind, h, region):
    return f"{kind}{h}_{int(region[0])}_{int(region[1])}_"


def _new_path(folder, kind, h, region):
    # (the time first: a region's files sort in the order they were written)
    return os.path.join(folder, _name(kind, h, region) + f"{time.time_ns():020d}_{os.getpid()}_{next(_SERIAL)}.json")


def _pid_of(name):
    return name.split("_")[4]


def begin(cs):
    """A road tile begins in this process: the parts taken from cs's stores from here to the next save are drawn."""
    if _folder() is None:
        return
    with cs.lock:
        for st in cs.stores.values():       # (a store made meanwhile: blockworker._bridge_setup)
            st._nav_used = set()


def save(cs, kind="n"):
    """The parts the stores of ChainStore cs solved since the last save, a file per region. Returns how many. Never
    raises: what is not shared is solved again."""
    try:
        return _save(cs, kind)
    except Exception as e:
        log.debug("decks not shared: %s: %s", type(e).__name__, e)
        return 0


def _save(cs, kind):
    import roads
    at = _folder()
    if at is None:
        return 0
    with cs.lock:
        stores = list(cs.stores.items())
    n = 0
    for region, st in stores:
        rows = []
        # (another process shared decks of this region since: this tile's go after them)
        other = None
        if kind == "d" and st.__dict__.get("_nav_used"):
            last = st.__dict__.get("_nav_last", "")
            other = any(f > last and _pid_of(f) != str(os.getpid()) for f in map(os.path.basename, glob.glob(
                os.path.join(glob.escape(at[0]), _name(kind, at[1], region) + "*.json"))))
        with st.lock:
            told = st.__dict__.setdefault("_nav_told", {})      # part key -> (what was shared, as drawn)
            used = st.__dict__.get("_nav_used") or ()
            for k in sorted(st.done):
                part, was = st.done[k], told.get(k)
                drawn_ = kind == "d" and k in used
                if was is not None and was[0] is part and (not drawn_ or (was[1] and not other)):
                    continue
                told[k] = (part, drawn_)
                spec, xy, z, lon = part
                if type(xy) is not np.ndarray or type(z) is not np.ndarray:
                    continue            # (a shape rides on its line, roadshape: not said here)
                rows.append((k, spec, xy, z, lon, st.__dict__.get("depth", {}).get(k),
                             st.__dict__.get("short", {}).get(k, (0, 0)), int(drawn_)))
            if kind == "d":
                st._nav_used = set()
        if not rows:
            continue
        data = {"specs": roads._specs_json([r[1] for r in rows]),
                "parts": [[list(k), xy.tolist(), z.tolist(), float(lon), None if d is None else float(d),
                           [int(note[0]), int(note[1])], drawn_] for k, _spec, xy, z, lon, d, note, drawn_ in rows]}
        path = _new_path(at[0], kind, at[1], region)
        roads._run_facts_store(path, data)
        st._nav_last = os.path.basename(path)
        n += len(rows)
    return n


def _read(path):
    """[(key, (spec, xy, z, lon), depth, (n, lidar), drawn by a tile)] of a file; None: not readable."""
    import roads
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        specs = roads._specs_from(data["specs"], len(data["parts"]))
        if specs is None:
            return None
        return [((k[0], k[1]), (sp, np.array(xy, np.float64), np.array(z, np.float64), lon), d, (note[0], note[1]),
                 bool(tile)) for (k, xy, z, lon, d, note, tile), sp in zip(data["parts"], specs)]
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:      # (solved here then, as before)
        log.debug("decks %s: %s: %s", os.path.basename(path), type(e).__name__, e)
        return None


def load(st):
    """What this run's processes shared of store st's region and it has not read yet, into it: the drawn decks in place
    of its own, the other graphs' where it has none. Returns how many parts."""
    at = _folder()
    if at is None:
        return 0
    read = st.__dict__.setdefault("_nav_read", set())
    have = st.__dict__.setdefault("_nav_drawn", {})     # the parts of "d" files -> drawn by a tile
    n = 0
    for kind in _KINDS:
        for path in sorted(glob.glob(os.path.join(glob.escape(at[0]), _name(kind, at[1], st.region) + "*.json"))):
            name = os.path.basename(path)
            if name in read:
                continue
            read.add(name)
            if kind == "n" and _pid_of(name) == str(os.getpid()):       # (this process's own)
                continue
            got = _read(path)
            with st.lock:
                told = st.__dict__.setdefault("_nav_told", {})
                for k, part, d, note, tile in got or ():
                    if (k in have and not tile) or (kind == "n" and k in st.done):
                        continue
                    st.__dict__.setdefault("short", {}).pop(k, None)
                    if note[0] or note[1]:      # (before the part itself: never a part without its note)
                        st._note_short(k, *note)
                    st.done[k] = part
                    st.__dict__.setdefault("depth", {}).pop(k, None)
                    if d is not None:
                        st.__dict__["depth"][k] = d
                    told[k] = (part, False)
                    if kind == "d":
                        have[k] = tile
                    n += 1
    return n


# ---- the open sections of the tunnels (dry mapped tunnels drawn as open roads), for the graph's floors

class Tunnels:
    """The graph's reader of a tunnel ChainView: open_parts as the view gives them, each asked part's rows shared with
    the run's other processes (files of kind "t"; [] too: most tunnels have none). A process solved the harbour's
    tunnels again for its first graph: 8-20 s of it (39.268,-76.627, 2026-12-28)."""

    def __init__(self, view, solved_only=False):
        self.view, self.parts = view, view.parts
        self.solved_only = solved_only      # (the quick graph's: sections nobody has read out yet are left out)

    def open_parts(self, feats, box):
        at = _folder()
        if at is None:
            return self.view.open_parts(feats, box)
        out = []
        for region, (st, todo) in sorted(self.view._todo(feats, box).items()):
            memo = st.__dict__.setdefault("_nav_open", {})      # part key -> (its published key, note, rows)
            missing = [t for t in todo if t[0] not in memo]
            if missing:
                _read_open(at, region, st, memo)
                missing = [t for t in missing if t[0] not in memo]
            if missing and self.solved_only:
                todo = [t for t in todo if t[0] in memo]
            elif missing:
                st.parts_todo(missing, open_=True)              # (their chains, then each part's own rows)
                new = {}
                for t in missing:
                    rows = st.parts_todo([t], open_=True)
                    key = st._canon_key(t[0])
                    new[t[0]] = (key, st.__dict__.get("short", {}).get(key, (0, 0)), rows)
                memo.update(new)
                _save_open(at, region, new)
            rows, seen = [], set()
            for t in todo:
                key, note, got = memo[t[0]]
                if key in seen:                 # (merged copies: one piece once, as parts_todo)
                    continue
                seen.add(key)
                if note[0] or note[1]:
                    import revisit
                    revisit.carry(*note)
                rows += got
            out += self.view._map(st, rows)
        return out


def _save_open(at, region, new):
    import roads
    try:
        rows = [r for _k, (_c, _n, got) in sorted(new.items()) for r in got]
        data = {"specs": roads._specs_json([r[1] for r in rows]),
                "parts": [[list(k), list(c), [int(n[0]), int(n[1])],
                           [[pid, np.asarray(xy, np.float64)[:, :2].tolist(), np.asarray(z, np.float64).tolist(),
                             float(lon)] for pid, _sp, xy, z, lon in got]]
                          for k, (c, n, got) in sorted(new.items())]}
        roads._run_facts_store(_new_path(at[0], "t", at[1], region), data)
    except Exception as e:
        log.debug("tunnel floors not shared: %s: %s", type(e).__name__, e)


def _read_open(at, region, st, memo):
    import roads
    read = st.__dict__.setdefault("_nav_open_read", set())
    for path in sorted(glob.glob(os.path.join(glob.escape(at[0]), _name("t", at[1], region) + "*.json"))):
        name = os.path.basename(path)
        if name in read:
            continue
        read.add(name)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            specs = roads._specs_from(data["specs"], sum(len(p[3]) for p in data["parts"]))
            it = iter(specs)
            got = {(k[0], k[1]): ((c[0], c[1]), (n[0], n[1]),
                                  [(pid, next(it), np.array(xy, np.float64).reshape(-1, 2), np.array(z, np.float64), lon)
                                   for pid, xy, z, lon in rows]) for k, c, n, rows in data["parts"]}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:      # (solved here then)
            log.debug("tunnel floors %s: %s: %s", name, type(e).__name__, e)
            continue
        for k, v in got.items():
            memo.setdefault(k, v)


# ---- read only, in any process (the server's own: deckspans)

_seen = {"at": None, "mtime": None, "files": {}, "parts": {}, "serial": 0}
_mapped = {}            # (frame lat0, lon0) -> (serial, [(id, xy, z, half width, box)])
_lock = threading.Lock()


def drawn(frame, box):
    """[(id, xy (k, 2), z (k,), half width m)] of the drawn bridge decks (the road tiles' own solves, each as drawn
    last) this run's processes have finished, that meet box (x0, y0, x1, y1), all in frame's world (metres). Read only: nothing is
    solved, downloaded or waited for; [] while there are none. The arrays are shared: not to be changed. Nothing new in
    the run's folder: one look at the folder's time and a pass over the decks' boxes."""
    at = _folder()
    if at is None:
        return []
    x0, y0, x1, y1 = box
    with _lock:
        _refresh(at)
        key = (float(frame.lat0), float(frame.lon0))
        got = _mapped.get(key)
        if got is None or got[0] != _seen["serial"]:
            got = _mapped[key] = (_seen["serial"], _to_frame(frame, got[1] if got is not None else {}))
            while len(_mapped) > 4:
                _mapped.pop(next(iter(_mapped)))
        return [d[:4] for d in got[1].values()
                if d[4][0] <= x1 and d[4][2] >= x0 and d[4][1] <= y1 and d[4][3] >= y0]


def _refresh(at):
    """The run folder's new "d" files read (under _lock)."""
    s = _seen
    if s["at"] != at:
        s.update(at=at, mtime=None, files={}, parts={}, serial=s["serial"] + 1)
        _mapped.clear()
    try:
        mtime = os.stat(at[0]).st_mtime_ns
    except OSError:
        return
    if mtime == s["mtime"]:
        return
    s["mtime"] = mtime
    for path in sorted(glob.glob(os.path.join(glob.escape(at[0]), "d" + at[1] + "_*.json"))):
        name = os.path.basename(path)
        if name in s["files"]:
            continue
        s["files"][name] = True
        region, stamp = tuple(int(v) for v in name.split("_")[1:3]), name.split("_")[3]
        for k, part, _d, _note, tile in _read(path) or ():
            old = s["parts"].get(k)                 # (one entry whichever region's store gave it)
            if old is None or (tile and stamp >= old[2]):
                s["parts"][k] = (region, part, stamp if tile else "")
                s["serial"] += 1


def _to_frame(frame, old):
    """Every part in frame's world, what old has of them as it is."""
    import geotiles
    import roads
    out, maps = {}, {}
    for k, (region, part, _stamp) in _seen["parts"].items():
        spec, xy, z, _lon = part
        if spec is None or len(xy) < 2:
            continue
        hit = old.get(k)
        if hit is None or hit[5] is not part:
            mp = maps.get(region)
            if mp is None:
                mp = maps[region] = roads._Mapper(geotiles.frame(region[0], region[1], geotiles.CHAIN_Z), frame)
            p = mp.pts(np.c_[xy[:, :2], z])
            hit = (f"{k[0]}.{k[1]}", p[:, :2].copy(), p[:, 2].copy(), float(spec.width) / 2.0,
                   (float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())), part)
        out[k] = hit
    return out
