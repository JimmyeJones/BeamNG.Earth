//! grading.snap_junctions: a side road's end at a junction takes the height of the road it joins, eased in along the
//! side road (each road is smoothed on its own: a side road met the main road up to a metre off), and (coarse: the
//! BNE_COARSE_EASE crossings, GitHub #414) a road running over a higher-ranked road's carriageway away from its ends
//! takes that road's height there. Higher ranks first: a lower road meets its neighbour's already adjusted height.
//! The numpy version's numbers (its pairwise sums, first minimum, operation order), bit for bit.
use crate::dm::Dm;

use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1, PyReadonlyArray2};
use pyo3::prelude::*;

/// numpy's sum of a float64 array (pairwise: blocks of 8 accumulators up to 128 values, halves above).
pub(crate) fn np_sum(a: &[f64]) -> f64 {
    fn pw(a: &[f64]) -> f64 {
        let n = a.len();
        if n < 8 {
            let mut r = 0.0;
            for &x in a {
                r += x;
            }
            r
        } else if n <= 128 {
            let mut r = [a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]];
            let mut i = 8;
            while i < n - (n % 8) {
                for j in 0..8 {
                    r[j] += a[i + j];
                }
                i += 8;
            }
            let mut res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
            while i < n {
                res += a[i];
                i += 1;
            }
            res
        } else {
            let mut n2 = n / 2;
            n2 -= n2 % 8;
            pw(&a[..n2]) + pw(&a[n2..])
        }
    }
    0.0 + pw(a)
}

/// The eased weight of the change at u (0 at the end, 1 TAPER away): 0.5 (1 + cos(pi u)) below 1, else 0.
fn ease(u: f64) -> f64 {
    if u < 1.0 {
        0.5 * (1.0 + (std::f64::consts::PI * u.clamp(0.0, 1.0)).dcos())
    } else {
        0.0
    }
}

/// (distance, height, arc position from the nearer end) of the point of polyline xy / z nearest (x, y)
/// (grading._nearest_on).
fn nearest_on(xy: &[[f64; 2]], z: &[f64], x: f64, y: f64) -> (f64, f64, f64) {
    let m = xy.len() - 1;
    let mut seg = Vec::with_capacity(m);
    let (mut bi, mut bd, mut bt) = (0usize, f64::INFINITY, 0.0);
    for i in 0..m {
        let (a, b) = (xy[i], xy[i + 1]);
        let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
        let ll = (0.0 + dx * dx + dy * dy).max(1e-12);
        let t = (((x - a[0]) * dx + (y - a[1]) * dy) / ll).clamp(0.0, 1.0);
        let (qx, qy) = (a[0] + dx * t, a[1] + dy * t);
        let d = (qx - x).dhypot(qy - y);
        if d < bd || (i == 0 && d.is_nan()) {
            bi = i;
            bd = d;
            bt = t;
        }
        seg.push(ll.sqrt());
    }
    let s = np_sum(&seg[..bi]) + seg[bi] * bt;
    (bd, z[bi] + (z[bi + 1] - z[bi]) * bt, s.min(np_sum(&seg) - s))
}

