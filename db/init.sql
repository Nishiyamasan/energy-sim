CREATE TABLE IF NOT EXISTS simulation_runs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    label TEXT NOT NULL,
    storage_type TEXT NOT NULL,          -- battery, hydrogen, ammonia, pumped_hydro, custom
    round_trip_efficiency NUMERIC(5,4), -- 0.0000 - 1.0000
    duration_hours INT NOT NULL,
    capex_per_kwh NUMERIC(12,2),
    notes TEXT
);

CREATE TABLE IF NOT EXISTS timeseries_results (
    run_id BIGINT NOT NULL REFERENCES simulation_runs(id) ON DELETE CASCADE,
    step_index INT NOT NULL,
    solar_mw NUMERIC(12,3) NOT NULL,
    demand_mw NUMERIC(12,3) NOT NULL,
    soc_mwh NUMERIC(12,3) NOT NULL,
    curtailed_mw NUMERIC(12,3) NOT NULL,
    PRIMARY KEY (run_id, step_index)
);
