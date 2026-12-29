"""Opt-in integration test. All writes are rolled back."""
import os
import unittest
from contextlib import nullcontext
from unittest.mock import patch

from core.model import simulate, synthetic_year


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
                    self.assertEqual(db.list_experiments()[0]["id"], experiment_id)
