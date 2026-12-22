"""Footbridges (GitHub #905: a footbridge over a river in Gunma, 36.3581 N 138.6982 E, was not there; its path ran on
the ground). The walkways are not drawn as roads (roads.STYLE leaves them out), so their bridges had no deck at all.

A walkway's bridge pieces (the classes grading.WALK_SPAN_CLASSES, OSM bridge=*) get a deck, edge protection and
piers, in the road tile's railway mesh (railways.tile_mesh: drawn, and colliding through its lean collider). The deck
runs straight between the ground at its ends (on a bank it may rest on the ground), raised over a carriageway under it
to CLEAR_ROAD_M (RAISE_*). Only where it then clears what it crosses: the ground by CLEAR_GROUND_M somewhere, never
buried more than BURIED_M (inside END_M of its ends it may meet anything). A footbridge over a street at grade in the
elevation data (an overpass whose stairs or ramps the map has as other ways) rises over the street at RAISE_GRADE from
the line between its ends; one that would have to rise more than RAISE_MAX_M is left out.
Walkway tunnels stay as they are (the walkway is not drawn on the ground either).
"""
import os
from dataclasses import dataclass, field

import numpy as np
import dnp

WALK_CLASSES = ("footway", "path", "pedestrian", "cycleway", "bridleway", "steps")   # (grading.WALK_SPAN_CLASSES)
STEP_M = 2.0                # m between cross-sections (railways.STEP_M)
WIDTH_M = {"cycleway": 3.0, "pedestrian": 3.0, "bridleway": 2.5}    # m, a deck's width by class (OSM width first)
WIDTH_DEFAULT_M = 2.0
WIDTH_RANGE_M = (1.0, 8.0)  # an OSM width outside this is ignored
DECK_D = 0.45               # m of slab under the walking surface
PARAPET_H, PARAPET_T = 1.1, 0.15    # m
RAIL_WIDTH_M = 0.05                # open handrails and posts
RAIL_POST_M = 1.5
RAIL_MATERIAL = "bne_rr_metal"
LIGHT_SPAN_M = 35.0                # a short pedestrian span can use a shallow slab and open edge
LIGHT_WIDTH_M = 3.0
LIGHT_DEPTH_M = 0.22
END_M = 3.0                 # m from either end where the deck may meet the ground (its abutments)
CLEAR_GROUND_M = 1.0        # m the deck's underside stands over the ground somewhere between those, at least
BURIED_M = 0.5              # m: the ground standing higher over the walking surface than this between them: no deck
CLEAR_ROAD_M = 4.5          # m its underside stands over a carriageway under it, at least
# A deck whose line between its ends would leave less than CLEAR_ROAD_M over a carriageway is raised over it, its ramps
# no steeper than RAISE_GRADE (a steep ramp; where they cannot reach its ends, the ends stand up as at stairs); it was
# left out, and with a railway in the tile, which handed it only the rail's crossers (railways.FOOT_CLEAR), lay 0.6-2.1 m
# over the streets under it (Roanoke's footbridges by Market Street, 37.2731 N 79.9424 W, 2026-12-20). One that would
# rise more than RAISE_MAX_M over that line is left out (the walk passes under the road's level: bad data or a
# tunnel). BNE_FOOT_RAISE=off: left out, as before.
RAISE_ON = os.environ.get("BNE_FOOT_RAISE", "on") != "off"
RAISE_GRADE = 0.125
RAISE_MAX_M = 6.0
# A footbridge over a railway (a ground piece of a drawn line, railways.parts) clears its track too: its underside
# CLEAR_RAIL_M over the track's ground (the bed line the track is graded to; the railheads stand ~0.6 m over it), so
# ~5.9 m over the rails, where a train and its wires pass. Mapped with its ends on the ground (its stairs other ways), it
# lay as for any ground: 1-3 m over the ballast (Roanoke's footbridge over the Norfolk Southern main line by the Hotel
# Roanoke, 37.2732 N 79.9394 W: 3.2-3.5 m over the ballast, a train's height is 4.5-6 m). It rises as over a street
# (RAISE_GRADE ramps, the ends standing up as at stairs where they cannot reach them), by RAIL_RAISE_MAX_M over its line
# at most (a footbridge on level ground asks CLEAR_RAIL_M + DECK_D): a railway never leaves a footbridge out (the rise
# past that is not made). RAIL_REACH_M: from the track's centre line (its ballast's top and a little).
# BNE_FOOT_RAIL_CLEAR=off: as before.
RAIL_CLEAR_ON = os.environ.get("BNE_FOOT_RAIL_CLEAR", "on") != "off"
CLEAR_RAIL_M = 6.5
RAIL_RAISE_MAX_M = 7.5
RAIL_REACH_M = 2.5
LEN_RANGE_M = (4.0, 400.0)  # a bridge piece's length (shorter: a culvert's boardwalk; longer: bad data)
PIER_EVERY = 20.0           # m between piers
PIER_ALONG = 0.6            # m
PIER_MIN_H = 2.0            # m: a lower deck stands on its ends alone
REACH_M = 30.0              # m round the tile the walkway bridges are taken
# A road bridge's sidewalk mapped as a walkway of its own (OSM footway=sidewalk, bridge=yes; or untagged) runs along
# the road's deck, which draws its walks: a deck of its own stood its PARAPET_H parapet on the street's painted edge
# (a 10.4 m street's sidewalk mapped 4.4 m off its line, in a city, 2026-12-20). A walkway piece SIDEWALK_SHARE or
# more of whose points lie within the road deck's half width + its walk (roads.Spec.walk, SIDEWALK_WALK_MIN_M at least)
# + SIDEWALK_GAP_M of a road's bridge piece, running along it (within SIDEWALK_SIN of parallel), gets no deck.
# BNE_FOOT_SIDEWALKS=on: they get one, as before.
SIDEWALK_SKIP_ON = os.environ.get("BNE_FOOT_SIDEWALKS", "off") != "on"
SIDEWALK_GAP_M = 1.0
SIDEWALK_WALK_MIN_M = 2.0
SIDEWALK_SHARE = 0.5
SIDEWALK_SIN = 0.5
# Whatever share of a walkway bridge runs along a road (the rule above drops the piece only from SIDEWALK_SHARE): no
# part of its deck, parapets or railings stands on a road's carriageway. A cross-section whose footprint (the deck's
# half width + PARAPET_T) reaches a road's half width of its line is left out (the deck kept where it leaves the road,
# its heights unchanged), whichever way it runs: on a road bridge of the same OSM layer always (its deck's heights are
# not known here: a walkway on one at its level is its sidewalk or a crossing of it; one of another layer passes over or
# under it), on a ground road where the deck does not clear it by TRIM_CLEAR_M (add: a footbridge over a street is
# raised over it to CLEAR_ROAD_M, deck(), its edges at a crossing at least ~0.3 m less; its ends, which deck() never
# raises, landed on a street's lanes, Pittsburgh's Smithfield Street). A sidewalk mapped beside a 13.7 m street's bridge
# for under half its length stood its parapet's end in the outer lane (South Jefferson Street, Roanoke, the laptop
# tester's 12 crashes, 2026-12-20). BNE_FOOT_TRIM=off: the whole deck, as before.
TRIM_ON = os.environ.get("BNE_FOOT_TRIM", "on") != "off"
TRIM_CLEAR_M = CLEAR_ROAD_M - 1.0
ON_GROUND_ROAD, ON_ROAD_BRIDGE = 1, 2       # (Footbridge.on_road: per point)


