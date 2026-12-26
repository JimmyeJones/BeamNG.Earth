# Radio telescopes

`radiodishes.npz` holds 1,028 radio telescopes of the whole world that are dishes, from OpenStreetMap: positions, ids,
and the diameter and height each is drawn at (mapped, or by the rules in `tools/build_radiodishes.py`); also 4 radio
telescopes mapped as buildings that are not drawn. **© OpenStreetMap contributors**, ODbL 1.0
(https://opendatacommons.org/licenses/odbl/). The file is a derived database and is itself available under the ODbL.

Kept: `man_made=telescope` with radio in its `telescope:type` and a `telescope:diameter` (or `diameter`) of 3 to 120 m,
or a round outline of 4 to 33.5 m, or a name shared with a sized telescope of the same array.

Built on 2026-12-26 by `tools/build_radiodishes.py --fetch` from one query to QLever's public osm-planet index
(https://qlever.dev/osm-planet, University of Freiburg), which is built from OpenStreetMap's planet.
