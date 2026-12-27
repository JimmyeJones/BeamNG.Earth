"""Unmapped paving: the lots round businesses and along parking aisles (the BeamMP test of 2026-12-21, round Smith
Mountain Lake: "no parking lot" at a school, a Bojangles "on sand", stall lines painted on bare dirt, the ground in front
of every shop a lawn or dirt).

Why: OpenStreetMap leaves most small-town lots unmapped (none of the five reported spots has a parking polygon within
150 m; the school has two parking_aisle ways and nothing round them; Bojangles is a lone restaurant point). Sentinel-2
cannot find them either: at 10 m a lot round a 300 m2 restaurant is a few mixed pixels, the colour of the dormant
grass beside it, and genground's s2_paving paved 0-8 % of each real lot.

What: virtual parking polygons (Overture's infrastructure class "parking", subtype "apron"; the ids "apron-...") that
Surface.aprons hands the ground's painters after the mapped ones, never the stall lines' lot_rings, the lots' levelling
(lotlevel.py), the squares' mesh or an aerial photo (which shows the real lot):
- a business's apron: a footprint of at least MIN_AREA_M2 whose class or subtype is a business's (BUS_CLASSES,
  BUS_SUBTYPES), or that holds an open place of a customer-facing category (or is the nearest within PLACE_NEAR_M; a
  home business's are left out: HOME_CATS), gets a star of APRON_RAYS rays from its centre reaching APRON_K *
  sqrt(area) (within APRON_M) past its wall. A footprint with a mapped lot within MAPPED_NEAR_M has its lot and none.
- a parking aisle's pad (OSM service=parking_aisle, outside any mapped lot): its half width and a stall's depth each
  side (parking's aisle_markings put the stalls there), so its stall lines stand on asphalt.
Both stop at what no lot crosses: a street's line, a railway, water, a green land use, HOUSE_CLEAR_M short of a
footprint that is not a business's; a business's rays also where the land cover (WorldCover, 10 m) turns to grass,
trees or crops for SOFT_RUN_M: near a business its built-up ground is paving four times in five, its grass one in three.

A cell's aprons are made from that cell's own layers and end at its edge (a lot reaching into the next cell is cut on
the line), so whatever tile or block asks, and whichever neighbours are cached, a place has the same ones. The obstacles
are drawn into one GRID_M grid of the cell and every ray reads it: the work grows with the cell's footprints, not their
square (one Richmond cell took 11 s of CPU). Made once a cell: one thread makes it while the others wait, kept in memory
(MEMO) and on the disk (the revisit cache, kind "aprons").

A layer not here yet: None, asked for in this module's own thread (never the one that fetches the land cover and roads
by the car), and what is built meanwhile is not kept (the caller's revisit.fault). A source that fails (or has not
answered in GIVE_UP_S) is done without: aprons from the other layers, and what is painted with them is kept, until
RETRY_S later (cell_aprons' until: blockcache's surface_until, revisit.expires).
Deterministic: a function of the cached map data. BNE_APRONS=off: none."""
import io
import logging
import math
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

import dmath
import dnp
import mapcells
import mapgeom
import revisit

log = logging.getLogger("earthd.aprons")

ON = (os.environ.get("BNE_APRONS") or "on").strip().lower() not in ("off", "0", "no", "false")
MIN_AREA_M2 = 150.0
APRON_K = 2.2
APRON_M = (24.0, 90.0)
APRON_RAYS = 48
FRONT_DEG = 50.0            # the rays within this of the way to the nearest street ...
FRONT_REACH_M = 30.0        # ... reach it when it is this near (the lot between the door and the road)
NO_ROAD = frozenset({"footway", "path", "cycleway", "steps", "bridleway", "pedestrian", "track", "corridor"})
LOT_ROAD = frozenset({"service"})       # (driveways and aisles run through a lot: they stop nothing)
GRID_M = 2.0                # the grid's cells, and a ray's steps
AFLOAT = 0.9                # a footprint with this share of it over water stands on it: no lot of its own
INSIDE_N = 16               # samples of each ray inside the walls
STREET_HALF_M = 2.0         # a street's line in the grid (its carriageway is painted over the lot's edge)
RAIL_HALF_M = 4.0
HOUSE_CLEAR_M = 4.0         # a lot stops this short of another (not a business's) footprint
MAPPED_NEAR_M = 10.0        # (to the lot's edge: at 24 m whole city blocks lost their lots, half the recall of Munster)
PLACE_NEAR_M = 6.0          # a place this near a footprint is its, the nearest one's (bldpois.POI_EDGE_M)
MIN_CONF = 0.6
SOFT_CLASSES = (10, 20, 30, 40, 90, 95, 100)     # WorldCover's trees, shrub, grass, crops, wetland, mangrove, moss
SOFT_NEAR_M = 4.0           # (the walls' own mixed pixels)
SOFT_RUN_M = 8.0
AISLE_HALF_M = 3.0          # a parking aisle's half width (genground.SERVICE_HALF) ...
STALL_D_M = 5.5             # ... and a stall's depth (parking.LOT_SPOT_D_M) each side
AISLE_MARGIN_M = 0.5
AISLE_STEP_M = 4.0
MEMO = 128
KIND = "aprons"             # (the revisit cache's)
LAYERS = ("buildings", "roads", "places", "infrastructure", "land_use", "landcover", "water")
GIVE_UP_S = 45.0            # a layer whose download runs this long, or whose source failed, is done without ...
RETRY_S = 1800.0            # ... until this much later, or until it is there
PUT_OFF_S = 300.0           # a layer the fetch limiter keeps putting off is done without after this long ...
PUT_OFF_RETRY_S = 120.0     # ... until this much later
PUT_OFF_WAIT_S = 3.0        # (asked again after this)
FETCH_THREADS = 3           # (the limiter holds each host to its own rate)
RECHECK_S = 1.0             # (a cell still lacking layers: looked at again after this)
BUS_CLASSES = frozenset({
    "commercial", "retail", "office", "industrial", "warehouse", "supermarket", "kiosk", "hotel", "school", "college",
    "university", "kindergarten", "church", "chapel", "cathedral", "mosque", "synagogue", "temple", "religious", "civic",
    "government", "public", "hospital", "fire_station", "police", "post_office", "library", "sports_centre",
    "community_centre", "service", "train_station", "transportation"})
