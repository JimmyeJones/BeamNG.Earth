"""What the places (Overture's POIs) say an unclassed building is (2026-12-22, the BeamMP test round Smith Mountain
Lake): Microsoft's ML outlines carry a height and nothing else, so a Bojangles' came out a two-storey motel block, a
Methodist church a flat brick office and a shopping centre a windowless metal warehouse, while the places layer had
each of them ("restaurant", "christian_place_of_worship", the stores) inside the outline. A footprint with no class
of its own takes the class of the places inside it (or within POI_EDGE_M of its walls, the nearest footprint only).

Only the kinds a footprint's look depends on, and that a home business does not register at a house: places of
Christian worship (a church: its nave, gable and steeple), restaurants (one storey with its sign), hotels and motels,
and stores (retail: shopfronts). Offices, services and agents are left out: a realtor or a contractor registered at
home is common, and a house drawn as an office was the bug."""
import numpy as np

MIN_CONF = 0.6              # a place's confidence at least
POI_EDGE_M = 6.0            # m: a place this near a footprint's walls is its (Meta's points sit at a door or the kerb)
STRIP_SHOPS = 2             # a footprint holding this many stores and restaurants is a strip of them (a church among
                            # them is a storefront congregation's unit, not the building's look)
CLOSED = ("permanently_closed",)

_CHURCH_TAX = ("church", "chapel", "cathedral", "christian")
_RESTAURANT_CATS = {"restaurant", "fast_food_restaurant", "casual_eatery", "cafe", "coffee_shop", "bar", "pub",
                    "bar_and_grill_restaurant", "pizza_restaurant", "diner", "ice_cream_shop", "bakery"}
_HOTEL_CATS = {"hotel", "motel", "resort", "inn", "lodging", "hostel"}
_RETAIL_CATS = {"shopping", "supermarket", "grocery_store", "department_store", "convenience_store", "pharmacy",
                "drugstore", "shopping_center", "shopping_mall", "discount_store", "hardware_store", "clothing_store",
                "home_improvement_store", "furniture_store", "electronics_store", "sporting_goods_store",
                "pet_store", "liquor_store", "dollar_store", "variety_store", "shoe_store", "toy_store", "book_store",
                "food_and_beverage_store", "gift_shop", "flowers_and_gifts_store", "jewelry_store", "retail"}

# the building classes (plan's: CHURCH_CLASSES, SHOP_CLASSES) and their rank when a footprint holds several kinds
KIND_RANK = {"church": 3, "hotel": 2, "restaurant": 1, "retail": 0}


def kind_of(cat, tax):
    """The building class (KIND_RANK's) a place of basic_category cat and taxonomy tax says, or None."""
    cat, tax = str(cat or "").lower(), str(tax or "").lower()
    if cat == "christian_place_of_worship" or (("place_of_worship" in cat or "religious" in cat)
                                               and any(w in tax for w in _CHURCH_TAX)) \
            or tax in ("church", "chapel", "cathedral") or tax.endswith("_church"):
        return "church"
    if cat in _HOTEL_CATS or tax in _HOTEL_CATS:
        return "hotel"
    if cat in _RESTAURANT_CATS or tax.endswith("_restaurant") or tax in _RESTAURANT_CATS:
        return "restaurant"
    if cat in _RETAIL_CATS or tax in _RETAIL_CATS or cat.endswith("_store") or tax.endswith("_store"):
        return "retail"
    return None


def rows(feats):
    """[(row, kind)] of the places layer feats that say a building's class (kind_of; open, MIN_CONF), memoized on it."""
    memo = feats.__dict__.get("_bld_pois")
    if memo is not None:
        return memo
    out = []
    a = feats.attrs
    n = len(feats)
    cat, tax = a.get("basic_category"), a.get("taxonomy")
    conf, st = a.get("confidence"), a.get("operating_status")
    if n and (cat is not None or tax is not None):
        for i in range(n):
            k = kind_of(cat[i] if cat is not None else "", tax[i] if tax is not None else "")
            if k is None:
                continue
            if conf is not None:
                c = conf[i]
                if c is None or not np.isfinite(float(c)) or float(c) < MIN_CONF:
                    continue
            if st is not None and str(st[i] or "") in CLOSED:
                continue
            out.append((i, k))
    feats.__dict__["_bld_pois"] = out
    return out


