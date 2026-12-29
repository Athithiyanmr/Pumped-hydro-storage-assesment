#!/usr/bin/env python3
"""
Work out how much water each quarry can hold, without a wall and with a wall of 1 to 5 m,
and write it into the district's quarries.geojson.

Without a wall: the water level is the lowest level at which water runs out of the pit. The rim is searched up to 60 m
outside the outline, because outlines are not exact. A low gap in the rim that is only one 30 m square wide is ignored,
because it can be an error in the elevation (GAP = 1; use 0 for the lowest estimate and 2 for the highest).
The water without a wall is never more than the excavated volume (volume_m3).
With a wall: the pit gets one reservoir at one level, placed where it holds the most water. The wall top is the level at
which that part of the pit spills today + the wall height, so no part of the wall is higher than that height. The wall
runs along the outline where the rim is lower than the wall top and, if part of the pit lies below the spill level,
across the pit to shut that part off. Pools elsewhere in the pit keep the water they hold without a wall.
Water is counted up to the wall top (no freeboard) and only inside the outline. Where a pit already has water, the
elevation data shows the water surface, so only the space above it is counted.

Setup:
    pip install numpy scipy shapely rasterio

Usage (from the project folder):
    python3 scripts/build_water_volumes.py --elevation kollam_elevation.tif          # Kollam
    python3 scripts/build_water_volumes.py --folder data/thrissur --elevation x.tif  # another district

Input:   <folder>/quarries.geojson    outlines, longitude / latitude
         the elevation file           FABDEM, from scripts/earth_engine/elevation_download.js
Output:  water_m3_0m (no wall) to water_m3_5m, and wall_len_1m to wall_len_5m (m), added to every quarry
"""
import argparse
import json, math
from pathlib import Path
import numpy as np, rasterio
from rasterio.features import rasterize
from rasterio.transform import Affine
from scipy import ndimage as nd
from shapely.geometry import shape, Polygon
from shapely.affinity import scale

HEIGHTS = list(range(0, 6)); GAP = 1; SEARCH = 60; STEP = 5.0; HALF = 15.0
MY = 110574.0

def settle(z, dom, gap=None):            # lowest level at which water leaves, for every cell of dom
    k = (GAP if gap is None else gap) + 1  # water needs an opening k squares wide: follow k x k blocks instead of cells
    b = nd.maximum_filter(z, k, origin=-1 if k == 2 else 0) if k > 1 else z
    w = np.where(dom, 1e4, b)
    while True:
        q = np.where(dom, np.maximum(b, nd.minimum_filter(w, 3)), b)
        if np.array_equal(q, w): break
        w = q
    return w if k == 1 else np.where(dom, np.maximum(z, nd.minimum_filter(w, k)), z)

def analyse(z, T, g, mx):
    """z: elevation, T: transform (degrees), g: outline, mx: metres per degree of longitude"""
    H = z.shape; b = g.bounds; R = 6
    c0, r0 = ~T * (b[0], b[3]); c1, r1 = ~T * (b[2], b[1])
    r0, c0, r1, c1 = max(int(r0)-R, 0), max(int(c0)-R, 0), min(int(r1)+R+1, H[0]), min(int(c1)+R+1, H[1])
    Z = z[r0:r1, c0:c1]; t = T * Affine.translation(c0, r0)
    f = rasterize([g], (Z.shape[0]*10, Z.shape[1]*10), transform=t*Affine.scale(.1)).reshape(Z.shape[0], 10, Z.shape[1], 10).mean((1, 3))
    cell = T.a * mx * abs(T.e) * MY
    m = scale(g, mx, MY, origin=(0, 0))
    near = rasterize([scale(m.buffer(SEARCH), 1/mx, 1/MY, origin=(0, 0))], Z.shape, transform=t) > 0
    natural = settle(Z, near)
    pit = f >= .5
    escape = settle(np.where(pit, 1e4, Z), near | pit)          # way out over the ground outside, not through the pit
    at = lambda x, y: tuple(int(np.clip(v, 0, n-1)) for v, n in zip((~t * (x/mx, y/MY))[::-1], Z.shape))
    crest, seg, cells = [], [], []
    for poly in getattr(m, 'geoms', [m]):
        ring = poly.exterior; n = max(int(ring.length / STEP), 8); d = ring.length / n
        for i in range(n):
            p, q = ring.interpolate((i+.5)*d), ring.interpolate(((i+.5)*d + .5) % ring.length)
            ux, uy = (q.x-p.x), (q.y-p.y); L = math.hypot(ux, uy) or 1; nx, ny = uy/L, -ux/L
            if ring.is_ccw is False: nx, ny = -nx, -ny
            out = (p.x+nx*HALF, p.y+ny*HALF); ins = (p.x-nx*HALF, p.y-ny*HALF)
            o = at(*out); k = at(*ins)
            e = Z[o] if pit[o] else escape[o]                    # rim = higher of the pit edge and the ground outside
            crest.append(max(e, natural[k])); seg.append(d); cells.append(k)      # natural[k]: water at the edge cannot leave below this
    crest, seg = np.array(crest), np.array(seg); S = crest.min()
    ci, cj = np.array(cells).T
    base = ((natural - Z) * f).sum() * cell; inp = f > 0
    res = [(base, 0., 0., S)]
    for h in HEIGHTS[1:]:
        best = None
        for spill in np.unique(np.r_[S, natural[inp]]):
            top = spill + h
            lab, n = nd.label(inp & (natural >= spill) & (Z < top), np.ones((3, 3)))
            if not n: continue
            gain = nd.sum((np.maximum(natural, top) - Z) * f - (natural - Z) * f, lab, range(1, n+1))
            i = int(np.argmax(gain))
            if best is None or gain[i] > best[0] + 1e-6: best = (gain[i], spill, lab == i+1)
        gain, spill, reg = best; top = spill + h
        hh = np.where(reg[ci, cj], np.clip(top - crest, 0, h), 0)
        length, face = seg[hh > 0].sum(), (hh*seg).sum()
        low = pit & (natural < spill)                             # part of the pit that must be shut off
        for ax, side in ((0, T.a*mx), (1, abs(T.e)*MY)):
            for sh in (1, -1):
                e = reg & pit & np.roll(low, sh, ax)
                length += e.sum()*side; face += np.clip(top - natural, 0, h)[e].sum()*side
        res.append((base + gain*cell, length, face, spill))
    return res, S, m.length

