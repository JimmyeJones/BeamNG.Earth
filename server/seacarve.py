"""Sea water: the ground carved under the sea, and land kept above the mod's sea plane (user 2026-10-13:
sea and bays first, roughly real depths, cars sink; docs/research/2026-10-13-water-probe.md).

    sc = SeaCarver(md, cache_dir)                 # md: mapdata.MapData
    z = sc.carve(lat, lon, z_dem)                 # the DEM with the sea floor carved in
    src = SeaDem(dem, sc)                         # a dem.Dem-like sampler (carver None: sink only)
    sc.sea_at(dem, lat, lon, size)                # which points of a water tile are sea (seatiles.py)

The sea is Overture's `ocean` polygons (OSM's coastline: open sea, bays, tidal rivers). Per map-data
cell (mapcells z14) it is rasterised on the z16 Web-Mercator pixel grid (~1.9 m at 39 N) with a margin
from the neighbouring cells, and the floor depth grows from the shoreline at DEPTH_SLOPE to DEPTH_CAP
(no bathymetry yet: GEBCO / NOAA CUDEM later). A point's depth is the bilinear sample of that raster,
so the floor is continuous across the shoreline and across cells; a point's carved height depends
only on its position and the map data (deterministic, the same in every process).

The mod draws the sea as WaterBlock tiles that follow the Earth's curve (seatiles.py). Beyond the
carved levels the far tiles' DEM sea (SEA_LO..SEA_HI) is sunk SINK_M so it never shows through them.
"""
import io
import json
import logging
import math
import os
import threading
from runtimeprofiler import ThreadPoolExecutor
import time
from collections import OrderedDict

import numpy as np
import dmath
import dnp
from polygon import Path

import mapcells
import natural
import pacer
import revisit
import cache as cachemod
import staging

log = logging.getLogger("earthd.seacarve")

VERSION = 25                # (25: reflecting pools, named drain and basin areas are lakes; 24: a lake with no level of its own takes no arms; 23: a raised lake's arms (the untagged lakes and the rivers joined to it in its drawdown) at its level, _arms; 20: no river beds carved along underground rivers, riverlines.underground; 21: rule K,
                            # a v20 raster can hold a neighbour's failed water read as complete (its pool thread's
                            # fault was lost before _waters): every raster built again; 22: a lake at its mapped normal
                            # level, LAKE_ELE, and the water under its covered slips. Only the folder's name reads
                            # VERSION: no other key, digest or plan input changes)
SEA_E = 0.0                 # m: the sea surface (the DEMs' heights are above mean sea level)
DEPTH_SLOPE = 0.15          # floor depth per metre from the shoreline (1 : 6.7)
DEPTH_CAP = 6.0             # m: the floor's depth away from the shore without bathymetry (Chesapeake mean
                            # ~6.4 m)
# Bathymetry: NOAA NCEI's DEM global mosaic (the best depths NOAA has: CUDEM ~3 m along the US coasts,
# coarser elsewhere; public domain). One export per cell, aligned with its raster at BATHY_DOWN x coarser.
BATHY_URL = ("https://gis.ngdc.noaa.gov/arcgis/rest/services/DEM_mosaics/DEM_global_mosaic/ImageServer/exportImage"
             "?bbox={x0},{y0},{x1},{y1}&bboxSR=3857&imageSR=3857&size={n},{n}&format=tiff&pixelType=F32"
             "&interpolation=RSP_BilinearInterpolation&f=image")
BATHY_DOWN = 4              # ~7.5 m pixels
BATHY_MIN, BATHY_MAX = 1.0, 80.0    # m: a sea floor this deep at least / at most
BATHY_RETRY_S = 120.0       # s: a cell built without bathymetry is built again after this (in memory)
# NOAA's answers kept on disk as they came (seacarve/bathy/, outside the version folders: the mosaic does not change
# with our code) and asked by one process at a time (xproc.once): the block, road and main processes each asked for the
# same cells, 43 % of a coastal first visit's NOAA requests twice or more at NOAA's 1/s (expo baseline, 2026-11-12)
BATHY_DIR = "bathy"
BATHY_WAIT_S = 70.0         # s a process waits for another's request of the same cell (NOAA's timeout 60 s + some)
SHORE_SLOPE = 0.3           # m/m: with bathymetry, the floor reaches its depth from the shore this steeply
RAW_MB = 1536               # the uncompressed rasters (memory-mapped; up to ~9.5 MB a cell) kept at most (earthd's start-up
                            # prune: they grew to 13.7 GB on a Steam Deck beside 0.15 GB of the compressed ones they repeat)
PX_ZOOM = 16                # raster pixels: Web-Mercator z16 (256 px tiles): 1024 px per z14 cell
CELL_PX = 256 << (PX_ZOOM - mapcells.ZOOM)      # raster pixels per cell edge (1024)
PAD_PX = 32                 # margin rasterised from the neighbouring cells (> the cap's distance)
SEA_SUBTYPES = ("ocean",)
SEA_WATER_TAGS = ('"water":"harbour"', '"water":"bay"', '"water":"lagoon"', '"water":"sound"', '"water":"strait"',
                  '"water":"fjord"', '"water":"cove"', '"tidal":"yes"')   # OSM water areas at sea level: the sea
                  # (Sydney Harbour, natural=water + water=harbour, not coastline: a lake 2-6 m up on the DEM, the
                  # Harbour Bridge's deck 35 m over "ground"; 2026-10-18)
TAG_SEA_MAX_M = 15.0        # m: a water area tagged as the sea's (SEA_WATER_TAGS) is the sea only this near sea level
SEA_LO, SEA_HI = -0.5, 0.3  # m: DEM heights in this band are the sea where no polygons are at hand (far
                            # tiles, the large water tiles): the DEMs' sea surfaces are flat at ~0
SINK_M = 6.0                # m: such ground sunk below the surface (no flicker through the water tiles), as
                            # deep as the carved floor away from the shore (DEPTH_CAP) and past the water's
                            # colour ramp (sea.lua depthGradientMax 5-6 m): at 1.5 m the water's colour followed
                            # the WaterBlock tiles' flat surfaces (up to 1.3 m off the curve at their corners),
                            # nested pale and dark squares over the open sea (Italy 40.190, 16.689; 2026-10-15)
POLY_TILE_MAX = 2048.0      # water tiles up to this size are placed from the polygons, larger ones by
                            # the DEM band (map data is fetched near the player only)
CARVE_MAX_LEVEL = 2         # far tiles up to this level are carved (their map data is near the player:
                            # L2 reaches ~3 km, past the lakes' water tiles, seatiles.LAKE_RADIUS_M);
                            # coarser ones have the DEM's sea sunk (sink)
LAKE_SUBTYPES = ("lake", "reservoir", "pond", "water")
RIVER_SUBTYPES = ("river", "stream")  # polygons whose level follows the DEM, pixel by pixel (canals with
                                      # locks break into many tiny tiles: later, as River objects)
RIVER_SKIP_CLASSES = ("drain", "ditch")
RIVER_DEPTH_CAP = 3.0       # m
RIVER_DEM_STEP = 4          # river levels: the DEM every 4th pixel (~7.5 m), the lowest of 3 x 3 such
                            # samples (the flattened surface, not a bank),
WIDE_RIVER_M = 120.0        # a flattened river this wide or more is tiles (area water), narrower Rivers
OUTLINE_PAD_PX = 2          # the river mask spread this far past the river's water
LINE_CELLS = 1              # stream / river lines from the 3 x 3 cells around: a line is in every cell it crosses
                            # (owned by one); the 5 x 5 around fetched 16 more cells of water per raster on a
                            # first visit (~50 for one road tile in a Pennsylvania town, 2026-10-27)
LINE_STEP_PX = 4            # a level every 4 px (~7.5 m) along them
LINE_PROBE_MAX_M = 15.0     # the level: the lowest DEM within half the width, at most this far
LINE_DEPTH_M = (0.6, 3.0)   # the bed's depth in the middle: width / 6, clamped
LINE_BANK_M = 4.0           # the bank beyond the half width ...
LINE_BANK_SLOPE = 1.0       # ... kept below level + its distance (1:1)
RIVER_SMOOTH = 3            # flattened river levels: the mean of the river's samples within 3 (~22 m)
RIVER_FLAT_M = 0.25         # a river whose samples stand more than this above its surface (p90) is not
                            # flattened by the DEM: left out (rough creeks; River objects later)
WATER_BANK_M = 1.0          # m: a lake / river pixel whose DEM is higher than its level by more is dry
                            # (outlines that include banks, islands, a floodplain)
LAKE_SKIP_CLASSES = ("fountain", "swimming_pool", "wastewater", "basin", "drain", "fish_pass")
# The Burj Khalifa stood by dry sand (the playtest of 2026-12-23, 25.1955, 55.2728): its lake, 600 m across, is mapped
# natural=water + water=drain with a name (Overture: canal / drain), its gardens' pools water=reflecting_pool
# (human_made); the Lincoln Memorial's pool, a basin. One of these areas with a name is a lake, one without stays a
# ditch or a storm basin.
LAKE_NAMED_CLASSES = ("drain", "basin")
BASIN_DRY = ("detention", "infiltration")     # (basin=...: dry but after rain)
LAKE_POOL_CLASSES = ("reflecting_pool",)
# Built to hold still water, so level whatever the DEM says (30 m data smears the towers beside them into it: -4 to
# +4 m over the Burj Khalifa's lake): neither LAKE_FLAT_M's test for a river (up to STILL_ROUGH_M) nor the dry banks'
# (_lake_dry) is theirs, and a pool is one from STILL_MIN_PX.
STILL_ROUGH_M = 12.0
STILL_MIN_PX = 20
LAKE_DEPTH_CAP = 4.0        # m: lakes and ponds (no bathymetry); the slope is DEPTH_SLOPE
LAKE_MIN_PX = 100           # a lake smaller than this in the 3 x 3 cells' raster (~350 m^2) is left out
LAKE_FLAT_M = 1.5           # a "lake" whose DEM inside spans more (p10..p90) is not flat (a river): out
LAKE_DEM_ZOOM = 15          # its level: the median DEM inside, at this zoom (US DEMs flatten lakes)
JOIN_SEA_PX = 8             # a lake at sea level (SEA_LO..SEA_HI) this close to the sea's pixels joins it
LAKE_NOT_SEA_M = 0.02       # ... else its level is kept this far off SEA_E (sea_at tells the sea by its level)
SHORE_RING_PX = (2, 6)      # ... at most the ground this far outside its shore (~4-11 m; its SHORE_PCT percentile)
SHORE_PCT = 25              #     less SHORE_DROP_M: a DEM that does not see a canal (a town's, 10-20 m wide) puts its
SHORE_DROP_M = 0.3          #     water at street level, and its tiles flooded the streets (Petten, Maarssen: GitHub
                            #     #8 / #53); a dam's low side is a small part of a reservoir's ring
# A lake's normal level (LAKE_ELE; BNE_LAKE_ELE=off: the DEM's alone). A reservoir drawn down when its lidar was flown
# has its DEM's water, and so its level here, below the shore the map draws: Smith Mountain Lake's DEM reads 240.8 m,
# its OSM ele 242 (full pond 795 ft, 242.3 m); the drowned shore showed as a sandy bank 25-30 m wide, the marina's covered
# slips on dry ground (the BeamMP test of 2026-12-21). The evidence: the lake's own ele tag (OSM, metres or with ft),
# taken only from ELE_UP_MIN_M to ELE_UP_MAX_M over the DEM's median inside (a tag below the DEM, in feet, far over it,
# or a deep drawdown: the DEM's level as before); never for a lake at the sea's level (lagoons, tidal ponds, polders'
# lakes) nor one a river runs through (rivers, pools behind dams and locks keep their DEM levels). Every cell of a lake
# takes the same tag over the same flattened DEM: one level. The water then reaches the shore that level drowns: the
# ground joined to the lake (4-connected) no higher than the level and no lower than GROW_BELOW_M under its DEM level (not
# down a dam's face or a spillway), within GROW_MAX_M of its DEM water, never other water, a road off a bridge (with
# ROAD_KEEP_M either side) or a building's footprint.
LAKE_ELE_ON = os.environ.get("BNE_LAKE_ELE", "on") != "off"
ELE_UP_MIN_M = 0.5          # m: an ele this little over the DEM's level changes nothing (a natural lake's DEM is its
                            # surface give or take that: Lake Constance's 394.7-395.1 m against its tag; raised 0.3 m,
                            # Konstanz harbour's jetties, on the DEM's surface, stood under it; and cells either side of
                            # a threshold this near the DEM's own spread would differ)
ELE_UP_MAX_M = 3.0          # m: nor one more than this over it (bad tags, deep drawdowns: Lake Mead's ~40 m)
GROW_MAX_M = 40.0           # m from the DEM's water the drowned shore reaches at most
GROW_BELOW_M = 0.5          # m under the DEM's level the drowned shore reaches no lower
ARM_BAND_M = ELE_UP_MAX_M + GROW_BELOW_M + 1.0     # m under a lake's ele its arms' grid looks (+ ARM_DROP_M)
# A raised lake's arms (_arm_field): the untagged lake outlines and the river polygons joined to it at the surface the
# lidar saw it at are its water at its normal level (Smith Mountain Lake's Roanoke and Blackwater arms, an untagged
# outline and a river, at 240.9 m beside the lake's 242.0: a 1.1 m step, 2026-12-22); upstream of them the river's own
# level, already over the lake's, carries on rising. Which water is an arm is decided over the whole body of it, never in
# one cell's raster (an arm's junction with the lake can lie cells away from the arm's far end: raised in one cell, not
# in the next): on a grid of ARM_PX z16 pixels a node, the river and untagged lake nodes whose DEM is from up -
# ARM_BAND_M to up (up: the lake's ele), followed whole across the cells they reach (ARM_CELLS at most: past it, none of
# it is an arm), each body judged on its own: where it meets the lake (its outline, or the ground it drowns at up within
# GROW_MAX_M: a pond behind a strip of shore lower than up, 241.5 m by Smith Mountain Lake's 242.0) the DEM's median is
# its surface the day the lidar flew, and its arm is its nodes from that less GROW_BELOW_M to up, taken when that surface
# is under up by no more than ELE_UP_MAX_M. A river below a dam reads far under it (Leesville's 184 m under Smith
# Mountain Lake's dam) and stays a pool of its own; a body falling on past its foot within ARM_DROP_PX by less than
# ARM_DROP_M is the lake draining through it (no dam: a raise would leave the step at the arm's end) and is left as it
# is. Each cell looks for the tagged lakes within ARM_FIND_CELLS of it.
ARM_DROP_M = 1.0            # m: water this far under an arm's foot beside it within ARM_DROP_PX is below a dam (a pool
ARM_DROP_PX = 24            # under it); less is the river falling freely from the lake (that body no arm)
LINE_RAMP = 0.05            # a raised lake's level falling along a line from its edge (_raise_lines: 1 m in 20 m)
ARM_PX = 4                  # z16 pixels per node of the arms' grid (~7.6 m at 37 deg)
ARM_CELLS = 96              # cells one body of arm water may reach (past it: no arm, in every cell alike)
ARM_KEPT = 512              # cells' arm grids kept
ARM_FIND_CELLS = 2          # cells round a cell its tagged lakes are looked for in (an arm's lake: the arm's far end
                            # no further than this from the lake's outline)
ROAD_KEEP_M = 4.0           # m either side of a road's line (off its bridges and tunnels) the water never reaches
# A covered slip (a roof, building=roof, over a mapped pier touching the lake): the water under it too, to ROOF_DEM_M over
# the level (a lidar sees no ground under a roof: its DEM there spans the water to the bank behind, 240.8-243.8 m at
# Bridgewater's slips).
ROOF_DEM_M = 2.0
LEVEL_Q = 0.1               # m: lake levels quantised (the same in every cell for a flattened lake)
LEVEL_SAMPLES = 4000
LEVEL_PAD_PX = 2            # the level raster spread this far onto the shore (lookups beside the water)
MEM_CELLS = 24              # rasters kept per process
PREFETCH_THREADS = 2        # a teleport's cells built whole at once (prefetch_full: NOAA's max_conc; a Deck's 4 cores)
LAND_CELLS = 24             # rasters without the sea's bathymetry kept per process (land_raster)
FULL_THREADS = 8                # (FETCH_THREADS) cells built with their bathymetry in the background at once (land_raster): as many as
                                # water() built side by side before (2 queued them: a far field waited, its non-waiting
                                # lookups by the sea are unknown till then); NOAA's own max_conc still limits the requests
EARTH_R = 6371000.0