BUS_SUBTYPES = frozenset({"commercial", "industrial", "education", "civic", "religious", "medical", "service",
                          "entertainment", "transportation"})
HOME_CATS = ("real_estate", "contractor", "agent", "consultant", "insurance", "lawyer", "attorney", "photographer",
             "home_service", "professional_service", "landmark", "historic", "park", "lake", "residential",
             "accommodation_rental", "vacation_rental", "structure_and_geography", "event", "farm", "nature",
             "beach", "mountain", "river", "island", "trail", "home_", "personal_service", "freelance")
GREEN_CLASSES = frozenset({"park", "grass", "garden", "cemetery", "golf_course", "pitch", "playground", "recreation_ground",
                           "meadow", "village_green", "nature_reserve", "forest", "wood", "orchard", "vineyard",
                           "farmland", "allotments"})

_memo = OrderedDict()       # (id(md), key) -> (Features, until or None, the layers done without)
_looked = {}                # (id(md), key) -> monotonic time its layers done without were last looked for
_waiting = {}               # (id(md), key) -> (monotonic time looked at, missing list)
_asked = {}                 # (id(md), key, layer) -> its download (_ask)
_lock = threading.Lock()
_building = [threading.Lock() for _ in range(16)]
_pool = None                # the downloads'
_made = None                # settled()'s builds
_making = set()             # ... under way


def _is_business(cls, sub):
    return str(cls or "").lower() in BUS_CLASSES or str(sub or "").lower() in BUS_SUBTYPES


def _customer_place(cat, conf, status):
    cat = str(cat or "").lower()
    if not cat or any(h in cat for h in HOME_CATS):
        return False
    if conf is not None:
        try:
            if not float(conf) >= MIN_CONF:
                return False
        except (TypeError, ValueError):
            return False
    return str(status or "") != "permanently_closed"


def place_points(f):
    """(n, 2) lon/lat of the places layer f's customer-facing places (_customer_place). mapdata.slim_places finds them
    while it has the whole layer decoded and keeps them on the slim one (_apron_places)."""
    if f is None or not len(f):
        return np.zeros((0, 2))
    got = f.__dict__.get("_apron_places")
    if got is not None:
        return got
    a = f.attrs
    n = len(f)
    cat = a.get("basic_category")
    if cat is None:
        return np.zeros((0, 2))
    names, at = np.unique(np.asarray(cat).astype(str), return_inverse=True)
    ok = np.array([_customer_place(c, None, None) for c in names], bool)[at.ravel()]
    if a.get("confidence") is not None:
        try:
            ok &= np.asarray(a["confidence"], np.float64) >= MIN_CONF      # (nan: not)
        except (TypeError, ValueError):
            ok &= np.array([_customer_place("x", c if c is not None else -1.0, None) for c in a["confidence"]], bool)
    if a.get("operating_status") is not None:
        ok &= np.asarray(a["operating_status"]).astype(str) != "permanently_closed"
    part_off, ring_off = np.asarray(f.part_off, np.int64), np.asarray(f.ring_off, np.int64)
    coord_off = np.asarray(f.coord_off, np.int64)
    rows = np.flatnonzero(ok & (part_off[1:n + 1] > part_off[:n]))
    return np.array(np.asarray(f.lonlat)[coord_off[ring_off[part_off[rows]]]], np.float64).reshape(-1, 2)


