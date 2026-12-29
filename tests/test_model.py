import unittest
from dataclasses import replace

from core.model import StorageSpec, capital_recovery_factor, simulate, synthetic_year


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


if __name__ == "__main__":
    unittest.main()
