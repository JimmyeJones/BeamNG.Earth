"""Assemble source-coincident underwater bore chains for the shared native constrained profile solver.

Dry tunnel rules remain in roads.py. This module packs the geometry/height-source inputs; all numerical
optimization runs in the exact Rust QP core also proposed for carriageways in PR #814.
"""
import logging
import math
import os
import threading
from collections import Counter

import numpy as np

import carriageways
import fast
import dnp
import seaislands

log = logging.getLogger("earthd.roads")

GRADE = .08                # maximum modeled grade; an engineering bound, not a survey
# BNE_SUBSEA_RELAX=on: a network whose bounds cannot be met is solved again with the dry ground within a pinned
# portal's grade reach not bounding its floor (_profiles). Off by default until it is seen in game: it builds bores
# left out today (the Fort McHenry Tunnel's four, bore 2's west end climbing to a portal point on a cut's wall).
RELAX = os.environ.get("BNE_SUBSEA_RELAX", "off").strip().lower() in ("on", "1", "yes", "true")
# (RELAX) ... and where that fails too, at this grade: a portal island whose ground the elevation holds level to its
# shore, the bed right past it 10 m down (the Monitor-Merrimac tunnel's south island asked 14.2 % and both of I-664's
# bores were left out). The bores keep their cover; steeper than any built road tunnel's, so only as the last resort.
STEEP_GRADE = .15
# A wet sample's cover yields, where the network cannot be solved under it, to what the floor reaches from a pinned
# portal at YIELD_GRADE (under GRADE: a band for the curve, not the grade's one line): a portal on a level island close to
# its shore, the bed falling steeply right past it, asked more than the grade to get under the bed's full cover (the
# Monitor-Merrimac tunnel's south island: 14.2 %, both of I-664's bores were left out and the road dead-ended in its
# north portal's cut, 2026-12-20). An immersed tube lies in its trench there, its floor never over the bed (no bore
# standing in open water over a deep bed: that stays left out); further out the full cover. Tried before RELAX, on by
# default: the portals and the grade as they are, only the cover near them yields.
YIELD_GRADE = .06
# ... and where that cannot be solved either, a pinned portal higher than the floor can leave it at the grade and stay
# under the dry ground just inside (the portal's point on the DEM's wall of its approach cut: the Fort McHenry Tunnel's
# bore 2, 4.8 m, the street over the bore 2.5 m 28 m in, 8.2 % asked, and all four bores left out) is lowered to that
# height, by at most PIN_DROP_MAX_M: the road outside keeps its own height, and the mouth's plan grades the ground
# between them over grading.MOUTH_PLAN_M (0.25 m in 4 m: 6 %). More is not a point on a cut's wall but a portal the
# elevation shows on the surface where the real one lies in a cut (George Massey's south portal asked 0.7 m): such a
# network stays left out.
PIN_DROP_MAX_M = 0.25
# ... and where nothing above solves it (default) or RELAX's reach does not: the least grade in PORTAL_GRADES (one
# percent steps over GRADE, up to PORTAL_GRADE_MAX) that meets the bounds, the cover yielding near the portals as at
# YIELD_GRADE. A portal whose elevation (and the road graded on it) stands on a hump over its approach's cut, the bank
# close inside: the George Massey Tunnel's Richmond portal at 2.4 m, its cut 6 m lower 140 m out (what stands over it
# read as ground), the bed at -4.4 m 70 m in: 9.7 % asked, a 1.1 m drop at 8 %, both bores and Highway 99 through them
# left out (2026-12-21). Solved at 10 %: its floor leaves that portal at 10 % for ~110 m to -9.4 m. Not further: a
# steeper floor is RELAX's STEEP_GRADE, opt-in, and a network that needs it is left out as before.
PORTAL_GRADE_MAX = .10
PORTAL_GRADES = (.09, PORTAL_GRADE_MAX)
# A network with a portal on a man-made island nobody measured (seaislands.portal_z: its height is the island's estimate,
# not the elevation's) is solved at the least of these grades first that gets under the bed, its cover yielding near the
# portals as at YIELD_GRADE. Solved on the bounds below, the floor took what GRADE allows to reach its full cover: 6.7-8 %
# at the Chesapeake Bay Bridge-Tunnel's four portals, where the real tunnels are 4 % at most (2026-12-23). None fits: as
# every other network.
ISLAND_GRADES = (.04, .045, .05, .055, .06)
# The last resort (BNE_SUBSEA_LAST=off: such a network is left out, as before): a network no stage above solves is solved
# with its floor allowed over what bounds it, near its portals only, by what leaving them at the first of LAST_STAGES
# that fits asks: (the reach's grade through the network from every portal, the floor's own grade limit, its curve limit
# (K), m over the dry ground at most, m over the bed at most). A tunnel newer than the elevation: the Midtown Tunnel's
# 2016 bore between Norfolk and Portsmouth, its Norfolk portal at 0.1 m on an elevation from before its approach was dug,
# the ground 0.7 m lower 4 m inside, the river 76 m in: 18 % asked, the westbound bore left out and US 58 ended at the
# bank (2026-12-22). Its floor runs on a low fill there; what of it lies under water without the soil of a tube over it
# is a box (Floors.resort: roads.TunnelProfiles._solve), never an open road under water. A floor higher over a bed than the
# last stage's is no tunnel but a bridge, one higher over dry ground a portal on an elevation that is no ground there
# (Hong Kong's Central-Wan Chai Bypass: a portal at 45 m, its floor 30 m up in the air): left out.
LAST_ON = os.environ.get("BNE_SUBSEA_LAST", "on").strip().lower() not in ("0", "off", "false", "no")
LAST_STAGES = ((YIELD_GRADE, GRADE, 20., 1., 0.), (YIELD_GRADE, .10, 10., 2., 2.), (.03, .10, 5., 5., 5.))


# The dry stretches of an underwater network under flat ground lie buried, as a dry tunnel's do (roads.BURY_*). Their
# target ran straight between the ends of each of the network's lines, and at a joint inside the tunnel that end was the
# street over it: Boston's I-93 came up under every street its ramps join it at, 4 km of it an open trench 0-4 m deep
# through the city, the streets and their soil across its lanes (42.36233, -71.05589; 2026-12-23). Where a line so solved
# lies open (roads.TUNNEL_OPEN_COVER) under flat ground for roads.BURY_RUN_M, farther in than the way down from every
# portal at roads.BURY_GRADE takes, its network is solved again on the same bounds, that way down and roads.BURY_NEED_M
# under the ground its dry stretches' target. BNE_SUBSEA_BURY=off: as before.
BURY_ON = os.environ.get("BNE_SUBSEA_BURY", "on").strip().lower() not in ("0", "off", "false", "no")
BURY_TOL_M = 0.5


class Floors(dict):
    """The floors (profiles' first answer) of a network not solved whole on its bounds. resort: the part keys LAST_STAGES
    solved; apart: its bores were solved each on its own (_apart); buried: the part keys of the networks _buried put
    under the ground."""

    def __init__(self, floors, resort=(), apart=False, buried=()):
        super().__init__(floors)
        self.resort, self.apart, self.buried = frozenset(resort), apart, frozenset(buried)


# A portal pins its floor to the raw elevation there, unless the roads' own graded surface meeting it (owner.ends: the
# road plans alone, as a dry tunnel's ends) lies more than PIN_ROAD_M from it: then the elevation holds something the
# road does not run on (a plaza's structure, a deck over the mouth), and the floor is pinned to the road. The Detroit-
# Windsor Tunnel's Detroit portal on 183.7 m of elevation, its road graded at 178.7 m: a 4.9 m step at the mouth. Only
# where the elevation lies off the road to the same side all over the mouth (PIN_ROAD_RUN_M outward): a portal on the
# wall of a cut, the elevation crossing the road's height just outside it, keeps the raw pin (the Aqua-Line's Kawasaki
# portal: a road pin there left a 1 m step to the graded approach). Within PIN_ROAD_M the raw pin as before (every
# such tunnel's profile as it was); and where the road pins cannot be solved (a deck the floor cannot come down from to
# its cover), the raw pins as before (_profiles' staged).
PIN_ROAD_M = 0.5
PIN_ROAD_RUN_M = np.array([0., 2., 4.])     # (outward from the portal: the elevation off the road all over its mouth)
# A portal whose raw elevation climbs a wall at its mouth (grading.portal_wall_min or more within grading.PORTAL_WALL_M
# outward along the tube's line: the hill over it, its portal structure), the road graded under it by more than
# PIN_ROAD_M, is pinned to that road too: the road meeting it is graded through the wall (grading.portal_wall), and the
# raw pin left the Queens-Midtown Tunnel's Manhattan portal on the wall's top, 3.4 m over its approach.
WALL_RUN_STEP_M = 1.0


