-- 蓄電池・水素・アンモニアの比較用パラメータ
CREATE TABLE IF NOT EXISTS scenario_economics (
    run_id               INTEGER PRIMARY KEY REFERENCES simulation_runs(id) ON DELETE CASCADE,
    capex_jpy            NUMERIC(18, 2) NOT NULL,               -- 初期投資額（円）
    opex_jpy_per_year    NUMERIC(18, 2) NOT NULL,               -- 年間運用保守費（円/年）
    charging_cost_yen_kwh NUMERIC(10, 2) NOT NULL DEFAULT 15.00, -- 充電・原料電力単価（円/kWh入力基準）
    discount_rate        NUMERIC(6, 4)  NOT NULL DEFAULT 0.0400, -- 割引率（例: 0.04 = 4%）
    lifetime_years       INTEGER        NOT NULL DEFAULT 15,     -- 想定耐用年数（年）
    annual_cycles        NUMERIC(10, 2) NOT NULL DEFAULT 365,    -- 年間充放電サイクル数（参考）
    notes                TEXT,
    updated_at           TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);

