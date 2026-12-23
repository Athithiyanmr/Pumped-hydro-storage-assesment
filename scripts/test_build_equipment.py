import json
from pathlib import Path
import build_equipment as b

D = json.loads((Path(__file__).parents[1] / "data/equipment.json").read_text(encoding="utf-8"))

def test_matches_sheet_example():
    """Sheet example: head 25 m, 17810 m3 -> 9 matches, best #1 at 18.4918 INR/kWh."""
    a, combos = D["assumptions"], D["combos"]
    assert sum(bool(b.evaluate(c, 25, 17810, a)) for c in combos) == 9
    c, e = b.best_combo(combos, 25, 17810, a)
    assert c["id"] == 1
    assert abs(e["lcoe"] - 18.4917916026) < 1e-6
    assert abs(e["capex"] - 20376821.560) < 0.01

def test_tiny_site_has_no_match():
    assert b.best_combo(D["combos"], 25, 1, D["assumptions"]) == (None, None)
