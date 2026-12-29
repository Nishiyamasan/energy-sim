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
