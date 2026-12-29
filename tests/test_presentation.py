from datetime import datetime, timezone
import unittest

from core.model import StorageSpec
from core.presentation import cost_breakdown, csv_excel, evidence_label, history_record, jst_text, report_header


class PresentationTests(unittest.TestCase):
    def test_costs_and_zero_total(self):
        spec = StorageSpec(10, 5, 4, 0.8, 0.5, 0, 100, 10, 2, 0, 10)
        costs = cost_breakdown(spec, {"charge_mwh": 1})
        self.assertEqual(costs["年換算設備費（円/年）"], 10)
        self.assertEqual(costs["充電電力費（円/年）"], 2000)
        self.assertAlmostEqual(costs["充電電力費比率（%）"], 100 * 2000 / 2020)
        free = StorageSpec(10, 5, 4, 1, 1, 0, 0, 0, 0, 0, 10)
        self.assertIsNone(cost_breakdown(free, {"charge_mwh": 0})["充電電力費比率（%）"])

    def test_timezone_and_evidence(self):
        self.assertEqual(jst_text(datetime(2026, 1, 1, tzinfo=timezone.utc)), "2026-01-01 09:00:00 JST")
        self.assertIn("時差不明", jst_text(datetime(2026, 1, 1)))
        self.assertEqual(evidence_label("estimate"), evidence_label("estimated"))
        self.assertIn("プロファイル", report_header("Example", "hypothesis", ""))

    def test_history_and_csv(self):
        record = {"id": 1, "model_snapshot": {"name": "Example", "confidence_tier": "estimated"},
                  "summary": {"lcos_jpy_kwh": 10}, "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
                  "profile_name": "synthetic_8760_v1", "engine_version": "1.0"}
        self.assertEqual(history_record(record)["概算 LCOS（円/kWh）"], 10)
        class Frame:
            def to_csv(self, index=False):
                return "日本語\n"
        self.assertTrue(csv_excel(Frame()).startswith(b"\xef\xbb\xbf"))
