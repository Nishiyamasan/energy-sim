"""Opt-in integration test. All writes are rolled back."""
import os
import unittest
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import patch

from core.model import check_reproducibility, simulate, synthetic_year


@unittest.skipUnless(os.getenv("ENERGY_SIM_DB_TEST") == "1", "DB integration is opt-in")
class DatabaseTests(unittest.TestCase):
    def test_experiment_round_trip(self):
        from core import database as db

        with db.connect() as conn:
            with conn.transaction(force_rollback=True):
                with patch.object(db, "connect", return_value=nullcontext(conn)):
                    model = db.list_models()[0]
                    spec = db.spec_from_record(model)
                    rows, summary = simulate(spec, synthetic_year())
                    experiment_id = db.save_experiment(model, spec, rows, summary)
                    saved = db.load_hours(experiment_id)
                    self.assertEqual(len(saved), 8760)
                    self.assertAlmostEqual(saved[-1]["soc_mwh"], rows[-1]["soc_mwh"])
                    history = db.list_experiments()[0]
                    self.assertEqual(history["id"], experiment_id)
                    snapshot = history["model_snapshot"]
                    self.assertTrue(check_reproducibility(
                        db.spec_from_record(snapshot), saved, summary, synthetic_year(),
                    ))
                    self.assertEqual(snapshot["capex_jpy"], spec.capex_jpy)
                    self.assertEqual(snapshot["confidence_tier"], "hypothesis")
                    self.assertEqual(snapshot["source_ref"], model["source"])

                    changed_spec = replace(spec, capex_jpy=spec.capex_jpy + 1)
                    db.save_model(model["name"], changed_spec, model["evidence_type"],
                                  model["source"], model["id"])
                    unchanged_snapshot = db.list_experiments()[0]["model_snapshot"]
                    self.assertEqual(unchanged_snapshot["capex_jpy"], spec.capex_jpy)
