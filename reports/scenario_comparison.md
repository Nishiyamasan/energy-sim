# シナリオ比較表（v_scenario_comparison）

- 旧 SQL 001/002 の試算です。Storage Lab の時間別 LCOS とは入力・計算式が異なります。
- 出力日時: 2026-12-29 19:56 JST
- 前提: WSL側既存PostgreSQL停止・Docker `energy-sim-db` 参照（経済性パラメータは初期比較用ダミー値を含む）

| run_id | label | round_trip_efficiency | duration_hours | timeseries_rows | capex_m_jpy | opex_m_jpy_yr | annualized_cost_m_jpy | effective_charge_yen_kwh | approx_lcos_yen_kwh |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | battery_baseline | 0.8500 | 4 | 24 | 120.0 | 5.0 | 15.79 | 17.65 | 28.46 |
| 2 | hydrogen_seasonal | 0.3500 | 240 | 24 | 340.0 | 14.0 | 39.02 | 34.29 | 47.83 |
| 3 | ammonia_carrier | 0.3000 | 720 | 24 | 290.0 | 18.0 | 39.34 | 33.33 | 46.99 |
