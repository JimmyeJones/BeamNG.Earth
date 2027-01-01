"""The centre line of a two-way road on into a divided road's two sides (splitpaint, bug 55)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import splitpaint  # noqa: E402

MARGIN = 0.5


def spec(width, oneway=False, cls="primary", link=False):
    return SimpleNamespace(width=width, oneway=oneway, cls=cls, link=link)


def leg(sign):
    """A side of the divided road from the joint at 0, 0 on: 5 m off the middle after 40 m."""
    x = np.linspace(0.0, 100.0, 51)
    y = sign * 5.0 * np.clip(x / 40.0, 0.0, 1.0)
    return np.c_[x, y, np.full(51, 2.0)]


def shifted(pts, d):
    return pts + [0.0, d, 0.0]


def site(**kw):
    two = np.array([[-100.0, 0.0, 1.0], [0.0, 0.0, 2.0]])
    return [("two", spec(13.2, **kw), two, 0.0), ("out", spec(7.0, True), leg(-1), 0.0),
            ("in", spec(7.0, True), leg(1)[::-1], 0.0)]


# (each side's inner line is on its left: the way the traffic goes, kept right)
EDGES = {("out", 1): ("o", 0.12, shifted(leg(-1), 3.3)), ("in", 1): ("i", 0.12, shifted(leg(1), -3.3)[::-1]),
         ("out", -1): ("outer", 0.12, shifted(leg(-1), -3.3)), ("in", -1): ("outer", 0.12, shifted(leg(1), 3.3)[::-1])}


class SplitPaintTest(unittest.TestCase):
    def test_the_split_is_found_past_a_driveway_only(self):
        rows = site()
        want = [{"two": ("two", -1), "sides": (("out", 0), ("in", -1))}]
        self.assertEqual(splitpaint.splits(rows), want)
        side = np.array([[0.0, 0.0, 2.0], [0.0, -50.0, 2.0]])
        self.assertEqual(splitpaint.splits(rows + [("drive", spec(4.0, cls="service"), side, 0.0)]), want)
        self.assertEqual(splitpaint.splits(rows + [("street", spec(8.0, cls="residential"), side, 0.0)]), [], "a junction")
        self.assertEqual(splitpaint.splits(rows[:2]), [], "one side alone")
        self.assertEqual(splitpaint.splits(site(oneway=True)), [], "a one-way road's fork")
        both = [rows[0], rows[1], ("in", rows[2][1], rows[2][2][::-1], 0.0)]
        self.assertEqual(splitpaint.splits(both), [], "both sides lead away")
        across = [rows[0], rows[1], ("in", rows[2][1], np.array([[0.0, 90.0, 2.0], [0.0, 0.0, 2.0]]), 0.0)]
        self.assertEqual(splitpaint.splits(across), [], "a side at a right angle")

    def test_each_half_of_the_double_line_runs_on_to_its_side(self):
        got = {look: run for look, _w, run in splitpaint.lines(site(), EDGES, {"two"}, MARGIN)}
        self.assertEqual(sorted(got), ["i", "o"], "the inner lines")
        x = np.linspace(0.0, 30.0, 61)
        up, low = (np.interp(x, got[k][:, 0], got[k][:, 1]) for k in ("i", "o"))
        self.assertTrue((up - low > -1e-9).all(), "the lines do not cross")
        for k, y in (("i", splitpaint.HALF_GAP_M), ("o", -splitpaint.HALF_GAP_M)):
            run = got[k]
            self.assertAlmostEqual(run[0, 1], y, places=6, msg="on its half of the double line")
            self.assertLess(run[0, 0], -2.0)
            self.assertTrue((np.diff(run[:, 0]) > 0).all())
            edge = EDGES[({"i": "in", "o": "out"}[k], 1)][2]
            edge = edge[np.argsort(edge[:, 0])]
            self.assertAlmostEqual(run[-1, 1], float(np.interp(run[-1, 0], edge[:, 0], edge[:, 1])), places=6,
                                   msg="on its side's inner line")

    def test_the_same_whichever_way_the_roads_are_listed(self):
        rows = site()
        turned = [("two", rows[0][1], rows[0][2][::-1], 0.0), rows[2], rows[1]]
        a = {k: r for k, _, r in splitpaint.lines(rows, EDGES, {"two"}, MARGIN)}
        b = {k: r for k, _, r in splitpaint.lines(turned, EDGES, {"two"}, MARGIN)}
        for k in a:
            np.testing.assert_allclose(a[k], b[k], atol=1e-9)

    def test_no_line_where_there_is_none_to_join(self):
        self.assertEqual(splitpaint.lines(site(), EDGES, set(), MARGIN), [], "no centre line")
        self.assertEqual(splitpaint.lines(site(), {}, {"two"}, MARGIN), [], "no inner lines")


if __name__ == "__main__":
    unittest.main()
