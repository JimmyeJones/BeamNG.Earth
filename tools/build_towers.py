"""build_towers.py: server/data/towers.npz, OpenStreetMap's communication masts and towers of the world, for
towersource.py (worldprops draws each as the cell tower model; Overture keeps only man_made=communications_tower).

Kept: man_made=communications_tower; man_made=mast and man_made=tower whose tower:type is communication, radio,
television, broadcast or telecommunication (not lighting masts, sirens, flag or navigation masts, nor an untyped one).
Nodes, and the centres of ways' boxes. --fetch: two SPARQL queries over the whole planet at QLever's public osm-planet
index (University of Freiburg, https://qlever.dev/osm-planet, built from OpenStreetMap's planet: no key, no paid
service), kept in --osm DIR as qlever_*.tsv, which a rerun skips. --overpass instead asks the public Overpass API
mirrors box by box (a box the servers time out on is quartered; one tab-separated file each, skipped by a rerun): they
were overloaded on 2026-12-22 and got no further than 30 boxes. A build reads the qlever files when they are there,
else the boxes. ODbL 1.0, (c) OpenStreetMap contributors (server/data/towers.NOTICE.md).

Output arrays (no pickles), sorted by (lat, lon, id): lat, lon int32 (1e-7 degree), id int64 (OSM id; negative: a
way), height_dm uint16 (the mapped height= in decimetres, 0 unmapped or unreadable), kind uint8 (towersource.KINDS).

usage:
  python tools/build_towers.py --osm D:/bne-cache/towers --fetch      (then builds)
  python tools/build_towers.py --osm D:/bne-cache/towers              (builds from the files already fetched)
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
QLEVER = "https://qlever.dev/api/osm-planet"
UA = "BeamNG.Earth-data-build"
QUERIES = {
    "types": ('?o osmkey:man_made ?m . VALUES ?m {"mast" "tower"} ?o osmkey:tower:type ?t . '
              'FILTER REGEX(?t, "^(communication|radio|television|broadcast|telecommunication)")'),
    "communications_tower": ('?o osmkey:man_made ?m . VALUES ?m {"communications_tower"} '
                             'OPTIONAL { ?o osmkey:tower:type ?t }'),
}
OSM_IRI = re.compile(r"openstreetmap\.org/(node|way)/([0-9]+)>")
WKT_XY = re.compile(r"(-?[0-9.]+(?:[eE][-+]?[0-9]+)?) (-?[0-9.]+(?:[eE][-+]?[0-9]+)?)")


def query(s, w, n, e):
    parts = "".join(f"{t}{f}({s},{w},{n},{e});" for f in SEL for t in ("node", "way"))
    return ('[out:csv(::type,::id,::lat,::lon,man_made,"tower:type",height;false)]'
            f'[timeout:300];({parts});out center;')


def sparql(where):
    return ("PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:> PREFIX geo: <http://www.opengis.net/ont/geosparql#> "
            f"SELECT ?o ?m ?t ?h ?g WHERE {{ {where} ?o geo:hasGeometry/geo:asWKT ?g . "
            "OPTIONAL { ?o osmkey:height ?h } }")


def fetch_qlever(osm):
    """The two query results as TSV in osm (one request at a time; an error stops the build, nothing is retried)."""
    for name, where in QUERIES.items():
        path = os.path.join(osm, f"qlever_{name}.tsv")
        if os.path.exists(path):
            continue
        req = urllib.request.Request(QLEVER, data=urllib.parse.urlencode({"query": sparql(where)}).encode(),
                                     headers={"User-Agent": UA, "Accept": "text/tab-separated-values"})
        n = 0
        with urllib.request.urlopen(req, timeout=900) as r, open(path + ".tmp", "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
                n += chunk.count(b"\n")
        with open(path + ".tmp", "rb") as f:
            if not f.readline().startswith(b"?o\t"):
                sys.exit(f"{QLEVER}: not a result table: {path}.tmp")
        os.replace(path + ".tmp", path)
        print(f"qlever {name}: {n - 1} rows, {os.path.getsize(path)} bytes", flush=True)
        time.sleep(5)


def _literal(v):
    """A TSV cell's text: "..." (with @lang or ^^type) or a bare number."""
    m = re.match(r'^"(.*)"(?:@[\w-]+|\^\^.*)?$', v)
    return m.group(1) if m else v


def qlever_rows(osm):
    """(type, id, lat, lon, man_made, tower:type, height) of the fetched tables: a way's place is its box's centre
    (as Overpass's out center)."""
    for path in sorted(glob.glob(os.path.join(osm, "qlever_*.tsv"))):
        with open(path, encoding="utf-8") as f:
            next(f)
            for line in f:
                c = line.rstrip("\r\n").split("\t")
                m = OSM_IRI.search(c[0]) if len(c) >= 5 else None
                if m is None:                                   # (a relation: a handful in the world)
                    continue
                pts = [(float(x), float(y)) for x, y in WKT_XY.findall(c[4])]
                if not pts:
                    continue
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                yield (m.group(1), m.group(2), (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2, _literal(c[1]),
                       _literal(c[2]), _literal(c[3]))


def box_rows(osm):
    """The same of the Overpass boxes."""
    for path in sorted(glob.glob(os.path.join(osm, "box_*.csv"))):
        with open(path, encoding="utf-8") as f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if len(c) >= 6 and c[0] in ("node", "way") and c[2] and c[3]:
                    yield (c[0], c[1], float(c[2]), float(c[3]), c[4], c[5], c[6] if len(c) > 6 else "")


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
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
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
    whole = bool(glob.glob(os.path.join(osm, "qlever_*.tsv")))
    for kind, oid, lat, lon, made, ttype, height in (qlever_rows(osm) if whole else box_rows(osm)):
        if made != "communications_tower" and not TYPES.match(ttype):
            continue
        rows[int(oid) * (-1 if kind == "way" else 1)] = (int(round(lat * 1e7)), int(round(lon * 1e7)), height_dm(height),
                                                         KINDS.index(made) if made in KINDS else 0)
    if not rows:
        sys.exit(f"no towers in {osm}: nothing written")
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
    ap.add_argument("--osm", required=True, help="folder of the fetched files")
    ap.add_argument("--fetch", action="store_true", help="fetch what is missing from --osm first (QLever)")
    ap.add_argument("--overpass", action="store_true", help="with --fetch: from the Overpass mirrors, in boxes")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--step", type=int, default=STEP, help="box size in degrees")
    args = ap.parse_args()
    os.makedirs(args.osm, exist_ok=True)
    if args.fetch and not args.overpass:
        fetch_qlever(args.osm)
    elif args.fetch:
        for s in range(-60, 90, args.step):
            for w in range(-180, 180, args.step):
                fetch(args.osm, s, w, min(s + args.step, 90), w + args.step)
    build(args.osm, args.out)


if __name__ == "__main__":
    main()
