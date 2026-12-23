"""Mapped parking lots on level ground (the BeamMP test of 2026-12-21: the Bridgewater marina's lot, 37.1433,-79.6708,
"lumpy and wavy, following bumpy terrain instead of being flat": the DEM under it varies 1.47 m, std 0.28 m about its
plane, and the lot followed every bump).

A mapped lot's ground is a plane fitted to the DEM over it (busyard.YardPlan, the bus yards' level yards: the outliers
of a tree or a wall left out once, the ground blended back to the terrain over FLAT_BLEND_M outside it), falling at most
LOT_SLOPE_MAX; a lot whose plane would move the ground more than LOT_MAX_CUT_M somewhere (terraced, on a shoulder) keeps
its terrain. Applied where the bus yards are (blockworker.ground, earthd.Server.ground: the DEM shaped before the road
grading) and in the road plans' own ground (plan_elev), so an aisle or a road through a lot runs on its plane: planned on
the raw DEM they stood up to 1.2 m over or under the marina's levelled lot, 1.9 m in Bedford (37.3351,-79.5224). Not the
virtual aprons (aprons.py: their extent is a guess). The lots come from Surface.mapped_lots (the cached infrastructure cells, which the block's
painters read anyway, and a neighbour's within the blend's reach: a lot by a cell's edge is level on both sides of it); a
cell not cached yet levels nothing and the block is not kept (revisit.fault). A ground() call by no lot costs one test
of the cell's lots' boxes; a lot's plane is fitted when a point first comes near it.
BNE_LOT_LEVEL=off: none."""
import json
import os
from collections import OrderedDict

import numpy as np

import busyard
import dmath
import mapcells
import mapgeom
import revisit

ON = (os.environ.get("BNE_LOT_LEVEL") or "on").strip().lower() not in ("off", "0", "no", "false")
LOT_SLOPE_MAX = 0.08
LOT_MAX_CUT_M = 2.0
LOT_AREA_M2 = (150.0, 60000.0)
LOT_CLASSES = ("parking",)
# OSM parking= kinds that are no lot on the ground: the streets and the ground over an underground car park or round a
# multi-storey one were bent to its plane (downtown Richmond, 37.5369,-77.4319: 5.3 m at its edge)
LOT_NOT = frozenset({"underground", "multi-storey", "multistorey", "multi_storey", "multi-level", "rooftop"})


PLANS = 4096        # the lots' planes kept (a dense cell has over 300 lots; ~3 kB each)
BIN_M = 64.0        # a large ask's points are sorted into squares this wide, so each lot looks only at those by it
BIN_MIN = 4096
_TABLE = "_lot_table"


def _kind(tags):
    """OSM's parking= of a lot's tags (JSON text), "" without one."""
    if '"parking"' not in tags:
        return ""
    try:
        t = json.loads(tags)
    except ValueError:
        return ""
    return str(t.get("parking") or "").strip().lower() if isinstance(t, dict) else ""


class _Table:
    """One cell's mapped lots: ids, outer rings [(lat (k,), lon (k,))] and boxes (n, 4) lat0, lat1, lon0, lon1 with
    the blend's reach."""

    def __init__(self, f):
        self.ids, self.rings, boxes = [], [], []
        cls = f.attrs.get("class")
        if cls is not None:
            sub, tags = f.attrs.get("subtype"), f.attrs.get("tags")
            for i in np.flatnonzero(np.isin(np.asarray(cls).astype(str), LOT_CLASSES) & (f.kind == mapgeom.POLYGON)):
                if sub is not None and str(sub[i]) == "apron":
                    continue
                if tags is not None and _kind(str(tags[i])) in LOT_NOT:
                    continue
                parts = f.parts(i)
                if not parts or not parts[0] or len(parts[0][0]) < 3:
                    continue
                ring = np.asarray(parts[0][0], np.float64)
                kx = 111320.0 * dmath.cos(np.radians(float(ring[:, 1].mean())))
                x, y = ring[:, 0] * kx, ring[:, 1] * 110574.0
                area = 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y)))
                if not LOT_AREA_M2[0] <= area <= LOT_AREA_M2[1]:
                    continue
                self.ids.append("lot:" + str(f.ids[i]))
                self.rings.append([(ring[:, 1].copy(), ring[:, 0].copy())])
                a, b = busyard.FLAT_BLEND_M / 110574.0, busyard.FLAT_BLEND_M / kx
                boxes.append((ring[:, 1].min() - a, ring[:, 1].max() + a, ring[:, 0].min() - b, ring[:, 0].max() + b))
        self.boxes = np.asarray(boxes, np.float64).reshape(-1, 4)


