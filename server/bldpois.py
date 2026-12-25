"""What the places (Overture's POIs) say an unclassed building is (2026-12-22, the BeamMP test round Smith Mountain
Lake): Microsoft's ML outlines carry a height and nothing else, so a Bojangles' came out a two-storey motel block, a
Methodist church a flat brick office and a shopping centre a windowless metal warehouse, while the places layer had
each of them ("restaurant", "christian_place_of_worship", the stores) inside the outline. A footprint with no class
of its own takes the class of the places inside it (or within POI_EDGE_M of its walls, the nearest footprint only).
Each map cell gives its places to its buildings once, among all of them, classed or not (cell_owners): a place
inside a building is that building's alone, and a building's class is the same whichever tile, near or far, asks.

Only the kinds a footprint's look depends on, and that a home business does not register at a house: places of
Christian worship (a church: its nave, gable and steeple), restaurants (one storey with its sign), hotels and motels,
and stores (retail: shopfronts). Offices, services and agents are left out: a realtor or a contractor registered at
home is common, and a house drawn as an office was the bug."""
import numpy as np

MIN_CONF = 0.6              # a place's confidence at least
POI_EDGE_M = 6.0            # m: a place this near a footprint's walls is its (Meta's points sit at a door or the kerb)
POI_TIE_M = 1.0             # m: ... unless a second footprint is within this as near (shared walls: neither)
POI_CELL_PAD_M = 120.0      # m: a tile reads the places of the cells this far round it (its buildings' other cells)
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

# Who else is in a church's building. A congregation that rents a unit of a strip, an office block or a hall is one of
# its tenants (Crosspointe Church between a flooring store and a massage studio, Wirtz VA, 2026-12-23: the strip was
# drawn with a steeple). Of 40 shared buildings in Roanoke, Norfolk, Lynchburg, Danville and Rocky Mount every real
# church had at most one unrelated place (a caterer, a yoga class) besides a church's own kinds (_CHURCH_KIN); the
# others had CHURCH_TENANTS of them or more, or are a place no church is (_HOST_CATS).
TENANT = "tenant"           # rows' kind of any other place: it only says that a church is not alone here
HOST = "host"
CHURCH_TENANTS = 2
CHURCH_NEAR_M = 80.0        # m: only the places this near a church are read for it (a city cell has thousands of others)
_HOST_CATS = {"stadium_arena", "gas_station", "movie_theater", "shopping_center", "shopping_mall"}
_CHURCH_KIN = ("religious", "worship", "church", "christian", "ministry", "school", "seminary", "learning", "education",
               "child", "day_care", "family_service", "youth", "civic_organization", "charity", "community", "non_profit",
               "nonprofit", "social", "park", "cemetery", "historic", "landmark", "food_bank", "wedding", "event")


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


def _company_of(cat, tax):
    """What a place kind_of knows no building class for says of a church in its building: HOST, TENANT, or None (a
    church's own: its preschool, its charity; or a place of no known kind)."""
    cat, tax = str(cat or "").lower(), str(tax or "").lower()
    if cat in _HOST_CATS or tax in _HOST_CATS:
        return HOST
    if not (cat or tax) or any(w in cat or w in tax for w in _CHURCH_KIN):
        return None
    return TENANT


def _near_churches(feats, rs):
    """rows without the TENANTs and HOSTs farther than CHURCH_NEAR_M from every church's place."""
    ch = [r for r, k in rs if k == "church"]
    co = [r for r, k in rs if k in (TENANT, HOST)]
    if not co:
        return rs
    near = set()
    if ch:
        import dmath
        ll = np.asarray(feats.lonlat, np.float64)[np.asarray(feats.coord_off, np.int64)[
            np.asarray(feats.ring_off, np.int64)[np.asarray(feats.part_off, np.int64)[:-1]]]]
        k_ = np.array([111320.0 * dmath.cos(float(ll[0, 1]) * 0.017453292519943295), 111320.0])
        c, o = ll[ch] * k_, ll[co] * k_
        for p in c:
            d = o - p
            near.update(np.asarray(co)[(d * d).sum(1) <= CHURCH_NEAR_M * CHURCH_NEAR_M].tolist())
    return [(r, k) for r, k in rs if k not in (TENANT, HOST) or r in near]


