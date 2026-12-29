"""Hourly, single-bus storage dispatch and indicative annual cost model."""
from dataclasses import dataclass, asdict
import math


@dataclass(frozen=True)
class StorageSpec:
    capacity_mwh: float
    charge_mw: float
    discharge_mw: float
    charge_efficiency: float
    discharge_efficiency: float
    standing_loss_per_hour: float
    capex_jpy: float
    opex_jpy_per_year: float
    charging_cost_jpy_kwh: float
    discount_rate: float
    lifetime_years: int

    def validate(self):
        values = asdict(self)
        if any(not math.isfinite(v) for v in values.values()):
            raise ValueError("数値は有限値である必要があります。")
        if min(self.capacity_mwh, self.charge_mw, self.discharge_mw) <= 0:
            raise ValueError("容量と出力は正の値を指定してください。")
        if not (0 < self.charge_efficiency <= 1 and 0 < self.discharge_efficiency <= 1):
            raise ValueError("充放電効率は 0 より大きく 1 以下にしてください。")
        if not 0 <= self.standing_loss_per_hour < 1:
            raise ValueError("時間当たり損失率は 0 以上 1 未満にしてください。")
        if min(self.capex_jpy, self.opex_jpy_per_year, self.charging_cost_jpy_kwh, self.discount_rate) < 0:
            raise ValueError("費用と割引率は非負にしてください。")
        if self.lifetime_years < 1 or int(self.lifetime_years) != self.lifetime_years:
            raise ValueError("耐用年数は正の整数にしてください。")


def synthetic_year():
    """8760 hourly MW pairs, intentionally synthetic and non-leap-year."""
    profile = []
    for hour in range(8760):
        day, h = divmod(hour, 24)
        season = math.cos(2 * math.pi * (day - 172) / 365)
        daylight = 12 + 3 * season
        solar = 120 * (0.85 + 0.15 * season) * max(
            0.0, math.cos(math.pi * (h - 12) / daylight)
        ) if abs(h - 12) < daylight / 2 else 0.0
        demand = 55 + 18 * math.cos(2 * math.pi * (h - 19) / 24) + 8 * abs(season)
        profile.append((solar, demand))
    return profile


def capital_recovery_factor(rate, years):
    if rate == 0:
        return 1 / years
    return rate / (-math.expm1(-years * math.log1p(rate)))


def simulate(spec, profile, initial_soc_mwh=0.0):
    """Dispatch surplus first; no grid imports. Each row represents one hour.

    Energy is tracked at the storage boundary and electricity at the bus.
    Costs assume the provided 8760-hour profile repeats each year.
    """
    spec.validate()
    if not profile or not 0 <= initial_soc_mwh <= spec.capacity_mwh:
        raise ValueError("時系列または初期貯蔵量が不正です。")
    soc = initial_soc_mwh
    rows = []
    for hour, (generation, demand) in enumerate(profile):
        if not all(math.isfinite(v) and v >= 0 for v in (generation, demand)):
            raise ValueError("発電量と需要は有限の非負値にしてください。")
        standing_loss = soc * spec.standing_loss_per_hour
        soc -= standing_loss
        surplus = generation - demand
        charge = min(max(surplus, 0), spec.charge_mw,
                     max(0, spec.capacity_mwh - soc) / spec.charge_efficiency)
        discharge = min(max(-surplus, 0), spec.discharge_mw, soc * spec.discharge_efficiency)
        soc += charge * spec.charge_efficiency - discharge / spec.discharge_efficiency
        curtailed = max(0, surplus - charge)
        unmet = max(0, -surplus - discharge)
        conversion_loss = charge * (1 - spec.charge_efficiency) + discharge * (1 / spec.discharge_efficiency - 1)
        rows.append(dict(hour=hour, generation_mw=generation, demand_mw=demand,
                         charge_mw=charge, discharge_mw=discharge, soc_mwh=max(0, soc),
                         curtailed_mw=curtailed, unmet_mw=unmet,
                         loss_mwh=standing_loss + conversion_loss))
    totals = {name: sum(r[column] for r in rows) for name, column in (
        ("charge_mwh", "charge_mw"), ("discharge_mwh", "discharge_mw"),
        ("curtailed_mwh", "curtailed_mw"), ("unmet_mwh", "unmet_mw"), ("loss_mwh", "loss_mwh"))}
    totals.update(initial_soc_mwh=initial_soc_mwh, final_soc_mwh=rows[-1]["soc_mwh"])
    # Only a full year supports annual LCOS without extrapolating dispatch.
    totals["lcos_jpy_kwh"] = None
    if len(rows) == 8760 and totals["discharge_mwh"] > 0 and initial_soc_mwh == 0:
        annual_cost = (spec.capex_jpy * capital_recovery_factor(spec.discount_rate, spec.lifetime_years)
                       + spec.opex_jpy_per_year + totals["charge_mwh"] * 1000 * spec.charging_cost_jpy_kwh)
        totals["lcos_jpy_kwh"] = annual_cost / (totals["discharge_mwh"] * 1000)
    return rows, totals


