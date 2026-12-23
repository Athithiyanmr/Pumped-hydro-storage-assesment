# Quarry-Based Pumped Hydro Storage Assessment – Kerala

An interactive, browser-based screening tool for repurposing abandoned open-pit quarries into **closed-loop Pumped Hydro Energy Storage (PHES)**. It pairs an upper and a lower quarry, estimates the energy storage, power, and levelised cost of each pair, and lets you filter, rank, and map the results by district.

**Live demo:** https://athithiyanmr.github.io/Pumped-hydro-storage-assesment/

Prepared by **Auroville Consulting**.

---

## What it does

- Maps identified quarries (reservoirs) and candidate upper → lower pairings for a district.
- Filters pairs instantly by head, usable volume, distance, volume match, head/distance ratio and LCOE assumptions.
- Ranks pairs by energy, LCOE, head, H/D, volume or distance, with search by quarry ID.
- Shows district-level KPIs: identified reservoirs, number of pairings, total energy storage and total power.
- Shows an LCOE summary (minimum, average, maximum in ₹/kWh) for the filtered pairs.
- Opens a detail card for any selected pair (reservoir volumes, head, distance, energy, power, LCOE).
- Provides optional Insights charts: energy and number of pairs against H/D ratio, usable volume and head.
- Exports the filtered, ranked pairs to CSV.
- Displays energy in kWh, MWh or GWh, with power following the same unit (kW, MW, GW).
- Works on desktop, tablet and mobile.

## How it works

This is a **static website**: no database and no backend. The server only hands out files; all filtering, calculation, charting and map drawing run in the visitor's browser (JavaScript).

```
Browser ──requests──▶ index.html
        ──requests──▶ data/boundary.geojson, data/<district>/pairs.geojson, data/<district>/quarries.geojson
        ◀─ everything else (filters, LCOE maths, charts, map) happens locally
```

