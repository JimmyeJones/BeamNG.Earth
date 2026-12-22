//! seaislands.py's kernel (earthfast.island_dist): a man-made island the DEM left at the sea's level, found from one
//! of its points in a window of the global node grid, and every node's distance in from its shore.
//!
//! The window's nodes, row by row: kind 1 land, 0 the sea, 2 other water (a lake, a river); dem the DEM there. From
//! the seed, the land 4-connected to it is the island when it does not reach the window's border, spans no more than
//! max_span nodes either way, holds no DEM height over dem_max and touches no water but the sea (4-connected). Then
//! each of its nodes' chamfer (3, 4) distance to the nearest node not on it, in nodes (/ 3). The answer depends on the
//! island alone, not on the seed or the window, wherever the island lies wholly inside the window: the caller's
//! window holds every island of max_span nodes or less round any of its seeds. Integers throughout but the final
//! division: deterministic.
use pyo3::prelude::*;
use numpy::{PyArray1, PyReadonlyArray1, IntoPyArray};
use std::collections::VecDeque;

/// (distance in nodes per node, 0 off the island; the island's node box [r0, c0, r1, c1] inclusive), or None.
pub fn island_dist(kind: &[u8], dem: &[f64], h: usize, w: usize, sr: usize, sc: usize, max_span: usize,
                   dem_max: f64) -> Option<(Vec<f64>, [usize; 4])> {
    if h < 3 || w < 3 || kind.len() != h * w || dem.len() != h * w || sr >= h || sc >= w { return None; }
    if kind[sr * w + sc] != 1 { return None; }
    let mut on = vec![false; h * w];
    let mut q = VecDeque::new();
    on[sr * w + sc] = true;
    q.push_back((sr, sc));
    let (mut r0, mut c0, mut r1, mut c1) = (sr, sc, sr, sc);
    while let Some((r, c)) = q.pop_front() {
        let k = r * w + c;
        if !(dem[k] <= dem_max) { return None; }                 // (measured land: no island the DEM left out; NaN too)
        if r == 0 || c == 0 || r == h - 1 || c == w - 1 { return None; }   // (reaches the border: not inside it)
        r0 = r0.min(r); r1 = r1.max(r); c0 = c0.min(c); c1 = c1.max(c);
        if r1 - r0 >= max_span || c1 - c0 >= max_span { return None; }
        for (nr, nc) in [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)] {
            let nk = nr * w + nc;
            match kind[nk] {
                1 => if !on[nk] { on[nk] = true; q.push_back((nr, nc)); },
                0 => {}
                _ => return None,                                    // (by a lake or a river: not the sea's island)
            }
        }
    }
    // chamfer (3, 4) distance to the nearest node off the island, over its box grown by one (those nodes are off it)
    let (br0, bc0, br1, bc1) = (r0 - 1, c0 - 1, r1 + 1, c1 + 1);
    let bw = bc1 - bc0 + 1;
    let bh = br1 - br0 + 1;
    let big = u32::MAX / 4;
    let mut d = vec![0u32; bh * bw];
    for r in 0..bh {
        for c in 0..bw {
            if on[(br0 + r) * w + bc0 + c] { d[r * bw + c] = big; }
        }
    }
    for r in 0..bh {
        for c in 0..bw {
            let k = r * bw + c;
            if d[k] == 0 { continue; }
            let mut v = d[k];
            if r > 0 {
                v = v.min(d[k - bw] + 3);
                if c > 0 { v = v.min(d[k - bw - 1] + 4); }
                if c + 1 < bw { v = v.min(d[k - bw + 1] + 4); }
            }
            if c > 0 { v = v.min(d[k - 1] + 3); }
            d[k] = v;
        }
    }
    for r in (0..bh).rev() {
        for c in (0..bw).rev() {
            let k = r * bw + c;
            if d[k] == 0 { continue; }
            let mut v = d[k];
            if r + 1 < bh {
                v = v.min(d[k + bw] + 3);
                if c + 1 < bw { v = v.min(d[k + bw + 1] + 4); }
                if c > 0 { v = v.min(d[k + bw - 1] + 4); }
            }
            if c + 1 < bw { v = v.min(d[k + 1] + 3); }
            d[k] = v;
        }
    }
    let mut out = vec![0.0f64; h * w];
    for r in 0..bh {
        for c in 0..bw {
            let v = d[r * bw + c];
            if v > 0 { out[(br0 + r) * w + bc0 + c] = v as f64 / 3.0; }
        }
    }
    Some((out, [r0, c0, r1, c1]))
}

