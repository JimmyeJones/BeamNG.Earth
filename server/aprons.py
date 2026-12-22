"""Unmapped paving: the lots round businesses and along parking aisles (the BeamMP test of 2026-12-21, round Smith
Mountain Lake: "no parking lot" at a school, a Bojangles "on sand", stall lines painted on bare dirt, the ground in front
of every shop a lawn or dirt).

Why: OpenStreetMap leaves most small-town lots unmapped (none of the five reported spots has a parking polygon within
150 m; the school has two parking_aisle ways and nothing round them; Bojangles is a lone restaurant point). Sentinel-2
cannot find them either: at 10 m a lot round a 300 m2 restaurant is a few mixed pixels, the colour of the dormant
grass beside it (the six spots' lots 2g - r - b 7-16, the grass round them 14-21, the same chroma), and genground's
s2_paving paved 0-8 % of each real lot (the 1 m orthophoto's paving, tools: lotcheck).

What: virtual parking polygons (Overture's infrastructure class "parking", subtype "apron"; the ids "apron-...") that
Surface.lots hands the painters with the mapped ones (the photo's asphalt, the asphalt layer, the road mask), never the
stall lines' lot_rings:
- a business's apron: a footprint of at least MIN_AREA_M2 whose class or subtype is a business's (BUS_CLASSES,
  BUS_SUBTYPES), or which holds an open place of a customer-facing category (a home business's are left out:
  HOME_CATS), gets a star of APRON_RAYS rays from its centre reaching APRON_K * sqrt(area) (APRON_M) past its wall,
  each stopped short of tree canopy (CANOPY_TREE_M), a green land use (a park, a pitch, a cemetery) or another
  footprint that is not a business's (a house next to a church keeps its yard). A footprint with a mapped lot within
  MAPPED_NEAR_M has its lot and no apron. Scored on the six reported spots against the orthophoto: 33-79 % of each
  real lot paved, half of the apron on it (most of the rest the lawn strips and tan gravel the photo test misses);
  nothing on two residential blocks.
- a parking aisle's pad (OSM service=parking_aisle, outside any mapped lot): its line buffered by its half width and
  one stall's depth each side (parking's aisle_markings put the stalls there), so its stall lines stand on asphalt.

Per map cell (the footprints, places and aisles whose first point lies in it; the canopy and land use of the cell and
its neighbours), memoized. Deterministic: a function of the cached map data. BNE_APRONS=off: none."""
import math
import os
import threading
import time
from collections import OrderedDict

import numpy as np

import dmath
import dnp
import mapcells
import mapgeom

ON = (os.environ.get("BNE_APRONS") or "on").strip().lower() not in ("off", "0", "no", "false")
MIN_AREA_M2 = 150.0
APRON_K = 1.1
APRON_M = (24.0, 70.0)
APRON_RAYS = 48
FRONT_DEG = 50.0            # ... within this of the way to the nearest one
ROAD_REACH_M = 80.0         # a ray that meets a drawn road this near reaches it (the lot meets the street in front)
NO_ROAD = frozenset({"footway", "path", "cycleway", "steps", "bridleway", "pedestrian", "track", "corridor"})
RAY_STEP_M = 2.0
CANOPY_TREE_M = 3
HOUSE_CLEAR_M = 4.0         # a ray stops this short of another (not a business's) footprint
MAPPED_NEAR_M = 25.0
PLACE_NEAR_M = 6.0          # a place this near a footprint's wall is its (bldpois.POI_EDGE_M)
MIN_CONF = 0.6
AISLE_HALF_M = 3.0          # a parking aisle's half width (genground.SERVICE_HALF) ...
STALL_D_M = 5.5             # ... and a stall's depth (parking.LOT_SPOT_D_M) each side
AISLE_MARGIN_M = 0.5
MEMO = 256
RECHECK_S = 2.0           # (a cell still lacking layers: cell_features looks again after this)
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
R_MERC = 6378137.0

_memo = OrderedDict()
_waiting = OrderedDict()    # ((id(md), key) -> (monotonic time, missing list)): cells still lacking layers
_lock = threading.Lock()


def _enu(lat0, lon0, lon, lat):
    kx = 111320.0 * dmath.cos(math.radians(lat0))
    return np.column_stack(((np.asarray(lon, np.float64) - lon0) * kx, (np.asarray(lat, np.float64) - lat0) * 110574.0)), kx


