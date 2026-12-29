"""PostgreSQL persistence for the storage lab."""
from dataclasses import asdict, fields
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from .model import StorageSpec

SPEC_FIELDS = tuple(f.name for f in fields(StorageSpec))
HOUR_FIELDS = ("hour", "generation_mw", "demand_mw", "charge_mw", "discharge_mw",
               "soc_mwh", "curtailed_mw", "unmet_mw", "loss_mwh")
ROOT = Path(__file__).resolve().parents[1]
ENGINE_VERSION = "1.0"
PROFILE_NAME = "synthetic_8760_v1"


def connect():
    dsn = os.getenv("DATABASE_URL") or os.getenv("ENERGY_SIM_DSN")
    if dsn:
        return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5)
    return psycopg.connect(host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5432"),
                           dbname=os.getenv("PGDATABASE", "energy_sim"),
                           user=os.getenv("PGUSER", "energy"),
                           password=os.getenv("PGPASSWORD", "energy_password"),
                           row_factory=dict_row, connect_timeout=5)


def migrate():
    with connect() as conn:
        conn.execute((ROOT / "sql/003_storage_lab.sql").read_text(encoding="utf-8"))


def list_models():
    with connect() as conn:
        return conn.execute("SELECT * FROM storage_models ORDER BY id").fetchall()


def spec_from_record(record):
    return StorageSpec(**{key: record[key] for key in SPEC_FIELDS})


def save_model(name, spec, evidence_type, source, model_id=None):
    spec.validate()
    if not name.strip():
        raise ValueError("名前を入力してください。")
    values = asdict(spec)
    values.update(name=name.strip(), evidence_type=evidence_type, source=source)
    columns = tuple(values)
    with connect() as conn:
        if model_id is None:
            placeholders = ", ".join(["%s"] * len(columns))
            query = f"INSERT INTO storage_models ({', '.join(columns)}) VALUES ({placeholders}) RETURNING id"
            return conn.execute(query, tuple(values.values())).fetchone()["id"]
        assignments = ", ".join(f"{key} = %s" for key in columns)
        row = conn.execute(f"UPDATE storage_models SET {assignments}, updated_at = NOW() WHERE id = %s RETURNING id",
                           (*values.values(), model_id)).fetchone()
        if row is None:
            raise ValueError("モデルが見つかりません。")
        return row["id"]


def save_experiment(model, spec, rows, summary, profile_name=PROFILE_NAME):
    snapshot = {**asdict(spec), "name": model["name"], "evidence_type": model["evidence_type"],
                "source": model["source"],
                "confidence_tier": {"hypothesis": "hypothesis", "estimate": "estimated",
                                    "measured": "measured"}[model["evidence_type"]],
                "source_ref": model["source"]}
    with connect() as conn:
        experiment_id = conn.execute(
            """INSERT INTO storage_experiments (model_id, model_snapshot, profile_name, engine_version, summary)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (model["id"], Jsonb(snapshot), profile_name, ENGINE_VERSION, Jsonb(summary))).fetchone()["id"]
        with conn.cursor() as cur:
            with cur.copy(f"COPY storage_experiment_hours (experiment_id, {', '.join(HOUR_FIELDS)}) FROM STDIN") as copy:
                for row in rows:
                    copy.write_row((experiment_id, *(row[key] for key in HOUR_FIELDS)))
        return experiment_id


def list_experiments():
    with connect() as conn:
        return conn.execute("""SELECT id, model_snapshot, profile_name, engine_version, summary, created_at
                               FROM storage_experiments ORDER BY id DESC LIMIT 100""").fetchall()


def load_hours(experiment_id):
    with connect() as conn:
        return conn.execute("""SELECT hour, generation_mw, demand_mw, charge_mw, discharge_mw, soc_mwh,
                               curtailed_mw, unmet_mw, loss_mwh FROM storage_experiment_hours
                               WHERE experiment_id = %s ORDER BY hour""", (experiment_id,)).fetchall()
