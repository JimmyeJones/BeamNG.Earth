import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import unittest
import numpy as np
import roads
import navgraph
import osmtags
import mapgeom
from test_roadlanes import highway
from test_roads import FRAME, flat, rules


class HighwayShouldersTest(unittest.TestCase):
    def test_dimensions_paint_and_bridges_use_same_travel_lanes(self):
        for direction in (1, -1):
            for link, lanes, lane_w, left, right in ((False, 3, 4., 1.5, 4.5), (True, 1, 4.8, .875, 2.625),
                                                     (True, 2, 4.8, .875, 2.625)):
                f = highway(link=link, direction=direction)
                osmtags.join(f, {1: {'lanes': lanes}})
                sp = roads.road_specs(f)[0]
                self.assertAlmostEqual(sp.width, lane_w*lanes+left+right)
                self.assertAlmostEqual(roads.lane_layout(sp)[0], lane_w*lanes)
                self.assertEqual(roads.lane_layout(sp)[1], lanes)
                self.assertAlmostEqual(roads.edge_margin(sp, direction), left)
                self.assertAlmostEqual(roads.edge_margin(sp, -direction), right)
                pts = np.array([[0.,0.,0.],[200.,0.,0.]])
                for osm in (None, {'lanes':str(lanes)}):
                    paint = roads.extras(sp, pts, -85., country='US', osm=osm)
                    edges = {look['side']: float(p[0,1]) for look,w,p in paint if look.get('kind')=='edge'}
                    self.assertAlmostEqual(edges[1]-edges[-1], lane_w*lanes)
                    centre = sum(edges.values())/2
                    dividers = {round(float(p[0,1]),4) for look,w,p in paint if look.get('kind')=='lane'}
                    self.assertEqual(dividers, {round(centre-lane_w*lanes/2+k*lane_w,4) for k in range(1,lanes)})
                f.rules['flags'] = rules([(0,'is_bridge',0.,1.)])
                f = mapgeom.Features.from_arrays('roads', f.to_arrays(''), '')
                bridge = roads.bridge_specs(f)[0]
                self.assertEqual((bridge.width,bridge.lanes), (sp.width,sp.lanes))
                self.assertEqual(roads.lane_layout(bridge), roads.lane_layout(sp))

    def test_urban_freeways_keep_shoulders_and_ai_follows_paint(self):
        for direction in (1, -1):
            f=highway(direction=direction)
            osmtags.join(f,{1:{'lanes':3}})
            sp=roads.road_specs(f,lambda la,lo: np.ones_like(la,bool))[0]
            self.assertEqual(sp.width,18.)
            self.assertEqual(roads.lane_layout(sp),(12.,3))
            graph=navgraph.build(FRAME,[f],flat,(0.,0.))
            self.assertTrue(graph['nodes'])
            for node in graph['nodes'].values():
                self.assertAlmostEqual(node[1], direction*1.5, places=3)
            self.assertEqual({(e[3],e[4]) for e in graph['edges']},{(3,0)})

    def test_shifted_ai_stays_at_bridge_height(self):
        for direction in (1, -1):
            f = highway(direction=direction, flags=[(0, 'is_bridge')])
            osmtags.join(f, {1: {'lanes': 3}})
            decks = {str(f.ids[0]): [(np.array([[0.,0.],[100.,0.]]), np.array([20.,20.]), 2.)]}
            graph = navgraph.build(FRAME, [f], flat, (0.,0.), decks=decks)
            self.assertTrue(graph['nodes'])
            self.assertEqual({(e[3],e[4]) for e in graph['edges']}, {(3,0)})
            for node in graph['nodes'].values():
                self.assertAlmostEqual(node[1], direction*1.5, places=3)
                self.assertGreaterEqual(node[2], 20.)


class TwinLanesTest(unittest.TestCase):
    """I-581 in Roanoke (37.2769,-79.93646): three lanes 10.35 m wide widening to an 18 m deck, the other side's 12.9 m off."""
    SP = roads.Spec(10.35, "paved", False, "motorway", True)._replace(lanes=3, dir=1)

    def lines(self, sp, ws=None):
        pts = np.c_[np.arange(5) * 10., np.zeros(5), np.zeros(5)]
        out = roads.extras(sp, pts, -80., country='US', ws=ws, defer_dashes=True)
        lane = [look.get('_source', p)[[0, -1], 1] for look, _w, p in out if look.get('kind') == 'lane']
        edge = {look['side']: p[[0, -1], 1] for look, _w, p in out if look.get('kind') == 'edge'}
        return sorted(lane, key=lambda v: v[0]), edge

    def test_a_widening_goes_to_the_shoulders(self):
        ws = np.array([10.35, 11.5, 14., 16.5, 18.])
        for twin in (None, 12.9, -12.9):
            sp = self.SP._replace(twin=twin)
            lane, edge = self.lines(sp, ws)
            deck_lane, deck_edge = self.lines(sp._replace(width=18.))
            own_lane, own_edge = self.lines(sp)
            for got, own, deck in zip(lane + [edge[1], edge[-1]], own_lane + [own_edge[1], own_edge[-1]],
                                      deck_lane + [deck_edge[1], deck_edge[-1]]):
                self.assertAlmostEqual(got[0], own[0], places=6)        # (its own at one end, the deck's at the other)
                self.assertAlmostEqual(got[1], deck[1], places=6)
            self.assertAlmostEqual(edge[1][1] - edge[-1][1], 12., places=6)

    def test_lanes_keep_off_the_middle(self):
        for direction in (1, -1):
            for twin in (12.9, -12.9):
                sp = self.SP._replace(width=18., dir=direction, twin=twin)
                _lane, edge = self.lines(sp)
                side = 1 if twin > 0 else -1
                self.assertLessEqual(side * edge[side][0], 12.9 / 2 - roads.TWIN_LANE_M + 1e-6)
                self.assertAlmostEqual(edge[1][0] - edge[-1][0], 12., places=6)
                self.assertAlmostEqual((edge[1][0] + edge[-1][0]) / 2, roads.driving_offset(sp), places=6)
        far = self.SP._replace(width=18.)
        self.assertEqual(roads.driving_offset(far._replace(twin=30.)), roads.driving_offset(far))

    def test_a_road_and_its_deck_have_one_distance(self):
        def two_ways(gap):
            return highway([[(0, 0), (400, 0)], [(400, gap), (0, gap)]])
        sps = [self.SP._replace(width=18.), self.SP]
        f = two_ways(12.9)
        for sp in sps:
            out = roads._twin_sides(f, [sp, sp])
            self.assertAlmostEqual(abs(out[0].twin), 12.9, delta=.2)
            self.assertAlmostEqual(abs(out[1].twin), 12.9, delta=.2)
            self.assertGreater(out[0].twin, 0)          # (the other side on the left of each)
            self.assertGreater(out[1].twin, 0)
        self.assertIsNone(roads._twin_sides(two_ways(30.), sps)[0].twin)


if __name__=='__main__':
    unittest.main()
