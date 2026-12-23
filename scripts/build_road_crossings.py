#!/usr/bin/env python3
"""
Count the roads between every two quarries of a district, so that the page does not have to download the
large roads.geojson before it can show the pairs.

For each two quarries it takes the shortest line between the outlines and counts the major and minor roads that the
line crosses. The rules are the same as roadCrossings() in index.html: crossings less than 20 m apart count as one road.
Volumes and levels are not used, so changing them needs no new file.

build_roads.py runs this at the end. Run it again on its own when quarries are added or removed or an outline changes.
The file holds a check number made from the outlines. If it does not match quarries.geojson, the page notices,
downloads roads.geojson and counts the crossings itself: slower, but the pairs stay correct.

Setup:
    pip install numpy

Usage (from the project folder):
    python3 scripts/build_road_crossings.py                          # Kollam
    python3 scripts/build_road_crossings.py --folder data/thrissur   # another district

Input:   <folder>/quarries.geojson, <folder>/roads.geojson   (lon/lat)
Output:  <folder>/road_crossings.json
    sig            check number of the outlines
    n              number of quarries
    major, local   roads crossed, for quarries 0-1, 0-2, ... 0-(n-1), 1-2, ... in the order of quarries.geojson
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MERGE = 20   # metres, ROAD_MERGE in index.html


def is_number(v):
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def read_quarries(path):
    """(id, outer rings) of the quarries that the page pairs, in file order."""
    seen, out = set(), []
    for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
        p, g = f["properties"], f.get("geometry")
        uid = str(p["quarry_uid"])
        if not g or uid in seen or str(p.get("is_duplicate")).lower() == "yes":
            continue
        if not is_number(p.get("volume_m3")) or not is_number(p.get("elev_min")):
            continue
        seen.add(uid)
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        out.append((uid, [[c[:2] for c in poly[0]] for poly in polys]))
    return out


def signature(quarries):
    """Same as outlineSig() in index.html."""
    h = 2166136261
    for uid, rings in quarries:
        for v in [ord(ch) for ch in uid] + [math.floor(x * 1e7 + 0.5) for r in rings for c in r for x in c]:
            h = ((h ^ (v & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
    return h


def nearest(P, Q):
    """Closest corner of P to the edges of Q: squared distance, the corner, the point on the edge."""
    p = np.concatenate(P)[:, None, :]
    q1, q2 = (np.concatenate([r[s] for r in Q])[None] for s in (slice(None, -1), slice(1, None)))
    d = q2 - q1
    l2 = (d ** 2).sum(-1)
    t = np.clip(((p - q1) * d).sum(-1) / np.where(l2 > 0, l2, 1), 0, 1)
    on = q1 + t[..., None] * d
    d2 = ((p - on) ** 2).sum(-1)
    i, j = np.unravel_index(np.argmin(d2), d2.shape)
    return d2[i, j], p[i, 0], on[i, j]


def crossings(a, b, s1, s2, major, lo, hi):
    """Major and minor roads crossed by the line a -> b."""
    near = np.flatnonzero(((hi >= np.minimum(a, b)) & (lo <= np.maximum(a, b))).all(1))
    p, e, d = s1[near], s2[near] - s1[near], b - a
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    ok = den != 0
    p, e, den, near = p[ok], e[ok], den[ok], near[ok]
    w = p - a
    t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
    u = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
    hit = (t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)
    hits = sorted(zip((t[hit] * math.hypot(*d)).tolist(), major[near[hit]].tolist()))
    n = [0, 0]
    k = 0
    while k < len(hits):
        big, m = hits[k][1], k + 1
        while m < len(hits) and hits[m][0] - hits[m - 1][0] < MERGE:
            big = big or hits[m][1]
            m += 1
        n[0 if big else 1] += 1
        k = m
    return n


def build(folder):
    quarries = read_quarries(folder / "quarries.geojson")
    if len(quarries) < 2:
        raise SystemExit("At least two quarries with volume_m3 and elev_min are needed.")
    # local metres, as in the page
    firsts = [rings[0][0] for _, rings in quarries]
    origin = np.array([sum(c[i] for c in firsts) / len(firsts) for i in (0, 1)])
    scale = np.array([111320 * math.cos(origin[1] * math.pi / 180), 110574])
    xy = [[(np.array(r, float) - origin) * scale for r in rings] for _, rings in quarries]

    s1, s2, major = [], [], []
    for f in json.loads((folder / "roads.geojson").read_text(encoding="utf-8"))["features"]:
        g = f["geometry"]
        for line in g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]:
            c = (np.array(line, float) - origin) * scale
            s1.append(c[:-1])
            s2.append(c[1:])
            major.append(np.full(len(c) - 1, f["properties"]["k"] == "major"))
    s1, s2, major = np.concatenate(s1), np.concatenate(s2), np.concatenate(major)
    lo, hi = np.minimum(s1, s2), np.maximum(s1, s2)

    out = {"sig": signature(quarries), "n": len(quarries), "major": [], "local": []}
    for i, A in enumerate(xy):
        for B in xy[i + 1:]:
            d1, a, b = nearest(A, B)
            d2, b2, a2 = nearest(B, A)
            if d2 < d1:
                a, b = a2, b2
            n = crossings(a, b, s1, s2, major, lo, hi)
            out["major"].append(n[0])
            out["local"].append(n[1])
    path = folder / "road_crossings.json"
    path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"  wrote {path}  ({len(quarries)} quarries, {path.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", default="data/kollam", help="district folder that holds quarries.geojson and roads.geojson")
    build(ROOT / ap.parse_args().folder)
