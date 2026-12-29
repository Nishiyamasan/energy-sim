import unittest
from dataclasses import replace

from core.model import (
    StorageSpec,
    capital_recovery_factor,
    check_sensitivity_monotonicity,
    simulate,
    synthetic_year,
)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.spec = StorageSpec(10, 5, 4, 0.8, 0.5, 0, 100000, 1000, 10, 0.04, 20)

    def test_energy_balance(self):
        rows, total = simulate(self.spec, [(10, 0), (0, 4), (0, 4)])
        self.assertAlmostEqual(total["charge_mwh"], 5)
        self.assertAlmostEqual(total["discharge_mwh"], 2)
        self.assertAlmostEqual(total["loss_mwh"], 3)
        self.assertAlmostEqual(total["unmet_mwh"], 6)
        self.assertAlmostEqual(total["charge_mwh"] - total["discharge_mwh"] - total["loss_mwh"],
                               total["final_soc_mwh"] - total["initial_soc_mwh"])
        self.assertTrue(all(0 <= r["soc_mwh"] <= 10 for r in rows))

    def test_standing_loss_and_capacity(self):
        spec = replace(self.spec, capacity_mwh=2, standing_loss_per_hour=0.1)
        rows, total = simulate(spec, [(20, 0), (0, 0), (0, 5)])
        self.assertAlmostEqual(rows[0]["soc_mwh"], 2)
        self.assertAlmostEqual(rows[1]["soc_mwh"], 1.8)
        self.assertAlmostEqual(total["charge_mwh"] - total["discharge_mwh"] - total["loss_mwh"],
                               total["final_soc_mwh"])

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            simulate(replace(self.spec, charge_efficiency=0), [(1, 2)])
        with self.assertRaises(ValueError):
            simulate(self.spec, [(float("nan"), 1)])

    def test_annual_cost(self):
        self.assertEqual(len(synthetic_year()), 8760)
        self.assertAlmostEqual(capital_recovery_factor(0, 20), 0.05)
        _, summary = simulate(self.spec, [(10, 0), (0, 4)] * 4380)
        expected = (100000 * capital_recovery_factor(0.04, 20) + 1000
                    + summary["charge_mwh"] * 1000 * 10) / (summary["discharge_mwh"] * 1000)
        self.assertAlmostEqual(summary["lcos_jpy_kwh"], expected)

    def test_capex_multiplier_changes_annualized_cost(self):
        profile = [(10, 0), (0, 4)] * 4380
        base = simulate(self.spec, profile)[1]
        low = simulate(replace(self.spec, capex_jpy=self.spec.capex_jpy * 0.6), profile)[1]
        high = simulate(replace(self.spec, capex_jpy=self.spec.capex_jpy * 1.5), profile)[1]
        self.assertLess(low["lcos_jpy_kwh"], base["lcos_jpy_kwh"])
        self.assertLess(base["lcos_jpy_kwh"], high["lcos_jpy_kwh"])
        expected_delta = (
            self.spec.capex_jpy * 0.9 * capital_recovery_factor(0.04, 20)
            / (base["discharge_mwh"] * 1000)
        )
        self.assertAlmostEqual(high["lcos_jpy_kwh"] - low["lcos_jpy_kwh"], expected_delta)

    def test_sensitivity_monotonicity_check(self):
        results = [
            {"往復効率 (%)": 50, "設備費倍率 (%)": 50, "LCOS (円/kWh)": 30.0},
            {"往復効率 (%)": 50, "設備費倍率 (%)": 100, "LCOS (円/kWh)": 40.0},
            {"往復効率 (%)": 80, "設備費倍率 (%)": 50, "LCOS (円/kWh)": 20.0},
            {"往復効率 (%)": 80, "設備費倍率 (%)": 100, "LCOS (円/kWh)": 30.0},
        ]
        self.assertEqual(
            check_sensitivity_monotonicity(results),
            {"効率上昇でLCOS非増加": True, "設備費倍率上昇でLCOS非減少": True},
        )
        results[-1]["LCOS (円/kWh)"] = 45.0
        self.assertEqual(
            check_sensitivity_monotonicity(results),
            {"効率上昇でLCOS非増加": False, "設備費倍率上昇でLCOS非減少": True},
        )


if __name__ == "__main__":
    unittest.main()