# An immersed tube's floor is laid in a dredged trench in one sag: under the water it falls to its lowest point and
# rises from there, never up and down again. The solve's curve penalty and limit (K) bend a floor down into a sag
# before each climb at the grade under a bank, and between that sag and the deepest one the floor rose to its cover
# target over a shallower bed and fell again: a crest under the water (the Ted Williams Tunnel's eastbound bore: up
# 3.1 m from its lowest point, down 0.7 m into the sag before its climb to Logan; 2026-12-21). After the network is
# solved, each wet run's targets are lowered to the largest one-sag (valley) profile under its solved floor, held at
# FLAT_W (a road survey's weight, _survey), and the network solved again on the same bounds, at most FLAT_ROUNDS
# times while a crest stands more than FLAT_TOL_M over that profile. Never higher than the target, nor where a survey's
# heights hold the floor (its weight): the cover and every bound as solved. The floor out of the water is held at its
# solved heights (its bounds, which that floor meets) in that solve: its mouths and approaches stay as they were (the
# Holland Tunnel's Manhattan mouth moved 0.1 m, then 3 cm held at FLAT_W, its terrain's hole 11 -> 36 squares open).
FLAT_TOL_M = 0.05
FLAT_W = 100.
FLAT_ROUNDS = 2


def _wet_runs(wet):
    """[(i, j)] the runs of True in wet (start, end exclusive)."""
    w = np.r_[False, np.asarray(wet, bool), False].astype(np.int8)
    d = np.diff(w)
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def _valley(z):
    """The largest profile under z falling to its lowest point and rising from there (no crest)."""
    return np.maximum(np.minimum.accumulate(z), np.minimum.accumulate(z[::-1])[::-1])


# ... and in one even sag: its grade only growing from one end to the other (the lower convex hull of the solved floor,
# its samples STEP apart). Held no higher than a valley, the floor still followed the bed's own steps down and up at its
# cover: the Chesapeake Bay Bridge-Tunnel's Thimble Shoal tube 1.2 % then 5.7 % then 1.4 % then 3.7 % every 60 m of its
# climb, "wavy" (2026-12-21). The hull's grades lie between the floor's own (a chord's grade never steeper than the
# steepest grade along it). BNE_SUBSEA_SAG=off: the valley as before.
SAG = os.environ.get("BNE_SUBSEA_SAG", "on").strip().lower() not in ("0", "off", "false", "no")


def _sag(z):
    """The largest convex profile under z (samples evenly spaced): its lower hull, interpolated at every sample."""
    z = np.asarray(z, np.float64)
    n = len(z)
    if n < 3:
        return z.copy()
    hull = []
    for i in range(n):
        while len(hull) >= 2:
            a, b = hull[-2], hull[-1]
            # (b over or on the chord from a to i: not on the lower hull)
            if (z[b] - z[a]) * (i - a) >= (z[i] - z[a]) * (b - a):
                hull.pop()
            else:
                break
        hull.append(i)
    return dnp.interp(np.arange(n, dtype=np.float64), np.asarray(hull, np.float64), z[hull])


def _flat_floors(z, info, solve, last, wets, offsets, targets, weights, name):
    """(z, info) with the crests of the floors' wet runs flattened (FLAT_TOL_M, FLAT_W, FLAT_ROUNDS), solved on the
    bounds of the stage that solved z (last: solve's arguments); z, info as they are where none stands or the solve
    again fails."""
    t, w = targets.copy(), weights.copy()
    for _ in range(FLAT_ROUNDS):
        crest = False
        for k, wet in enumerate(wets):
            a = int(offsets[k])
            for i, j in _wet_runs(wet):
                zz = z[a + i:a + j]
                v = _sag(zz) if SAG else _valley(zz)
                if float(np.max(zz - v)) <= FLAT_TOL_M:
                    continue
                cut = (v < t[a + i:a + j] - 1e-9) & (weights[a + i:a + j] < FLAT_W)
                if cut.any():
                    crest = True
                    t[a + i:a + j] = np.where(cut, v, t[a + i:a + j])
                    w[a + i:a + j] = np.where(cut, FLAT_W, w[a + i:a + j])
        if not crest:
            break
        dry = ~np.concatenate([np.asarray(wet, bool) for wet in wets])     # (held as solved: z meets every bound)
        up = np.ascontiguousarray(np.where(dry, z, last["up"]))
        lo = [np.where(dry, z, np.concatenate(last["lo"]))]
        z2, info2 = solve(up, last["prm"], lo, np.ascontiguousarray(t), np.ascontiguousarray(w))
        if not (info2["converged"] and info2["feasible"]):
            break
        z, info = z2, info2
        log.info("subsea profile at %s: a crest under the water flattened", name or "an unnamed tunnel")
    return z, info


def _wall_at(p, d, gfn, cls=None):
    """Whether the raw elevation gfn((n, 2)) along the line from portal p (2,) outward along d (unit (2,)) falls
    grading.portal_wall_min(cls) or more within grading.PORTAL_WALL_M of the portal: a wall at its mouth (or as far out
    and as high as grading.portal_wall_reaches has it)."""
    import grading
    if not grading.PORTAL_WALL_ON:
        return False
    for reach, least in grading.portal_wall_reaches(cls):
        run = np.arange(0.0, reach + 1e-6, WALL_RUN_STEP_M)
        z = np.asarray(gfn(p + np.outer(run, d)), np.float64)
        if np.isfinite(z).all() and z[0] - float(z.min()) >= least:
            return True
    return False


K = 20.                     # model vertical-curve parameter, metres per percent change in grade
STEP = 4.
COVER = 8.
# (BNE_ROADSYS=surface, roads.UNDERWATER_BOX, t1j's _one_profile) On dry land inside the mapped tunnel the floor's target
# is a box's height and its soil (roads.MAJOR_LOW_H + roads.ARCH_SOIL_MIN) under the ground: the box (never open,
# tunnelchain.rs underwater_kinds) then lies under the ground, not in a mound over it (Fort McHenry's floor 1 m under
# the lots for 100 m at its east portal, the box's vault 4 m over them, 2026-11-26).
BOX_NEED_M = 5.6
# (BNE_ROADSYS=surface, _one_profile) Bores side by side held at one floor (earthfast tunnel_twin_hold): near parallel
# (25 deg), their lines apart by at most their half widths + TWIN_GAP_M (the mesher's twin reach, roads.twin_tunnels:
# two shoulders and a metre), their solved floors within HOLD_DZ_FULL_M (fully) to HOLD_DZ_OFF_M (not at all: two
# levels, roads.TWIN_DZ_M), the change eased in over TWIN_EASE_M from each chain's ends, as long as the full hold's
# changes near that end ask over TWIN_EASE_GRADE (each less TWIN_EASE_GROW per metre from the end).
TWIN_GAP_M = 3.4
TWIN_COS = 0.9063077870366499
TWIN_EASE_M = 40.0
TWIN_EASE_GRADE = .01
TWIN_EASE_GROW = .04
# (t1j, BNE_ROADSYS=surface: the tunnel plan's 4.5) One profile through the portal: each bore's chain is carried on
# outward along its mapped approach road for APPROACH_M (earthfast tunnel_approach_lines: the ground line passing within
# APPROACH_JOIN_M of the portal, then the lines going on from its ends within APPROACH_NODE_M and APPROACH_COS of
# straight on), the road's own surface there (the roads' plans alone: owner.ends) its upper bound, that less
# APPROACH_CUT_M its lower, its target at APPROACH_W, at APPROACH_W_END over the outermost APPROACH_END_M (where the
# grading hands the plan back to its own height, grading.APPROACH_BLEND_M). The portal of such an end is no pin: its
# height is the solve's, the grade continuous through the mouth (the solver's own curve limit, K). The solved approach
# goes to the grading in place of the ramp kernel, the portal sink and its guard (t1h / t1i: gone, with the portal rows'
# and the staggered portals' pins). An end with no approach of APPROACH_MIN_M to carry it on stays pinned to its ground,
# and on its side of the chain nothing of the box is built (tunnel_profile_bounds' old: the floor's bounds and the
# sections as without roads.UNDERWATER_BOX); a network that cannot be solved so is solved as without it altogether.
# So a mouth is the one profile's or, exactly, what it was.
ONE_PROFILE = True
APPROACH_M = 120.0
APPROACH_MIN_M = 12.0
APPROACH_JOIN_M = 2.0
APPROACH_NODE_M = 1.0
APPROACH_COS = 0.866
APPROACH_CUT_M = 4.0
APPROACH_W = 1.0
APPROACH_W_END = 20.0
APPROACH_END_M = 48.0
# ... on a chain with an approach the dry floor's target is BOX_NEED_M under its ground at APPROACH_W_BOX (no bound from
# the approach's portal: tunnel_profile_bounds); side-by-side bores are held at one floor inside the tunnel and each
# approach solved again to its portal as held (_approaches_again; APPROACH_HOLD_M: the ease where that cannot be)
APPROACH_W_BOX = 1.0
APPROACH_SLOPE_M = 12.0     # m along an approach its road's surface may not be steeper than GRADE over (else: no approach)
MID_JOIN_M = 0.5            # m past a bore's half width an end may lie to be a lane joining it inside the tunnel ...
MID_JOIN_SKIP = 3           # ... its nearest sample at least this many (STEP m each) from the bore's ends
APPROACH_K = (10., 5.)      # m per %: the curve limits tried after K where the network cannot be solved on it
APPROACH_HOLD_M = 90.0
HOLD_ROUNDS = 8             # the hold and the approaches' second solve at most this often, till nothing moves HOLD_DONE_M
# (the floors apart the hold still makes one, fully / not at all: bores side by side in one row are one level whatever
# each one's own ground asked (the Burnley Tunnel's west bores solved 1.9 m apart: held by halves, a 5 % ramp inside
# the mouth); two levels of a stacked tunnel stand a tube's height apart)
HOLD_DZ_FULL_M = 3.0
HOLD_DZ_OFF_M = 4.0
HOLD_DONE_M = 0.001
PIN_MAX_M = 0.0            # m a portal moves to the line at most (0: all the way; 0.3 m: mouth steps 0.40 -> 0.16 m at Fort
                            # McHenry W but its lips 34 -> 63, envelope 5 -> 30 m2: the approaches follow a moved portal only half)


