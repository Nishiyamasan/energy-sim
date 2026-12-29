BEGIN;

-- 1. 比較用サンプルデータ投入（冪等・ダミー値）
INSERT INTO scenario_economics (
    run_id,
    capex_jpy,
    opex_jpy_per_year,
    charging_cost_yen_kwh,
    discount_rate,
    lifetime_years,
    annual_cycles,
    notes
)
SELECT
    sr.id,
    CASE sr.label
        WHEN 'battery_baseline'  THEN 120000000.00
        WHEN 'hydrogen_seasonal' THEN 340000000.00
        WHEN 'ammonia_carrier'   THEN 290000000.00
        ELSE 100000000.00
    END,
    CASE sr.label
        WHEN 'battery_baseline'  THEN   5000000.00
        WHEN 'hydrogen_seasonal' THEN  14000000.00
        WHEN 'ammonia_carrier'   THEN  18000000.00
        ELSE 5000000.00
    END,
    CASE sr.label
        WHEN 'battery_baseline'  THEN 15.00
        WHEN 'hydrogen_seasonal' THEN 12.00
        WHEN 'ammonia_carrier'   THEN 10.00
        ELSE 15.00
    END,
    0.0400,
    CASE sr.label
        WHEN 'battery_baseline'  THEN 15
        WHEN 'hydrogen_seasonal' THEN 20
        WHEN 'ammonia_carrier'   THEN 20
        ELSE 15
    END,
    CASE sr.label
        WHEN 'battery_baseline'  THEN 365
        WHEN 'hydrogen_seasonal' THEN 12
        WHEN 'ammonia_carrier'   THEN 4
        ELSE 100
    END,
    '初期比較用ダミー値（要差し替え）'
FROM simulation_runs sr
WHERE sr.label IN ('battery_baseline', 'hydrogen_seasonal', 'ammonia_carrier')
ON CONFLICT (run_id) DO UPDATE SET
    capex_jpy             = EXCLUDED.capex_jpy,
    opex_jpy_per_year     = EXCLUDED.opex_jpy_per_year,
    charging_cost_yen_kwh = EXCLUDED.charging_cost_yen_kwh,
    discount_rate         = EXCLUDED.discount_rate,
    lifetime_years        = EXCLUDED.lifetime_years,
    annual_cycles         = EXCLUDED.annual_cycles,
    notes                 = EXCLUDED.notes,
    updated_at            = NOW();

-- 2. 横並び比較ビュー作成
CREATE OR REPLACE VIEW v_scenario_comparison AS
WITH ts_stats AS (
    SELECT
        run_id,
        COUNT(*) AS rows_count
    FROM timeseries_results
    GROUP BY run_id
),
econ_calc AS (
    SELECT
        sr.id AS run_id,
        sr.label,
        sr.round_trip_efficiency,
        sr.duration_hours,
        se.capex_jpy,
        se.opex_jpy_per_year,
        se.charging_cost_yen_kwh,
        se.discount_rate,
        se.lifetime_years,
        se.annual_cycles,
        CASE
            WHEN se.discount_rate = 0 THEN 1.0 / NULLIF(se.lifetime_years, 0)
            ELSE (se.discount_rate * POWER(1 + se.discount_rate, se.lifetime_years))
                 / NULLIF(POWER(1 + se.discount_rate, se.lifetime_years) - 1, 0)
        END AS crf,
        COALESCE(ts.rows_count, 0) AS timeseries_rows
    FROM simulation_runs sr
    LEFT JOIN scenario_economics se ON se.run_id = sr.id
    LEFT JOIN ts_stats ts ON ts.run_id = sr.id
)
SELECT
    run_id,
    label,
    round_trip_efficiency,
    duration_hours,
    timeseries_rows,
    ROUND(capex_jpy / 1000000.0, 1) AS capex_m_jpy,
    ROUND(opex_jpy_per_year / 1000000.0, 1) AS opex_m_jpy_yr,
    ROUND((capex_jpy * crf + opex_jpy_per_year) / 1000000.0, 2) AS annualized_cost_m_jpy,
    ROUND(charging_cost_yen_kwh / NULLIF(round_trip_efficiency, 0), 2) AS effective_charge_yen_kwh,
    ROUND(
        (
            (capex_jpy * crf + opex_jpy_per_year)
            / NULLIF((duration_hours * annual_cycles * 1000.0), 0)
        )
        + (charging_cost_yen_kwh / NULLIF(round_trip_efficiency, 0)),
        2
    ) AS approx_lcos_yen_kwh
FROM econ_calc
ORDER BY run_id;

COMMIT;
