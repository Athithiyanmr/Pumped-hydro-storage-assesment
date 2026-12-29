#!/usr/bin/env python3
"""
Make the back-up pairs file for the page (index.html) from a district's quarries.

It uses the same rules and default values as the live pairing in index.html, without the road check:
    usable volume  = water the pit can hold (water_m3_0m, or the field of the chosen wall height) x 80%
    level          = mid-depth = (elev_min + ref_mean) / 2
    head           = upper level - lower level
    distance       = shortest distance between the two outlines
Every upper / lower combination that meets the limits is a candidate. The pair with the highest energy is taken
first, and each quarry is used once. Run it again whenever quarries.geojson changes.

Setup:
    pip install shapely

Usage (from the project folder):
    python3 scripts/build_pairs.py                          # Kollam
    python3 scripts/build_pairs.py --folder data/thrissur   # another district

Input:   <folder>/quarries.geojson        with elev_min and ref_mean (see scripts/earth_engine/quarry_volume.js)
                                  and the water volumes (see scripts/build_water_volumes.py)
Output:  <folder>/pairs.geojson           one line per pair, upper -> lower
         <folder>/pairs_equipment.csv     best pump / turbine for each pair, from data/equipment.json
"""
import argparse
import json
import math
from pathlib import Path

from shapely.geometry import shape
from shapely.ops import nearest_points
from shapely import transform

import build_equipment

ROOT = Path(__file__).resolve().parents[1]


def read_quarries(path, usable, field):
    feats = json.loads(path.read_text(encoding="utf-8"))["features"]
    seen, out = set(), []
    for f in feats:
        p = f["properties"]
        uid = str(p["quarry_uid"])
        if not f.get("geometry") or str(p.get("is_duplicate")).lower() == "yes" or uid in seen:
            continue
        if p.get(field) is None or p.get("elev_min") is None:
            print(f"  {uid} has no volume or level and is not paired")
            continue
        seen.add(uid)
        low = float(p["elev_min"])
        ref = float(p["ref_mean"]) if p.get("ref_mean") is not None else low
        out.append({"uid": uid, "geom": shape(f["geometry"]), "level": (low + max(ref, low)) / 2,
                    "usable": float(p[field]) * usable, "status": p.get("operating_") or "",
                    "village": p.get("village") or ""})
    if len(out) < 2:
        raise SystemExit("At least two quarries with water volumes and elev_min are needed.")
    # local metres, as in the dynamic page
    firsts = [(q["geom"].geoms[0] if q["geom"].geom_type == "MultiPolygon" else q["geom"]).exterior.coords[0] for q in out]
    lon0, lat0 = (sum(c[i] for c in firsts) / len(firsts) for i in (0, 1))
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110574
    for q in out:
        q["xy"] = transform(q["geom"], lambda a: (a - [lon0, lat0]) * [kx, ky])
    return out, lambda c: [lon0 + c.x / kx, lat0 + c.y / ky]


def make_pairs(quarries, a):
    pool = [q for q in quarries if q["usable"] > 0 and q["usable"] >= a.volume]
    found = []
    for i, p in enumerate(pool):
        for q in pool[i + 1:]:
            up, lo = (p, q) if p["level"] >= q["level"] else (q, p)
            head = up["level"] - lo["level"]
            small, large = sorted((up["usable"], lo["usable"]))
            if head < a.head or small / large < a.match / 100 - 1e-12:
                continue
            dist = up["xy"].distance(lo["xy"])
            if 1 <= dist <= a.distance * 1000:
                found.append((head * small, up, lo, head, dist, small / large))
    found.sort(key=lambda x: -x[0])
    used, chosen = set(), []
    for c in found:
        if not {c[1]["uid"], c[2]["uid"]} & used:
            used |= {c[1]["uid"], c[2]["uid"]}
            chosen.append(c)
    return chosen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", default="data/kollam", help="district folder that holds quarries.geojson")
    ap.add_argument("--head", type=float, default=2, help="smallest head, m (default 2)")
    ap.add_argument("--volume", type=float, default=100, help="smallest usable volume, m3 (default 100)")
    ap.add_argument("--distance", type=float, default=5, help="largest distance, km (default 5)")
    ap.add_argument("--match", type=float, default=50, help="smallest volume match, %% (default 50)")
    ap.add_argument("--usable", type=float, default=80, help="usable share of the water, %% (default 80)")
    ap.add_argument("--wall", type=int, default=0, choices=range(6), help="wall height, m (default 0 = no wall)")
    args = ap.parse_args()

    folder = ROOT / args.folder
    quarries, to_lonlat = read_quarries(folder / "quarries.geojson", args.usable / 100, f"water_m3_{args.wall}m")
    feats = []
    for n, (_, up, lo, head, dist, match) in enumerate(make_pairs(quarries, args), 1):
        a, b = nearest_points(up["xy"], lo["xy"])
        feats.append({"type": "Feature", "properties": {
            "pair": n, "upper_uid": up["uid"], "lower_uid": lo["uid"], "head_m": round(head, 2),
            "distance_m": round(dist, 1), "upper_usable_m3": round(up["usable"]), "lower_usable_m3": round(lo["usable"]),
            "volume_match_pct": round(match * 100, 2), "up_status": up["status"], "lo_status": lo["status"],
            "upper_village": up["village"], "lower_village": lo["village"]},
            "geometry": {"type": "LineString", "coordinates": [to_lonlat(a), to_lonlat(b)]}})
    if not feats:
        raise SystemExit("No pairs meet the limits.")
    out = folder / "pairs.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "name": "pairs", "features": feats}, ensure_ascii=False), encoding="utf-8")
    print(f"{len(feats)} pairs from {len(quarries)} quarries -> {out}")
    eq = json.loads((ROOT / "data/equipment.json").read_text(encoding="utf-8"))
    build_equipment.pair_report(eq["assumptions"], eq["combos"], out, folder / "pairs_equipment.csv")


if __name__ == "__main__":
    main()