def _lonlat(lat0, lon0, kx, xy):
    return np.column_stack((lon0 + xy[:, 0] / kx, lat0 + xy[:, 1] / 110574.0))


def _ring_dist(ring, pts):
    """Distance (k,) from points (k, 2) to a closed ring's edges."""
    a = ring
    b = np.roll(ring, -1, axis=0)
    ab = b - a
    ab2 = np.maximum((ab * ab).sum(1), 1e-9)
    t = np.clip(((pts[:, None, 0] - a[None, :, 0]) * ab[None, :, 0] + (pts[:, None, 1] - a[None, :, 1]) * ab[None, :, 1])
                / ab2[None, :], 0.0, 1.0)
    return dnp.hypot(a[None, :, 0] + t * ab[None, :, 0] - pts[:, None, 0],
                     a[None, :, 1] + t * ab[None, :, 1] - pts[:, None, 1]).min(1)


def _inside(ring, pts):
    """Even-odd point-in-polygon (k,) of points in a ring."""
    x, y = pts[:, 0][:, None], pts[:, 1][:, None]
    ax, ay = ring[:, 0][None, :], ring[:, 1][None, :]
    bx, by = np.roll(ring[:, 0], -1)[None, :], np.roll(ring[:, 1], -1)[None, :]
    cross = (ay > y) != (by > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xi = ax + (y - ay) * (bx - ax) / np.where(by - ay == 0, 1e-12, by - ay)
    return ((cross & (x < xi)).sum(1) % 2) == 1


def _area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * abs(float(dnp.dot(x, np.roll(y, -1)) - dnp.dot(np.roll(x, -1), y)))


def _ray_exit(ring, c, u):
    """Distance from c along unit u to the ring's farthest edge crossing (0 when none)."""
    a = ring
    b = np.roll(ring, -1, axis=0)
    e = b - a
    den = u[0] * e[:, 1] - u[1] * e[:, 0]
    ok = np.abs(den) > 1e-12
    ac = a - c
    t = np.where(ok, (ac[:, 0] * e[:, 1] - ac[:, 1] * e[:, 0]) / np.where(ok, den, 1.0), -1.0)
    s = np.where(ok, (ac[:, 0] * u[1] - ac[:, 1] * u[0]) / np.where(ok, den, 1.0), -1.0)
    hit = ok & (t >= 0) & (s >= 0) & (s <= 1)
    return float(t[hit].max()) if hit.any() else 0.0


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


def _layer(md, key, layer):
    if md is None or not md.has(key, layer):
        return None
    try:
        return md.cell(key, layers=(layer,), kind="background").layers.get(layer)
    except Exception:           # an unreadable cache file: like a missing one
        return None


def _rings(f, i):
    parts = f.parts(i)
    return [np.asarray(p[0], np.float64) for p in parts if p and len(p[0]) >= 3]


def cell_features(md, key):
    """The aprons and aisle pads of map cell key as infrastructure Features (class "parking", subtype "apron"), or
    None while a layer it reads (missing()) is not cached yet (never waits: nothing is fetched here). Memoized: a
    function of the cached cells, which are complete when it is made."""
    if not ON or md is None:
        return None
    k = (id(md), key)
    with _lock:
        if k in _memo:
            _memo.move_to_end(k)
            return _memo[k]
    now = time.monotonic()
    with _lock:
        held = _waiting.get(k)
    if held is not None and now - held[0] < RECHECK_S:
        return None
    lack = missing(md, key)
    if lack:
        with _lock:
            _waiting[k] = (now, lack)
            while len(_waiting) > MEMO:
                _waiting.popitem(last=False)
        return None
    with _lock:
        _waiting.pop(k, None)
    try:
        feats = _build(md, key)
    except Exception:           # (no aprons rather than no ground)
        import logging
        logging.getLogger("earthd.aprons").debug("aprons of %s failed", key, exc_info=True)
        feats = mapgeom.empty("infrastructure")
    with _lock:
        _memo[k] = feats
        while len(_memo) > MEMO:
            _memo.popitem(last=False)
    return feats


LAYERS = ("buildings", "roads", "places", "infrastructure", "land_use", "canopy")


def _around(key):
    lon0_, lat0_, lon1_, lat1_ = key.bounds()
    return mapcells.cells_for_bbox(lat0_ - 0.002, lon0_ - 0.003, lat1_ + 0.002, lon1_ + 0.003)


def missing(md, key):
    """[(cell, layer)] cell_features of key still needs on the disk (its own and its neighbours'; the list
    cell_features last found for 2 s, RECHECK_S, so a block's many ground calls do not stat 55 files each)."""
    with _lock:
        held = _waiting.get((id(md), key))
    if held is not None and time.monotonic() - held[0] < RECHECK_S:
        return list(held[1])
    return [(k2, layer) for k2 in _around(key) for layer in LAYERS if not md.has(k2, layer)]


def _build(md, key):
    lon0_, lat0_, lon1_, lat1_ = key.bounds()
    lat0, lon0 = (lat0_ + lat1_) / 2, (lon0_ + lon1_) / 2
    around = _around(key)
    # the footprints (this cell's own: their first point in it; the neighbours' as obstacles), the places, mapped lots,
    # green land use and the canopy
    blds, places, mapped, green, aisles, canopies, streets = [], [], [], [], [], [], []
    for k2 in around:
        own = k2 == key
        b = _layer(md, k2, "buildings")
        if b is not None and len(b):
            cls, sub = b.attrs.get("class"), b.attrs.get("subtype")
            for i in range(len(b)):
                for r in _rings(b, i):
                    xy, kx = _enu(lat0, lon0, r[:, 0], r[:, 1])
                    first_in = own and lon0_ <= r[0, 0] < lon1_ and lat0_ <= r[0, 1] < lat1_
                    blds.append((str(b.ids[i]), xy, _is_business(cls[i] if cls is not None else None,
                                                                 sub[i] if sub is not None else None), first_in))
                    break
        p = _layer(md, k2, "places")
        if p is not None and len(p):
            a = p.attrs
            for i in range(len(p)):
                if not _customer_place(a["basic_category"][i] if "basic_category" in a else None,
                                       a["confidence"][i] if "confidence" in a else None,
                                       a["operating_status"][i] if "operating_status" in a else None):
                    continue
                pt = np.asarray(p.parts(i)[0][0], np.float64)[:1]
                places.append(_enu(lat0, lon0, pt[:, 0], pt[:, 1])[0][0])
        inf = _layer(md, k2, "infrastructure")
        if inf is not None and len(inf) and inf.attrs.get("class") is not None:
            for i in np.flatnonzero((inf.attrs["class"].astype(str) == "parking") & (inf.kind == mapgeom.POLYGON)):
                for r in _rings(inf, i):
                    mapped.append(_enu(lat0, lon0, r[:, 0], r[:, 1])[0])
        lu = _layer(md, k2, "land_use")
        if lu is not None and len(lu) and lu.attrs.get("class") is not None:
            for i in np.flatnonzero(np.isin(lu.attrs["class"].astype(str), list(GREEN_CLASSES)) & (lu.kind == mapgeom.POLYGON)):
                for r in _rings(lu, i):
                    green.append(_enu(lat0, lon0, r[:, 0], r[:, 1])[0])
        rd = _layer(md, k2, "roads")
        if rd is not None and len(rd) and rd.attrs.get("class") is not None:
            rc = rd.attrs["class"].astype(str)
            for i in np.flatnonzero(~np.isin(rc, list(NO_ROAD))):
                if rd.attrs.get("subtype") is not None and str(rd.attrs["subtype"][i]) != "road":
                    continue
                for part in rd.parts(i):
                    if part and len(part[0]) >= 2:
                        ln = np.asarray(part[0], np.float64)
                        streets.append(_enu(lat0, lon0, ln[:, 0], ln[:, 1])[0])
        if own:
            if rd is not None and len(rd):
                cls = rd.attrs.get("class")
                sub = rd.attrs.get("osm_service") if "osm_service" in rd.attrs else None
                subcls = rd.attrs.get("subclass")
                for i in range(len(rd)):
                    s = str(subcls[i] if subcls is not None else "") + "|" + str(sub[i] if sub is not None else "")
                    if "parking_aisle" not in s:
                        continue
                    for part in rd.parts(i):
                        if part and len(part[0]) >= 2:
                            ln = np.asarray(part[0], np.float64)
                            aisles.append((str(rd.ids[i]), _enu(lat0, lon0, ln[:, 0], ln[:, 1])[0]))
        canopies.append(_layer(md, k2, "canopy"))
    kx = 111320.0 * dmath.cos(math.radians(lat0))
    place_xy = np.asarray(places, np.float64).reshape(-1, 2)
    ids, geoms = [], []
    others = [(xy, bus) for _, xy, bus, _ in blds]
    seg_a = np.vstack([ln[:-1] for ln in streets]) if streets else np.zeros((0, 2))
    seg_b = np.vstack([ln[1:] for ln in streets]) if streets else np.zeros((0, 2))
    for fid, xy, bus, first_in in blds:
        if not first_in:
            continue
        area = _area(xy)
        if area < MIN_AREA_M2:
            continue
        if not bus and len(place_xy):
            lo, hi = xy.min(0) - PLACE_NEAR_M, xy.max(0) + PLACE_NEAR_M
            near = place_xy[np.all((place_xy >= lo) & (place_xy <= hi), 1)]
            bus = bool(len(near)) and bool((_inside(xy, near) | (_ring_dist(xy, near) <= PLACE_NEAR_M)).any())
        if not bus:
            continue
        if any(_ring_dist(m, xy).min() <= MAPPED_NEAR_M or _inside(m, xy[:1]).any() for m in mapped
               if np.all(m.min(0) <= xy.max(0) + MAPPED_NEAR_M) and np.all(m.max(0) >= xy.min(0) - MAPPED_NEAR_M)):
            continue
        ring = _apron(xy, area, others, green, canopies, lat0, lon0, kx, seg_a, seg_b)
        if ring is not None:
            ids.append(f"apron-{fid}")
            geoms.append((mapgeom.POLYGON, [[_lonlat(lat0, lon0, kx, ring)]]))
    for fid, ln in aisles:
        if any(_inside(m, ln).all() for m in mapped):
            continue
        ring = _buffer_line(ln, AISLE_HALF_M + STALL_D_M + AISLE_MARGIN_M)
        if ring is not None:
            ids.append(f"apron-aisle-{fid}")
            geoms.append((mapgeom.POLYGON, [[_lonlat(lat0, lon0, kx, ring)]]))
    if not ids:
        return mapgeom.empty("infrastructure")
    order = np.argsort(np.array(ids), kind="stable")
    ids = [ids[i] for i in order]
    geoms = [geoms[i] for i in order]
    feats = mapgeom.build("infrastructure", mapgeom.text_column(ids), geoms)
    feats.attrs = {"class": mapgeom.text_column(["parking"] * len(ids)),
                   "subtype": mapgeom.text_column(["apron"] * len(ids))}
    return feats


def _street_hits(c, U, d0, a, b, far):
    """Per ray: the distance past the wall d0 to the first street segment (a -> b) it crosses within far, else inf."""
    out = np.full(len(U), np.inf)
    if not len(a):
        return out
    near = (np.minimum(a, b) <= c + d0.max() + far).all(1) & (np.maximum(a, b) >= c - d0.max() - far).all(1)
    a, b = a[near], b[near]
    if not len(a):
        return out
    e = b - a
    ac = a - c
    for j, u in enumerate(U):
        den = u[0] * e[:, 1] - u[1] * e[:, 0]
        ok = np.abs(den) > 1e-12
        dd = np.where(ok, den, 1.0)
        t = (ac[:, 0] * e[:, 1] - ac[:, 1] * e[:, 0]) / dd
        sp = (ac[:, 0] * u[1] - ac[:, 1] * u[0]) / dd
        hit = ok & (sp >= 0) & (sp <= 1) & (t > d0[j]) & (t <= d0[j] + far)
        if hit.any():
            out[j] = float(t[hit].min()) - d0[j]
    return out


def _apron(xy, area, others, green, canopies, lat0, lon0, kx, seg_a=np.zeros((0, 2)), seg_b=np.zeros((0, 2))):
    """The star ring (k, 2) of a business footprint's apron (local metres), or None. A ray reaches APRON_K * sqrt(area)
    past the wall, or the first drawn street it meets within ROAD_REACH_M (the lot between the door and the road)."""
    base = float(np.clip(APRON_K * math.sqrt(area), *APRON_M))
    c = xy.mean(0)
    ang = np.arange(APRON_RAYS) * (2 * math.pi / APRON_RAYS)
    U = np.column_stack((dnp.cos(ang), dnp.sin(ang)))
    d0 = np.array([_ray_exit(xy, c, u) for u in U])
    street = _street_hits(c, U, d0, seg_a, seg_b, ROAD_REACH_M)
    front = np.zeros(len(U), bool)
    if np.isfinite(street).any():          # (the side facing the nearest street: its rays reach it)
        j = int(np.argmin(street))
        diff = np.abs((ang - ang[j] + math.pi) % (2 * math.pi) - math.pi)
        front = diff <= math.radians(FRONT_DEG)
    ray_reach = np.where(front & np.isfinite(street), np.maximum(base, street), base)
    reach = float(ray_reach.max())
    steps = np.arange(RAY_STEP_M, reach + RAY_STEP_M / 2, RAY_STEP_M)
    pts = c[None, None, :] + (d0[:, None, None] + steps[None, :, None]) * U[:, None, :]      # (rays, steps, 2)
    flat = pts.reshape(-1, 2)
    stop = np.zeros(len(flat), bool)
    box_lo, box_hi = flat.min(0), flat.max(0)
    for oxy, obus in others:
        if obus or oxy is xy or np.any(oxy.min(0) > box_hi + HOUSE_CLEAR_M) or np.any(oxy.max(0) < box_lo - HOUSE_CLEAR_M):
            continue
        stop |= (_ring_dist(oxy, flat) <= HOUSE_CLEAR_M) | _inside(oxy, flat)
    for g in green:
        if np.any(g.min(0) > box_hi) or np.any(g.max(0) < box_lo):
            continue
        stop |= _inside(g, flat)
    if any(r is not None for r in canopies):
        lon = lon0 + flat[:, 0] / kx
        lat = lat0 + flat[:, 1] / 110574.0
        mx = R_MERC * np.radians(lon)
        my = R_MERC * dnp.log(dnp.tan(np.pi / 4 + np.radians(lat) / 2))
        h = _canopy(mx, my, canopies)
        stop |= (h != 255) & (h >= CANOPY_TREE_M)
    stop = stop.reshape(len(U), len(steps)) | (steps[None, :] > ray_reach[:, None])
    first = np.where(stop.any(1), stop.argmax(1), len(steps))      # the first blocked step of each ray
    r = d0 + np.where(first > 0, steps[np.maximum(first - 1, 0)], 0.0)
    r = np.maximum(r, d0 + 1.0)                                     # (at least a kerb's width round the wall)
    if (r - d0).max() < RAY_STEP_M * 2:
        return None
    return c[None, :] + r[:, None] * U


def _canopy(mx, my, rasters):
    out = np.full(mx.shape, 255, np.uint8)
    for r in rasters:
        if r is None:
            continue
        h, w = r.data.shape
        inside = (mx >= r.x0) & (mx < r.x0 + w * r.dx) & (my <= r.y0) & (my > r.y0 - h * r.dy)
        if inside.any():
            out[inside] = r.sample(mx[inside], my[inside])
    return out


def _buffer_line(ln, half):
    """A ring round a polyline (local metres) half wide each side, square ends; None for a degenerate line."""
    d = np.diff(ln, axis=0)
    L = dnp.hypot(d[:, 0], d[:, 1])
    keep = L > 0.05
    if not keep.any():
        return None
    ln = np.vstack([ln[:1], ln[1:][keep]])
    d = np.diff(ln, axis=0)
    t = d / dnp.hypot(d[:, 0], d[:, 1])[:, None]
    tv = np.vstack([t[:1], t[:-1] + t[1:], t[-1:]])
    tv /= np.maximum(dnp.hypot(tv[:, 0], tv[:, 1]), 1e-9)[:, None]
    n = np.column_stack((-tv[:, 1], tv[:, 0]))
    ln = ln.copy()
    ln[0] -= t[0] * half
    ln[-1] += t[-1] * half
    return np.vstack([ln + n * half, (ln - n * half)[::-1]])
