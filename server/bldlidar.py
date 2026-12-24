"""Building heights from the US 3DEP lidar where the map has none (tester finding "big cities don't feel like big
cities", 2026-12-20).

A footprint with no height and no floors in the map is predicted at two to four storeys (buildings.plan). In the
downtowns that is where towers go missing: downtown Norfolk's footprints without data (18 % of the area) came out at a
median 0.59 of the lidar, a 54 m apartment tower at 9.6 m; 10 of 122 buildings 30 m or taller in eight US places were
drawn at a fifth of their height. The lidar the server already reads for bridge decks (roadz: USGS 3DEP's Entwine Point
Tiles on its public bucket, netfetch's policy for that host) measures them: the median of the points over the footprint
(1 m inside its walls; ground, noise, water and vegetation classes left out) above the median of its ground points within
GROUND_R_M around it. Checked against the heights OSM maps in the same eight places (161 footprints), that median reads
0.94 of the mapped height (75 % within 20 % once scaled), buildings.ML_MEAN_SHARE's "3DEP lidar".

Used only for a footprint with neither height nor floors, at least MIN_M2, not a house, a shed or a canopy (a house's
roof under a street tree would read the tree), standing on the ground (no min_height). Fail safe: no 3DEP dataset at the
tile, too many nodes, a datum that does not fit, too few points, or a height under MIN_H_M (built after the survey):
the prediction as before. A read that fails marks the build incomplete (revisit.fault): built again on a later visit.

Cost: one octree depth of the newest dataset, the first with DENSITY points a m2 (~1 MB a 256 m tile, the nodes shared
with the tile's neighbours through roadz's node memory), read only for a tile that has such a footprint. BNE_BLDLIDAR=off:
none. Keyed by the code like every building tile (revisit). The nodes' .laz are kept on disk (NodeCache: <cache>/bldlidar,
CACHE_MB at most, the least recently used dropped first, each file checked by its digest): a new server process reads
them from there instead of the network (a 3DEP node never changes under its dataset's name).
"""
import hashlib
import logging
import math
import os
import threading

import numpy as np

_cache_lock = threading.Lock()
log = logging.getLogger("earthd.bldlidar")

ON = os.environ.get("BNE_BLDLIDAR", "on") != "off"
SRC = "3DEP lidar"              # the height_src it writes (buildings.ML_MEAN_SHARE: a mean height)
DENSITY = 0.3                   # points a m2 the depth read gives at least
MAX_DEPTH = 12
MAX_NODES = 32                  # nodes a tile reads at most (else none: the prediction)
MARGIN_M = 30.0                 # m read round the tile (a footprint's ground ring, one reaching past the edge)
MIN_M2 = 150.0                  # a footprint at least this large
MIN_PTS = 10                    # points inside it at least
GROUND_PTS = 8                  # ground points round it at least
GROUND_R_M = 25.0               # m round it its ground is taken from
SHRINK_M = 1.0                  # m in from its walls the points count (a neighbour's taller wall, an eave)
MIN_H_M = 2.5                   # m: lower is no building at the survey (built since): the prediction
MAX_H_M = 600.0
# A roof lies over its footprint: of the COVER_M squares of it with any point, at least this share has one above half the
# height. A house built after the survey stood on bare ground with a 60 m cell mast in it (Wirtz VA, 2026-12-23): the
# mast's points were its only surface, a windowless 13.6 m block came of them. Of 416 measured footprints there and in
# downtown Norfolk, Richmond and Roanoke (to 116 m) it is the only one this leaves out.
COVER_MIN = 0.3
COVER_M = 4.0
BIN_M = 16.0
SURFACE_OUT = (2, 3, 4, 5, 7, 9, 18)    # ground, vegetation, noise, water, high noise: not a roof
WAIT_S = 30.0                   # s a tile waits for its read at most
CACHE_MB = float(os.environ.get("BNE_BLDLIDAR_CACHE_MB", "512"))   # MB of nodes kept on disk at most (0: none)
CACHE_SUB = os.path.join("bldlidar", "v1")
_MAGIC = b"BNELAZ1\n"


