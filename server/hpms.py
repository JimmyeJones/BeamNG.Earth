"""US lane counts and speed limits where the map has none: the Highway Performance Monitoring System.

Every state reports its roads from local collectors up to the Federal Highway Administration each year (HPMS): the
through lanes of each stretch, for many the posted speed. OpenStreetMap leaves the lanes out of most small towns' main
streets, which then took two (Pell Avenue in Rocky Mount VA has four, the testers 2026-12-23: "you need a data set for
lane count"). The FHWA serves the year's file per state (geo.dot.gov, public domain); this reads the rows of one
block at a time (a ZOOM tile: 16 map cells), once, and keeps them on disk.

apply (mapdata's _osm_join, after OpenStreetMap's own tags) fills attrs osm_lanes / lane_count and osm_maxspeed of the
roads whose own OSM way says nothing: the row a road runs along (within MATCH_M, MATCH_DEG) at SAMPLES of its length,
MIN_AGREE of them the same. A sample is looked up in the block it lies in, so every cell that draws the road finds the
same. The map's own count or limit always wins; the count osmtags guesses from a same-named way does not.

Checked on 2,900 roads with an OSM count in ten cities (VA, NC, CO, OH, TX, PA, TN; 2026-12-24): the same count, or
one less than OSM's with its turn lane, for 91-97 % in Virginia and Pennsylvania, 63 % in Columbus, the lowest. Of 501
two-way streets it gives four lanes, OSM says three or more for 85 %. An odd count of a two-way road (which side has
the extra lane is not in the data: half of them are mapped with two) is not taken.

Fail safe: a block's rows that cannot be read make the roads as before, in a build that is not kept (the fetcher's
revisit.fault); after DOWN_AFTER failures in a row none of the server's processes asks for DOWN_S (DOWN_FILE), and the
outage is settled for the run's life (outage): the roads take the blocks on the disk and are otherwise as before,
and what is made of them is kept, under keys of its own (identity, in MapData.versions()["hpms"]), so nothing of it is
used once the service is back (Pell Avenue had kept two lanes for good) and nothing is made twice meanwhile: marked
short or kept DOWN_S only, every US road layer was a stand-in, and no plan, block or road tile made of one was kept
(2026-12-26: 186 plans of 13 cells, 289 builds of 91 road tiles, in one evening of an outage). Then one of them asks for one block, beside the builds (_probe), and the service stays left
alone until that has an answer: all of them asked again every DOWN_S, 23 requests of 10 s in the same outage, each
layer waiting its WAIT_S, and a teleport's road plans took 22-27 s longer.

A run's first contact (ready): before the first roads layers are decoded, the block under them is waited for once,
WAIT_S from when it was first asked for. No answer by then, from a service that has not answered lately: the run is
settled as in an outage, at once. Its answers of an error after 10 s each had held a drive's first layers for ~20 s
(WAIT_S for the cell and again for each neighbour its lane sections read) and left them stand-ins for 30 s, and the
lidar read along them came too late to count (bug 373, 2026-12-28). The blocks the run asks for are read on for the
next one (_later).
BNE_HPMS=off: none.
"""
import bisect
import collections
import concurrent.futures
import itertools
import json
import logging
import math
import os
import threading
import time
import urllib.parse
import zlib

import numpy as np
import dmath
import netfetch

log = logging.getLogger("earthd.hpms")

ON = os.environ.get("BNE_HPMS", "on").lower() not in ("off", "0", "false")
YEAR = 2025
VERSION = 2                     # 2: an outage's answers no longer kept for good
HOST = "geo.dot.gov"
URL = "https://geo.dot.gov/server/rest/services/Hosted/HPMS_FULL_{st}_{year}/FeatureServer/0/query?"
FIELDS = "through_lanes,facility_type,speed_limit"
ZOOM = 12                       # one request for ~8 km (0.4-0.9 s, 20-55 kB; a map cell alone took 0.3-0.5 s, and a
                                # first visit asked for 35 of them, 2026-12-24)
