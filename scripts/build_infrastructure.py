#!/usr/bin/env python3
"""
Download power infrastructure (transmission lines and substations) from OpenStreetMap
through the Overpass API and save it as small GeoJSON files that the web app loads as map layers.

Run it ONCE on your own computer (it needs internet access to the Overpass API), then
commit the output files. The website itself never calls OpenStreetMap.

Setup:
    pip install geopandas shapely requests

Usage:
    python3 scripts/build_infrastructure.py                    # whole Kerala (all 14 districts)
    python3 scripts/build_infrastructure.py --district Kollam  # one district only (smaller file)
    python3 scripts/build_infrastructure.py --buffer-km 10     # include infrastructure 10 km beyond the boundary

Output (inside data/infrastructure/):
    power_lines.geojson   lines, with properties: power, voltage_kv, name, operator
    substations.geojson   points, with properties: power, voltage_kv, name, operator

Data © OpenStreetMap contributors (ODbL). The map credits OpenStreetMap automatically.
"""
import argparse
import json
import re
import time
from pathlib import Path

import geopandas as gpd
import requests
from shapely.geometry import LineString, Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
BOUNDARY = ROOT / "data" / "boundary.geojson"
OUT_DIR = ROOT / "data" / "infrastructure"

KEEP = ["power", "voltage_kv", "name", "operator"]
MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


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


def build_query(bbox):
    """Lightweight query: only ways (lines, substation areas) and substation nodes, geometry returned inline."""
    s, w, n, e = bbox
    b = f"({s:.5f},{w:.5f},{n:.5f},{e:.5f})"
    return (f'[out:json][timeout:180];(way["power"~"^(line|minor_line)$"]{b};'
            f'way["power"="substation"]{b};node["power"="substation"]{b};);out geom tags;')


def fetch(query, servers, tries=3):
    """POST the query, trying each server in turn, with a pause and retry when a server is busy."""
    for url in servers:
        for attempt in range(1, tries + 1):
            print(f"Requesting {url} (attempt {attempt}/{tries})...")
            try:
                r = requests.post(url, data={"data": query}, timeout=240,
                                  headers={"User-Agent": "phes-kerala-infrastructure-builder/1.0"})
                if r.status_code == 200:
                    j = r.json()
                    if "elements" in j and "runtime error" not in str(j.get("remark", "")):
                        return j["elements"]
                    print("  server reported:", str(j.get("remark", "no elements"))[:160])
                else:
                    print(f"  HTTP {r.status_code}")
            except Exception as e:  # timeout, bad JSON, connection problem
                print(f"  {type(e).__name__}: {str(e)[:120]}")
            if attempt < tries:
                wait = 20 * attempt
                print(f"  waiting {wait} s before retrying...")
                time.sleep(wait)
        print(f"  giving up on {url}, trying the next server")
    raise SystemExit("All Overpass servers failed. Wait a few minutes and run again (or use --district for a smaller area).")


def parse_elements(elements):
    """Overpass JSON elements -> GeoDataFrame (EPSG:4326) with power, voltage, name, operator."""
    rows = []
    for el in elements:
        tags = el.get("tags", {})
        if el["type"] == "node":
            geom = Point(el["lon"], el["lat"])
        elif el["type"] == "way" and len(el.get("geometry", [])) >= 2:
            pts = [(p["lon"], p["lat"]) for p in el["geometry"]]
            closed = pts[0] == pts[-1] and len(pts) >= 4
            geom = Polygon(pts) if (closed and tags.get("power") == "substation") else LineString(pts)
        else:
            continue
        rows.append({"power": tags.get("power"), "voltage": tags.get("voltage"),
                     "name": tags.get("name") or tags.get("name:en"), "operator": tags.get("operator"), "geometry": geom})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)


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
    if len(subs):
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
    ap.add_argument("--overpass-url", help="Use only this Overpass endpoint, e.g. https://overpass-api.de/api/interpreter")
    args = ap.parse_args()

    bnd = gpd.read_file(BOUNDARY).to_crs(4326)
    if args.district:
        sel = bnd[bnd["DISTRICT"].str.lower() == args.district.lower()]
        if sel.empty:
            raise SystemExit(f"District '{args.district}' not found. Options: {', '.join(sorted(bnd['DISTRICT']))}")
        bnd = sel
    # buffer in metres (UTM 43N covers Kerala), then back to lat/lon
    area = bnd.to_crs(32643).geometry.union_all().buffer(args.buffer_km * 1000)
    poly = gpd.GeoSeries([area], crs=32643).to_crs(4326).iloc[0]
    minx, miny, maxx, maxy = poly.bounds

    servers = MIRRORS
    if args.overpass_url:
        u = args.overpass_url.rstrip("/")
        servers = [u if u.endswith("/interpreter") else u + "/interpreter"]
    print("Downloading power features from OpenStreetMap (this can take a minute or two)...")
    elements = fetch(build_query((miny, minx, maxy, maxx)), servers)
    feats = parse_elements(elements)
    feats = feats[feats.intersects(poly)]          # keep only what touches the (buffered) boundary
    print(f"  downloaded {len(elements)} elements, {len(feats)} inside the area")
    if feats.empty:
        raise SystemExit("No power features found in this area.")

    lines, subs = process(feats)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    save(lines, OUT_DIR / "power_lines.geojson")
    save(subs, OUT_DIR / "substations.geojson")
    print("Done. Commit data/infrastructure/ together with index.html.")


if __name__ == "__main__":
    main()