def points(frame, layers, x0, y0, x1, y1, margin=60.0):
    """[(x, y, kind)] relative to (x0, y0) of the building places (rows) of the places layers within margin of the
    tile box [x0, x1) x [y0, y1) (anchor frame), each place once (by id)."""
    out, seen = [], set()
    for f in layers:
        if f is None or not len(f):
            continue
        rs = rows(f)
        if not rs:
            continue
        idx = np.asarray([r for r, _k in rs], np.int64)
        p0 = np.asarray(f.coord_off, np.int64)[np.asarray(f.ring_off, np.int64)[np.asarray(f.part_off, np.int64)[idx]]]
        ll = np.asarray(f.lonlat, np.float64)[p0]
        e, n_, _u = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], np.zeros(len(ll)))
        e, n_ = np.atleast_1d(np.asarray(e, np.float64)), np.atleast_1d(np.asarray(n_, np.float64))
        for j, (r, k) in enumerate(rs):
            x, y = float(e[j]), float(n_[j])
            if not (x0 - margin <= x < x1 + margin and y0 - margin <= y < y1 + margin):
                continue
            fid = str(f.ids[r])
            if fid in seen:
                continue
            seen.add(fid)
            out.append((x - x0, y - y0, k))
    return out


def _edge_dist(p, ring):
    """Distance (m) from point p to the closed ring's walls."""
    a = ring
    b = np.roll(ring, -1, axis=0)
    d = b - a
    t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0.0, 1.0)
    q = a + d * t[:, None]
    return float(np.sqrt(((q - p) * (q - p)).sum(1)).min())


def _inside(p, ring):
    x, y = p
    xs, ys = ring[:, 0], ring[:, 1]
    xj, yj = np.roll(xs, 1), np.roll(ys, 1)
    c = ((ys > y) != (yj > y)) & (x < (xj - xs) * (y - ys) / np.where(yj - ys == 0, 1e-12, yj - ys) + xs)
    return bool(np.count_nonzero(c) % 2)


def classes(rings, pts):
    """{ring index: (class, places)} of the footprints (rings: (k, 2) arrays, the points' frame) the building places pts
    ([(x, y, kind)]) say: each place to the footprint containing it, else to the nearest within POI_EDGE_M of its walls;
    a footprint's class its places' highest-ranked kind (KIND_RANK: a church's cafe stays a church), "retail" where it
    holds restaurants and stores both (a strip of them); with STRIP_SHOPS of them, a church or a hotel among them does
    not decide it."""
    if not pts or not rings:
        return {}
    boxes = np.asarray([(r[:, 0].min(), r[:, 1].min(), r[:, 0].max(), r[:, 1].max()) for r in rings], np.float64)
    got = {}
    for x, y, k in pts:
        p = np.array([x, y], np.float64)
        near = np.nonzero((boxes[:, 0] - POI_EDGE_M <= x) & (x <= boxes[:, 2] + POI_EDGE_M)
                          & (boxes[:, 1] - POI_EDGE_M <= y) & (y <= boxes[:, 3] + POI_EDGE_M))[0]
        best = None
        for i in near:
            r = rings[i]
            if _inside(p, r):
                best = (0.0, int(i))
                break
            d = _edge_dist(p, r)
            if d <= POI_EDGE_M and (best is None or d < best[0]):
                best = (d, int(i))
        if best is not None:
            got.setdefault(best[1], []).append(k)
    out = {}
    for i, ks in got.items():
        shops = sum(k in ("restaurant", "retail") for k in ks)
        if shops >= STRIP_SHOPS:
            ks = [k for k in ks if k in ("restaurant", "retail")]     # (a storefront church in a strip: the strip)
        top = max(ks, key=lambda k: KIND_RANK[k])
        if len(set(ks)) >= 2 and top in ("restaurant", "retail"):     # (one place listed twice: still itself)
            top = "retail"
        out[i] = (top, len(ks))
    return out