SIMPLIFY_DEG = 1e-5             # ~1 m: the lines are only matched against, a quarter of the bytes
PAGE = 2000                     # rows the service gives at once
MAX_PAGES = 10
PAD_DEG = 0.0005                # deg read round a block (~50 m: a sample at its edge finds the line across it)
CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary"}
MATCH_M = 12.0                  # m from a road's sample to the state's line
MATCH_ONEWAY_M = 30.0           # ... a one-way road's: a divided road is often one line in the middle, or on one side
MATCH_COS = 0.94                # (20 degrees)
SAMPLES = (0.3, 0.5, 0.7)       # of the road's length
MIN_AGREE = 2
MIN_LEN_M = 3.0                 # (a street's short pieces between junctions too: one left out pinches it)
MAX_ONEWAY = 6
TWO_WAY = (2, 4, 6)
MPH = (15, 85)
DOWN_AFTER = 3
DOWN_S = 600.0
DOWN_FILE = "down.txt"          # (beside the blocks: its time is when a process found the service down)
DOWN_OLD_S = 3600.0             # s: an outage this old (the server was not running, or not in the US) is forgotten
OUT_FILE = "hpms_out.json"      # (in the run's session folder: the blocks an outage's roads are made with)
LOOK_S = 5.0
MEM_BLOCKS = 64
WAIT_S = 4.0                    # s a roads layer waits for its blocks at most (read on; the layer is a stand-in then)
THREADS = 4
_MAGIC = b"BNEHPMS1"
ONE_WAY_ROAD, TWO_WAY_ROAD, RAMP = 1, 2, 4     # facility_type
GRID_DEG = 0.001        # Rows.near: its grid's step (some 100 m)
GRID_MIN = 32           # fewer segments than this: all measured
GRID_WIDE = 64          # cells: a segment (or an ask) over more of them is not looked up by them


class Rows:
    """A block's rows as segments: seg (n, 4) lon0 lat0 lon1 lat1, val (n, 3) through lanes, facility type, mph (0:
    none)."""

    def __init__(self, seg, val):
        self.seg, self.val = seg, val
        self._grid = None

    def near(self, lon, lat, dlon, dlat, once=True):
        """The numbers, rising, of the segments that may come within dlon, dlat (degrees) of (lon, lat): every one
        that does and some more. None: all of them (few rows). By a grid of GRID_DEG, made at the first ask: match
        measured each road's samples to every segment of the block, 9 of the 40 s of a downtown Atlanta area's plans
        (2026-12-31). once=False: in any order, some of them twice."""
        if len(self.seg) < GRID_MIN:
            return None
        g = self._grid
        if g is None:
            g = self._grid = self._grid_of()
        cells, wide = g
        x0, x1 = math.floor((lon - dlon) / GRID_DEG), math.floor((lon + dlon) / GRID_DEG)
        y0, y1 = math.floor((lat - dlat) / GRID_DEG), math.floor((lat + dlat) / GRID_DEG)
        if (x1 - x0 + 1) * (y1 - y0 + 1) > GRID_WIDE:
            return None
        got = [c for x in range(x0, x1 + 1) for y in range(y0, y1 + 1) if (c := cells.get((x, y))) is not None]
        if len(wide):
            got.append(wide)
        if not got:
            return wide
        if len(got) == 1:
            return got[0]
        return np.unique(np.concatenate(got)) if once else np.concatenate(got)

    def _grid_of(self):
        """({(x, y): the segments whose box is in that cell, rising}, those over more than GRID_WIDE cells)."""
        a = np.floor(np.minimum(self.seg[:, :2], self.seg[:, 2:]) / GRID_DEG)
        b = np.floor(np.maximum(self.seg[:, :2], self.seg[:, 2:]) / GRID_DEG)
        wide = ~((b - a + 1).prod(1) <= GRID_WIDE)
        cells = {}
        for i in np.flatnonzero(~wide).tolist():
            for x in range(int(a[i, 0]), int(b[i, 0]) + 1):
                for y in range(int(a[i, 1]), int(b[i, 1]) + 1):
                    cells.setdefault((x, y), []).append(i)
        return {c: np.asarray(v, np.int64) for c, v in cells.items()}, np.flatnonzero(wide)

    def pack(self):
        body = zlib.compress(np.asarray([len(self.seg)], "<i8").tobytes() + self.seg.astype("<f8").tobytes()
                             + self.val.astype("<i2").tobytes(), 6)
        return _MAGIC + zlib.crc32(body).to_bytes(4, "little") + body

    @classmethod
    def unpack(cls, raw):
        """The Rows of pack()'s bytes; ValueError for anything else (a cut-short or damaged file)."""
        if raw[:8] != _MAGIC or zlib.crc32(raw[12:]) != int.from_bytes(raw[8:12], "little"):
            raise ValueError("not an hpms cell")
        b = zlib.decompress(raw[12:])
        n = int(np.frombuffer(b, "<i8", 1)[0])
        if len(b) != 8 + n * (32 + 6):
            raise ValueError("an hpms cell of another length")
        return cls(np.frombuffer(b, "<f8", 4 * n, 8).reshape(n, 4).astype(np.float64),
                   np.frombuffer(b, "<i2", 3 * n, 8 + 32 * n).reshape(n, 3).astype(np.int64))


