"""Mapped parking lots on level ground (the BeamMP test of 2026-12-21: the Bridgewater marina's lot, 37.1433,-79.6708,
"lumpy and wavy, following bumpy terrain instead of being flat": the DEM under it varies 1.47 m, std 0.28 m about its
plane, and the lot followed every bump).

A mapped lot's ground is a plane fitted to the DEM over it (busyard.YardPlan, the bus yards' level yards: the outliers
of a tree or a wall left out once, the ground blended back to the terrain over FLAT_BLEND_M outside it), falling at most
LOT_SLOPE_MAX; a lot whose plane would move the ground more than LOT_MAX_CUT_M somewhere (terraced, on a shoulder) keeps
its terrain. Applied where the bus yards are (blockworker.ground, earthd.Server.ground: the DEM shaped before the road
grading), so the aisles and roads through a lot are graded onto the levelled ground after, with their own batters: no
step where they enter. Not the virtual aprons (aprons.py: their extent is a guess) and nothing the road plans read
(plan_elev is the DEM's). The lots come from Surface.lots (the cached infrastructure cells, which the block's painters
read anyway); a cell not cached yet levels nothing and the block is not kept (revisit.fault, Surface.lots's).
BNE_LOT_LEVEL=off: none."""
import os

import numpy as np

import busyard
import dmath
import mapgeom

ON = (os.environ.get("BNE_LOT_LEVEL") or "on").strip().lower() not in ("off", "0", "no", "false")
LOT_SLOPE_MAX = 0.08
LOT_MAX_CUT_M = 2.0
LOT_AREA_M2 = (150.0, 60000.0)
LOT_CLASSES = ("parking",)


def lot_items(surface, lat, lon):
    """[(id, [(lat (k,), lon (k,))])] of the mapped lots (outer rings) round the points: Surface.lots' infrastructure
    polygons of LOT_CLASSES, not aprons, within LOT_AREA_M2."""
    out, seen = [], set()
    for f in surface.lots(lat, lon) or ():
        if f is None or not len(f) or f.attrs.get("class") is None:
            continue
        sub = f.attrs.get("subtype")
        cls = f.attrs["class"].astype(str)
        for i in np.flatnonzero(np.isin(cls, LOT_CLASSES) & (f.kind == mapgeom.POLYGON)):
            if sub is not None and str(sub[i]) == "apron":
                continue
            fid = str(f.ids[i])
            if fid in seen:
                continue
            seen.add(fid)
            parts = f.parts(i)
            if not parts or not parts[0] or len(parts[0][0]) < 3:
                continue
            ring = np.asarray(parts[0][0], np.float64)
            kx = 111320.0 * dmath.cos(np.radians(float(ring[:, 1].mean())))
            x, y = ring[:, 0] * kx, ring[:, 1] * 110574.0
            area = 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y)))
            if not LOT_AREA_M2[0] <= area <= LOT_AREA_M2[1]:
                continue
            out.append(("lot:" + fid, [(ring[:, 1].copy(), ring[:, 0].copy())]))
    return out


class LotGrader(busyard.YardGrader):
    """apply(lat, lon, z): z with the mapped lots near the points levelled (busyard.YardGrader's, LotGrader's plans)."""
    plan_kw = {"slope_max": LOT_SLOPE_MAX, "max_cut": LOT_MAX_CUT_M}

    def __init__(self, dem, surface):
        super().__init__(dem, lambda la, lo: lot_items(surface, la, lo))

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
            items = self.pad_items(la, lo)
        except Exception:
            return z
        if not items:
            return z
        shape = np.broadcast(la, lo).shape
        base = np.array(np.broadcast_to(np.asarray(z, np.float64), shape), np.float64).ravel()
        la1 = np.broadcast_to(la, shape).ravel()
        lo1 = np.broadcast_to(lo, shape).ravel()
        wsum = np.zeros(len(base))
        zsum = np.zeros(len(base))
        wmax = np.zeros(len(base))
        for sid, rings in items:
            p = self._plan(sid, rings)
            if p.plane is None:
                continue
            x = (lo1 - p.lon0) * p.kx
            y = (la1 - p.lat0) * 110574.0
            near = (x >= p.lo[0] - busyard.FLAT_BLEND_M) & (x <= p.hi[0] + busyard.FLAT_BLEND_M) & \
                   (y >= p.lo[1] - busyard.FLAT_BLEND_M) & (y <= p.hi[1] + busyard.FLAT_BLEND_M)
            if not near.any():
                continue
            idx = np.flatnonzero(near)
            pts = np.column_stack((x[idx], y[idx]))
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
