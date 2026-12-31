"""A freeway ramp ending on a street at grade gives way to that street in the ground (grading.ramp_feet,
ramp_feet_rank): Lynn Garden Drive in Kingsport TN climbed 5.5 % through the junction where a motorway ramp ends, and the
ramp (ranked as a motorway) held its flat 14 m wide end over it: the street's pieces were trimmed as mouths onto the
ramp's end, an 18 m plateau in its climb."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import grading  # noqa: E402
import roads  # noqa: E402

PRIMARY = roads.Spec(10.0, "paved", True, "primary", False)
RAMP = roads.Spec(14.0, "paved", True, "motorway", True, link=True)   # (an Overture link: class motorway, its end 14 m wide)
MOTORWAY = roads.Spec(12.0, "paved", True, "motorway", True)
GRADE = 0.055


def line(x0, y0, x1, y1, step=4.0):
    n = int(round(np.hypot(x1 - x0, y1 - y0) / step)) + 1
    return np.c_[np.linspace(x0, x1, n), np.linspace(y0, y1, n)]


def plan(xy, z, spec, rid):
    p = grading.Plan(np.asarray(xy, float), np.asarray(z, float), spec.width / 2 + 2.0, road_half=spec.width / 2)
    p.rid = rid
    p.rank = grading.grade_rank(spec)
    return p


def street_z(xy):
    return 100.0 + GRADE * xy[:, 1]


class RampFeetTest(unittest.TestCase):
    def setUp(self):              # (on by default; on for these tests whatever BNE_RAMP_FEET says)
        patcher = mock.patch.object(grading, "RAMP_FEET_ON", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def junction(self, ramp_line=None, ramp_dz=0.4, extra=()):
        """A primary climbing north at 5.5 % in two pieces split at (0, 0), and a motorway ramp from the east ending
        flat on it at (4, 0), ramp_dz over the street there; extra [(Plan, Spec)] beside them. (plans, specs)."""
        south, north = line(0, -150, 0, 0), line(0, 0, 0, 150)
        ramp = line(150, 0, 4, 0) if ramp_line is None else ramp_line
        plans = [plan(south, street_z(south), PRIMARY, 1), plan(north, street_z(north), PRIMARY, 2),
                 plan(ramp, np.full(len(ramp), 100.0 + ramp_dz), RAMP, 3)]
        specs = [PRIMARY, PRIMARY, RAMP]
        for p, sp in extra:
            plans.append(p)
            specs.append(sp)
        return plans, specs

    def ranked(self, plans, specs):
        """The plans after ramp_feet and ramp_feet_rank (the road stage between them changes no rank here): the ramp's
        foot appended (plans and specs in place)."""
        fids = list(enumerate(plans))
        grading.ramp_feet_rank(fids, specs, grading.ramp_feet(fids, specs))
        plans[:] = [p for _i, p in fids]
        return plans

    def test_the_ramp_ranks_under_the_street_it_ends_on(self):
        plans, specs = self.junction()
        self.ranked(plans, specs)
        body, foot = plans[2], plans[3]
        self.assertEqual(len(plans), 4, "the ramp's foot split off")
        self.assertEqual(foot.rank, grading.grade_rank(PRIMARY) - 1, "its foot ranked one under the street")
        self.assertEqual(body.rank, grading.grade_rank(RAMP), "the rest of the ramp at its own rank")
        self.assertEqual(body.rid, foot.rid)
        np.testing.assert_allclose(body.xy[-1], foot.xy[0], err_msg="the pieces meet where they were cut")
        arc = float(np.sum(np.hypot(*np.diff(np.asarray(foot.xy)[:, :2], axis=0).T)))
        self.assertAlmostEqual(arc, grading.RAMP_FOOT_M, places=6)
        np.testing.assert_allclose(foot.xy[-1], [4.0, 0.0], err_msg="the foot is the ramp's end on the street")
        self.assertEqual([p.rank for p in plans[:2]], [grading.grade_rank(PRIMARY)] * 2, "the street as it was")

    def test_the_street_is_not_trimmed_onto_the_ramps_end(self):
        """merge_plan_set's trim_side_mouths: the ramp's end (at the street's grade there) is cut back to the street's
        edge, not the street's pieces back to the ramp's edge (an 18 m gap in the street's line, its plateau)."""
        for on in (True, False):
            plans, specs = self.junction(ramp_dz=0.0)
            with mock.patch.object(grading, "RAMP_FEET_ON", on):
                self.ranked(plans, specs)
                got = list(plans)
                grading.merge_plan_set(got)
            south, north = got[:2]
            if on:
                body, foot = got[2], got[3]
                self.assertAlmostEqual(float(south.xy[-1][1]), 0.0, places=6, msg="the street's south piece whole")
                self.assertAlmostEqual(float(north.xy[0][1]), 0.0, places=6, msg="the street's north piece whole")
                self.assertGreater(float(foot.xy[-1][0]), PRIMARY.width / 2 - 0.5, "the foot ends at the street's edge")
                np.testing.assert_allclose(body.xy[-1], foot.xy[0], atol=1e-9,
                                           err_msg="the foot not trimmed onto its own body (kernel 704)")
            else:
                self.assertGreater(float(north.xy[0][1]), 3.0, "without the rule: the street trimmed off the ramp's end")

    def test_a_ramp_end_off_the_streets_grade_keeps_its_rank(self):
        plans, specs = self.junction(ramp_dz=2.5)       # (a ramp ending over the street: no junction at grade)
        n = len(plans)
        self.ranked(plans, specs)
        self.assertEqual((len(plans), plans[2].rank), (n, grading.grade_rank(RAMP)), "the ramp whole, at its rank")

    def test_a_ramp_merging_alongside_the_street_keeps_its_rank(self):
        plans, specs = self.junction(ramp_line=line(8, -150, 4, 0))     # (~1.5 deg off the street's line)
        n = len(plans)
        self.ranked(plans, specs)
        self.assertEqual((len(plans), plans[2].rank), (n, grading.grade_rank(RAMP)), "the ramp whole, at its rank")

    def test_a_ramp_beside_a_road_at_another_level_keeps_its_rank(self):
        deck = line(20, -60, 20, 60)        # (a motorway 6 m over the ramp's foot, 16 m from the street)
        extra = [(plan(deck, np.full(len(deck), 106.0), MOTORWAY, 4), MOTORWAY)]
        plans, specs = self.junction(extra=extra)
        n = len(plans)
        self.ranked(plans, specs)
        self.assertEqual((len(plans), plans[2].rank), (n, grading.grade_rank(RAMP)), "the ramp whole, at its rank")

    def test_ramps_facing_each_other_across_the_street_give_way_together(self):
        """Cove Road over I-695 (39.27706, -76.47351): the ramps of a diamond interchange, one going straight on into the
        next across both carriageways, all kept their rank: a level strip 16 m wide over the street's fall, a 0.6 m hump."""
        def make(far=()):
            lines = [line(150, 0, 0, 0)] + [line(a, 0, b, 0, 3.0) for a, b in ((0.0, -14.0), (-14.0, -150.0))]
            plans = [plan(ln, street_z(ln), PRIMARY, i + 1) for i, ln in enumerate(
                [line(0, -150, 0, 0), line(0, 0, 0, 150), line(-14, 150, -14, 0), line(-14, 0, -14, -150)])]
            plans += [plan(ln, np.full(len(ln), 100.0), RAMP, 10 + i) for i, ln in enumerate(lines)]
            return plans + list(far), [PRIMARY] * 4 + [RAMP] * (3 + len(far))
        under = grading.grade_rank(PRIMARY) - 1
        plans, _specs = make()
        got = grading.ramp_feet(list(enumerate(plans)), _specs)
        self.assertEqual({j: set(v[1].values()) for j, v in got.items()}, {4: {under}, 5: {under}, 6: {under}})
        with mock.patch.object(grading, "RAMP_ACROSS_ON", False):
            self.assertEqual(grading.ramp_feet(list(enumerate(plans)), _specs), {}, "as before")
        beside = line(150, 20, 10, 6)       # (a ramp forking off one of them: none of the three gives way)
        plans, specs = make([plan(beside, np.full(len(beside), 100.0), RAMP, 20)])
        self.assertFalse({4, 5, 6} & set(grading.ramp_feet(list(enumerate(plans)), specs)))

    def test_a_ramp_forking_from_another_ramp_keeps_its_rank(self):
        other = line(150, 12, 20, 2)
        extra = [(plan(other, np.full(len(other), 100.4), RAMP, 5), RAMP)]
        plans, specs = self.junction(extra=extra)
        n = len(plans)
        self.ranked(plans, specs)
        self.assertEqual((len(plans), plans[2].rank), (n, grading.grade_rank(RAMP)), "the ramp whole, at its rank")

    # --- ramps merging at a point of the street's line (RAMP_MERGE_ON, #186) ---
    def merging(self, fall=-0.07, dz=0.0, second=True, ends=False, long=400.0):
        """The primary climbing north through (0, 0) in two pieces (ends: it ends there, no north piece), and
        two ramps leaving that point north beside it at ~7 deg, one either side: the first at the street's height there
        plus dz, both `fall` less steep than it. US-11 at Natural Bridge."""
        south = line(0, -150, 0, 0)
        north = line(0, 0, 0, 150)
        if ends:
            north = line(300, 0, 300, 150)
        plans = [plan(south, street_z(south), PRIMARY, 1), plan(north, street_z(north), PRIMARY, 2)]
        specs = [PRIMARY, PRIMARY]
        narrow = roads.Spec(8.0, "paved", True, "motorway", True, link=True)
        a = np.radians(7.0)
        for sgn in (1, -1) if second else (1,):
            r = line(0, 0, sgn * long * np.sin(a), long * np.cos(a))
            z = 100.0 + dz + (GRADE + fall * 0.1) * np.hypot(*r.T)
            plans.append(plan(r, z, narrow, 2 + (3 if sgn > 0 else 4)))
            specs.append(narrow)
        return plans, specs

    def test_two_ramps_merging_at_one_point_give_way_to_the_street(self):
        for on in (True, False):
            plans, specs = self.merging()
            with mock.patch.object(grading, "RAMP_MERGE_ON", on):
                self.ranked(plans, specs)
            got = list(plans)
            grading.merge_plan_set(got)
            s = np.c_[np.zeros(61), np.linspace(-30.0, 30.0, 61)]
            z = np.asarray(grading.grade_points(s[:, 0], s[:, 1], np.full(61, 99.0), got))
            g = np.diff(z)
            if on:
                self.assertEqual(len(plans), 6, "each ramp's foot split off")
                self.assertEqual([p.rank for p in plans[4:]], [grading.grade_rank(PRIMARY) - 1] * 2)
                self.assertAlmostEqual(float(got[0].xy[-1][1]), 0.0, places=6, msg="the street's south piece whole")
                self.assertAlmostEqual(float(got[1].xy[0][1]), 0.0, places=6, msg="the street's north piece whole")
                self.assertLess(np.abs(g - GRADE).max(), 0.02, "the street's own grade through the junction")
            else:
                self.assertEqual(len(plans), 4)
                self.assertLess(float(got[0].xy[-1][1]), -3.0, "without the rule: the street trimmed off the ramps' ends")
                self.assertGreater(np.abs(g - GRADE).max(), 0.03)

    def test_the_street_does_not_land_on_the_ramps_ends(self):
        for on in (True, False):
            plans, specs = self.merging(dz=0.3)
            fids = list(enumerate(plans))
            with mock.patch.object(grading, "RAMP_MERGE_ON", on):
                grading.ramp_feet(fids, specs)
            grading.snap_junctions(plans, specs)
            xy = np.asarray(plans[0].xy)
            off = np.abs(np.asarray(plans[0].z) - street_z(xy)).max()
            (self.assertLess if on else self.assertGreater)(off, 0.02 if on else 0.1)

    def test_a_ramp_going_straight_on_where_the_street_bends_away_keeps_its_rank(self):
        """The M1 in Ireland: the street bends off by 20 deg, its slip road runs straight on from it."""
        b = np.radians(20.0)
        south, north = line(0, -150, 0, 0), line(0, 0, -150 * np.sin(b), 150 * np.cos(b))
        ramp = line(0, 0, 14, 400)
        specs = [PRIMARY, PRIMARY, roads.Spec(8.0, "paved", True, "motorway", True, link=True)]
        plans = [plan(ln, street_z(ln), sp, i + 1) for i, (ln, sp) in enumerate(zip((south, north, ramp), specs))]
        self.ranked(plans, specs)
        self.assertEqual((len(plans), plans[2].rank), (3, grading.grade_rank(specs[2])))

    def test_a_merging_ramp_keeps_its_rank_off_the_streets_height_or_when_it_never_clears(self):
        for kw in (dict(dz=0.8), dict(long=60.0), dict(fall=-0.7), dict(ends=True)):
            plans, specs = self.merging(second=False, **kw)
            self.ranked(plans, specs)
            self.assertEqual((len(plans), plans[2].rank), (3, grading.GRADE_RANK_BUILT + grading.road_rank(specs[2])), kw)


if __name__ == "__main__":
    unittest.main()
