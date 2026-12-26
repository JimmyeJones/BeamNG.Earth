"""Filler roads across a parking lot left out (the play test of 2026-12-23: the hospital's lot in Rocky Mount,
36.9933,-79.8900).

Overture fills OpenStreetMap's gaps with TomTom's roads, of class "unknown". In a lot OSM maps by its aisles such a piece
is a guess at the way cars take between two aisles: drawn as a 7 m road, its bed level, it cut across the stalls and
made ledges in the lot. A road of unknown class from any source but OSM, at most LONG_M, every point of it within NEAR_M
of the cell's parking aisles, is left out as the cell's roads are decoded (mapdata), so every reader sees the same roads.
BNE_LOT_FILL=on keeps them (MapData.versions() keys it then)."""
import os

import numpy as np

import dmath
import dnp
import mapgeom

KEEP = (os.environ.get("BNE_LOT_FILL") or "off").strip().lower() in ("on", "1", "yes", "true")
LONG_M = 80.0
NEAR_M = 15.0               # (two aisles with their stalls between: ~18 m apart, so half of it and some)
STEP_M = 3.0
OSM = "OpenStreetMap"


def _aisles(f):
    out = np.zeros(len(f), bool)
    for name in ("subclass", "osm_service"):
        c = f.attrs.get(name)
        if c is not None:
            out |= np.asarray(c).astype(str) == "parking_aisle"
    t = f.rules.get("subclass")
    if t is not None and len(t.feature):
        maj = t.majors(len(f))
        hit = maj >= 0
        out[hit] |= np.asarray(t.value).astype(str)[maj[hit]] == "parking_aisle"
    return out


def filler(f):
    """(n,) bool: the roads of layer f left out."""
    out = np.zeros(len(f), bool)
    if any(k not in f.attrs for k in ("class", "src_dataset")):
        return out
    line = np.asarray(f.kind) == mapgeom.LINE
    cand = line & (np.asarray(f.attrs["class"]).astype(str) == "unknown") & \
        ~np.isin(np.asarray(f.attrs["src_dataset"]).astype(str), (OSM, ""))
    if not cand.any():
        return out
    aisle = line & _aisles(f) & ~cand
    if not aisle.any():
        return out
    lat0 = float(np.asarray(f.lonlat)[:, 1].mean())
    k = np.array([111320.0 * dmath.cos(np.radians(lat0)), 110574.0])
    base = np.asarray(f.lonlat, np.float64)[0]

    def dense(i):
        """(points no more than STEP_M apart along road i's lines, their length)."""
        pts, n = [], 0.0
        for part in f.parts(i):
            if not part or len(part[0]) < 2:
                continue
            p = (np.asarray(part[0], np.float64) - base) * k
            s = np.r_[0.0, np.cumsum(dnp.hypot(*np.diff(p, axis=0).T))]
            u = np.linspace(0.0, s[-1], max(2, int(np.ceil(s[-1] / STEP_M)) + 1))
            pts.append(np.column_stack([dnp.interp(u, s, p[:, 0]), dnp.interp(u, s, p[:, 1])]))
            n += float(s[-1])
        return (np.vstack(pts) if pts else np.zeros((0, 2))), n
    a = np.vstack([dense(int(i))[0] for i in np.flatnonzero(aisle)])
    for i in np.flatnonzero(cand):
        p, n = dense(int(i))
        if not len(p) or n > LONG_M:
            continue
        q = a[((a >= p.min(axis=0) - NEAR_M) & (a <= p.max(axis=0) + NEAR_M)).all(axis=1)]
        if len(q):
            d = p[:, None, :] - q[None, :, :]
            out[i] = bool(((d * d).sum(axis=2).min(axis=1) <= NEAR_M * NEAR_M).all())
    return out


def apply(f):
    """The cell's roads f without the fillers, or f itself when it has none (or the switch keeps them)."""
    if KEEP or f is None or not len(f):
        return f
    drop = filler(f)
    if not drop.any():
        return f
    g = mapgeom.take(f, ~drop)
    for name in ("_bnge_ctx", "_drive_built"):      # (mapdata's marks of the decode; the rest is by row, made again)
        if name in f.__dict__:
            g.__dict__[name] = f.__dict__[name]
    return g