# ---- the cells' layers ------------------------------------------------------------------------------------------------

def _layer(md, key, layer):
    """The cell's cached layer, or None (absent, unreadable). Decoded for this once: kept in the decoded layers'
    memory only when it was there."""
    if not md.has(key, layer):
        return None
    try:
        if layer == "places":
            import mapdata
            return mapdata.places_of(md, key, "background")
        unkept = getattr(md, "layer_unkept", None)
        if unkept is not None:
            return unkept(key, layer)
        return md.cell(key, layers=(layer,), kind="background").layers.get(layer)
    except Exception as e:      # an unreadable cache file: like a missing one
        log.debug("aprons: %s of %s: %s: %s", layer, key, type(e).__name__, e)
        return None


def missing(md, key):
    """[(cell, layer)] cell_features of key still needs on the disk (as last looked at within RECHECK_S)."""
    with _lock:
        held = _waiting.get((id(md), key))
    if held is not None and time.monotonic() - held[0] < RECHECK_S:
        return list(held[1])
    return [(key, layer) for layer in LAYERS if not md.has(key, layer)]


def _fetch(md, key, layer):
    """One download of the layer. False: put off (the fetch limiter had no room just now: a refusal that passes, the
    source is well); an error: the source failed, or is known to be down."""
    import netfetch
    read = getattr(md, "layer_arrays", None)
    if read is None:                    # (a stand-in map: tests)
        return md.prefetch(key, (layer,)) is not False
    try:
        read(key, layer, "prefetch")
    except (netfetch.Deferred, netfetch.RateLimited):
        return False
    return True


def _ask(md, key, layer):
    """The layer asked for in this module's threads, once at a time. True: done without, asked again a while after that
    (RETRY_S; PUT_OFF_RETRY_S when it was only put off): its source failed, its download has run GIVE_UP_S, or the
    limiter has put it off for PUT_OFF_S. The time it waits here for the other cells' downloads does not count:
    counted (to 2026-12-22), a teleport's third cell on had its healthy layers declared failed before their turn."""
    global _pool
    k = (id(md), key, layer)
    now = time.monotonic()
    with _lock:
        st = _asked.get(k)
        if st is None or (st["gone"] is not None and not st["busy"] and time.time() >= st["again"]):
            # started: the running download's start; first: the first one's; next: not asked before; again: unix time
            st = _asked[k] = {"started": None, "first": None, "next": 0.0, "gone": None, "again": 0.0, "busy": False}
            while len(_asked) > 4096:
                _asked.pop(next(iter(_asked)))
        if st["gone"] is None and st["started"] is not None and now - st["started"] > GIVE_UP_S:
            _gone(st, RETRY_S)
        if st["gone"] is not None:
            return True
        if st["busy"] or now < st["next"]:
            return False
        st["busy"] = True
        if _pool is None:
            _pool = ThreadPoolExecutor(FETCH_THREADS, thread_name_prefix="aprons-fetch")

    def run():
        try:
            if md.has(key, layer):          # (another reader of the map brought it meanwhile)
                return
            t = time.monotonic()
            with _lock:
                st["started"] = t
                st["first"] = st["first"] or t
            if _fetch(md, key, layer):
                if not md.has(key, layer):  # (a stand-in for it only: the source's own is asked for again later)
                    _gone(st, RETRY_S)
            elif time.monotonic() - st["first"] > PUT_OFF_S:
                _gone(st, PUT_OFF_RETRY_S)
            else:
                st["next"] = time.monotonic() + PUT_OFF_WAIT_S
        except Exception as e:
            log.debug("aprons: %s of %s: %s: %s", layer, key, type(e).__name__, e)
            _gone(st, RETRY_S)
        finally:
            st["started"], st["busy"] = None, False
    _pool.submit(run)
    return False


def _gone(st, retry_s):
    st["again"] = time.time() + retry_s
    st["gone"] = time.time()


def _disk_key(md, key):
    try:
        v = md.versions()
    except Exception:
        return None
    return revisit.key(KIND, str(key), sorted((str(a), repr(b)) for a, b in v.items()))


def _load(k):
    got = revisit.load(revisit.CACHE_DIR, KIND, k) if k is not None and revisit.CACHE_DIR is not None else None
    if got is None:
        return None
    try:
        with np.load(io.BytesIO(got[0]["aprons.npz"]), allow_pickle=False) as z:
            return mapgeom.Features.from_arrays("infrastructure", {n: z[n] for n in z.files}, "")
    except Exception:
        return None


def _store(k, f):
    if k is None or revisit.CACHE_DIR is None:
        return
    b = io.BytesIO()
    np.savez(b, **f.to_arrays(""))
    revisit.store(revisit.CACHE_DIR, KIND, k, {"aprons.npz": b.getvalue()})