def node(p):
    return round(float(p[0]), 6), round(float(p[1]), 6)


# A complete network with no usable profile is omitted as a whole. The caller faults on None
# while an input is short, a continuation may still exist, or a solver verdict warrants a retry.
LEFT_OUT = ({}, {})
_FINAL_SOLVE_STATUSES = {"InconsistentBounds", "PrimalInfeasible", "MaxIterations", "ConstraintViolation",
                         "NumericalError", "InsufficientProgress"}
_failure_counts = Counter()
_failure_lock = threading.Lock()


def _final(owner, points, why=None):
    """Is the network's shape final: its resolve (roads.TunnelProfiles._resolve) read the map cell at every loose end
    without reaching its limit of cells, and the cells at these chain ends (points, owner's frame) among them? Then
    the map holds no continuation, and waiting for one made the cell's plans short on EVERY visit: a 26 m covered
    ramp onto a Hudson pier (one end over the water, nothing mapped beyond) kept Times Square's map cell from ever
    being kept, and with it every terrain block and road geotile round it (a warm revisit's graded block 38 s,
    2026-11-13). Never while anything the solve read so far was short (revisit.scope_short: a map cell whose read
    failed is in the resolve's cells all the same; a ground or water source that fell back). Logged once a network (why;
    None: asked only)."""
    import mapcells
    import revisit
    import roads
    if revisit.scope_short():
        return False
    tls = getattr(owner, "_tls", None)
    read = getattr(tls, "read", None)
    if not read or len(read) >= roads.CHAIN_CELLS:
        return False
    pts = np.asarray(points, np.float64).reshape(-1, 2)
    la, lo, _ = owner.frame.enu_to_geodetic(pts[:, 0], pts[:, 1], 0.)
    cells = {str(mapcells.cell_of(float(a), float(b))) for a, b in zip(np.asarray(la), np.asarray(lo))}
    if not cells <= set(read):
        return False
    if why is None:
        return True
    said = owner.__dict__.setdefault("_subsea_final", set())
    key = (why, tuple(sorted(cells)), round(float(la[0]), 4), round(float(lo[0]), 4))
    if key not in said:
        said.add(key)
        log.info("underwater tunnel at %.5f, %.5f left out for good: %s (its map cells are all read: the map has "
                 "no more of it)", float(la[0]), float(lo[0]), why)
    return True


def profiles(owner, comp, pool, ground=None):
    """(floors, membership), or (floors, membership, approaches, joins, olds) (t1j: _one_profile solved it: the solved
    approaches per end part, the part ends joined to another bore inside the tunnel, per part its points on a pinned
    portal's side), LEFT_OUT, or None (awaiting).
    ground: the network's ground roads ({(fid, "g"): [lines]}, roads.TunnelProfiles._resolve), for the approaches."""
    try:
        got = _profiles(owner, comp, pool, ground, ground)
        if LAST_ON and (got is None or got == LEFT_OUT):
            got = _apart(owner, comp, pool, ground, got)
        return got
    except (ValueError, RuntimeError, OSError) as e:
        log.warning("subsea inputs/solver unavailable: %s", e)
        return None


def _apart(owner, comp, pool, ground, whole):
    """profiles' answer for a gathered network (comp) that was not solved (whole: LEFT_OUT, or None while it awaits more
    of the map): its parts that share no end are bores of their own (the resolver gathers bores beside each other), each
    such group solved alone, so that one that cannot be built does not take its neighbours with it (Boston's I-93, a 72
    part network left out for one stub in it). whole where none is solved; with some still awaiting a fault: what is
    built now is not kept."""
    import revisit
    groups = {}                 # end -> its group's representative end
    def root(a):
        while groups.setdefault(a, a) != a:
            a = groups[a]
        return a
    keys = [k for k in sorted(comp) if len(pool[k][1]) >= 2]
    ends = {k: (node(pool[k][1][0]), node(pool[k][1][-1])) for k in keys}
    for a, b in ends.values():
        groups[root(a)] = root(b)
    parts = {}
    for k in keys:
        parts.setdefault(root(ends[k][0]), []).append(k)
    if len(parts) < 2:
        return whole
    floors, membership, resort, buried, waits = {}, {}, set(), set(), False
    for ks in parts.values():
        got = _profiles(owner, ks, pool, None, ground)      # (no ground: the approaches' rows are a whole network's)
        if got is None:
            waits = True
            continue
        resort |= getattr(got[0], "resort", frozenset())
        buried |= getattr(got[0], "buried", frozenset())
        floors.update(got[0])
        membership.update(got[1])
    if not floors:
        return whole
    if waits:
        revisit.fault()
    return Floors(floors, resort, True, buried), membership


def _reach(chains, active, ends, pins, grade):
    """Per active chain the lowest line its floor can be asked to be under: from the portals pinned (pins: {(chain, at):
    height}) down at grade along the network, through its joints, the highest of them at every sample."""
    at_node = {}
    for (i, at), z in pins.items():
        n = node(chains[i]["xy"][at])
        at_node[n] = max(z, at_node.get(n, -math.inf))
    for _ in range(len(active)):
        moved = False
        for i in active:
            a, b = (node(chains[i]["xy"][at]) for at in (0, -1))
            fall = grade * float(chains[i]["s"][-1])
            for p, q in ((a, b), (b, a)):
                z = at_node.get(p, -math.inf) - fall
                if (z > at_node.get(q, -math.inf)) and len(ends[q]) > 1:
                    at_node[q], moved = z, True
        if not moved:
            break
    out = []
    for i in active:
        s = chains[i]["s"]
        a, b = (at_node.get(node(chains[i]["xy"][at]), -math.inf) for at in (0, -1))
        out.append(np.maximum(a - grade * s, b - grade * (s[-1] - s)))
    return out


def _longest(s, on):
    """m of the longest run of on (k,) at arcs s. Pure."""
    best, a = 0.0, None
    for i, v in enumerate(on):
        a = (i if a is None else a) if v else None
        if v:
            best = max(best, float(s[i] - s[a]))
    return best


def _over_gaps(s, on, most):
    """on (k,) with its gaps shorter than most m (arcs s) between two of its runs closed. Pure."""
    on = np.array(on, bool)
    hit = np.flatnonzero(on)
    for i, j in zip(hit[:-1], hit[1:]):
        if j > i + 1 and s[j] - s[i] < most:
            on[i:j] = True
    return on