WALK_SURFACES = {"concrete": "bne_bridge_concrete", "asphalt": "bne_bridge_asphalt", "wood": "bne_bld_siding",
                 "metal": RAIL_MATERIAL, "paving_stones": "bne_eu_walk_pavers", "sett": "italy_cobblestone"}


@dataclass(frozen=True)
class Footbridge:
    material: str | None
    light: bool
    # per point: 0, or ON_GROUND_ROAD / ON_ROAD_BRIDGE where its cross-section reaches a road's carriageway (TRIM_ON;
    # None: nowhere)
    on_road: tuple | None = field(default=None, compare=False)
    # per point: over a railway track's ground piece (RAIL_CLEAR_ON; None: nowhere)
    over_rail: tuple | None = field(default=None, compare=False)


def _layer(feats, i):
    """Feature i's OSM layer as text ("" when it has none: 0)."""
    lay = feats.attrs.get("osm_layer")
    if lay is None:
        return ""
    v = str(lay[i]).strip().lower()
    try:
        f = float(v)
    except ValueError:
        return v
    return "" if not np.isfinite(f) or f == 0.0 else "%g" % f


def _box_hit(b, box):
    return b[0] <= box[2] and b[2] >= box[0] and b[1] <= box[3] and b[3] >= box[1]


def _width(feats, i, cls):
    import roads
    w = roads._rule_value(feats.rules.get("width"), i)
    if w is None:
        w = roads._osm(feats, "width", i, *WIDTH_RANGE_M)
    try:
        w = float(w) if w is not None else None
    except (TypeError, ValueError):
        w = None
    if w is not None and WIDTH_RANGE_M[0] <= w <= WIDTH_RANGE_M[1]:
        return w
    return WIDTH_M.get(cls, WIDTH_DEFAULT_M)


