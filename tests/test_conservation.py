import unittest
from dataclasses import replace

from core.model import StorageSpec, simulate, synthetic_year


class ConservationTests(unittest.TestCase):
    def setUp(self):
        self.spec = StorageSpec(100, 50, 40, 0.8, 0.5, 0.01, 100000, 1000, 10, 0.04, 20)

    def test_hourly_balance(self):
        rows, _ = simulate(self.spec, synthetic_year())
        prev = 0.0
        for r in rows:
            self.assertAlmostEqual(prev + r["charge_mw"] - r["discharge_mw"] - r["loss_mwh"], r["soc_mwh"])
            prev = r["soc_mwh"]

    def test_limits(self):
        rows, _ = simulate(self.spec, synthetic_year())
        for r in rows:
            self.assertTrue(0 <= r["soc_mwh"] <= 100 + 1e-9)
            self.assertTrue(0 <= r["charge_mw"] <= 50)
            self.assertTrue(0 <= r["discharge_mw"] <= 40)
            self.assertEqual(min(r["charge_mw"], r["discharge_mw"]), 0)

    def test_lossless(self):
        spec = replace(self.spec, charge_efficiency=1, discharge_efficiency=1, standing_loss_per_hour=0)
        _, total = simulate(spec, synthetic_year())
        self.assertAlmostEqual(total["loss_mwh"], 0)

    def test_initial_soc(self):
        _, total = simulate(self.spec, synthetic_year(), initial_soc_mwh=50)
        self.assertIsNone(total["lcos_jpy_kwh"])
        for bad in (-1, 101):
            with self.assertRaises(ValueError):
                simulate(self.spec, [(0, 0)], initial_soc_mwh=bad)


if __name__ == "__main__":
    unittest.main()