/// New heights for the plans' vertices. xy (n, 2), z (n): every plan's vertices one after another, plan j's from
/// off[j] to off[j + 1]; rank: its road rank; half: its carriageway's half width; abut (plans, 2): an end that is a
/// bridge abutment (left as it is); bbox (plans, 4): its x0, y0, x1, y1. reach, end_m, taper, max_m: grading's
/// JUNCTION_* constants; coarse: the crossings too (COARSE_EASE_ON). Returns (z, changed per plan). Pure.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn snap_junctions<'py>(
    py: Python<'py>,
    xy: PyReadonlyArray2<'py, f64>,
    z: PyReadonlyArray1<'py, f64>,
    off: PyReadonlyArray1<'py, i64>,
    rank: PyReadonlyArray1<'py, i64>,
    half: PyReadonlyArray1<'py, f64>,
    abut: PyReadonlyArray2<'py, u8>,
    bbox: PyReadonlyArray2<'py, f64>,
    reach: f64,
    end_m: f64,
    taper_m: f64,
    max_m: f64,
    coarse: bool,
) -> PyResult<(Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<u8>>)> {
    let xa = xy.as_array();
    let n = xa.nrows();
    let pts: Vec<[f64; 2]> = (0..n).map(|i| [xa[[i, 0]], xa[[i, 1]]]).collect();
    let mut zz: Vec<f64> = z.as_array().to_vec();
    let off: Vec<usize> = off.as_array().iter().map(|&v| v.max(0) as usize).collect();
    let rank: Vec<i64> = rank.as_array().to_vec();
    let half: Vec<f64> = half.as_array().to_vec();
    let ab = abut.as_array();
    let bb = bbox.as_array();
    let np = rank.len();
    if off.len() != np + 1 || zz.len() != n || half.len() != np || ab.nrows() != np || bb.nrows() != np
        || off[np] > n
    {
        return Err(pyo3::exceptions::PyValueError::new_err("snap_junctions: array sizes differ"));
    }
    let boxes: Vec<[f64; 4]> = (0..np).map(|k| [bb[[k, 0]], bb[[k, 1]], bb[[k, 2]], bb[[k, 3]]]).collect();
    let mut order: Vec<usize> = (0..np).collect();
    order.sort_by_key(|&j| -rank[j]); // (stable, as Python's sorted)
    let mut changed = vec![0u8; np];
    for &j in &order {
        let (o0, o1) = (off[j], off[j + 1]);
        let len = o1 - o0;
        if len < 2 {
            continue;
        }
        let p = &pts[o0..o1];
        let mut s = vec![0.0; len];
        for i in 1..len {
            s[i] = s[i - 1] + (p[i][0] - p[i - 1][0]).dhypot(p[i][1] - p[i - 1][1]);
        }
        let length = s[len - 1];
        let mut dz = vec![0.0; len];
        for end in 0..2 {
            if ab[[j, end]] != 0 {
                continue; // a bridge abutment's end: the deck's height
            }
            let e = if end == 0 { 0 } else { len - 1 };
            let (x, y) = (p[e][0], p[e][1]);
            let mut best: Option<(f64, f64)> = None;
            for k in 0..np {
                let b = boxes[k];
                if k == j || rank[k] < rank[j] || !(b[0] <= x && x <= b[2] && b[1] <= y && y <= b[3]) {
                    continue;
                }
                let (q0, q1) = (off[k], off[k + 1]);
                if q1 - q0 < 2 {
                    continue; // (numpy: an empty argmin raised; plans have 2 points or more)
                }
                let (dist, zq, from_end) = nearest_on(&pts[q0..q1], &zz[q0..q1], x, y);
                if dist > half[k] + reach {
                    continue;
                }
                if rank[k] == rank[j] && from_end < end_m {
                    continue; // the same class end to end: a road's continuation, not a junction
                }
                if best.map_or(true, |bst| dist < bst.0) {
                    best = Some((dist, zq));
                }
            }
            let Some((_, zq)) = best else { continue };
            let delta = zq - zz[o0 + e];
            if delta.abs() > max_m {
                continue; // a ramp up to an overpass, or bad data: as it was
            }
            let taper = taper_m.min(0.5 * length).max(1e-6);
            for i in 0..len {
                let u = (if end == 0 { s[i] } else { length - s[i] }) / taper;
                dz[i] += delta * ease(u);
            }
        }
        if coarse {
            let pb = boxes[j];
            for k in 0..np {
                let b = boxes[k];
                if !(rank[k] > rank[j] && b[0] <= pb[2] && b[2] >= pb[0] && b[1] <= pb[3] && b[3] >= pb[1]) {
                    continue;
                }
                let (q0, q1) = (off[k], off[k + 1]);
                if q1 - q0 < 2 {
                    continue;
                }
                let q = &pts[q0..q1];
                let qz = &zz[q0..q1];
                let inner: Vec<usize> = (0..len).filter(|&i| s[i] > end_m && s[i] < length - end_m).collect();
                if inner.is_empty() {
                    continue;
                }
                // per inner point: its nearest segment of the other road (first minimum), and the nearest hit overall
                let mut pick: Option<(f64, usize, usize, f64)> = None; // (dmin, h, segment, t)
                for (h, &i) in inner.iter().enumerate() {
                    let (px, py) = (p[i][0], p[i][1]);
                    let (mut sd, mut ss, mut st) = (f64::INFINITY, 0usize, 0.0);
                    for g in 0..q.len() - 1 {
                        let (a, bq) = (q[g], q[g + 1]);
                        let (dx, dy) = (bq[0] - a[0], bq[1] - a[1]);
                        let ll = (0.0 + dx * dx + dy * dy).max(1e-12);
                        let t = (((px - a[0]) * dx + (py - a[1]) * dy) / ll).clamp(0.0, 1.0);
                        let d = (a[0] + t * dx - px).dhypot(a[1] + t * dy - py);
                        if d < sd || (g == 0 && d.is_nan()) {
                            sd = d;
                            ss = g;
                            st = t;
                        }
                    }
                    if sd <= half[k] && pick.map_or(true, |pk| sd < pk.0) {
                        pick = Some((sd, h, ss, st));
                    }
                }
                let Some((_, h, sg, t)) = pick else { continue };
                let i_ = inner[h];
                let zq = qz[sg] + (qz[sg + 1] - qz[sg]) * t;
                let delta = zq - (zz[o0 + i_] + dz[i_]);
                if delta.abs() > max_m || delta.abs() < 0.05 {
                    continue;
                }
                let taper = taper_m.min(0.5 * length).max(1e-6);
                for i in 0..len {
                    dz[i] += delta * ease((s[i] - s[i_]).abs() / taper);
                }
            }
        }
        if dz.iter().any(|&v| v != 0.0) {
            for i in 0..len {
                zz[o0 + i] += dz[i];
            }
            changed[j] = 1;
        }
    }
    Ok((zz.into_pyarray(py), changed.into_pyarray(py)))
}