def validate_simulation(rows, summary, spec, initial_soc_mwh=0.0):
    """Return invariant checks for hourly dispatch and its annual aggregates."""
    if not rows:
        raise ValueError("検証する時系列がありません。")

    tolerance = 1e-8
    max_storage_residual = 0.0
    max_bus_residual = 0.0
    previous_soc = initial_soc_mwh
    within_limits = 0 <= initial_soc_mwh <= spec.capacity_mwh
    totals = {key: 0.0 for key in ("charge_mwh", "discharge_mwh", "curtailed_mwh", "unmet_mwh", "loss_mwh")}

    for row in rows:
        max_storage_residual = max(
            max_storage_residual,
            abs(previous_soc + row["charge_mw"] - row["discharge_mw"]
                - row["loss_mwh"] - row["soc_mwh"]),
        )
        max_bus_residual = max(
            max_bus_residual,
            abs(row["generation_mw"] + row["discharge_mw"] + row["unmet_mw"]
                - row["demand_mw"] - row["charge_mw"] - row["curtailed_mw"]),
        )
        within_limits &= (
            -tolerance <= row["soc_mwh"] <= spec.capacity_mwh + tolerance
            and -tolerance <= row["charge_mw"] <= spec.charge_mw + tolerance
            and -tolerance <= row["discharge_mw"] <= spec.discharge_mw + tolerance
        )
        for key, column in (
            ("charge_mwh", "charge_mw"), ("discharge_mwh", "discharge_mw"),
            ("curtailed_mwh", "curtailed_mw"), ("unmet_mwh", "unmet_mw"),
            ("loss_mwh", "loss_mwh"),
        ):
            totals[key] += row[column]
        previous_soc = row["soc_mwh"]

    aggregates_match = all(
        math.isclose(summary[key], value, rel_tol=tolerance, abs_tol=tolerance)
        for key, value in totals.items()
    )
    aggregates_match &= (
        math.isclose(summary["initial_soc_mwh"], initial_soc_mwh, rel_tol=tolerance, abs_tol=tolerance)
        and math.isclose(summary["final_soc_mwh"], rows[-1]["soc_mwh"], rel_tol=tolerance, abs_tol=tolerance)
    )
    return [
        {"検査": "蓄電量の時間別収支", "合格": max_storage_residual <= tolerance,
         "詳細": f"最大残差 {max_storage_residual:.3g} MWh"},
        {"検査": "需給・抑制の収支", "合格": max_bus_residual <= tolerance,
         "詳細": f"最大残差 {max_bus_residual:.3g} MWh"},
        {"検査": "残量・出力の上下限", "合格": bool(within_limits),
         "詳細": f"容量上限 {spec.capacity_mwh:g} MWh / 充電 {spec.charge_mw:g} MW / 放電 {spec.discharge_mw:g} MW"},
        {"検査": "時間別値と集計値", "合格": bool(aggregates_match),
         "詳細": f"{len(rows):,} 時間 / 集計値を照合"},
    ]


def check_sensitivity_monotonicity(results):
    """Check LCOS direction across efficiency and CAPEX sweeps."""
    def monotonic(groups, increasing):
        for values in groups.values():
            ordered = sorted(values)
            if len(ordered) < 2:
                continue
            lcos = [value for _, value in ordered]
            if any(value is None for value in lcos):
                return None
            if increasing:
                if any(right < left - 1e-9 for left, right in zip(lcos, lcos[1:])):
                    return False
            elif any(right > left + 1e-9 for left, right in zip(lcos, lcos[1:])):
                return False
        return True

    by_capex = {}
    by_efficiency = {}
    for result in results:
        lcos = result["LCOS (円/kWh)"]
        by_capex.setdefault(result["設備費倍率 (%)"], []).append(
            (result["往復効率 (%)"], lcos)
        )
        by_efficiency.setdefault(result["往復効率 (%)"], []).append(
            (result["設備費倍率 (%)"], lcos)
        )
    return {
        "効率上昇でLCOS非増加": monotonic(by_capex, increasing=False),
        "設備費倍率上昇でLCOS非減少": monotonic(by_efficiency, increasing=True),
    }


def check_reproducibility(spec, rows, summary, profile, initial_soc_mwh=0.0):
    """Compare a stored run with a fresh simulation using its captured inputs."""
    replay_rows, replay_summary = simulate(spec, profile, initial_soc_mwh=initial_soc_mwh)
    if len(rows) != len(replay_rows) or set(summary) != set(replay_summary):
        return False
    for actual, expected in zip(rows, replay_rows):
        if set(actual) != set(expected):
            return False
        for key, expected_value in expected.items():
            actual_value = actual[key]
            if isinstance(expected_value, (int, float)):
                if not math.isclose(actual_value, expected_value, rel_tol=1e-9, abs_tol=1e-9):
                    return False
            elif actual_value != expected_value:
                return False
    for key, expected_value in replay_summary.items():
        actual_value = summary[key]
        if expected_value is None:
            if actual_value is not None:
                return False
        elif not math.isclose(actual_value, expected_value, rel_tol=1e-9, abs_tol=1e-9):
            return False
    return True
