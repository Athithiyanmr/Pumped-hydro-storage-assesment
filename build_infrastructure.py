#!/usr/bin/env python3
"""
Download power infrastructure (transmission lines and substations) from OpenStreetMap
with OSMnx and save it as small GeoJSON files that the web app loads as map layers.

Run it ONCE on your own computer (it needs internet access to the Overpass API), then
commit the output files. The website itself never calls OpenStreetMap.

Setup:
    pip install osmnx geopandas shapely

Usage:
    python build_infrastructure.py                    # whole Kerala (all 14 districts)
    python build_infrastructure.py --district Kollam  # one district only (smaller file)
    python build_infrastructure.py --buffer-km 10     # include infrastructure 10 km beyond the boundary

Output (inside data/infrastructure/):
    power_lines.geojson   lines, with properties: power, voltage_kv, name, operator
    substations.geojson   points, with properties: power, voltage_kv, name, operator

Data © OpenStreetMap contributors (ODbL). The map credits OpenStreetMap automatically.
"""
import argparse
import json
import re
from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parent
BOUNDARY = ROOT / "data" / "boundary.geojson"
OUT_DIR = ROOT / "data" / "infrastructure"

TAGS = {"power": ["line", "minor_line", "substation"]}
KEEP = ["power", "voltage_kv", "name", "operator"]


def voltage_to_kv(v):
    """OSM 'voltage' is in volts and may be '110000;220000' or '110 kV'. Return the highest value in kV."""
    if v is None or (isinstance(v, float) and v != v):
        return None
    nums = []
    for part in re.split(r"[;,/]", str(v)):
        m = re.search(r"[\d.]+", part)
        if not m:
            continue
        x = float(m.group())
        if "kv" in part.lower():
            x *= 1000
        nums.append(x)
    return round(max(nums) / 1000, 1) if nums else None


def process(feats):
    """Turn the raw OSMnx result into (lines, substations) GeoDataFrames in EPSG:4326."""
    feats = feats.reset_index(drop=True)
    for col in ("name", "operator", "voltage"):
        if col not in feats.columns:
            feats[col] = None
    feats["voltage_kv"] = feats["voltage"].map(voltage_to_kv)

    # lines: keep line geometries only, drop tiny vertices to keep the file small
    lines = feats[feats.geometry.type.isin(["LineString", "MultiLineString"])
                  & feats["power"].isin(["line", "minor_line"])].copy()
    lines["geometry"] = lines.geometry.simplify(0.00005, preserve_topology=True)

    # substations: mapped as polygons or points; use a single point for each
    subs = feats[feats["power"] == "substation"].copy()
    proj = subs.to_crs(3857)
    subs["geometry"] = proj.geometry.centroid.to_crs(4326)

    return lines[KEEP + ["geometry"]], subs[KEEP + ["geometry"]]


def save(gdf, path):
    gdf = gdf.copy()
    for c in ("name", "operator"):
        gdf[c] = gdf[c].where(gdf[c].notna(), None)
    gdf["voltage_kv"] = gdf["voltage_kv"].where(gdf["voltage_kv"].notna(), None)
    gdf.to_file(path, driver="GeoJSON", COORDINATE_PRECISION=5)
    # drop null properties and whitespace to save space
    data = json.loads(path.read_text(encoding="utf-8"))
    for f in data["features"]:
        f["properties"] = {k: v for k, v in f["properties"].items() if v is not None}
    data.pop("crs", None)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"  wrote {path}  ({len(gdf)} features, {path.stat().st_size/1024:.0f} KB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--district", help="District name as in boundary.geojson (default: all of Kerala)")
    ap.add_argument("--buffer-km", type=float, default=5.0, help="Buffer around the boundary in km (default 5)")
    args = ap.parse_args()

    import osmnx as ox

    ox.settings.requests_timeout = 300
    ox.settings.log_console = True

    bnd = gpd.read_file(BOUNDARY).to_crs(4326)
    if args.district:
        sel = bnd[bnd["DISTRICT"].str.lower() == args.district.lower()]
        if sel.empty:
            raise SystemExit(f"District '{args.district}' not found. Options: {', '.join(sorted(bnd['DISTRICT']))}")
        bnd = sel
    # buffer in metres (UTM 43N covers Kerala), then back to lat/lon for the OSM query
    area = bnd.to_crs(32643).geometry.union_all().buffer(args.buffer_km * 1000)
    poly = gpd.GeoSeries([area], crs=32643).to_crs(4326).iloc[0]

    print("Downloading power features from OpenStreetMap (this can take a few minutes)...")
    feats = ox.features_from_polygon(poly, TAGS)
    print(f"  downloaded {len(feats)} raw features")

    lines, subs = process(feats)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    save(lines, OUT_DIR / "power_lines.geojson")
    save(subs, OUT_DIR / "substations.geojson")
    print("Done. Commit data/infrastructure/ together with index.html.")


if __name__ == "__main__":
    main()