/// (distance, height) of the nearest point of polyline xy / z to (x, y) (grading's old _nearest_on_line): numpy's
/// argmin (the first NaN, else the first minimum), its operation order.
fn nearest_on_line(xy: &[[f64; 2]], z: &[f64], x: f64, y: f64) -> (f64, f64) {
    let (mut bi, mut bd, mut bt) = (0usize, f64::INFINITY, 0.0);
    for i in 0..xy.len() - 1 {
        let (a, b) = (xy[i], xy[i + 1]);
        let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
        let ll = (dx * dx + dy * dy).max(1e-12);
        let t = (((x - a[0]) * dx + (y - a[1]) * dy) / ll).clamp(0.0, 1.0);
        let d = (a[0] + t * dx - x).dhypot(a[1] + t * dy - y);
        if d.is_nan() {
            (bi, bd, bt) = (i, d, t);
            break;
        }
        if i == 0 || d < bd {
            (bi, bd, bt) = (i, d, t);
        }
    }
    (bd, z[bi] + bt * (z[bi + 1] - z[bi]))
}

/// grading._hold_junction_corridors: a side road's end the snap changed (changed: per plan) holds the joined road's
/// height, at the nearest point of it, across its carriageway + pad_m, then returns to its own profile at most grade
/// steep. The arrays as snap_junctions'; reach: JUNCTION_REACH_M. Returns (z, held per plan: its heights replaced).
/// radius per plan (JUNCTION_HOLD_R_M on a street; 0: the linear ramp alone), catch (JUNCTION_HOLD_CATCH): the ramp's start rounded, from
/// the level hold into the ramp's (and the profile's) heights on the shortest span that bends no tighter than radius m
/// and is at most catch steeper than the ramp; none in the road's first half: the ramp as it was. The ramp started at
/// full grade off the level: a 0.2 m sag (~35 m in radius) where a steep street meets a T in Shockoe Bottom, Richmond
/// (2026-12-20).
/// The Python version's numbers (its operation order, numpy's argmin), bit for bit (radius 0). Pure.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn hold_junction_corridors<'py>(
    py: Python<'py>,
    xy: PyReadonlyArray2<'py, f64>,
    z: PyReadonlyArray1<'py, f64>,
    off: PyReadonlyArray1<'py, i64>,
    rank: PyReadonlyArray1<'py, i64>,
    half: PyReadonlyArray1<'py, f64>,
    abut: PyReadonlyArray2<'py, u8>,
    bbox: PyReadonlyArray2<'py, f64>,
    changed: PyReadonlyArray1<'py, u8>,
    reach: f64,
    pad_m: f64,
    grade: f64,
    radius: PyReadonlyArray1<'py, f64>,
    catch: f64,
) -> PyResult<(Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<u8>>)> {
    let xa = xy.as_array();
    let n = xa.nrows();
    let pts: Vec<[f64; 2]> = (0..n).map(|i| [xa[[i, 0]], xa[[i, 1]]]).collect();
    let mut zz: Vec<f64> = z.as_array().to_vec();
    let off: Vec<usize> = off.as_array().iter().map(|&v| v.max(0) as usize).collect();
    let rank: Vec<i64> = rank.as_array().to_vec();
    let half: Vec<f64> = half.as_array().to_vec();
    let ch: Vec<u8> = changed.as_array().to_vec();
    let rad: Vec<f64> = radius.as_array().to_vec();
    let ab = abut.as_array();
    let bb = bbox.as_array();
    let np = rank.len();
    if off.len() != np + 1 || zz.len() != n || half.len() != np || ab.nrows() != np || bb.nrows() != np
        || ch.len() != np || rad.len() != np || off[np] > n || (0..np).any(|j| off[j] > off[j + 1])
    {
        return Err(pyo3::exceptions::PyValueError::new_err("hold_junction_corridors: array sizes differ"));
    }
    let boxes: Vec<[f64; 4]> = (0..np).map(|k| [bb[[k, 0]], bb[[k, 1]], bb[[k, 2]], bb[[k, 3]]]).collect();
    let mut held_by = vec![0u8; np];
    let mut ends: Vec<(usize, usize)> = Vec::new();
    for j in 0..np {
        if ch[j] != 0 && off[j + 1] - off[j] >= 4 {
            for e in 0..2 {
                if ab[[j, e]] == 0 {
                    ends.push((j, e));
                }
            }
        }
    }
    ends.sort_by_key(|&(j, _)| -rank[j]); // (stable, as Python's sort: the higher ranks first)
    for &(j, e) in &ends {
        let (o0, o1) = (off[j], off[j + 1]);
        let len = o1 - o0;
        let p = &pts[o0..o1];
        let mut s = vec![0.0; len];
        for i in 1..len {
            s[i] = s[i - 1] + (p[i][0] - p[i - 1][0]).dhypot(p[i][1] - p[i - 1][1]);
        }
        let length = s[len - 1];
        let vi = |t: usize| if e == 0 { t } else { len - 1 - t }; // the road's vertices from this end
        let sj = |t: usize| if e == 0 { s[t] } else { length - s[len - 1 - t] };
        let (x0, y0) = (p[vi(0)][0], p[vi(0)][1]);
        let mut best: Option<(f64, usize, f64)> = None;
        for k in 0..np {
            let b = boxes[k];
            if !(b[0] <= x0 && x0 <= b[2] && b[1] <= y0 && y0 <= b[3] && rank[k] > rank[j]) {
                continue;
            }
            let (q0, q1) = (off[k], off[k + 1]);
            if q1 - q0 < 2 {
                continue;
            }
            let (d, zq) = nearest_on_line(&pts[q0..q1], &zz[q0..q1], x0, y0);
            if d <= half[k] + reach && best.map_or(true, |bs| d < bs.0) {
                best = Some((d, k, zq));
            }
        }
        let Some((_, k, zq0)) = best else { continue };
        let hold = half[k] + pad_m;
        if length < 3.0 * hold || (zz[o0 + vi(0)] - zq0).abs() > 1e-6 {
            continue; // short, or the snap left this end as it was
        }
        let (q0, q1) = (off[k], off[k + 1]);
        let mut held: Vec<f64> = Vec::new();
        for t in 0..len {
            if sj(t) > hold {
                break;
            }
            let i = vi(t);
            let (d, zq) = nearest_on_line(&pts[q0..q1], &zz[q0..q1], p[i][0], p[i][1]);
            if d > hold {
                break;
            }
            held.push(zq);
        }
        let h = held.len();
        if h < 2 {
            continue;
        }
        let zj = &zz[o0..o1];
        let mut out = zj.to_vec();
        for (t, &v) in held.iter().enumerate() {
            out[vi(t)] = v;
        }
        let mut prev = held[h - 1];
        let mut met = false;
        for t in h..len {
            if sj(t) > 0.5 * length {
                break; // (it does not meet its profile in its first half: as it was)
            }
            let i = vi(t);
            let lim = grade * (sj(t) - sj(t - 1));
            let dz = zj[i] - prev;
            if dz.abs() <= lim {
                met = true; // met it: the rest is the snap's own
                break;
            }
            prev += if dz > 0.0 { lim } else { -lim };
            out[i] = prev;
        }
        let radius = rad[j];
        if met && radius > 0.0 {
            // the ramp's start rounded: from the level hold into the ramp's heights (and on into the profile's) with a
            // C1 weight over the shortest span (to a vertex, in the road's first half) that bends no tighter than
            // radius at the hold's edge, nowhere tighter than the ramp itself already does further on, and is nowhere
            // more than catch steeper than the ramp there (catching up from level needs some)
            let ss: Vec<f64> = (0..len).map(|t| sj(t)).collect();
            let lin: Vec<f64> = (0..len).map(|t| out[vi(t)]).collect();
            let curv = |z: &[f64], a: usize, b: usize| -> (Vec<f64>, Vec<f64>) {
                let sl: Vec<f64> = (a..b).map(|m| (z[m + 1] - z[m]) / (ss[m + 1] - ss[m]).max(1e-9)).collect();
                let k: Vec<f64> = (1..sl.len())
                    .map(|m| (sl[m] - sl[m - 1]).abs() / (0.5 * (ss[a + m + 1] - ss[a + m - 1])).max(1e-9))
                    .collect();
                (sl, k)
            };
            let (z_e, s_e) = (held[h - 1], ss[h - 1]);
            let mut cand = lin.clone();
            'span: for t in h..len {
                if ss[t] > 0.5 * length {
                    break;
                }
                let ll = ss[t] - s_e;
                if ll <= 1e-6 {
                    continue;
                }
                let b = (t + 1).min(len - 1);
                for &a in &[0.5f64, 0.25] {
                    let c = 1.0 / (1.0 - a);
                    for u_i in h..=t {
                        let u = (ss[u_i] - s_e) / ll;
                        let w = if u < a {
                            c * u * u / (2.0 * a)
                        } else if u > 1.0 - a {
                            1.0 - c * (1.0 - u) * (1.0 - u) / (2.0 * a)
                        } else {
                            c * (u - 0.5 * a)
                        };
                        cand[u_i] = z_e + w * (lin[u_i] - z_e);
                    }
                    let (sl, kk) = curv(&cand, h - 2, b);
                    let (tsl, tk) = curv(&lin, h - 2, b);
                    let ok_k = kk.iter().enumerate().all(|(m, &v)| {
                        let allow = if m < 2 { 1.0 / radius } else { tk[m].max(1.0 / radius) };
                        v <= allow + 1e-9
                    });
                    let ok_g = sl.iter().zip(tsl.iter()).all(|(&g1, &g0)| g1.abs() <= grade.max(g0.abs()) + catch + 1e-9);
                    if ok_k && ok_g {
                        for u_i in h..=t {
                            out[vi(u_i)] = cand[u_i];
                        }
                        break 'span;
                    }
                }
                cand[h..=t].copy_from_slice(&lin[h..=t]);
            }
        }
        if met {
            zz[o0..o1].copy_from_slice(&out);
            held_by[j] = 1;
        }
    }
    Ok((zz.into_pyarray(py), held_by.into_pyarray(py)))
}

