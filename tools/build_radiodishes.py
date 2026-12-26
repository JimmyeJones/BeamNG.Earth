"""build_radiodishes.py: server/data/radiodishes.npz, the world's radio telescopes that are dishes, for
server/radiodishes.py (buildings.tile_buildings draws each as one, and leaves out the buildings some are mapped as).

From OpenStreetMap's man_made=telescope with radio in its telescope:type, nodes, ways and areas, by one query to QLever's
public osm-planet index (tools/build_towers.py: where that comes from). The diameter is telescope:diameter, else
diameter (metres, or feet: 140'), else the one the other telescopes of the same name within ARRAY_M have (the Very
Large Array: 34 antennas, 2 of them sized; its unnamed points are empty pads), else a round outline's own; the height is
height=, within what a dish has (radiodishes.height). A point with none of them is left out: most are aerials, radars or
an array's empty pads. A telescope mapped twice (a node in its outline) is taken once.

Output arrays (no pickles), sorted by (lat, lon, id): lat, lon int32 (1e-7 degree: the middle of an outline's box), id
int64, type uint8 (0 node, 1 way, 2 relation), kind uint8 (radiodishes.DISH / LEAVE_OUT), building bool (mapped as a
building too), diam_cm, height_cm uint16 (as drawn). ODbL 1.0, (c) OpenStreetMap contributors
(server/data/radiodishes.NOTICE.md).

usage:
  python tools/build_radiodishes.py --osm D:/bne-cache/radiodishes --fetch      (then builds)
  python tools/build_radiodishes.py --osm D:/bne-cache/radiodishes              (builds from the file already fetched)
"""
import argparse
import math
import os
import re
import sys
import urllib.parse
import urllib.request

try:        # (first: numpy's AVX-512 kernels held back before anything imports numpy, tools/npyfirst.py)
    import npyfirst  # noqa: E402,F401
except ImportError:
    pass
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import radiodishes  # noqa: E402
import windturbines  # noqa: E402
from build_towers import QLEVER, UA, WKT_XY, _literal  # noqa: E402

OUT = os.path.join(ROOT, "server", "data", "radiodishes.npz")
FILE = "telescopes.tsv"
KEYS = ("telescope:type", "telescope:diameter", "diameter", "height", "building", "name", "telescope:spectrum")
OSM_IRI = re.compile(r"openstreetmap\.org/(node|way|relation)/([0-9]+)>")
ARRAY_M = 50000.0
M_LAT = 111195.0


def query():
    names = [f"?v{i}" for i in range(len(KEYS))]
    return ("PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:> PREFIX geo: <http://www.opengis.net/ont/geosparql#> "
            f"SELECT ?o {' '.join(names)} ?g WHERE {{ ?o osmkey:man_made \"telescope\" . ?o geo:hasGeometry/geo:asWKT ?g . "
            + " ".join(f"OPTIONAL {{ ?o osmkey:{k} {n} }}" for k, n in zip(KEYS, names)) + " }")


def fetch(osm):
    path = os.path.join(osm, FILE)
    if os.path.exists(path):
        return
    req = urllib.request.Request(QLEVER, data=urllib.parse.urlencode({"query": query()}).encode(),
                                 headers={"User-Agent": UA, "Accept": "text/tab-separated-values"})
    with urllib.request.urlopen(req, timeout=900) as r:
        body = r.read()
    if not body.startswith(b"?o\t"):
        sys.exit(f"{QLEVER}: not a result table")
    with open(path, "wb") as f:
        f.write(body)
    print(f"{body.count(b'\n') - 1} telescopes, {len(body)} bytes", flush=True)


def outline(wkt):
    """(lat, lon of the box's middle, the diameter of a circle of its area, 4 pi A / P^2, its area m2) of a WKT; the
    last three None, 0, 0 for a point or a line."""
    pts = np.array([(float(x), float(y)) for x, y in WKT_XY.findall(wkt)], np.float64)
    lon, lat = (pts.min(0) + pts.max(0)) / 2.0
    if not wkt.startswith(("POLYGON", "MULTIPOLYGON")):
        return lat, lon, None, 0.0, 0.0
    first = wkt[:wkt.index(")")]                # (the first ring: the outline without its holes)
    p = np.array([(float(x), float(y)) for x, y in WKT_XY.findall(first)], np.float64)
    p = (p - (lon, lat)) * (M_LAT * math.cos(math.radians(lat)), M_LAT)
    q = np.roll(p, -1, 0)
    area = abs(float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum())) / 2.0
    around = float(np.hypot(*(q - p).T).sum())
    return lat, lon, 2.0 * math.sqrt(area / math.pi), 4.0 * math.pi * area / max(around * around, 1e-9), area


