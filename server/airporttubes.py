"""The tubes of the tunnels under an airport's levelled ground, as built (roads.TunnelProfiles.tube_fit).

A tunnel is planned on the ground as measured: no road plan reads the airports (blockworker.ground; test_plancache.
AirportPlanGuardTest). Where the levelled runway or taxiway came down under its tube's roof, the ground over it was cut away
as at a portal: a strip 280 m long across Roanoke's runway and taxiways over Airport Road, a car fell out of the world
(37.33344 N 79.96728 W, #116). The builders (the terrain blocks' holes and soil, the road tiles' tubes) take a low arch
under the levelled ground there; the tunnel's floor and its sections stay the plan's. BNE_AIRPORT_TUBES=off: as before.
"""
import math
import os

import numpy as np

import dnp

ON = os.environ.get("BNE_AIRPORT_TUBES", "on").strip().lower() not in ("0", "off", "false", "no")
CUT_M = 0.25        # m the airport takes the ground down at least
MIN_M = 2.5         # m of ground over the floor at least; less: no tunnel fits (as before)


def fitter(grader, on=None):
    """tube_fit for a builder's tunnel store: grader (airportgrade.AirportGrader) levels the store's raw ground. None: no
    airports, or off."""
    if grader is None or not (ON if on is None else on):
        return None
    return lambda store, part, secs, subs, ground: fit(store, part, secs, subs, ground, grader)


def fit(store, part, secs, subs, ground, grader):
    """{section: (height, faces' reach, caps)}: each covered section's tube no higher than the levelled ground over it
    leaves, roads.ARCH_SOIL_MIN under it, roads.TUNNEL_LOW_H at least; only where the airport took ground away. Or None."""
    import roads
    if store.raw is None:
        return None
    spec, xy, z = part[0], np.asarray(part[1], np.float64)[:, :2], np.asarray(part[2], np.float64)
    if len(xy) < 2 or not any(sub[0] for sub in subs.values()):
        return None
    d = np.gradient(xy, axis=0)
    d = d / np.maximum(dnp.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
    side = np.c_[-d[:, 1], d[:, 0]] * (spec.width / 2 + roads.TUNNEL_HOLE_MARGIN)
    p = np.concatenate([xy, xy + side, xy - side])
    la, lo, _ = store.frame.enu_to_geodetic(p[:, 0], p[:, 1], 0.0)
    raw = np.asarray(store.raw(la, lo), np.float64)
    air = np.asarray(grader.apply(la, lo, raw.copy()), np.float64)
    cut = raw - air > CUT_M
    if not cut.any():
        return None
    cover = store.frame.geodetic_to_enu(la, lo, air)[2] - np.tile(z, 3)
    cover = np.where(cut & np.isfinite(cover), cover, np.inf).reshape(3, -1).min(0)
    s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]
    out = {}
    for n, (kind, th, ups, mouths, _caps) in subs.items():
        if kind == 0:
            continue
        a, b = secs[n][:2]
        inside = (s[a:b + 1] >= s[a] + (roads.ARCH_SIZE_SKIP_M if mouths[0] else 0.0)) \
            & (s[a:b + 1] <= s[b] - (roads.ARCH_SIZE_SKIP_M if mouths[1] else 0.0))
        room = float(cover[a:b + 1][inside].min()) if inside.any() else math.inf
        if not MIN_M <= room < th + roads.ARCH_SOIL_MIN:
            continue
        low = max(room - roads.ARCH_SOIL_MIN, roads.TUNNEL_LOW_H)
        if low < th:
            caps, ups = store._road_caps(xy[a:b + 1], z[a:b + 1], low, ups, mouths, spec.width, ground or {})
            out[n] = (low, ups, caps)
    return out or None