/// island_dist for Python: (distance (h * w,), box (4,)), or (empty, empty) when the seed is on no such island.
#[pyfunction]
#[pyo3(name = "island_dist")]
#[allow(clippy::too_many_arguments)]
pub fn island_dist_py<'py>(py: Python<'py>, kind: PyReadonlyArray1<'py, u8>, dem: PyReadonlyArray1<'py, f64>, h: usize,
                           w: usize, sr: usize, sc: usize, max_span: usize, dem_max: f64)
                           -> (Bound<'py, PyArray1<f64>>, Bound<'py, PyArray1<i64>>) {
    let (k, z) = (kind.as_slice().unwrap(), dem.as_slice().unwrap());
    match py.detach(|| island_dist(k, z, h, w, sr, sc, max_span, dem_max)) {
        Some((d, b)) => (d.into_pyarray(py), b.iter().map(|&v| v as i64).collect::<Vec<i64>>().into_pyarray(py)),
        None => (Vec::<f64>::new().into_pyarray(py), Vec::<i64>::new().into_pyarray(py)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn grid(rows: &[&str]) -> (Vec<u8>, Vec<f64>, usize, usize) {
        let h = rows.len();
        let w = rows[0].len();
        let mut k = Vec::new();
        let mut z = Vec::new();
        for r in rows {
            for ch in r.chars() {
                k.push(match ch { '#' | 'H' => 1, '~' => 0, _ => 2 });
                z.push(if ch == 'H' { 3.0 } else { 0.0 });
            }
        }
        (k, z, h, w)
    }

    #[test]
    fn an_island_in_the_sea() {
        let (k, z, h, w) = grid(&["~~~~~~~", "~~###~~", "~#####~", "~~###~~", "~~~~~~~"]);
        let (d, b) = island_dist(&k, &z, h, w, 2, 3, 10, 1.0).unwrap();
        assert_eq!(b, [1, 1, 3, 5]);
        assert_eq!(d[2 * w + 3], 2.0);          // (its middle: two nodes in from the shore, straight)
        assert_eq!(d[2 * w + 1], 1.0);
        assert_eq!(d[0], 0.0);
        // the same island from another of its nodes
        let (d2, b2) = island_dist(&k, &z, h, w, 1, 2, 10, 1.0).unwrap();
        assert_eq!((d2, b2), (d, b));
    }

    #[test]
    fn not_an_island() {
        let (k, z, h, w) = grid(&["~~~~~~~", "~~###~~", "~##H##~", "~~###~~", "~~~~~~~"]);
        assert!(island_dist(&k, &z, h, w, 2, 2, 10, 1.0).is_none(), "measured land on it");
        let (k, z, h, w) = grid(&["~~~~~~~", "~~#####", "~#####~", "~~###~~", "~~~~~~~"]);
        assert!(island_dist(&k, &z, h, w, 2, 2, 10, 1.0).is_none(), "reaches the window's border");
        let (k, z, h, w) = grid(&["~~~~~~~", "~~###~~", "~####L~", "~~###~~", "~~~~~~~"]);
        assert!(island_dist(&k, &z, h, w, 2, 2, 10, 1.0).is_none(), "by a lake");
        let (k, z, h, w) = grid(&["~~~~~~~", "~~###~~", "~#####~", "~~###~~", "~~~~~~~"]);
        assert!(island_dist(&k, &z, h, w, 2, 2, 3, 1.0).is_none(), "wider than max_span");
        assert!(island_dist(&k, &z, h, w, 0, 0, 10, 1.0).is_none(), "the seed in the sea");
    }
}