BOX_REACH_M = 1.0       # m: a buried network's floor is held under its box's room (roads.BURY_OPEN_M) where the steepest
                        # way down from its portals lies this far under that
BURY_STREET_RUN_M = 60.0    # m: a stretch this long in the open under flat ground with a street over it is buried too


def _under_street(xy, on, streets):
    """Whether a street (streets: the ground roads, {(fid, "g"): [lines]}) passes over the line xy (k, 2) at its samples
    on (k,): crossing it, no end of the street's on the line (a road the tunnel's goes on as). Pure."""
    a, b = xy[:-1], xy[1:]
    hot = np.asarray(on, bool)[:-1] & np.asarray(on, bool)[1:]
    if not hot.any():
        return False
    a, b = a[hot], b[hot]
    for gk in sorted(streets or {}, key=str):
        if gk[1] != "g":
            continue
        for ln in streets[gk]:
            ln = np.asarray(ln, np.float64).reshape(-1, 2)
            if len(ln) < 2 or not np.isfinite(ln).all():
                continue
            p, q = ln[:-1, None], ln[1:, None]
            left = lambda u, v, w: (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - \
                (v[..., 1] - u[..., 1]) * (w[..., 0] - u[..., 0]) >= 0
            over = (left(a[None], b[None], p) != left(a[None], b[None], q)) & \
                (left(p, q, a[None]) != left(p, q, b[None]))
            if over.any():
                return True
    return False


def _runs(s, on, least):
    """on (k,) without its runs shorter than least m (arcs s). Pure."""
    out = np.zeros(len(on), bool)
    i = 0
    while i < len(on):
        j = i
        while on[i] and j + 1 < len(on) and on[j + 1]:
            j += 1
        if on[i] and s[j] - s[i] >= least:
            out[i:j + 1] = True
        i = j + 1
    return out


def _buried(z, chains, active, ends, pins, nets, targets, weights, flat, streets=None):
    """(targets, weights, the networks, the floor's upper bounds) for the solve that buries the networks lying open under flat ground (BURY_ON), or
    None where none does. z: per active chain its solved floor; nets: its network; targets, weights: per active chain;
    flat(chain): where the ground beside its line is as high as over it, no cutting (k,) bool. streets: the ground roads
    (_under_street): one over a shorter stretch in the open (BURY_STREET_RUN_M) buries the network as well (I-395's
    northbound tunnel came up 110 m long in Constitution Avenue, Washington)."""
    import roads
    reach = _reach(chains, active, ends, pins, roads.BURY_GRADE)
    goals = [np.maximum(chains[i]["ground"] - roads.BURY_NEED_M, r) for i, r in zip(active, reach)]
    want = [~chains[i]["wet"] & (zz > g + BURY_TOL_M) for i, zz, g in zip(active, z, goals)]
    level, hit = {}, set()
    for j, i in enumerate(active):
        c = chains[i]
        bare = want[j] & (c["ground"] - z[j] < roads.TUNNEL_OPEN_COVER)
        if nets[j] in hit or _longest(c["s"], bare) < (BURY_STREET_RUN_M if streets else roads.BURY_RUN_M):
            continue
        level[j] = flat(c)
        bare = bare & level[j]
        if _longest(c["s"], bare) >= roads.BURY_RUN_M or (
                streets and _under_street(c["xy"], _runs(c["s"], bare, BURY_STREET_RUN_M), streets)):
            hit.add(nets[j])
    if not hit:
        return None
    ts, ws, tops = [], [], []
    for j, i in enumerate(active):
        t, w, top = targets[j], weights[j], np.full(len(targets[j]), np.inf)
        if nets[j] in hit:
            # (a pit in the ground shorter than that between two buried stretches is none of the tunnel's: under it too.
            # I-93 came up in one, 42.36315, -71.05720, the streets over the tunnel there left standing in its lanes)
            down = want[j] & _over_gaps(chains[i]["s"], level[j] if j in level else flat(chains[i]), roads.BURY_RUN_M)
            dry = ~chains[i]["wet"] & (w < FLAT_W)
            t = np.where(down & dry, goals[j], np.where(dry, np.minimum(t, z[j]), t))
            w = np.where(down & dry, 1., w)
            fit = chains[i]["ground"] - roads.BURY_OPEN_M
            top = np.where(down & dry & (fit > reach[j] + BOX_REACH_M), fit, top)
        ts.append(t)
        ws.append(w)
        tops.append(top)
    return ts, ws, hit, tops


def _survey(owner, c, s, wet, t, w, upper):
    """(target, weight, upper) of a chain's samples with a road survey's heights over them (roadz.PROVIDER), else as
    they are. Surveyed road heights take precedence over an inferred bathymetric bed. Do not infer a survey from OSM."""
    import roadz
    provider = roadz.PROVIDER
    if provider is None or not provider.enabled:
        return t, w, upper
    try:
        observed = provider.observed(owner.frame, c["xy"], c["width"] / 2, -1, c["name"])
    except Exception as e:
        log.debug("subsea survey unavailable: %s: %s", type(e).__name__, e)
        observed = None
    if observed is None:
        return t, w, upper
    observed = np.asarray(observed, np.float64)
    ok = np.isfinite(observed)
    if ok.mean() < .9:
        return t, w, upper
    observed = dnp.interp(s, s[ok], observed[ok])
    la, lo, _ = owner.frame.enu_to_geodetic(c["xy"][:, 0], c["xy"][:, 1], 0.)
    observed = np.asarray(owner.frame.geodetic_to_enu(la, lo, observed)[2])
    upper = np.where(wet, np.minimum(c["level"] - COVER, np.maximum(c["ground"] - COVER, observed + .05)), upper)
    return observed, np.full(len(s), 100.), upper


def _one_profile(owner, chains, active, ends, ground, mid=None):
    """(t1j, ONE_PROFILE) The network's floors solved with each free portal's approach road in the profile: (the
    tunnels' floors, one array over the active chains' samples as the solves below give them; {(chain, end): (xy (n, 2)
    from the portal outward, the solved heights there, the road's own surface there)}; the tunnels' samples on a pinned portal's side), or None: no free portal has an approach to carry it on, a
    free end lies under water, or the network cannot be solved so (the caller solves it as before)."""
    import roads
    mid = mid or {}
    lines = []
    for gk in sorted(ground or {}, key=str):
        if gk[1] != "g":
            continue
        for ln in ground[gk]:
            ln = np.asarray(ln, np.float64).reshape(-1, 2)
            if len(ln) >= 2 and np.isfinite(ln).all():
                lines.append(ln)
    if not lines:
        return None
    free = []
    for i in active:
        c = chains[i]
        for e, (at, nb) in enumerate(((0, 1), (-1, -2))):
            if len(ends[node(c["xy"][at])]) != 1 or (i, at) in mid:
                continue
            if c["depth"][at] > .5:
                return None             # (a chain ending under water: the caller's verdict)
            o = c["xy"][at] - c["xy"][nb]
            free.append((i, e, [float(c["xy"][at][0]), float(c["xy"][at][1]), float(o[0]), float(o[1]),
                                float(c["s"][1] - c["s"][0])]))
    if not free:
        return None
    fast.require(667, "tunnel_approach_lines")
    flat, offs = fast._ef.tunnel_approach_lines(
        np.ascontiguousarray(np.asarray([f[2] for f in free], np.float64).reshape(-1)),
        np.ascontiguousarray(np.concatenate(lines).reshape(-1)),
        np.r_[0, np.cumsum([len(ln) for ln in lines])].astype(np.int64), float(APPROACH_M), float(APPROACH_JOIN_M),
        float(APPROACH_NODE_M), float(APPROACH_COS))
    flat, offs = np.asarray(flat, np.float64).reshape(-1, 2), np.asarray(offs, np.int64)
    ext, steep = {}, set()  # (chain, end) -> (its approach's samples outward, the road's surface at the portal and them)
    for n, (i, e, row) in enumerate(free):
        pts = flat[offs[n]:offs[n + 1]]
        if len(pts) * row[4] < APPROACH_MIN_M:
            continue
        q = np.concatenate([np.asarray([row[:2]], np.float64), pts])
        g = np.asarray(owner._ends_ground(q), np.float64)
        if not np.isfinite(g).all():
            continue
        ext[(i, e)] = (pts, g)
        # (a road surface steeper than the model's grade over APPROACH_SLOPE_M: the plans' ground of something else
        # across the approach, a railway's bed at grade over the Harbor Tunnel's north mouths, 12-17 % along the road
        # for 40 m. Such an end is carried on all the same when the network can be solved so (Fort McHenry's east
        # approaches out of a pit in the elevation); when it cannot, these ends stay pinned and the rest is solved)
        k = max(1, int(round(APPROACH_SLOPE_M / row[4])))
        if len(g) > k and float(np.abs(g[k:] - g[:-k]).max()) > GRADE * k * row[4]:
            steep.add((i, e))
    if not ext:
        return None
    for trial in ([ext] if not steep else [ext, {k: v for k, v in ext.items() if k not in steep}]):
        if not trial:
            break
        got = _one_solve(owner, chains, active, ends, trial, mid)
        if got is not None:
            return got
    return None


def _approaches_again(z, held, k0, targets, weights, lowers, uppers, params, offsets, spans):
    """_one_solve's floors with side-by-side bores held at one (held: tunnel_twin_hold's, the tunnels' samples alone)
    and each approach solved once more to its portal as held: the approach's samples with the portal's and the next
    one's inside it held at their heights (the floor's height and grade there), the approach's bounds and targets as
    before, the curve limit from the one the network was solved on (k0) down APPROACH_K. An approach whose portal the
    hold lowered must fall further to it: on its own curve, not by the hold's own ease (a slip lane's approach
    turning away from the bore it joins stepped 0.4 m where the two stopped being side by side). Where that cannot be
    solved the approach keeps its profile, lowered by the portal's change eased out over APPROACH_HOLD_M."""
    out = held.copy()
    jobs = []               # (chain, the approach's samples, the outermost first, then the portal's and the next inside)
    for j, (n0, m) in enumerate(spans):
        a, b = int(offsets[j]), int(offsets[j + 1])
        for idx in ((np.arange(a, a + n0 + 2) if n0 > 0 and m >= 2 else None),
                    (np.arange(b - 1, a + n0 + m - 3, -1) if b - a - n0 - m > 0 and m >= 2 else None)):
            if idx is None:
                continue
            if len(idx) >= 3 and np.abs(held[idx] - z[idx]).max() > 1e-6:
                jobs.append((j, idx))
    if not jobs:
        return out
    cat = lambda v: np.concatenate([np.concatenate(v)[idx] for _j, idx in jobs])     # noqa: E731
    t, w, lo, up = cat(targets), cat(weights), cat(lowers), cat(uppers)
    offs = np.r_[0, np.cumsum([len(idx) for _j, idx in jobs])].astype(np.int64)
    for n, (_j, idx) in enumerate(jobs):
        a, e = offs[n], offs[n + 1]
        # (the approach's own samples beside another bore's tunnel (portals staggered along the road: the hold's answer
        # there is that bore's floor where it is the lower): under that floor, one surface across the row and the
        # row's roof clear over it; no pin: the approach is one curve all along)
        cap = held[idx[:-2]] < z[idx[:-2]] - 1e-6
        up[a:e - 2] = np.where(cap, np.minimum(up[a:e - 2], held[idx[:-2]]), up[a:e - 2])
        lo[a:e - 2] = np.minimum(lo[a:e - 2], up[a:e - 2])
        t[a:e - 2] = np.minimum(t[a:e - 2], up[a:e - 2])
        lo[e - 2:e] = up[e - 2:e] = t[e - 2:e] = held[idx[-2:]]
    for n, (j, idx) in enumerate(jobs):         # (each approach on its own: one that cannot be solved is eased alone)
        a, e = int(offs[n]), int(offs[n + 1])
        solved = None
        if bool((lo[a:e] <= up[a:e] + 1e-9).all()):
            for k in [v for v in (K,) + tuple(APPROACH_K) if v <= k0]:
                prm = np.asarray([params[j]], np.float64).copy()
                prm[:, 1] = k
                zz, info = fast._ef.carriageway_profiles(
                    np.ascontiguousarray(t[a:e]), np.ascontiguousarray(w[a:e]), np.ascontiguousarray(lo[a:e]),
                    np.ascontiguousarray(up[a:e]), np.asarray([0, e - a], np.int64), prm, np.zeros((0, 5), np.int64),
                    np.zeros(0), carriageways.ROUNDS, math.inf)
                if info["converged"] and info["feasible"]:
                    solved = np.asarray(zz, np.float64)
                    break
                if info["timed_out"] or not info["infeasible"]:
                    break
        if solved is not None:
            out[idx[:-2]] = solved[:-2]
        else:
            d = np.arange(len(idx) - 2, 0, -1) * params[j][3] / APPROACH_HOLD_M      # (m out of the portal / the reach)
            d = np.clip(d, 0., 1.)
            out[idx[:-2]] = z[idx[:-2]] + (held[idx[-2]] - z[idx[-2]]) * (1. - d * d * (3. - 2. * d))
    return out


def _one_solve(owner, chains, active, ends, ext, mid):
    """_one_profile's solve with the approaches ext ({(chain, end): (samples outward, the road's surface at the portal
    and them)}); a free end without one pinned. None: not solved so. chains' "portal" is not changed."""
    local = {i: j for j, i in enumerate(active)}
    portal = {i: np.asarray(chains[i]["portal"], np.float64).copy() for i in active}
    fast.require(667, "tunnel_profile_bounds")
    prm = np.asarray([COVER, BOX_NEED_M, GRADE, APPROACH_CUT_M, .2, APPROACH_W, APPROACH_W_END, APPROACH_END_M, 1.,
                      APPROACH_W_BOX], np.float64)
    targets, weights, lowers, uppers, params, xys, ss, spans, holds, olds = [], [], [], [], [], [], [], [], [], []
    for i in active:
        c = chains[i]; s = c["s"]; m = len(s)
        h = float(s[1] - s[0])
        a0, a1 = ext.get((i, 0)), ext.get((i, 1))
        n0, n1 = (len(a0[0]) if a0 else 0), (len(a1[0]) if a1 else 0)
        g = np.asarray(c["ground"], np.float64).copy()
        pin = [np.nan, np.nan]
        for e, (at, a) in enumerate(((0, a0), (-1, a1))):
            if a is not None:
                g[at] = a[1][0]         # (the portal on its road's own surface, as its approach's samples)
            elif len(ends[node(c["xy"][at])]) == 1 and (i, at) not in mid:
                pin[e] = float(portal[i][e])
        gx = np.concatenate([a0[1][:0:-1] if a0 else g[:0], g, a1[1][1:] if a1 else g[:0]])
        xy = np.concatenate([a0[0][::-1] if a0 else c["xy"][:0], c["xy"], a1[0] if a1 else c["xy"][:0]])
        sx = (np.arange(n0 + m + n1) - n0) * h          # (the tunnel's own arcs from 0, as c["s"]: linspace's step)
        wet = np.concatenate([np.zeros(n0, bool), np.asarray(c["wet"], bool), np.zeros(n1, bool)])
        got = fast._ef.tunnel_profile_bounds(
            np.ascontiguousarray(sx), np.ascontiguousarray(gx), np.ascontiguousarray(wet), int(n0), int(n1),
            float(pin[0]), float(pin[1]), prm)
        t, w, lo, up = (np.asarray(v, np.float64).copy() for v in got[:4])
        sl = slice(n0, n0 + m)
        olds.append(np.asarray(got[4], bool)[sl])
        t[sl], w[sl], up[sl] = _survey(owner, c, s, np.asarray(c["wet"], bool), t[sl], w[sl], up[sl])
        targets.append(t); weights.append(w); lowers.append(lo); uppers.append(up)
        params.append([GRADE, K, 2.e4, h, 200.])
        xys.append(xy); ss.append(sx); spans.append((n0, m))
        holds.append(np.concatenate([np.zeros(n0), np.ones(m), np.zeros(n1)]))
    offsets = np.r_[0, np.cumsum([len(t) for t in targets])].astype(np.int64)
    pack = lambda a: np.ascontiguousarray(np.concatenate(a), np.float64)
    rows = []
    for adjacent in ends.values():
        selected = [(local[i], spans[local[i]][0] + (0 if at == 0 else spans[local[i]][1] - 1))
                    for i, at in adjacent if i in local]
        for a in selected[1:]:
            rows.append([a[0], a[1], selected[0][0], selected[0][1], 0])
    for (i, at), (b, k) in sorted(mid.items()):
        if i in local and b in local:       # (a lane joining a bore inside the tunnel: at the bore's floor there)
            rows.append([local[i], spans[local[i]][0] + (0 if at == 0 else spans[local[i]][1] - 1),
                         local[b], spans[local[b]][0] + k, 0])
    if any(bool((lo > up + 1e-9).any()) for lo, up in zip(lowers, uppers)):
        return None
    fast.require(677, "subsea profiles")
    # (the model's curve first; a network that cannot run through its portals on it (water close behind a portal with a
    # short approach: the floor has to be under the bed's cover there, the Harbor Tunnel's north end) on a tighter one,
    # APPROACH_K: still one curve through the mouth, 0.1 / 0.2 g at 70 mph for 10 / 5 m per %)
    for k in (K,) + tuple(APPROACH_K):
        prm_k = np.asarray(params, np.float64).copy()
        prm_k[:, 1] = k
        z, info = fast._ef.carriageway_profiles(
            pack(targets), pack(weights), pack(lowers), pack(uppers), offsets, prm_k,
            np.asarray(rows, np.int64).reshape(-1, 5), np.zeros(len(rows)), carriageways.ROUNDS, math.inf)
        if info["converged"] and info["feasible"]:
            break
        if info["timed_out"] or not info["infeasible"]:
            break
    if not (info["converged"] and info["feasible"]):
        log.info("subsea: one profile through the portals unsolved (%s) at %s: its portals pinned as before",
                 info["status"], chains[active[0]]["name"] or "an unnamed tunnel")
        return None
    z = np.asarray(z, np.float64)
    if len(active) >= 2:
        # (side-by-side bores at one floor inside the tunnel, the lower: holds is 0 on every approach's samples. The
        # held floors' approaches are then solved once more below, each to its own portal as held)
        fast.require(667, "tunnel_twin_hold")
        # (... and once more while that moves anything: a bore whose portal lies further out than its neighbour's runs
        # beside the neighbour's approach for its first metres, and takes that approach's fall to its held portal: the
        # Elbtunnel's west bores stepped 0.2 m in 8 m where their neighbours' tunnels began)
        for _round in range(HOLD_ROUNDS):
            held = np.asarray(fast._ef.tunnel_twin_hold(
                pack([v.reshape(-1) for v in xys]), np.ascontiguousarray(z, np.float64), pack(ss), offsets,
                np.asarray([chains[i]["width"] / 2 for i in active], np.float64),
                float(TWIN_GAP_M), float(TWIN_COS), float(HOLD_DZ_FULL_M), float(HOLD_DZ_OFF_M), float(TWIN_EASE_M),
                float(TWIN_EASE_GRADE), float(TWIN_EASE_GROW), pack(holds)), np.float64)
            again = _approaches_again(z, held, k, targets, weights, lowers, uppers, params, offsets, spans)
            done = float(np.abs(again - z).max()) <= HOLD_DONE_M
            z = again
            if done:
                break
    floors, approaches = [], {}
    for j, i in enumerate(active):
        n0, m = spans[j]
        zc = z[offsets[j]:offsets[j + 1]]
        floors.append(zc[n0:n0 + m])
        c = chains[i]
        # (each approach: its points from the portal outward, its solved heights, the road's own surface there)
        if (i, 0) in ext:
            approaches[(i, 0)] = (np.concatenate([c["xy"][:1], ext[(i, 0)][0]]), zc[n0::-1].copy(), ext[(i, 0)][1])
        if (i, 1) in ext:
            approaches[(i, 1)] = (np.concatenate([c["xy"][-1:], ext[(i, 1)][0]]), zc[n0 + m - 1:].copy(),
                                  ext[(i, 1)][1])
    return np.concatenate(floors), approaches, np.concatenate(olds)


def _profiles(owner, comp, pool, roads_ground=None, streets=None):
    """{part key: floor array} and actual wet-chain membership; None on an unsolved/missing-input bore. streets: the
    ground roads (as roads_ground) the burial reads (_buried)."""
    if owner.water is None:
        return None
    keys = sorted(comp)
    parts = [(k, np.asarray(pool[k][1], np.float64)) for k in keys]
    sequences = carriageways.chains(parts, tol=1e-6)
    chains, locations, ends = [], {}, {}
    for seq in sequences:
        pieces, offset = [], 0.
        for index, reverse in seq:
            key, xy = parts[index]
            ss = np.r_[0., np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]
            if len(xy) < 2 or ss[-1] <= 0:
                return None
            locations[key] = (len(chains), offset + (ss[-1] - ss if reverse else ss))
            q = xy[::-1] if reverse else xy
            pieces.append(q if not pieces else q[1:])
            offset += ss[-1]
        xy = np.concatenate(pieces)
        arc = np.r_[0., np.cumsum(dnp.hypot(*np.diff(xy, axis=0).T))]
        # (a chain that ends where it starts is a loop inside the network: its two ends are one joint, tied below, and the
        # network's portals are its other chains'. Boston's I-93 and I-90 under Fort Point Channel, 72 parts with one such
        # loop, were all left out for it)
        if arc[-1] <= 0 or (node(xy[0]) == node(xy[-1]) and not (LAST_ON and len(sequences) > 1)):
            if _final(owner, xy[[0, -1]], "a chain without portals (a loop)"):
                return LEFT_OUT
            log.warning("subsea chain has no identifiable portals")
            return None
        s = np.linspace(0., arc[-1], max(2, math.ceil(arc[-1] / STEP) + 1))
        q = np.column_stack([dnp.interp(s, arc, xy[:, i]) for i in range(2)])
        for at in (0, -1):
            ends.setdefault(node(q[at]), []).append((len(chains), at))
        ground = np.asarray((owner._raw_ground if owner.raw is not None else owner._ground)(q), np.float64)
        lat, lon, _ = owner.frame.enu_to_geodetic(q[:, 0], q[:, 1], 0.)
        depth, level = owner.water(lat, lon)[:2]
        depth, level = np.asarray(depth, np.float64), np.asarray(level, np.float64)
        if ((depth > .5) & ~np.isfinite(level)).any():
            log.warning("subsea profile has no water surface datum")
            return None
        level = np.asarray(owner.frame.geodetic_to_enu(lat, lon, np.where(np.isfinite(level), level, 0.))[2])
        # Pin to the common raw ground datum (the grader with its tunnel plans would recurse here; owner.ends, the road
        # plans alone, does not: PIN_ROAD_M). Open approaches are graded to this very same solved floor afterwards.
        portal = ground[[0, -1]]
        road_portal = portal.copy()
        if getattr(owner, "ends", None) is not None:
            gfn = owner._raw_ground if owner.raw is not None else owner._ground
            for e, (at, nx) in enumerate(((0, 1), (-1, -2))):
                d = q[at] - q[nx]
                d = d / max(float(dnp.hypot(d[0], d[1])), 1e-9)
                out = q[at] + np.outer(PIN_ROAD_RUN_M, d)
                road = np.asarray(owner._ends_ground(out), np.float64)
                diff = np.asarray(gfn(out), np.float64) - road
                if np.isfinite(diff).all() and ((diff > PIN_ROAD_M).all() or (diff < -PIN_ROAD_M).all()):
                    road_portal[e] = road[0]
                elif np.isfinite(diff).all() and diff[0] > PIN_ROAD_M and _wall_at(q[at], d, gfn, pool[parts[seq[0][0]][0]][0].cls):
                    road_portal[e] = road[0]
        island = False
        for e, at in enumerate((0, -1)):
            h = seaislands.portal_z(owner.water, float(lat[at]), float(lon[at]))
            if h is not None:           # (an island the elevation holds at the sea's level: no pin of the elevation's)
                portal[e] = road_portal[e] = float(owner.frame.geodetic_to_enu(lat[at], lon[at], h)[2])
                island = True
        if not np.isfinite(ground).all() or not np.isfinite(depth).all():
            log.warning("subsea profile has incomplete ground/water inputs")
            return None
        chains.append(dict(xy=q, s=s, ground=ground, depth=depth, level=level, portal=portal,
                           road_portal=road_portal, island=island,
                           keys=((parts[seq[0][0]][0], seq[0][1]), (parts[seq[-1][0]][0], seq[-1][1])),
                           name=next((pool[parts[i][0]][5] for i, _ in seq if len(pool[parts[i][0]]) > 5 and pool[parts[i][0]][5]), ""),
                           width=max(pool[parts[i][0]][0].width for i, _ in seq),
                           spec=max((pool[parts[i][0]][0] for i, _ in seq), key=lambda sp: sp.width)))
    # The resolver can gather nearby parallel/crossing bores. Only coincident source ends are topology here.
    groups = list(range(len(chains)))
    def root(i):
        while groups[i] != i:
            groups[i] = groups[groups[i]]; i = groups[i]
        return i
    for adjacent in ends.values():
        for a, _ in adjacent[1:]: groups[root(a)] = root(adjacent[0][0])
    # (t1j, BNE_ROADSYS=surface) a chain's end inside another chain's carriageway away from its ends: a lane joining a
    # bore inside the tunnel (earthfast tunnel_mid_joins), no portal: {(chain, at): (the other chain, its sample)}; the
    # two are one network
    mid = {}
    import roads
    if roads.UNDERWATER_BOX and ONE_PROFILE and len(chains) >= 2:
        fast.require(667, "tunnel_mid_joins")
        got = np.asarray(fast._ef.tunnel_mid_joins(
            np.ascontiguousarray(np.concatenate([c["xy"].reshape(-1) for c in chains]), np.float64),
            np.r_[0, np.cumsum([len(c["s"]) for c in chains])].astype(np.int64),
            np.asarray([c["width"] / 2 for c in chains], np.float64),
            np.asarray([len(ends[node(c["xy"][at])]) == 1 for c in chains for at in (0, -1)], bool),
            float(MID_JOIN_M), int(MID_JOIN_SKIP)), np.int64).reshape(-1, 2)
        for n, (b, k) in enumerate(got.tolist()):
            if b >= 0:
                mid[(n // 2, 0 if n % 2 == 0 else -1)] = (int(b), int(k))
                groups[root(n // 2)] = root(int(b))
    free = {root(i): [] for i in range(len(chains))}
    for adjacent in ends.values():
        if len(adjacent) == 1 and adjacent[0] not in mid:
            i, at = adjacent[0]; free[root(i)].append((i, at))
    eligible = set()
    for group in free:
        portals = free[group]
        if len(portals) < 2:
            if any((c["depth"] > .5).any() for i, c in enumerate(chains) if root(i) == group):
                if _final(owner, [c["xy"][at] for i, c in enumerate(chains) if root(i) == group for at in (0, -1)],
                          "fewer than two mapped portals"):
                    return LEFT_OUT
                log.warning("subsea component has fewer than two mapped portals")
                return None
            continue
        low = min(chains[i]["portal"][0 if at == 0 else 1] for i, at in portals)
        for i, c in enumerate(chains):
            if root(i) != group: continue
            c["wet"] = (c["depth"] > .5) & (c["ground"] - low <= 60.)
            if c["wet"].any(): eligible.add(group)
    active = [i for i in range(len(chains)) if root(i) in eligible]
    membership = {k: root(i) in eligible for k, (i, _) in locations.items()}
    if not active:
        return {}, membership
    local = {i: j for j, i in enumerate(active)}
    offsets = np.r_[0, np.cumsum([len(chains[i]["s"]) for i in active])].astype(np.int64)
    pack = lambda a: np.ascontiguousarray(np.concatenate(a), np.float64)
    import roads
    if roads.UNDERWATER_BOX and ONE_PROFILE and roads_ground is not None:
        got = _one_profile(owner, chains, active, ends, roads_ground, mid)
        if got is not None:
            z, appr, old = got
            result, olds = {}, {}
            for k, (i, s) in locations.items():
                if i in local:
                    j = local[i]
                    result[k] = dnp.interp(s, chains[i]["s"], z[offsets[j]:offsets[j + 1]])
                    # (the part's points on a pinned portal's side: no box there, roads.TunnelProfiles._solve)
                    olds[k] = dnp.interp(s, chains[i]["s"], old[offsets[j]:offsets[j + 1]].astype(np.float64)) > .5
            # (each approach under the part its portal is an end of: (is it the part's last point, xy, z))
            approaches = {}
            for (i, e), (xy, za, ga) in sorted(appr.items()):
                key, rev = chains[i]["keys"][e]
                approaches.setdefault(key, []).append((bool((e == 1) != rev), xy, za, ga))
            # (the ends joined to another bore inside the tunnel: no mouth there, roads.TunnelProfiles._solve)
            joins = set()
            for (i, at) in sorted(mid):
                if i in local:
                    key, rev = chains[i]["keys"][0 if at == 0 else 1]
                    joins.add((key, bool((at != 0) != rev)))
            return result, membership, approaches, joins, olds
    # The portals pinned to the roads meeting them where the elevation there differs (PIN_ROAD_M), and where that
    # cannot be solved, to the raw elevation as before: such a network is never lost to the road pins.
    ok = lambda info: info["converged"] and info["feasible"]
    buried = set()              # (the networks _buried put under the ground)

    def flat(c):
        sides = None if getattr(c["spec"], "cls", None) is None else \
            roads.tunnel_side_ground(c["xy"], c["s"], c["ground"], c["spec"],
                                     owner._raw_ground if owner.raw is not None else owner._ground, streets)
        if sides is None:
            return np.zeros(len(c["s"]), bool)
        return np.logical_and.reduce([np.abs(np.nan_to_num(v, nan=np.inf) - c["ground"]) <= roads.BURY_FLAT_M
                                      for v in sides])

    def finish(z, info, solve, last, targets, weights, pins):
        """z, info of a solved network: buried under flat ground (_buried), then its wet crests flattened."""
        buried.clear()
        if BURY_ON:
            got = _buried([z[offsets[j]:offsets[j + 1]] for j in range(len(active))], chains, active, ends, pins,
                          [root(i) for i in active], targets, weights, flat, streets)
            if got is not None:
                # (its box's room first: the smoothing left it 4.5-5 m of cover, its roof through the street over it,
                # where the ground steps up beside; then as it comes, where that cannot be met)
                up = last["up"]
                last_up = np.minimum(up, np.maximum(pack(got[3]), pack(last["lo"])))
                z2, info2 = solve(last_up, last["prm"], last["lo"], pack(got[0]), pack(got[1]))
                if not ok(info2):
                    z2, info2 = solve(up, last["prm"], last["lo"], pack(got[0]), pack(got[1]))
                if ok(info2):
                    z, info, (targets, weights) = z2, info2, got[:2]
                    buried.update(got[2])
                    log.info("subsea profile at %s: its dry stretches buried under flat ground",
                             chains[active[0]]["name"] or "an unnamed tunnel")
        return _flat_floors(z, info, solve, last, [chains[i]["wet"] for i in active], offsets, pack(targets),
                            pack(weights), chains[active[0]]["name"])

    def staged(pin, resort=False):
        targets, weights, lowers, uppers, reaches, params, yields, drops = [], [], [], [], [], [], [], []
        for i in active:
            c = chains[i]; s = c["s"]; wet = c["wet"]
            t = dnp.interp(s, [0., s[-1]], c[pin])
            t = np.where(wet, c["ground"] - COVER, t)
            w = np.where(wet, 1., .2)
            upper = np.where(wet, c["ground"] - COVER, c["ground"])
            t, w, upper = _survey(owner, c, s, wet, t, w, upper)
            lower = np.full(len(s), -np.inf)
            for at, p in [(0, c[pin][0]), (-1, c[pin][1])]:
                if len(ends[node(c["xy"][at])]) == 1:
                    if c["depth"][at] > .5:
                        if _final(owner, [ch["xy"][e] for ch in chains for e in (0, -1)],
                                  "a chain ends under water with nothing mapped beyond"):
                            return LEFT_OUT, None
                        log.warning("subsea chain ends under water; awaiting its missing source continuation")
                        return None, None
                    lower[at] = upper[at] = p
            # (a floor leaves its portal at the grade at most: a dry ground under that reach cannot bound it there. Used
            # only when the bounds as they are cannot be met: the second solve below, BNE_SUBSEA_RELAX)
            reach = upper.copy()
            yielded = upper.copy()
            for at in (0, -1):
                if np.isfinite(lower[at]):
                    reach = np.where(wet, reach, np.maximum(reach, lower[at] - GRADE * np.abs(s - s[at])))
            for at in (0, -1):
                if np.isfinite(lower[at]):
                    yielded = np.where(wet, np.maximum(yielded, np.minimum(lower[at] - YIELD_GRADE * np.abs(s - s[at]),
                                                                           c["ground"])), yielded)
            dropped = lower.copy()
            for at in (0, -1):
                if np.isfinite(lower[at]):
                    d = np.abs(s - s[at])
                    inside = d > 0
                    if inside.any():
                        cap = float(np.min(yielded[inside] + GRADE * d[inside]))     # (wet: the yielded cover)
                        if lower[at] - PIN_DROP_MAX_M <= cap < lower[at]:
                            dropped[at] = cap
            targets.append(t); weights.append(w); lowers.append(lower); uppers.append(upper); reaches.append(reach)
            yields.append(yielded); drops.append(dropped)
            params.append([GRADE, K, 2.e4, s[-1] / (len(s) - 1), 200.])
        rows = []
        for adjacent in ends.values():
            selected = [(local[i], at) for i, at in adjacent if i in local]
            for a in selected[1:]: rows.append([a[0], a[1], selected[0][0], selected[0][1], 0])
        pack = lambda a: np.ascontiguousarray(np.concatenate(a), np.float64)
        fast.require(677, "subsea profiles")
        last = {}

        def solve(up, prm=params, lo=lowers, tg=None, wt=None):
            last.update(up=up, prm=prm, lo=lo)      # (the stage that solves it: the crests flattened on its bounds)
            return fast._ef.carriageway_profiles(
                pack(targets) if tg is None else tg, pack(weights) if wt is None else wt, pack(lo), up, offsets,
                np.asarray(prm, np.float64), np.asarray(rows, np.int64).reshape(-1, 5), np.zeros(len(rows)),
                carriageways.ROUNDS, math.inf)
        pins = {(i, at): float(chains[i][pin][0 if at == 0 else 1]) for i in active for at in (0, -1)
                if np.isfinite(lowers[local[i]][at])}
        if resort:
            for reach_grade, grade, curve, over_dry, over_bed in LAST_STAGES:
                up = []
                for i, y, r in zip(active, yields, _reach(chains, active, ends, pins, reach_grade)):
                    c = chains[i]
                    up.append(np.maximum(y, np.minimum(r, c["ground"] + np.where(c["wet"], over_bed, over_dry))))
                    for at in (0, -1):
                        if (i, at) in pins:
                            up[-1][at] = pins[(i, at)]
                z, info = solve(pack(up), [[grade, curve] + p[2:] for p in params])
                if ok(info):
                    log.info("subsea profile at %s solved as a last resort: up to %.0f %%, its floor over the ground or "
                             "the bed near its portals by up to %.1f m", chains[active[0]]["name"] or "an unnamed tunnel",
                             100. * grade, max(0., float(np.max(np.asarray(z) - pack([chains[i]["ground"] for i in active])))))
                    break
                if info["timed_out"] or not info["infeasible"]:
                    break
            if ok(info):
                z, info = finish(z, info, solve, last, targets, weights, pins)
            return z, info
        info = None
        for g in ISLAND_GRADES if any(chains[i]["island"] for i in active) else ():
            up = []
            for i, u, lo in zip(active, uppers, lowers):
                c, s = chains[i], chains[i]["s"]
                for at in (0, -1):
                    if np.isfinite(lo[at]):
                        u = np.where(c["wet"], np.maximum(u, np.minimum(lo[at] - g * np.abs(s - s[at]), c["ground"])), u)
                up.append(u)
            z, info = solve(pack(up), [[g] + p[1:] for p in params])
            if ok(info):
                log.info("subsea profile at %s solved from its island portals at %.1f %%",
                         chains[active[0]]["name"] or "an unnamed tunnel", 100. * g)
                break
            if info["timed_out"] or not info["infeasible"]:
                break
        if info is None or not ok(info):
            z, info = solve(pack(uppers))
        if not ok(info) and info["infeasible"] and not info["timed_out"]:
            up = pack(yields)
            if not np.array_equal(up, pack(uppers)):
                z, info = solve(up)
                if ok(info):
                    log.info("subsea profile at %s solved with its cover near its portals yielding to their reach at %.0f %%",
                             chains[active[0]]["name"] or "an unnamed tunnel", 100. * YIELD_GRADE)
        if not ok(info) and info["infeasible"] and not info["timed_out"]:
            lo2 = pack(drops)
            if not np.array_equal(lo2, pack(lowers)):
                up2 = np.where(np.isfinite(lo2) & (lo2 < pack(lowers)), lo2, pack(yields))
                z, info = solve(up2, lo=[lo2])
                if ok(info):
                    log.info("subsea profile at %s solved with a portal lowered by up to %.2f m to leave it at the grade",
                             chains[active[0]]["name"] or "an unnamed tunnel",
                             float(np.max(pack(lowers)[lo2 < pack(lowers)] - lo2[lo2 < pack(lowers)])))
        if RELAX and not ok(info) and info["infeasible"] and not info["timed_out"]:
            # A dry ground falling inward from a portal faster than the grade (the Fort McHenry Tunnel's bore 2: its west
            # portal's point on the DEM's wall of the approach cut, 4.8 m, the street over the bore 28 m in 2.5 m: 8.2 %
            # asked, 8 % allowed; 2026-11-13): no floor leaves its portal steeply enough to stay under it, so there the
            # floor is held under the portal's reach instead (wet ground keeps its cover). Only after the bounds as they
            # are failed: every network solved before is solved by the same call on the same bounds. (RELAX: off by
            # default; such a network is then infeasible, and final below.)
            up = pack(reaches)
            if not np.array_equal(up, pack(uppers)):
                z, info = solve(up)
                if ok(info):
                    log.info("subsea profile at %s solved with its dry ground under its portals' reach",
                             chains[active[0]]["name"] or "an unnamed tunnel")
        # The least grade over GRADE, up to PORTAL_GRADE_MAX, that meets the bounds, the cover yielding near the portals
        # as above: on by default, after every stage above (a network they solve is solved as before, the same call on
        # the same bounds), before RELAX's last resort.
        for portal_grade in PORTAL_GRADES:
            if ok(info) or not info["infeasible"] or info["timed_out"]:
                break
            z, info = solve(pack(yields), [[portal_grade] + p[1:] for p in params])
            if ok(info):
                log.info("subsea profile at %s solved at up to %.0f %% (its floor leaving a portal on a hump over its "
                         "approach)", chains[active[0]]["name"] or "an unnamed tunnel", 100. * portal_grade)
        if RELAX and not ok(info) and info["infeasible"] and not info["timed_out"]:
            z, info = solve(pack(yields), [[STEEP_GRADE] + p[1:] for p in params])   # (the cover yielding as above)
            if ok(info):
                log.info("subsea profile at %s solved at up to %.0f %%", chains[active[0]]["name"] or "an unnamed tunnel",
                         100. * STEEP_GRADE)
        if ok(info):
            z, info = finish(z, info, solve, last, targets, weights, pins)
        return z, info

    z, info = staged("road_portal")
    if info is None:            # (a chain ending under water: LEFT_OUT, or None to wait for its continuation)
        return z
    if not ok(info) and any(not np.array_equal(chains[i]["road_portal"], chains[i]["portal"]) for i in active):
        z, info = staged("portal")
    resort = False
    # (only where the map holds no more of it: a network whose continuation is not read yet awaits it, as below)
    if LAST_ON and not ok(info) and info["status"] in _FINAL_SOLVE_STATUSES and info["infeasible"] \
            and not info["timed_out"] and _final(owner, [c["xy"][e] for c in chains for e in (0, -1)]):
        z2, info2 = staged("road_portal", resort=True)
        if ok(info2):
            z, info, resort = z2, info2, True
    if not ok(info):
        status = info["status"]
        with _failure_lock:
            _failure_counts[status] += 1
            count = _failure_counts[status]
        log.warning("subsea profile unsolved: %s (occurrence %d); grade %.6g, curve %.6g, bounds %.3g/%.3g m",
                    status, count, info["grade_excess"], info["curve_excess"], info["lower_shortfall_m"],
                    info["upper_excess_m"])
        if status in _FINAL_SOLVE_STATUSES and not info["timed_out"] and _final(
                owner, [c["xy"][e] for c in chains for e in (0, -1)], f"its bores cannot be solved ({status})"):
            return LEFT_OUT
        return None
    result = {}
    for k, (i, s) in locations.items():
        if i in local:
            j = local[i]
            result[k] = dnp.interp(s, chains[i]["s"], z[offsets[j]:offsets[j + 1]])
    under = [k for k, (i, _s) in locations.items() if root(i) in buried]
    return (Floors(result, result if resort else (), False, under) if resort or under else result), membership
