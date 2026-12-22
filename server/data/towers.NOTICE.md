# Communication masts and towers

`towers.npz` holds 545,868 communication masts and towers of the whole world from OpenStreetMap: positions, ids,
mapped heights (100,936 have one) and the `man_made` kind. **© OpenStreetMap contributors**, ODbL 1.0
(https://opendatacommons.org/licenses/odbl/). The file is a derived database and is itself available under the ODbL.

Kept: `man_made=communications_tower`, and `man_made=mast` or `tower` whose `tower:type` starts with communication,
radio, television, broadcast or telecommunication. Masts without a `tower:type` are left out.

Built on 2026-12-22 by `tools/build_towers.py --fetch` from two queries to QLever's public osm-planet index
(https://qlever.dev/osm-planet, University of Freiburg), which is built from OpenStreetMap's planet. Checked against
30 boxes fetched from the Overpass API the same day: all 19,732 of their towers are in it, at the same places.