class NodeCache:
    """The nodes' .laz bytes on disk under root (one file each: _MAGIC, the body's SHA-256, the body), max_mb at most.
    A file that is short, foreign or whose digest does not match is removed and read again (get's fetch); a write goes
    to a file of its own and is renamed into place. Over max_mb the least recently used files go (a read touches its
    file), counted per process from one listing at its first use."""

    def __init__(self, root, max_mb=CACHE_MB):
        self.root, self.max_bytes = root, int(max_mb * 1e6)
        self._lock = threading.Lock()
        self._total = None
        self.hits = self.misses = self.damaged = self.evicted = 0

    def path(self, name, k):
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        return os.path.join(self.root, safe, f"{k}.bin")

    def _read(self, p):
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError:
            return None
        head = len(_MAGIC) + 32
        if len(data) < head or data[:len(_MAGIC)] != _MAGIC or \
                hashlib.sha256(data[head:]).digest() != data[len(_MAGIC):head]:
            self.damaged += 1
            try:
                os.remove(p)
            except OSError:
                pass
            return None
        try:
            os.utime(p)                 # (recently used)
        except OSError:
            pass
        return data[head:]

    def get(self, name, k, fetch):
        """Node k of dataset name: from disk, else fetch() (kept)."""
        if self.max_bytes <= 0 or not self.root:
            return fetch()
        p = self.path(name, k)
        if os.path.exists(p):
            got = self._read(p)
            if got is not None:
                self.hits += 1
                return got
        self.misses += 1
        body = fetch()
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "wb") as f:
                f.write(_MAGIC + hashlib.sha256(body).digest() + body)
            os.replace(tmp, p)
            self._added(len(body) + len(_MAGIC) + 32)
        except OSError as e:
            log.debug("bldlidar cache %s: %s", p, e)
        return body

    def _files(self):
        out = []
        for d, _sub, names in os.walk(self.root):
            for n in names:
                if n.endswith(".bin"):
                    fp = os.path.join(d, n)
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    out.append((st.st_mtime, fp, st.st_size))
        return out

    def _added(self, n):
        with self._lock:
            if self._total is None:
                self._total = sum(f[2] for f in self._files())
            else:
                self._total += n
            if self._total <= self.max_bytes:
                return
            files = sorted(self._files())           # (oldest use first)
            self._total = sum(f[2] for f in files)
            for _t, fp, size in files:
                if self._total <= self.max_bytes * 0.9:
                    break
                try:
                    os.remove(fp)
                    self._total -= size
                    self.evicted += 1
                except OSError:
                    pass


_caches = {}


def node_cache(prov):
    """The process's NodeCache under the server's cache folder (roadz's provider's), or None."""
    d = getattr(prov, "dir", None)
    if not d:
        return None
    root = os.path.join(os.path.dirname(os.path.dirname(d)), CACHE_SUB)
    with _cache_lock:
        c = _caches.get(root)
        if c is None:
            c = _caches[root] = NodeCache(root)
        return c


def _depth(ept, bb):
    """The first depth whose nodes over box bb hold DENSITY points a m2 (MAX_DEPTH at most)."""
    for d in range(6, MAX_DEPTH + 1):
        keys = ept.nodes([bb], d)
        if not keys:
            continue
        w = ept.w / 2 ** d
        cols = {k.rsplit("-", 1)[0] for k in keys}          # (a column of nodes over one square: all its Z)
        n = sum(max(ept.hier.get(k, 0), 0) for k in keys)
        if n / (w * w * len(cols)) >= DENSITY:
            return d
    return MAX_DEPTH