def cell_features(md, key):
    """cell_aprons' Features."""
    return cell_aprons(md, key)[0]


def ahead(md, keys):
    """What the aprons of these cells read asked for now (a teleport's cells: Surface.ready)."""
    if ON and md is not None:
        for key in keys:
            for layer in LAYERS:
                if not md.has(key, layer):
                    _ask(md, key, layer)


def cell_aprons(md, key):
    """(the aprons and aisle pads of map cell key as infrastructure Features, class "parking", subtype "apron"; until).
    None for the Features while a layer it reads is on its way (asked for here; the caller says revisit.fault): never
    waits for a fetch. until (unix s, else None): made without a source that failed, good till then."""
    if not ON or md is None:
        return None, None
    k = (id(md), key)
    got = _kept(k, md)
    if got is None:
        now = time.monotonic()
        with _lock:
            held = _waiting.get(k)
        if held is not None and now - held[0] < RECHECK_S:
            return None, None
        with _building[hash(k) % len(_building)]:
            got = _kept(k, md)                  # (another thread made it meanwhile)
            if got is None:
                got = _make(md, key, k)
        if got is None:
            return None, None
    return got


def made_aprons(md, key):
    """cell_aprons of a cell whose aprons were made before (this process's, or kept on the disk); (None, None): not
    made yet, and not made here."""
    if not ON or md is None:
        return None, None
    k = (id(md), key)
    got = _kept(k, md)
    if got is None and not missing(md, key):
        feats = _load(_disk_key(md, key))
        if feats is not None:
            got = (feats, None)
            with _lock:
                _memo[k] = (feats, None, ())
    return got if got is not None else (None, None)


def without(md, key):
    """[[z, x, y, layer]] the kept aprons of cell key were made without (their sources failed); a block kept on disk
    with them remembers it (blockcache.py) and is not served any more once they are here."""
    with _lock:
        got = _memo.get((id(md), key))
    return [[int(key.z), int(key.x), int(key.y), layer] for layer in (got[2] if got else ())]


def all_here(md, lack):
    """Whether every layer of a without() list is on the disk now."""
    return bool(lack) and all(md.has(mapcells.CellKey(z, x, y), layer) for z, x, y, layer in lack)


def settled(md, keys):
    """The aprons of these cells ([Features], some empty) once every one is made with all it reads; None before that:
    what is missing is asked for and what can be made is made in a thread of its own (the server's event loop asks:
    a block painted before its lots came, earthd.Connection.roads_refresh). [] when off."""
    global _made
    if not ON or md is None:
        return []
    out, whole = [], True
    for key in keys:
        k = (id(md), key)
        got = _kept(k, md)
        if got is not None and got[1] is None:
            out.append(got[0])
            continue
        whole = False
        if got is not None:         # (made without a layer: good till that comes)
            continue
        with _lock:
            if k in _making:
                continue
            _making.add(k)
            if _made is None:
                _made = ThreadPoolExecutor(1, thread_name_prefix="aprons-made")

        def run(key=key, k=k):
            try:
                cell_aprons(md, key)
            except Exception:
                log.debug("aprons of %s failed", key, exc_info=True)
            finally:
                with _lock:
                    _making.discard(k)
        _made.submit(run)
    return out if whole else None


def reach(feats_list, frame, x0, y0, x1, y1):
    """Whether any of these aprons' boxes reaches the box of frame (m)."""
    for f in feats_list:
        if f is None or not len(f):
            continue
        ll = np.asarray(f.lonlat, np.float64)
        e, n, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], 0.0)
        at = np.asarray(f.coord_off, np.int64)
        at = at[:-1][np.diff(at) > 0]
        lo = [np.minimum.reduceat(np.asarray(v, np.float64), at) for v in (e, n)]
        hi = [np.maximum.reduceat(np.asarray(v, np.float64), at) for v in (e, n)]
        if ((lo[0] < x1) & (hi[0] > x0) & (lo[1] < y1) & (hi[1] > y0)).any():
            return True
    return False


def _kept(k, md=None):
    with _lock:
        got = _memo.get(k)
        if got is None:
            return None
        if got[1] is not None and time.time() >= got[1]:
            del _memo[k]
            return None
        _memo.move_to_end(k)
        now = time.monotonic()
        look = md is not None and got[2] and now - _looked.get(k, -math.inf) >= RECHECK_S
        if look:
            _looked[k] = now
            while len(_looked) > 1024:
                _looked.pop(next(iter(_looked)))
    if look and all(md.has(k[1], layer) for layer in got[2]):
        with _lock:                 # (what it was made without has come: made again now, not RETRY_S on)
            if _memo.get(k) is got:
                del _memo[k]
        return None
    return got[:2]


