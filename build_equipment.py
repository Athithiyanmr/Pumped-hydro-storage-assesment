#!/usr/bin/env python3
"""
build_equipment.py  --  Equipment table (Excel) -> data/equipment.json  (+ optional per-pair report)

WHAT IT DOES
  1. Reads the pump / turbine combination table (US$ costs) from an Excel file.
  2. Validates it (head ranges, efficiencies, costs, duplicate IDs).
  3. Converts US$ costs to INR with the exchange rate you give.
  4. Writes data/equipment.json, which the dashboard (index.html) loads.
  5. (optional) For every quarry pair in pairs.geojson, picks the cheapest valid
     pump + turbine combination for that pair's head and writes a CSV report.
     The dashboard uses the SAME maths, so this CSV is a cross-check.

USAGE
  python3 build_equipment.py LCOE_demo_data.xlsx --rate 92.97
  python3 build_equipment.py LCOE_demo_data.xlsx --rate 92.97 \
        --pairs data/kollam/pairs.geojson --report data/kollam/pairs_equipment.csv

REQUIRES  Python 3.8+ and openpyxl  (pip install openpyxl)

SELECTION LOGIC (per pair, head H in metres)
  A combination is VALID if H lies inside BOTH the pump head range and the turbine head range.
  For each valid combination:
      E_gross      = 2.725e-6 * H * V_limiting          [MWh]  (V = smaller usable volume, m3)
      P_hyd        = E_gross / discharge_hours           [kW]
      P_generator  = P_hyd * turbine_efficiency          [kW]
      P_motor      = (E_gross / pump_hours) / pump_eff   [kW]
      CAPEX        = P_motor * pump_cost + P_generator * turbine_cost         (2 machines)
                   = unit_cost * max(P_motor, P_generator)                    (1 combined unit)
      CRF          = r (1+r)^n / ((1+r)^n - 1)
      Delivered    = E_gross * 1000 * turbine_eff * cycles_per_year           [kWh/yr]
      LCOE         = CAPEX * (CRF + O&M%) / Delivered + charging_cost / (pump_eff * turbine_eff)
  The combination with the LOWEST LCOE is chosen (ties: lower CAPEX).
  Pairs whose head is outside every valid range get no combination (LCOE blank).
"""
import argparse, csv, datetime, json, sys

try:
    import openpyxl
except ImportError:
    sys.exit("openpyxl is required:  pip install openpyxl")

RHO_G = 2.725e-6  # MWh per (m * m3)

# header text (lower-case, partial match) -> field name
COLUMNS = [
    ("combination number",            "id"),
    ("configuration",                 "config"),
    ("pump (or pumping machine)",     "pump"),
    ("turbine (or generating",        "turbine"),
    ("number of machines",            "machines"),
    ("pump head range - minimum",     "pumpMin"),
    ("pump head range - maximum",     "pumpMax"),
    ("turbine head range - minimum",  "turbMin"),
    ("turbine head range - maximum",  "turbMax"),
    ("pump efficiency",               "etaP"),
    ("turbine efficiency",            "etaT"),
    ("pump equipment cost",           "pumpCostUSD"),
    ("turbine equipment cost",        "turbCostUSD"),
]


def read_table(path):
    ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    headers = {}
    for c in ws[1]:
        if c.value is None:
            continue
        h = str(c.value).strip().lower()
        for key, field in COLUMNS:
            if h.startswith(key) and field not in headers.values():
                if field in ("pumpCostUSD", "turbCostUSD") and "us$" not in h:
                    continue          # only the US$ columns (ignore any ₹ columns added later)
                headers[c.column] = field
                break
    missing = [f for _, f in COLUMNS if f not in headers.values()]
    if missing:
        sys.exit(f"Missing columns in the Excel header row: {missing}")
    rows = []
    for r in ws.iter_rows(min_row=2):
        rec = {headers[c.column]: c.value for c in r if c.column in headers}
        if rec.get("id") is None:
            continue
        rows.append(rec)
    return rows


def validate(rows):
    errs, seen = [], set()
    for r in rows:
        i = r["id"]
        if i in seen:
            errs.append(f"duplicate combination number {i}")
        seen.add(i)
        for k in ("pumpMin", "pumpMax", "turbMin", "turbMax", "etaP", "etaT", "pumpCostUSD", "turbCostUSD", "machines"):
            if not isinstance(r[k], (int, float)):
                errs.append(f"#{i}: '{k}' is not a number ({r[k]!r})")
        if errs and errs[-1].startswith(f"#{i}"):
            continue
        if r["pumpMin"] > r["pumpMax"] or r["turbMin"] > r["turbMax"]:
            errs.append(f"#{i}: head range minimum is above maximum")
        for k in ("etaP", "etaT"):
            if not 0 < r[k] <= 1:
                errs.append(f"#{i}: {k} must be between 0 and 1 (got {r[k]})")
        if r["pumpCostUSD"] <= 0 or r["turbCostUSD"] <= 0:
            errs.append(f"#{i}: costs must be positive")
        if r["machines"] not in (1, 2):
            errs.append(f"#{i}: 'Number of machines' should be 1 (combined unit) or 2 (pump + turbine)")
    return errs


def to_combos(rows, rate):
    out = []
    for r in rows:
        out.append({
            "id": int(r["id"]), "config": r["config"], "pump": r["pump"], "turbine": r["turbine"],
            "machines": int(r["machines"]),
            "pumpMin": r["pumpMin"], "pumpMax": r["pumpMax"],
            "turbMin": r["turbMin"], "turbMax": r["turbMax"],
            "etaP": r["etaP"], "etaT": r["etaT"],
            "pumpCost": round(r["pumpCostUSD"] * rate, 2),     # INR per kW of motor power
            "turbCost": round(r["turbCostUSD"] * rate, 2),     # INR per kW of generator power
            "pumpCostUSD": r["pumpCostUSD"], "turbCostUSD": r["turbCostUSD"],
        })
    return out


