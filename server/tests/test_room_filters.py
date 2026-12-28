"""The road specs' room rules read only what is near (bug 301: a first visit's city cell spent a quarter of its planning
measuring every sample of a road against every segment of every other): the same answers as the full sweep, bit for bit."""
import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dnp  # noqa: E402
import roads  # noqa: E402


def beside_all(sp_pts, sp_dir, q, opposite=False, lo=0.0, hi=None, end=None, cos=None):
    """roads._mw_beside as it was: every sample against every segment."""
    hi = roads.MW_ROOM_M if hi is None else hi
    end = roads.MW_ROOM_END_M if end is None else end
    cos = roads.MW_ROOM_COS if cos is None else cos
    d = np.diff(q, axis=0)
    seg = dnp.hypot(d[:, 0], d[:, 1])
    keep = seg > 1e-6
    if not keep.any() or not len(sp_pts):
        return np.zeros(0), np.zeros(0, np.int64), np.zeros(0)
    a, d, seg = q[:-1][keep], d[keep], seg[keep]
    s0 = np.r_[0.0, np.cumsum(seg)][:-1]
    total = float(seg.sum())
    e = d / seg[:, None]
    rx = sp_pts[:, None, 0] - a[None, :, 0]
    ry = sp_pts[:, None, 1] - a[None, :, 1]
    along = rx * e[None, :, 0] + ry * e[None, :, 1]
    off = np.abs(rx * e[None, :, 1] - ry * e[None, :, 0])
    pos = s0[None, :] + along
    dot = sp_dir[:, None, 0] * e[None, :, 0] + sp_dir[:, None, 1] * e[None, :, 1]
    dot = -dot if opposite else np.abs(dot)
    ok = ((along >= 0.0) & (along <= seg[None, :]) & (pos >= end) & (pos <= total - end)
          & (dot >= cos) & (off >= lo) & (off <= hi))
    off = np.where(ok, off, np.inf)
    arg = off.argmin(axis=1)
    rows = np.arange(len(sp_pts))
    best = off[rows, arg]
    hit = np.isfinite(best)
    return best[hit], rows[hit], pos[rows, arg][hit] / total


def line(rng, n, step, at=(0.0, 0.0), turn=0.15):
    """A wandering road of n points about step m apart, some points twice."""
    h = rng.uniform(0, 6.28) + np.cumsum(rng.normal(0, turn, n))
    p = np.cumsum(np.c_[dnp.cos(h), dnp.sin(h)] * rng.uniform(0.2, 1.8, n)[:, None] * step, axis=0) + at
    return np.repeat(p, np.where(rng.random(n) < 0.1, 2, 1), axis=0)


class RoomFilters(unittest.TestCase):
    def test_beside_is_the_full_sweeps(self):
        rng = np.random.default_rng(301)
        hits = 0
        for t in range(600):
            p = line(rng, int(rng.integers(2, 40)), 25.0)
            pts, dirs, _f = roads._mw_samples(p)
            if t % 3 == 0:              # (beside it, either way round)
                q = p + rng.uniform(-20, 20, 2)
                q = q[::-1] if t % 2 else q
            elif t % 3 == 1:            # (exactly on the grid: ties between segments)
                p = np.round(p / 10.0) * 10.0
                pts, dirs, _f = roads._mw_samples(p)
                q = p + np.array([10.0, 0.0])
            else:
                q = line(rng, int(rng.integers(1, 60)), 25.0, rng.uniform(-300, 300, 2))
            for kw in ({}, {"opposite": True, "lo": 4.0, "hi": 40.0, "end": 0.0, "cos": 0.9}):
                a, b = beside_all(pts, dirs, q, **kw), roads._mw_beside(pts, dirs, q, **kw)
                for x, y in zip(a, b):
                    self.assertEqual((x.dtype, x.shape, x.tobytes()), (y.dtype, y.shape, y.tobytes()))
                hits += len(a[0])
        self.assertGreater(hits, 2000)

    def test_near_any_is_the_full_sweeps(self):
        rng = np.random.default_rng(302)
        seen = set()
        for _ in range(400):
            pts = line(rng, int(rng.integers(1, 12)), 10.0)
            lines = [line(rng, int(rng.integers(1, 15)), 20.0, rng.uniform(-150, 150, 2)) for _ in range(3)]
            want = any(len(ln) >= 2 and any(roads._line_dist(q, ln) < 25.0 for q in pts) for ln in lines)
            self.assertEqual(roads._near_any(pts, lines, 25.0), want)
            seen.add(want)
        self.assertEqual(seen, {True, False})

    def layer(self, rng, cell, ids):
        ls = [line(rng, int(rng.integers(2, 12)), 30.0, rng.uniform(-400, 400, 2)) / 100000.0 + (55.27, 25.19)
              for _ in ids]
        n = len(ids)
        f = types.SimpleNamespace(ids=ids, lonlat=np.concatenate(ls), part_off=np.arange(n + 1),
                                  ring_off=np.arange(n + 1), coord_off=np.r_[0, np.cumsum([len(x) for x in ls])])
        f._bnge_cell = (cell,)
        f._bnge_ctx_index = {"ids": ids}
        return Layer(f, n)

    def test_context_features_near_a_road(self):
        rng = np.random.default_rng(303)
        ctx = [self.layer(rng, "a", [f"w{i}" for i in range(60)]), self.layer(rng, "b", [f"w{i}" for i in range(40, 99)])]
        memo, some = {}, 0
        with mock.patch.object(roads, "_ctx_feats", wraps=roads._ctx_feats) as made:
            for i in range(60):
                s = slice(*roads._feat_span(ctx[0], i))
                a = ctx[0].lonlat[s]
                m = np.array([100700.0, 110540.0])
                p = (a - a[0]) * m
                lo, hi = p.min(axis=0) - 25.0, p.max(axis=0) + 25.0
                want = []
                for f, k in made._mock_wraps(ctx, f"w{i}"):
                    q = (f.lonlat[slice(*roads._feat_span(f, k))] - a[0]) * m
                    if not (np.any(q.max(axis=0) < lo) or np.any(q.min(axis=0) > hi)):
                        want.append((id(f), k))
                got = roads._ctx_near(memo, ctx, f"w{i}", a[0], m, lo, hi)
                self.assertEqual([(id(f), k) for f, k in got], want)
                some += len(want)
            self.assertEqual(made.call_count, 1)        # (the list made once a context, not once a road)
        self.assertGreater(some, 60)

    def test_far_segments_are_not_measured(self):
        x = np.arange(0.0, 200000.0, 20.0)
        q = np.c_[x, np.full(len(x), 12.0)]
        pts, dirs, _f = roads._mw_samples(np.array([[50000.0, 0.0], [50400.0, 0.0]]))
        big = []
        real = np.where

        def where(c, *a):
            big.append(np.size(c))
            return real(c, *a)
        with mock.patch.object(roads.np, "where", where):
            gaps, rows, _at = roads._mw_beside(pts, dirs, q)
        self.assertEqual((len(gaps), set(gaps.tolist())), (len(pts), {12.0}))
        self.assertLess(max(big), 60 * len(pts))        # (10000 segments, ~25 near it)


class Layer:
    def __init__(self, f, n):
        self.__dict__.update(f.__dict__)
        self.n = n

    def __len__(self):
        return self.n


if __name__ == "__main__":
    unittest.main()