def rows(feats):
    """[(row, kind)] of the places layer feats that say a building's class (kind_of; open, MIN_CONF) or who shares it
    with a church (_company_of), memoized on it."""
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
            ct = (cat[i] if cat is not None else "", tax[i] if tax is not None else "")
            k = kind_of(*ct) or _company_of(*ct)
            if k is None:
                continue
            if conf is not None:
                c = conf[i]
                if c is None or not np.isfinite(float(c)) or float(c) < MIN_CONF:
                    continue
            if st is not None and str(st[i] or "") in CLOSED:
                continue
            out.append((i, k))
    out = _near_churches(feats, out)
    feats.__dict__["_bld_pois"] = out
    return out


def _decide(ks):
    """(class, places) of a footprint holding the places of kinds ks: their highest-ranked kind (KIND_RANK: a church's
    cafe stays a church), "retail" where it holds restaurants and stores both (a strip of them); with STRIP_SHOPS of
    them, a church or a hotel among them does not decide it; nor does a church among CHURCH_TENANTS unrelated places,
    in a hotel or a HOST. None: they say nothing of it (TENANTs alone)."""
    full, n_all = ks, len(ks)
    others = [k for k in ks if k not in (TENANT, HOST)]
    guest = "church" in ks and (sum(k not in ("church", HOST) for k in ks) >= CHURCH_TENANTS
                                or HOST in ks or "hotel" in ks)
    ks = [k for k in others if k != "church"] if guest else others
    if not ks:
        return None
    if guest and all(k in ("restaurant", "retail") for k in ks):
        # (a strip, every unit of it counts; one shop among a city hall's or a YMCA's many places makes no strip)
        return ("retail", n_all) if 2 * len(ks) >= n_all - full.count("church") else None
    shops = sum(k in ("restaurant", "retail") for k in ks)
    if shops >= STRIP_SHOPS:
        ks = [k for k in ks if k in ("restaurant", "retail")]     # (a storefront church in a strip: the strip)
    top = max(ks, key=lambda k: KIND_RANK[k])
    if len(set(ks)) >= 2 and top in ("restaurant", "retail"):     # (one place listed twice: still itself)
        top = "retail"
    return top, len(ks)


def _unclassed(v):
    return str(v if v is not None else "").lower() in ("", "yes", "none", "nan")