/// (distance, height, unit direction) of the nearest point of polyline q / qz to (x, y): the first nearest segment
/// (numpy argmin), its height linear along it.
fn seg_near_dir(q: &[[f64; 2]], qz: &[f64], x: f64, y: f64) -> (f64, f64, [f64; 2]) {
    let (mut bd, mut bz, mut bu) = (f64::INFINITY, f64::NAN, [0.0, 0.0]);
    for g in 0..q.len() - 1 {
        let (a, b) = (q[g], q[g + 1]);
        let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
        let ll = (dx * dx + dy * dy).max(1e-12);
        let t = (((x - a[0]) * dx + (y - a[1]) * dy) / ll).clamp(0.0, 1.0);
        let d = (a[0] + t * dx - x).dhypot(a[1] + t * dy - y);
        if g == 0 || d < bd {
            let l = ll.sqrt();
            bd = d;
            bz = qz[g] + t * (qz[g + 1] - qz[g]);
            bu = [dx / l, dy / l];
        }
    }
    (bd, bz, bu)
}

/// Per vertex of p: seg_near_dir against q, for the vertices within r of q's box (the others infinitely far: every
/// decision here asks for a distance of r or less).
fn near_all(p: &[[f64; 2]], q: &[[f64; 2]], qz: &[f64], r: f64) -> (Vec<f64>, Vec<f64>, Vec<[f64; 2]>) {
    let n = p.len();
    let (mut lo, mut hi) = ([f64::INFINITY; 2], [f64::NEG_INFINITY; 2]);
    for v in q {
        for a in 0..2 {
            lo[a] = lo[a].min(v[a]);
            hi[a] = hi[a].max(v[a]);
        }
    }
    let mut dist = vec![f64::INFINITY; n];
    let mut zq = vec![f64::NAN; n];
    let mut u = vec![[0.0, 0.0]; n];
    for i in 0..n {
        let (x, y) = (p[i][0], p[i][1]);
        if x < lo[0] - r || x > hi[0] + r || y < lo[1] - r || y > hi[1] + r {
            continue;
        }
        let (d, z, uu) = seg_near_dir(q, qz, x, y);
        dist[i] = d;
        zq[i] = z;
        u[i] = uu;
    }
    (dist, zq, u)
}