def parts(frame, cells, box, reach=REACH_M):
    """[(fid, xy (k, 2) every STEP_M, width m, style)]: the walkways' bridge pieces near box (x0, y0, x1, y1), each feature
    once (by id), in id order."""
    import mapgeom
    import railways
    import roads
    near = (box[0] - reach, box[1] - reach, box[2] + reach, box[3] + reach)
    decks = road_decks(frame, cells, near) if SIDEWALK_SKIP_ON else None
    ways = carriageways(frame, cells, near) if TRIM_ON else None
    seen, out = set(), []
    for feats in cells:
        if feats is None or len(feats) == 0 or "class" not in feats.attrs:
            continue
        sub = feats.attrs.get("subtype")
        cls = np.asarray(feats.attrs["class"]).astype(str)
        hit = np.isin(cls, WALK_CLASSES)
        if sub is not None:
            hit &= np.asarray(sub).astype(str) == "road"
        if hit.any():                   # (a street closed to cars is a road, its bridge the roads': roads.cycle_streets)
            hit &= ~roads.cycle_streets(feats)
        fb = None
        for i in np.flatnonzero(hit):
            c = str(cls[i])
            fid = str(feats.ids[i])
            if fid in seen:
                continue
            fb = feats.boxes(frame) if fb is None else fb
            if not _box_hit(fb[i], near):
                continue
            seen.add(fid)
            for kind, rings in railways._pieces(feats, i):
                if kind != "bridge":
                    continue
                for ring in rings:
                    e, n = mapgeom.enu_xy(feats, frame, ring)
                    xy = np.c_[e, n]
                    if len(xy) < 2 or not _box_hit((xy[:, 0].min(), xy[:, 1].min(), xy[:, 0].max(), xy[:, 1].max()),
                                                   near):
                        continue
                    xy = railways._resample(xy, STEP_M)
                    L = float(railways._arc(xy)[-1]) if len(xy) >= 2 else 0.0
                    if LEN_RANGE_M[0] <= L <= LEN_RANGE_M[1] and not along_deck(xy, decks):
                        w = _width(feats, i, c)
                        surface = roads.surface_token(roads._map_surface_value(feats, i))
                        if surface == "paved":
                            surface = "asphalt"
                        tag = feats.attrs.get("osm_bridge")
                        simple = tag is None or str(tag[i]).strip().lower() in ("", "yes", "true", "1")
                        on = on_carriageway(xy, w / 2.0 + PARAPET_T, ways, _layer(feats, i))
                        if on is not None and (on == ON_ROAD_BRIDGE).all():
                            continue            # (all of it on a road bridge's carriageway)
                        style = Footbridge(WALK_SURFACES.get(surface), simple and w <= LIGHT_WIDTH_M and L <= LIGHT_SPAN_M,
                                           None if on is None or not on.any() else tuple(int(v) for v in on))
                        out.append((fid, xy, w, style))
    out.sort(key=lambda p: (p[0], float(p[1][0, 0]), float(p[1][0, 1])))
    if RAIL_CLEAR_ON and out:
        tracks = [np.asarray(xy, np.float64)[:, :2] for _f, _c, kind, xy in railways.parts(frame, cells, near, reach=0.0)
                  if kind == "ground" and len(xy) >= 2]
        if tracks:
            out = [(fid, xy, w, _with_rail(style, over_tracks(xy, tracks))) for fid, xy, w, style in out]
    return out


