"""Build server/data/nad83_us.bin: the US's share of each cell of a 0.02-degree grid along the US-Canada border
(lat 41.0-49.5, lon -126.0 to -66.5), for dem.nad83_points (the US's lidar is NAD83, Canada's in Mapterhorn WGS84).

usage: python tools/build_nad83_us.py <country_bands.bin> [out]

Each cell is read at 4 x 4 points with the Overture territories' band file (countrybounds.BandIndex: territorial
waters included, so the Great Lakes are split along the border). A cell's share is its US points over its US and
Canadian ones; a cell with neither (open sea) takes its neighbours' (grown out until every cell has one), so the share
falls 1 -> 0 across the border and the coast. Stored as uint8 (255: all US), zlib-compressed after a fixed header.
"""
import os
import struct
import sys
import zlib

try:        # (first: numpy's AVX-512 kernels held back before anything imports numpy, tools/npyfirst.py)
    import npyfirst  # noqa: E402,F401
except ImportError:     # (loaded by its path into another process, a test: that process's entry point guards)
    pass
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))

LAT0, LAT1, LON0, LON1, STEP = 41.0, 49.5, -126.0, -66.5, 0.02
SUB = 4
MAGIC = b"BNNAD83\x01"


def build(bands):
    import countrybounds
    idx = countrybounds.BandIndex(bands)
    rows = int(round((LAT1 - LAT0) / STEP))
    cols = int(round((LON1 - LON0) / STEP))
    us = np.zeros((rows, cols), np.int32)
    ca = np.zeros((rows, cols), np.int32)
    off = (np.arange(SUB) + 0.5) / SUB * STEP
    codes = idx.codes
    us_i = [i for i, c in enumerate(codes) if c == "US"]
    ca_i = [i for i, c in enumerate(codes) if c == "CA"]
    import fast
    for r in range(rows):
        la = LAT0 + r * STEP + off
        lo = LON0 + np.arange(cols)[:, None] * STEP + off[None, :]
        LA = np.broadcast_to(la[None, :, None], (cols, SUB, SUB)).ravel()
        LO = np.broadcast_to(lo[:, None, :], (cols, SUB, SUB)).ravel()
        ix = np.asarray(fast._ef.country_index(idx.path, np.ascontiguousarray(LA), np.ascontiguousarray(LO)))
        ix = ix.reshape(cols, SUB * SUB)
        us[r] = np.isin(ix, us_i).sum(1)
        ca[r] = np.isin(ix, ca_i).sum(1)
    n = us + ca
    share = np.where(n > 0, us / np.maximum(n, 1), np.nan)
    while np.isnan(share).any():          # open sea: its neighbours' share, grown out
        p = np.pad(share, 1, constant_values=np.nan)
        nb = np.stack([p[1:-1, :-2], p[1:-1, 2:], p[:-2, 1:-1], p[2:, 1:-1]])
        fill = np.nanmean(np.where(np.isnan(nb), np.nan, nb), axis=0) if (~np.isnan(nb)).any() else nb[0]
        share = np.where(np.isnan(share), fill, share)
    return np.round(share * 255.0).astype(np.uint8)


def main():
    bands = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "server", "data", "nad83_us.bin")
    g = build(bands)
    head = MAGIC + struct.pack("<5d2i", LAT0, LAT1, LON0, LON1, STEP, *g.shape)
    with open(out, "wb") as f:
        f.write(head + zlib.compress(g.tobytes(), 9))
    print(out, g.shape, "US cells", int((g == 255).sum()), "CA", int((g == 0).sum()), "mixed", int(((g > 0) & (g < 255)).sum()),
          "bytes", os.path.getsize(out))


if __name__ == "__main__":
    main()