def pip(px, py, ring):
    """(n,) bool: points (px, py) inside polygon ring (k, 2) (even-odd). Pure."""
    ring = np.asarray(ring, np.float64)
    xs, ys = ring[:, 0], ring[:, 1]
    ins = np.zeros(len(px), bool)
    j = len(ring) - 1
    for i in range(len(ring)):
        dy = ys[j] - ys[i]
        if dy != 0.0:
            c = ((ys[i] > py) != (ys[j] > py)) & (px < (xs[j] - xs[i]) * (py - ys[i]) / dy + xs[i])
            ins ^= c
        j = i
    return ins


def shrink(ring, d):
    """ring moved d m towards its centroid at each vertex (at most to 0.3 of its distance). Pure."""
    ring = np.asarray(ring, np.float64)
    c = ring.mean(0)
    v = ring - c
    r = np.sqrt((v * v).sum(1))
    k = np.clip(1.0 - d / np.maximum(r, 1e-6), 0.3, 1.0)
    return c + (ring - c) * k[:, None]


class Points:
    """A tile's lidar points in the anchor frame: x, y, z (m, the dataset's datum scaled to metres), ground flag."""

    def __init__(self, x, y, z, ground):
        self.x, self.y, self.z = (np.asarray(v, np.float64) for v in (x, y, z))
        self.ground = np.asarray(ground, bool)
        self.surf = ~self.ground
        self._bins = {}
        if len(self.x):
            kx = np.floor(self.x / BIN_M).astype(np.int64)
            ky = np.floor(self.y / BIN_M).astype(np.int64)
            order = np.lexsort((ky, kx))
            keys = np.stack([kx[order], ky[order]], 1)
            cut = np.flatnonzero(np.any(np.diff(keys, axis=0) != 0, axis=1)) + 1
            for s, e in zip(np.r_[0, cut], np.r_[cut, len(order)]):
                self._bins[(int(keys[s, 0]), int(keys[s, 1]))] = order[s:e]

    def _near(self, x0, y0, x1, y1):
        got = [self._bins[(i, j)] for i in range(int(math.floor(x0 / BIN_M)), int(math.floor(x1 / BIN_M)) + 1)
               for j in range(int(math.floor(y0 / BIN_M)), int(math.floor(y1 / BIN_M)) + 1) if (i, j) in self._bins]
        return np.sort(np.concatenate(got)) if got else np.zeros(0, np.int64)

    def _squares(self, i):
        """The COVER_M squares the points i lie in."""
        return np.unique(np.stack([np.floor(self.x[i] / COVER_M), np.floor(self.y[i] / COVER_M)], 1), axis=0)

    def height(self, ring):
        """The footprint's height (m: the median of the points over it, SHRINK_M inside its walls, above the median
        of its ground within GROUND_R_M), or None (too few points, under MIN_H_M / over MAX_H_M, or a mast's
        points and no roof: COVER_MIN). ring (k, 2) in the anchor frame."""
        ring = np.asarray(ring, np.float64)[:, :2]
        x0, y0 = ring.min(0)
        x1, y1 = ring.max(0)
        idx = self._near(x0 - GROUND_R_M, y0 - GROUND_R_M, x1 + GROUND_R_M, y1 + GROUND_R_M)
        if not len(idx):
            return None
        inner = shrink(ring, SHRINK_M)
        s = idx[self.surf[idx]]
        s = s[pip(self.x[s], self.y[s], inner)] if len(s) else s
        g = idx[self.ground[idx]]
        if len(g):
            gx, gy = self.x[g], self.y[g]
            g = g[(gx >= x0 - GROUND_R_M) & (gx <= x1 + GROUND_R_M) & (gy >= y0 - GROUND_R_M) & (gy <= y1 + GROUND_R_M)]
            bare = g[pip(self.x[g], self.y[g], inner)] if len(g) else g
            g = g[~pip(self.x[g], self.y[g], ring)] if len(g) else g
        if len(s) < MIN_PTS or len(g) < GROUND_PTS:
            return None
        ground = float(np.median(self.z[g]))
        h = float(np.median(self.z[s])) - ground
        if not MIN_H_M <= h <= MAX_H_M:
            return None
        up = s[self.z[s] - ground > h / 2]
        if len(self._squares(up)) < COVER_MIN * len(self._squares(np.concatenate([s, bare]))):
            return None
        return h