def _table(f):
    """f's _Table, kept on it (a cell's Features are immutable; it goes when the map data's memory drops the cell)."""
    got = f.__dict__.get(_TABLE)
    if got is None:
        got = f.__dict__[_TABLE] = _Table(f)
    return got


def lots_near(surface, lat, lon):
    """[(id, rings, box)] of the mapped lots whose ground (the lot and its blend) meets the points' box, by id: the
    same whatever the box, from every cell the blend can come from (Surface.mapped_lots, FLAT_BLEND_M past it)."""
    la0, la1, lo0, lo1 = float(np.min(lat)), float(np.max(lat)), float(np.min(lon)), float(np.max(lon))
    out = {}
    for f in surface.mapped_lots(lat, lon, busyard.FLAT_BLEND_M):
        t = _table(f)
        b = t.boxes
        if not len(b):
            continue
        for i in np.flatnonzero((b[:, 0] <= la1) & (b[:, 1] >= la0) & (b[:, 2] <= lo1) & (b[:, 3] >= lo0)):
            out.setdefault(t.ids[i], (t.ids[i], t.rings[i], b[i]))
    return [out[k] for k in sorted(out)]


class _Bins:
    """Many points sorted into BIN_M squares: near(box) the indices of those in the squares the box meets."""

    def __init__(self, la, lo, boxes):
        self.la0, self.lo0 = float(la.min()), float(lo.min())
        self.sa = BIN_M / 110574.0
        self.so = BIN_M / (111320.0 * max(0.01, dmath.cos(np.radians(self.la0))))
        self.ny, self.nx = int((la.max() - self.la0) / self.sa) + 1, int((lo.max() - self.lo0) / self.so) + 1
        self.mark = np.zeros((self.ny, self.nx), bool)
        for b in boxes:
            r0, r1, c0, c1 = self._span(b)
            self.mark[r0:r1, c0:c1] = True
        code = ((la - self.la0) / self.sa).astype(np.int64) * self.nx + ((lo - self.lo0) / self.so).astype(np.int64)
        idx = np.flatnonzero(self.mark.ravel()[code])       # (the points by no lot: not sorted)
        order = np.argsort(code[idx], kind="stable")
        self.idx = idx[order]
        self.code = code[self.idx]

    def _span(self, b):
        return (max(int((b[0] - self.la0) / self.sa), 0), min(int((b[1] - self.la0) / self.sa) + 1, self.ny),
                max(int((b[2] - self.lo0) / self.so), 0), min(int((b[3] - self.lo0) / self.so) + 1, self.nx))

    def near(self, b):
        r0, r1, c0, c1 = self._span(b)
        rows = np.arange(r0, r1) * self.nx
        i0 = np.searchsorted(self.code, rows + c0)
        i1 = np.searchsorted(self.code, rows + c1)
        return np.concatenate([self.idx[a:z] for a, z in zip(i0, i1)] or [np.zeros(0, np.int64)])


