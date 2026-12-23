#!/usr/bin/env python3
"""routeprobe.py --route NAME --out DIR --cache CACHE [--kmh 200] [--km 20] [-- extra earthd args]: a drive along a
real road at a fixed speed without the game (as tools/lapprobe.py: the real server and its worker processes, the
mod's terrain-follow played with its own rules, tests/modsim.py), for "the world cannot keep up at highway speed" and
the server's memory on such a drive. Measured:

  ground       prepares and commits of the terrain blocks (the mod's follow rule), the latency of each (prepare_terrain
               to terrain_ready), the seconds the car was outside the ground of the block in use or within 150 m of
               its edge with the next one not ready (the mod's "Next ground is still building"), the smallest
               distance to that edge
  roads        each road geotile's content (roads_tile), skin (roads_skin) and trees (veg_tile) the car passed within
               PASS_M: how far ahead of the car it arrived (lead_m; negative: after the car had passed its closest
               point), the share that arrived late (the car already within NEAR_M of it, or past it)
  photo        the ground pictures: blocks committed with none (the level's flat brown ground), with a stand-in or with
               their own photo; the seconds the block in use showed none / a stand-in; how long after the block's
               request, and how long after its commit, its first picture came. The mod's photo gate is played
               (core.photoGateOpen, follow.photoHolds)
  loop         the server log's event loop stalls, and with --lag-ms N every wait of the loop past N ms (its count, the
               longest, the share of the drive): what the game's position updates waited for
  memory       the server's own count (memwatch's summary line, BNGE_MEMWATCH_LOG_S=5: every process's private bytes
               on Windows, PSS on Linux; needs a limit, --max-ram-gb), its peak, and its split by pool at the peak
  stages       the server log's lines with a time ("... in N s") during the drive, wall seconds summed by their first
               words (a rough split: wall time, not CPU)
  hold         with --hold, the mod's edge guard played (edgeguard.lua: the game paused STOP_M inside its ground's edge
               until the next block is in): the seconds held, the holds, the average speed over the drive. Without it
               the car drives on past the edge (off_ground_s) and the follow rule keeps asking for blocks ahead

The route: OSRM's (routing.py) between two points, kept in CACHE/routes/NAME.json, cut at --km. The anchor is
rebased as the mod does at rebase.DEFAULT_DISTANCE (a fresh prepare_anchor where the car is). CACHE is used as it
is: a run changes it; never the real cache. For repeated runs on the same downloads, a new BNGE_SIM_BUMP=<tag> each
run builds everything again (another code key) and keeps the downloads; run online: with --offline and a new tag the
map data is not all on disk (Overture's tiles are read in ranges and not all kept). Writes DIR/result.json (and its
events: prepare / ready / commit / discard / hold) and DIR/server.log.

    python tools/routeprobe.py --route i81 --out D:/runs/a --cache D:/bne-cache/perf --kmh 200 -- --max-ram-gb 12
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECOMMENDED = ["--deshadow", "full", "--near-visual", "detail", "--airports", "on", "--sea", "on", "--trees", "on",
               "--buildings", "on", "--gas-stations", "on"]      # (launcher.RECOMMENDED)
ROUTES = {
    # I-81 northbound in south-west Virginia (Abingdon - Chilhowie - Marion): a rural interstate in hills
    "i81": ((36.78, -81.74), (36.86, -81.45)),
    # I-64 east from Hampton through the Hampton Roads tunnel into Norfolk: suburbs, water, a city
    "i64": ((37.035, -76.40), (36.885, -76.26)),
    # I-64 east into Richmond past Short Pump: suburbs into a city
    "i64ric": ((37.64, -77.62), (37.545, -77.44)),
    # Baltimore: from Locust Point's streets (a tester's teleport there, 2026-12-20) to Fort McHenry: a city street start
    "balt": ((39.2747, -76.5831), (39.2650, -76.5800)),
    # I-81 south-west of Roanoke: a rural interstate at speed (the area of the 2026-12-21 play session)
    "i81roa": ((37.150, -80.370), (37.330, -79.960)),
}
DT = 1.0 / 30.0
POSE_EVERY = 15             # frames (0.5 s: core.lua POSE_INTERVAL)
PASS_M = 60.0               # a tile counts as passed when the car came this close to its square
NEAR_M = 150.0              # ... and arrived late when the car was this close to it (or past it) when it came
EDGE_WARN_M = 150.0
HOLD_STOP_M = 15.0          # edgeguard.lua STOP_M, PAUSE_LEAD_S, RESUME_INSIDE_M (--hold)
HOLD_LEAD_S = 0.5
HOLD_RESUME_M = 60.0
REBASE_M = 15000.0 - 300.0  # rebase.DEFAULT_DISTANCE - PREFETCH_MARGIN
MEM_RX = re.compile(r"memory: the server at (\d+) MB of (\d+) \((\d+) processes, peak (\d+), .*?\): (.*)$")
TS_RX = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) ")


def fetch_route(name, cache):
    sys.path.insert(0, os.path.join(ROOT, "server"))
    import routing
    path = os.path.join(cache, "routes", f"{name}.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)["points"]
    (la0, lo0), (la1, lo1) = ROUTES[name]
    req = urllib.request.Request(routing.url(la0, lo0, la1, lo1),
                                 headers={"User-Agent": "BeamNG.Earth-dev-routeprobe/1 (one-off test routes)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    out = routing.parse(data)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(out, f)
    return out["points"]


class Route:
    """The route in a fixed east/north frame round its start (m), by arc length."""

    def __init__(self, pts, geodesy, km):
        self.f = geodesy.EnuFrame(pts[0][0], pts[0][1])
        xy = []
        for la, lo in pts:
            e, n, _ = self.f.geodetic_to_enu(la, lo, 0.0)
            p = (float(e), float(n))
            if not xy or math.hypot(p[0] - xy[-1][0], p[1] - xy[-1][1]) > 0.5:
                xy.append(p)
        self.xy, self.cum = xy, [0.0]
        for a, b in zip(xy, xy[1:]):
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.length = min(self.cum[-1], km * 1000.0)
        self.i = 0

    def at(self, s):
        """(e, n, lat, lon, unit e, unit n) s m along (s only grows)."""
        while self.i < len(self.cum) - 2 and self.cum[self.i + 1] < s:
            self.i += 1
        a, b = self.xy[self.i], self.xy[self.i + 1]
        seg = max(1e-6, self.cum[self.i + 1] - self.cum[self.i])
        k = (s - self.cum[self.i]) / seg
        e, n = a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        la, lo, _ = self.f.enu_to_geodetic(e, n, 0.0)
        return e, n, float(la), float(lo), (b[0] - a[0]) / seg, (b[1] - a[1]) / seg


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--route", required=True, choices=sorted(ROUTES))
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--kmh", type=float, default=200.0)
    ap.add_argument("--km", type=float, default=20.0)
    ap.add_argument("--settle", type=float, default=30.0, help="s standing at the start (far_done ends it sooner)")
    ap.add_argument("--server-dir", default=os.path.join(ROOT, "server"))
    ap.add_argument("--user", default=None, help="the game's user folder (default OUT/user; the same for a series)")
    ap.add_argument("--hold", action="store_true", help="the mod's edge guard: the car waits at its ground's edge "
                    "until the next block is in (edgeguard.lua's pause), the time held counted")
    ap.add_argument("--max-s", type=float, default=1500.0, help="the drive's clock at most (s)")
    ap.add_argument("--full-priority", action="store_true", help="the settings page's Full priority loading (off)")
    ap.add_argument("--pre", default=None, help="LAT,LON: an anchor there first, stood at for --pre-s, then a teleport "
                    "to the route's start (a session that teleports, its old place's work queued)")
    ap.add_argument("--pre-s", type=float, default=60.0)
    ap.add_argument("--lag-ms", type=float, default=250.0, help="count the event loop's waits longer than this")
    ap.add_argument("extra", nargs="*")
    a = ap.parse_args()
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    for real in ("~/.cache/beamng-earth", "~/AppData/Local/beamng-earth"):
        if os.path.realpath(a.cache).startswith(os.path.realpath(os.path.expanduser(real))):
            raise SystemExit("refusing the real cache: use a scratch one")
    os.makedirs(a.out, exist_ok=True)
    user = a.user or os.path.join(a.out, "user")
    os.makedirs(os.path.join(user, "settings"), exist_ok=True)
    with open(os.path.join(user, "settings", "beamngEarth.json"), "w") as f:
        json.dump({"teleportPriority": a.full_priority}, f)     # (the settings page's default: off)
    pts = fetch_route(a.route, a.cache)
    sys.path.insert(0, a.server_dir)
    sys.path.insert(0, os.path.join(a.server_dir, "tests"))
    from netclient import Client, stop_server
    import modsim
    import geodesy
    import geotiles
    route = Route(pts, geodesy, a.km)
    cmd = [sys.executable, os.path.join(a.server_dir, "earthd.py"), "--port", "0", "--user-dir", user,
           "--cache-dir", a.cache, "--update-check", "off", "--telemetry", "off", "--companion-feed", "off",
           "--lod-px", "2"] + RECOMMENDED + a.extra
    env = dict(os.environ, PYTHONUNBUFFERED="1", BNGE_MEMWATCH_LOG_S="5", BNE_TELEMETRY="off",
               BNGE_LAG_LOG_MS=str(a.lag_ms))
    log_path = os.path.join(a.out, "server.log")
    logf = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=logf, text=True, env=env, encoding="utf-8",
                            errors="replace")
    port = None
    while port is None:
        line = proc.stdout.readline()
        if not line:
            raise SystemExit("the server did not start (see server.log)")
        logf.write(line)
        if "listening on 127.0.0.1:" in line:
            port = int(line.split("127.0.0.1:")[1].split()[0])

    def pump():
        for ln in proc.stdout:
            logf.write(ln)
            logf.flush()
    threading.Thread(target=pump, daemon=True).start()
    c = Client(port)
    t_wall0 = time.time()
    try:
        c.send({"type": "hello", "protocol": int(modsim.CORE["PROTOCOL"]), "format": int(modsim.CORE["FORMAT"]),
                "modVersion": "routeprobe", "streamLease": 1, "vegFlat": True, "geoTiles": 17, "roadGeo": 1,
                "farGeo": 1, "turbineGeo": 1, "globalFar": 1, "trafficVisuals": 1, "swapGen": 1, "held": [],
                "sessions": [], "slotsHeld": []})
        c.until(lambda m: m["type"] == "hello", timeout=60)
        c.send({"type": "graphics", "lodScale": 1.3, "treeScale": 1.3, "buildingScale": 1.3, "photoPx": 2048})
        res = drive(c, a, route, geodesy, geotiles, modsim)
    finally:
        c.close()
        stop_server(proc)
        logf.close()
    res.update(memory(log_path, t_wall0, res.get("_drive_t0")))
    res["loop"] = loop_waits(log_path, res.get("_drive_t0"))
    res["stages"] = stage_times(log_path, res.pop("_drive_t0", None), res.pop("_drive_t1", None))
    print("GROUND PICTURES " + json.dumps(res["photo"]) + "\nLOOP " + json.dumps(res["loop"]))
    res.update({"route": a.route, "kmh": a.kmh, "km": round(route.length / 1000, 2), "extra": a.extra})
    with open(os.path.join(a.out, "result.json"), "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("tiles", "trace", "mem_series")}, indent=1))


def drive(c, a, route, geodesy, geotiles, modsim):
    speed = a.kmh / 3.6
    st = {"frame": None, "aid": None, "ox": 0.0, "oy": 0.0}

    def anchor(lat, lon, purpose):
        c.send({"type": "prepare_anchor", "requestId": 1, "lat": lat, "lon": lon, "purpose": purpose})
        t0 = time.monotonic()
        ready, seen = c.until(lambda m: m["type"] in ("anchor_ready", "anchor_error"), timeout=600)
        if ready["type"] != "anchor_ready":
            raise SystemExit(f"anchor error: {ready}")
        for m in seen:
            handle(m)
        st["aid"], st["frame"] = ready["anchorId"], geodesy.EnuFrame(ready["lat"], ready["lon"])
        e, n, _ = route.f.geodetic_to_enu(ready["lat"], ready["lon"], 0.0)
        st["ox"], st["oy"] = float(e), float(n)       # (the anchor's origin in the route's frame)
        c.send({"type": "commit_anchor", "anchorId": st["aid"]})
        tr = ready["terrain"]
        c.send({"type": "commit_terrain", "anchorId": st["aid"], "cx": tr["cx"], "cy": tr["cy"]})
        g.update(block=(tr["cx"], tr["cy"]), tp=None, base=tr.get("base"), committed=g["clock"])
        return time.monotonic() - t0, float(ready.get("groundZ") or 0.0)

    g = {"block": None, "tp": None, "next": 2, "t_lat": None, "lat": [], "clock": 0.0, "anchor_at": time.monotonic()}
    ph = {"commits": 0, "none": 0, "standin": 0, "photo": 0, "none_s": 0.0, "standin_s": 0.0, "after_request": [],
          "after_commit": [], "never": 0}
    asked = {}                  # (cx, cy) -> the clock its request went (its first picture still to come)

    def kind_of(base):
        return "none" if not base else "standin" if "_base_q" in base or "_base_g" in base else "photo"

    def pictured(cx, cy):
        t = asked.pop((cx, cy), None)
        if t is not None:
            ph["after_request"].append(round(g["clock"] - t, 2))
    tiles = {}                  # (kind, key) -> {"t", "e", "n" of the car then, "q": the square's centre, "half"}
    car = {"e": 0.0, "n": 0.0}

    def handle(m):
        t = m.get("type")
        if t in ("roads_tile", "roads_skin", "veg_tile"):
            key = str(m.get("key"))
            if key.startswith("s"):
                return
            kind = {"roads_tile": "content", "roads_skin": "skin", "veg_tile": "trees"}[t]
            if (kind, key) not in tiles:
                try:
                    z, gx, gy = geotiles.parse(key)
                    _c0, _c1, la0, lo0, la1, lo1 = geotiles.info(gx, gy, z)
                    e0, n0, _ = route.f.geodetic_to_enu(la0, lo0, 0.0)
                    e1, n1, _ = route.f.geodetic_to_enu(la1, lo1, 0.0)
                    box = (min(e0, e1), min(n0, n1), max(e0, e1), max(n0, n1))
                except Exception:
                    box = None
                tiles[(kind, key)] = {"t": g["clock"], "s": car.get("s", 0.0), "box": box,
                                      "since_anchor": round(time.monotonic() - g["anchor_at"], 2)}
            return
        if m.get("anchorId") not in (None, st["aid"]):
            return
        if t == "terrain_ready":
            p = g["tp"]
            if p and m.get("requestId") == p["requestId"]:
                p["ready"], p["msg"] = True, m
                g["t_lat"] = g["clock"] - p["sent"]
                g["lat"].append(round(g["t_lat"], 2))
                if m.get("base"):
                    pictured(p["cx"], p["cy"])
                if g.get("events") is not None:
                    g["events"].append((round(g["clock"], 1), round(car.get("s", 0.0)), "ready", p["cx"], p["cy"]))
        elif t == "terrain_error":
            p = g["tp"]
            if p and m.get("requestId") == p["requestId"]:
                g["tp"] = None
        elif t == "block_base":
            at = (m.get("cx"), m.get("cy"))
            pictured(*at)
            p = g["tp"]
            if at == g["block"]:
                if not g.get("base"):
                    ph["after_commit"].append(round(g["clock"] - g["committed"], 2))
                g["base"] = m["base"]
            if p and p.get("msg") and at == (p["cx"], p["cy"]):
                p["msg"]["base"] = m["base"]
        elif t == "terrain_refresh" and m.get("swap") is None:
            p = g["tp"]
            if (m["cx"], m["cy"]) == g["block"]:
                g["base"] = m.get("base") or g.get("base")
            elif p and p.get("ready") and (m["cx"], m["cy"]) == (p["cx"], p["cy"]):
                p["msg"] = m
        elif t == "swap_end":
            c.send({"type": "swap_done", "gen": m["gen"], "ok": True})

    def gate(*_c):              # (core.photoGateOpen: a block without its photo while the one in use shows one)
        msg = (g["tp"] or {}).get("msg")
        return not g.get("base") or not isinstance(msg, dict) or isinstance(msg.get("base"), str)

    def pose(e, n, la, lo, he, hn, v):
        x, y = e - st["ox"], n - st["oy"]
        c.send({"type": "pose", "anchorId": st["aid"], "x": x, "y": y, "z": gz + 1.0, "vx": he * v, "vy": hn * v,
                "lat": la, "lon": lo, "speed": v, "follow": True, "held": [], "sessions": [],
                "cam": {"x": x - 6 * he, "y": y - 6 * hn, "z": gz + 3.0, "fx": he, "fy": hn, "fz": -0.1,
                        "fovDeg": 65, "h": 1080}})

    out = {"far_done_s": None}
    gz = 0.0
    if a.pre:                   # (--pre: the old place first, its work under way when the teleport comes)
        plat, plon = (float(v) for v in a.pre.split(","))
        _s, gz = anchor(plat, plon, "teleport")
        pe, pn, _ = route.f.geodetic_to_enu(plat, plon, 0.0)
        t_pre, last = time.monotonic() + a.pre_s, 0.0
        while time.monotonic() < t_pre:
            if time.monotonic() - last >= 0.5:
                last = time.monotonic()
                pose(float(pe), float(pn), plat, plon, 1.0, 0.0, 0.0)
            try:
                handle(c.recv(0.05))
            except TimeoutError:
                continue
        tiles.clear()
        out["pre"] = [plat, plon, a.pre_s]
    e, n, la, lo, he, hn = route.at(0.0)
    g["anchor_at"] = time.monotonic()
    anchor_s, gz = anchor(la, lo, "teleport")
    out["anchor_s"] = [round(anchor_s, 2)]
    t_end = time.monotonic() + a.settle
    t_set = time.monotonic()
    last = 0.0
    while time.monotonic() < t_end:
        if time.monotonic() - last >= 0.5:
            last = time.monotonic()
            pose(e, n, la, lo, he, hn, 0.0)
        try:
            m = c.recv(0.05)
        except TimeoutError:
            continue
        handle(m)
        if m.get("type") == "far_done" and out["far_done_s"] is None:
            out["far_done_s"] = round(time.monotonic() - t_set, 1)
            t_end = min(t_end, time.monotonic() + 3.0)
    out["_drive_t0"] = time.time()
    size = 1024
    wall0 = time.monotonic()
    clock, s, frames = 0.0, 0.0, 0
    off_s = warn_s = 0.0
    edge_min = math.inf
    trace = []
    events = g["events"] = []
    prepares = commits = 0
    rebase = None
    lag_max = 0.0
    held, held_s, holds = False, 0.0, 0
    ahead = math.inf
    while s < route.length and clock < a.max_s:
        frames += 1
        clock += DT
        g["clock"] = clock
        while True:
            try:
                handle(c.recv(max(0.0005, wall0 + clock - time.monotonic())))
            except TimeoutError:
                break
            if time.monotonic() >= wall0 + clock:
                break
        lag_max = max(lag_max, time.monotonic() - (wall0 + clock))
        if a.hold and not held and ahead < HOLD_STOP_M + speed * HOLD_LEAD_S:
            held, holds = True, holds + 1           # (edgeguard.lua's pause: the game stops at the edge)
            events.append((round(clock, 1), round(s), "hold"))
        elif held and ahead > HOLD_STOP_M + HOLD_RESUME_M:
            held = False
            events.append((round(clock, 1), round(s), "resume"))
        if held:
            held_s += DT
        else:
            s += speed * DT
        e, n, la, lo, he, hn = route.at(s)
        car.update(e=e, n=n, s=s)
        x, y = e - st["ox"], n - st["oy"]
        if rebase is None and math.hypot(x, y) >= REBASE_M:
            # (the mod: prepare_anchor purpose rebase at the car, committed when ready; the drive goes on meanwhile.
            # Played here as a blocking request: its time is left out of the drive's clock)
            t_r = time.monotonic()
            dt_r, gz = anchor(la, lo, "rebase")
            out["anchor_s"].append(round(dt_r, 2))
            wall0 += time.monotonic() - t_r
            rebase = s
            x, y = e - st["ox"], n - st["oy"]
        vx, vy = he * speed, hn * speed
        b, tp = g["block"], g["tp"]
        fa = modsim.follow_decide(x, y, vx, vy, b[0], b[1], tp, clock, 0.0, gate, g["t_lat"], size, gate)
        k = kind_of(g.get("base"))
        if k != "photo":
            ph[k + "_s"] += DT
        if fa and fa[0] == "prepare":
            g["tp"] = {"requestId": g["next"], "cx": fa[1], "cy": fa[2], "sent": clock}
            g["next"] += 1
            prepares += 1
            asked[(fa[1], fa[2])] = clock
            events.append((round(clock, 1), round(s), "prepare", fa[1], fa[2]))
            c.send({"type": "prepare_terrain", "requestId": g["tp"]["requestId"], "anchorId": st["aid"],
                    "cx": fa[1], "cy": fa[2]})
        elif fa and fa[0] == "commit":
            g["block"], g["tp"] = (tp["cx"], tp["cy"]), None
            g["base"], g["committed"] = tp["msg"].get("base"), clock
            commits += 1
            ph["commits"] += 1
            ph[kind_of(g["base"])] += 1
            events.append((round(clock, 1), round(s), "commit", tp["cx"], tp["cy"]))
            c.send({"type": "commit_terrain", "anchorId": st["aid"], "cx": tp["cx"], "cy": tp["cy"]})
        elif fa and fa[0] == "discard":
            events.append((round(clock, 1), round(s), "discard", tp["cx"], tp["cy"], bool(tp.get("ready"))))
            g["tp"] = None
        gx0, gy0, gx1, gy1 = modsim.ground_box(*g["block"], size)
        edge = min(x - gx0, gx1 - x, y - gy0, gy1 - y)
        if frames % POSE_EVERY == 0:
            pose(e, n, la, lo, he, hn, speed)
            trace.append((round(clock, 2), round(s, 1), round(e, 1), round(n, 1), round(edge)))
        edge_min = min(edge_min, edge)
        ahead = min((gx1 - x) / he if he > 1e-6 else ((x - gx0) / -he if he < -1e-6 else math.inf),
                    (gy1 - y) / hn if hn > 1e-6 else ((y - gy0) / -hn if hn < -1e-6 else math.inf))
        nxt_ready = bool(g["tp"] and g["tp"].get("ready"))
        if edge < 0:
            off_s += DT
        elif edge < EDGE_WARN_M and not nxt_ready:
            warn_s += DT
    out["_drive_t1"] = time.time()
    lat = sorted(g["lat"])
    out["ground"] = {"prepares": prepares, "commits": commits, "off_ground_s": round(off_s, 1),
                     "edge_warn_s": round(warn_s, 1), "edge_min_m": round(edge_min),
                     "latency_s": {"n": len(lat), "median": lat[len(lat) // 2] if lat else None,
                                   "max": lat[-1] if lat else None}}
    out["drive_s"] = round(clock, 1)
    for k in ("after_request", "after_commit"):
        v = sorted(ph[k])
        ph[k] = {"n": len(v), "median": v[len(v) // 2] if v else None, "p90": v[int(len(v) * 0.9)] if v else None,
                 "max": v[-1] if v else None}
    ph["never"] = len(asked)
    ph["none_s"], ph["standin_s"] = round(ph["none_s"], 1), round(ph["standin_s"], 1)
    out["photo"] = ph
    out["hold"] = {"on": a.hold, "held_s": round(held_s, 1), "holds": holds, "km_done": round(s / 1000, 2),
                   "avg_kmh": round(s / clock * 3.6, 1) if clock else None}
    out["lag_max_s"] = round(lag_max, 2)
    out["roads"] = road_keepup(tiles, trace)
    # (the start's own tiles: s after the teleport's prepare_anchor each came, the square under the car and its
    # neighbours within NEAR_M; the tester's report: "road missing under the car" for 18 s after a teleport)
    e0, n0 = route.at(0.0)[:2]
    out["start_tiles"] = {}
    for (kind, key), v in sorted(tiles.items()):
        b = v.get("box")
        if b is None:
            continue
        dx = max(b[0] - e0, 0.0, e0 - b[2])
        dy = max(b[1] - n0, 0.0, n0 - b[3])
        if math.hypot(dx, dy) <= NEAR_M:
            out["start_tiles"].setdefault(kind, []).append((key, v["since_anchor"], round(math.hypot(dx, dy))))
    for kind, got in out["start_tiles"].items():
        under = [t for k, t, d in got if d == 0]
        out[f"start_{kind}_under_s"] = max(under) if under else None
        out[f"start_{kind}_near_max_s"] = max(t for k, t, d in got)
    out["trace"] = trace
    out["events"] = events
    return out


def road_keepup(tiles, trace):
    """Per kind, over the tiles the car passed within PASS_M: lead (m along the route from the car, at the tile's
    arrival, to the point where the car came closest to it; negative: after that point), the share late."""
    out = {}
    for kind in ("content", "skin", "trees"):
        leads, late, never_n = [], 0, 0
        for (k, _key), v in tiles.items():
            if k != kind or not v["box"]:
                continue
            x0, y0, x1, y1 = v["box"]
            best = None
            for _t, s, e, n, *_ in trace:
                d = math.hypot(max(x0 - e, 0, e - x1), max(y0 - n, 0, n - y1))
                if best is None or d < best[0]:
                    best = (d, s)
            if best is None or best[0] > PASS_M:
                continue
            lead = best[1] - v["s"]         # (m along the route from the car at its arrival to its closest point)
            leads.append(lead)
            if lead < NEAR_M:
                late += 1
        leads.sort()                        # (tiles that never came are not counted: see passed)
        n = len(leads)
        out[kind] = {"passed": n, "late": late, "late_share": round(late / n, 3) if n else None,
                     "lead_p10_m": round(leads[n // 10]) if n else None,
                     "lead_median_m": round(leads[n // 2]) if n else None,
                     "behind": sum(1 for x in leads if x < 0)}
    return out


def memory(log_path, t0, t_drive):
    """The server's memory from memwatch's summary lines: the series, the peak and its split."""
    series, peak = [], None
    with open(log_path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            m = MEM_RX.search(ln)
            ts = TS_RX.match(ln)
            if not m or not ts:
                continue
            from datetime import datetime
            t = datetime.strptime(ts.group(1), "%Y-%m-%d %H:%M:%S,%f").timestamp() - t0
            tot, lim = int(m.group(1)), int(m.group(2))
            series.append((round(t, 1), tot, lim))
            if peak is None or tot > peak[0]:
                peak = (tot, lim, m.group(5), round(t, 1))
    with open(log_path, encoding="utf-8", errors="replace") as f:
        txt = f.read()
    return {"mem_series": series, "mem_peak_mb": peak[0] if peak else None,
            "mem_peak_split": peak[2] if peak else None, "mem_peak_t": peak[3] if peak else None,
            "mem_limit_mb": peak[1] if peak else None,
            "sheds": txt.count("caches dropped where over"), "rotations": txt.count("fresh processes"),
            "too_low": "the limit is too low for this place" in txt}


LAG_RX = re.compile(r"event loop: a wait of (\d+) ms in (.*)$")


def loop_waits(log_path, t0):
    """The event loop's waits past --lag-ms (earthd BNGE_LAG_LOG_MS): over the whole run and over the drive."""
    from datetime import datetime
    out, where = {}, {}
    rows = []
    with open(log_path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            m, ts = LAG_RX.search(ln), TS_RX.match(ln)
            if m and ts:
                t = datetime.strptime(ts.group(1), "%Y-%m-%d %H:%M:%S,%f").timestamp()
                rows.append((t, int(m.group(1)), m.group(2)))
    for name, got in (("run", rows), ("drive", [r for r in rows if t0 is not None and r[0] >= t0])):
        ms = sorted(r[1] for r in got)
        out[name] = {"n": len(ms), "max_ms": ms[-1] if ms else 0, "sum_ms": sum(ms),
                     "over_1s": sum(1 for v in ms if v > 1000)}
    for _t, v, w in rows:
        w = " < ".join(w.split(" < ")[:2])
        where[w] = where.get(w, 0) + v
    out["where_ms"] = dict(sorted(where.items(), key=lambda kv: -kv[1])[:12])
    return out


STAGE_RX = re.compile(r" in (\d+(?:\.\d+)?) ?(ms|s)\b")


def stage_times(log_path, t0, t1):
    """The log's lines with " in N s" during the drive, grouped by their first words (a rough split of the work)."""
    from datetime import datetime
    groups = {}
    if t0 is None:
        return {}
    with open(log_path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            ts = TS_RX.match(ln)
            if not ts:
                continue
            t = datetime.strptime(ts.group(1), "%Y-%m-%d %H:%M:%S,%f").timestamp()
            if not (t0 <= t <= (t1 or 1e18)):
                continue
            m = STAGE_RX.search(ln)
            if not m:
                continue
            v = float(m.group(1)) / (1000.0 if m.group(2) == "ms" else 1.0)
            body = ln[24:].split(": ", 1)[-1]
            key = " ".join(w for w in re.sub(r"[\(\[].*", "", body).split()[:3] if not re.search(r"\d", w))
            gsum = groups.setdefault(key, [0, 0.0, 0.0])
            gsum[0] += 1
            gsum[1] += v
            gsum[2] = max(gsum[2], v)
    rows = sorted(groups.items(), key=lambda kv: -kv[1][1])[:25]
    return {k: {"n": v[0], "sum_s": round(v[1], 1), "max_s": round(v[2], 2)} for k, v in rows}


if __name__ == "__main__":
    main()