def _make(md, key, k):
    lack = [layer for layer in LAYERS if not md.has(key, layer)]
    gone = [layer for layer in lack if _ask(md, key, layer)]
    if len(gone) < len(lack):
        with _lock:
            _waiting[k] = (time.monotonic(), [(key, layer) for layer in lack if layer not in gone])
            while len(_waiting) > 1024:
                _waiting.pop(next(iter(_waiting)))
        return None
    with _lock:
        _waiting.pop(k, None)
        until = min((_asked.get((id(md), key, layer)) or {"again": time.time() + RETRY_S})["again"]
                    for layer in gone) if gone else None
    dk = _disk_key(md, key) if not gone else None
    feats = _load(dk)
    if feats is None:
        with revisit.scope() as b:
            try:
                t0 = time.perf_counter()
                feats = _build(md, key)
                log.debug("aprons of %s: %d in %.0f ms", key, len(feats), 1000 * (time.perf_counter() - t0))
                whole = b.complete
            except Exception:           # (no aprons rather than no ground)
                log.debug("aprons of %s failed", key, exc_info=True)
                feats, whole = mapgeom.empty("infrastructure"), False
        if whole and not gone:
            _store(dk, feats)
        elif not whole and until is None:
            until = time.time() + RETRY_S
    got = (feats, until)
    with _lock:
        _memo[k] = (feats, until, tuple(gone))
        while len(_memo) > MEMO:
            _memo.popitem(last=False)
    return got


# ---- the build --------------------------------------------------------------------------------------------------------

class _Grid:
    """The cell in GRID_M squares (row 0 the south edge), its local metres round its centre."""

    def __init__(self, key):
        lon0, lat0, lon1, lat1 = key.bounds()
        self.lat0, self.lon0 = (lat0 + lat1) / 2, (lon0 + lon1) / 2
        self.kx = 111320.0 * dmath.cos(math.radians(self.lat0))
        self.hi = np.array([(lon1 - lon0) / 2 * self.kx, (lat1 - lat0) / 2 * 110574.0])
        self.lo = -self.hi
        self.nx, self.ny = (int(math.ceil(v)) for v in (self.hi - self.lo) / GRID_M)

    def xy(self, lonlat):
        ll = np.asarray(lonlat, np.float64)
        return np.column_stack(((ll[:, 0] - self.lon0) * self.kx, (ll[:, 1] - self.lat0) * 110574.0))

    def lonlat(self, xy):
        return np.column_stack((self.lon0 + xy[:, 0] / self.kx, self.lat0 + xy[:, 1] / 110574.0))

    def box(self):
        return float(self.lo[0]), float(self.lo[1]), float(self.hi[0]), float(self.hi[1])

    def _px(self, xy):
        return [tuple(p) for p in ((xy - self.lo) / GRID_M - 0.5).tolist()]

    def polygons(self, rings, values=None):
        """The grid with rings (local metres) filled, with 1 or their value."""
        im = Image.new("L" if values is None else "I", (self.nx, self.ny), 0)
        d = ImageDraw.Draw(im)
        for i, r in enumerate(rings):
            if len(r) >= 3:
                d.polygon(self._px(r), fill=1 if values is None else int(values[i]))
        return np.asarray(im) if values is not None else np.asarray(im) > 0

    def lines(self, lines, half):
        out = Image.new("L", (self.nx, self.ny), 0)
        d = ImageDraw.Draw(out)
        w = max(int(round(2 * half / GRID_M)), 1)
        for ln in lines:
            if len(ln) >= 2:
                d.line(self._px(ln), fill=1, width=w)
        return np.asarray(out) > 0

    def at(self, a, xy, outside):
        """a's values at points (..., 2); outside the cell: outside."""
        c = np.floor((xy[..., 0] - self.lo[0]) / GRID_M).astype(np.int64)
        r = np.floor((xy[..., 1] - self.lo[1]) / GRID_M).astype(np.int64)
        ok = (c >= 0) & (c < self.nx) & (r >= 0) & (r < self.ny)
        out = np.full(c.shape, outside, a.dtype)
        out[ok] = a[r[ok], c[ok]]
        return out

    def raster(self, r):
        """A lat/lon raster's values at the grid's centres (0 where it has none)."""
        lon = self.lon0 + (self.lo[0] + (np.arange(self.nx) + 0.5) * GRID_M) / self.kx
        lat = self.lat0 + (self.lo[1] + (np.arange(self.ny) + 0.5) * GRID_M) / 110574.0
        c = np.floor((lon - r.x0) / r.dx).astype(np.int64)
        w = np.floor((r.y0 - lat) / r.dy).astype(np.int64)
        h_, w_ = r.data.shape
        out = np.asarray(r.data)[np.ix_(np.clip(w, 0, h_ - 1), np.clip(c, 0, w_ - 1))].copy()
        out[(w < 0) | (w >= h_)] = 0
        out[:, (c < 0) | (c >= w_)] = 0
        return out


