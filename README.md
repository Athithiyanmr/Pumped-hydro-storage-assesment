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

## Adding a district

1. Put the district's files in `data/<district>/` (for example `data/thrissur/pairs.geojson` and `quarries.geojson`).
2. In `index.html`, find the `DISTRICTS` registry and change the entry:

   ```js
   'Thrissur': {ready:true, folder:'data/thrissur', center:[10.52,76.21], zoom:10},
   ```
3. Commit and publish. Districts with `ready:false` show a "no data yet" message when selected.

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
| Usable volume | 80% of estimated pit volume; for a pair, the smaller usable volume governs |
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