def test():                              # square pit in a tilted plane: worked out by hand
    T = Affine(1/3600, 0, 0, 0, -1/3600, 0); mx = MY; c = MY/3600
    y, x = np.mgrid[:60, :60]; Z = 200. - 1.0*x; Z[26:36, 26:36] = 150.
    d = 1/3600; g = Polygon([(26*d, -26*d), (36*d, -26*d), (36*d, -36*d), (26*d, -36*d)])
    r, S, per = analyse(Z, T, g, mx)
    assert abs(S - 164) < 1e-6 and abs(per - 40*c) < 1               # first ground cell on the low side is 200-36
    assert abs(r[0][0] - 100*c*c*14) < 1 and abs(r[3][0] - 100*c*c*17) < 1
    # 3 m wall: whole low side (10 cells) + on each of 2 sides the cells at 165 and 166 (164+3=167 is level)
    assert abs(r[3][1] - 14*c) < 4*STEP, (r[3][1], 14*c)
    # stepped pit: closed upper part (floor 150, spills at 170 over a ridge), lower part drains away at 140
    Z = np.full((60, 60), 200.); Z[26:36, 26:32] = 150.; Z[26:36, 32] = 170.; Z[26:36, 33:36] = 140.; Z[30:32, 36:] = 130.
    r, S, per = analyse(Z, T, g, mx)
    assert abs(r[0][0] - 60*20*c*c) < 1 and r[5][3] == 170
    assert abs(r[5][0] - (60*25 + 10*5)*c*c) < 1 and abs(r[5][1] - 10*c) < 4*STEP and abs(r[5][2] - 50*c) < 25*STEP, r[5]
    # flat ground, 50 m deep, one square of the rim missing: the gap is ignored, so the pit fills to the ground
    Z = np.full((60, 60), 200.); Z[26:36, 26:36] = 150.; Z[30, 36:] = 130.
    assert abs(analyse(Z, T, g, mx)[0][0][0] - 100*50*c*c) < 1
    Z[31, 36:] = 130.; assert analyse(Z, T, g, mx)[0][0][0] < 1           # two squares missing: it drains
    print('hand-worked pits: OK')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", default="data/kollam", help="district folder that holds quarries.geojson")
    ap.add_argument("--elevation", required=True, help="FABDEM elevation file (GeoTIFF, longitude / latitude)")
    args = ap.parse_args()
    test()
    path = Path(__file__).resolve().parents[1] / args.folder / "quarries.geojson"
    fc = json.loads(path.read_text(encoding="utf-8"))
    with rasterio.open(args.elevation) as src:
        z, T, box = src.read(1).astype(float), src.transform, src.bounds
    total = [0] * len(HEIGHTS)
    for f in fc["features"]:
        g = shape(f["geometry"]).buffer(0); b = g.bounds; p = f["properties"]
        if b[0] < box[0] + .003 or b[1] < box[1] + .003 or b[2] > box[2] - .003 or b[3] > box[3] - .003:
            raise SystemExit(f"{p['quarry_uid']} is not fully inside the elevation file")
        res, _, _ = analyse(z, T, g, 111320 * math.cos(math.radians(g.centroid.y)))
        over = max(res[0][0] - p['volume_m3'], 0) if p.get('volume_m3') is not None else 0   # natural hollow, not the pit
        for h, r in enumerate(res):
            p[f"water_m3_{h}m"] = round(float(r[0] - over)); total[h] += p[f"water_m3_{h}m"]
            if h: p[f"wall_len_{h}m"] = round(float(r[1]))
    path.write_text(json.dumps(fc, ensure_ascii=False), encoding="utf-8")
    for h, v in enumerate(total): print("no wall:" if h == 0 else f"{h} m wall:", f"{v:,} m3")


if __name__ == "__main__":
    main()