def _spread(m, cells):
    """Mask m grown by cells squares each way."""
    out = m.copy()
    for ax in (0, 1):
        a = np.moveaxis(out, ax, 0)
        b = a.copy()
        for k in range(1, cells + 1):
            b[k:] |= a[:-k]
            b[:-k] |= a[k:]
        out = np.moveaxis(b, 0, ax)
    return np.ascontiguousarray(out)


def _outer(f, g, rows):
    """The first rings (local metres) of the polygons rows of f."""
    if not len(rows):
        return []
    part_off, ring_off = np.asarray(f.part_off, np.int64), np.asarray(f.ring_off, np.int64)
    coord_off = np.asarray(f.coord_off, np.int64)
    out = []
    for i in rows:
        p = part_off[i]
        a, b = coord_off[ring_off[p]], coord_off[ring_off[p] + 1]
        out.append(g.xy(np.asarray(f.lonlat)[a:b]))
    return out


def _all_outer(f, g, rows):
    out = []
    for i in rows:
        for part in f.parts(i):
            if part and len(part[0]) >= 3:
                out.append(g.xy(part[0]))
    return out


def _lines(f, g, rows):
    return [g.xy(part[0]) for i in rows for part in f.parts(i) if part and len(part[0]) >= 2]


def _col(f, name):
    v = f.attrs.get(name)
    return np.full(len(f), "") if v is None else np.asarray(v).astype(str)


def _in_set(col, names):
    u, at = np.unique(col, return_inverse=True)
    return np.array([v.lower() in names for v in u], bool)[at.ravel()]


def _build(md, key):
    g = _Grid(key)
    n0 = mapgeom.empty("infrastructure")
    rd = _layer(md, key, "roads")
    blds = _layer(md, key, "buildings")
    rows = np.zeros(0, np.int64)
    if blds is not None and len(blds):
        rows = np.flatnonzero((np.asarray(blds.kind) == mapgeom.POLYGON) & (np.diff(np.asarray(blds.part_off)) > 0))
    aisles = []
    streets = rails = ()
    if rd is not None and len(rd):
        cls, sub = _col(rd, "class"), _col(rd, "subtype")
        line = np.asarray(rd.kind) == mapgeom.LINE
        road = line & np.isin(sub, ("", "road"))
        streets = np.flatnonzero(road & ~_in_set(cls, NO_ROAD | LOT_ROAD))
        rails = np.flatnonzero(line & (sub == "rail") & ~np.isin(cls, ("subway",)))
        aisle = (_col(rd, "subclass") == "parking_aisle") | (_col(rd, "osm_service") == "parking_aisle")
        aisles = [(f"{rd.ids[i]}" + (f"-{j}" if j else ""), ln) for i in np.flatnonzero(line & aisle)
                  for j, ln in enumerate(_on_ground(rd, i, g))]
    if not len(rows) and not aisles:
        return n0

    rings = _outer(blds, g, rows) if len(rows) else []
    bus = (_in_set(_col(blds, "class")[rows], BUS_CLASSES) | _in_set(_col(blds, "subtype")[rows], BUS_SUBTYPES)) \
        if len(rows) else np.zeros(0, bool)
    which = g.polygons(rings, np.arange(1, len(rings) + 1)) if rings else None
    pts = place_points(_layer(md, key, "places"))
    if len(pts) and rings:
        bus[_owners(g, which, g.xy(pts))] = True
    if not bus.any() and not aisles:
        return n0

    # what no lot crosses
    stop = g.lines(_lines(rd, g, streets), STREET_HALF_M) if len(streets) else np.zeros((g.ny, g.nx), bool)
    street = stop
    if len(rails):
        stop = stop | g.lines(_lines(rd, g, rails), RAIL_HALF_M)
    wat = _layer(md, key, "water")
    wet = np.zeros((g.ny, g.nx), bool)
    if wat is not None and len(wat):
        wet = g.polygons(_all_outer(wat, g, np.flatnonzero(np.asarray(wat.kind) == mapgeom.POLYGON)))
        holes = [g.xy(h) for i in np.flatnonzero(np.asarray(wat.kind) == mapgeom.POLYGON) for part in wat.parts(i)
                 for h in part[1:] if len(h) >= 3]
        if holes:
            wet = wet & ~g.polygons(holes)
        stop = stop | wet
    lu = _layer(md, key, "land_use")
    if lu is not None and len(lu):
        stop = stop | g.polygons(_all_outer(lu, g, np.flatnonzero(_in_set(_col(lu, "class"), GREEN_CLASSES)
                                                                  & (np.asarray(lu.kind) == mapgeom.POLYGON))))
    if rings and not bus.all():
        homes = g.polygons([r for r, b in zip(rings, bus) if not b])
        stop = stop | _spread(homes, int(round(HOUSE_CLEAR_M / GRID_M)))
    inf = _layer(md, key, "infrastructure")
    lots = None
    if inf is not None and len(inf):
        lot = np.flatnonzero((_col(inf, "class") == "parking") & (np.asarray(inf.kind) == mapgeom.POLYGON))
        if len(lot):
            lots = g.polygons(_all_outer(inf, g, lot))
    lc = _layer(md, key, "landcover")
    soft = np.isin(g.raster(lc), SOFT_CLASSES) if lc is not None else np.zeros((g.ny, g.nx), bool)

    out = {}
    pick = [i for i in np.flatnonzero(bus) if _area(rings[i]) >= MIN_AREA_M2]
    if pick and lots is not None:
        near = _spread(lots, int(round(MAPPED_NEAR_M / GRID_M)))
        pick = [i for i in pick if not g.at(near, rings[i], False).any()]
    for i, ring in zip(pick, _stars(g, [rings[i] for i in pick], stop, street, soft, wet)):
        if ring is not None:
            out[f"apron-{blds.ids[rows[i]]}"] = ring
    for fid, ln in aisles:
        if lots is not None and g.at(lots, ln, True).all() and g.at(lots, ln, False).any():
            continue
        ring = _aisle_pad(g, ln, stop)
        if ring is not None:
            out[f"apron-aisle-{fid}"] = ring
    ids, geoms = [], []
    for fid in sorted(out):
        ring = mapgeom.clip_ring(np.vstack((out[fid], out[fid][:1])), g.box())
        if ring is not None:
            ids.append(fid)
            geoms.append((mapgeom.POLYGON, [[g.lonlat(ring)]]))
    if not ids:
        return n0
    feats = mapgeom.build("infrastructure", mapgeom.text_column(ids), geoms)
    feats.attrs = {"class": mapgeom.text_column(["parking"] * len(ids)),
                   "subtype": mapgeom.text_column(["apron"] * len(ids))}
    return feats