class Lazy:
    """A tile's lidar, read on its first height() (only a tile with a footprint that needs one reads it). frame, the
    tile's box (anchor frame), elev(lat, lon): the ground the datum is fitted to."""

    def __init__(self, frame, x0, y0, x1, y1, elev):
        self.frame, self.box, self.elev = frame, (x0, y0, x1, y1), elev
        self._pts, self._done, self._lock = None, False, threading.Lock()
        self.stats = {"nodes": 0, "bytes": 0, "points": 0, "dataset": None}

    def points(self):
        with self._lock:
            if not self._done:
                self._done = True
                try:
                    self._pts = self._read()
                except Exception as e:      # (a read failed: this build without it, built again later)
                    log.info("bldlidar: %s: %s", type(e).__name__, e)
                    import revisit
                    revisit.fault()
                    self._pts = None
            return self._pts

    def height(self, ring):
        """height of ring (anchor frame) or None."""
        p = self.points()
        return p.height(ring) if p is not None else None

    def _read(self):
        import roadz
        prov = roadz.PROVIDER
        if not ON or prov is None or not roadz.LIDAR_ON:
            return None
        import fast
        x0, y0, x1, y1 = self.box
        m = MARGIN_M
        la, lo, _ = self.frame.enu_to_geodetic(np.array([x0 - m, x1 + m, x0 - m, x1 + m], np.float64),
                                               np.array([y0 - m, y0 - m, y1 + m, y1 + m], np.float64), 0.0)
        clat, clon = float(np.mean(la)), float(np.mean(lo))
        names = roadz.lidar_datasets(clat, clon)
        if not names:
            return None
        mx, my = roadz.merc_xy(np.asarray(la, np.float64), np.asarray(lo, np.float64))
        bb = (float(mx.min()), float(my.min()), float(mx.max()), float(my.max()))
        for name in names[:2]:
            ept = prov._ept_of(name)
            d = _depth(ept, bb)
            nodes = ept.nodes([bb], d)
            if not nodes or len(nodes) > MAX_NODES:
                continue
            P, C = [], []
            cache = node_cache(prov)

            def body_of(k, name=name):
                fetch = lambda: prov._node_bytes(name, k)
                return cache.get(name, k, fetch) if cache is not None else fetch()
            # (the nodes read side by side on roadz's pool, decoded in node order)
            for k, body in zip(nodes, prov._node_pool().map(body_of, nodes)):
                self.stats["bytes"] += len(body)
                p, c = fast._ef.las_decode(body, list(bb))
                if len(p):
                    P.append(p)
                    C.append(c)
            self.stats["nodes"] += len(nodes)
            if not P:
                continue
            xyz, cls = np.concatenate(P), np.concatenate(C)
            plat, plon = roadz.merc_ll(xyz[:, 0], xyz[:, 1])
            gi = np.flatnonzero(cls == 2)
            if len(gi) > 4000:
                gi = gi[:: int(math.ceil(len(gi) / 4000))]
            fit = roadz.datum_fit(xyz[gi, 2], np.asarray(self.elev(plat[gi], plon[gi]), np.float64)) \
                if len(gi) else None
            if fit is None:
                continue
            scale = fit[0]
            e, n, _ = self.frame.geodetic_to_enu(plat, plon, 0.0)
            keep = ~np.isin(cls, [c for c in SURFACE_OUT if c != 2])
            self.stats.update(points=int(keep.sum()), dataset=name)
            return Points(np.asarray(e)[keep], np.asarray(n)[keep], xyz[keep, 2] * scale, (cls == 2)[keep])
        return None
