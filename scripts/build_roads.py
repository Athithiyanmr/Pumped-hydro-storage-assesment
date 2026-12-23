#!/usr/bin/env python3
"""
Extract the road network around a district's quarries from OpenStreetMap data and save it as a
GeoJSON file, then count the roads between every two quarries (build_road_crossings.py). The web app reads the counts
to test whether the line between two reservoirs crosses a road, and the roads themselves for the Roads map layer.

The roads are read from the Overture Maps "transportation" release, a free monthly copy of the
OpenStreetMap road network on Amazon S3 (no account needed). Only the part of the file that covers
the quarries is downloaded. Run it once per district, then commit the output.

Setup:
    pip install pyarrow shapely

Usage:
    python3 scripts/build_roads.py                                  # Kollam, latest release
    python3 scripts/build_roads.py --folder data/thrissur   # another district

Input:   <folder>/quarries.geojson   (lon/lat)
Output:  <folder>/roads.geojson      one MultiLineString per road class, with properties:
    k     "major"  motorway, trunk, primary, secondary (national / state highways, major district roads)
          "local"  tertiary, unclassified, residential, living street (village and town roads)
    c     the OpenStreetMap road class
         <folder>/road_crossings.json   roads crossed between every two quarries, see build_road_crossings.py
Tracks, service / private access roads and footpaths are left out on purpose.

Data © OpenStreetMap contributors, Overture Maps Foundation (ODbL).
"""
import argparse
import json
import re
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as pafs
import shapely

import build_road_crossings

ROOT = Path(__file__).resolve().parents[1]
BUCKET = "overturemaps-us-west-2"
MAJOR = {"motorway", "trunk", "primary", "secondary"}
LOCAL = {"tertiary", "unclassified", "residential", "living_street", "unknown"}
PAD = 0.01           # degrees (about 1 km) around the quarries, so the map layer does not stop at their edge
SIMPLIFY = 0.00001   # degrees (about 1 m)


def latest_release():
    url = f"https://{BUCKET}.s3.us-west-2.amazonaws.com/?list-type=2&delimiter=/&prefix=release/"
    with urllib.request.urlopen(url, timeout=60) as r:
        found = re.findall(r"<Prefix>release/([^/<]+)/</Prefix>", r.read().decode())
    if not found:
        raise SystemExit("No Overture release found.")
    return max(found)


def bounds(path):
    """Bounding box of all quarries, padded."""
    fc = json.loads(path.read_text(encoding="utf-8"))
    geoms = [shapely.geometry.shape(f["geometry"]) for f in fc["features"] if f.get("geometry")]
    x0, y0, x1, y1 = shapely.total_bounds(geoms)
    if not (-180 <= x0 and x1 <= 180 and -90 <= y0 and y1 <= 90):
        raise SystemExit("quarries.geojson must be in lon/lat (EPSG:4326).")
    return x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD


def read_segments(release, box):
    x0, y0, x1, y1 = box
    fs = pafs.S3FileSystem(anonymous=True, region="us-west-2")
    data = ds.dataset(f"{BUCKET}/release/{release}/theme=transportation/type=segment/", filesystem=fs, format="parquet")
    f = pc.field
    where = ((f("bbox", "xmin") <= x1) & (f("bbox", "xmax") >= x0) & (f("bbox", "ymin") <= y1) & (f("bbox", "ymax") >= y0)
             & (f("subtype") == "road"))
    return data.to_table(columns=["geometry", "class", "sources"], filter=where).to_pylist()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", default="data/kollam", help="district folder that holds quarries.geojson")
    ap.add_argument("--release", help="Overture release, e.g. 2026-12-16.0 (default: the latest)")
    args = ap.parse_args()

    folder = ROOT / args.folder
    box = bounds(folder / "quarries.geojson")
    release = args.release or latest_release()
    print(f"Reading roads from Overture release {release} (this can take a few minutes)...")
    rows = read_segments(release, box)
    print("  classes:", dict(Counter(r["class"] for r in rows).most_common()))
    print("  sources:", dict(Counter(s["dataset"] for r in rows for s in (r["sources"] or [])).most_common()))

    by_class = defaultdict(list)
    for r in rows:
        if any(s["dataset"] != "OpenStreetMap" for s in (r["sources"] or [])):
            continue        # a few roads come from TomTom without a road type
        if r["class"] in MAJOR or r["class"] in LOCAL:
            by_class[r["class"]].append(shapely.from_wkb(r["geometry"]))
    if not by_class:
        raise SystemExit("No roads found in this area.")

    # one MultiLineString per road class, with touching pieces joined, keeps the file small
    feats = []
    for cls, lines in sorted(by_class.items()):
        merged = shapely.line_merge(shapely.multilinestrings(lines)).simplify(SIMPLIFY)
        parts = [[[round(x, 5), round(y, 5)] for x, y in g.coords] for g in shapely.get_parts(merged)]
        feats.append({"type": "Feature", "properties": {"k": "major" if cls in MAJOR else "local", "c": cls},
                      "geometry": {"type": "MultiLineString", "coordinates": parts}})

    out = folder / "roads.geojson"
    fc = {"type": "FeatureCollection", "source": f"OpenStreetMap contributors, Overture Maps Foundation {release} (ODbL)", "features": feats}
    out.write_text(json.dumps(fc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"  wrote {out}  ({', '.join(by_class)}; {out.stat().st_size / 1024:.0f} KB)")
    build_road_crossings.build(folder)


if __name__ == "__main__":
    main()
