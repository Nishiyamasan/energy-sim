from __future__ import annotations

import argparse
import csv
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

DEFAULT_DSN = "postgresql://energy:energy_password@localhost:5432/energy_sim"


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


def fetch_comparison_rows(dsn: str) -> list[dict[str, Any]]:
    sql = "SELECT * FROM v_scenario_comparison ORDER BY run_id;"
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return list(cur.fetchall())


def format_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def write_csv(rows: list[dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        output_path.write_text("", encoding="utf-8")
        return

    fieldnames = list(rows[0].keys())
    with output_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_markdown(rows: list[dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    now_jst = datetime.now(timezone(timedelta(hours=9), "JST")).strftime("%Y-%m-%d %H:%M %Z")

    lines: list[str] = [
        "# シナリオ比較表（v_scenario_comparison）",
        "",
        f"- 出力日時: {now_jst}",
        "- 旧 SQL 001/002 の試算です。Storage Lab の時間別 LCOS とは入力・計算式が異なります。",
        "- 前提: WSL側既存PostgreSQL停止・Docker `energy-sim-db` 参照（経済性パラメータは初期比較用ダミー値を含む）",
        "",
    ]

    if not rows:
        lines.append("_データがありません。_")
    else:
        headers = list(rows[0].keys())
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for row in rows:
            cells = [format_cell(row[h]) for h in headers]
            lines.append("| " + " | ".join(cells) + " |")

    lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export v_scenario_comparison as CSV and Markdown."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("/mnt/c/src/energy-sim/reports"),
        help="Output directory (default: /mnt/c/src/energy-sim/reports)",
    )
    parser.add_argument(
        "--prefix",
        default="scenario_comparison",
        help="Output filename prefix (default: scenario_comparison)",
    )
    args = parser.parse_args()

    dsn = get_dsn() or DEFAULT_DSN
    rows = fetch_comparison_rows(dsn)

    csv_path = args.out_dir / f"{args.prefix}.csv"
    md_path = args.out_dir / f"{args.prefix}.md"

    write_csv(rows, csv_path)
    write_markdown(rows, md_path)

    print(f"rows={len(rows)}")
    print(f"csv={csv_path}")
    print(f"md={md_path}")


if __name__ == "__main__":
    main()
