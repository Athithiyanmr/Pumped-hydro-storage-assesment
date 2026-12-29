# Quarry-Based Pumped Hydro Storage Assessment – Kerala

An interactive, browser-based screening tool for repurposing abandoned open-pit quarries into **closed-loop Pumped Hydro Energy Storage (PHES)**. It pairs an upper and a lower quarry, estimates the energy storage, power, and levelised cost of each pair, and lets you filter, rank, and map the results by district.

**Live demo:** https://athithiyanmr.github.io/Pumped-hydro-storage-assesment/

Prepared by **Auroville Consulting**.

---

## What it does

- Maps identified quarries (reservoirs) and pairs them live, upper → lower, in the browser.
- Works out the water each quarry can hold, with no wall or a wall of up to 5 m, and pairs again for the height you choose.
- Pairs by head, usable volume, distance, volume match, distance/head ratio, quarry status and road crossings. The LCOE assumptions can be edited.
- Ranks pairs by energy, LCOE, head, D/H or distance, with search by quarry ID.
- Shows district-level KPIs: identified reservoirs, number of pairings, total energy storage and total power.
- Shows an LCOE summary (minimum, average, maximum in ₹/kWh) for the filtered pairs.
- Opens a detail card for any selected pair (reservoir volumes, head, distance, energy, power, LCOE).
- Provides optional charts: energy and average D/H at each LCOE, and energy in each D/H range.
- Exports the ranked pairs to CSV, and copies a link that keeps the current settings.
- Displays energy in kWh, MWh or GWh, with power following the same unit (kW, MW, GW).
- Works on desktop, tablet and mobile.

## How it works

This is a **static website**: no database and no backend. The server only hands out files; all filtering, calculation, charting and map drawing run in the visitor's browser (JavaScript).

```
Browser ──requests──▶ index.html
        ──requests──▶ data/boundary.geojson, data/<district>/quarries.geojson, data/<district>/road_crossings.json
        ◀─ everything else (filters, LCOE maths, charts, map) happens locally
```

