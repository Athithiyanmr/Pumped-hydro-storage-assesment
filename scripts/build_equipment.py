#!/usr/bin/env python3
"""Build data/equipment.json from the PSH "Master Table" workbook (INR costs).

Usage:
  python3 scripts/build_equipment.py MASTER.xlsx --out data/equipment.json \
      --pairs data/kollam/pairs.geojson --report data/kollam/pairs_equipment.csv

Inputs (column D) and the 35 combinations are read from the sheet, so edit the
workbook and re-run. The maths follows section 3 of the sheet; index.html mirrors it.
Requires Python 3.8+ and openpyxl.
"""
import argparse, csv, datetime, json
from pathlib import Path

import openpyxl

SHEET = "Master Table"
# name -> (row in column D, start of the column B label, used to detect moved rows)
INPUTS = {
    "discharge_hours": (7, "discharge duration"), "charge_hours": (8, "charge (pumping)"),
    "cycles": (9, "full charge-discharge"), "availability": (10, "plant availability"),
    "charge_price": (11, "price paid for charging"), "discount_rate": (12, "discount rate"),
    "project_life": (13, "project life"), "new_reservoirs": (14, "number of reservoirs"),
    "motor_eff": (15, "motor efficiency"), "generator_eff": (16, "generator efficiency"),
    "electrical_eff": (17, "electrical equipment"), "head_loss": (18, "hydraulic head loss"),
    "bop_factor": (19, "balance-of-plant"), "reservoir_cost_m3": (20, "reservoir construction"),
    "indirect": (21, "indirect costs"), "contingency": (22, "contingency"),
    "fixed_om": (23, "fixed operation"), "variable_om": (24, "variable operation"),
    "replacement": (25, "include machine replacement"), "g": (26, "gravitational"),
}
# key -> start of the header text in the master table
COLUMNS = {
    "id": "combination number", "config": "configuration", "pump": "pump (or pumping",
    "turbine": "turbine (or generating", "machines": "number of machines",
    "pumpMin": "pump head range - minimum", "pumpMax": "pump head range - maximum",
    "turbMin": "turbine head range - minimum", "turbMax": "turbine head range - maximum",
    "genMinKW": "turbine power range - minimum", "genMaxKW": "turbine power range - maximum",
    "motorMinKW": "pump motor power range - minimum", "motorMaxKW": "pump motor power range - maximum",
    "etaP": "pump efficiency", "etaT": "turbine efficiency", "pumpCost": "pump equipment cost",
    "turbCost": "turbine equipment cost", "life": "machine design life",
}
TEXT = {"config", "pump", "turbine"}


def read_workbook(path):
    """Return (assumptions, combos). Raises ValueError if the layout or a value is wrong."""
    ws = openpyxl.load_workbook(path, data_only=True)[SHEET]
    inputs = {}
    for key, (row, label) in INPUTS.items():
        found, value = str(ws.cell(row, 2).value).strip().lower(), ws.cell(row, 4).value
        if not found.startswith(label) or not isinstance(value, (int, float)):
            raise ValueError(f"row {row}: expected a number for '{label}', got '{found}' = {value!r}")
        inputs[key] = value
    header = next((r for r in ws.iter_rows()
                   if str(r[0].value).strip().lower() == "combination number"), None)
    if header is None:
        raise ValueError("master table header not found")
    cols = {}
    for key, start in COLUMNS.items():
        cell = next((c for c in header if str(c.value).strip().lower().startswith(start)), None)
        if cell is None:
            raise ValueError(f"missing column '{start}'")
        cols[key] = cell.column
    combos, row = [], header[0].row + 1
    while isinstance(ws.cell(row, cols["id"]).value, int):
        c = {k: ws.cell(row, n).value for k, n in cols.items()}
        bad = [k for k, v in c.items() if k not in TEXT and not isinstance(v, (int, float))]
        if bad or not (0 < c["etaP"] <= 1 and 0 < c["etaT"] <= 1) or c["life"] <= 0:
            raise ValueError(f"combination {c['id']}: invalid values {bad}")
        combos.append(c)
        row += 1
    if not combos or len({c["id"] for c in combos}) != len(combos):
        raise ValueError("no combinations, or duplicate combination numbers")
    return inputs, combos