# ---------------- same maths as the dashboard ----------------
def evaluate(c, e_mwh, years, cycles, charge, opex, wacc, dis_h, pump_h):
    e_kwh = e_mwh * 1000
    p_hyd = e_kwh / dis_h
    p_gen = p_hyd * c["etaT"]
    p_motor = (e_kwh / pump_h) / c["etaP"]
    capex = (c["pumpCost"] * max(p_motor, p_gen) if c["machines"] == 1
             else p_motor * c["pumpCost"] + p_gen * c["turbCost"])
    crf = wacc * (1 + wacc) ** years / ((1 + wacc) ** years - 1)
    delivered = e_kwh * c["etaT"] * cycles
    lcoe = capex * (crf + opex) / delivered + charge / (c["etaP"] * c["etaT"])
    return lcoe, capex, p_motor, p_gen


def valid(c, h):
    return c["pumpMin"] <= h <= c["pumpMax"] and c["turbMin"] <= h <= c["turbMax"]


def best_for_pair(combos, h, v, a):
    e_mwh = RHO_G * h * v
    best = None
    for c in combos:
        if not valid(c, h):
            continue
        l, cap, pm, pg = evaluate(c, e_mwh, a.years, a.cycles, a.charge, a.opex, a.wacc, a.discharge_hours, a.pump_hours)
        if best is None or l < best[0] - 1e-9 or (abs(l - best[0]) <= 1e-9 and cap < best[1]):
            best = (l, cap, pm, pg, c)
    return e_mwh, best


def pair_report(combos, pairs_path, report_path, a):
    gj = json.load(open(pairs_path))
    rows, none_count, tally = [], 0, {}
    for f in gj["features"]:
        q = f.get("properties") or {}
        try:
            h, d = float(q["head_m"]), float(q["distance_m"])
            v = min(float(q["upper_usable_m3"]), float(q["lower_usable_m3"]))
        except (KeyError, TypeError, ValueError):
            continue
        if h <= 0 or d <= 0:
            continue
        e_mwh, b = best_for_pair(combos, h, v, a)
        row = {"pair": q.get("pair"), "upper": q.get("upper_uid"), "lower": q.get("lower_uid"),
               "head_m": round(h, 2), "distance_m": round(d), "limiting_volume_m3": round(v),
               "energy_MWh": round(e_mwh, 5)}
        if b:
            l, cap, pm, pg, c = b
            row.update({"combination": c["id"], "pump": c["pump"], "turbine": c["turbine"],
                        "motor_kW": round(pm, 2), "generator_kW": round(pg, 2),
                        "capex_INR": round(cap), "lcoe_INR_per_kWh": round(l, 3)})
            key = f'{c["pump"]} + {c["turbine"]}' if c["machines"] == 2 else c["pump"]
            tally[key] = tally.get(key, 0) + 1
        else:
            none_count += 1
            row.update({"combination": "", "pump": "", "turbine": "", "motor_kW": "", "generator_kW": "",
                        "capex_INR": "", "lcoe_INR_per_kWh": ""})
        rows.append(row)
    if rows:
        with open(report_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(f"\nPair report: {len(rows)} pairs -> {report_path}")
    print(f"  pairs with NO valid pump/turbine for their head: {none_count}")
    print("  technology chosen:")
    for k, n in sorted(tally.items(), key=lambda x: -x[1]):
        print(f"    {n:5d}  {k}")


def main():
    ap = argparse.ArgumentParser(description="Build data/equipment.json from the Excel equipment table.")
    ap.add_argument("excel", help="Excel file with the pump/turbine combination table (US$ costs)")
    ap.add_argument("--rate", type=float, required=True, help="INR per US$ (e.g. 92.97)")
    ap.add_argument("--rate-note", default="", help="Source/date of the exchange rate (stored in the JSON)")
    ap.add_argument("--out", default="data/equipment.json")
    ap.add_argument("--pairs", help="pairs.geojson to produce the per-pair report")
    ap.add_argument("--report", default="pairs_equipment.csv")
    # assumptions (must match the dashboard defaults)
    ap.add_argument("--years", type=float, default=40)
    ap.add_argument("--cycles", type=float, default=300)
    ap.add_argument("--charge", type=float, default=2.5, help="charging cost INR/kWh")
    ap.add_argument("--opex", type=float, default=0.015)
    ap.add_argument("--wacc", type=float, default=0.09)
    ap.add_argument("--discharge-hours", type=float, default=6)
    ap.add_argument("--pump-hours", type=float, default=6)
    a = ap.parse_args()

    rows = read_table(a.excel)
    errs = validate(rows)
    if errs:
        print("Problems found in the Excel table:")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    combos = to_combos(rows, a.rate)
    meta = {"usd_inr": a.rate, "rate_note": a.rate_note, "source_file": a.excel.split("/")[-1],
            "generated": datetime.date.today().isoformat(), "count": len(combos)}
    json.dump({"meta": meta, "combos": combos}, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"OK: {len(combos)} combinations, rate {a.rate} INR/US$  ->  {a.out}")

    lo = min(min(c["pumpMin"], c["turbMin"]) for c in combos)
    hi = max(max(c["pumpMax"], c["turbMax"]) for c in combos)
    print(f"Head range covered by at least one machine: {lo}-{hi} m")

    if a.pairs:
        pair_report(combos, a.pairs, a.report, a)


if __name__ == "__main__":
    main()
