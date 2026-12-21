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
    def setUp(self):              # (opt-in: BNE_RAMP_FEET=on; on for these tests)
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
        """The plans after ramp_feet and ramp_feet_rank (the road stage between them changes no rank here)."""
        fids = list(enumerate(plans))
        grading.ramp_feet_rank(fids, grading.ramp_feet(fids, specs))
        return plans

    def test_the_ramp_ranks_under_the_street_it_ends_on(self):
        plans, specs = self.junction()
        self.ranked(plans, specs)
        self.assertEqual(plans[2].rank, grading.grade_rank(PRIMARY) - 1, "the ramp ranked one under the street")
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
            south, north, ramp = got[:3]
            if on:
                self.assertAlmostEqual(float(south.xy[-1][1]), 0.0, places=6, msg="the street's south piece whole")
                self.assertAlmostEqual(float(north.xy[0][1]), 0.0, places=6, msg="the street's north piece whole")
                self.assertGreater(float(ramp.xy[-1][0]), PRIMARY.width / 2 - 0.5, "the ramp ends at the street's edge")
            else:
                self.assertGreater(float(north.xy[0][1]), 3.0, "without the rule: the street trimmed off the ramp's end")

    def test_a_ramp_end_off_the_streets_grade_keeps_its_rank(self):
        plans, specs = self.junction(ramp_dz=2.5)       # (a ramp ending over the street: no junction at grade)
        self.ranked(plans, specs)
        self.assertEqual(plans[2].rank, grading.grade_rank(RAMP))

    def test_a_ramp_merging_alongside_the_street_keeps_its_rank(self):
        plans, specs = self.junction(ramp_line=line(8, -150, 4, 0))     # (~1.5 deg off the street's line)
        self.ranked(plans, specs)
        self.assertEqual(plans[2].rank, grading.grade_rank(RAMP))

    def test_a_ramp_beside_a_road_at_another_level_keeps_its_rank(self):
        deck = line(20, -60, 20, 60)        # (a motorway 6 m over the ramp's foot, 16 m from the street)
        extra = [(plan(deck, np.full(len(deck), 106.0), MOTORWAY, 4), MOTORWAY)]
        plans, specs = self.junction(extra=extra)
        self.ranked(plans, specs)
        self.assertEqual(plans[2].rank, grading.grade_rank(RAMP))

    def test_a_ramp_forking_from_another_ramp_keeps_its_rank(self):
        other = line(150, 12, 20, 2)
        extra = [(plan(other, np.full(len(other), 100.4), RAMP, 5), RAMP)]
        plans, specs = self.junction(extra=extra)
        self.ranked(plans, specs)
        self.assertEqual(plans[2].rank, grading.grade_rank(RAMP))


if __name__ == "__main__":
    unittest.main()