def rows_of(path):
    """The radio telescopes of the fetched table, a dict each."""
    out = []
    with open(path, encoding="utf-8") as f:
        next(f)
        for line in f:
            c = line.rstrip("\r\n").split("\t")
            m = OSM_IRI.search(c[0])
            if m is None or len(c) != len(KEYS) + 2 or not WKT_XY.search(c[-1]):
                continue
            t = {k: _literal(v) for k, v in zip(KEYS, c[1:-1])}
            if "radio" not in [v.strip() for v in t["telescope:type"].split(";")]:
                continue
            wkt = _literal(c[-1])
            if wkt.count("((") > 1:         # (a relation of several: an observatory, its telescopes mapped themselves)
                continue
            lat, lon, outer, roundness, area = outline(wkt)
            size = next((d for d in (windturbines.length_m(t[k]) for k in ("telescope:diameter", "diameter"))
                         if d is not None and d < 1000.0), None)         # (diameter=32000: millimetres)
            out.append(dict(type="nwr".index(m.group(1)[0]), id=int(m.group(2)), lat=lat, lon=lon, size=size,
                            height=windturbines.length_m(t["height"]), building=t["building"] not in ("", "no"),
                            construction=t["building"] == "construction", name=t["name"].strip(),
                            mhz="MHz" in t["telescope:spectrum"], outer=outer, round=roundness, area=area))
    return out


def apart_m(a, b):
    dx = ((a["lon"] - b["lon"] + 180.0) % 360.0 - 180.0) * math.cos(math.radians(a["lat"]))
    return M_LAT * math.hypot(dx, a["lat"] - b["lat"])


def share_sizes(rows):
    """An antenna without a diameter takes its array's: the one every sized telescope of its name within ARRAY_M has."""
    named = {}
    for r in rows:
        if r["name"] and r["size"] is not None:
            named.setdefault(r["name"], []).append((r, r["size"]))
    for r in rows:
        if r["size"] is None and r["outer"] is None:
            got = {d for o, d in named.get(r["name"], ()) if apart_m(r, o) <= ARRAY_M}
            if len(got) == 1:
                r["size"] = got.pop()


def entries(rows):
    """[(row, kind, diameter, height)] of what the index keeps."""
    share_sizes(rows)
    dishes, left_out = [], []
    for r in rows:
        d = None if r["construction"] else radiodishes.diameter(r["size"], r["height"], r["outer"], r["round"], r["mhz"])
        if d is not None:
            dishes.append((r, radiodishes.DISH, d, radiodishes.height(d, r["height"])))
        elif r["building"] and r["height"] is None and r["area"] >= radiodishes.LEAVE_OUT_M2:
            left_out.append((r, radiodishes.LEAVE_OUT, 0.0, 0.0))
    # (an outline before a node in it, then the larger, then the older)
    dishes.sort(key=lambda e: (e[0]["type"] == 0, -e[2], e[0]["type"], e[0]["id"]))
    kept, cells = [], {}
    for e in dishes:
        r = e[0]
        ky, kx = math.floor(r["lat"] * 500), math.floor(r["lon"] * 500)
        near = [o for y in (-1, 0, 1) for x in (-1, 0, 1) for o in cells.get((ky + y, kx + x), ())]
        twin = any(apart_m(r, o[0]) < 0.5 * min(e[2], o[2]) for o in near)
        if twin and not r["building"]:
            continue
        if twin:
            left_out.append((r, radiodishes.LEAVE_OUT, 0.0, 0.0))
            continue
        kept.append(e)
        cells.setdefault((ky, kx), []).append(e)
    return kept + left_out


def build(osm, out):
    got = entries(rows_of(os.path.join(osm, FILE)))
    if not any(e[1] == radiodishes.DISH for e in got):
        sys.exit(f"no dishes in {osm}: nothing written")
    got.sort(key=lambda e: (round(e[0]["lat"] * 1e7), round(e[0]["lon"] * 1e7), e[0]["id"]))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp.npz"
    np.savez_compressed(tmp, lat=np.array([round(e[0]["lat"] * 1e7) for e in got], np.int32),
                        lon=np.array([round(e[0]["lon"] * 1e7) for e in got], np.int32),
                        id=np.array([e[0]["id"] for e in got], np.int64),
                        type=np.array([e[0]["type"] for e in got], np.uint8),
                        kind=np.array([e[1] for e in got], np.uint8),
                        building=np.array([e[0]["building"] for e in got], bool),
                        diam_cm=np.array([round(e[2] * 100) for e in got], np.uint16),
                        height_cm=np.array([round(e[3] * 100) for e in got], np.uint16))
    os.replace(tmp, out)
    n = sum(e[1] == radiodishes.DISH for e in got)
    print(f"{n} dishes, {len(got) - n} buildings left out, {os.path.getsize(out)} bytes -> {out}")
    return got


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--osm", required=True, help="folder of the fetched file")
    ap.add_argument("--fetch", action="store_true", help="fetch it first when it is not there (QLever)")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    os.makedirs(args.osm, exist_ok=True)
    if args.fetch:
        fetch(args.osm)
    build(args.osm, args.out)


if __name__ == "__main__":
    main()
