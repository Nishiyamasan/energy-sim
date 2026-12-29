CREATE TABLE IF NOT EXISTS storage_models (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    capacity_mwh DOUBLE PRECISION NOT NULL CHECK (capacity_mwh > 0),
    charge_mw DOUBLE PRECISION NOT NULL CHECK (charge_mw > 0),
    discharge_mw DOUBLE PRECISION NOT NULL CHECK (discharge_mw > 0),
    charge_efficiency DOUBLE PRECISION NOT NULL CHECK (charge_efficiency > 0 AND charge_efficiency <= 1),
    discharge_efficiency DOUBLE PRECISION NOT NULL CHECK (discharge_efficiency > 0 AND discharge_efficiency <= 1),
    standing_loss_per_hour DOUBLE PRECISION NOT NULL CHECK (standing_loss_per_hour >= 0 AND standing_loss_per_hour < 1),
    capex_jpy DOUBLE PRECISION NOT NULL CHECK (capex_jpy >= 0),
    opex_jpy_per_year DOUBLE PRECISION NOT NULL CHECK (opex_jpy_per_year >= 0),
    charging_cost_jpy_kwh DOUBLE PRECISION NOT NULL CHECK (charging_cost_jpy_kwh >= 0),
    discount_rate DOUBLE PRECISION NOT NULL CHECK (discount_rate >= 0),
    lifetime_years INTEGER NOT NULL CHECK (lifetime_years > 0),
    evidence_type TEXT NOT NULL CHECK (evidence_type IN ('hypothesis', 'estimate', 'measured')),
    source TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS storage_experiments (
    id BIGSERIAL PRIMARY KEY,
    model_id BIGINT REFERENCES storage_models(id) ON DELETE SET NULL,
    model_snapshot JSONB NOT NULL,
    profile_name TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    summary JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS storage_experiment_hours (
    experiment_id BIGINT NOT NULL REFERENCES storage_experiments(id) ON DELETE CASCADE,
    hour INTEGER NOT NULL,
    generation_mw DOUBLE PRECISION NOT NULL,
    demand_mw DOUBLE PRECISION NOT NULL,
    charge_mw DOUBLE PRECISION NOT NULL,
    discharge_mw DOUBLE PRECISION NOT NULL,
    soc_mwh DOUBLE PRECISION NOT NULL,
    curtailed_mw DOUBLE PRECISION NOT NULL,
    unmet_mw DOUBLE PRECISION NOT NULL,
    loss_mwh DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (experiment_id, hour)
);

-- Illustrative assumptions only. Existing records are never overwritten.
INSERT INTO storage_models
    (name, capacity_mwh, charge_mw, discharge_mw, charge_efficiency, discharge_efficiency,
     standing_loss_per_hour, capex_jpy, opex_jpy_per_year, charging_cost_jpy_kwh,
     discount_rate, lifetime_years, evidence_type, source)
VALUES
    ('Battery example', 100, 25, 25, 0.92, 0.92, 0, 120000000, 5000000, 15, 0.04, 15, 'hypothesis', 'Illustrative only'),
    ('Hydrogen example', 6000, 25, 25, 0.60, 0.58, 0, 340000000, 14000000, 12, 0.04, 20, 'hypothesis', 'Illustrative only'),
    ('Ammonia example', 18000, 25, 25, 0.55, 0.55, 0, 290000000, 18000000, 10, 0.04, 20, 'hypothesis', 'Illustrative only')
ON CONFLICT (name) DO NOTHING;