/// z with vertices a..=b at zq's heights, eased back to z past them (cosine over le: |step| pi / (2 grade), from
/// min_m to taper_m, never past the plan's end) on the sides asked (before a, after b).
#[allow(clippy::too_many_arguments)]
fn held_run(z: &[f64], zq: &[f64], s: &[f64], a: usize, b: usize, sides: (bool, bool), grade: f64, min_m: f64,
            taper_m: f64) -> Vec<f64> {
    let n = z.len();
    let length = s[n - 1];
    let mut out = z.to_vec();
    out[a..=b].copy_from_slice(&zq[a..=b]);
    for (e, before, on) in [(a, true, sides.0), (b, false, sides.1)] {
        let d0 = zq[e] - z[e];
        if !on || d0.abs() < 1e-4 {
            continue;
        }
        let mut le = (d0.abs() * std::f64::consts::PI / (2.0 * grade)).clamp(min_m, taper_m);
        le = le.min(if before { s[e] } else { length - s[e] });
        let idx: Vec<usize> = if before { (0..e).rev().collect() } else { (e + 1..n).collect() };
        for i in idx {
            let w = ((s[i] - s[e]).abs() / le.max(1e-6)).clamp(0.0, 1.0);
            out[i] += d0 * 0.5 * (1.0 + (std::f64::consts::PI * w).dcos());
        }
    }
    out
}

