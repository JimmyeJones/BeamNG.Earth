"""spotscan.py repo cache anc_lat anc_lon x y [R] [zroad]: build the anchor road tile holding game point (x, y) with
buildings on, then list every mesh triangle and every row (props, guardrails, barriers) within R m of it standing over
the road (zroad .. zroad+2.5)."""
import sys, os, queue
repo, cache = sys.argv[1:3]
alat, alon, X, Y = map(float, sys.argv[3:7]); R = float(sys.argv[7]) if len(sys.argv) > 7 else 4.0
ZR = float(sys.argv[8]) if len(sys.argv) > 8 else None
sys.path.insert(0, os.path.join(repo, "server"))
import numpy as np
import blockworker as bw, geodesy, roads
bw.init(cache, False, True, True, True, True, queue.Queue(), 30, bw.AIRPORTS_POINTER, True)
fr = geodesy.EnuFrame(alat, alon, 0.); g, _ = bw._s.anchor(7, alat, alon)
TS = roads.tile_bbox(1, 0)[0] - roads.tile_bbox(0, 0)[0]
tx, ty = int(np.floor(X / TS)), int(np.floor(Y / TS))
P = bw._tile_parts(lambda *a, **k: None, fr, (tx, ty), 16, g, True, False, True, True, 0.0, None, "US", None,
                   (7, alat, alon), (alat, alon))
x0, y0 = roads.tile_bbox(tx, ty)[:2]
print("tile", tx, ty, "origin", x0, y0)
def mesh_like(m):
    try:
        if not (isinstance(m, tuple) and len(m) >= 2 and hasattr(m[0], "__len__") and len(m[0])):
            return False
        a = np.asarray(m[0], float)
        return a.ndim == 2 and a.shape[1] == 3
    except Exception:
        return False
def scan(name, m, origin):
    Pp = np.asarray(m[0], float) + np.asarray(origin, float); T = np.asarray(m[1], np.int64).reshape(-1, 3)
    mats = m[3] if len(m) > 4 else None; M = np.asarray(m[4]) if len(m) > 4 else None
    c = Pp[T].mean(1); d = np.hypot(c[:, 0] - X, c[:, 1] - Y)
    near = np.flatnonzero(d <= R)
    if not len(near): return
    zz = Pp[T[near]][:, :, 2]
    print("MESH %-16s tris near %4d  z %.2f..%.2f" % (name, len(near), zz.min(), zz.max()))
    if M is not None and mats is not None:
        for k in np.unique(M[near]):
            sel = near[M[near] == k]; t = Pp[T[sel]]
            n_ = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]); nn = np.linalg.norm(n_, axis=1)
            vert = int(((nn > 1e-9) & (np.abs(n_[:, 2]) < 0.3 * np.maximum(nn, 1e-12))).sum())
            cc = t.mean(1)
            if ZR is not None:
                vv = (nn > 1e-9) & (np.abs(n_[:, 2]) < 0.3 * np.maximum(nn, 1e-12)) & (t[:, :, 2].max(1) > ZR + 0.3)
                for tt in t[vv]:
                    print("        UP face x %.2f..%.2f y %.2f..%.2f z %.2f..%.2f" % (tt[:, 0].min(), tt[:, 0].max(), tt[:, 1].min(), tt[:, 1].max(), tt[:, 2].min(), tt[:, 2].max()))
            print("     mat %-26s n %4d vertical %4d z %.2f..%.2f  x %.1f..%.1f y %.1f..%.1f" % (
                mats[k], len(sel), vert, t[:, :, 2].min(), t[:, :, 2].max(), cc[:, 0].min(), cc[:, 0].max(), cc[:, 1].min(), cc[:, 1].max()))
for nm in sorted(vars(P)):
    v = getattr(P, nm)
    if mesh_like(v):
        scan(nm, v, (x0, y0, 0.))
    elif isinstance(v, dict):
        for k, m in v.items():
            if mesh_like(m): scan("%s[%s]" % (nm, k), m, (x0, y0, 0.))
    elif isinstance(v, (list, tuple)) and v and not mesh_like(v):
        hits = []
        for r in v:
            try:
                if mesh_like(r): scan(nm + "[]", r, (x0, y0, 0.)); continue
                rx, ry = float(r[1]), float(r[2])
                for ox, oy in ((0., 0.), (x0, y0)):
                    if np.hypot(rx + ox - X, ry + oy - Y) <= R + 6: hits.append((round(rx + ox, 1), round(ry + oy, 1), r[0] if isinstance(r[0], str) else type(r).__name__, [round(float(t), 2) if isinstance(t, (int, float, np.floating)) else (t if isinstance(t, str) else type(t).__name__) for t in list(r)[3:8]]))
            except Exception:
                pass
        for h in hits[:20]: print("ROW", nm, h)
# the chunks: what road surfaces are here and their widths
for c in P.chunks:
    n = np.asarray(c.get("n") or c.get("nodes") or [], float)
    if n.ndim != 2 or len(n) < 2: continue
    d = np.hypot(n[:, 0] + (x0 if n[:, 0].max() < TS + 50 else 0) - X, n[:, 1] + (y0 if n[:, 1].max() < TS + 50 else 0) - Y)
    if d.min() < R + 15:
        print("CHUNK", {k: (v if isinstance(v, (str, int, float, bool)) else type(v).__name__) for k, v in c.items() if k not in ("n", "nodes")}, "dmin %.1f" % d.min())
