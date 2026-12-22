"""Communication masts and towers from OpenStreetMap, for a map cell (the BeamMP test of 2026-12-21: no cell or radio
towers anywhere round Smith Mountain Lake, though OSM maps WYTI-AM's and WBLU-AM's masts and dozens of cell sites).

Overture's infrastructure theme keeps man_made=communications_tower (its communication_tower class, which
worldprops._towers draws) but not the far commoner man_made=mast / man_made=tower with tower:type=communication: the
cached Virginia cells have no tower class within 195 m of WYTI's mast. The points here are an ODbL extract of those
tags for the whole world (nodes, and way centres; tools/build_towers.py; provenance: data/towers.NOTICE.md), kept beside
this module as data/towers.npz: lat and lon in 1e-7 degrees (int32), the OSM id (int64, negative for a way), the mapped height in
decimetres (uint16, 0 when not mapped) and the kind (KINDS). © OpenStreetMap contributors.
"""
import logging
import os

import numpy as np

import mapgeom

log = logging.getLogger("earthd.towers")

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "towers.npz")
KINDS = ("mast", "tower", "communications_tower")
CLASS = "communication_tower"         # (worldprops.CELL_CLASSES: drawn as the cell tower)


class Source:
    """Tower points of a map cell, from the bundled extract (sorted by latitude, so a cell is two searches)."""

    def __init__(self, path=PATH):
        self.path = path
        self._lat = None
        self._ready = False

    def cells(self, keys):
        """Features of the towers in these map cells (none when the extract is missing)."""
        self._load()
        if self._lat is None or len(self._lat) == 0:
            return []
        found = []
        for key in keys or ():
            lon0, lat0, lon1, lat1 = key.bounds()
            i0 = int(np.searchsorted(self._lat, lat0, side="left"))
            i1 = int(np.searchsorted(self._lat, lat1, side="left"))
            if i1 <= i0:
                continue
            sl = slice(i0, i1)
            lon = self._lon[sl] * 1e-7
            keep = (lon >= lon0) & (lon < lon1)
            if keep.any():
                found.append(features_of(self._id[sl][keep], self._lat[sl][keep], lon[keep],
                                         self._h[sl][keep] * 0.1, self._kind[sl][keep]))
        return found

    def _load(self):
        if self._ready:
            return
        self._ready = True
        try:
            with np.load(self.path, allow_pickle=False) as z:
                lat = np.asarray(z["lat"], np.int64) * 1e-7
                order = slice(None) if (np.diff(lat) >= 0).all() else np.argsort(lat, kind="stable")
                self._lon = np.asarray(z["lon"], np.int32)[order]       # (as stored: 546,000 rows in every worker)
                self._id = np.asarray(z["id"], np.int64)[order]
                self._h = np.asarray(z["height_dm"], np.uint16)[order]
                self._kind = np.asarray(z["kind"], np.uint8)[order]
                self._lat = lat[order]
        except FileNotFoundError:
            log.info("towers: %s is missing", self.path)
            self._lat = np.zeros(0, np.float64)
        except Exception as ex:
            log.warning("towers: %s unreadable (%s: %s)", self.path, type(ex).__name__, ex)
            self._lat = np.zeros(0, np.float64)


def _label(fid):
    fid = int(fid)
    return f"osm-tower-{'w' if fid < 0 else 'n'}{abs(fid):012d}"


def features_of(ids, lat, lon, height, kind):
    """Features (class CLASS, subtype the OSM man_made, "height" in m or NaN) of tower points."""
    ids = np.asarray(ids, np.int64).ravel()
    if len(ids) == 0:
        return mapgeom.empty("infrastructure")
    labels = [_label(i) for i in ids]
    order = np.argsort(np.array(labels), kind="stable")
    labels = [labels[i] for i in order]
    lat = np.asarray(lat, np.float64).ravel()[order]
    lon = np.asarray(lon, np.float64).ravel()[order]
    h = np.asarray(height, np.float64).ravel()[order]
    kind = np.asarray(kind, np.int64).ravel()[order]
    geoms = [(mapgeom.POINT, [[np.array([[lo, la]], np.float64)]]) for la, lo in zip(lat, lon)]
    feats = mapgeom.build("infrastructure", mapgeom.text_column(labels), geoms)
    feats.attrs = {
        "class": mapgeom.text_column([CLASS] * len(labels)),
        "subtype": mapgeom.text_column([KINDS[k] if 0 <= k < len(KINDS) else "mast" for k in kind]),
        "height": np.where(h > 0, h, np.nan),
    }
    return feats