Libraries are loaded from a public CDN: [Leaflet](https://leafletjs.com) (maps) and [Chart.js](https://www.chartjs.org) (charts).

## Repository structure

```
.
├── index.html                      # the dashboard: pairs are made live in the browser
├── dynamic/index.html              # sends old /dynamic/ links to the main page
├── data/
│   ├── equipment.json              # assumptions and combinations (generated)
│   ├── boundary.geojson            # all 14 Kerala districts (attribute: DISTRICT)
│   ├── kerala.geojson             # state outline, loaded for All Kerala
│   ├── village.geojson             # villages, used by scripts/add_villages.py
│   ├── infrastructure/             # power lines and substations (not used by the page yet)
│   ├── phes.gif, avc-logo.svg|png  # schematic and logo
│   └── kollam/                     # one folder per district
│       ├── quarries.geojson        # quarry outlines, volumes and levels
│       ├── pairs.geojson           # back-up pairs without a wall, used only if quarries have no water volumes (generated)
│       ├── pairs_equipment.csv     # best pump / turbine per pair (generated)
│       ├── road_crossings.json     # roads between every two quarries, for the road constraint (generated)
│       └── roads.geojson           # roads for the Roads map layer (generated)
├── scripts/                        # run from the project folder, e.g. python3 scripts/build_pairs.py
│   ├── earth_engine/quarry_volume.js   # quarry outlines -> excavated volumes and levels
│   ├── earth_engine/elevation_download.js  # elevation file for build_water_volumes.py
│   ├── build_water_volumes.py      # quarries.geojson + elevation -> water with a 0 to 5 m wall
│   ├── build_pairs.py              # quarries.geojson -> pairs.geojson
│   ├── build_roads.py              # OpenStreetMap roads, and the road crossings
│   ├── build_road_crossings.py     # quarries + roads -> road_crossings.json
│   ├── build_equipment.py          # Excel Master Table -> data/equipment.json
│   ├── build_infrastructure.py     # OpenStreetMap power lines and substations
│   ├── add_villages.py             # adds village names to quarries and pairs
│   └── test_build_equipment.py
└── docs/kollam-corrections/        # old and new Kollam values (December 2026)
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
| `volume_m3` | Excavated volume (m³), the rock dug out. Shown for information, not used for the pairs |
| `water_m3_0m` | Water the quarry can hold without a wall (m³), before the 80% usable share. Needed to make the pairs |
| `water_m3_1m` … `water_m3_5m` | The same with a wall of 1 to 5 m. Needed to make the pairs |
| `wall_len_1m` … `wall_len_5m` | Length of that wall (m) |
| `elev_min` | Lowest elevation inside the outline (m). Needed to make the pairs |
| `ref_mean` | Mean original ground level over the pit (m). Needed to make the pairs |

The page makes the pairs from the water volumes, `elev_min` and `ref_mean`. `pairs.geojson` is used only when a district's quarries do not have them.

The earlier main page, with pre-computed pairs, was replaced by the dynamic version on 23 December 2026. It is still in the git history (commit `42bf84d`).

## Run locally

The page loads data files with `fetch`, so it must be served over HTTP. Double-clicking `index.html` will not work.

```bash
cd path/to/this/folder
python3 -m http.server 8000
```

Then open <http://localhost:8000>. Start the server in the project folder, not inside `dynamic/`.

## Publish

**GitHub Pages:** repository **Settings → Pages → Deploy from a branch → `main` / `(root)`**.

**Own server (e.g. Nginx on Hetzner):** copy the folder to the web root and serve it as static files.

```bash
rsync -av ./ user@your-server:/var/www/html/
```

Enable gzip for `.geojson` files to keep loading fast.

## Quarry volumes

`scripts/earth_engine/quarry_volume.js` calculates the volume of any set of quarry outlines in Google Earth Engine. Use the same method settings for every district.

**Method**

1. The elevation is FABDEM (30 m, trees and buildings removed).
2. The ground in a 200 m ring around each pit, without water or other quarries, gives the original ground level.
3. That level is filled into the pit from its edge, one 30 m pixel at a time, for 20 steps. Anything not reached gets the mean level of the ring, so no part of the pit is left out.
4. Depth = original ground level − elevation (never below 0). Volume = sum of depth × pixel area. Pixels along the pit edge are counted for the part inside the outline, as well as the pixels fully inside.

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

**Kollam volumes in use (since 29 December 2026).** The dashboard uses the output of `scripts/earth_engine/quarry_volume.js` (total 3.51 million m³). This is the rock dug out, not the water a pit can hold.

- The first Kollam volumes (total 1.04 million m³) were too low for most quarries over 4,000 m². They match a calculation that counts only the pixels along the pit edge and leaves out those fully inside.
- The first volumes were used again for a short time on 29 December 2026 (commit `5575d3c`).
- Both sets are in `docs/kollam-corrections/quarry_volume_old_new.csv`: `volume_m3_new` is in use, `volume_m3_old` is the first set.
- The lowest elevations (`elev_min`) and the original ground levels (`ref_mean`) also come from the script. Their old and new values are in the same folder.

## Water volumes and walls

`scripts/build_water_volumes.py` works out how much water each quarry can hold, from the same FABDEM elevation.

- **No wall:** water rises until it runs out over the lowest point of the rim.
- **With a wall of 1 to 5 m:** the pit gets one reservoir, placed where it gains the most water. No part of the wall is higher than the chosen height. If part of the pit is too low, the wall crosses the pit to shut that part off.

| Kollam, 121 quarries | No wall | 1 m | 2 m | 3 m | 4 m | 5 m |
|---|---|---|---|---|---|---|
| Water (million m³) | 0.27 | 0.62 | 1.09 | 1.63 | 2.22 | 2.88 |

**Limits**

- These are rough: the elevation has one height per 30 m, so a narrow rim can be missed.
- Where a pit already has water, only the space above the water surface is counted.
- Water is counted up to the top of the wall, with no safety margin.
- The wall cost is a rough screening value, see below.
- The head does not change with the wall: it stays the difference between the mid-depth levels.

**Wall cost.** Choosing a wall height sets the **Reservoir cost** to ₹900 per m³ of usable volume, and no wall sets it to ₹0. You can type your own value. The cost is charged for both reservoirs of a pair.

- It comes from ₹12,000 per m² of wall face, about the middle of a [published range](https://constructionestimatorindia.com/retaining-wall-design-and-estimation-cost/) for retaining walls. A wall that holds water can cost more.
- It is the middle value of the Kollam pairs, rounded. It is about the same for 1 to 5 m, because the water grows with the wall. The total cost of a pair still rises with the height.
- Single pairs differ a lot: from about ₹130 to ₹2,000 per m³. Check the walls of a shortlisted pair one by one.

## Adding a district

1. Upload the quarry outlines to Earth Engine as a zipped shapefile (**Assets → New → Shape files**). Each quarry needs a unique ID.
2. Open `scripts/earth_engine/quarry_volume.js` in the Earth Engine Code Editor, change the settings at the top and press **Run**. In the **Tasks** tab, run both tasks.
3. Check the flagged quarries in `<district>_volumes.csv`.
4. Save `<district>_quarries.geojson` as `data/<district>/quarries.geojson`.
5. Run `scripts/earth_engine/elevation_download.js` for the district, download the file, and add the water volumes:

   ```bash
   pip install numpy scipy shapely rasterio
   python3 scripts/build_water_volumes.py --folder data/<district> --elevation <file>.tif
   ```
6. Make the road files:

   ```bash
   pip install shapely pyarrow
   python3 scripts/build_roads.py --folder data/<district>
   ```
7. Change the district's entry in `DISTRICTS`, in `index.html`:

   ```js
   'Thrissur': {ready:true, folder:'data/thrissur', center:[10.52,76.21], zoom:10},
   ```
8. Commit and publish. Districts with `ready:false` show a "no data yet" message when selected.

## Road crossings

The page checks whether the straight line between two reservoirs crosses a road. The **Road constraint** dropdown offers *Avoid all roads* (default), *Avoid major roads only* and *Ignore roads*. Tracks, private access roads and footpaths are ignored.

The roads come from `data/<district>/roads.geojson`, made once per district (© OpenStreetMap contributors, Overture Maps Foundation, ODbL). The file is large, so the page only downloads it when the **Roads** map layer is switched on.

For the check itself, the page reads `road_crossings.json`, a small file with the number of roads between every two quarries. `build_roads.py` makes it too. Run `python3 scripts/build_road_crossings.py --folder data/<district>` again when quarries are added or removed or an outline changes. If you forget, the page notices and counts the crossings from `roads.geojson`: the pairs stay correct, but the page opens more slowly. If both files are missing, the check is switched off for that district.

```bash
pip install pyarrow shapely
python3 scripts/build_roads.py --folder data/kollam
```

## Methodology

All values are screening-level estimates.

| Quantity | Definition |
|---|---|
| Usable volume | 80% of the water the quarry can hold with the chosen wall height; for a pair, the smaller usable volume governs |
| Head | Mid-depth level of the upper reservoir − mid-depth level of the lower one. Mid-depth level = (`elev_min` + `ref_mean`) ÷ 2 |
| Energy storage | `E = ρ · g · H · V` (gross), with `H` in m and `V` in m³ |
| Power | `P = E ÷ 6 h` (6-hour discharge) |
| Volume match | `(smaller usable volume ÷ larger usable volume) × 100` |
| D/H ratio | `Distance ÷ Head` (lower is better) |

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
python3 scripts/build_equipment.py MASTER.xlsx --out data/equipment.json \
    --pairs data/kollam/pairs.geojson --report data/kollam/pairs_equipment.csv
python3 -m pytest -q   # checks the sheet's example case; update it if inputs change
```

Charging price, project life and cycles can also be edited in the app.

## Notes and limitations

- Results are for **preliminary screening**, not detailed design. Geology, hydrology, land ownership, environmental and grid constraints are not assessed.
- The satellite background is Esri World Imagery (Wayback release of 31 July 2025). The elevation colours are SRTM-based and are for display only; the volumes use FABDEM.
- The GeoJSON data files in `data/` are downloadable by anyone with the link when the site is public.

## Tech stack

HTML, CSS and vanilla JavaScript · [Leaflet](https://leafletjs.com) · [Chart.js](https://www.chartjs.org) · Data prepared in Google Earth Engine.

## License

Add a license before sharing the code or data more widely (for example MIT for code, CC BY 4.0 for data), and confirm usage terms for any third-party data used to derive the quarry layers.

## Contact

Auroville Consulting