# A cell's raster also as one uncompressed file, memory-mapped (depth, level and outline side by side per pixel): a
# lookup reads only the pages it touches, and the server's processes share them in the system's file cache. Read
# from the compressed npz instead, every lookup of a cell out of a process's MEM_CELLS decoded ~10 MB again (the
# far tiles near the player and the ground ahead take turns over more cells than that: ~30 s of a Baltimore
# teleport on a Steam Deck, 2026-10-20).
# Stored by RAW_BLOCK_PX blocks, only those with water (an index of the cell's blocks, slot 0 a land block they all
# share): a whole 1026 px raster was 9.4 MB a cell, 3 % of its pixels water in a landlocked first visit (Czech D1,
# 2026-11-05: 119 cells, 1.1 GB of SSD writes in 15 km; 10.7 % of the 32 px blocks hold any water).
RAW_DTYPE = np.dtype([("depth", "<f4"), ("level", "<f4"), ("outline", "?")])
RAW_BLOCK_PX = 32
RAW_MAGIC = 0x53424b31          # "1KBS": the file's first int32 (then block px, blocks a side, slots, raster px)
RAW_HEAD = 5                    # int32s before the index


def _raw_path(p):
    return p[:-4] + ".rawb.npy" if p else None


class _Blocks:
    """One plane of a block-stored raster (_open_raw) read as the 2-D array it was: a[j, i] for integer (arrays of)
    indices, .shape, np.asarray(a) for all of it (cell_shores); .raw, the slots' RAW_DTYPE records as bytes, one
    object for a raster's three planes (SeaCarver.water's lookup: earthfast.sea_cell_lookup)."""
    __slots__ = ("idx", "data", "shape", "dtype", "raw")

    def __init__(self, idx, data, shape, raw):
        self.idx, self.data, self.shape, self.dtype, self.raw = idx, data, shape, data.dtype, raw

    def __getitem__(self, key):
        j, i = key
        j, i = np.asarray(j), np.asarray(i)
        b = RAW_BLOCK_PX
        return self.data[self.idx[j // b, i // b], j % b, i % b]

    def __array__(self, dtype=None, copy=None):
        m, b = self.idx.shape[0], RAW_BLOCK_PX
        a = self.data[self.idx].transpose(0, 2, 1, 3).reshape(m * b, m * b)[:self.shape[0], :self.shape[1]]
        return a if dtype is None else a.astype(dtype)


_NAN_BITS = int(np.array(np.nan, np.float32).view(np.uint32))


def _pack(r):
    """(index, slots, raster px) of a raster (depth, level, outline) stored by RAW_BLOCK_PX blocks: the blocks holding
    anything but land (depth +0.0, level NaN, outline False: slot 0) each in a slot of their own. Bit for bit: a block
    with a -0.0 depth or another NaN is kept in a slot of its own, so the blocks read back exactly what r held."""
    n = r[0].shape[0]
    b = RAW_BLOCK_PX
    m = -(-n // b)
    full = np.zeros((m * b, m * b), RAW_DTYPE)
    full["level"] = np.nan
    full["depth"][:n, :n], full["level"][:n, :n], full["outline"][:n, :n] = r[0], r[1], r[2]
    blocks = full.reshape(m, b, m, b).transpose(0, 2, 1, 3)        # (m, m, b, b)
    used = ((blocks["depth"].view(np.uint32) != 0) | (blocks["level"].view(np.uint32) != _NAN_BITS)
            | blocks["outline"]).any(axis=(2, 3))
    idx = np.zeros((m, m), "<i4")
    idx[used] = np.arange(1, int(used.sum()) + 1)
    land = np.zeros((1, b, b), RAW_DTYPE)                          # (slot 0: land)
    land["level"] = np.nan
    return idx, np.ascontiguousarray(np.concatenate([land, blocks[used]])), n


def _planes(idx, data, n):
    """The (depth, level, outline) _Blocks of a raster's slots data ((slots, RAW_BLOCK_PX, RAW_BLOCK_PX) RAW_DTYPE)."""
    raw = data.reshape(-1).view(np.uint8)
    return tuple(_Blocks(idx, data[f], (n, n), raw) for f in ("depth", "level", "outline"))


def _in_blocks(r):
    """A raster kept in a process's memory (SeaCarver._mem) as its blocks (_Blocks, as the memory-mapped copy reads):
    a decoded cell was ~9.4 MB of full planes in every process that read it, ~3-10 % of its blocks holding any water
    (a road process round the A7 kept ~108 MB of them after 25 tiles, 2026-11-16). r as it is when it is not a
    square raster of plain arrays."""
    if (r is None or not all(isinstance(a, np.ndarray) and a.shape == r[0].shape for a in r) or r[0].ndim != 2
            or r[0].shape[0] != r[0].shape[1]):
        return r
    idx, data, n = _pack(r)
    return _planes(idx, data, n)


def _write_raw(raw, r):
    if not raw:
        return
    idx, data, n = _pack(r)
    b = RAW_BLOCK_PX
    m = idx.shape[0]
    head = np.array([RAW_MAGIC, b, m, len(data), n], "<i4")
    buf = np.concatenate([head.view(np.uint8), idx.view(np.uint8).ravel(),
                          data.view(np.uint8).ravel()])
    tmp = f"{raw}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        with open(tmp, "wb") as fh:
            np.save(fh, buf)
        staging.replace_cached(tmp, raw)
    except OSError as e:                # (the npz serves)
        log.debug("sea: %s: %s", raw, e)
        try:
            os.remove(tmp)
        except OSError:
            pass


def _npz_raster(f):
    """The raster of a cell file (None: no water); ValueError (damaged: built again) for planes under 2 x 2 px or unlike
    one another (water()'s lookup reads 2 x 2 pixels: _lookup)."""
    if not f["any"]:
        return None
    r = (f["depth"].astype(np.float32) / 100.0, f["level"].astype(np.float32), f["outline"].astype(bool))
    if r[0].ndim != 2 or min(r[0].shape) < 2 or any(a.shape != r[0].shape for a in r):
        raise ValueError(f"not a raster: {[a.shape for a in r]}")
    return r


def _open_raw(raw):
    buf = np.asarray(np.load(raw, mmap_mode="r", allow_pickle=False))   # (a plain view: np.memmap's per-slice hooks)
    if buf.dtype != np.uint8 or buf.ndim != 1 or len(buf) < 4 * RAW_HEAD:
        raise ValueError(f"not a raster: {buf.dtype} {buf.shape}")
    magic, b, m, k, n = (int(v) for v in buf[:4 * RAW_HEAD].view("<i4"))
    off = 4 * (RAW_HEAD + m * m)
    if magic != RAW_MAGIC or b != RAW_BLOCK_PX or len(buf) != off + k * b * b * RAW_DTYPE.itemsize or not 2 <= n <= m * b:
        raise ValueError(f"not a raster: {magic:#x} {b} {m} {k} {n}")
    idx = np.array(buf[4 * RAW_HEAD:off].view("<i4").reshape(m, m))     # (small: read in, not mapped)
    if idx.min() < 0 or idx.max() >= k:
        raise ValueError("raster index out of range")
    data = buf[off:].view(RAW_DTYPE).reshape(k, b, b)
    return _planes(idx, data, n)


class _Parts:
    """Several Features' polygons as one set of mapgeom arrays (natural_bathy_target's input) and their depths."""

    def __init__(self, lonlat, coord_off, ring_off, part_off, kind, depth):
        self.lonlat, self.coord_off, self.ring_off, self.part_off = lonlat, coord_off, ring_off, part_off
        self.kind, self.depth = kind, depth


def _concat_feats(feats):
    """The features of feats (mapgeom Features with a "depth" attribute) joined into one _Parts, in order."""
    ll, co, ro, po, kind, depth = [], [np.zeros(1, np.int64)], [np.zeros(1, np.int64)], [np.zeros(1, np.int64)], [], []
    nc = nr = npart = 0
    for f in feats:
        ll.append(np.asarray(f.lonlat, np.float64)[:, :2])
        co.append(np.asarray(f.coord_off[1:], np.int64) + nc)
        ro.append(np.asarray(f.ring_off[1:], np.int64) + nr)
        po.append(np.asarray(f.part_off[1:], np.int64) + npart)
        nc += len(f.lonlat)
        nr += len(f.coord_off) - 1
        npart += len(f.ring_off) - 1
        kind.append(np.asarray(f.kind, np.uint8))
        depth.append(np.asarray(f.attrs["depth"], np.float64))
    return _Parts(np.ascontiguousarray(np.concatenate(ll)), np.concatenate(co), np.concatenate(ro),
                  np.concatenate(po), np.concatenate(kind), np.concatenate(depth))


def dem_provenance():
    """dem.provenance_id (a function: dem is imported only where lakes are carved)."""
    import dem
    return dem.provenance_id()


def _merc(lat, lon, z=PX_ZOOM):
    """Fractional Web-Mercator pixel coordinates (256 px tiles) at zoom z."""
    lat = np.clip(np.asarray(lat, np.float64), -mapcells.MAX_LAT, mapcells.MAX_LAT)
    n = 256.0 * (1 << z)
    x = (np.asarray(lon, np.float64) + 180.0) / 360.0 * n
    s = dnp.sin(np.radians(lat))
    y = (0.5 - dnp.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def _px_m(lat):
    return 2 * math.pi * 6378137.0 / (256 << PX_ZOOM) * dmath.cos(math.radians(lat))


def _ele_of(tags):
    """The ele (m) of a water area's OSM tags (a JSON object's text; "242", "242 m", "795 ft", the first of a list), or
    None."""
    if not tags:
        return None
    try:
        t = json.loads(str(tags))
    except ValueError:
        return None
    v = t.get("ele") if isinstance(t, dict) else None
    if v is None:
        return None
    s = str(v).split(";")[0].strip().lower().replace(",", ".")
    mul = 1.0
    for suf, k in (("feet", 0.3048), ("ft", 0.3048), ("'", 0.3048), ("m", 1.0)):
        if s.endswith(suf):
            s, mul = s[:-len(suf)].strip(), k
            break
    try:
        e = float(s) * mul
    except ValueError:
        return None
    return e if math.isfinite(e) else None


def shore_steps(water, kmax):
    """For each True pixel, the number of erosion steps (alternating 4- and 8-neighbour, an octagonal
    approximation of the euclidean distance) until it is reached from a False pixel, capped at kmax;
    0 on False pixels (outside the raster counts as water: the padded margin). Rust (earthfast.shore_steps)."""
    import fast
    fast.require(67, "shore_steps")
    return fast._ef.shore_steps(np.ascontiguousarray(water, bool), int(kmax))


def _touches(m, other, k):
    """Are pixels of `other` within k pixels (shore_steps) of the mask m (its box only)?"""
    jm, im = np.nonzero(m)
    if len(jm) == 0:
        return False
    j0, j1 = max(0, int(jm.min()) - k - 1), min(m.shape[0], int(jm.max()) + k + 2)
    i0, i1 = max(0, int(im.min()) - k - 1), min(m.shape[1], int(im.max()) + k + 2)
    near = shore_steps(~m[j0:j1, i0:i1], k + 1) <= k
    return bool((near & other[j0:j1, i0:i1]).any())


def _box_mean(v, w, r):
    """The w-weighted mean of v over the (2r+1)^2 box around each cell (integral images); NaN where the
    box has no weight."""
    def box(a):
        c = np.pad(np.cumsum(np.cumsum(a, 0), 1), ((1, 0), (1, 0)))
        n, m = a.shape
        j, i = np.arange(n), np.arange(m)
        j0, j1 = np.clip(j - r, 0, n), np.clip(j + r + 1, 0, n)
        i0, i1 = np.clip(i - r, 0, m), np.clip(i + r + 1, 0, m)
        return c[j1][:, i1] - c[j0][:, i1] - c[j1][:, i0] + c[j0][:, i0]
    sw = box(w)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(sw > 0, box(v * w) / sw, np.nan)


def _components(mask):
    """The 8-connected components of a boolean grid: a list of (rows, cols) index arrays."""
    seen = np.zeros(mask.shape, bool)
    n, m = mask.shape
    out = []
    for j0, i0 in zip(*np.nonzero(mask)):
        if seen[j0, i0]:
            continue
        stack, rows, cols = [(j0, i0)], [], []
        seen[j0, i0] = True
        while stack:
            j, i = stack.pop()
            rows.append(j)
            cols.append(i)
            for dj in (-1, 0, 1):
                for di in (-1, 0, 1):
                    a, b = j + dj, i + di
                    if 0 <= a < n and 0 <= b < m and mask[a, b] and not seen[a, b]:
                        seen[a, b] = True
                        stack.append((a, b))
        out.append((np.array(rows), np.array(cols)))
    return out


def _lonlat(mx, my, z=PX_ZOOM):
    """The inverse of _merc."""
    n = 256.0 * (1 << z)
    lon = np.asarray(mx, np.float64) / n * 360.0 - 180.0
    lat = np.degrees(dnp.arctan(dnp.sinh(np.pi * (1 - 2 * np.asarray(my, np.float64) / n))))
    return lat, lon


def _in_reach(f, ox, oy, box, pad):
    """Per feature of layer f: can it lie within pad pixels of box (x0, y0, x1, y1; z16 pixels from corner (ox, oy))? By
    its longitudes and latitudes alone, a pixel or two too many: a lake's shore looks at every road and building of nine
    cells and nearly all are elsewhere (their Web-Mercator lines were made one by one to see that: a third of a sea
    cell's building time at Washington)."""
    n = len(f.kind)
    ll = getattr(f, "lonlat", None)
    if ll is None or not len(ll) or not n:
        return np.ones(n, bool)
    first = np.asarray(f.coord_off)[np.asarray(f.ring_off)[np.asarray(f.part_off)]].astype(np.int64)
    a, b = first[:-1], first[1:]
    out = np.ones(n, bool)                  # (one without points: as its reader takes it)
    has = np.flatnonzero(b > a)
    if not len(has):
        return out
    lat, lon = _lonlat(np.array([ox + box[0] - pad - 2.0, ox + box[2] + pad + 2.0]),
                       np.array([oy + box[1] - pad - 2.0, oy + box[3] + pad + 2.0]))
    at = a[has]                             # (the features' points lie one after another: each run ends at the next's)
    lo, hi = np.minimum.reduceat(ll, at, axis=0), np.maximum.reduceat(ll, at, axis=0)
    out[has] = ~((hi[:, 0] < lon[0]) | (lo[:, 0] > lon[1]) | (hi[:, 1] < lat[1]) | (lo[:, 1] > lat[0]))
    return out


def _cells_of(cx, cy):
    """The distinct (cx, cy) of the points, sorted by cx then cy (np.unique's order). A terrain block's ~260k
    points lie in a few cells: their range is walked (np.unique(axis=0) sorted every point: ~0.8 s a 9-tile
    profile, 2026-10-15)."""
    if cx.size == 0:
        return []
    x0, x1, y0, y1 = int(cx.min()), int(cx.max()), int(cy.min()), int(cy.max())
    if (x1 - x0 + 1) * (y1 - y0 + 1) > 64:      # spread-out points: one sort of a combined key
        k = np.unique((cx.ravel() - x0) * (y1 - y0 + 1) + (cy.ravel() - y0))
        return [(int(v // (y1 - y0 + 1)) + x0, int(v % (y1 - y0 + 1)) + y0) for v in k]
    out = []
    for kx in range(x0, x1 + 1):
        mx = cx == kx
        if not mx.any():
            continue
        cyk = cy[mx]
        for ky in range(y0, y1 + 1):
            if (cyk == ky).any():
                out.append((kx, ky))
    return out


FETCH_THREADS = 8       # water cells fetched at once (water(), _build)


def _lookup(r, pts, kx, ky, out, near):
    """SeaCarver.water's lookup in cell (kx, ky) of raster r for the points pts (flat mx, my, cx, cy) there: the floor
    depth bilinear, the level of the nearest pixel, written into out (flat d, lv); earthfast.sea_cell_lookup. near (r
    without the sea's bathymetry): False, nothing written, when any point's 2 x 2 pixels hold the sea's level, the only
    pixels the bathymetry changes (a lake at sea level keeps LAKE_NOT_SEA_M off it; the shore's spread level counts
    too, which only waits more)."""
    import fast
    fast.require(495, "sea_cell_lookup")
    depth, level = r[0], r[1]
    if isinstance(depth, _Blocks) and isinstance(level, _Blocks) and depth.raw is level.raw:
        idx, raw, bh, bw = depth.idx, depth.raw, RAW_BLOCK_PX, RAW_BLOCK_PX
    else:                               # (plain float32 planes: one block)
        recs = np.zeros((1,) + np.shape(depth), RAW_DTYPE)
        recs["depth"][0], recs["level"][0] = depth, level
        idx, raw, bh, bw = np.zeros((1, 1), "<i4"), recs.reshape(-1).view(np.uint8), *np.shape(depth)
    h, w = np.shape(depth)
    return fast._ef.sea_cell_lookup(*pts, kx, ky, float(kx * CELL_PX), float(ky * CELL_PX), idx, raw, bh, bw, h, w,
                                    near, SEA_E, LAKE_NOT_SEA_M / 2, *out)


def _short(hit):
    """A raster() entry's raster; one without its bathymetry (the generic floor, built again later) makes what reads it
    short (revisit.fault, the reader's builds alone: it may have been built by a prefetch thread)."""
    if not hit[1]:
        import revisit
        revisit.fault(here=True)
    return hit[0]


class SeaCarver:
    """The water of the map-data cells near the player: the sea (level SEA_E) and lakes (each at its own
    level, measured from the DEM), with their floors carved from the shore."""

    def __init__(self, md, cache_dir=None, dem=None):
        self.md = md
        self.dem = dem                  # dem.Dem for the lakes' levels (None: no lakes)
        self.dir = os.path.join(cache_dir, "seacarve", f"v{VERSION}") if cache_dir else None
        self.bathy_dir = os.path.join(cache_dir, "seacarve", BATHY_DIR) if cache_dir else None
        self._bathy_locks = {}
        self._mem = OrderedDict()       # (x, y) -> ((depth, level) or None, complete, built at)
        self._lock = threading.Lock()
        self._cell_locks = {}
        self._land = OrderedDict()      # (x, y) -> raster without the sea's bathymetry (land_raster)
        self._pre = OrderedDict()       # (x, y) -> such a cell's state before its sea floor (_build, _finish)
        self._band_short = set()        # (x, y) built without a neighbour's depth bands (natural.py): not kept
        self._heights_short = set()     # (x, y) whose _mem / _land entry read short heights: each lookup faults
        self._full_ex = None            # (land_raster's background builds with it)
        self._prefetch_ex = None        # (prefetch_full's)
        self._full_asked = set()
        self._warm, self._warm_thread = [], None    # cells to build in the background (warm)
        self.warm_asked = 0             # warm() calls with cells: a lookup met a cell not at hand (earthd's water plans)
        self._warm_cv = threading.Condition()

    # --- rasters --------------------------------------------------------------------------------
    def _water(self, key):
        z, _, y = key
        if not 0 <= y < (1 << z):       # past the Web-Mercator rows (the poles): no map cells, no water data
            return None
        try:
            return self.md.cell(key, layers=("water",)).layers.get("water")
        except Exception as e:          # offline / fetch refused: no water there for now (not kept, rule K)
            log.warning("sea: no water data for %s (%s)", key, e)
            revisit.fault(here=True)
            return None

    def _waters(self, keys):
        """[_water(k)] of keys side by side (FETCH_THREADS), each read's faults (in its pool thread) replayed in this
        thread, the cell build's (rule K: MapData's fallbacks fault the reader's thread only)."""
        def one(k):
            f0 = revisit.thread_faults()
            w = self._water(k)
            return w, revisit.thread_faults() - f0
        with ThreadPoolExecutor(FETCH_THREADS, thread_name_prefix="sea-water") as ex:
            got = list(ex.map(one, keys))
        for _, n in got:
            for _ in range(n):
                revisit.fault(here=True)
        return [w for w, _ in got]

    def raster(self, x, y):
        """(depth, level) of cell (x, y): (CELL_PX + 2)² float32 each, pixel [j, i] centred on z16 pixel
        (x * CELL_PX - 1 + i + 0.5, y * CELL_PX - 1 + j + 0.5); level NaN away from water (spread
        LEVEL_PAD_PX onto the shore, for the lookups next to it); None when the cell has no water."""
        if not 0 <= y < (1 << mapcells.ZOOM):     # past the Web-Mercator rows (the poles)
            return None
        k = (x, y)
        now = time.monotonic()
        with self._lock:
            hit = self._mem.get(k)
            if hit is not None and (hit[1] or now - hit[2] < BATHY_RETRY_S):
                self._mem.move_to_end(k)
                return _short(hit)
            lock = self._cell_locks.setdefault(k, threading.Lock())
        with lock:
            with self._lock:
                hit = self._mem.get(k)
                if hit is not None and (hit[1] or now - hit[2] < BATHY_RETRY_S):
                    return _short(hit)
            r, complete, short = self._load(x, y)
            if not complete:
                _short((r, False))
            with self._lock:
                self._mem[k] = (r, complete, time.monotonic())
                self._mem.move_to_end(k)
                while len(self._mem) > MEM_CELLS:
                    self._mem.popitem(last=False)
                self._land.pop(k, None)
                self._full_asked.discard(k)
                self._mark_short(k, short)
            return r

    def _mark_short(self, k, short):
        """(under self._lock) Cell k's entry now in _mem / _land read short heights or not. A short one (built in
        whatever thread: a land_raster background build, a prefetch) makes every reader short (_replay), not only its
        builder: tq187 review round 2 #2, a planning thread used a background build's short lake levels and kept its
        output as complete."""
        if short:
            self._heights_short.add(k)
        else:
            self._heights_short.discard(k)

    def _replay(self, k):
        """The fault of cell k's short heights, in the reader's thread (see _mark_short)."""
        if k in self._heights_short:
            import revisit
            revisit.fault(here=True)

    def land_raster(self, x, y):
        """(raster, full) of cell (x, y) without waiting for the sea's bathymetry (NOAA's server: 1-22 s a request, two
        at a time; a coastal first visit's road tiles waited minutes for it, Stavanger / Ryfylke 2026-11-06): the
        raster() answer when at hand (full True), else the cell built without it (full False: its sea floor the
        generic one, every other pixel as raster()'s) while raster() builds it with it in the background. A lookup
        whose pixels hold no sea (water() checks their level) gets the same answer from either."""
        k = (x, y)
        now = time.monotonic()
        with self._lock:
            hit = self._mem.get(k)
            if hit is not None and (hit[1] or now - hit[2] < BATHY_RETRY_S):
                self._mem.move_to_end(k)
                self._replay(k)
                return hit[0], bool(hit[1])     # (without its bathymetry: not full, water() asks raster() by the sea)
            got = self._land.get(k)
            if got is not None:
                self._land.move_to_end(k)
                self._replay(k)
                return got, False
            # (the cell's own lock, raster()'s: the warm loop's or a far tile's raster() and this never build one
            # cell at once, each the whole of it; the second takes the first's)
            lock = self._cell_locks.setdefault(k, threading.Lock())
        p = self._path(x, y)
        if p and (os.path.exists(p) or os.path.exists(_raw_path(p) or "")):
            return self.raster(x, y), True      # (on disk: whole)
        with lock:
            with self._lock:
                hit = self._mem.get(k)
                if hit is not None and (hit[1] or time.monotonic() - hit[2] < BATHY_RETRY_S):
                    self._replay(k)
                    return hit[0], bool(hit[1])
                got = self._land.get(k)
                if got is not None:
                    self._replay(k)
                    return got, False
            r, complete, short = self._load(x, y, with_bathy=False)
            with self._lock:
                self._mark_short(k, short)
                if complete:                    # (no sea in it: whole, and kept as raster() keeps it)
                    self._mem[k] = (r, True, time.monotonic())
                    self._mem.move_to_end(k)
                    while len(self._mem) > MEM_CELLS:
                        self._mem.popitem(last=False)
                    return r, True
                self._land[k] = r
                while len(self._land) > LAND_CELLS:
                    self._land.popitem(last=False)
                ask = k not in self._full_asked
                self._full_asked.add(k)
                if ask and self._full_ex is None:
                    self._full_ex = ThreadPoolExecutor(FULL_THREADS, thread_name_prefix="sea-full")
        if ask:
            self._full_ex.submit(self._full_bg, x, y)
        return r, False

    def prefetch_full(self, keys):
        """Cells (x, y) built whole (with the sea's bathymetry) in the background now, nearest first as given: a
        teleport's (earthd.warm_place), so NOAA's slow requests start at once and the road processes find the rasters on
        disk (a bridge over the sea waits for its floor). PREFETCH_THREADS at a time. Returns how many were queued."""
        with self._lock:
            new = [(int(x), int(y)) for x, y in keys if (int(x), int(y)) not in self._full_asked
                   and (int(x), int(y)) not in self._mem]
            if not new:
                return 0
            self._full_asked.update(new)
            if self._prefetch_ex is None:
                self._prefetch_ex = ThreadPoolExecutor(PREFETCH_THREADS, thread_name_prefix="sea-prefetch")
        for x, y in new:
            self._prefetch_ex.submit(self._full_bg, x, y)
        return len(new)

    def prefetch_points(self, lat, lon):
        """prefetch_full of the cells holding the points (a terrain block's grid, blockworker.sea_ahead): their sea
        floors (NOAA's bathymetry, 1-22 s a request) built while the block's roads are planned, not one cell after
        another as its grading reaches each (the coastal first block's "sea" stage came after its grading: 11-17 s,
        expo baseline 2026-11-12). Returns how many were queued."""
        mx, my = _merc(lat, lon)
        cx = np.floor(np.asarray(mx) / CELL_PX).astype(np.int64)
        cy = np.floor(np.asarray(my) / CELL_PX).astype(np.int64)
        keys = [(int(kx), int(ky)) for kx, ky in _cells_of(cx.ravel(), cy.ravel())]
        return self.prefetch_full([k for k in keys if not self.ready(*k)])

    def _full_bg(self, x, y):
        try:
            self.raster(x, y)
        except Exception as e:
            if type(e).__name__ == "Abandoned":     # (its job's place was left by a teleport: no fault)
                log.debug("sea: cell %s given up, its place was left", (x, y))
            else:
                log.exception("sea: building cell %s", (x, y))
        finally:
            with self._lock:
                self._full_asked.discard((x, y))

    def _path(self, x, y):
        rel = getattr(self.md, "release", "x")
        # (a lake's and river's levels come from the heights: their cells keyed by the heights' provenance, an endpoint
        # session's per start, dem.provenance_id; the sea alone reads no heights. tq187 review #2: the endpoint's and
        # the pinned release's cells shared one folder)
        lakes = f"lakes-{dem_provenance()}" if self.dem is not None else "sea"
        if self.dem is not None and not LAKE_ELE_ON:
            lakes += "-noele"           # (BNE_LAKE_ELE=off: the DEM's levels alone, their own folder)
        lakes += natural.sea_key()      # (BNE_NATURAL_BATHY: the depth bands' cells their own folder)
        return os.path.join(self.dir, str(rel), lakes, str(x), f"{y}.npz") if self.dir else None

    def _load(self, x, y, with_bathy=True):
        p = self._path(x, y)
        raw = _raw_path(p)
        if raw and os.path.exists(raw):
            try:
                got = _open_raw(raw)
                cachemod.touch_once(raw)        # (recent for the start-up prune: cache.prune_dir, RAW_MB)
                return got, True, False
            except (OSError, ValueError) as e:      # (a damaged file: the npz, or a build, again)
                log.debug("sea: %s: %s", raw, e)
        if p and os.path.exists(p):
            # (a damaged file, empty or cut short after a crash: removed and built again, staging.read_npz)
            got = staging.read_npz(p, lambda f: (_npz_raster(f),), "sea cell")
            if got is not None:
                r = got[0]
                if r is not None:       # (outside the read: its raw copy failing to write is no damaged cell file)
                    self._second_use(x, y, raw, r)
                return _in_blocks(r), True, False
        r, short = self._build(x, y, with_bathy)
        complete = (r is None or r[3]) and not short     # (heights read short: used, not kept, tq187 review #2)
        if r is not None:
            r = (np.round(r[0] * 100.0).astype(np.float32) / 100.0, r[1], r[2])   # as the file gives back
        if p and complete:              # an incomplete raster (no bathymetry yet) is built again later
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "wb") as fh:
                if r is None:
                    np.savez_compressed(fh, any=False)
                else:
                    np.savez_compressed(fh, any=True, depth=np.round(r[0] * 100.0).astype(np.int16), level=r[1],
                                        outline=r[2])
            staging.replace_cached(tmp, p)
            if r is not None:
                self._second_use(x, y, raw, r)
        return _in_blocks(r), complete, short

    def _second_use(self, x, y, raw, r):
        """The uncompressed raster (memory-mapped, shared) written only once this process needs the cell a second time
        (out of its MEM_CELLS meanwhile): the copy is for the cells looked up again and again (a Steam Deck's teleport
        decoded them ~30 s, 2026-10-20). Written at every first load it was ~9.4 MB a lake cell, 1.3 GB of SSD writes
        in a 13 km first visit in Iceland, most cells never read again (2026-11-04)."""
        seen = self.__dict__.setdefault("_loaded_once", set())
        if (x, y) in seen:
            _write_raw(raw, r)
        else:
            seen.add((x, y))

    def _build(self, x, y, with_bathy=True):
        """((depth, level, outline, complete) or None, short): short when its heights read anything short (a stand-in
        for a failed elevation tile: its faults in this thread, dem._replay), then used, never kept (tq187 review #2)."""
        if with_bathy:
            with self._lock:
                pre = self._pre.pop((x, y), None)
            if pre is not None:
                return self._finish(*pre, with_bathy=True), False
        f0 = (revisit.thread_faults(), revisit.thread_lidar_faults())
        r, pre = self._build_cell(x, y, with_bathy)
        short = (revisit.thread_faults(), revisit.thread_lidar_faults()) != f0
        if pre is not None and not short:
            with self._lock:
                self._pre[(x, y)] = pre
                while len(self._pre) > LAND_CELLS:
                    self._pre.popitem(last=False)
        return r, short

    def _build_cell(self, x, y, with_bathy):
        """_build's work: (its answer, the bathymetry-less steps kept for the full build or None)."""
        own = self._water((mapcells.ZOOM, x, y))
        if own is None or not (self._sea_rows(own).size
                               or (self.dem is not None and (self._lake_rows(own).size
                                                             or self._river_rows(own).size))):
            return None, None           # no water in the cell itself: nothing to carve here
        n = CELL_PX + 2 * PAD_PX
        ox, oy = x * CELL_PX - PAD_PX, y * CELL_PX - PAD_PX      # z16 pixel of the raster's corner
        sea = np.zeros((n, n), bool)
        river = np.zeros((n, n), bool)
        lake = np.full((n, n), -1, np.int32)
        lake_ids, still = [], set()     # (still: those built to hold still water)
        lake_tags = {}
        tagged_px = np.zeros((n, n), bool)     # (the lakes with an ele tag: an untagged outline over them is theirs)
        lake_cxy = {}                   # (gid -> its bbox centre: _canon_p50's cell)
        around = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx, dy) != (0, 0)]
        got = dict(zip(around, self._waters([(mapcells.ZOOM, x + dx, y + dy) for dx, dy in around])))    # (side by side)
        got[(0, 0)] = own
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                f = got[(dx, dy)]
                if f is None:
                    continue
                for i in self._sea_rows(f):
                    if self.dem is not None and str(f.attrs["subtype"][i]) not in SEA_SUBTYPES:
                        m = np.zeros((n, n), bool)
                        self._rasterise(f, i, m, ox, oy)
                        if not self._near_sea_level(m, ox, oy):
                            continue    # a lake's harbour or bay (the lake rows take it)
                        sea |= m
                        continue
                    self._rasterise(f, i, sea, ox, oy)
                if self.dem is not None:
                    for i in self._river_rows(f):
                        self._rasterise(f, i, river, ox, oy)
                    for i in self._lake_rows(f):
                        gid = str(f.ids[i])
                        if gid not in lake_ids:
                            lake_ids.append(gid)
                            if str(f.attrs["class"][i]) in LAKE_POOL_CLASSES + LAKE_NAMED_CLASSES:
                                still.add(gid)
                            tg = f.attrs.get("tags")
                            lake_tags[gid] = str(tg[i]) if tg is not None else ""
                            cxa, cya = f.attrs.get("cx"), f.attrs.get("cy")
                            if cxa is not None and cya is not None:
                                lake_cxy[gid] = (float(cxa[i]), float(cya[i]))
                        m = np.zeros((n, n), bool)
                        self._rasterise(f, i, m, ox, oy)
                        if LAKE_ELE_ON:     # (an untagged outline drawn over a lake with its level mapped is that lake's:
                            if _ele_of(lake_tags[gid]) is not None:     # one 0.5 m under Smith Mountain Lake inside
                                tagged_px |= m                          # it, whichever came first, 2026-12-22)
                            else:
                                m &= ~tagged_px
                        lake[m] = lake_ids.index(gid)
        lat_c = math.degrees(dmath.atan(dmath.sinh(math.pi * (1 - 2 * (y + 0.5) / (1 << mapcells.ZOOM)))))
        px = _px_m(lat_c)
        level = np.full((n, n), np.nan, np.float32)
        depth = np.zeros((n, n), np.float32)
        lake[sea] = -1                  # the sea wins where they overlap
        river &= ~sea & (lake < 0)
        outline = river.copy()          # every river outline (riverlines.py measures widths across it)
        through = self._river_line_px(x, y, ox, oy, n) if (self.dem is not None and lake_ids) else None
        # the raised lakes' arms (_arm_field: the same from every cell), out of the rivers and untagged lakes: each at its
        # lake's level, after the lakes
        arms, armw = self._arms_of(x, y, ox, oy, n, river, lake, lake_ids, lake_tags) if LAKE_ELE_ON else ([], None)
        if armw is not None:
            river &= ~armw
            outline &= ~armw
            lake[armw] = -1
        raised = []                     # (its water, its level, its band's foot): the raised lakes (_raise_lines)
        for k in range(len(lake_ids)):
            m = lake == k
            info = {}
            lv = up = None
            if through is not None and (m & through).any():
                # a river runs through it (a pool behind a dam, water=river): it flows, as the river (River objects),
                # not a still lake tile; but a flat one with its normal level mapped (LAKE_ELE: a reservoir, Smith
                # Mountain Lake on the Roanoke) is still water at that level, in every cell alike
                if LAKE_ELE_ON:
                    lv = self._lake_level(m, ox, oy, px, wet=sea | river | (lake >= 0), info=info)
                    up = self._ele_level(lake_tags.get(lake_ids[k]), self._p50_for(lake_ids[k], lake_tags, lake_cxy, info)) \
                        if lv is not None else None
                if up is None:
                    river |= m
                    continue
            else:
                lv = self._lake_level(m, ox, oy, px, wet=sea | river | (lake >= 0), info=info,
                                      still=lake_ids[k] in still)
            if lv is None:
                continue
            if SEA_LO <= lv <= SEA_HI and _touches(m, sea, JOIN_SEA_PX):
                sea |= m                # a lagoon, a tidal pond: part of the sea
                continue
            if abs(lv - SEA_E) < 0.01:  # a lake at sea level away from the sea (the Netherlands'): not the sea's
                lv = SEA_E + LAKE_NOT_SEA_M     # tiles (sea_at), which flooded every town round it (GitHub #8)
            if lake_ids[k] not in still:
                m &= ~self._lake_dry(m, lv, ox, oy)
            other = sea | river | ((lake >= 0) & (lake != k))
            if up is None and LAKE_ELE_ON:
                up = self._ele_level(lake_tags.get(lake_ids[k]), self._p50_for(lake_ids[k], lake_tags, lake_cxy, info))
            if armw is not None:
                other = other | armw
            if up is not None and up > lv:
                grown = self._raise_lake(m, up, info["p50"], ox, oy, px, other, x, y)
                if grown is not None:       # (a map read short: its DEM level, the cell built short and not kept)
                    m, lv = grown, up
                    raised.append((m, up, float(round((info["p50"] - GROW_BELOW_M) / LEVEL_Q) * LEVEL_Q)))
            if LAKE_ELE_ON and m.any():
                slips = self._covered_slips(m, lv, ox, oy, other, x, y)
                if slips is not None:
                    m |= slips
            kmax = int(math.ceil(LAKE_DEPTH_CAP / DEPTH_SLOPE / px)) + 2
            st = shore_steps(m | armw if armw is not None else m, kmax).astype(np.float32)    # (no bar under its arms)
            depth[m] = np.minimum(LAKE_DEPTH_CAP, DEPTH_SLOPE * (st[m] - 0.5) * px)
            if natural.BATHY:           # the depth bands' floor where deeper (natural.py)
                band = self._bands(x, y, ox, oy, n)
                deep = m & np.isfinite(band) & (band > LAKE_DEPTH_CAP) if band is not None else None
                if deep is not None and deep.any():
                    kb = int(math.ceil(BATHY_MAX / SHORE_SLOPE / px)) + 2
                    sb = shore_steps(m, kb).astype(np.float32)
                    floor = np.minimum(np.minimum(band[deep], BATHY_MAX), SHORE_SLOPE * (sb[deep] - 0.5) * px)
                    depth[deep] = np.maximum(depth[deep], floor)
            level[m] = lv
        for a, up, foot in arms:        # (each body's arm at its lake's level, its banks drowned as its lake's)
            other = sea | river | (lake >= 0) | np.isfinite(level) | (armw & ~a)
            grown = self._raise_lake(a, up, foot + GROW_BELOW_M, ox, oy, px, other, x, y)
            if grown is not None:
                a = grown
            kmax = int(math.ceil(LAKE_DEPTH_CAP / DEPTH_SLOPE / px)) + 2
            st = shore_steps(a | np.isfinite(level) | armw, kmax).astype(np.float32)   # (from the land, not the lake)
            depth[a] = np.minimum(LAKE_DEPTH_CAP, DEPTH_SLOPE * (st[a] - 0.5) * px)
            level[a] = up
            raised.append((a, up, foot))
        if river.any():
            rl = self._river_levels(river, ox, oy)
            if rl is not None:
                # (a river at sea level with no sea near: an inland one, the Vecht at Maarssen 50 km from the coast)
                tidal = river & (rl >= SEA_LO) & (rl <= SEA_HI) & sea.any()
                sea |= tidal            # a tidal river: the sea
                outline &= ~tidal
                river &= ~tidal & np.isfinite(rl)
                kmax = int(math.ceil(RIVER_DEPTH_CAP / DEPTH_SLOPE / px)) + 2
                st = shore_steps(river, kmax).astype(np.float32)
                depth[river] = np.minimum(RIVER_DEPTH_CAP, DEPTH_SLOPE * (st[river] - 0.5) * px)
                level[river] = rl[river]
                # wide stretches (a half width of WIDE_RIVER_M / 2 or more somewhere: the Susquehanna) are
                # area water like a lake, tiles fitted to its fall; one River ribbon that wide folded over
                # itself at bends and islands (holes, 2026-10-13). Narrow ones stay Rivers (the outline).
                core_k = int(math.ceil(WIDE_RIVER_M / 2 / px))
                wide = shore_steps(river, core_k) >= core_k
                for _ in range(core_k):                 # the core grown back over its own river
                    q = np.pad(wide, 1)
                    wide = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & river
                outline &= ~wide
        if self.dem is not None:        # streams and the rivers the DEM does not flatten: their lines
            held = np.isfinite(level)
            self._carve_lines(x, y, ox, oy, n, px, depth, level, outline)
            if raised:
                self._raise_lines(raised, level, held, px)
        pre = None
        if not with_bathy and sea.any():
            # (kept for the build with the bathymetry, land_raster's in the background: only the sea's floor is left to
            # do, not the whole cell twice; _build keeps it unless its heights read short)
            pre = (sea.copy(), depth.copy(), level.copy(), outline.copy(), ox, oy, n, px)
        return self._finish(sea, depth, level, outline, ox, oy, n, px, with_bathy), pre

    def _finish(self, sea, depth, level, outline, ox, oy, n, px, with_bathy):
        """_build's last steps: the sea's floor (with its bathymetry when with_bathy and it can be had), the outline
        and level pads, the cell cut out. (depth, level, outline, complete) or None."""
        complete = True
        if sea.any():
            bathy = self._bathy(ox, oy, n) if with_bathy else None
            if bathy is None:           # no bathymetry (offline, refused): the generic floor, not cached
                complete = False
                kmax = int(math.ceil(DEPTH_CAP / DEPTH_SLOPE / px)) + 2
                st = shore_steps(sea, kmax).astype(np.float32)
                depth[sea] = np.minimum(DEPTH_CAP, DEPTH_SLOPE * (st[sea] - 0.5) * px)
            else:
                kmax = int(math.ceil(BATHY_MAX / SHORE_SLOPE / px)) + 2
                st = shore_steps(sea, kmax).astype(np.float32)
                # where the mosaic has no sea floor (its land DEM over Sydney Harbour: 2-6 m up) the generic floor,
                # not BATHY_MIN: 1 m of clear water showed the aerial photo's bridge shadow on the bed, 2026-10-18
                generic = np.minimum(DEPTH_CAP, DEPTH_SLOPE * (st - 0.5) * px)
                if natural.BATHY:       # where the mosaic has no sea floor: the depth bands' (natural.py)
                    band = self._bands(ox // CELL_PX + 1, oy // CELL_PX + 1, ox, oy, n)
                    if band is not None:
                        generic = np.where(np.isfinite(band) & (band >= BATHY_MIN),
                                           np.clip(band, BATHY_MIN, BATHY_MAX), generic).astype(generic.dtype)
                target = np.where(np.isfinite(bathy) & (bathy < -BATHY_MIN), np.clip(-bathy, BATHY_MIN, BATHY_MAX),
                                  generic)
                depth[sea] = np.minimum(target[sea], SHORE_SLOPE * (st[sea] - 0.5) * px)
            level[sea] = SEA_E
        for _ in range(OUTLINE_PAD_PX):  # the river mask a little wider than the water: a lookup next to a
            q = np.pad(outline, 1)      # river (the depth is bilinear) is never taken for a lake
            outline = q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
        inner = (slice(PAD_PX, -PAD_PX), slice(PAD_PX, -PAD_PX))
        if not (np.isfinite(level[inner]).any() or outline[inner].any()):
            return None
        for _ in range(LEVEL_PAD_PX):   # spread the levels onto the shore (bilinear lookups beside it)
            p = np.pad(level, 1, constant_values=np.nan)
            nb = np.stack([p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]])
            with np.errstate(all="ignore"):
                fill = np.nanmax(np.where(np.isfinite(nb), nb, -np.inf), axis=0)
            level = np.where(np.isnan(level) & np.isfinite(fill), fill, level).astype(np.float32)
        c = slice(PAD_PX - 1, PAD_PX + CELL_PX + 1)
        if natural.BATHY:               # (a neighbour's depth bands not at hand: built short, not kept)
            xy = (ox // CELL_PX + 1, oy // CELL_PX + 1)
            with self._lock:
                if xy in self._band_short:
                    self._band_short.discard(xy)
                    complete = False
        return depth[c, c].copy(), level[c, c].copy(), outline[c, c].copy(), complete

    def _bands(self, x, y, ox, oy, n):
        """The depth bands' floor target (natural_bathy_target: m, NaN where no band) on cell (x, y)'s n x n raster at
        z16 pixel (ox, oy), from its and its neighbours' bathymetry layers (BNE_NATURAL_BATHY), kept per cell for the
        build; None when there are none. A neighbour not at hand: the cell is built short (incomplete: not kept)."""
        key = (x, y, ox, oy, n)
        memo = self.__dict__.setdefault("_band_memo", OrderedDict())
        with self._lock:
            if key in memo:
                return memo[key]
        feats, short = [], False
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                k = (mapcells.ZOOM, x + dx, y + dy)
                if not 0 <= k[2] < (1 << mapcells.ZOOM):
                    continue
                try:
                    f = self.md.cell(k, layers=("bathymetry",)).layers.get("bathymetry")
                except Exception as e:          # offline / refused: this build without them, not kept
                    log.debug("sea: no depth bands for %s (%s)", k, e)
                    short = True
                    continue
                if f is not None and len(f):
                    feats.append(f)
        out = None
        if feats:                       # (the cells' clipped pieces in one call: the ramp across their edges joined)
            allf = _concat_feats(feats)
            sel = np.flatnonzero(allf.kind == 3).astype(np.int64)
            if len(sel):
                out = np.asarray(natural.require().natural_bathy_target(
                    allf.lonlat, allf.coord_off, allf.ring_off, allf.part_off, sel,
                    np.ascontiguousarray(allf.depth[sel]), int(ox), int(oy), int(n), PX_ZOOM,
                    float(natural.BATHY_RAMP_PX)))
                if not np.isfinite(out).any():
                    out = None
        with self._lock:
            if not short:               # (a short answer is asked again by the next build)
                memo[key] = out
                while len(memo) > LAND_CELLS:
                    memo.popitem(last=False)
            else:
                self._band_short.add((x, y))
        return out

    def _bathy(self, ox, oy, n):
        """NOAA's elevations (m, negative below the sea) on the n x n raster at z16 pixel (ox, oy), or None
        when it can't be had now. Its answer kept on disk (BATHY_DIR), asked by one process at a time."""
        fetcher = getattr(self.md, "fetcher", None)
        res = 2 * math.pi * 6378137.0 / (256 << PX_ZOOM)
        half = math.pi * 6378137.0
        x0, x1 = ox * res - half, (ox + n) * res - half
        y1, y0 = half - oy * res, half - (oy + n) * res
        m = n // BATHY_DOWN
        url = BATHY_URL.format(x0=round(x0, 2), y0=round(y0, 2), x1=round(x1, 2), y1=round(y1, 2), n=m)
        p = os.path.join(self.bathy_dir, f"{ox}_{oy}_{m}.tif") if self.bathy_dir else None
        if p is None:
            return self._bathy_at(p, url, fetcher, m, n, ox, oy)
        with self._lock:                # (one request a cell in this process too: xproc's lock is the process's)
            lock = self._bathy_locks.setdefault(p, threading.Lock())
        with lock:
            return self._bathy_at(p, url, fetcher, m, n, ox, oy)

    def _bathy_at(self, p, url, fetcher, m, n, ox, oy):
        body, mine, fresh = None, False, False
        if p is not None:
            import xproc

            def kept():
                try:
                    with open(p, "rb") as fh:
                        got = fh.read()
                except OSError:
                    return None
                if got:
                    cachemod.touch_once(p)
                return got or None
            body, mine = xproc.once(p + ".lock", kept, BATHY_WAIT_S)
        try:
            if body is None:
                if fetcher is None:
                    return None
                body = fetcher.get(url).body
                fresh = True
            else:
                fresh = False
            from PIL import Image
            im = Image.open(io.BytesIO(body))
            if im.mode != "F" or im.size != (m, m):
                raise ValueError(f"unexpected bathymetry image {im.mode} {im.size}")
            a = np.array(im.resize((n, n), Image.BILINEAR), np.float32)
            if fresh and p is not None:     # (a good answer alone kept: a bad one is asked again later)
                try:
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    tmp = staging.tmp_for(p)
                    with open(tmp, "wb") as fh:
                        fh.write(body)
                    staging.replace_cached(tmp, p)
                except OSError as e:
                    log.debug("sea: bathymetry %s not kept: %s", p, e)
        except Exception as e:          # netfetch.FetchError, a bad image: later
            log.info("sea: no bathymetry for the cell at %d,%d (%s)", ox, oy, e)
            if body is not None and not fresh and p is not None:
                try:
                    os.remove(p)        # (a damaged kept answer: asked again next time)
                except OSError:
                    pass
            return None
        finally:
            if mine:
                import xproc
                xproc.release(p + ".lock")
        a[(a < -11000) | (a > 9000)] = np.nan     # nodata
        return a

    @staticmethod
    def _river_rows(f):
        sub = f.attrs["subtype"]
        cls = f.attrs.get("class", np.full(len(sub), "", object))
        inter = f.attrs.get("is_intermittent", np.zeros(len(sub), bool))
        ok = np.isin(sub, RIVER_SUBTYPES) & ~np.isin(cls, RIVER_SKIP_CLASSES) & (f.kind == 3)
        return np.flatnonzero(ok & ~np.asarray(inter, bool))

    def _carve_lines(self, x, y, ox, oy, n, px, depth, level, outline):
        """Streams and rivers along their lines (riverlines.py draws them): every LINE_STEP_PX, the level is
        the lowest DEM within half the width (the channel), the width the river's outline's where it has
        one (twice the distance to its edge) else riverlines.WIDTH_M; the bed is carved to
        level - D (1 - (d / hw)^2) inside the half width hw (D = width / 6 in LINE_DEPTH_M), the bank
        above kept below level + (d - hw) * LINE_BANK_SLOPE (a negative depth). Pixels the sea, a lake or a
        flattened river already hold are left alone. The pixels drawn join the outline (no lake tiles
        there; riverlines reads their level)."""
        import riverlines
        held = np.isfinite(level)
        kmax = int(math.ceil(riverlines.WIDTH_MAX_M / 2 / px))
        o_dist = shore_steps(outline, min(kmax, 256)).astype(np.float32) * px if outline.any() else None
        seen, lines = set(), []
        drawn = np.zeros((n, n), bool)
        for dy in range(-LINE_CELLS, LINE_CELLS + 1):
            for dx in range(-LINE_CELLS, LINE_CELLS + 1):
                f = self._water((mapcells.ZOOM, x + dx, y + dy))
                if f is None:
                    continue
                cls = f.attrs.get("class", np.full(len(f.kind), "", object))
                inter = f.attrs.get("is_intermittent", np.zeros(len(f.kind), bool))
                for i in np.flatnonzero(f.kind == 2):
                    kind = riverlines._kind(str(f.attrs["subtype"][i]), str(cls[i]))
                    gid = str(f.ids[i])
                    if kind is None or bool(inter[i]) or gid in seen or riverlines.underground(f, i):
                        continue
                    seen.add(gid)
                    lines.append((gid, kind, [ring for part in f.parts(i) for ring in part]))
        lines.sort(key=lambda r: r[0])      # (in id order: the same whichever cell met a line first)
        runs = []
        for _gid, kind, rings in lines:
            for ring in rings:
                mx, my = _merc(ring[:, 1], ring[:, 0])
                runs.extend((q, kind) for q in self._line_runs(np.stack([mx - ox, my - oy], -1), n, px))
        # every run's DEM probes in one sample (its tiles fetched at once): a run at a time was a network round trip
        # each, ~40 s of a fresh place's first block on a slow line (Ostrava, a Windows PC on Wi-Fi, 2026-10-28)
        probes = [self._run_probes(q, kind, n, px, o_dist, ox, oy) for q, kind in runs]
        if probes:
            la = np.concatenate([p[1] for p in probes])
            lo = np.concatenate([p[2] for p in probes])
            try:
                e_all = np.asarray(self.dem.sample(la, lo, LAKE_DEM_ZOOM), np.float64)
            except Exception as ex:
                log.debug("stream levels: %s", ex)
                e_all = None
            k = 0
            for (q, _kind), (w, pla, _plo) in zip(runs, probes):
                m = len(pla)
                if e_all is not None:
                    self._carve_run(q, w, e_all[k:k + m].reshape(9, -1).min(axis=0), n, px, depth, level, held,
                                    drawn)
                k += m
        outline |= drawn

    def _river_line_px(self, x, y, ox, oy, n):
        """The pixels the centrelines of class river (not streams) of the cells around (LINE_CELLS) cross."""
        import riverlines
        out = np.zeros((n, n), bool)
        seen = set()
        for dy in range(-LINE_CELLS, LINE_CELLS + 1):
            for dx in range(-LINE_CELLS, LINE_CELLS + 1):
                f = self._water((mapcells.ZOOM, x + dx, y + dy))
                if f is None:
                    continue
                cls = f.attrs.get("class", np.full(len(f.kind), "", object))
                for i in np.flatnonzero(f.kind == 2):
                    gid = str(f.ids[i])
                    if gid in seen or riverlines._kind(str(f.attrs["subtype"][i]), str(cls[i])) != "river" \
                            or riverlines.underground(f, i):
                        continue
                    seen.add(gid)
                    for part in f.parts(i):
                        for ring in part:
                            mx, my = _merc(ring[:, 1], ring[:, 0])
                            q = np.stack([mx - ox, my - oy], -1)
                            seg = dnp.hypot(*np.diff(q, axis=0).T)
                            t = np.r_[0.0, np.cumsum(seg)]
                            if t[-1] <= 0:
                                continue
                            u = np.arange(0.0, t[-1], 0.5)
                            ii = np.floor(dnp.interp(u, t, q[:, 0])).astype(np.int64)
                            jj = np.floor(dnp.interp(u, t, q[:, 1])).astype(np.int64)
                            ok = (ii >= 0) & (ii < n) & (jj >= 0) & (jj < n)
                            out[jj[ok], ii[ok]] = True
        return out

    def _line_runs(self, pts, n, px):
        """The sample runs (each (k, 2) pixel points) of a line pts that can reach the raster (_carve_run's)."""
        import riverlines
        wmax = riverlines.WIDTH_MAX_M / px
        if (len(pts) < 2 or pts[:, 0].max() < -wmax or pts[:, 1].max() < -wmax or pts[:, 0].min() > n + wmax
                or pts[:, 1].min() > n + wmax):
            return []
        seg = dnp.hypot(*np.diff(pts, axis=0).T)
        s = np.r_[0.0, np.cumsum(seg)]
        if s[-1] <= 0:
            return []
        t = np.linspace(0.0, s[-1], max(2, int(math.ceil(s[-1] / LINE_STEP_PX)) + 1))
        q = np.stack([dnp.interp(t, s, pts[:, 0]), dnp.interp(t, s, pts[:, 1])], -1)
        # only the samples whose channel and bank can reach the raster, and one either side (their segments): each
        # sample's level is its own; the whole river's were read for every raster, a long river's ~20,000 at a time
        # (~300 km2 of DEM for one road tile on a first visit to rural Pennsylvania, 2026-10-27)
        m = wmax + LINE_BANK_M / px + 2 * LINE_STEP_PX
        near = (q[:, 0] >= -m) & (q[:, 0] <= n + m) & (q[:, 1] >= -m) & (q[:, 1] <= n + m)
        if not near.any():
            return []
        if near.all():
            return [q]
        keep = near.copy()
        keep[:-1] |= near[1:]
        keep[1:] |= near[:-1]
        runs = np.flatnonzero(np.diff(np.r_[0, keep.astype(np.int8), 0]))
        return [q[a:b] for a, b in zip(runs[::2], runs[1::2]) if b - a >= 2]

    def _run_probes(self, q, kind, n, px, o_dist, ox, oy):
        """(w, la, lo): a run's widths (m) and its DEM probes (the point and 8 around it at half the width,
        <= LINE_PROBE_MAX_M), 9 blocks of len(q)."""
        import riverlines
        w = np.full(len(q), riverlines.WIDTH_M[kind])
        if o_dist is not None:          # in an outline: twice the distance to its edge
            qi = np.clip(np.round(q).astype(np.int64), 0, n - 1)
            inr = (q[:, 0] >= 0) & (q[:, 0] < n) & (q[:, 1] >= 0) & (q[:, 1] < n)
            od = np.where(inr, o_dist[qi[:, 1], qi[:, 0]], 0.0)
            w = np.where(od > 0, np.maximum(2 * od, w), w)
        w = np.minimum(w, riverlines.WIDTH_MAX_M)
        # the level: the lowest DEM at the point and 8 around it at half the width (<= LINE_PROBE_MAX_M)
        r = np.clip(w / 2, 2.0, LINE_PROBE_MAX_M) / px
        ang = np.arange(8) * (np.pi / 4)
        pxs = np.concatenate([q[:, 0]] + [q[:, 0] + r * dmath.cos(a) for a in ang])
        pys = np.concatenate([q[:, 1]] + [q[:, 1] + r * dmath.sin(a) for a in ang])
        la, lo = _lonlat(ox + pxs + 0.5, oy + pys + 0.5)
        return w, np.asarray(la, np.float64), np.asarray(lo, np.float64)

    def _carve_run(self, q, w, e, n, px, depth, level, held, drawn):
        """One run carved (Rust: earthfast.carve_segments): q its points, w their widths (m), e the lowest DEM of
        their probes (_run_probes)."""
        lv = np.round(e / LEVEL_Q) * LEVEL_Q
        hw = w / 2 / px
        D = np.clip(w / 6.0, *LINE_DEPTH_M)
        bank = LINE_BANK_M / px
        # each segment's box of pixels: the bed inside the half width, the bank beyond it; the deeper cut wins where
        # lines meet (a confluence), a pixel not cut yet takes this one (Rust: earthfast.carve_segments)
        import fast
        fast.require(67, "carve_segments")
        fast._ef.carve_segments(np.ascontiguousarray(q, np.float64), np.asarray(hw, np.float64),
                                np.asarray(lv, np.float64), np.asarray(D, np.float64), float(bank), float(px),
                                float(LINE_BANK_SLOPE), held, depth, level, drawn)

    def _coarse_dem(self, m, ox, oy):
        """The DEM every RIVER_DEM_STEP pixels over m's bounding box: (grid, j0, i0), None without one."""
        jj, ii = np.nonzero(m)
        k = RIVER_DEM_STEP
        j0, j1 = jj.min() // k, jj.max() // k + 1
        i0, i1 = ii.min() // k, ii.max() // k + 1
        gj, gi = np.meshgrid(np.arange(j0, j1 + 1), np.arange(i0, i1 + 1), indexing="ij")
        lat, lon = _lonlat(ox + gi * k + k / 2, oy + gj * k + k / 2)
        try:
            e = np.asarray(self.dem.sample(lat.ravel(), lon.ravel(), LAKE_DEM_ZOOM), np.float64).reshape(gj.shape)
        except Exception as ex:
            log.debug("water levels: %s", ex)
            return None
        return e, j0, i0

    def _river_levels(self, m, ox, oy):
        """The water level of every river pixel (m): from the DEM every RIVER_DEM_STEP pixels, the lowest of
        the 3 x 3 samples around (the surface rather than a bank), quantised to LEVEL_Q. Only rivers whose
        surface the DEM flattens (US DEMs do for rivers wider than ~30 m): a connected river whose inner
        samples (away from its edge) stand more than RIVER_FLAT_M above that surface at their 90th
        percentile (a creek in a wide outline, a rough channel), or that has none, gets none (NaN: no
        water, no carving; riverlines.py draws it as River objects). NaN too where the DEM
        is more than WATER_BANK_M above the level. None without a DEM."""
        c = self._coarse_dem(m, ox, oy)
        if c is None:
            return None
        e, j0, i0 = c
        k = RIVER_DEM_STEP
        jj, ii = np.nonzero(m)
        cj, ci = jj // k - j0, ii // k - i0
        cm = np.zeros(e.shape, bool)
        cm[cj, ci] = True
        p = np.pad(np.where(cm, e, np.inf), 1, constant_values=np.inf)
        lo = np.min(np.stack([p[a:a + e.shape[0], b:b + e.shape[1]] for a in range(3) for b in range(3)]), axis=0)
        q = np.pad(cm, 1)
        inner = np.all(np.stack([q[a:a + e.shape[0], b:b + e.shape[1]] for a in range(3) for b in range(3)]), axis=0)
        flat = np.zeros(e.shape, bool)
        for comp in _components(cm):
            core = inner[comp]          # judged away from its edge (the outline's cells there read the banks)
            if core.any() and np.percentile((e[comp] - lo[comp])[core], 90) <= RIVER_FLAT_M:
                flat[comp] = True
        # the surface smoothed over the river's own samples (a flattened DEM still steps by ~0.6 m within
        # 128 m below a dam: tiles fitted to it split into dozens of small ones, 2026-10-13)
        sm = _box_mean(np.where(cm & np.isfinite(lo), lo, 0.0), (cm & np.isfinite(lo)).astype(np.float64),
                       RIVER_SMOOTH)
        lvl = np.round(sm[cj, ci] / LEVEL_Q) * LEVEL_Q
        ok = flat[cj, ci] & (e[cj, ci] <= lvl + WATER_BANK_M) & np.isfinite(lvl)
        out = np.full(m.shape, np.nan, np.float32)
        out[jj, ii] = np.where(ok, lvl, np.nan)
        return out

    def _lake_dry(self, m, level, ox, oy):
        """The pixels of a lake (m) whose DEM stands more than WATER_BANK_M above its level: banks and
        islands its outline includes, left dry."""
        c = self._coarse_dem(m, ox, oy)
        dry = np.zeros(m.shape, bool)
        if c is None:
            return dry
        e, j0, i0 = c
        k = RIVER_DEM_STEP
        jj, ii = np.nonzero(m)
        dry[jj, ii] = e[jj // k - j0, ii // k - i0] > level + WATER_BANK_M
        return dry

    @staticmethod
    def _raise_lines(raised, level, held, px):
        """The stream and river lines (_carve_lines: level's pixels not held before them) at a raised lake (raised: (its
        water, its level up, its band's foot lo_b)): the line water joined to it (8-connected) from lo_b - ARM_DROP_M
        to up (a creek's mouth at 241.3 m beside Smith Mountain Lake's 242.0; the Roanoke's line below its dam at 184.4
        beside Leesville Lake's 186.0, 2026-12-22). One rising past up (an inflow) is at up to where its own level passes
        it; one that never does (falling away from the lake) takes the lake's level falling LINE_RAMP from its edge
        where that is higher, meeting its own where the ramp reaches it: no step either way. A line far under the band
        (below a dam) is left as it is."""
        line = np.isfinite(level) & ~held
        if not line.any():
            return
        for m, up, lo_b in raised:
            cand = line & (level >= lo_b - ARM_DROP_M) & (level < up)
            if not cand.any():
                continue
            reach = int(math.ceil((up - lo_b + ARM_DROP_M) / (LINE_RAMP * px))) + 1
            dist = shore_steps(~m, reach + 1).astype(np.float64)
            ramp = up - LINE_RAMP * np.maximum(dist - 0.5, 0.0) * px
            q = np.pad(m, 1)
            beside = q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
            h = np.pad(line & (level >= up), 1)
            rises = np.zeros(level.shape, bool)         # (beside the line's own water over up: an inflow)
            for a, b in ((0, 1), (2, 1), (1, 0), (1, 2), (0, 0), (0, 2), (2, 0), (2, 2)):
                rises |= h[a:a + level.shape[0], b:b + level.shape[1]]
            for jj, ii in _components(cand):
                if not beside[jj, ii].any():
                    continue
                if rises[jj, ii].any():                 # (flat at up to where its own level passes it)
                    level[jj, ii] = np.float32(up)
                else:                                   # (the ramp down to its own level)
                    level[jj, ii] = np.maximum(level[jj, ii], ramp[jj, ii]).astype(np.float32)

    def _p50_for(self, gid, lake_tags, lake_cxy, info):
        """The DEM level LAKE_ELE tests lake gid's ele against: _canon_p50's (the same from every cell) where it can
        be had, else this raster's (info's p50); NaN (no raise) where the lake is not flat there."""
        if _ele_of(lake_tags.get(gid)) is None:
            return info.get("p50")
        got = self._canon_p50(gid, lake_cxy.get(gid))
        return info.get("p50") if got is None else got

    def _canon_p50(self, gid, cxy):
        """Lake gid's DEM median for LAKE_ELE, the same whichever cell asks: as _lake_level's, over its outline in the
        3 x 3 cells round the cell owning its bbox centre cxy (mapcells.owner: its one cell). NaN when it is not flat
        (LAKE_FLAT_M) or too small there (LAKE_MIN_PX), None when it cannot be had (no centre, a read short)."""
        if cxy is None or not all(math.isfinite(v) for v in cxy):
            return None
        memo = self.__dict__.setdefault("_canon", OrderedDict())
        with self._lock:
            if gid in memo:
                return memo[gid]
        kx, ky = mapcells.owner(np.array([cxy[0]]), np.array([cxy[1]]), mapcells.ZOOM)
        kx, ky = int(kx[0]), int(ky[0])
        n = CELL_PX + 2 * PAD_PX
        ox, oy = kx * CELL_PX - PAD_PX, ky * CELL_PX - PAD_PX
        keys = [(mapcells.ZOOM, kx + dx, ky + dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
        f0 = revisit.thread_faults()
        got = self._waters(keys)
        if revisit.thread_faults() != f0:
            return None
        m = np.zeros((n, n), bool)
        for f in got:
            if f is None or not len(f.kind):
                continue
            for i in self._lake_rows(f):
                if str(f.ids[i]) == gid:
                    self._rasterise(f, i, m, ox, oy)
        out = float("nan")
        if int(m.sum()) >= LAKE_MIN_PX:
            inner = shore_steps(m, 3) >= 3
            jj, ii = np.nonzero(inner if inner.sum() >= 20 else m)
            if len(jj) > LEVEL_SAMPLES:
                sel = np.linspace(0, len(jj) - 1, LEVEL_SAMPLES).astype(np.int64)   # deterministic subsample
                jj, ii = jj[sel], ii[sel]
            lat, lon = _lonlat(ox + ii + 0.5, oy + jj + 0.5)
            try:
                e = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
            except Exception as ex:
                log.debug("lake level: %s", ex)
                return None
            if revisit.thread_faults() != f0:
                return None
            p10, p50, p90 = np.percentile(e, [10, 50, 90])
            if p90 - p10 <= LAKE_FLAT_M:
                out = float(p50)
        with self._lock:
            memo[gid] = out
            while len(memo) > LAND_CELLS:
                memo.popitem(last=False)
        return out

    def _arms_of(self, x, y, ox, oy, n, river, lake, lake_ids, lake_tags):
        """The raised lakes' arm water on cell (x, y)'s raster: ([(its pixels, its lake's level up, its foot)], all of
        them) or ([], None): the river pixels and the untagged lakes (whole, when half of one is) on _arm_field's arm
        water of the tagged lakes near (_tagged_near), their banks over up + WATER_BANK_M left out."""
        untagged = np.zeros((n, n), bool)
        for j, gid in enumerate(lake_ids):
            if _ele_of(lake_tags.get(gid)) is None:
                untagged |= lake == j
        water = river | untagged
        if not water.any():
            return [], None
        near = self._tagged_near(x, y, water)
        if not near:
            return [], None
        out, allw = [], np.zeros((n, n), bool)
        for gid, up, tags, cxy in near:
            got = self._arm_field(gid, up, ox, oy, water)
            if got is None:             # (a read short: none, the raster built short and not kept)
                continue
            field, foot = got
            a = water & field & ~allw
            if not a.any():
                continue
            p50 = self._canon_p50(gid, cxy)     # (None: not to be had, the lake's own cells go by their rasters')
            if p50 is not None and self._ele_level(tags, p50) is None:
                continue                # (the DEM does not bear its tag out: the lake is not raised, nor its arms)
            foot = foot.copy()
            for j in sorted(set(np.unique(lake[a & untagged]).tolist())):
                mj = lake == j
                part = a & mj
                if int(part.sum()) * 2 >= int(mj.sum()):    # (an outline is one level: all of it, at its arm's foot)
                    whole = mj & ~allw
                    foot[whole] = float(np.min(foot[part]))
                    a |= whole
                else:
                    a &= ~mj
            for ft in sorted(set(np.unique(foot[a]).tolist())):
                aa = a & (foot == ft)
                # (the edge pixels of its water a node on its banks left out: one node more of its own water, on ground
                # from its foot less ARM_DROP_M to up + WATER_BANK_M; else a sliver of the river left, too small to
                # level, dry)
                g = aa.copy()
                for _ in range(ARM_PX):
                    q = np.pad(g, 1)
                    g = (q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & water & ~allw
                edge = g & ~aa & ~a
                if edge.any():
                    c = self._coarse_dem(edge, ox, oy)
                    if c is not None:
                        e, j0, i0 = c
                        jj, ii = np.nonzero(edge)
                        v = e[jj // RIVER_DEM_STEP - j0, ii // RIVER_DEM_STEP - i0]
                        ok = (v >= ft - ARM_DROP_M) & (v <= up + WATER_BANK_M)
                        aa[jj[ok], ii[ok]] = True
                aa &= ~self._lake_dry(aa, up, ox, oy)
                if aa.any():
                    out.append((aa, up, float(ft)))
                    allw |= aa
        return out, (allw if allw.any() else None)

    def _tagged_near(self, x, y, water):
        """[(gid, up, its tags, its bbox centre or None)] of the lakes with an ele tag (their normal level up, LEVEL_Q)
        in the cells within ARM_FIND_CELLS of cell (x, y), sorted; None when a read was short. A cell past the 3 x 3 of
        the raster that could not be read counts only where the raster's own arm water (the pixels water) leads to it
        (_arm_reach): an arm meets its lake through water, so a lake there is none of this raster's."""
        keys = [(mapcells.ZOOM, x + dx, y + dy) for dy in range(-ARM_FIND_CELLS, ARM_FIND_CELLS + 1)
                for dx in range(-ARM_FIND_CELLS, ARM_FIND_CELLS + 1)]
        with ThreadPoolExecutor(FETCH_THREADS, thread_name_prefix="sea-water") as ex:
            read = list(ex.map(lambda k: revisit.unsaid(lambda: self._water(k)), keys))
        got = [w for w, _whole in read]
        bad = [k[1:] for k, (_w, whole) in zip(keys, read) if not whole]
        if bad:
            reach = self._arm_reach(x, y, water, {k[1:]: w for k, w in zip(keys, got)})
            if any(c in reach or max(abs(c[0] - x), abs(c[1] - y)) <= 1 for c in bad):
                revisit.fault(here=True)
                return None
        out = {}
        for f in got:
            if f is None or not len(f.kind):
                continue
            tags = f.attrs.get("tags")
            cx, cy = f.attrs.get("cx"), f.attrs.get("cy")
            if tags is None:
                continue
            for i in self._lake_rows(f):
                e = _ele_of(str(tags[i]))
                if e is not None and e > SEA_HI + 1.0:
                    out.setdefault((str(f.ids[i]), float(round(e / LEVEL_Q) * LEVEL_Q)),
                                   (str(tags[i]), None if cx is None or cy is None else (float(cx[i]), float(cy[i]))))
        return [k + out[k] for k in sorted(out)]

    def _arm_reach(self, x, y, water, cells):
        """The cells {(cx, cy)} the arm water on cell (x, y)'s raster (its pixels water) can lead to through cells
        ({(cx, cy): its water}): from a cell to the one beside it where a river or untagged lake piece of its own comes
        within GROW_MAX_M (the ground an arm drowns, _arm_cell) of their edge, by the pieces' boxes: at least the cells
        the bodies _arm_body follows from here reach."""
        jj, ii = np.nonzero(water)
        out = set(zip((x + (ii - PAD_PX) // CELL_PX).tolist(), (y + (jj - PAD_PX) // CELL_PX).tolist()))
        stack = list(out)
        while stack:
            c = stack.pop()
            f = cells.get(c)
            if f is None or not len(f.kind):
                continue
            tags = f.attrs.get("tags")
            mid = float(_lonlat(np.array([0.0]), np.array([(c[1] + 0.5) * CELL_PX]))[0][0])
            m = GROW_MAX_M / _px_m(mid) + 2 * ARM_PX
            rows = [i for i in self._lake_rows(f) if _ele_of(str(tags[i]) if tags is not None else "") is None]
            for i in [*self._river_rows(f), *rows]:
                for part in f.parts(i):
                    mx, my = _merc(part[0][:, 1], part[0][:, 0])
                    mx, my = mx - c[0] * CELL_PX, my - c[1] * CELL_PX
                    sx = [0] + [-1] * bool(mx.min() <= m) + [1] * bool(mx.max() >= CELL_PX - m)
                    sy = [0] + [-1] * bool(my.min() <= m) + [1] * bool(my.max() >= CELL_PX - m)
                    for k in ((c[0] + dx, c[1] + dy) for dx in sx for dy in sy):
                        if k not in out:
                            out.add(k)
                            stack.append(k)
        return out

    def _arm_cell(self, cx, cy, gid, up):
        """Cell (cx, cy) on the arms' grid (CELL_PX // ARM_PX nodes square) for the lake gid at its normal level up:
        (lab: the 4-connected bodies of its band nodes, -1 off them; their count; target: the lake's own nodes and the
        ground it drowns at up joined to them within GROW_MAX_M; e: the DEM at the band nodes, NaN off them). Band nodes: the river and untagged lake pixels (not the sea's, not a
        tagged lake's) whose DEM is from up - ARM_BAND_M to up. None when its read was short."""
        memo = self.__dict__.setdefault("_arm_cells", OrderedDict())
        key = (cx, cy, gid, up)
        with self._lock:
            got = memo.get(key)
            if got is not None:
                memo.move_to_end(key)
                return got
        g = CELL_PX // ARM_PX
        empty = (np.full((g, g), -1, np.int32), 0, np.zeros((g, g), bool), np.full((g, g), np.nan, np.float32),
                 np.zeros((g, g), bool))
        if not 0 <= cy < (1 << mapcells.ZOOM):
            return empty
        f0 = revisit.thread_faults()
        f = self._water((mapcells.ZOOM, cx, cy))
        if revisit.thread_faults() != f0:
            return None
        if f is None or not len(f.kind):
            out = empty
        else:
            ox, oy = cx * CELL_PX, cy * CELL_PX
            cand = np.zeros((CELL_PX, CELL_PX), bool)
            block = np.zeros((CELL_PX, CELL_PX), bool)      # (the sea, a tagged lake: never arm water)
            tgt = np.zeros((CELL_PX, CELL_PX), bool)
            tags = f.attrs.get("tags")
            for i in self._sea_rows(f):
                self._rasterise(f, i, block, ox, oy)
            for i in self._lake_rows(f):
                if str(f.ids[i]) == gid:
                    self._rasterise(f, i, tgt, ox, oy)
                elif _ele_of(str(tags[i]) if tags is not None else "") is not None:
                    self._rasterise(f, i, block, ox, oy)
                else:
                    self._rasterise(f, i, cand, ox, oy)
            for i in self._river_rows(f):
                self._rasterise(f, i, cand, ox, oy)
            down = lambda a: a.reshape(g, ARM_PX, g, ARM_PX).any(axis=(1, 3))     # noqa: E731
            target = down(tgt)
            cg = down(cand & ~block & ~tgt) & ~target
            # (the ground the lake drowns at up, within GROW_MAX_M of it: its reach, as the build's drowned shore)
            k = int(math.ceil(GROW_MAX_M / (_px_m(float(_lonlat(np.array([ox + CELL_PX / 2.0]),
                                                                np.array([oy + CELL_PX / 2.0]))[0][0])) * ARM_PX)))
            # (and round its band water: ground the arms drown joins them as it joins the lake; it is never water)
            wetn = target | cg
            ring = ((shore_steps(~wetn, k + 1) <= k) & ~wetn & ~down(block)) if wetn.any() else np.zeros((g, g), bool)
            near_t = (shore_steps(~target, k + 1) <= k) if target.any() else np.zeros((g, g), bool)
            e = np.full((g, g), np.nan, np.float32)
            band = np.zeros((g, g), bool)
            jj, ii = np.nonzero(cg | ring)
            if len(jj):
                lat, lon = _lonlat(ox + (ii + 0.5) * ARM_PX, oy + (jj + 0.5) * ARM_PX)
                try:
                    v = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
                except Exception as ex:
                    log.debug("lake arms' heights: %s", ex)
                    return None
                if revisit.thread_faults() != f0:
                    return None
                ok = np.isfinite(v) & (v >= up - ARM_BAND_M) & (v <= up)
                w = cg[jj, ii]
                band[jj[ok], ii[ok]] = True         # (water and the ground joining it)
                e[jj[ok & w], ii[ok & w]] = v[ok & w]       # (water only: NaN on the ground)
            lab = np.full((g, g), -1, np.int32)
            nb = 0
            if band.any():
                import fast
                fast.require(820, "cliff_components")
                for idx in fast._ef.cliff_components(np.ascontiguousarray(band)):
                    lab.reshape(-1)[np.asarray(idx, np.int64)] = nb
                    nb += 1
            out = (lab, nb, target, e, near_t)
        with self._lock:
            memo[key] = out
            while len(memo) > ARM_KEPT:
                memo.popitem(last=False)
        return out

    def _arm_body(self, c0, b0, gid, up):
        """The body of arm water holding body b0 of cell c0 (_arm_cell), followed across the cells' edges: ({cell:
        [its bodies]}, its arm level's foot or None). The foot: the DEM's median where the body meets the lake gid (its
        surface the day the lidar flew) less GROW_BELOW_M; None (no arm) when it never meets it, reaches past
        ARM_CELLS cells, meets it no more than ELE_UP_MAX_M under up (and under it), or falls on past the foot within
        ARM_DROP_PX by less than ARM_DROP_M (the lake drains through it, no dam). (None, None): a read was short."""
        g = CELL_PX // ARM_PX
        body = {}
        contact = []
        stack = [(c0, b0)]
        cells = {}

        def cell(c):
            if c not in cells:
                cells[c] = self._arm_cell(c[0], c[1], gid, up)
            return cells[c]
        over = False
        while stack:
            c, b = stack.pop()
            if b in body.get(c, ()):
                continue
            if c not in body and len(body) >= ARM_CELLS:
                over = True
                continue
            got = cell(c)
            if got is None:
                return None, None
            lab, _nb, target, e, near_t = got
            body.setdefault(c, set()).add(b)
            mine = lab == b
            at = mine & near_t & np.isfinite(e)     # (its water within the lake's reach)
            if at.any():
                contact.extend(e[at].tolist())
            cx, cy = c
            for dj, di, sl in ((-1, 0, (0, slice(None))), (1, 0, (g - 1, slice(None))),
                               (0, -1, (slice(None), 0)), (0, 1, (slice(None), g - 1))):
                side = mine[sl]
                if not side.any():
                    continue
                nc = (cx + di, cy + dj)
                ng = cell(nc)
                if ng is None:
                    return None, None
                nlab, _n2, nt, _ne, _nn = ng
                osl = (g - 1, slice(None)) if dj < 0 else (0, slice(None)) if dj > 0 else \
                    (slice(None), g - 1) if di < 0 else (slice(None), 0)
                hit = side & nt[osl] & np.isfinite(e[sl])
                if hit.any():
                    contact.extend(e[sl][hit].tolist())
                for b2 in sorted(set(nlab[osl][side & (nlab[osl] >= 0)].tolist())):
                    stack.append((nc, int(b2)))
        if over or not contact:
            return body, None
        c_lv = float(np.median(np.sort(np.asarray(contact, np.float64))))
        if not 0.0 < up - c_lv <= ELE_UP_MAX_M:
            return body, None
        foot = c_lv - GROW_BELOW_M
        k = int(math.ceil(ARM_DROP_PX / ARM_PX))
        for c, bs in sorted(body.items()):
            lab, _nb, _t, e, _n = cells[c]
            mine = np.isin(lab, sorted(bs))
            arm = mine & (e >= foot)
            low = mine & (e < foot) & (e >= foot - ARM_DROP_M)
            if arm.any() and low.any():
                grown = arm.copy()
                for _ in range(k):
                    q = np.pad(grown, 1)
                    grown = q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
                if (grown & low).any():
                    return body, None
        return body, foot

    def _arm_grid(self, c0, gid, up, need):
        """(arm, foot, left) of cell c0 on the arms' grid: its nodes that are the lake gid's arm water (each body
        followed whole, _arm_body), and each such node's foot (NaN off them); of the bodies on the nodes need only (the
        raster's own water: another's may lead tens of cells away, to one that cannot be read), left the bodies not
        followed yet. None when a read was short."""
        g = CELL_PX // ARM_PX
        done = self.__dict__.setdefault("_arm_done", OrderedDict())
        key = (c0, gid, up)
        with self._lock:
            had = done.get(key)
            if had is not None:
                done.move_to_end(key)
                if not had[2]:
                    return had
        got = self._arm_cell(c0[0], c0[1], gid, up)
        if got is None:
            return None
        lab, nb, _t, e, _n = got
        arm, foot, left = (had[0].copy(), had[1].copy(), set(had[2])) if had is not None else \
            (np.zeros((g, g), bool), np.full((g, g), np.nan, np.float32), set(range(nb)))
        asked = set(np.unique(lab[need]).tolist())
        while left & asked:
            b0 = min(left & asked)
            body, ft = self._arm_body(c0, b0, gid, up)
            if body is None:
                return None
            mine = body.get(c0, {b0})
            left -= mine
            if ft is not None:
                sel = np.isin(lab, sorted(mine)) & (e >= ft)
                arm |= sel
                foot[sel] = ft
        out = (arm, foot, left)
        with self._lock:
            done[key] = out
            while len(done) > ARM_KEPT:
                done.popitem(last=False)
        return out

    def _arm_field(self, gid, up, ox, oy, water):
        """(arm, foot) on the raster (n x n at z16 pixel ox, oy) for its pixels water: those on the lake gid's arm water
        (_arm_grid) and their feet (NaN off them). None when a read was short (the raster built short)."""
        g = CELL_PX // ARM_PX
        n = water.shape[0]
        arm = np.zeros((n, n), bool)
        foot = np.full((n, n), np.nan, np.float32)
        for cy in range(oy // CELL_PX, (oy + n - 1) // CELL_PX + 1):
            for cx in range(ox // CELL_PX, (ox + n - 1) // CELL_PX + 1):
                j0, i0 = cy * CELL_PX - oy, cx * CELL_PX - ox
                sj0, si0 = max(0, -j0), max(0, -i0)
                dj0, di0 = max(0, j0), max(0, i0)
                h, w = min(CELL_PX - sj0, n - dj0), min(CELL_PX - si0, n - di0)
                if h <= 0 or w <= 0:
                    continue
                rows = (np.arange(sj0, sj0 + h) // ARM_PX)[:, None]
                cols = (np.arange(si0, si0 + w) // ARM_PX)[None, :]
                jj, ii = np.nonzero(water[dj0:dj0 + h, di0:di0 + w])
                if not len(jj):
                    continue
                need = np.zeros((g, g), bool)
                need[rows[jj, 0], cols[0, ii]] = True
                got = self._arm_grid((cx, cy), gid, up, need)
                if got is None:
                    return None
                a, ft, _left = got
                arm[dj0:dj0 + h, di0:di0 + w] = a[rows, cols]
                foot[dj0:dj0 + h, di0:di0 + w] = ft[rows, cols]
        return arm, foot

    @staticmethod
    def _ele_level(tags, p50):
        """The lake's normal level from its ele tag (LAKE_ELE: from ELE_UP_MIN_M to ELE_UP_MAX_M over p50, its DEM's
        median inside, quantised to LEVEL_Q), or None."""
        e = _ele_of(tags)
        if e is None or p50 is None or not math.isfinite(p50) or p50 <= SEA_HI + 1.0:
            return None
        if not ELE_UP_MIN_M <= e - p50 <= ELE_UP_MAX_M:
            return None
        return float(round(e / LEVEL_Q) * LEVEL_Q)

    def _raise_lake(self, m, up, base, ox, oy, px, other, x, y):
        """The lake's pixels m (its DEM water) with the shore its normal level up drowns (LAKE_ELE): the ground joined to
        it no higher than up nor lower than base - GROW_BELOW_M (base: its DEM level), within GROW_MAX_M, not other water,
        roads or buildings (_kept_dry). None when the map read short (the cell built short, not raised)."""
        n = m.shape[0]
        kmax = max(1, int(math.ceil(GROW_MAX_M / px)))
        dist = shore_steps(~m, kmax + 1)
        band = ~m & (dist <= kmax) & ~other
        jj, ii = np.nonzero(band)
        if len(jj) == 0:
            return m
        lat, lon = _lonlat(ox + ii + 0.5, oy + jj + 0.5)
        try:
            e = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
        except Exception as ex:
            log.debug("lake shore heights: %s", ex)
            return None
        ok = np.isfinite(e) & (e <= up) & (e >= base - GROW_BELOW_M)
        cand = np.zeros((n, n), bool)
        cand[jj[ok], ii[ok]] = True
        if not cand.any():
            return m
        kept = self._kept_dry(x, y, ox, oy, n, px, cand)
        if kept is None:
            return None
        cand &= ~kept
        out = m.copy()
        front = m
        for _ in range(4 * kmax):
            q = np.pad(front, 1)
            nb = (q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]) & cand & ~out
            if not nb.any():
                break
            out |= nb
            front = nb
        return out

    def _cells_layer(self, x, y, layer):
        """[features] of layer in the 3 x 3 cells round (x, y) (those that have it), or None when a read failed."""
        out = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                k = (mapcells.ZOOM, x + dx, y + dy)
                if not 0 <= k[2] < (1 << mapcells.ZOOM):
                    continue
                try:
                    f = self.md.cell(k, layers=(layer,)).layers.get(layer)
                except Exception as e:      # offline / refused: built short (rule K)
                    log.warning("sea: no %s for %s (%s)", layer, k, e)
                    revisit.fault(here=True)
                    return None
                if f is not None and len(f):
                    out.append(f)
        return out

    def _kept_dry(self, x, y, ox, oy, n, px, near):
        """The pixels a lake's drowned shore never takes (_raise_lake), within the box of near: the roads off their
        bridges and tunnels (ROAD_KEEP_M either side) and the buildings' footprints (but covered slips: _covered_slips).
        None when a map read failed."""
        jn, in_ = np.nonzero(near)
        box = (int(in_.min()) - 2, int(jn.min()) - 2, int(in_.max()) + 3, int(jn.max()) + 3)
        out = np.zeros((n, n), bool)
        roads = self._cells_layer(x, y, "roads")
        builds = self._cells_layer(x, y, "buildings")
        if roads is None or builds is None:
            return None
        import roads as roadsmod
        line = np.zeros((n, n), bool)
        for f in roads:
            for i in np.flatnonzero((f.kind == 2) & _in_reach(f, ox, oy, box, 8)):
                pts = [r for part in f.parts(i) for r in part]
                if not pts:
                    continue
                ring = pts[0]
                mx, my = _merc(ring[:, 1], ring[:, 0])
                q = np.stack([mx - ox, my - oy], -1)
                if (q[:, 0].max() < box[0] - 8 or q[:, 0].min() > box[2] + 8 or q[:, 1].max() < box[1] - 8
                        or q[:, 1].min() > box[3] + 8):
                    continue
                seg = dnp.hypot(*np.diff(q, axis=0).T)
                t = np.r_[0.0, np.cumsum(seg)]
                if t[-1] <= 0:
                    continue
                u = np.arange(0.0, t[-1] + 0.25, 0.5)
                keep = np.ones(len(u), bool)
                for a, b, kd in roadsmod.tag_level_ranges(f, i):
                    if kd in ("bridge", "tunnel"):
                        keep &= ~((u >= a * t[-1]) & (u <= b * t[-1]))
                u = u[keep]
                ii = np.floor(dnp.interp(u, t, q[:, 0])).astype(np.int64)
                jj = np.floor(dnp.interp(u, t, q[:, 1])).astype(np.int64)
                ok = (ii >= 0) & (ii < n) & (jj >= 0) & (jj < n)
                line[jj[ok], ii[ok]] = True
        if line.any():
            r = int(math.ceil(ROAD_KEEP_M / px))
            out |= shore_steps(~line, r + 1) <= r
        roofs = self._slip_roofs(x, y, ox, oy, n)
        if roofs is None:
            return None
        for f in builds:
            for i in np.flatnonzero((f.kind == 3) & _in_reach(f, ox, oy, box, 0)):
                ring = f.parts(i)[0][0]
                mx, my = _merc(ring[:, 1], ring[:, 0])
                if (mx.max() - ox < box[0] or mx.min() - ox > box[2] or my.max() - oy < box[1]
                        or my.min() - oy > box[3]):
                    continue
                self._rasterise(f, i, out, ox, oy)
        return out & ~roofs

    def _slip_roofs(self, x, y, ox, oy, n):
        """The pixels of the covered slips round cell (x, y): roofs (building class roof) a mapped pier (infrastructure
        class pier) runs under; None when a map read failed."""
        out = np.zeros((n, n), bool)
        infra = self._cells_layer(x, y, "infrastructure")
        if infra is None:
            return None
        pier = []
        for f in infra:
            cls = f.attrs.get("class", np.full(len(f.kind), "", object))
            for i in np.flatnonzero(np.asarray([str(c) == "pier" for c in cls], bool)):
                for part in f.parts(i):
                    for ring in part:
                        mx, my = _merc(ring[:, 1], ring[:, 0])
                        q = np.stack([mx - ox, my - oy], -1)
                        if len(q) >= 2:
                            seg = dnp.hypot(*np.diff(q, axis=0).T)
                            t = np.r_[0.0, np.cumsum(seg)]
                            u = np.arange(0.0, t[-1] + 0.25, 1.0)
                            q = np.stack([dnp.interp(u, t, q[:, 0]), dnp.interp(u, t, q[:, 1])], -1)
                        pier.append(q)
        if not pier:
            return out
        pier = np.concatenate(pier)
        pier = pier[(pier[:, 0] >= 0) & (pier[:, 0] < n) & (pier[:, 1] >= 0) & (pier[:, 1] < n)]
        if not len(pier):
            return out
        builds = self._cells_layer(x, y, "buildings")
        if builds is None:
            return None
        for f in builds:
            cls = f.attrs.get("class", np.full(len(f.kind), "", object))
            for i in np.flatnonzero((f.kind == 3) & np.asarray([str(c) == "roof" for c in cls], bool)):
                rings = []
                for ring in f.parts(i)[0]:
                    mx, my = _merc(ring[:, 1], ring[:, 0])
                    rings.append(np.stack([mx - ox, my - oy], -1))
                r0 = rings[0]
                near = ((pier[:, 0] >= r0[:, 0].min()) & (pier[:, 0] <= r0[:, 0].max())
                        & (pier[:, 1] >= r0[:, 1].min()) & (pier[:, 1] <= r0[:, 1].max()))
                if not near.any() or not Path(r0).contains_points(pier[near]).any():
                    continue
                self._rasterise(f, i, out, ox, oy)
        return out

    def _covered_slips(self, m, lv, ox, oy, other, x, y):
        """The pixels of the covered slips touching the lake m that join it (ROOF_DEM_M), or None when a map read
        failed."""
        n = m.shape[0]
        roofs = self._slip_roofs(x, y, ox, oy, n)
        if roofs is None:
            return None
        roofs &= ~m & ~other
        if not roofs.any():
            return roofs
        add = np.zeros((n, n), bool)
        q = np.pad(m, 1)
        wet_nb = q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
        for jj, ii in _components(roofs):
            if not wet_nb[jj, ii].any():
                continue
            lat, lon = _lonlat(ox + ii + 0.5, oy + jj + 0.5)
            try:
                e = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
            except Exception as ex:
                log.debug("covered slips: %s", ex)
                return None
            ok = np.isfinite(e) & (e <= lv + ROOF_DEM_M)
            add[jj[ok], ii[ok]] = True
        return add

    @staticmethod
    def _sea_rows(f):
        """The rows of the sea: ocean polygons and water areas tagged as tidal ones (SEA_WATER_TAGS)."""
        sub = f.attrs["subtype"]
        ok = np.isin(sub, SEA_SUBTYPES)
        tags = f.attrs.get("tags")
        if tags is not None:
            ok |= np.array([any(t in str(v).replace(" ", "") for t in SEA_WATER_TAGS) for v in tags], bool)
        return np.flatnonzero(ok & (f.kind == 3))

    def _near_sea_level(self, m, ox, oy):
        """Is the DEM inside the pixels m (a water area tagged as the sea's: SEA_WATER_TAGS) near sea level (median at
        most TAG_SEA_MAX_M)? Lake Michigan's harbours, tagged harbour at 176 m, were carved as the sea down to 0 m:
        holes 180 m deep along Chicago's lakeshore (GitHub #45); Sydney Harbour's DEM reads 2-6 m. Yes without a DEM."""
        jj, ii = np.nonzero(m)
        if len(jj) == 0:
            return True
        if len(jj) > LEVEL_SAMPLES:
            sel = np.linspace(0, len(jj) - 1, LEVEL_SAMPLES).astype(np.int64)
            jj, ii = jj[sel], ii[sel]
        lat, lon = _lonlat(ox + ii + 0.5, oy + jj + 0.5)
        try:
            e = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
        except Exception as ex:         # no DEM there yet: as tagged
            log.debug("tagged sea level: %s", ex)
            return True
        e = e[np.isfinite(e)]
        return not len(e) or float(np.median(e)) <= TAG_SEA_MAX_M

    @staticmethod
    def _lake_rows(f):
        sub = f.attrs["subtype"]
        cls = f.attrs.get("class", np.full(len(sub), "", object))
        inter = f.attrs.get("is_intermittent", np.zeros(len(sub), bool))
        name = f.attrs.get("name", np.full(len(sub), "", object))
        fountain = np.array(["fountain" in str(v).lower() for v in name], bool)
        ok = np.isin(sub, LAKE_SUBTYPES) & ~np.isin(cls, LAKE_SKIP_CLASSES)
        ok |= np.isin(cls, LAKE_POOL_CLASSES)
        drain = np.flatnonzero(np.isin(cls, LAKE_NAMED_CLASSES))
        tags = f.attrs.get("tags")
        if len(drain) and tags is not None:
            ok[drain] = [bool(str(name[i] or "").strip()) and '"natural":"water"' in t
                         and not any(f'"basin":"{v}"' in t for v in BASIN_DRY)
                         for i, t in ((i, str(tags[i]).replace(" ", "")) for i in drain.tolist())]
        ok &= (f.kind == 3) & ~fountain
        return np.flatnonzero(ok & ~np.asarray(inter, bool))

    def _lake_level(self, m, ox, oy, px, wet=None, info=None, still=False):
        """The water level of a lake (its pixels m): the median DEM height inside, away from the banks,
        quantised to LEVEL_Q, no higher than the ground round its shore
        (_shore_ground, away from the other water wet); None if it is too small or not flat (a river, bad data);
        still: built to hold still water (STILL_ROUGH_M)."""
        cnt = int(m.sum())
        if cnt < (STILL_MIN_PX if still else LAKE_MIN_PX):
            return None
        inner = shore_steps(m, 3) >= 3
        jj, ii = np.nonzero(inner if inner.sum() >= 20 else m)
        if len(jj) > LEVEL_SAMPLES:
            sel = np.linspace(0, len(jj) - 1, LEVEL_SAMPLES).astype(np.int64)   # deterministic subsample
            jj, ii = jj[sel], ii[sel]
        lat, lon = _lonlat(ox + ii + 0.5, oy + jj + 0.5)
        try:
            e = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
        except Exception as ex:         # no DEM there yet: no lake for now
            log.debug("lake level: %s", ex)
            return None
        p10, p50, p90 = np.percentile(e, [10, 50, 90])
        if p90 - p10 > (STILL_ROUGH_M if still else LAKE_FLAT_M):
            return None
        if info is not None:
            info["p50"] = float(p50)        # (LAKE_ELE's DEM level: the median, not held under the shore)
        lv = p50
        shore = self._shore_ground(m, ox, oy, wet)
        if shore is not None:
            lv = min(lv, shore - SHORE_DROP_M)
        return float(round(lv / LEVEL_Q) * LEVEL_Q)     # (one at sea level and touching it joins the sea: raster)

    def _shore_ground(self, m, ox, oy, wet=None):
        """The SHORE_PCT percentile of the ground in a ring SHORE_RING_PX outside the lake's pixels m, but on the
        water wet (None: no ring in the raster or no DEM)."""
        jm, im = np.nonzero(m)
        if len(jm) == 0:
            return None
        r = SHORE_RING_PX[1] + 2                    # (the lake's box and the ring round it only)
        j0, j1 = max(0, int(jm.min()) - r), min(m.shape[0], int(jm.max()) + r + 1)
        i0, i1 = max(0, int(im.min()) - r), min(m.shape[1], int(im.max()) + r + 1)
        out = shore_steps(~m[j0:j1, i0:i1], SHORE_RING_PX[1] + 1)
        ring = (out >= SHORE_RING_PX[0]) & (out <= SHORE_RING_PX[1])
        if wet is not None:
            ring &= ~wet[j0:j1, i0:i1]
        jj, ii = np.nonzero(ring)
        jj, ii = jj + j0, ii + i0
        if len(jj) < 20:
            return None
        if len(jj) > LEVEL_SAMPLES:
            sel = np.linspace(0, len(jj) - 1, LEVEL_SAMPLES).astype(np.int64)
            jj, ii = jj[sel], ii[sel]
        lat, lon = _lonlat(ox + ii + 0.5, oy + jj + 0.5)
        try:
            e = np.asarray(self.dem.sample(lat, lon, LAKE_DEM_ZOOM), np.float64)
        except Exception as ex:
            log.debug("lake shore: %s", ex)
            return None
        e = e[np.isfinite(e)]
        return float(np.percentile(e, SHORE_PCT)) if len(e) >= 20 else None

    @staticmethod
    def _rasterise(f, i, water, ox, oy):
        n = water.shape[0]
        for part in f.parts(i):
            rings = []
            for ring in part:
                mx, my = _merc(ring[:, 1], ring[:, 0])
                rings.append(np.stack([mx - ox, my - oy], -1))
            allp = np.concatenate(rings)
            i0, j0 = max(0, int(np.floor(allp[:, 0].min()))), max(0, int(np.floor(allp[:, 1].min())))
            i1, j1 = min(n, int(np.ceil(allp[:, 0].max())) + 1), min(n, int(np.ceil(allp[:, 1].max())) + 1)
            if i1 <= i0 or j1 <= j0:
                continue
            gi, gj = np.meshgrid(np.arange(i0, i1) + 0.5, np.arange(j0, j1) + 0.5)
            pts = np.stack([gi.ravel(), gj.ravel()], -1)
            inside = np.zeros(len(pts), bool)
            for r in rings:             # even-odd: holes (islands) cut out
                inside ^= Path(r).contains_points(pts)
            water[j0:j1, i0:i1] |= inside.reshape(j1 - j0, i1 - i0)

    # --- queries --------------------------------------------------------------------------------
    def ready(self, x, y):
        """Cell (x, y)'s raster is at hand (in memory or on disk): a lookup will not wait for the network."""
        with self._lock:
            if (x, y) in self._mem:
                return True
        p = self._path(x, y)
        return bool(p and os.path.exists(p))

    def _warm_loop(self):
        while True:
            pacer.hold()                # (a teleport's first block first)
            with self._warm_cv:
                while not self._warm:
                    self._warm_cv.wait()
                k = self._warm.pop(0)
            try:
                self.raster(*k)
            except Exception:
                log.exception("sea: building cell %s", k)

    def warm(self, keys):
        """Build these cells' rasters in the background (one thread, in order)."""
        with self._warm_cv:
            if keys:
                self.warm_asked += 1
            for k in keys:
                if k not in self._warm:
                    self._warm.append(k)
            if self._warm_thread is None:
                self._warm_thread = threading.Thread(target=self._warm_loop, daemon=True, name="sea-warm")
                self._warm_thread.start()
            self._warm_cv.notify()

    def surface(self, lat, lon):
        """(wet, level) at the points: water()'s depth > 0 and its level, without waiting for the sea's bathymetry nor
        short for want of it. The floor is the only thing the bathymetry changes (_finish: every sea pixel's depth is
        over 0 with it and without, the levels are the same array), so who asks only for water and its level gets the
        same answer from the cell built without it (land_raster)."""
        d, lv = self.water(lat, lon, floor=False)
        return d > 0, lv

    def water(self, lat, lon, wait=True, held_only=False, floor=True):
        """(floor depth below the surface, the surface's level) at the points: depth 0 and level NaN on
        land; the depth bilinear (continuous across the shore), the level of the nearest pixel.
        wait=False: cells not at hand are left out (and built in the background); a third array then
        says which points were known. held_only (with wait=False): only the cells held in memory, nothing read from
        disk nor built (the far tiles' sea_at). floor=False: the sea's depth is only over 0, not its floor's (surface)."""
        lat = np.asarray(lat, np.float64)
        lon = np.asarray(lon, np.float64)
        d = np.zeros(lat.shape, np.float32)
        lv = np.full(lat.shape, np.nan, np.float32)
        known = np.ones(lat.shape, bool)
        if lat.size == 0:
            return (d, lv) if wait else (d, lv, known)
        mx, my = _merc(lat, lon)
        cx = np.floor(mx / CELL_PX).astype(np.int64)
        cy = np.floor(my / CELL_PX).astype(np.int64)
        pts = tuple(np.ascontiguousarray(a.reshape(-1)) for a in (mx, my, cx, cy))
        out = (d.reshape(-1), lv.reshape(-1))      # (views: written in place)
        later = []
        if wait:
            # the cells not at hand built side by side, their water cells fetched side by side first (one after
            # another they were 4-20 s of a fresh place's first graded block: Norwich 2026-10-30)
            need = [(int(kx), int(ky)) for kx, ky in _cells_of(cx, cy) if not self.ready(int(kx), int(ky))]
            if len(need) > 1:
                with ThreadPoolExecutor(min(len(need), FETCH_THREADS), thread_name_prefix="sea-cells") as ex:
                    list(ex.map(lambda k: self._water((mapcells.ZOOM, k[0], k[1])), need))
                    list(ex.map(lambda k: self.land_raster(*k), need))
        for kx, ky in _cells_of(cx, cy):
            if wait:
                r, full = self.land_raster(int(kx), int(ky))
            elif held_only:
                k_ = (int(kx), int(ky))
                with self._lock:
                    hit = self._mem.get(k_)
                    held = hit is not None or k_ in self._land
                    r, full = (hit[0], bool(hit[1])) if hit is not None else (self._land.get(k_), False)
                if not held:
                    known[(cx == kx) & (cy == ky)] = False
                    continue
            elif self.ready(int(kx), int(ky)):
                r, full = self.raster(int(kx), int(ky)), True
            else:
                with self._lock:
                    r = self._land.get((int(kx), int(ky)))
                    if r is not None:
                        self._replay((int(kx), int(ky)))
                if r is None:
                    later.append((int(kx), int(ky)))
                    known[(cx == kx) & (cy == ky)] = False
                    continue
                full = False
            if r is None:
                continue
            if not _lookup(r, pts, int(kx), int(ky), out, not full and floor):
                if not wait:                        # (by the sea: not at hand until its bathymetry is in)
                    if not held_only:
                        later.append((int(kx), int(ky)))
                    known[(cx == kx) & (cy == ky)] = False
                    continue
                r = self.raster(int(kx), int(ky))   # (a point by the sea: its floor waits for the bathymetry)
                if r is None:
                    continue
                _lookup(r, pts, int(kx), int(ky), out, False)
        if later:
            import revisit
            revisit.fault()                 # (left out: nothing built now is kept)
            self.warm(later)
        return (d, lv) if wait else (d, lv, known)

    def depth(self, lat, lon):
        """Floor depth below the water surface at the points (0 on land and away from water)."""
        return self.water(lat, lon)[0]

    def carve(self, lat, lon, z):
        """z (DEM heights at the points) with the beds of the sea, the lakes and the rivers carved in (a
        negative depth: a stream's bank, kept no higher than its level plus that)."""
        d, lv = self.water(lat, lon)
        import fast
        fast.require(564, "terrain water beds")
        heights = np.broadcast_to(np.asarray(z, np.float64), d.shape)
        carved = fast._ef.block_carve(heights.ravel(), d.ravel(), lv.ravel())
        return z if carved is None else carved.reshape(d.shape)

    def lake_at(self, lat, lon, wait=True):
        """The level of the lakes (still water above sea level) at the points: NaN on land, at sea, away
        from water and in rivers (they slope: River objects, riverlines.py, not flat tiles; their beds are
        carved here all the same); wait=False: also in cells not at hand yet, built in the background."""
        d, lv = self.water(lat, lon, wait=wait)[:2]
        return np.where((d > 0) & (np.abs(lv - SEA_E) >= 0.01) & ~self.outline_at(lat, lon), lv, np.nan)

    def outline_at(self, lat, lon):
        """Inside a river outline above sea level (any, flattened or not) at the points; False in cells not
        at hand yet (built in the background)."""
        lat = np.asarray(lat, np.float64)
        lon = np.asarray(lon, np.float64)
        out = np.zeros(lat.shape, bool)
        if lat.size == 0:
            return out
        mx, my = _merc(lat, lon)
        cx = np.floor(mx / CELL_PX).astype(np.int64)
        cy = np.floor(my / CELL_PX).astype(np.int64)
        later = []
        for kx, ky in _cells_of(cx, cy):
            with self._lock:            # (the outlines are the same without the sea's bathymetry: land_raster)
                land = self._land.get((int(kx), int(ky)))
                if land is not None:
                    self._replay((int(kx), int(ky)))
            if land is None and not self.ready(kx, ky):
                later.append((kx, ky))
                continue
            r = land if land is not None else self.raster(kx, ky)
            if r is None:
                continue
            sel = (cx == kx) & (cy == ky)
            ni = np.clip(np.floor(mx[sel] - kx * CELL_PX + 1.0).astype(np.int64), 0, r[2].shape[1] - 1)
            nj = np.clip(np.floor(my[sel] - ky * CELL_PX + 1.0).astype(np.int64), 0, r[2].shape[0] - 1)
            out[sel] = r[2][nj, ni]
        if later:
            self.warm(later)
        return out

    def near(self, lat, lon, radius_m, step_m=250.0):
        """Any sea within radius_m of (lat, lon) (sampled on a step_m grid)."""
        k = int(radius_m // step_m)
        o = np.arange(-k, k + 1) * step_m
        E, N = np.meshgrid(o, o)
        inside = dnp.hypot(E, N) <= radius_m
        la = lat + N[inside] / 111320.0
        lo = lon + E[inside] / (111320.0 * dmath.cos(math.radians(lat)))
        d, lv = self.water(la, lo)
        return bool(((d > 0) & (np.abs(lv - SEA_E) < 0.01)).any())

    def sea_at(self, dem, lat, lon, size, wait=True):
        """Which points of a water tile of `size` m are sea (seatiles.plan): the polygons for the tiles near
        the player, the DEM band for larger tiles (wait=False: also for the cells not at hand yet, which
        are built in the background)."""
        import dem as demmod
        lat = np.asarray(lat, np.float64)
        known = np.zeros(lat.shape, bool)
        if size <= POLY_TILE_MAX:       # the polygons (wait=False: where the cells are at hand; the rest are
            d, lv, known = self.water(lat, lon, wait=False)   # built meanwhile)
            if wait and not known.all():
                d, lv = self.water(lat, lon)
                known[:] = True
            sea = (d > 0) & (np.abs(lv - SEA_E) < 0.01)
            if known.all():
                return sea
        else:
            # (the polygons where their cells are held in memory, as the near tiles there will have it; the DEM band
            # elsewhere: low land the band (SEA_LO..SEA_HI) took for the sea, the Chesapeake Bay Bridge-Tunnel's
            # islands, beaches, looked flooded from afar until the player came near, 2026-12-21)
            d, lv, known = self.water(lat, lon, wait=False, held_only=True)
            sea = (d > 0) & (np.abs(lv - SEA_E) < 0.01)
            if known.all():
                return sea
        z = demmod.zoom_for(float(np.mean(lat)), size / 16.0)
        z = min(max(z, getattr(demmod, "MIN_ZOOM", 0)), demmod.MAX_ZOOM)
        lon = np.asarray(lon, np.float64)
        e = np.asarray(dem.sample(lat[~known], lon[~known], z), np.float64)
        sea[~known] = band_sea(e, lat[~known], lon[~known], cover_of(getattr(self, "md", None)))
        return sea


# Shorelines for the shore sound (the mod's ambience.lua lays the stock "Waves" ribbons along them): the sea's and the
# lakes' edges (not rivers', which have their own sound), lakes under SHORE_MIN_M2 left out (ponds), simplified to
# SHORE_EPS_PX, pieces under SHORE_MIN_LEN_PX dropped; within SHORE_RADIUS_M of the player
SHORE_MIN_M2 = 50000.0
SHORE_EPS_PX = 1.5
SHORE_MIN_LEN_PX = 8.0
SHORE_RADIUS_M = 1500.0
SHORE_KINDS = {1: "lake", 2: "sea"}


def cell_shores(carver, x, y):
    """The shorelines of cell (x, y): [(kind "lake" / "sea", level m, lat (k,), lon (k,))], from its raster
    (earthfast.shore_lines over its own pixels: a line on its edge is the neighbour's)."""
    import fast
    r = carver.raster(x, y)
    if r is None:
        return []
    depth, level, outline = (np.asarray(a) for a in r)     # (all of it: block-stored ones too, _Blocks)
    wet = (depth > 0) & np.isfinite(level) & ~outline
    sea = wet & (np.abs(level - SEA_E) < 0.01)
    kind = np.ascontiguousarray(np.where(sea, 2, np.where(wet, 1, 0)), np.uint8)
    if not kind.any():
        return []
    lat_c = float(_lonlat((x + 0.5) * CELL_PX, (y + 0.5) * CELL_PX)[0])
    min_px = int(SHORE_MIN_M2 / dnp.sq(_px_m(lat_c)))
    fast.require(79, "shore_lines")
    pts, off, wpx, kinds = fast._ef.shore_lines(kind, min_px, SHORE_EPS_PX, SHORE_MIN_LEN_PX, 1, CELL_PX + 1, 1,
                                                CELL_PX + 1)
    out = []
    for k in range(len(kinds)):
        p = pts[off[k]:off[k + 1]]
        la, lo = _lonlat(x * CELL_PX - 1 + p[:, 0], y * CELL_PX - 1 + p[:, 1])     # (corner i: px x*CELL_PX - 1 + i)
        out.append((SHORE_KINDS[int(kinds[k])], float(level[wpx[k, 0], wpx[k, 1]]), la, lo))
    return out


def shore_plan(frame, x, y, carver, radius=SHORE_RADIUS_M):
    """The shorelines within radius of (x, y) in `frame`, from the cells at hand (the others are built in the
    background and come with a later plan): [[key, kind, [[x, y, z], ...]], ...] (z: the water's level), keys naming
    their nodes."""
    import hashlib
    la0, lo0, _ = frame.enu_to_geodetic(x - radius, y - radius, 0.0)
    la1, lo1, _ = frame.enu_to_geodetic(x + radius, y + radius, 0.0)
    try:
        keys = mapcells.cells_for_bbox(float(la0), float(lo0), float(la1), float(lo1), max_cells=64)
    except ValueError:
        return []
    out, later = [], []
    for key in keys:
        cx, cy = int(key.x), int(key.y)
        if not carver.ready(cx, cy):
            later.append((cx, cy))
            continue
        for n, (kind, lv, la, lo) in enumerate(cell_shores(carver, cx, cy)):
            # (east / north at h = 0 as the carved ground's samples, up at the water's level: roads.build_tile)
            e, nn, _ = frame.geodetic_to_enu(la, lo, 0.0)
            z = frame.geodetic_to_enu(la, lo, np.full(len(la), lv))[2]
            nodes = [[round(float(a), 1), round(float(b), 1), round(float(c), 2)] for a, b, c in zip(e, nn, z)]
            h = hashlib.sha1(repr(nodes).encode()).hexdigest()[:8]
            out.append([f"S{cx}_{cy}_{n}_{h}", kind, nodes])
    if later:
        carver.warm(later)
    return out


# The DEM band (SEA_LO..SEA_HI) is the sea where no polygons are at hand (sink, sea_at's larger tiles) but land
# WorldCover calls land: low swamp, woods and towns the DEM puts at 0 m (Cape Canaveral, 2026-12-21: 24-52 % of the
# ground round two reported places in the band, 2-7 % of it the sea; the rest trees, wetland, grass, all drawn as sea
# from afar). Its water (80), bare ground (60: beaches, tidal flats) and no data (0: the open ocean) keep the band's
# answer, so the Wadden Sea's flats and a coast's sand stay the sea's; a Dutch polder's crops and towns in the band
# are land, as its polygons have them near. From WorldCover's overview (maprasters.worldcover_coarse, ~75 m); a read
# that fails leaves the band's answer (short: revisit.fault).
COVER_ON = os.environ.get("BNE_SEA_COVER", "on") != "off"
COVER_LAND = (10, 20, 30, 40, 50, 90, 95)      # tree, shrub, grass, crop, built-up, wetland, mangroves
SINK_RULE = "cover1" if COVER_ON else "band"    # (the far tiles' key: blockworker._far_key)


def cover_of(md):
    """The coarse land cover function (lat, lon) -> classes of md's rasters, or None (off, no map data)."""
    if not COVER_ON or md is None:
        return None
    r = getattr(md, "rasters", None)
    return getattr(r, "worldcover_coarse", None)


def band_sea(e, lat=None, lon=None, cover=None):
    """Which DEM heights e are the sea by the band (SEA_LO..SEA_HI), less the points (lat, lon) cover says are land."""
    e = np.asarray(e, np.float64)
    band = (e >= SEA_LO) & (e <= SEA_HI)
    if cover is None or lat is None or not band.any():
        return band
    la = np.broadcast_to(np.asarray(lat, np.float64), e.shape)
    lo = np.broadcast_to(np.asarray(lon, np.float64), e.shape)
    try:
        cls = np.asarray(cover(la[band], lo[band]))
    except Exception as ex:             # (the cover unknown: the band's answer, not kept)
        import revisit
        revisit.fault()
        log.debug("sea band: land cover: %s: %s", type(ex).__name__, ex)
        return band
    out = band.copy()
    out[band] = ~np.isin(cls, COVER_LAND)
    return out


def sink(e, lat=None, lon=None, cover=None):
    """Far-tile elevations with the DEM's sea (SEA_LO..SEA_HI m, band_sea: less what cover calls land) sunk SINK_M
    below the surface, so the far tiles never show through the mod's water tiles (levels without the carved
    polygons)."""
    e = np.asarray(e, np.float64)
    return np.where(band_sea(e, lat, lon, cover), np.minimum(e, SEA_E - SINK_M), e)


class SeaDem:
    """A dem.Dem-like sampler with the sea floor carved in and the man-made islands lifted (carver: seaislands.apply)
    or, for the far levels without map data (carver None), the DEM's sea sunk (sink)."""

    def __init__(self, dem, carver=None, cover=None):
        self.dem, self.carver, self.cover = dem, carver, cover      # (cover: sink's, cover_of)

    def sample(self, lat, lon, zoom, progress=None):
        z = self.dem.sample(lat, lon, zoom, progress) if progress is not None else self.dem.sample(lat, lon, zoom)
        if self.carver is None:
            return sink(z, lat, lon, self.cover)
        # (carved, the man-made islands the DEM left at the sea's level lifted, as the near ground is: blockworker.ground;
        # without them the far tiles showed the Chesapeake Bay Bridge-Tunnel's islands at 0 m under buildings standing
        # on the near ground's 5 m until the near blocks came, 2026-12-22)
        import seaislands
        return seaislands.apply(self.carver, lat, lon, self.carver.carve(lat, lon, z))

    def __getattr__(self, name):
        return getattr(self.dem, name)
