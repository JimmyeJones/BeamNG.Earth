"""No raised part of a deck in another deck's lanes at a deck's end (roadmesh.TRIM_END_HOLD_ON): two decks side by side,
drawn wide enough to lie into each other, each cut off the other's lanes, their ends a little apart along the road as a
skewed abutment's are. The first row past the other deck's end was whole, so the slab ran out over the other one's lane
beside its last metres: a wedge 8 cm high, 1.5 m into the left lane of I-581 southbound (37.27922, -79.93752, 2026-12-28)."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roadmesh  # noqa: E402
from test_roads import FRAME  # noqa: E402

LANES = 6.0         # m from the line to the edge lines, either side
HALF = 9.0


def deck(fid, x, y0, y1, z, tdir=1, **k):
    """A deck along +y at x, its line drawn from y0 to y1 (tdir -1: the traffic runs down it)."""
    return dict({"n": [[x, y0, z], [x, (y0 + y1) / 2, z], [x, y1, z]], "w": 2 * HALF, "m": "road_asphalt_2lane", "p": 20,
                 "tl": 11.0, "fixed": True, "deck": True, "fid": fid, "tdir": tdir, "lm": (4.25, 4.25), "dd": 1.8}, **k)


def heights(mesh, pts):
    """The highest face over each point (-inf: none)."""
    P, T = np.asarray(mesh[0], np.float64), np.asarray(mesh[1])
    out = np.full(len(pts), -np.inf)
    for a, b, c in P[T]:
        den = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(den) < 1e-9:
            continue
        u = ((pts[:, 0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (pts[:, 1] - a[1])) / den
        v = ((b[0] - a[0]) * (pts[:, 1] - a[1]) - (pts[:, 0] - a[0]) * (b[1] - a[1])) / den
        on = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
        out = np.where(on, np.maximum(out, a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])), out)
    return out


def lanes(x, y0, y1):
    X, Y = np.meshgrid(np.arange(-LANES + 0.05, LANES, 0.25) + x, np.arange(y0 + 0.05, y1, 0.25))
    return np.c_[X.ravel(), Y.ravel()]


class DeckEndWedgeTest(unittest.TestCase):
    def meshes(self, chunks, context=()):
        yield "colliding", roadmesh.deck(chunks, (0.0, 0.0, 0.0), context=context)
        yield "drawn", roadmesh.build(FRAME, chunks, lambda la, lo: np.zeros(np.shape(la)), (0.0, 0.0, 0.0), context=context)

    def over(self, chunks, x, y0, y1, z, context=()):
        """m the highest surface stands over the road at z in the lanes at x."""
        return {k: round(float((heights(m, lanes(x, y0, y1)) - z).max()), 3) for k, m in self.meshes(chunks, context)}

    def pair(self, gap, off, dz, way):
        """The low deck at x = 0 over y 0..40; the other dz over it at x = gap, its ends off further on (one end past
        the low deck's, the other short of it)."""
        return [deck("low", 0.0, 0.0, 40.0, 10.0), deck("high", gap, off, 40.0 + off, 10.0 + dz, way)]

    def test_no_wedge_in_the_lanes(self):
        for gap, off, dz, way in ((14.0, 0.4, 0.08, -1), (-14.0, 0.4, 0.08, -1), (14.0, -0.4, 0.08, -1),   # (I-581)
                                  (14.0, 1.7, 0.08, -1), (14.0, 5.0, 0.08, -1), (13.0, 0.4, 0.25, -1),
                                  (14.0, 0.4, 0.6, 1), (-14.0, -0.4, 0.6, 1), (14.0, 1.7, 0.6, 1)):
            with self.subTest(gap=gap, off=off, dz=dz, way=way):
                got = self.over(self.pair(gap, off, dz, way), 0.0, max(0.0, off), min(40.0, 40.0 + off), 10.0)
                self.assertLess(max(got.values()), 0.03, got)

    def test_the_case(self):
        with mock.patch.object(roadmesh, "TRIM_END_HOLD_ON", False):
            got = self.over(self.pair(14.0, 0.4, 0.08, -1), 0.0, 0.4, 40.0, 10.0)
        self.assertGreater(min(got.values()), 0.07, "(a wedge without the rule)")

    def test_the_same_from_either_side_of_a_tiles_border(self):
        # (the border on the other deck's end: the row past it and the row before it in two tiles)
        whole = self.pair(14.0, 0.4, 0.08, -1)
        for at in (40.0, 40.2):
            pieces = [deck("high", 14.0, 0.4, at, 10.08, -1), deck("high", 14.0, at, 40.4, 10.08, -1)]
            ends = []
            for piece, e in zip(pieces, (-1, 0)):
                rb = [(r, c) for r, c in roadmesh.ribbon_pairs([piece])]
                ctx = [(r, c) for r, c in roadmesh.ribbon_pairs(whole)]
                left, right = roadmesh.trim_overlaps(rb, ctx)[0][0][:2]
                ends.append(np.r_[left[e], right[e]])
            np.testing.assert_allclose(ends[0], ends[1], atol=1e-6, err_msg=str(at))

    def test_the_slab_is_whole_again_past_the_other_deck(self):
        high = deck("high", 14.0, 0.0, 60.0, 10.08, -1)
        with_low = roadmesh.deck([deck("low", 0.0, 0.0, 40.0, 10.0), high], (0.0, 0.0, 0.0))
        pts = np.c_[np.full(20, 14.0 - HALF + 0.05), np.linspace(44.5, 59.5, 20)]
        self.assertTrue((heights(with_low, pts) > 10.0).all())

    def test_a_deck_going_on_from_anothers_end_keeps_its_width(self):
        # (a fork: two decks from one's end, 0.6 m over each other: no row of theirs lies beside the first)
        trunk = deck("trunk", 0.0, -40.0, 0.0, 10.0)
        left = dict(deck("left", 0.0, 0.0, 40.0, 10.0), n=[[-3.0, 0.0, 10.6], [-9.0, 20.0, 10.6], [-22.0, 40.0, 10.6]])
        for on in (False, True):
            with mock.patch.object(roadmesh, "TRIM_END_HOLD_ON", on):
                got = roadmesh.trim_overlaps(roadmesh.ribbon_pairs([left, trunk]))
            if on:
                for (a, _), (b, _) in zip(was, got):
                    np.testing.assert_array_equal(a[0], b[0])
                    np.testing.assert_array_equal(a[1], b[1])
            was = got


if __name__ == "__main__":
    unittest.main()