def assign(rings, classed, pts):
    """{footprint index: [kinds]} of the building places pts ([(x, y, kind)], metres) among ALL the footprints round
    them (rings: one (k, 2) array or a list of part rings each; classed[i]: the map gives it a class of its own).
    A place inside a footprint is that footprint's alone (a classed one keeps its own class: the place is used up);
    outside every footprint it is the nearest one's within POI_EDGE_M of its walls, unless a second one is within
    POI_TIE_M as near (a place on a street of shared walls says nothing of which), likewise used up by a classed one.
    Only unclassed footprints are in the result. (2026-12-22 review: given only one tile's unclassed footprints, the
    house beside a church took the church's place when the church was classed or in the next tile.)"""
    out = {}
    if not pts or not rings:
        return out
    parts, owner = [], []
    for i, r in enumerate(rings):
        for q in ([r] if isinstance(r, np.ndarray) and r.ndim == 2 else r):
            q = np.asarray(q, np.float64)[:, :2]
            if len(q) >= 3:
                parts.append(q)
                owner.append(i)
    if not parts:
        return out
    owner = np.asarray(owner, np.int64)
    a = np.concatenate(parts)
    b = np.concatenate([np.concatenate((q[1:], q[:1])) for q in parts])
    d = b - a
    dd = np.maximum((d * d).sum(1), 1e-12)
    n_e = np.asarray([len(q) for q in parts], np.int64)
    e0 = np.r_[0, np.cumsum(n_e)[:-1]]
    pbox = np.asarray([(q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()) for q in parts], np.float64)
    area = np.zeros(len(rings))
    for q, i in zip(parts, owner):
        area[i] += abs(float((q[:, 0] * np.r_[q[1:, 1], q[:1, 1]] - np.r_[q[1:, 0], q[:1, 0]] * q[:, 1]).sum())) / 2
    e = POI_EDGE_M
    for x, y, k in pts:
        cand = np.nonzero((pbox[:, 0] - e <= x) & (x <= pbox[:, 2] + e) & (pbox[:, 1] - e <= y) & (y <= pbox[:, 3] + e))[0]
        if not len(cand):
            continue
        idx = np.concatenate([np.arange(e0[c], e0[c] + n_e[c]) for c in cand])
        starts = np.r_[0, np.cumsum(n_e[cand])[:-1]]
        pa, pd_ = a[idx], d[idx]
        t = np.clip(((x - pa[:, 0]) * pd_[:, 0] + (y - pa[:, 1]) * pd_[:, 1]) / dd[idx], 0.0, 1.0)
        qx, qy = pa[:, 0] + pd_[:, 0] * t - x, pa[:, 1] + pd_[:, 1] * t - y
        dist = np.minimum.reduceat(np.sqrt(qx * qx + qy * qy), starts)
        ys, yj = pa[:, 1], pa[:, 1] + pd_[:, 1]
        dy = np.where(yj - ys == 0, 1e-12, yj - ys)
        cross = ((ys > y) != (yj > y)) & (x < pd_[:, 0] * (y - ys) / dy + pa[:, 0])
        ins = (np.add.reduceat(cross.astype(np.int64), starts) % 2).astype(bool)
        # (per footprint: inside any of its parts; its nearest part's walls)
        fown = owner[cand]
        inside = sorted(set(int(f) for f in fown[ins]))
        if inside:
            if any(classed[f] for f in inside):
                continue                    # (a classed building's place: its own class)
            i = min(inside, key=lambda f: (area[f], f))     # (an outline inside another's)
        else:
            best = {}
            for f, dv in zip(fown.tolist(), dist.tolist()):
                if dv <= e and dv < best.get(f, np.inf):
                    best[f] = dv
            if not best:
                continue
            ds = sorted((dv, f) for f, dv in best.items())
            if len(ds) > 1 and ds[1][0] - ds[0][0] < POI_TIE_M:
                continue
            i = ds[0][1]
            if classed[i]:
                continue
        out.setdefault(i, []).append(k)
    return out


def classes(rings, pts, classed=None):
    """{ring index: (class, places)} (_decide) of the unclassed footprints among rings the places pts say (assign;
    classed: per ring, None: none classed)."""
    got = assign(rings, classed if classed is not None else [False] * len(rings), pts)
    return {i: d for i, d in ((i, _decide(ks)) for i, ks in got.items()) if d is not None}


