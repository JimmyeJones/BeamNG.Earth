//! The ballast sides' feet: how far out and how deep each side of a track's cross-sections reaches, clipped at the
//! roads and the other tracks beside it. Measured for a whole tile at once: every point against every other track's
//! whole line was 13 s of a 26 s tile (Norfolk's Lambert's Point: 250 tracks, 45,000 points a side).
use super::*;
/// A line sides are clipped at: its points, the half width it keeps clear, its feature (None: a road).
pub(super) type FootLine = (Vec<Point>, f64, Option<usize>);
#[derive(Clone, Default)]
pub(super) struct Foot {
    pub width: Vec<f64>,
    pub z: Vec<f64>,
}
const CELL_M: f64 = 8.;
const CELLS_MAX: f64 = 256.; // cells a side: a wider window has wider cells
struct Seg {
    line: usize,
    a: Point,
    d: Point,
    dd: f64,
}
/// The lines' segments by the grid cells they can clip a point in: each within its line's half width and `reach` (the
/// widest side) of the cell. A cell holds its segments in the lines' order, a line's from its start.
pub(super) struct FootLines<'a> {
    lines: &'a [FootLine],
    segs: Vec<Seg>,
    lo: Point,
    cell: f64,
    size: [usize; 2],
    from: Vec<usize>,
    items: Vec<u32>,
}
impl<'a> FootLines<'a> {
    /// at: every point clip is then asked about.
    pub fn new(lines: &'a [FootLine], at: &[Point], reach: f64) -> Self {
        let mut b = [f64::INFINITY, f64::INFINITY, f64::NEG_INFINITY, f64::NEG_INFINITY];
        for p in at.iter().filter(|p| p.0.is_finite() && p.1.is_finite()) {
            b = [b[0].min(p.0), b[1].min(p.1), b[2].max(p.0), b[3].max(p.1)];
        }
        let mut out = FootLines {
            lines,
            segs: vec![],
            lo: Point(b[0], b[1]),
            cell: CELL_M,
            size: [0, 0],
            from: vec![0],
            items: vec![],
        };
        if b[0] > b[2] {
            return out;
        }
        out.cell = CELL_M.max((b[2] - b[0]).max(b[3] - b[1]) / CELLS_MAX);
        out.size = [out.axis(b[2] - b[0]) + 1, out.axis(b[3] - b[1]) + 1];
        let mut spans = vec![];
        for (k, (line, extra, _)) in lines.iter().enumerate() {
            let m = reach + extra + 1.; // (a metre over any rounding)
            for w in line.windows(2) {
                let (x0, x1) = (w[0].0.min(w[1].0) - m, w[0].0.max(w[1].0) + m);
                let (y0, y1) = (w[0].1.min(w[1].1) - m, w[0].1.max(w[1].1) + m);
                if x1 < b[0] || x0 > b[2] || y1 < b[1] || y0 > b[3] {
                    continue;
                }
                let d = w[1] - w[0];
                out.segs.push(Seg { line: k, a: w[0], d, dd: d.dot(d).max(1e-9) });
                spans.push([
                    out.axis(x0 - b[0]),
                    out.axis(x1 - b[0]).min(out.size[0] - 1),
                    out.axis(y0 - b[1]),
                    out.axis(y1 - b[1]).min(out.size[1] - 1),
                ]);
            }
        }
        let mut count = vec![0usize; out.size[0] * out.size[1] + 1];
        let cells = |s: &[usize; 4], nx: usize| {
            let [x0, x1, y0, y1] = *s;
            (y0..=y1).flat_map(move |y| (x0..=x1).map(move |x| y * nx + x))
        };
        for s in &spans {
            for c in cells(s, out.size[0]) {
                count[c + 1] += 1;
            }
        }
        for c in 1..count.len() {
            count[c] += count[c - 1];
        }
        out.from = count.clone();
        out.items = vec![0; *count.last().unwrap()];
        for (k, s) in spans.iter().enumerate() {
            for c in cells(s, out.size[0]) {
                out.items[count[c]] = k as u32;
                count[c] += 1;
            }
        }
        out
    }
    /// The cell along one axis, v m from the grid's corner (before it: the first).
    fn axis(&self, v: f64) -> usize {
        (v / self.cell).floor().max(0.) as usize
    }
    /// lim (the sides' widths at points p, reaching out along side): each no wider than the edge of any line it reaches
    /// towards (the nearest point of that line, less its half width), own's lines left out, and never under the
    /// ballast's own top. Only a line whose nearest point is within lim and its half width can narrow a side, and the
    /// narrowest edge is taken, so the cell's segments give what every segment gave.
    pub fn clip(&self, p: &[Point], side: &[Point], lim: &mut [f64], own: Option<usize>) {
        for ((&pt, side), lim) in p.iter().zip(side).zip(lim.iter_mut()) {
            if !self.items.is_empty() && pt.0.is_finite() && pt.1.is_finite() {
                let c = self.axis(pt.1 - self.lo.1) * self.size[0] + self.axis(pt.0 - self.lo.0);
                let mut it = self.items[self.from[c]..self.from[c + 1]].iter().map(|&k| &self.segs[k as usize]).peekable();
                while let Some(first) = it.peek() {
                    let line = first.line;
                    let (_, extra, id) = &self.lines[line];
                    let skip = own.is_some() && *id == own;
                    let mut best = f64::INFINITY;
                    let mut near = Point::default();
                    while let Some(s) = it.next_if(|s| s.line == line) {
                        if skip {
                            continue;
                        }
                        let t = ((pt - s.a).dot(s.d) / s.dd).clamp(0., 1.);
                        let q = s.a + s.d * t;
                        let v = q - pt;
                        // (past what could narrow the side: no square root)
                        let far = *lim + extra + 0.01;
                        if v.dot(v) > far * far {
                            continue;
                        }
                        let v = v.norm();
                        if v < best {
                            best = v;
                            near = q;
                        }
                    }
                    let edge = best - extra;
                    if (near - pt).dot(*side) > 0. && edge > 0. && edge < *lim {
                        *lim = edge;
                    }
                }
            }
            if *lim < 1.8 + 0.01 {
                *lim = 1.8 + 0.01
            }
        }
    }
}
/// The two sides' feet (left, right) of every part: out to where the ballast's slope meets the ground, clipped at lines
/// (FootLines::clip; ids: a part's feature by its id). The ground is read where each foot stands: three calls for all.
pub(super) fn feet<'p>(
    py: Python<'p>,
    parts: &mut [&mut Part<'p>],
    lines: &[FootLine],
    ids: &BTreeMap<String, usize>,
    ground: &Obj<'p>,
) -> PyResult<()> {
    if parts.is_empty() {
        return Ok(());
    }
    let near = 1.8 + 1.5 * (0.3 + 0.4);
    const SIDES: [f64; 2] = [1., -1.];
    let mut q = vec![];
    for d in parts.iter() {
        for sg in SIDES {
            q.extend((0..d.p.len()).map(|i| d.p[i] + d.u[i] * sg * near));
        }
    }
    let z = heights(py, ground, &q)?;
    let mut k = 0;
    let mut far = vec![];
    q.clear();
    for (n, d) in parts.iter_mut().enumerate() {
        for (e, sg) in SIDES.into_iter().enumerate() {
            let z = z[k..k + d.p.len()].to_vec();
            k += d.p.len();
            let width: Vec<_> = d
                .top
                .iter()
                .zip(&z)
                .map(|(t, z)| (1.8 + 1.5 * ((t - z).max(0.) + 0.4)).min(6.))
                .collect();
            for (i, w) in width.iter().enumerate().filter(|(_, w)| **w > near + 0.5) {
                far.push((n, e, i));
                q.push(d.p[i] + d.u[i] * sg * *w);
            }
            d.slopes.push(Foot { width, z });
        }
    }
    if !q.is_empty() {
        for ((n, e, i), z) in far.into_iter().zip(heights(py, ground, &q)?) {
            parts[n].slopes[e].z[i] = z;
        }
    }
    let at: Vec<Point> = parts.iter().flat_map(|d| d.p.iter().copied()).collect();
    let reach = parts.iter().flat_map(|d| &d.slopes).flat_map(|f| &f.width).copied().fold(0., f64::max);
    let lines = FootLines::new(lines, &at, reach);
    let mut moved = vec![];
    q.clear();
    for (n, d) in parts.iter_mut().enumerate() {
        let own = ids.get(&d.fid).copied();
        for (e, sg) in SIDES.into_iter().enumerate() {
            let side: Vec<_> = d.u.iter().map(|u| *u * sg).collect();
            let mut lim = d.slopes[e].width.clone();
            lines.clip(&d.p, &side, &mut lim, own);
            if lim.iter().zip(&d.slopes[e].width).any(|(a, b)| a < b) {
                q.extend((0..d.p.len()).map(|i| d.p[i] + side[i] * lim[i]));
                d.slopes[e].width = lim;
                moved.push((n, e));
            }
        }
    }
    if !q.is_empty() {
        let z = heights(py, ground, &q)?;
        let mut k = 0;
        for (n, e) in moved {
            let m = parts[n].p.len();
            parts[n].slopes[e].z = z[k..k + m].to_vec();
            k += m;
        }
    }
    Ok(())
}
