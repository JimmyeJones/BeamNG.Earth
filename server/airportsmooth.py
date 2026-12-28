"""The ground round an airport smoothed before its runways are graded in (airportgrade.AirportGrader).

An aerodrome is graded flat in life: its aprons and taxiways are paved on a few gentle grades, not on the DEM's
ripples (a lidar or photogrammetry DEM keeps hangars, parked aircraft, trees and its own noise as humps of a few
metres: Los Angeles' and Brisbane's aprons rolled under a car, 2026-11-15). Each runway group's zone (FLAT_K of its
longest runway past any runway's pavement, FLAT_MIN_M..FLAT_MAX_M, then a RAMP_M ramp back to the DEM) takes a
low-passed copy of the DEM: sampled on a GRID_M grid of its own frame (the group's first runway's), box-blurred
three times to about SIGMA_M (a Gaussian), read back bilinearly. Only the airfield's own level is averaged and only it
is changed: ground more than LEVEL_FULL_M..LEVEL_NONE_M above or below every runway beside it (the bank an airfield
ends on, a valley, a hill) keeps the DEM and weighs nothing in the blur. An airfield on a plateau took its banks into
its mean: both of Roanoke's runways were sunk 1.3 to 10.7 m under their own ground, by different amounts where they
cross, and the service roads (planned on the DEM) stood out of the airfield as mounds (#221). The runways' own plans
are fitted on the DEM (airportgrade), their strips blend into the smoothed ground. Points outside every zone keep the DEM
bit for bit. Pure, deterministic: one grid a group, whoever asks first (as the plans)."""
import numpy as np

import dnp
import runwaygeom

GRID_M = 25.0                   # m: the smoothed grid's spacing
SIGMA_M = 50.0                  # m: about the blur's Gaussian sigma (three box passes): a hangar's hump goes, the
#                                 airfield's own long crests and dips stay (at 120 a runway's crest lost 2 m, #221)
LEVEL_FULL_M, LEVEL_NONE_M = 4.0, 8.0       # m off the level of the runway beside it: the airfield's own ground up to
#                                 the first (a hangar in the DEM too), none of it from the second on
FLAT_K = 0.25                   # the full zone: this x the longest runway past any runway's pavement ...
FLAT_MIN_M, FLAT_MAX_M = 150.0, 700.0       # ... within these (a farm strip's yard to a hub's terminal aprons)
RAMP_M = 250.0                  # m: then back to the DEM over this
# The grid's cells at most (#1588 Codex r1 #10): about five times the largest real group's (83k, 2026-12), ~3 MB for z and
# ~30 MB at the build's peak; an 11.9 km runway (airports.MAX_LENGTH_M) at 45 degrees needs ~250k. Checked before any
# array is made: a group over it gets no surface (its strips only, airportgrade).
MAX_GRID_CELLS = 400_000


class GridTooLarge(ValueError):
    """A group's smoothing grid over MAX_GRID_CELLS (or not finite): no surface for it."""


def full_m(geoms):
    """The full zone of a runway group (runwaygeom.Geometry list): FLAT_K x its longest runway, FLAT_MIN_M..FLAT_MAX_M."""
    return min(max(FLAT_K * max(g.length for g in geoms), FLAT_MIN_M), FLAT_MAX_M)


def reach_m(geoms):
    """How far past any runway's pavement the group's smoothing changes the ground (the weight is 0 from here on): what
    finds a map cell's groups (airports.AirportDB.groups_in_cell), so a point's height never depends on its batch."""
    return full_m(geoms) + RAMP_M


def _box(a, r, axis):
    """a box-blurred along axis by a window of 2 r + 1 cells (edges held)."""
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
    n = a.shape[axis]
    hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lo = np.take(c, np.arange(0, n), axis=axis)
    return (hi - lo) / (2 * r + 1)