def _on_ground(rd, i, g):
    """The pieces (local metres) of road i's lines on the ground: not in a tunnel nor on a deck (an underground car
    park's aisles were asphalt on the park or the street over it)."""
    import roads
    off = [(float(a), float(b)) for a, b, kd in roads.tag_level_ranges(rd, i) if kd in ("tunnel", "bridge")]
    out = []
    for part in rd.parts(i):
        if not part or len(part[0]) < 2:
            continue
        ln = g.xy(part[0])
        if not off:
            out.append(ln)
            continue
        d = np.diff(ln, axis=0)
        s = np.concatenate(([0.0], np.cumsum(dnp.hypot(d[:, 0], d[:, 1]))))
        at = 0.0
        for a, b in sorted(off) + [(1.0, 1.0)]:
            u0, u1 = at * s[-1], a * s[-1]
            if u1 - u0 > 0.05:
                u = np.concatenate(([u0], s[(s > u0) & (s < u1)], [u1]))
                out.append(np.column_stack([dnp.interp(u, s, ln[:, k]) for k in (0, 1)]))
            at = max(at, b)
    return out


def _area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * abs(float(dnp.dot(x, np.roll(y, -1)) - dnp.dot(np.roll(x, -1), y)))


def _owners(g, which, pts):
    """The footprints (indices) that hold the points, or are the nearest to them within PLACE_NEAR_M."""
    got = g.at(which, pts, 0)
    k = int(round(PLACE_NEAR_M / GRID_M))
    off = np.array([(dx, dy) for dy in range(-k, k + 1) for dx in range(-k, k + 1)
                    if 0 < dx * dx + dy * dy <= k * k], np.float64)
    off = off[np.lexsort((off[:, 0], off[:, 1], (off * off).sum(1)))] * GRID_M
    lone = np.flatnonzero(got == 0)
    if len(lone):
        ring = g.at(which, pts[lone][:, None, :] + off[None], 0)
        hit = ring > 0
        got[lone] = np.where(hit.any(1), ring[np.arange(len(lone)), hit.argmax(1)], 0)
    return np.unique(got[got > 0]) - 1


def _exits(ring, c, U):
    """Per unit ray U from c: the distance to the ring's farthest edge crossing (0 when none)."""
    e = np.roll(ring, -1, axis=0) - ring
    ac = ring - c
    den = U[:, :1] * e[None, :, 1] - U[:, 1:] * e[None, :, 0]
    ok = np.abs(den) > 1e-12
    dd = np.where(ok, den, 1.0)
    t = (ac[:, 0] * e[:, 1] - ac[:, 1] * e[:, 0])[None, :] / dd
    s = (ac[None, :, 0] * U[:, 1:] - ac[None, :, 1] * U[:, :1]) / dd
    return np.where(ok & (t >= 0) & (s >= 0) & (s <= 1), t, 0.0).max(1)