def evaluate(c, head, volume, a):
    """Sheet columns X..AU for one combination; None if it does not match the site."""
    if not max(c["pumpMin"], c["turbMin"]) <= head <= min(c["pumpMax"], c["turbMax"]):
        return None
    eta_rt = (c["etaP"] * c["etaT"] * a["motor_eff"] * a["generator_eff"] * a["electrical_eff"] ** 2
              * (1 - a["head_loss"]) / (1 + a["head_loss"]))
    gen = (a["g"] * volume / (a["discharge_hours"] * 3600) * head * (1 - a["head_loss"])
           * c["etaT"] * a["generator_eff"] * a["electrical_eff"])
    motor = gen * a["discharge_hours"] / eta_rt / a["charge_hours"]
    if not (c["genMinKW"] <= gen <= c["genMaxKW"] and c["motorMinKW"] <= motor <= c["motorMaxKW"]):
        return None
    r, n = a["discount_rate"], a["project_life"]
    crf = 1 / n if r == 0 else r * (1 + r) ** n / ((1 + r) ** n - 1)
    energy = gen * a["discharge_hours"] * a["cycles"] * a["availability"]
    equip = (max(gen, motor) * c["turbCost"] if c["machines"] == 1
             else gen * c["turbCost"] + motor * c["pumpCost"])
    capex = ((equip * (1 + a["bop_factor"]) + a["new_reservoirs"] * volume * a["reservoir_cost_m3"])
             * (1 + a["indirect"]) * (1 + a["contingency"]))
    replace, year = 0.0, c["life"]
    while a["replacement"] and year < n:
        replace += (1 + r) ** -year
        year += c["life"]
    annual = (capex * (crf + a["fixed_om"]) + equip * replace * crf
              + energy / eta_rt * a["charge_price"])
    return {"lcoe": annual / energy + a["variable_om"], "capex": capex, "gen_kW": gen,
            "motor_kW": motor, "annual_kWh": energy, "round_trip": eta_rt}


def best_combo(combos, head, volume, a):
    """Lowest-LCOE matching combination (ties: first in table), or (None, None)."""
    found = [(c, e) for c in combos if (e := evaluate(c, head, volume, a))]
    return min(found, key=lambda x: x[1]["lcoe"]) if found else (None, None)


def pair_report(a, combos, pairs_path, report_path):
    features = json.loads(Path(pairs_path).read_text(encoding="utf-8"))["features"]
    rows = []
    for f in features:
        q = f["properties"]
        head = float(q["head_m"])
        volume = min(float(q["upper_usable_m3"]), float(q["lower_usable_m3"]))
        c, e = best_combo(combos, head, volume, a)
        row = {"pair": q.get("pair"), "upper": q.get("upper_uid"), "lower": q.get("lower_uid"),
               "head_m": head, "usable_m3": volume, "combination": c["id"] if c else "",
               "pump": c["pump"] if c else "", "turbine": c["turbine"] if c else ""}
        for k in ("gen_kW", "motor_kW", "annual_kWh", "round_trip", "capex", "lcoe"):
            row[k] = round(e[k], 3) if e else ""
        rows.append(row)
    with open(report_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{sum(bool(r['combination']) for r in rows)} of {len(rows)} pairs have a match -> {report_path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("excel")
    ap.add_argument("--out", default="data/equipment.json")
    ap.add_argument("--pairs")
    ap.add_argument("--report", default="pairs_equipment.csv")
    args = ap.parse_args()
    a, combos = read_workbook(args.excel)
    meta = {"source_file": Path(args.excel).name, "currency": "INR",
            "generated": datetime.date.today().isoformat(), "count": len(combos)}
    Path(args.out).write_text(json.dumps({"meta": meta, "assumptions": a, "combos": combos},
                                         ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(combos)} combinations -> {args.out}")
    if args.pairs:
        pair_report(a, combos, args.pairs, args.report)


if __name__ == "__main__":
    main()
