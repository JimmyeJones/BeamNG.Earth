"""Driving routes keep off ferries (Baltimore's Harbor Connector water taxi, 2026-12-20: an autodrive test put the car
in the harbour): OSRM's ferry steps (mode "ferry") are found as spans along the route, routing.plan asks Valhalla once
for a route without them (use_ferry 0; FOSSGIS's OSRM refuses exclude=ferry: "Exclude flag combination is not
supported"), and a route that has no way round keeps its ferries listed for the GPS to stop at."""
import json
import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import routing  # noqa: E402
from test_routing_valhalla import FakeNet, encode  # noqa: E402


def step(mode, name, distance, lon, lat, kind="continue"):
    return {"mode": mode, "name": name, "distance": distance, "duration": distance / 10,
            "maneuver": {"type": kind, "location": [lon, lat]}}


# 1.2 km: 300 m driving, a 700 m ferry, 200 m driving
OSRM_FERRY = {"code": "Ok", "routes": [{"distance": 1200.0, "duration": 300.0, "geometry": {"coordinates": [
    [-76.5745, 39.2790], [-76.5780, 39.2780], [-76.5860, 39.2740], [-76.5900, 39.2730]]}, "legs": [{
        "distance": 1200.0, "steps": [
            step("driving", "Boston Street", 300.0, -76.5745, 39.2790, "depart"),
            step("ferry", "Harbor Connector", 700.0, -76.5780, 39.2780, "notification"),
            step("driving", "Key Highway", 200.0, -76.5860, 39.2740, "turn"),
            step("driving", "", 0.0, -76.5900, 39.2730, "arrive")]}]}]}
OSRM_PLAIN = json.loads(json.dumps(OSRM_FERRY))
for s in OSRM_PLAIN["routes"][0]["legs"][0]["steps"]:
    s["mode"] = "driving"

PTS = [(39.2790, -76.5745), (39.2700, -76.5800), (39.2730, -76.5900)]


def trip(ferry):
    ms = [{"type": 1, "length": 0.3, "time": 30, "begin_shape_index": 0},
          {"type": 28 if ferry else 8, "length": 0.7, "time": 200, "begin_shape_index": 1, "ferry": ferry},
          {"type": 4, "length": 0.0, "time": 0, "begin_shape_index": 2}]
    return {"trip": {"status": 0, "summary": {"length": 1.0, "time": 230}, "legs": [{"shape": encode(PTS),
                                                                                       "maneuvers": ms}]}}


class FerryTest(unittest.TestCase):
    def test_osrm_ferry_spans(self):
        r = routing.parse(OSRM_FERRY)
        self.assertEqual(r["ferries"], [[300.0, 1000.0, "Harbor Connector"]])
        self.assertNotIn("ferries", routing.parse(OSRM_PLAIN))

    def test_valhalla_ferry_spans_and_no_ferry_costing(self):
        self.assertEqual(routing.parse_valhalla(trip(True))["ferries"], [[300.0, 1000.0, ""]])
        self.assertNotIn("ferries", routing.parse_valhalla(trip(False)))
        for avoid in (False, True):
            q = json.loads(urllib.parse.unquote(routing.valhalla_url(1, 2, 3, 4, avoid_highways=avoid)
                                                .split("json=", 1)[1]))
            self.assertEqual(q["costing_options"]["auto"]["use_ferry"], 0)
            self.assertEqual(q["costing_options"]["auto"].get("use_highways", 1), 0 if avoid else 1)

    def test_plan_goes_round_a_ferry(self):
        net = FakeNet([OSRM_FERRY, trip(False)])
        r = routing.plan(39.279, -76.5745, 39.273, -76.59, net)
        self.assertEqual(len(net.urls), 2)
        self.assertIn("valhalla", net.urls[1])
        self.assertNotIn("ferries", r)
        self.assertIs(r["ferryAvoided"], True)
        self.assertNotIn("avoided", r, "not the avoid-highways answer")

    def test_plan_keeps_an_unavoidable_ferry_listed(self):
        for answer in (trip(True), {"trip": {"status": 442}}):
            net = FakeNet([OSRM_FERRY, answer, answer])
            r = routing.plan(39.279, -76.5745, 39.273, -76.59, net)
            self.assertEqual(r["ferries"], [[300.0, 1000.0, "Harbor Connector"]])
            self.assertNotIn("ferryAvoided", r)

    def test_plan_without_ferry_asks_once(self):
        net = FakeNet([OSRM_PLAIN])
        r = routing.plan(39.279, -76.5745, 39.273, -76.59, net)
        self.assertEqual(len(net.urls), 1)
        self.assertNotIn("ferries", r)


if __name__ == "__main__":
    unittest.main()