def _stars(g, rings, stop, street, soft, wet):
    """Per footprint its apron's star ring (local metres), or None. One that stands on the water has none; one that
    hangs over the shore (37.14606,-79.70711) has its land side only."""
    if not rings:
        return []
    ang = np.arange(APRON_RAYS) * (2 * math.pi / APRON_RAYS)
    U = np.column_stack((dnp.cos(ang), dnp.sin(ang)))
    steps = np.arange(GRID_M, APRON_M[1] + GRID_M / 2, GRID_M)
    run = max(int(round(SOFT_RUN_M / GRID_M)), 1)
    out = []
    for i0 in range(0, len(rings), 128):
        part = rings[i0:i0 + 128]
        c = np.array([r.mean(0) for r in part])
        d0 = np.array([_exits(r, ci, U) for r, ci in zip(part, c)])
        base = np.clip(APRON_K * np.sqrt([_area(r) for r in part]), *APRON_M)
        pts = c[:, None, None, :] + (d0[:, :, None, None] + steps[None, None, :, None]) * U[None, :, None, :]
        hit = g.at(stop, pts, False)
        road = g.at(street, pts, False)
        to_road = np.where(road.any(2), steps[road.argmax(2)], np.inf)
        s = g.at(soft, pts, False)
        long = s.copy()
        for k in range(1, run):
            long[:, :, :-k] &= s[:, :, k:]
        long &= steps[None, None, :] > SOFT_NEAR_M
        # (the side facing the nearest street: its rays reach it, the lawn strip along it included)
        near = to_road.argmin(1)
        diff = np.abs((ang[None, :] - ang[near][:, None] + math.pi) % (2 * math.pi) - math.pi)
        front = (diff <= math.radians(FRONT_DEG)) & (to_road <= FRONT_REACH_M)
        reach = np.where(front, np.maximum(base[:, None], to_road), base[:, None])
        end = hit | long | (steps[None, None, :] > reach[:, :, None])
        first = np.where(end.any(2), end.argmax(2), len(steps))        # the first blocked step of each ray
        past = np.where(first > 0, steps[np.maximum(first - 1, 0)], 0.0)
        # (inside the walls: where each ray meets water, for the sides that stand in it)
        share = (np.arange(INSIDE_N) + 0.5) / INSIDE_N
        inside = g.at(wet, c[:, None, None, :] + (d0[:, :, None] * share)[..., None] * U[None, :, None, :], False)
        afloat = (inside * share).sum((1, 2)) > AFLOAT * share.sum() * len(U)
        dry = np.where(inside.any(2), share[inside.argmax(2)] - 0.5 / INSIDE_N, 1.0) * d0
        inwater = (past <= 0) & g.at(wet, pts[:, :, 0], False)
        for j in range(len(part)):
            if afloat[j] or past[j].max() < 2 * GRID_M:
                out.append(None)
            else:                                   # (at least a kerb's width round the wall)
                far = np.where(inwater[j], dry[j], d0[j] + np.maximum(past[j], 1.0))
                out.append(c[j][None, :] + far[:, None] * U)
    return out


def _aisle_pad(g, ln, stop):
    """A ring round an aisle's line: AISLE_HALF_M and a stall's depth each side, less where something stands in the
    way; None for a degenerate line."""
    d = np.diff(ln, axis=0)
    ln = np.vstack([ln[:1], ln[1:][dnp.hypot(d[:, 0], d[:, 1]) > 0.05]])
    if len(ln) < 2:
        return None
    d = np.diff(ln, axis=0)
    L = dnp.hypot(d[:, 0], d[:, 1])
    s = np.concatenate(([0.0], np.cumsum(L)))
    at = np.unique(np.concatenate((s, np.linspace(0.0, s[-1], max(int(math.ceil(s[-1] / AISLE_STEP_M)), 1) + 1))))
    q = np.column_stack([dnp.interp(at, s, ln[:, a]) for a in (0, 1)])
    t = d / L[:, None]
    after = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(t) - 1)
    before = np.clip(np.searchsorted(s, at, side="left") - 1, 0, len(t) - 1)
    tv = t[after] + t[before]
    tv /= np.maximum(dnp.hypot(tv[:, 0], tv[:, 1]), 1e-9)[:, None]
    n = np.column_stack((-tv[:, 1], tv[:, 0]))
    full = AISLE_HALF_M + STALL_D_M + AISLE_MARGIN_M
    off = np.arange(1.0, full + 0.5, 1.0)
    sides = []
    for sg in (1.0, -1.0):
        hit = g.at(stop, q[:, None, :] + sg * off[None, :, None] * n[:, None, :], False)
        half = np.where(hit.any(1), np.maximum(off[hit.argmax(1)] - 1.0, AISLE_HALF_M), full)
        sides.append(q + sg * half[:, None] * n)
    return np.vstack([sides[0], sides[1][::-1]])