def over_tracks(xy, tracks, reach=RAIL_REACH_M):
    """Per point of xy (k, 2): within reach of a track's centre line (tracks: [(m, 2)]). Pure."""
    xy = np.asarray(xy, np.float64)
    on = np.zeros(len(xy), bool)
    lo, hi = xy.min(0) - reach, xy.max(0) + reach
    for line in tracks:
        if len(line) < 2 or (line.max(0) < lo).any() or (line.min(0) > hi).any():
            continue
        a, b = line[:-1], line[1:]
        d = b - a
        L2 = np.maximum((d * d).sum(1), 1e-12)
        t = np.clip(((xy[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0.0, 1.0)
        dist = dnp.hypot(*(xy[:, None, :] - (a[None] + t[..., None] * d[None])).transpose(2, 0, 1)).min(1)
        on |= dist <= reach
    return on


def _with_rail(style, on):
    if not on.any():
        return style
    return Footbridge(style.material, style.light, style.on_road, tuple(bool(v) for v in on))


def road_decks(frame, cells, box):
    """(a (m, 2), b (m, 2), reach (m,)): the segments of the roads' bridge pieces (roads.bridge_specs: not a walkway)
    meeting box, each with the distance from its line within which a walkway runs on its deck: half its width + its
    walk (SIDEWALK_WALK_MIN_M at least) + SIDEWALK_GAP_M. Pure."""
    import mapgeom
    import railways
    import roads
    A, B, R = [], [], []
    for feats in cells:
        if feats is None or len(feats) == 0 or "class" not in feats.attrs:
            continue
        specs = roads.bridge_specs(feats)
        cls = np.asarray(feats.attrs["class"]).astype(str)
        fb = None
        for i, sp in enumerate(specs):
            if sp is None or cls[i] in WALK_CLASSES:
                continue
            fb = feats.boxes(frame) if fb is None else fb
            if not _box_hit(fb[i], box):
                continue
            r = float(sp.width) / 2.0 + max(float(getattr(sp, "walk", 0.0) or 0.0), SIDEWALK_WALK_MIN_M) + SIDEWALK_GAP_M
            for kind, rings in railways._pieces(feats, i):
                if kind != "bridge":
                    continue
                for ring in rings:
                    e, n = mapgeom.enu_xy(feats, frame, ring)
                    xy = np.c_[e, n]
                    if len(xy) < 2:
                        continue
                    A.append(xy[:-1])
                    B.append(xy[1:])
                    R.append(np.full(len(xy) - 1, r))
    if not A:
        return None
    return np.concatenate(A), np.concatenate(B), np.concatenate(R)


def carriageways(frame, cells, box):
    """(a (m, 2), b (m, 2), half width (m,), kind (m,), layer [m]): the segments of every road's line meeting box (its
    ground and bridge pieces, not its long tunnels; walkways left out), with half its width, ON_GROUND_ROAD /
    ON_ROAD_BRIDGE and its OSM layer (_layer); None if there are none. Pure."""
    import mapgeom
    import railways
    import roads
    A, B, H, K, Y = [], [], [], [], []
    for feats in cells:
        if feats is None or len(feats) == 0 or "class" not in feats.attrs:
            continue
        cls = np.asarray(feats.attrs["class"]).astype(str)
        specs = roads.road_specs(feats)
        bspecs = roads.bridge_specs(feats)     # (road_specs leaves a road bridge to the decks)
        fb = None
        for i, sp in enumerate(specs):
            sp = sp if sp is not None else bspecs[i]
            if sp is None or cls[i] in WALK_CLASSES:
                continue
            fb = feats.boxes(frame) if fb is None else fb
            if not _box_hit(fb[i], box):
                continue
            hw = float(getattr(sp, "width", sp[0] if isinstance(sp, tuple) else 0.0)) / 2.0
            if hw <= 0.0:
                continue
            for kind, rings in railways._pieces(feats, i):
                if kind == "tunnel":
                    continue
                for ring in rings:
                    e, n = mapgeom.enu_xy(feats, frame, ring)
                    xy = np.c_[e, n]
                    if len(xy) < 2:
                        continue
                    A.append(xy[:-1])
                    B.append(xy[1:])
                    H.append(np.full(len(xy) - 1, hw))
                    K.append(np.full(len(xy) - 1, ON_ROAD_BRIDGE if kind == "bridge" else ON_GROUND_ROAD))
                    Y.extend([_layer(feats, i)] * (len(xy) - 1))
    if not A:
        return None
    return np.concatenate(A), np.concatenate(B), np.concatenate(H), np.concatenate(K), np.array(Y, dtype=object)


def on_carriageway(xy, half, ways, layer=""):
    """Per point of a walkway piece xy (k, 2) of OSM layer `layer` whose cross-section reaches `half` m from its line:
    0, or the kind (ON_ROAD_BRIDGE before ON_GROUND_ROAD) of a road's carriageway (ways: carriageways') its line or an
    outer edge there is on, a road bridge's of its layer or a ground road's; None without ways. Pure."""
    if ways is None or len(xy) < 2:
        return None
    a, b, hw, kind, lay = ways
    d = b - a
    L = dnp.hypot(d[:, 0], d[:, 1])
    ok = (L > 1e-9) & ((kind == ON_GROUND_ROAD) | (lay == layer))
    a, d, hw, kind, L = a[ok], d[ok], hw[ok], kind[ok], L[ok]
    if not len(a):
        return np.zeros(len(xy), np.int64)
    w = np.gradient(xy, axis=0)
    w = w / np.maximum(dnp.hypot(w[:, 0], w[:, 1]), 1e-9)[:, None]
    n = np.c_[-w[:, 1], w[:, 0]]
    hit = np.zeros((len(xy), len(a)), bool)
    for q in (xy, xy + n * half, xy - n * half):          # (its cross-section: the line and both outer edges)
        t = np.clip(((q[:, None, :] - a[None]) * d[None]).sum(2) / (L * L)[None], 0.0, 1.0)
        off = q[:, None, :] - (a[None] + t[..., None] * d[None])
        hit |= dnp.hypot(off[..., 0], off[..., 1]) < hw[None]
    return np.where(hit, kind[None], 0).max(1).astype(np.int64)


def along_deck(xy, decks):
    """Does the walkway piece xy (k, 2) run along a road's deck (decks: road_decks'): SIDEWALK_SHARE or more of its
    points within a deck segment's reach and running within SIDEWALK_SIN of parallel to it? Pure."""
    if decks is None or len(xy) < 2:
        return False
    a, b, r = decks
    d = b - a
    L = dnp.hypot(d[:, 0], d[:, 1])
    ok = L > 1e-9
    a, d, r, L = a[ok], d[ok], r[ok], L[ok]
    if not len(a):
        return False
    u = d / L[:, None]
    L2 = L * L
    t = np.clip(((xy[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0.0, 1.0)
    off = xy[:, None, :] - (a[None] + t[..., None] * d[None])
    dist = dnp.hypot(off[..., 0], off[..., 1])
    w = np.gradient(xy, axis=0)
    wl = np.maximum(dnp.hypot(w[:, 0], w[:, 1]), 1e-9)
    w = w / wl[:, None]
    sin = np.abs(w[:, None, 0] * u[None, :, 1] - w[:, None, 1] * u[None, :, 0])
    on = ((dist <= r[None]) & (sin <= SIDEWALK_SIN)).any(1)
    return bool(on.mean() >= SIDEWALK_SHARE)


def _over_roads(xy, crossers):
    """Per point of xy: on a carriageway (crossers: [(centreline, half width, z)])."""
    on = np.zeros(len(xy), bool)
    for line, hw, _z in crossers:
        line = np.asarray(line, np.float64)[:, :2]
        if len(line) < 2:
            continue
        a, b = line[:-1], line[1:]
        d = b - a
        L2 = np.maximum((d * d).sum(1), 1e-12)
        t = np.clip(((xy[:, None, :] - a[None]) * d[None]).sum(2) / L2[None], 0.0, 1.0)
        dist = dnp.hypot(*(xy[:, None, :] - (a[None] + t[..., None] * d[None])).transpose(2, 0, 1)).min(1)
        on |= dist <= hw
    return on


def deck(xy, zg, crossers, over_rail=None):
    """The walking surface's heights (k,) of a bridge piece xy (k, 2) over the ground zg (k,) there (the drawn ground:
    a road under it is its surface): the straight line between its ends, raised over the carriageways of crossers
    (RAISE_*) and over the railway tracks at over_rail's points (per point, or None: CLEAR_RAIL_M); None where it does
    not clear what it crosses (CLEAR_*). Pure."""
    import railways
    s = railways._arc(xy)
    L = float(s[-1])
    if L <= 0.0 or not np.isfinite(zg).all():
        return None
    z = zg[0] + (zg[-1] - zg[0]) * s / L
    mid = (s >= END_M) & (s <= L - END_M)
    if not mid.any():
        return None
    road = mid & _over_roads(xy, crossers)
    if ((z - DECK_D - zg)[road] < CLEAR_ROAD_M).any():
        if not RAISE_ON:
            return None             # (a slab across a carriageway at its level)
        need = np.where(road, zg + DECK_D + CLEAR_ROAD_M, -np.inf)
        up = np.max(need[None, :] - RAISE_GRADE * np.abs(s[:, None] - s[None, :]), axis=1)
        if float(np.max(up - z)) > RAISE_MAX_M:
            return None
        z = np.maximum(z, up)
    if RAIL_CLEAR_ON and over_rail is not None:
        rail = mid & np.asarray(over_rail, bool)
        if ((z - DECK_D - zg)[rail] < CLEAR_RAIL_M).any():
            need = np.where(rail, zg + DECK_D + CLEAR_RAIL_M, -np.inf)
            up = np.max(need[None, :] - RAISE_GRADE * np.abs(s[:, None] - s[None, :]), axis=1)
            z = np.maximum(z, np.minimum(up, z + RAIL_RAISE_MAX_M))
    room = z - DECK_D - zg
    if (z[mid] < zg[mid] - BURIED_M).any() or room[mid].max() < CLEAR_GROUND_M:
        return None                 # (in the ground: the elevation's own bridge, a hill; or nothing under it)
    return z


def _open_railing(mesh, edge, height, outer, stations, posts, material):
    """Continuous rails and equally spaced posts anchored on the span, independent of tile cuts."""
    r = RAIL_WIDTH_M / 2
    inside, outside = edge - outer * r, edge + outer * r
    normal = np.c_[outer, np.zeros(len(outer))]
    up = np.array([0., 0., 1.])
    v = stations / 3.
    for level in (PARAPET_H / 2, PARAPET_H):
        bottom = height + level - RAIL_WIDTH_M
        top = height + level
        a, b, c, d = np.c_[inside, bottom], np.c_[outside, bottom], np.c_[inside, top], np.c_[outside, top]
        mesh.strip(a, c, 0., .05, v, material, -normal)
        mesh.strip(b, d, 0., .05, v, material, normal)
        mesh.strip(c, d, 0., .05, v, material, up)
        mesh.strip(a, b, 0., .05, v, material, -up)
    if len(posts):
        centres = np.column_stack([dnp.interp(posts, stations, edge[:, i]) for i in range(2)])
        sideways = np.column_stack([dnp.interp(posts, stations, outer[:, i]) for i in range(2)])
        sideways /= np.maximum(dnp.norm(sideways, axis=1), 1e-9)[:, None]
        base = dnp.interp(posts, stations, height)
        mesh.boxes(centres, np.c_[sideways[:, 1], -sideways[:, 0]], sideways, r, r, base, base + PARAPET_H, material)


def add(mesh, bridges, ground, crossers, ex, concrete, small, obstacles=None):
    """The decks of bridges (parts') into railways' _Mesh mesh: the slab and its parapets over the points within ex (the
    tile's box with its overlap), the piers into small (railways.tile_mesh draws them with the sleepers, as room
    allows). ground(xy (n, 2)) -> z (one call for all of them)."""
    import railways
    if not bridges:
        return
    allxy = np.concatenate([xy for _, xy, _, _ in bridges])
    zg_all = np.asarray(ground(allxy), np.float64)
    up = np.array([0., 0., 1.])
    k = 0
    for _, xy, w, style in bridges:
        zg = zg_all[k:k + len(xy)]
        k += len(xy)
        open_rails = style.light
        z = deck(xy, zg, crossers, style.over_rail)
        depth = LIGHT_DEPTH_M if open_rails else DECK_D
        reach = STEP_M
        if z is None:
            continue
        inside = (xy[:, 0] >= ex[0] - reach) & (xy[:, 0] <= ex[2] + reach) & \
                 (xy[:, 1] >= ex[1] - reach) & (xy[:, 1] <= ex[3] + reach)
        cut = np.zeros(len(xy), bool)
        if style.on_road is not None:       # (TRIM_ON: not on a carriageway, unless clearing a street's)
            on = np.asarray(style.on_road, np.int64)
            cut = (on == ON_ROAD_BRIDGE) | ((on == ON_GROUND_ROAD) & (z - depth - zg < TRIM_CLEAR_M))
            inside &= ~cut
        if not inside.any():
            continue
        material = mesh.mat(style.material) if style.material is not None else concrete
        u = railways._left(xy)
        s = railways._arc(xy)
        half = w / 2.0
        all_left, all_right = xy + u * half, xy - u * half
        posts = np.linspace(0., s[-1], 1 + int(np.ceil(s[-1] / RAIL_POST_M))) if open_rails else np.empty(0)
        for i, j in railways._runs(~inside):
            sl = slice(i, j + 1)
            uu, v = u[sl], s[sl] / 3.0
            out_l = np.c_[uu, np.zeros(len(uu))]
            left, right, t = all_left[sl], all_right[sl], z[sl]
            mesh.strip(np.c_[left, t], np.c_[right, t], 0.0, w / 3.0, v, material, up)
            mesh.strip(np.c_[left, t - depth], np.c_[right, t - depth], 0.0, w / 3.0, v, concrete, -up)
            for sg in (1, -1):
                o = out_l * sg
                edge = left if sg == 1 else right
                if open_rails:
                    mesh.strip(np.c_[edge, t], np.c_[edge, t - depth], 0.0, depth / 3.0, v, concrete, o)
                    near_posts = posts[(posts >= s[i]) & (posts <= s[j])]
                    _open_railing(mesh, edge, t, uu * sg, s[sl], near_posts, mesh.mat(RAIL_MATERIAL))
                    continue
                e_out = edge + uu * sg * PARAPET_T
                hi = t + PARAPET_H
                mesh.strip(np.c_[edge, t], np.c_[edge, hi], 0.0, 0.3, v, concrete, -o)
                mesh.strip(np.c_[edge, hi], np.c_[e_out, hi], 0.0, 0.05, v, concrete, up)
                mesh.strip(np.c_[e_out, hi], np.c_[e_out, t - depth], 0.0, 0.5, v, concrete, o)
            # a run's end where the rule above cut it off (TRIM_ON) closed by an end face across the whole section,
            # slab and parapets (to their tops: a barrier, the walk ends there), no open hollow or snag edge
            for k, end, nb in ((i, -1.0, i - 1), (j, 1.0, j + 1)):
                if not 0 <= nb < len(xy) or not cut[nb]:
                    continue
                uk = u[k]
                tan = np.array([uk[1], -uk[0]]) * end
                reach_ = half + (0.0 if open_rails else PARAPET_T)
                ends = np.array([xy[k] + uk * reach_, xy[k] - uk * reach_])
                top = z[k] + (0.0 if open_rails else PARAPET_H)
                mesh.strip(np.c_[ends, np.full(2, z[k] - depth)], np.c_[ends, np.full(2, top)], 0.0,
                           (top - z[k] + depth) / 3.0, np.array([0.0, 2.0 * reach_ / 3.0]), concrete,
                           np.r_[tan, 0.0])
            if obstacles is None:
                obstacles = (np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0))
            pr = railways.pier_sites(s, xy, u, z, zg, i, j, obstacles, ground, PIER_EVERY, depth, PIER_MIN_H,
                                     np.array([PIER_ALONG / 2, max(half - 0.2, 0.4)]))
            if pr is not None:
                small.append((pr, PIER_ALONG / 2, max(half - 0.2, 0.4), concrete))


