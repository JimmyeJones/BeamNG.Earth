# zakim_deck_chain.json

Part of one deck chain by the Zakim Bridge, Boston (42.377584, -71.075256): the connector of I-93 and the ramps
beside and over it, 11 of the chain's 47 parts, recorded from a build on 2026-12-22. The drivability sites have no
lidar, so a change that only goes wrong with measured heights passes them.

Per part: `x`, `y` (metres east / north of the point), `z` (the solved heights), `raw` (the lidar's heights, null
where none), `ground`, `width`, `level`, `depth`. Used by test_decks_measured.py, ZakimTest.

Sources: Overture Maps / OpenStreetMap contributors (ODbL), USGS 3DEP lidar (public domain).