class MapLots:
    """Surface.mapped_lots for the road plans: the cells read as the plans read their others, waiting for them."""

    def __init__(self, md):
        self.md = md

    def mapped_lots(self, lat, lon, pad_m=0.0):
        pla = pad_m / 110574.0
        plo = pad_m / (111320.0 * max(0.01, dmath.cos(np.radians(float(np.max(np.abs(lat)))))))
        got = [self.md.cell(k, layers=("infrastructure",), kind="demand").layers.get("infrastructure")
               for k in mapcells.cells_for_points(lat, lon, pla, plo)]
        return [f for f in got if f is not None and len(f)]


class LotGrader(busyard.YardGrader):
    """apply(lat, lon, z): z with the mapped lots near the points levelled (busyard.YardPlan's planes)."""
    plan_kw = {"slope_max": LOT_SLOPE_MAX, "max_cut": LOT_MAX_CUT_M}

    def __init__(self, dem, surface):
        super().__init__(dem, None)
        self.surface = surface
        self._plans = OrderedDict()

    def _plan(self, sid, rings):
        """The lot's YardPlan, fitted once (PLANS, the least used out); one read short (a DEM tile not there) is this
        ask's alone."""
        la, lo = rings[0]
        key = (sid, len(la), float(la.sum()), float(lo.sum()))
        with self._lock:
            p = self._plans.get(key)
            if p is not None:
                self._plans.move_to_end(key)
                return p
        import dem as demmod
        zoom = demmod.zoom_for(float(la.mean()), busyard.FLAT_ZOOM_M)
        with revisit.scope() as b:
            p = busyard.YardPlan(rings, lambda a, o: self.dem.sample(a, o, zoom), **self.plan_kw)
        if b.inputs_complete:
            with self._lock:
                self._plans[key] = p
                while len(self._plans) > PLANS:
                    self._plans.popitem(last=False)
        return p

    def apply(self, lat, lon, z):
        """z with the lots near the points levelled. Each point takes the mean of the planes of the lots it lies in or
        near, weighted by their YardPlan.weight (1 inside, falling to 0 over FLAT_BLEND_M outside), and the terrain the
        rest of the way (1 - the largest weight): a lot alone is its plane; two lots side by side (a lot mapped in
        pieces) blend into each other across their seam instead of the later one's blend overwriting the first's
        edge. Continuous, and the same whatever box asked."""
        la = np.asarray(lat, np.float64)
        lo = np.asarray(lon, np.float64)
        if la.size == 0:
            return z
        try:
            items = lots_near(self.surface, la, lo)
        except Exception:
            revisit.fault()             # (unlevelled: not kept so)
            return z
        if not items:
            return z
        shape = np.broadcast(la, lo).shape
        base = np.array(np.broadcast_to(np.asarray(z, np.float64), shape), np.float64).ravel()
        la1 = np.broadcast_to(la, shape).ravel()
        lo1 = np.broadcast_to(lo, shape).ravel()
        bins = _Bins(la1, lo1, [b for _, _, b in items]) if len(base) > BIN_MIN else None
        wsum = np.zeros(len(base))
        zsum = np.zeros(len(base))
        wmax = np.zeros(len(base))
        for sid, rings, box in items:
            idx = bins.near(box) if bins is not None else np.arange(len(base))
            a, o = la1[idx], lo1[idx]
            idx = idx[(a >= box[0]) & (a <= box[1]) & (o >= box[2]) & (o <= box[3])]
            if not len(idx):
                continue
            p = self._plan(sid, rings)
            if p.plane is None:
                continue
            pts = np.column_stack(((lo1[idx] - p.lon0) * p.kx, (la1[idx] - p.lat0) * 110574.0))
            w = p.weight(pts)
            mx, my, z0, gx, gy = p.plane
            zp = z0 + (pts[:, 0] - mx) * gx + (pts[:, 1] - my) * gy
            wsum[idx] += w
            zsum[idx] += w * zp
            wmax[idx] = np.maximum(wmax[idx], w)
        hit = wsum > 0
        out = base.copy()
        out[hit] = base[hit] + wmax[hit] * (zsum[hit] / wsum[hit] - base[hit])
        res = out.reshape(shape)
        return float(res) if res.ndim == 0 else res