Libraries are loaded from a public CDN: [Leaflet](https://leafletjs.com) (maps) and [Chart.js](https://www.chartjs.org) (charts).

## Repository structure

```
.
├── index.html                  # the whole application
├── README.md
├── build_equipment.py          # Excel Master Table -> data/equipment.json (+ per-pair report)
├── test_build_equipment.py
├── gee/quarry_volume.js        # Google Earth Engine: quarry outlines -> volumes and levels
├── build_roads.py              # OpenStreetMap roads for the dynamic version
├── dynamic/                    # live-pairing version, with its own copy of the data
└── data/
    ├── equipment.json          # assumptions and combinations (generated)
    ├── boundary.geojson        # all 14 Kerala districts (attribute: DISTRICT)
    ├── phes.gif                # closed-loop PHES schematic
    ├── avc-logo.svg | .png     # logo (SVG preferred for sharpness)
    └── kollam/
        ├── pairs.geojson       # candidate pairs with shortest-distance links
        └── quarries.geojson    # quarry polygons
```

### Data fields

**`pairs.geojson`** (one feature per upper → lower pair, geometry = shortest-distance line)

| Property | Meaning |
|---|---|
| `pair` | Pair ID |
| `upper_uid`, `lower_uid` | Quarry IDs of the upper and lower reservoir |
| `head_m` | Elevation difference between the reservoirs (m) |
| `distance_m` | Shortest horizontal distance (m) |
| `upper_usable_m3`, `lower_usable_m3` | Usable volume of each reservoir (m³) |
| `volume_match_pct` | (smaller ÷ larger usable volume) × 100 |
| `up_status`, `lo_status` | Condition of the upper and lower reservoir: `abandoned`, `active` or `abandoned water filled` (optional; shown in the table, details panel, map and CSV) |

**`quarries.geojson`** (polygons)

| Property | Meaning |
|---|---|
| `quarry_uid` | Quarry ID (must match `upper_uid` / `lower_uid`) |
| `is_duplicate` | Features marked `yes` are ignored |
| `operating_`, `village` | Status and village (optional) |
| `volume_m3` | Excavated volume (m³), before the 80% usable share. Needed by `dynamic/` |
| `elev_min` | Lowest elevation inside the outline (m). Needed by `dynamic/` |
| `ref_mean` | Mean original ground level over the pit (m). Needed by `dynamic/` |

`dynamic/` makes the pairs in the browser from the last three fields and does not need `pairs.geojson`. The root version uses the pre-computed `pairs.geojson`.

## Run locally

The page loads data files with `fetch`, so it must be served over HTTP. Double-clicking `index.html` will not work.

```bash
cd path/to/this/folder
python3 -m http.server 8000
```

Then open <http://localhost:8000>.

## Publish

**GitHub Pages:** repository **Settings → Pages → Deploy from a branch → `main` / `(root)`**.

**Own server (e.g. Nginx on Hetzner):** copy the folder to the web root and serve it as static files.

```bash
rsync -av ./ user@your-server:/var/www/html/
```

Enable gzip for `.geojson` files to keep loading fast.

## Preparing data from Google Earth Engine

Export the layers as GeoJSON. When using a `selectors` list, include `'.geo'`, otherwise the geometry is dropped and the map will be empty.

```js
Export.table.toDrive({
  collection: pairs, description: 'pairs', fileNamePrefix: 'pairs', fileFormat: 'GeoJSON',
  selectors: ['.geo','pair','upper_uid','lower_uid','head_m','distance_m',
              'upper_usable_m3','lower_usable_m3','volume_match_pct','up_status','lo_status']
});
Export.table.toDrive({
  collection: quarries, description: 'quarries', fileNamePrefix: 'quarries', fileFormat: 'GeoJSON',
  selectors: ['.geo','quarry_uid','is_duplicate']
});
```

Coordinates should be lon/lat (EPSG:4326). The app also detects and converts Web Mercator or UTM 43N files automatically.

## Quarry volumes

`gee/quarry_volume.js` calculates the volume of any set of quarry outlines in Google Earth Engine. Use the same method settings for every district.

**Method**

1. The elevation is FABDEM (30 m, trees and buildings removed).
2. The ground in a 200 m ring around each pit, without water or other quarries, gives the original ground level.
3. That level is filled into the pit from its edge, one 30 m pixel at a time, for 20 steps. Anything not reached gets the mean level of the ring, so no part of the pit is left out.
4. Depth = original ground level − elevation (never below 0). Volume = sum of depth × pixel area.

**Flags in the CSV**

| Flag | Meaning |
|---|---|
| `NOT_FILLED` | The pit is too wide for the 20 steps: raise `fillIterations` |
| `ZERO_VOLUME` | The elevation data shows no pit |
| `TOO_SMALL` | Under 10 elevation pixels, so the volume is rough |
| `WATER` | Depth below the water surface is not counted |
| `ELEV_ESTIMATED` | No pixel centre is inside the outline, so the lowest elevation is approximate |
| `NO_RING` | No usable ground around the pit: do not use the result |

`volume_low` and `volume_high` assume that the ground level is wrong by 2 m.

**Limits**

- The volume is the rock removed, not the water a pit can hold. A pit that is open on one side holds less.
- Depth below standing water, and digging after the elevation survey, are missing.
- For shortlisted pairs, use a drone survey and measured water depths.

**Kollam correction (December 2026).** The first Kollam volumes were too low for most quarries over 4,000 m². The total rose from 1.04 to 3.51 million m³. The likely cause is that the middle of larger pits was left out. The lowest elevations were corrected from the same run. The old and new values are in `dynamic/data/kollam/quarry_volume_old_new.csv` and `quarry_elev_min_old_new.csv`. The root version still uses pairs made from the old volumes.

## Adding a district

**Dynamic version**

1. Upload the quarry outlines to Earth Engine as a zipped shapefile (**Assets → New → Shape files**). Each quarry needs a unique ID.
2. Open `gee/quarry_volume.js` in the Earth Engine Code Editor, change the settings at the top and press **Run**. In the **Tasks** tab, run both tasks.
3. Check the flagged quarries in `<district>_volumes.csv`.
4. Save `<district>_quarries.geojson` as `dynamic/data/<district>/quarries.geojson`.
5. Add the roads: `python3 build_roads.py --folder dynamic/data/<district>`.
6. In `dynamic/index.html`, change the district's entry in `DISTRICTS`:

   ```js
   'Thrissur': {ready:true, folder:'data/thrissur', center:[10.52,76.21], zoom:10},
   ```
7. Commit and publish. Districts with `ready:false` show a "no data yet" message when selected.

**Root version**

Put `pairs.geojson` and `quarries.geojson` in `data/<district>/` and change the same entry in the root `index.html`. The script that makes `pairs.geojson` is not in this repository.

## Road crossings (`dynamic/` version)

`dynamic/index.html` checks whether the straight line between two reservoirs crosses a road. The **Road constraint** dropdown offers *Avoid all roads* (default), *Avoid major roads only* and *Ignore roads*. Tracks, private access roads and footpaths are ignored.

The roads come from `dynamic/data/<district>/roads.geojson`, made once per district (© OpenStreetMap contributors, Overture Maps Foundation, ODbL). Without this file the check is switched off for that district.

```bash
pip install pyarrow shapely
python3 build_roads.py --folder dynamic/data/kollam
```

## Methodology

All values are screening-level estimates.

| Quantity | Definition |
|---|---|
| Usable volume | 80% of the excavated pit volume; for a pair, the smaller usable volume governs |
| Head (`dynamic/`) | Mid-depth level of the upper reservoir − mid-depth level of the lower one. Mid-depth level = (`elev_min` + `ref_mean`) ÷ 2 |
| Energy storage | `E = ρ · g · H · V` (gross), with `H` in m and `V` in m³ |
| Power | `P = E ÷ 6 h` (6-hour discharge) |
| Volume match | `(smaller usable volume ÷ larger usable volume) × 100` |
| H/D ratio | `Head ÷ Distance × 100` |

All assumptions and the 35 pump/turbine combinations come from the `Master Table` sheet of the PSH workbook (INR). Section 3 of that sheet lists the calculation steps.

**Selection:** a combination matches when the head is inside both head ranges and the calculated generating power and pump motor power are inside their ranges. The lowest LCOE wins.

```
P_gen   = g × V/(t_dis × 3600) × H(1 − loss) × η_t × η_gen × η_elec
η_rt    = η_p η_motor η_t η_gen η_elec² (1 − loss)/(1 + loss)
P_motor = P_gen × t_dis / η_rt / t_charge
E_year  = P_gen × t_dis × cycles × availability
equip   = P_gen × turbine ₹/kW + P_motor × pump ₹/kW    (one unit: max(P) × unit ₹/kW)
CAPEX   = (equip × (1 + BoP) + reservoir cost) × (1 + indirect) × (1 + contingency)
LCOE    = [CAPEX(CRF + O&M) + equip × Σ(1+r)^(−kR) × CRF + E_year/η_rt × price] / E_year + variable O&M
```

The dashboard's Energy and Power totals remain gross (`ρgHV`, before losses).

## Updating the equipment table

```bash
python3 build_equipment.py MASTER.xlsx --out data/equipment.json \
    --pairs data/kollam/pairs.geojson --report data/kollam/pairs_equipment.csv
python3 -m pytest -q   # checks the sheet's example case; update it if inputs change
```

Charging price, project life and cycles can also be edited in the app.

## Notes and limitations

- Results are for **preliminary screening**, not detailed design. Geology, hydrology, land ownership, environmental and grid constraints are not assessed.
- The Google hybrid basemap used in some builds is intended for internal use. For a public deployment, use a licensed basemap (for example Esri imagery with attribution, or a Google Maps API key).
- The GeoJSON data files in `data/` are downloadable by anyone with the link when the site is public.

## Tech stack

HTML, CSS and vanilla JavaScript · [Leaflet](https://leafletjs.com) · [Chart.js](https://www.chartjs.org) · Data prepared in Google Earth Engine.

## License

Add a license before sharing the code or data more widely (for example MIT for code, CC BY 4.0 for data), and confirm usage terms for any third-party data used to derive the quarry layers.

## Contact

Auroville Consulting
