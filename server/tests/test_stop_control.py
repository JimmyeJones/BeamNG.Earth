"""Junction stop lines follow the junction's control (markings.controlled_stops, furniture.stop_controls): a stop line
where a signal or a stop sign stops traffic, none on the road with priority, at an uncontrolled junction or on a
give-way arm; the map's stop / give-way / stop=all nodes in place of the guess where they were read."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import drivefeat  # noqa: E402
import furniture  # noqa: E402
import junctions  # noqa: E402
import markings  # noqa: E402
import roads  # noqa: E402
import secrossings  # noqa: E402


def _spec(cls, urban=True):
    return roads.Spec(8.0, "paved", urban, cls, False, 2.0, 0, 50, None, None, 2, "asphalt")


def _arm(fid, dx, dy, spec):
    t = np.arange(0.0, 101.0, 10.0)
    return (fid, spec, np.c_[t * dx, t * dy, np.zeros(len(t))], 0.0)


def _cross(ew="residential", ns="residential", urban=True):
    """A four-way junction at the origin: e / w of class ew, n / s of class ns, with sidewalks (crosswalks and
    junctions.find's stop lines on every arm)."""
    return [_arm("e", 1, 0, _spec(ew, urban)), _arm("n", 0, 1, _spec(ns, urban)),
            _arm("s", 0, -1, _spec(ns, urban)), _arm("w", -1, 0, _spec(ew, urban))]


def _drawn(rows):
    return junctions.find(rows, lambda s: True, None)[2]


def _stop_arms(cws):
    """The arms (e / n / s / w) the stop lines among cws stand on."""
    out = []
    for c in cws:
        if not c.get("stop"):
            continue
        m = 0.5 * (np.asarray(c["a"])[:2] + np.asarray(c["b"])[:2])
        out.append(("e" if m[0] > 0 else "w") if abs(m[0]) > abs(m[1]) else ("n" if m[1] > 0 else "s"))
    return sorted(out)


class ControlledStopsTest(unittest.TestCase):
    def test_junctions_find_draws_one_on_every_arm(self):
        self.assertEqual(_stop_arms(_drawn(_cross())), ["e", "n", "s", "w"])

    def test_none_on_the_road_with_priority(self):
        rows = _cross("tertiary", "residential")
        got = markings.controlled_stops(_drawn(rows), rows, np.zeros((0, 2)), "US")
        self.assertEqual(_stop_arms(got), ["n", "s"])
        self.assertEqual(sum(1 for c in got if not c.get("stop")), 4)      # (the crosswalks stay)

    def test_every_arm_at_signals(self):
        rows = _cross("tertiary", "residential")
        got = markings.controlled_stops(_drawn(rows), rows, np.array([[0.0, 0.0]]), "US")
        self.assertEqual(_stop_arms(got), ["e", "n", "s", "w"])

    def test_none_at_an_uncontrolled_junction(self):
        rows = _cross()
        with mock.patch.object(furniture, "_h01", return_value=0.9):       # (the all-way coin flip: no signs)
            got = markings.controlled_stops(_drawn(rows), rows, np.zeros((0, 2)), "US")
        self.assertEqual(_stop_arms(got), [])
        with mock.patch.object(furniture, "_h01", return_value=0.1):       # (an all-way stop)
            got = markings.controlled_stops(_drawn(rows), rows, np.zeros((0, 2)), "US")
        self.assertEqual(_stop_arms(got), ["e", "n", "s", "w"])

    def test_none_where_no_sign_stands_out_of_town(self):
        rows = _cross("tertiary", "residential", urban=False)
        self.assertEqual(_stop_arms(markings.controlled_stops(_drawn(rows), rows, np.zeros((0, 2)), "US")), [])

    def test_the_maps_signs_win(self):
        rows = _cross("tertiary", "residential")
        drawn = _drawn(rows)
        stop_n = np.array([[1.0, 12.0, 1.0]])
        got = markings.controlled_stops(drawn, rows, np.zeros((0, 2)), "US", priority=stop_n)
        self.assertEqual(_stop_arms(got), ["n"])
        give_n = np.array([[1.0, 12.0, 0.0]])
        self.assertEqual(_stop_arms(markings.controlled_stops(drawn, rows, np.zeros((0, 2)), "US", give_n)), [])
        all_way = np.array([[0.5, 0.5]])
        got = markings.controlled_stops(drawn, rows, np.zeros((0, 2)), "US", np.zeros((0, 3)), all_way)
        self.assertEqual(_stop_arms(got), ["e", "n", "s", "w"])
        # (signals win over a mapped stop sign)
        got = markings.controlled_stops(drawn, rows, np.array([[0.0, 0.0]]), "US", priority=stop_n)
        self.assertEqual(_stop_arms(got), ["e", "n", "s", "w"])

    def test_a_line_no_arm_owns_stays(self):
        rows = _cross("tertiary", "residential")
        far = {"a": np.array([300.0, 300.0, 0.0]), "b": np.array([303.0, 300.0, 0.0]), "w": 0.45, "stop": True}
        got = markings.controlled_stops([far], rows, np.zeros((0, 2)), "US")
        self.assertEqual(len(got), 1)

    def test_pure(self):
        rows = _cross("tertiary", "residential")
        a = markings.controlled_stops(_drawn(rows), rows, np.zeros((0, 2)), "US")
        b = markings.controlled_stops(_drawn(rows), rows, np.zeros((0, 2)), "US")
        self.assertEqual([(tuple(c["a"]), tuple(c["b"])) for c in a], [(tuple(c["a"]), tuple(c["b"])) for c in b])


class TileTest(unittest.TestCase):
    """Through build_tile (the US): a tertiary road through a residential street."""
    def tile(self, signals):
        import test_roads as tr
        c = roads.TILE / 2
        feats = tr.features([[(c - 300, c), (c, c)], [(c, c), (c + 300, c)], [(c, c), (c, c + 300)],
                             [(c, c), (c, c - 300)]], ["tertiary", "tertiary", "residential", "residential"])
        urban = lambda la, lo: np.ones(np.shape(la), bool)      # noqa: E731
        ch = roads.build_tile(tr.FRAME, 0, 0, [feats], lambda a, b: np.zeros(np.shape(a)), urban, walks=[],
                              country="US", mph=True, signals=signals)
        out = []
        for k in ch:
            if k["m"] == junctions.STOP_LINE["m"] and k.get("w") == junctions.STOP_LINE["w"] and k.get("n"):
                m = np.mean(np.asarray(k["n"], np.float64)[:, :2], 0) - c
                out.append("ew" if abs(m[0]) > abs(m[1]) else "ns")
        return sorted(out)

    def test_the_stop_lines_are_the_side_roads(self):
        self.assertEqual(self.tile(np.zeros((0, 2))), ["ns", "ns"])

    def test_signals_stop_every_arm(self):
        c = roads.TILE / 2
        self.assertEqual(self.tile(np.array([[c, c]])), ["ew", "ew", "ns", "ns"])


class MappedNodesTest(unittest.TestCase):
    def test_stop_all_is_read(self):
        from test_secrossings import Frame, Infra
        got = secrossings.nodes(Frame(), [Infra([("stop", (1.0, 2.0), {"stop": "all"}),
                                                 ("stop", (3.0, 4.0), {"stop": "minor"}),
                                                 ("give_way", (5.0, 6.0), {"stop": "all"})])])
        np.testing.assert_allclose(got["all_way"], [[10.0, 20.0]])
        self.assertEqual(len(got["priority"]), 3)

    def test_node_markings_stop_every_arm_at_an_all_way_stop(self):
        rows = _cross()
        found = {"striped": [], "priority": np.zeros((0, 3)), "stop_lines": np.zeros((0, 2)),
                 "all_way": np.array([[0.0, 0.0]])}
        cw, _t, _jl, _a = drivefeat.mapped_marks(rows, found, [], {}, None, "US", False)
        self.assertEqual(_stop_arms(cw), ["e", "n", "s", "w"])


if __name__ == "__main__":
    unittest.main()
