"""build_towers.py: server/data/towers.npz, OpenStreetMap's communication masts and towers of the world, for
towersource.py (worldprops draws each as the cell tower model; Overture keeps only man_made=communications_tower).

Kept: man_made=communications_tower; man_made=mast and man_made=tower whose tower:type is communication, radio,
television, broadcast or telecommunication (not lighting masts, sirens, flag or navigation masts, nor an untyped one).
Nodes, and the centres of ways. Fetched from the public Overpass API mirrors in boxes (--fetch: no key, no paid
service; a box the servers time out on is quartered), one tab-separated file each in --osm DIR, which a rerun skips.
ODbL 1.0, (c) OpenStreetMap contributors (server/data/towers.NOTICE.md).

Output arrays (no pickles), sorted by (lat, lon, id): lat, lon int32 (1e-7 degree), id int64 (OSM id; negative: a
way), height_dm uint16 (the mapped height= in decimetres, 0 unmapped or unreadable), kind uint8 (towersource.KINDS).

usage:
  python tools/build_towers.py --osm D:/bne-cache/towers --fetch      (then builds)
  python tools/build_towers.py --osm D:/bne-cache/towers              (builds from the boxes already fetched)
"""
import argparse
import glob
import os
import re
import sys
import time
import urllib.parse
import urllib.request

try:        # (first: numpy's AVX-512 kernels held back before anything imports numpy, tools/npyfirst.py)
    import npyfirst  # noqa: E402,F401
except ImportError:
    pass
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "server", "data", "towers.npz")
MIRRORS = ("https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
           "https://overpass-api.de/api/interpreter")
SEL = ('["man_made"~"^(mast|communications_tower)$"]',
       '["man_made"="tower"]["tower:type"~"^(communication|radio|television|broadcast|telecommunication)"]')
TYPES = re.compile(r"^(communication|radio|television|broadcast|telecommunication)")
KINDS = ("mast", "tower", "communications_tower")
STEP = 30


def query(s, w, n, e):
    parts = "".join(f"{t}{f}({s},{w},{n},{e});" for f in SEL for t in ("node", "way"))
    return ('[out:csv(::type,::id,::lat,::lon,man_made,"tower:type",height;false)]'
            f'[timeout:300];({parts});out center;')


def covered(osm, s, w, n, e):
    """A box already fetched holds this one (a rerun with another --step)."""
    for path in glob.glob(os.path.join(osm, "box_*.csv")):
        try:
            bs, bw, bn, be = (int(v) for v in os.path.basename(path)[4:-4].split("_"))
        except ValueError:
            continue
        if bs <= s and bw <= w and bn >= n and be >= e:
            return True
    return False


def fetch(osm, s, w, n, e, depth=0):
    path = os.path.join(osm, f"box_{s}_{w}_{n}_{e}.csv")
    if os.path.exists(path) or covered(osm, s, w, n, e):
        return
    data = urllib.parse.urlencode({"data": query(s, w, n, e)}).encode()
    for attempt in range(6):
        url = MIRRORS[attempt % len(MIRRORS)]
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "BeamNG.Earth-data-build"})
            body = urllib.request.urlopen(req, timeout=400).read()
            if body.lstrip().startswith(b"<"):          # (an HTML error page: busy, timed out)
                raise RuntimeError(body[-200:].decode("utf8", "replace").replace("\n", " "))
            with open(path + ".tmp", "wb") as f:
                f.write(body)
            os.replace(path + ".tmp", path)
            print(f"box {s},{w},{n},{e}: {body.count(b'\n')} rows", flush=True)
            return
        except Exception as ex:
            print(f"box {s},{w},{n},{e} try {attempt}: {str(ex)[:120]}", flush=True)
            time.sleep(20 + 20 * attempt)
    if depth < 3 and n - s >= 2:
        ms, mw = (s + n) // 2, (w + e) // 2
        for a, b, c, d in ((s, w, ms, mw), (s, mw, ms, e), (ms, w, n, mw), (ms, mw, n, e)):
            fetch(osm, a, b, c, d, depth + 1)
    else:
        sys.exit(f"gave up on box {s},{w},{n},{e}")


def height_dm(v):
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(m|ft|')?\s*$", v or "")
    if not m:
        return 0
    h = float(m.group(1)) * (0.3048 if m.group(2) in ("ft", "'") else 1.0)
    return int(round(h * 10)) if 0 < h < 1000 else 0


def build(osm, out):
    rows = {}
    for path in sorted(glob.glob(os.path.join(osm, "box_*.csv"))):
        with open(path, encoding="utf-8") as f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if len(c) < 6 or c[0] not in ("node", "way") or not c[2] or not c[3]:
                    continue
                made, ttype = c[4], c[5]
                if made != "communications_tower" and not TYPES.match(ttype):
                    continue
                oid = int(c[1]) * (-1 if c[0] == "way" else 1)
                rows[oid] = (int(round(float(c[2]) * 1e7)), int(round(float(c[3]) * 1e7)),
                             height_dm(c[6] if len(c) > 6 else ""), KINDS.index(made) if made in KINDS else 0)
    ids = np.array(sorted(rows), np.int64)
    a = np.array([rows[i] for i in ids], np.int64).reshape(-1, 4)
    order = np.lexsort((ids, a[:, 1], a[:, 0]))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp.npz"
    np.savez_compressed(tmp, lat=a[order, 0].astype(np.int32), lon=a[order, 1].astype(np.int32), id=ids[order],
                        height_dm=np.minimum(a[order, 2], 65535).astype(np.uint16), kind=a[order, 3].astype(np.uint8))
    os.replace(tmp, out)
    print(f"{len(ids)} towers ({int((a[:, 2] > 0).sum())} with a height), {os.path.getsize(out)} bytes -> {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--osm", required=True, help="folder of the fetched boxes")
    ap.add_argument("--fetch", action="store_true", help="fetch the boxes missing from --osm first")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--step", type=int, default=STEP, help="box size in degrees")
    args = ap.parse_args()
    os.makedirs(args.osm, exist_ok=True)
    if args.fetch:
        for s in range(-60, 90, args.step):
            for w in range(-180, 180, args.step):
                fetch(args.osm, s, w, min(s + args.step, 90), w + args.step)
    build(args.osm, args.out)


if __name__ == "__main__":
    main()