def _int(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0
    return int(v) if math.isfinite(v) and 0 <= v < 1000 else 0


def parse(doc):
    """Rows of a query's answer (its "features"); ValueError where it is an error or no answer."""
    if not isinstance(doc, dict) or doc.get("error") or not isinstance(doc.get("features"), list):
        raise ValueError(f"hpms: {str((doc or {}).get('error') if isinstance(doc, dict) else doc)[:200]}")
    segs, vals = [], []
    for f in doc["features"]:
        a = f.get("attributes") or {}
        v = [_int(a.get("through_lanes")), _int(a.get("facility_type")), _int(a.get("speed_limit"))]
        if not v[0] and not v[2]:
            continue
        for p in (f.get("geometry") or {}).get("paths") or ():
            p = np.asarray([q[:2] for q in p], np.float64)
            if len(p) >= 2 and np.isfinite(p).all():
                segs.append(np.concatenate([p[:-1], p[1:]], 1))
                vals.append(np.tile(np.asarray(v, np.int64), (len(p) - 1, 1)))
    if not segs:
        return Rows(np.zeros((0, 4)), np.zeros((0, 3), np.int64))
    return Rows(np.concatenate(segs), np.concatenate(vals))


def lanes_of(through, facility, oneway):
    """A road's lanes from a row's through lanes: a one-way road's from a one-way row or a ramp, half of a two-way
    row's (the state's one line of a divided road); a two-way road's from a two-way row. None: the row does not say."""
    if oneway:
        n = through if facility in (ONE_WAY_ROAD, RAMP) else \
            through // 2 if facility == TWO_WAY_ROAD and through % 2 == 0 else 0
        return n if 1 <= n <= MAX_ONEWAY else None
    return through if facility == TWO_WAY_ROAD and through in TWO_WAY else None


def _agreed(vs):
    """The value MIN_AGREE of vs have, or None."""
    vs = [v for v in vs if v is not None]
    if not vs:
        return None
    v, n = collections.Counter(vs).most_common(1)[0]
    return v if n >= MIN_AGREE else None


def samples(line):
    """[(lon, lat, dx, dy)] at SAMPLES of a road's line ((k, 2) lon/lat): the point and the road's direction there (a
    unit vector, east and north); none for one shorter than MIN_LEN_M."""
    line = np.asarray(line, np.float64)
    if len(line) < 2:
        return []
    # (plain floats: a road has a few points, ten array calls each were most of it; the same operations, the same bits)
    kx, ky = _metres(float(line[0, 1])).tolist()
    line = line[:, :2].tolist()
    dx = [(q[0] - p[0]) * kx for p, q in zip(line, line[1:])]
    dy = [(q[1] - p[1]) * ky for p, q in zip(line, line[1:])]
    seg = [math.sqrt(a * a + b * b) for a, b in zip(dx, dy)]
    cum = [0.0]
    for v in itertools.accumulate(seg):
        cum.append(v)
    if not cum[-1] >= MIN_LEN_M:
        return []
    out = []
    for u in SAMPLES:
        s = u * cum[-1]
        j = min(max(bisect.bisect_left(cum, s) - 1, 0), len(seg) - 1)
        if seg[j] > 0:
            p, q, w = line[j], line[j + 1], (s - cum[j]) / seg[j]
            out.append((p[0] + (q[0] - p[0]) * w, p[1] + (q[1] - p[1]) * w, dx[j] / seg[j], dy[j] / seg[j]))
    return out


def _metres(lat):
    return np.array([111320.0 * dmath.cos(math.radians(lat)), 111320.0])


def nearest(rows, pts, reach):
    """[the number of the row each sample of pts (m, 4) lies along (the nearest within reach (m,) metres of it and
    MATCH_COS of its way, the first of equals), or -1]: match's search for every sample of a block at once, the same
    numbers (a sample at a time it was ~0.1 ms each in a cell's map thread, 22,000 of them in a downtown Chicago area's
    plans, 2026-12-31)."""
    out = np.full(len(pts), -1, np.int64)
    if not len(rows.seg):
        return out.tolist()
    k = np.array([_metres(lat) for lat in pts[:, 1].tolist()], np.float64)
    which, cand = [], []
    for j, ((lon, lat), (kx, ky), r) in enumerate(zip(pts[:, :2].tolist(), k.tolist(), reach.tolist())):
        near = rows.near(lon, lat, r * 1.01 / kx, r * 1.01 / ky, False) if kx > 1.0 else None
        near = np.arange(len(rows.seg)) if near is None else near
        if len(near):
            cand.append(near)
            which.append(np.full(len(near), j, np.int64))
    if not cand:
        return out.tolist()
    which, cand = np.concatenate(which), np.concatenate(cand)
    seg, p, k = rows.seg[cand], pts[which], k[which]
    a = (seg[:, :2] - p[:, :2]) * k
    e = (seg[:, 2:] - seg[:, :2]) * k
    ee = np.maximum((e * e).sum(1), 1e-9)
    t = np.clip(-(a * e).sum(1) / ee, 0.0, 1.0)
    q = a + e * t[:, None]
    dist = (q * q).sum(1)
    along = np.abs(e[:, 0] * p[:, 2] + e[:, 1] * p[:, 3]) / np.sqrt(ee)
    r = reach[which]
    ok = (along >= MATCH_COS) & (dist <= r * r)
    which, cand, dist = which[ok], cand[ok], dist[ok]
    order = np.lexsort((cand, dist, which))
    which = which[order]
    first = np.r_[True, which[1:] != which[:-1]] if len(which) else np.zeros(0, bool)
    out[which[first]] = cand[order][first]
    return out.tolist()


def matches(asked, rows_of):
    """[match of each (samples, one way)] of asked; rows_of(lon, lat) -> (a block's key, its Rows or None)."""
    by = {}
    for n, (pts, oneway) in enumerate(asked):
        for j, p in enumerate(pts):
            key, rows = rows_of(p[0], p[1])
            if rows is not None:
                by.setdefault(key, (rows, [], [], []))
                _r, at, ps, reach = by[key]
                at.append((n, j))
                ps.append(p)
                reach.append(MATCH_ONEWAY_M if oneway else MATCH_M)
    found = {}
    for rows, at, ps, reach in by.values():
        got = nearest(rows, np.array(ps, np.float64), np.array(reach, np.float64))
        for a, b in zip(at, got):
            if b >= 0:
                found[a] = rows.val[b]
    out = []
    for n, (pts, oneway) in enumerate(asked):
        lanes, mph = [], []
        for j in range(len(pts)):
            row = found.get((n, j))
            if row is None:
                continue
            c, ft, v = (int(x) for x in row)
            lanes.append(lanes_of(c, ft, oneway))
            mph.append(v if MPH[0] <= v <= MPH[1] and v % 5 == 0 else None)
        out.append((_agreed(lanes), _agreed(mph)))
    return out


def match(pts, oneway, rows_at):
    """(lanes or None, mph or None) of a road from the rows its samples pts lie along. rows_at(lon, lat): the Rows of
    the block there, or None."""
    lanes, mph = [], []
    reach = MATCH_ONEWAY_M if oneway else MATCH_M
    for lon, lat, dx, dy in pts:
        rows = rows_at(lon, lat)
        if rows is None or not len(rows.seg):
            continue
        k = _metres(lat)
        # (only the segments that can be within reach, a hair more for the rounding: the rest never counted)
        near = rows.near(lon, lat, reach * 1.01 / float(k[0]), reach * 1.01 / float(k[1])) if k[0] > 1.0 else None
        if near is not None and not len(near):
            continue
        seg = rows.seg if near is None else rows.seg[near]
        a = (seg[:, :2] - np.array([lon, lat])) * k
        e = (seg[:, 2:] - seg[:, :2]) * k
        ee = np.maximum((e * e).sum(1), 1e-9)
        t = np.clip(-(a * e).sum(1) / ee, 0.0, 1.0)
        q = a + e * t[:, None]
        dist = (q * q).sum(1)
        along = np.abs(e[:, 0] * dx + e[:, 1] * dy) / np.sqrt(ee)
        dist = np.where((along >= MATCH_COS) & (dist <= reach * reach), dist, np.inf)
        b = int(np.argmin(dist))
        if not np.isfinite(dist[b]):
            continue
        n, ft, v = (int(x) for x in rows.val[b if near is None else near[b]])
        lanes.append(lanes_of(n, ft, oneway))
        mph.append(v if MPH[0] <= v <= MPH[1] and v % 5 == 0 else None)
    return _agreed(lanes), _agreed(mph)


class Source:
    """The blocks' rows: in memory (MEM_BLOCKS), under root, from the service."""

    def __init__(self, raw_dir, fetcher, session=None):
        self.root = os.path.join(raw_dir, "hpms", str(YEAR))
        self.fetcher = fetcher
        self._mem = collections.OrderedDict()
        self._lock = threading.Lock()
        self._locks = [threading.Lock() for _ in range(32)]
        self._pool = None
        self._fails, self._down_until, self._looked, self._due = 0, 0.0, -1e9, False
        self.session = session                  # (the run's folder, pagesdata.session_dir; None: this process's own)
        self._have = self._out_id = None        # (an outage settled, outage(): the block files on the disk then)
        self._out_looked = -1e9
        self._asked, self._answered = None, False   # (ready: the first ask's time; has the service answered here)
        self._latered, self._later_pool = set(), None
        self.stats = {"fetched": 0, "bytes": 0, "failed": 0}

    def ready(self, key, kind="demand", wait=WAIT_S):
        """The run's first contact with the service, before a roads layer in block key is decoded: waits for the block
        until wait s after the first ask of this process, and settles the run without the service when there is no
        answer by then (outage: the one answer of all its processes, and of its whole life). Nothing once the service
        has answered, lately or here, or the run is settled: a block that is late then is tiles' stand-in, as before."""
        if self._answered or self.fetcher is None or getattr(self.fetcher, "offline", False) or self.outage():
            return
        if os.path.exists(self.path(key)) or not self.states_of(key) or self._answers_lately():
            return
        with self._lock:
            if self._asked is None:
                self._asked = time.monotonic()
            end = self._asked + wait
            if self._pool is None:
                self._pool = concurrent.futures.ThreadPoolExecutor(THREADS, thread_name_prefix="hpms")
            fut = self._pool.submit(self.tile, key, kind)
        try:
            fut.result(max(0.0, end - time.monotonic()))
            return
        except concurrent.futures.TimeoutError:
            pass
        except Exception as e:                  # (refused at once: tiles says what that is)
            log.debug("hpms first contact %s: %s: %s", key, type(e).__name__, e)
            with self._lock:
                self._asked = None              # (an answer of a kind: the next ask has its own time)
            return
        if self._answered or self._answers_lately() or self.outage(fresh=True):
            return
        log.warning("hpms: %s has not answered in %.0f s: this run's US lane counts from the map alone, its blocks read "
                    "on for the next", HOST, wait)
        self._settle_now()

    def _answers_lately(self):
        """Has a block come in, in any process, in the last DOWN_S?"""
        try:
            with os.scandir(self.root) as it:
                now = time.time()
                return any(e.name.endswith(".bin") and now - e.stat().st_mtime < DOWN_S for e in it)
        except OSError:
            return False

    def _settle_now(self):
        try:
            have = sorted(f for f in os.listdir(self.root) if f.endswith(".bin"))
        except OSError:
            have = []
        self._settle(self._write_out(have) if self.session is not None else have)

    def _later(self, key, sts):
        """Block key read in the background for the next run, once in this one (it stays out of this run: _absent)."""
        name = os.path.basename(self.path(key))
        with self._lock:
            if name in self._latered:
                return
            self._latered.add(name)
        if os.path.exists(self.path(key)):
            return
        if self.session is not None:            # (one process of the run)
            try:
                os.close(os.open(os.path.join(self.session, "hpms_later_" + name), os.O_CREAT | os.O_EXCL))
            except OSError:
                return

        def run():
            try:
                self._fetch(key, sts, "background")
            except Exception as e:
                log.debug("hpms: %s for the next run: %s: %s", name, type(e).__name__, e)
        with self._lock:                        # (one at a time, never in the layers' own threads)
            if self._later_pool is None:
                self._later_pool = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="hpms-later")
            self._later_pool.submit(run)

    def tiles(self, keys, kind="demand", wait=WAIT_S):
        """({block key: Rows or None}, ok) of the blocks keys, read side by side; ok False: one failed or took longer
        than wait s (it is read on, for the next to ask)."""
        out, todo = {}, {}
        settled = self.outage()
        for k in keys:
            if settled and self._absent(k):     # (no thread's turn waited for: they may all hang on the service)
                out[k] = self.tile(k, kind)
                continue
            with self._lock:
                if tuple(k) in self._mem:
                    out[k] = self._mem[tuple(k)]
                    continue
                if self._pool is None:
                    self._pool = concurrent.futures.ThreadPoolExecutor(THREADS, thread_name_prefix="hpms")
                todo[k] = self._pool.submit(self.tile, k, kind)
        end, ok = time.monotonic() + wait, True
        for k, fut in todo.items():
            out[k] = None
            try:
                out[k] = fut.result(max(0.0, end - time.monotonic()))
            except (netfetch.PolicyDenied, netfetch.BudgetExceeded, netfetch.Offline):
                pass
            except Exception as e:
                log.debug("hpms %s: %s: %s", k, type(e).__name__, e)
                ok = ok and self.down()
        if self.outage() and not settled and any(r is None and self.states_of(k) for k, r in out.items()):
            ok = False              # (found just now: this layer is made again, under the outage's keys)
        return out, ok

    def outage(self, fresh=False):
        """Has this run found the service down (down(); OUT_FILE in pagesdata's session folder: the first process to
        find it settles it for all of them, those started later too; without a session each for itself)? For the run's
        whole life then: what it makes of the roads is made with the blocks on the disk at that time (_have) and no
        other, also when the service is back. fresh (bug 163/175, BNGE_HPMS_ONE_FOLDER): re-read the run's markers now,
        past the LOOK_S throttle, so a process learns at once that the run settled the outage elsewhere (gap b); one
        read at a fetch or a store, never per road."""
        if self._have is not None:
            return True
        now = time.monotonic()
        if fresh:
            self._out_looked = self._looked = -1e9
        if self.session is not None and now - self._out_looked >= LOOK_S:
            self._out_looked = now
            self._settle(self._read_out())
        if self._have is None and self.down():
            self._settle_now()
        return self._have is not None

    def _settle(self, have):
        if have is None:
            return
        with self._lock:
            if self._have is None:
                self._out_id = [VERSION, "out", zlib.crc32("\n".join(have).encode())]
                self._have = frozenset(have)
                log.info("hpms: %s is out: the roads made with the %d blocks on the disk, until the next start", HOST,
                         len(have))

    def _read_out(self):
        try:
            with open(os.path.join(self.session, OUT_FILE), encoding="utf-8") as f:
                return [str(x) for x in json.load(f)]
        except (OSError, ValueError, TypeError):
            return None

    def _write_out(self, have):
        """have as the run's, or the list another process of the run settled first."""
        path = os.path.join(self.session, OUT_FILE)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(have, f)
            try:
                os.link(tmp, path)              # (whole at once, and never over another's)
            except FileExistsError:
                pass
            finally:
                os.remove(tmp)
        except OSError as e:
            log.info("hpms: %s not written: %s", path, e)
        got = self._read_out()
        return have if got is None else got

    def identity(self):
        """What the roads' lane counts are made with, for the keys of what is made of them."""
        return list(self._out_id) if self.outage() else VERSION

    def path(self, key):
        return os.path.join(self.root, f"{key.z}_{key.x}_{key.y}.bin")

    def down(self):
        """Is the service left alone for now (it failed DOWN_AFTER times in a row, here or in another of the server's
        processes: the file DOWN_FILE's time, looked at every LOOK_S)? After DOWN_S still, until a _probe answers
        (_due: one may be sent)."""
        now = time.monotonic()
        if now - self._looked >= LOOK_S:
            self._looked = now
            try:
                age = time.time() - os.path.getmtime(os.path.join(self.root, DOWN_FILE))
            except OSError:
                age = None
            self._due = age is not None and DOWN_S <= age < DOWN_OLD_S
            if age is None or age < 0.0 or age >= DOWN_OLD_S:
                self._down_until = 0.0              # (it answered: the file is gone)
            else:
                self._down_until = now + max(DOWN_S - age, 2.0 * LOOK_S)
        return now < self._down_until

    def _probe(self, key, sts, kind):
        """After an outage's DOWN_S: block key asked for in a thread of its own, by one of the server's processes (the
        one that moves DOWN_FILE away); an answer ends the outage for all of them, a failure starts DOWN_S anew."""
        with self._lock:
            if not self._due:
                return
            self._due = False
        path = os.path.join(self.root, DOWN_FILE)
        mine = f"{path}.{os.getpid()}"
        try:
            os.replace(path, mine)
        except OSError:
            return                                  # (another process's)
        self._say_down()
        try:
            os.remove(mine)
        except OSError:
            pass

        def run():
            try:
                self._fetch(key, sts, kind)
            except Exception as e:
                log.debug("hpms: still no answer: %s: %s", type(e).__name__, e)
                return
            log.info("hpms: %s answers again", HOST)
            try:
                os.remove(path)
            except OSError as e:
                log.debug("hpms: %s", e)
            self._looked = -1e9
        threading.Thread(target=run, name="hpms-probe", daemon=True).start()

    def _say_down(self):
        try:
            os.makedirs(self.root, exist_ok=True)
            with open(os.path.join(self.root, DOWN_FILE), "w") as f:
                f.write("the service did not answer; not asked again for a while after this file's time\n")
        except OSError as e:
            log.debug("hpms: %s", e)

    @staticmethod
    def states_of(key):
        """The states whose files have rows in block key (none outside the US): a grid of 5 x 5 points in it."""
        import signstates
        w, s, e, n = key.bounds()
        la, lo = np.meshgrid(np.linspace(s, n, 5), np.linspace(w, e, 5))
        got = signstates.states(la.ravel(), lo.ravel())
        return sorted({str(x) for x in got.tolist() if x})

    def _absent(self, key):
        """Bug 163/175, gap a (applied unconditionally): once the run has settled the outage, a block not in the frozen
        _have is absent for every process -- also one this process holds in memory or just fetched. Keeps the run's
        answer for a block the same no matter which process, or when, asks; outside an outage, never absent. Not behind
        BNGE_HPMS_ONE_FOLDER: the run's block answer must be uniform whether or not the run merges its plan folder, so
        that merging (the switch) can keep no plan a process could not itself have made."""
        return self.outage() and os.path.basename(self.path(key)) not in self._have

    def _absent_after_fetch(self, key):
        """Gap b (applied unconditionally): having fetched a block, look afresh (past the LOOK_S throttle) for an outage
        the run settled elsewhere while we fetched, then apply gap a. One read per fetch, never per road. The .bin
        stays on disk for a later run; it is only kept out of this run's answer."""
        self.outage(fresh=True)
        return self._absent(key)

    def tile(self, key, kind="demand"):
        """The Rows of block key (a ZOOM tile), or None: outside the US, or the service is down for now. The fetcher's
        errors are raised."""
        k = (key.z, key.x, key.y)
        with self._lock:
            if k in self._mem:
                self._mem.move_to_end(k)
                if not self._absent(key):
                    return self._mem[k]
        if self._absent(key):       # (settled without it: no wait for the lock its unanswered request holds)
            sts = self.states_of(key)
            if sts and self.fetcher is not None:
                if self.down():
                    self._probe(key, sts, kind)
                else:
                    self._later(key, sts)
            return None
        with self._locks[hash(k) % len(self._locks)]:
            with self._lock:
                if k in self._mem and not self._absent(key):
                    return self._mem[k]
            sts = self.states_of(key)
            settled = self.outage()
            rows = self._read(key) if sts and (not settled or os.path.basename(self.path(key)) in self._have) else None
            if sts and rows is None:
                if self.fetcher is None:
                    return None
                if self.down() or settled:      # (down() first: it says when a probe is due)
                    self._probe(key, sts, kind)
                    return None
                rows = self._fetch(key, sts, kind)
                if self._absent_after_fetch(key):   # (the run settled the outage while we fetched: this block is out)
                    return None
            with self._lock:
                self._mem[k] = rows
                while len(self._mem) > MEM_BLOCKS:
                    self._mem.popitem(last=False)
            return rows

    def _read(self, key):
        try:
            with open(self.path(key), "rb") as f:
                return Rows.unpack(f.read())
        except FileNotFoundError:
            return None
        except (OSError, ValueError, zlib.error) as e:
            log.info("hpms: %s: %s, read again", self.path(key), e)
            return None

    def _fetch(self, key, sts, kind):
        w, s, e, n = key.bounds()
        parts = []
        with self._lock:
            self._latered.add(os.path.basename(self.path(key)))     # (asked for: _later asks no second time)
        try:
            for st in sts:
                for page in range(MAX_PAGES):
                    q = {"f": "json", "where": "through_lanes > 0 OR speed_limit > 0", "outFields": FIELDS,
                         "geometry": f"{w - PAD_DEG:.6f},{s - PAD_DEG:.6f},{e + PAD_DEG:.6f},{n + PAD_DEG:.6f}",
                         "geometryType": "esriGeometryEnvelope", "spatialRel": "esriSpatialRelIntersects",
                         "inSR": 4326, "outSR": 4326, "geometryPrecision": 6, "maxAllowableOffset": SIMPLIFY_DEG, "orderByFields": "objectid",
                         "resultOffset": page * PAGE, "resultRecordCount": PAGE}
                    r = self.fetcher.get(URL.format(st=st, year=YEAR) + urllib.parse.urlencode(q), kind=kind,
                                         retry_fault="final")
                    doc = json.loads(r.body)
                    parts.append(parse(doc))
                    self.stats["fetched"] += 1
                    self.stats["bytes"] += len(r.body)
                    if not doc.get("exceededTransferLimit"):
                        break
        except (netfetch.Deferred, netfetch.PolicyDenied, netfetch.BudgetExceeded, netfetch.Offline):
            raise                       # (not the service's failure)
        except Exception as err:
            self.stats["failed"] += 1
            with self._lock:
                self._fails += 1
                if self._fails >= DOWN_AFTER:
                    self._fails, self._down_until, self._looked = 0, time.monotonic() + DOWN_S, time.monotonic()
                    log.warning("hpms: %s does not answer (%s): US lane counts from the map alone for %d min", HOST,
                                type(err).__name__, DOWN_S // 60)
                    self._say_down()
            raise
        with self._lock:
            self._fails = 0
            self._answered = True
        rows = Rows(np.concatenate([p.seg for p in parts]), np.concatenate([p.val for p in parts]))
        self._write(key, rows)
        return rows

    def _write(self, key, rows):
        path = self.path(key)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            os.makedirs(self.root, exist_ok=True)
            with open(tmp, "wb") as f:
                f.write(rows.pack())
            os.replace(tmp, path)
        except OSError as e:
            log.info("hpms: %s not kept: %s", path, e)
            try:
                os.remove(tmp)
            except OSError:
                pass


def identity(md):
    """The lane counts' part of md's (a MapData's) keys: its Source.identity; VERSION without one, False when off."""
    src = getattr(md, "hpms", None)
    return ON and (src.identity() if src is not None else VERSION)


def _known(v):
    """Is an attrs value there (a finite number)?"""
    try:
        return v is not None and math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _own(tags):
    """(lanes, speed): does the road's own OSM way say them?"""
    import roadlanes
    lanes = any(roadlanes.count(tags.get(k)) is not None for k in ("lanes", "lanes:forward", "lanes:backward"))
    return lanes, _known(tags.get("maxspeed"))


def apply(source, f, tags, kind="demand"):
    """Fills f's attrs (module docstring) from source for the roads whose own ways (tags: osmtags' {way id: tags})
    leave them out. True: every block asked has answered (or never will: down, offline, outside the US); False: one
    could not be read now, and those roads are as the map has them."""
    import mapcells
    import osmtags
    import roadlanes
    n = len(f)
    cls = f.attrs.get("class")
    if not ON or source is None or not n or cls is None or f.lonlat is None:
        return True
    want = np.zeros(n, bool)
    for c in sorted(CLASSES):
        want |= np.asarray(cls) == c
    want &= ~roadlanes.links(f)
    ring = f.attrs.get("osm_junction")
    if ring is not None:
        want &= ~roadlanes._equals(ring, n, ("roundabout", "circular"))
    idx = np.flatnonzero(want).tolist()
    if not idx:
        return True
    rec, ow, ms = f.attrs.get("src_record"), f.rules.get("oneway"), f.rules.get("max_speed_kmh")
    one = ow.majors(n) >= 0 if ow is not None and len(ow.feature) else np.zeros(n, bool)
    limit = ms.majors(n) >= 0 if ms is not None and len(ms.feature) else np.zeros(n, bool)
    asked = []                  # (road, its samples, its way has lanes, a limit)
    for i in idx:
        way = osmtags.way_id(str(rec[i])) if rec is not None else None
        has_l, has_v = _own(tags.get(way) or {}) if way is not None else (False, False)
        has_v = has_v or bool(limit[i])
        if has_l and has_v:
            continue
        a = f.coord_off[f.ring_off[f.part_off[i]]]
        b = f.coord_off[f.ring_off[f.part_off[i + 1]]]
        pts = samples(f.lonlat[a:b])
        if pts:
            asked.append((i, pts, has_l, has_v))
    blocks, ok = source.tiles(sorted({mapcells.cell_of(p[1], p[0], ZOOM) for _i, pts, _l, _v in asked for p in pts}),
                              kind)

    def rows_of(lon, lat):
        k = mapcells.cell_of(lat, lon, ZOOM)
        return k, blocks[k]

    lanes, speed = {}, {}
    got = matches([(pts, bool(one[i])) for i, pts, _l, _v in asked], rows_of)
    for (i, pts, has_l, has_v), (m, v) in zip(asked, got):
        if m is not None and not has_l:
            lanes[i] = m
        if v is not None and not has_v:
            speed[i] = v * 1.609344
    f.__dict__["_hpms_lanes"] = sorted(lanes)
    if lanes:
        _fill(f, "osm_lanes", lanes, n)
        if "lane_count" in f.attrs:
            _fill(f, "lane_count", lanes, n)
    if speed:
        _fill(f, "osm_maxspeed", speed, n)
    if lanes or speed:
        roadlanes.invalidate(f)
    return ok


def yield_to(f, filled):
    """Takes back the counts apply gave the roads filled (its f's "_hpms_lanes") that the lane tags, joined after it,
    say something of (lanes:forward without lanes, turn:lanes): the map's own."""
    import roadlanes
    cols = [f.attrs.get(k) for k in ("osm_lane_total", "osm_lanes_forward", "osm_lanes_backward", "osm_turn_lanes",
                                     "osm_turn_lanes_forward", "osm_turn_lanes_backward")]
    cols = [c for c in cols if c is not None]
    back = [i for i in filled or () if any(str(c[i]) not in ("", "nan", "None") for c in cols)]
    if back:
        n = len(f)
        for name in ("osm_lanes", "lane_count"):
            if name in f.attrs:
                _fill(f, name, dict.fromkeys(back, np.nan), n)
        roadlanes.invalidate(f)


def _fill(f, name, got, n):
    old = f.attrs.get(name)
    col = np.full(n, np.nan) if old is None else np.array([float(v) if _known(v) else np.nan
                                                           for v in np.asarray(old).tolist()], np.float64)
    for i, v in got.items():
        col[i] = float(v)
    f.attrs[name] = col
