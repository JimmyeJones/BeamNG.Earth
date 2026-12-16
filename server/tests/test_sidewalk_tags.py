"""OpenStreetMap's sidewalk tags outside the European street pass (BNE_EU_ROAD_DETAILS off): the plain sidewalk tag
(osmtags' Layercake column) and the per-side sidewalk:left / :right / :both (the lane shards' street tags,
railtags.XSEC_ATTR, joined with BNE_ROADSYS_XSEC=on) decide the generated sidewalks' sides: separate (its own footway
mapped beside the road), no and none give none on that side, yes / left / right / both one; a side the map does not
give keeps the class and land-cover rule."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geodesy
import railtags
import revisit
import roads
import test_roads


def town(lat, lon):
    return np.ones(np.shape(lat), bool)


def street(cls="residential", plain="", xsec=None):
    """One straight road of class cls with OSM's plain sidewalk tag and street tags xsec (None: no XSEC_ATTR)."""
    feats = test_roads.features([[(20, 100), (175, 100)]], [cls])
    feats.attrs["osm_sidewalk"] = np.array([plain], object)
    if xsec is not None:
        col = np.empty(1, object)
        col[0] = xsec
        feats.attrs[railtags.XSEC_ATTR] = col
    return feats


def walk_sides_built(feats, rural=False):
    """The sides (+1 left, -1 right) of the sidewalk runs build_tile makes for feats."""
    walks = []
    roads.build_tile(geodesy.EnuFrame(test_roads.LAT, test_roads.LON), 0, 0, [feats], test_roads.flat,
                     urban_fn=None if rural else town, walks=walks)
    return sorted({w["side"] for w in walks if "side" in w and not w.get("mapped")})


class SidewalkTagsTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"BNE_EU_ROAD_DETAILS": "off"})
        env.start()
        self.addCleanup(env.stop)

    def test_plain_tag_is_honoured(self):
        # (a town street: the class rule's guess is both sides)
        for tag, want in (("", [-1, 1]), ("yes", [-1, 1]), ("separate", []), ("no", []), ("none", []),
                          ("left", [1]), ("right", [-1]), ("both", [-1, 1])):
            with self.subTest(tag=tag):
                self.assertEqual(walk_sides_built(street(plain=tag)), want)

    def test_both_separate_gives_no_generated_sidewalk(self):
        # sidewalk:both=separate: both pavements are footways of their own; none made on the road (was both sides)
        feats = street(xsec={"sidewalk:both": "separate"})
        self.assertEqual(roads.road_specs(feats, urban_fn=town)[0].sides, ())
        self.assertFalse(roads.has_sidewalks(roads.road_specs(feats, urban_fn=town)[0]))
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:both": "separate"})), [])
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:both": "no"})), [])
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:both": "none"})), [])

    def test_one_side_separate_keeps_the_guess_on_the_other(self):
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:right": "separate"})), [1])
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:left": "no"})), [-1])
        # (the per-side key over the plain tag's side)
        self.assertEqual(walk_sides_built(street(plain="both", xsec={"sidewalk:right": "separate"})), [1])
        # (sidewalk:<side> over sidewalk:both)
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:both": "separate", "sidewalk:left": "yes"})), [1])

    def test_mapped_side_on_a_road_the_rule_gives_none(self):
        # a rural road: the class rule makes no sidewalk; the side the map gives has one, the other none
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:left": "no", "sidewalk:right": "yes"}), rural=True),
                         [-1])
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:left": "yes"}), rural=True), [1])
        self.assertEqual(walk_sides_built(street(xsec={"sidewalk:both": "yes"}), rural=True), [-1, 1])

    def test_untagged_keeps_todays_guess(self):
        for xsec in (None, {}, {"parking:both": "lane"}):
            with self.subTest(xsec=xsec):
                self.assertEqual(walk_sides_built(street(xsec=xsec)), [-1, 1])
                self.assertEqual(walk_sides_built(street(xsec=xsec), rural=True), [])
        self.assertIsNone(roads.road_specs(street(xsec={"parking:both": "lane"}), urban_fn=town)[0].sides)
        # (the plain tag alone, with street tags that give no sidewalk: the spec kernel's sides, as without them)
        self.assertEqual(walk_sides_built(street(plain="separate", xsec={"parking:both": "lane"})), [])

    def test_states(self):
        st = roads._side_walk_states
        self.assertIsNone(st({}, "separate"))
        self.assertEqual(st({"sidewalk:both": "separate"}, ""), {1: False, -1: False})
        self.assertEqual(st({"sidewalk:left": "yes"}, ""), {1: True, -1: None})
        self.assertEqual(st({"sidewalk:left": "yes"}, "no"), {1: True, -1: False})
        self.assertEqual(st({"sidewalk:right": " Separate "}, "left"), {1: True, -1: False})
        self.assertEqual(st({"sidewalk:right": "no"}, "yes"), {1: None, -1: False})
        self.assertEqual(st({"sidewalk:right": "lane"}, None), {1: None, -1: None})

    def test_town_trunk(self):
        # a two-way trunk through town (a main street on a state highway): the rule's both sides, less the mapped one
        self.assertEqual(walk_sides_built(street(cls="trunk", xsec={})), [-1, 1])
        self.assertEqual(walk_sides_built(street(cls="trunk", xsec={"sidewalk:right": "separate"})), [1])

    def test_switch_version_moves_the_keys(self):
        # (the specs' sides change with BNE_ROADSYS_XSEC=on: plans, facts, packs and shares made before miss)
        self.assertEqual(revisit.keyed_value("BNE_ROADSYS_XSEC", "on"), "BNE_ROADSYS_XSEC=on@v2")


if __name__ == "__main__":
    unittest.main()