class Surface:
    """The smoothed ground of one runway group (see the module docstring). sample(lat, lon) -> the DEM."""

    def __init__(self, group, sample):
        self.geoms = [runwaygeom.geometry(r) for r in sorted(group, key=lambda r: r.id)]
        self.full = full_m(self.geoms)
        reach = reach_m(self.geoms) + 2.0 * SIGMA_M
        self.frame = self.geoms[0].frame
        corners = []
        for g in self.geoms:
            s = np.array([-reach, g.length + reach, -reach, g.length + reach])
            t = np.array([-g.paved_half - reach, -g.paved_half - reach, g.paved_half + reach, g.paved_half + reach])
            la, lo = g.latlon(s, t)
            e, n, _ = self.frame.geodetic_to_enu(la, lo, 0.0)
            corners.append(np.stack([np.asarray(e, np.float64), np.asarray(n, np.float64)], 1))
        c = np.concatenate(corners)
        if not np.isfinite(c).all():
            raise GridTooLarge(f"{self.geoms[0].key}: a corner not finite")
        self.e0 = float(np.floor(c[:, 0].min() / GRID_M) * GRID_M)
        self.n0 = float(np.floor(c[:, 1].min() / GRID_M) * GRID_M)
        fx, fy = (float(c[:, 0].max()) - self.e0) / GRID_M, (float(c[:, 1].max()) - self.n0) / GRID_M
        if not (fx + 1.0) * (fy + 1.0) <= MAX_GRID_CELLS:      # (floats first: a 940 km row overflows nothing here)
            raise GridTooLarge(f"{self.geoms[0].key}: {fx:.0f} x {fy:.0f} cells")
        nx = int(np.ceil(fx)) + 1
        ny = int(np.ceil(fy)) + 1
        if nx * ny > MAX_GRID_CELLS:
            raise GridTooLarge(f"{self.geoms[0].key}: {nx} x {ny} cells")
        ee, nn = np.meshgrid(self.e0 + GRID_M * np.arange(nx), self.n0 + GRID_M * np.arange(ny))
        la, lo, _ = self.frame.enu_to_geodetic(ee.ravel(), nn.ravel(), np.zeros(ee.size))
        z = np.asarray(sample(np.asarray(la, np.float64), np.asarray(lo, np.float64)), np.float64).reshape(ny, nx)
        fin = np.isfinite(z)                # (the fill: the median of the finite samples; nanmedian counted inf)
        z = np.where(fin, z, float(np.median(z[fin])) if fin.any() else 0.0)
        r = max(1, int(round(SIGMA_M / GRID_M)))
        u = self._level(np.asarray(la, np.float64), np.asarray(lo, np.float64), z.ravel(), sample, r).reshape(ny, nx)
        m, w = (z - float(z[0, 0])) * u, u              # (from one cell's height: the cumulative sums stay small)
        for _ in range(3):
            m, w = _box(_box(m, r, 1), r, 0), _box(_box(w, r, 1), r, 0)
        # (two arrays kept: ny x nx float64, resident while the grader keeps the group, airportgrade._plans: the
        # process's life, ~0.8 MB for a 3 km diagonal group, 6.4 MB at MAX_GRID_CELLS; Codex r5 P3)
        self.z = np.where(u > 0.0, m / np.maximum(w, 1e-6) + float(z[0, 0]), z)
        self.level = u

    def _level(self, la, lo, z, sample, r):
        """How much of the ground z at la/lo is the airfield's own: 1 within LEVEL_FULL_M of the level of a runway beside
        it (its centreline's ground, blurred along it as the grid is), 0 from LEVEL_NONE_M off every runway's."""
        off = None
        for g in self.geoms:
            n = max(2, int(np.ceil(g.length / GRID_M)) + 1)
            s = np.linspace(0.0, g.length, n)
            a, o = g.latlon(s, np.zeros(n))
            c = np.asarray(sample(np.asarray(a, np.float64), np.asarray(o, np.float64)), np.float64)
            fin = np.isfinite(c)
            if not fin.any():
                continue
            c = np.where(fin, c, float(np.median(c[fin])))
            for _ in range(3):
                c = _box(c, r, 0)
            d = np.abs(z - dnp.interp(np.clip(g.st(la, lo)[0], 0.0, g.length), s, c))
            off = d if off is None else np.minimum(off, d)
        if off is None:
            return np.zeros(z.shape)
        w = np.clip((LEVEL_NONE_M - off) / (LEVEL_NONE_M - LEVEL_FULL_M), 0.0, 1.0)
        return w * w * (3.0 - 2.0 * w)

    def weight(self, lat, lon):
        """The smoothed ground's share at lat/lon: 1 in the zone, ramping to 0 RAMP_M past it."""
        d = None
        for g in self.geoms:
            s, t = g.st(lat, lon)
            ds = np.maximum(np.maximum(-s, s - g.length), 0.0)
            dt = np.maximum(np.abs(t) - g.paved_half, 0.0)
            dd = dnp.hypot(ds, dt)
            d = dd if d is None else np.minimum(d, dd)
        w = np.clip((self.full + RAMP_M - d) / RAMP_M, 0.0, 1.0)
        return w * w * (3.0 - 2.0 * w)

    def ground(self, lat, lon):
        """(the smoothed ground, the airfield's share: _level) at lat/lon, bilinear in the grid."""
        e, n, _ = self.frame.geodetic_to_enu(lat, lon, 0.0)
        x = (np.asarray(e, np.float64) - self.e0) / GRID_M
        y = (np.asarray(n, np.float64) - self.n0) / GRID_M
        ny, nx = self.z.shape
        x = np.clip(x, 0.0, nx - 1.000001)
        y = np.clip(y, 0.0, ny - 1.000001)
        i, j = np.floor(y).astype(np.int64), np.floor(x).astype(np.int64)
        fy, fx = y - i, x - j
        return tuple(z[i, j] * (1 - fx) * (1 - fy) + z[i, j + 1] * fx * (1 - fy)
                     + z[i + 1, j] * (1 - fx) * fy + z[i + 1, j + 1] * fx * fy for z in (self.z, self.level))

    def apply(self, lat, lon, z):
        """z with the zone's ground smoothed in; z itself (bit for bit) where the weight is 0."""
        lat = np.asarray(lat, np.float64)
        lon = np.asarray(lon, np.float64)
        z = np.asarray(z, np.float64)
        w = self.weight(lat.ravel(), lon.ravel()).reshape(lat.shape)
        on = w > 0.0
        if not on.any():
            return z
        out = z.copy()
        zs, u = self.ground(lat[on], lon[on])
        out[on] = z[on] + w[on] * u * (zs - z[on])
        return out
