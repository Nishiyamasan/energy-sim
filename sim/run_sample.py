import math
import os
import psycopg

DEFAULT_DSN = "postgresql://energy:energy_password@localhost:5432/energy_sim"

SCENARIOS = [
    ("battery_baseline", "battery", 0.85, 4, 350.0, "Li-ion 4h baseline"),
    ("hydrogen_seasonal", "hydrogen", 0.35, 240, 120.0, "H2 long-duration carrier"),
    ("ammonia_carrier", "ammonia", 0.30, 720, 95.0, "NH3 seasonal export/import"),
]


def get_dsn() -> str:
    dsn = os.getenv("DATABASE_URL") or os.getenv("ENERGY_SIM_DSN")
    if dsn:
        return dsn

    host = os.getenv("PGHOST", "localhost")
    port = os.getenv("PGPORT", "5432")
    dbname = os.getenv("PGDATABASE", "energy_sim")
    user = os.getenv("PGUSER", "energy")
    password = os.getenv("PGPASSWORD", "energy_password")
    return f"postgresql://{user}:{password}@{host}:{port}/{dbname}"


def simulate_series(rte: float, capacity_mwh: float, steps: int = 24):
    rows = []
    soc = capacity_mwh * 0.5
    charge_eff = math.sqrt(rte)
    discharge_eff = math.sqrt(rte)

    for step in range(steps):
        solar = max(0.0, math.sin((step - 6) / 24 * 2 * math.pi)) * 120.0
        demand = 55.0 + 25.0 * math.cos((step - 19) / 24 * 2 * math.pi)

        surplus = solar - demand
        curtailed = 0.0
        if surplus >= 0:
            room = max(0.0, capacity_mwh - soc)
            stored = min(surplus * charge_eff, room)
            soc += stored
            used_surplus = stored / charge_eff if charge_eff > 0 else 0.0
            curtailed = max(0.0, surplus - used_surplus)
        else:
            needed = -surplus
            available = soc * discharge_eff
            delivered = min(needed, available)
            soc -= delivered / discharge_eff if discharge_eff > 0 else 0.0

        rows.append((step, round(solar, 3), round(demand, 3), round(soc, 3), round(curtailed, 3)))
    return rows


def main():
    dsn = get_dsn() or DEFAULT_DSN
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for label, stype, rte, dur, capex, notes in SCENARIOS:
                cur.execute(
                    """
                    INSERT INTO simulation_runs
                        (label, storage_type, round_trip_efficiency, duration_hours, capex_per_kwh, notes)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (label, stype, rte, dur, capex, notes),
                )
                run_id = cur.fetchone()[0]
                cap_mwh = 100.0 * (dur / 4.0)
                series = simulate_series(rte, cap_mwh)
                cur.executemany(
                    """
                    INSERT INTO timeseries_results
                        (run_id, step_index, solar_mw, demand_mw, soc_mwh, curtailed_mw)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    [(run_id, *r) for r in series],
                )
                print(f"inserted run_id={run_id} ({label})")
        conn.commit()


if __name__ == "__main__":
    main()