/// grading._hold_crossings: a street (street: per plan) crossing a higher-ranked road away from its own ends (end_m
/// plus the hold), within max_m of its height there, holds that road's height at its vertices across the road's
/// carriageway (half) + pad_m, eased back to its own profile either side (held_run: ease_grade, ease_min_m, taper_m);
/// not one running along it (|cos| over max_cos, or a hold longer than 4 holds). With equal: a street's end on a
/// street of its own rank, away from that one's ends (end_m + its half), within its half + reach, is held the same
/// way from the end (the end hold, hold_junction_corridors, takes a higher road's only). Streets in plan order, each
/// on the heights as changed so far. The arrays as snap_junctions'. Returns (z, changed per plan). Pure.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn hold_crossings<'py>(
    py: Python<'py>,
    xy: PyReadonlyArray2<'py, f64>,
    z: PyReadonlyArray1<'py, f64>,
    off: PyReadonlyArray1<'py, i64>,
    rank: PyReadonlyArray1<'py, i64>,
    half: PyReadonlyArray1<'py, f64>,
    abut: PyReadonlyArray2<'py, u8>,
    bbox: PyReadonlyArray2<'py, f64>,
    street: PyReadonlyArray1<'py, u8>,
    end_m: f64,
    reach: f64,
    pad_m: f64,
    max_m: f64,
    ease_grade: f64,
    ease_min_m: f64,
    taper_m: f64,
    max_cos: f64,
    equal: bool,
    min_delta: f64,
) -> PyResult<(Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<u8>>)> {
    let xa = xy.as_array();
    let n = xa.nrows();
    let pts: Vec<[f64; 2]> = (0..n).map(|i| [xa[[i, 0]], xa[[i, 1]]]).collect();
    let mut zz: Vec<f64> = z.as_array().to_vec();
    let off: Vec<usize> = off.as_array().iter().map(|&v| v.max(0) as usize).collect();
    let rank: Vec<i64> = rank.as_array().to_vec();
    let half: Vec<f64> = half.as_array().to_vec();
    let st: Vec<u8> = street.as_array().to_vec();
    let ab = abut.as_array();
    let bb = bbox.as_array();
    let np = rank.len();
    if off.len() != np + 1 || zz.len() != n || half.len() != np || ab.nrows() != np || bb.nrows() != np
        || st.len() != np || off[np] > n || (0..np).any(|j| off[j] > off[j + 1])
    {
        return Err(pyo3::exceptions::PyValueError::new_err("hold_crossings: array sizes differ"));
    }
    let boxes: Vec<[f64; 4]> = (0..np).map(|k| [bb[[k, 0]], bb[[k, 1]], bb[[k, 2]], bb[[k, 3]]]).collect();
    let mut changed = vec![0u8; np];
    for j in 0..np {
        if st[j] == 0 {
            continue;
        }
        let (o0, o1) = (off[j], off[j + 1]);
        let len = o1 - o0;
        if len < 4 {
            continue;
        }
        let p = &pts[o0..o1];
        let mut s = vec![0.0; len];
        for i in 1..len {
            s[i] = s[i - 1] + (p[i][0] - p[i - 1][0]).dhypot(p[i][1] - p[i - 1][1]);
        }
        let length = s[len - 1];
        // unit tangents (numpy's gradient: central inside, one-sided at the ends)
        let tj: Vec<[f64; 2]> = (0..len)
            .map(|i| {
                let (a, b, f) = if i == 0 { (0, 1, 1.0) } else if i == len - 1 { (len - 2, len - 1, 1.0) } else { (i - 1, i + 1, 0.5) };
                let (tx, ty) = ((p[b][0] - p[a][0]) * f, (p[b][1] - p[a][1]) * f);
                let l = tx.dhypot(ty).max(1e-9);
                [tx / l, ty / l]
            })
            .collect();
        let b = boxes[j];
        for k in 0..np {
            let bk = boxes[k];
            if !(rank[k] > rank[j] && bk[0] <= b[2] && bk[2] >= b[0] && bk[1] <= b[3] && bk[3] >= b[1]) {
                continue;
            }
            let (q0, q1) = (off[k], off[k + 1]);
            if q1 - q0 < 2 {
                continue;
            }
            let hold = half[k] + pad_m;
            let (dist, zq, u) = near_all(p, &pts[q0..q1], &zz[q0..q1], hold + 1.0);
            let mut c: Option<usize> = None;
            for i in 0..len {
                if s[i] > end_m + hold && s[i] < length - end_m - hold && dist[i] <= half[k]
                    && c.map_or(true, |cc| dist[i] < dist[cc])
                {
                    c = Some(i);
                }
            }
            let Some(c) = c else { continue };
            let zj = zz[o0..o1].to_vec();
            if (tj[c][0] * u[c][0] + tj[c][1] * u[c][1]).abs() > max_cos || (zj[c] - zq[c]).abs() > max_m {
                continue;
            }
            let (mut a_, mut b_) = (c, c);
            while a_ > 0 && dist[a_ - 1] <= hold {
                a_ -= 1;
            }
            while b_ < len - 1 && dist[b_ + 1] <= hold {
                b_ += 1;
            }
            if s[b_] - s[a_] > 4.0 * hold || s[a_] < end_m || s[b_] > length - end_m {
                continue; // along it, or into the street's end
            }
            let new = held_run(&zj, &zq, &s, a_, b_, (true, true), ease_grade, ease_min_m, taper_m);
            if new.iter().zip(&zj).any(|(x, y)| (x - y).abs() >= min_delta) {
                zz[o0..o1].copy_from_slice(&new);
                changed[j] = 1;
            }
        }
        if !equal {
            continue;
        }
        for e in 0..2 {
            if ab[[j, e]] != 0 {
                continue;
            }
            let i0 = if e == 0 { 0 } else { len - 1 };
            let (x0, y0) = (p[i0][0], p[i0][1]);
            let mut best: Option<(f64, usize)> = None;
            for k in 0..np {
                let bk = boxes[k];
                if k == j || st[k] == 0 || rank[k] != rank[j]
                    || !(bk[0] <= x0 && bk[2] >= x0 && bk[1] <= y0 && bk[3] >= y0)
                {
                    continue;
                }
                let (q0, q1) = (off[k], off[k + 1]);
                if q1 - q0 < 2 {
                    continue;
                }
                let q = &pts[q0..q1];
                let de = (q[0][0] - x0).dhypot(q[0][1] - y0).min((q[q.len() - 1][0] - x0).dhypot(q[q.len() - 1][1] - y0));
                if de < end_m + half[k] {
                    continue; // end to end: a continuation, or a corner of two ends
                }
                let (d, _, _) = seg_near_dir(q, &zz[q0..q1], x0, y0);
                if d <= half[k] + reach && best.map_or(true, |bs| d < bs.0) {
                    best = Some((d, k));
                }
            }
            let Some((_, k)) = best else { continue };
            let (q0, q1) = (off[k], off[k + 1]);
            let hold = half[k] + pad_m;
            let (dist, zq, _) = near_all(p, &pts[q0..q1], &zz[q0..q1], hold + 1.0);
            let zj = zz[o0..o1].to_vec();
            if !((zj[i0] - zq[i0]).abs() <= max_m) {
                continue;
            }
            let (mut a_, mut b_) = (i0, i0);
            if e == 0 {
                while b_ < len - 1 && dist[b_ + 1] <= hold {
                    b_ += 1;
                }
            } else {
                while a_ > 0 && dist[a_ - 1] <= hold {
                    a_ -= 1;
                }
            }
            if s[b_] - s[a_] > 3.0 * hold || length < 3.0 * hold + end_m {
                continue;
            }
            let new = held_run(&zj, &zq, &s, a_, b_, (e == 1, e == 0), ease_grade, ease_min_m, taper_m);
            if new.iter().zip(&zj).any(|(x, y)| (x - y).abs() >= min_delta) {
                zz[o0..o1].copy_from_slice(&new);
                changed[j] = 1;
            }
        }
    }
    Ok((zz.into_pyarray(py), changed.into_pyarray(py)))
}