def cell_owners(places, buildings):
    """{building id: [kinds]} of one map cell: its building places (rows) given to its buildings (assign, every
    footprint of the cell, classed or not), in a local frame of the cell's own (the same answer for whichever tile, near
    or far, asks). Memoized on the buildings layer (for that places layer)."""
    if places is None or buildings is None or not len(places) or not len(buildings):
        return {}
    memo = buildings.__dict__.get("_bld_poi_owners")
    if memo is not None and memo[0] is places:
        return memo[1]
    rs = rows(places)
    out = {}
    if rs:
        import dmath
        ll = np.asarray(buildings.lonlat, np.float64)
        lon0, lat0 = float(ll[0, 0]), float(ll[0, 1])
        kx = 111320.0 * dmath.cos(lat0 * 0.017453292519943295)
        part_off = np.asarray(buildings.part_off, np.int64)
        ring_off = np.asarray(buildings.ring_off, np.int64)
        coord_off = np.asarray(buildings.coord_off, np.int64)
        idx = np.asarray([r for r, _k in rs], np.int64)
        pp = np.asarray(places.lonlat, np.float64)[np.asarray(places.coord_off, np.int64)[
            np.asarray(places.ring_off, np.int64)[np.asarray(places.part_off, np.int64)[idx]]]]
        px, py = (pp[:, 0] - lon0) * kx, (pp[:, 1] - lat0) * 111320.0
        # (only the buildings whose box comes within POI_EDGE_M of a place: a city cell's tens of thousands are not
        # turned into rings)
        po = np.arange(len(part_off) - 1)
        c0, c1 = coord_off[ring_off[po]], coord_off[ring_off[po] + 1]
        ok = c1 > c0
        po, c0, c1 = po[ok], c0[ok], c1[ok]
        feat = np.searchsorted(part_off, po, side="right") - 1
        xs, ys = (ll[:, 0] - lon0) * kx, (ll[:, 1] - lat0) * 111320.0
        bx0, bx1 = np.minimum.reduceat(xs, c0), np.maximum.reduceat(xs, c0)
        by0, by1 = np.minimum.reduceat(ys, c0), np.maximum.reduceat(ys, c0)
        # (reduceat runs to the next start: each outer ring's own range taken where the next start is not its end)
        bad = np.nonzero(np.r_[c0[1:], len(xs)] != c1)[0]
        for j in bad:
            bx0[j], bx1[j] = xs[c0[j]:c1[j]].min(), xs[c0[j]:c1[j]].max()
            by0[j], by1[j] = ys[c0[j]:c1[j]].min(), ys[c0[j]:c1[j]].max()
        e = POI_EDGE_M
        order = np.argsort(px, kind="stable")
        sx, sy = px[order], py[order]
        lo_ = np.searchsorted(sx, bx0 - e)
        hi_ = np.searchsorted(sx, bx1 + e, side="right")
        cnt = np.maximum(hi_ - lo_, 0)
        want = np.zeros(len(po), bool)
        if cnt.sum():
            own = np.repeat(np.arange(len(po)), cnt)
            j_ = np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt) + np.repeat(lo_, cnt)
            yy = sy[j_]
            hit = (yy >= by0[own] - e) & (yy <= by1[own] + e)
            want[np.unique(own[hit])] = True
        feats = sorted(set(int(f) for f in feat[want]))
        if feats:
            fpos = {f: n for n, f in enumerate(feats)}
            rings = [[] for _ in feats]
            for j in np.nonzero(want)[0]:
                rings[fpos[int(feat[j])]].append(np.c_[xs[c0[j]:c1[j]], ys[c0[j]:c1[j]]])
            cls = buildings.attrs.get("class")
            und = buildings.attrs.get("is_underground")
            classed = [cls is not None and not _unclassed(cls[f]) for f in feats]
            # (an underground one: not where a place at the street is)
            keep = [n for n, f in enumerate(feats) if und is None or not bool(und[f])]
            pts = [(float(px[j]), float(py[j]), k) for j, (_r, k) in enumerate(rs)]
            got = assign([rings[n] for n in keep], [classed[n] for n in keep], pts)
            out = {str(buildings.ids[feats[keep[n]]]): ks for n, ks in got.items()}
    buildings.__dict__["_bld_poi_owners"] = (places, out)
    return out


def tile_classes(cells):
    """{building id: (class, places)} (_decide) over cells [(places layer, buildings layer)]: each cell's cell_owners,
    a building in several cells with the places of each."""
    got = {}
    for places, buildings in cells:
        for bid, ks in cell_owners(places, buildings).items():
            got.setdefault(bid, []).extend(ks)
    return {bid: d for bid, d in ((bid, _decide(ks)) for bid, ks in got.items()) if d is not None}
