"""Streamlit interface for the energy storage lab."""
from dataclasses import asdict, replace
import math
import os

import matplotlib.pyplot as plt
import pandas as pd
import psycopg
import streamlit as st

from core import database as db
from core.presentation import (
    ASSUMPTIONS, LEGACY_NOTE, cost_breakdown, csv_excel, evidence_label,
    history_record, report_header,
)
from core.model import (
    StorageSpec,
    check_reproducibility,
    check_sensitivity_monotonicity,
    simulate,
    synthetic_year,
    validate_simulation,
)

st.set_page_config(page_title="Energy Storage Lab", layout="wide")
st.title("Energy Storage Lab")
st.caption("貯蔵方式の仮説を登録し、同じ年間プロファイルで比較します。")

READONLY = os.getenv("ENERGY_SIM_READONLY") == "1"
if READONLY:
    st.info("公開デモのため保存は無効です。試算と比較は利用できます。")

try:
    models = db.list_models()
except psycopg.Error as exc:
    st.error("DB に接続できないか、Storage Lab のテーブルが未作成です。README の起動手順を確認してください。")
    with st.expander("エラー詳細"):
        st.code(str(exc).splitlines()[0])
    st.stop()

if not models:
    st.warning("モデルがありません。マイグレーションを確認してください。")
    st.stop()

labels = {m["id"]: m["name"] for m in models}
by_id = {m["id"]: m for m in models}
pending_id = st.session_state.pop("pending_model_id", None)
if pending_id in by_id:
    st.session_state["selected_model"] = pending_id
notice = st.session_state.pop("save_notice", None)
if notice:
    st.toast(notice)
selected = st.sidebar.selectbox("保存済みモデル", list(labels), format_func=labels.get, key="selected_model")
model = by_id[selected]
spec = db.spec_from_record(model)
profile = synthetic_year()
run_tab, edit_tab, sweep_tab, history_tab = st.tabs(["実行・結果", "モデル編集", "条件探索", "保存済み比較"])


def canonical_confidence_tier(evidence_type):
    return {"estimate": "estimated"}.get(evidence_type, evidence_type)


def show_costs(current_spec, summary):
    costs = cost_breakdown(current_spec, summary)
    st.caption("年間費用の内訳")
    st.table(pd.DataFrame([
        {"項目": key, "値": "算出不可" if value is None else f"{value:,.2f}"}
        for key, value in costs.items()
    ]))


def markdown_results(frame):
    headers = list(frame.columns)
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    for row in frame.itertuples(index=False, name=None):
        lines.append("| " + " | ".join("算出不可" if pd.isna(v) else f"{v:,.2f}" for v in row) + " |")
    return "\n".join(lines) + "\n"


def show_result(latest):
    rows, summary = latest["rows"], latest["summary"]
    confidence_tier = canonical_confidence_tier(latest["model"]["evidence_type"])
    source_ref = latest["model"]["source"] or "未記入"
    cols = st.columns(4)
    cols[0].metric("放電量", f'{summary["discharge_mwh"]:,.1f} MWh')
    cols[1].metric("変換・待機損失", f'{summary["loss_mwh"]:,.1f} MWh')
    cols[2].metric("未供給", f'{summary["unmet_mwh"]:,.1f} MWh')
    lcos = summary["lcos_jpy_kwh"]
    cols[3].metric("概算 LCOS", "算出不可" if lcos is None else f"{lcos:,.2f} 円/kWh")
    st.caption(ASSUMPTIONS)
    st.write(f'充電量 {summary["charge_mwh"]:,.1f} MWh / 出力抑制 {summary["curtailed_mwh"]:,.1f} MWh')
    show_costs(db.spec_from_record(latest["model"]), summary)
    start_day = st.slider("表示開始日", 1, 359, 1, key="chart_day")
    frame = pd.DataFrame(rows).set_index("hour")
    week = frame.loc[(start_day - 1) * 24:(start_day + 6) * 24 - 1]
    st.caption("選択した7日間の電力（MW）: 発電 / 需要 / 充電 / 放電 / 未供給")
    power = week[["generation_mw", "demand_mw", "charge_mw", "discharge_mw", "unmet_mw"]].rename(
        columns={
            "generation_mw": "Generation",
            "demand_mw": "Demand",
            "charge_mw": "Charge",
            "discharge_mw": "Discharge",
            "unmet_mw": "Unmet",
        }
    )
    fig, ax = plt.subplots(figsize=(10, 4))
    power.plot(ax=ax)
    ax.set_xlabel("Hour")
    ax.set_ylabel("Power (MW)")
    ax.set_xlim(power.index.min(), power.index.max())
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.18), ncol=5, frameon=False)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

    st.caption("貯蔵量（MWh）")
    fig_soc, ax_soc = plt.subplots(figsize=(10, 3))
    week[["soc_mwh"]].rename(columns={"soc_mwh": "SOC"}).plot(ax=ax_soc, legend=False)
    ax_soc.set_xlabel("Hour")
    ax_soc.set_ylabel("SOC (MWh)")
    ax_soc.set_xlim(week.index.min(), week.index.max())
    ax_soc.grid(True, alpha=0.3)
    fig_soc.tight_layout()
    st.pyplot(fig_soc)
    plt.close(fig_soc)

    checks = latest["checks"] + [{
        "検査": "スナップショット再現性",
        "合格": latest["reproducible"],
        "詳細": "保存対象のモデル値から再計算した結果と照合",
    }]
    check_frame = pd.DataFrame([
        {"検査": row["検査"], "結果": "合格" if row["合格"] else "不合格", "詳細": row["詳細"]}
        for row in checks
    ])
    st.subheader("自動検証")
    st.dataframe(check_frame, hide_index=True)
    check_lines = "\n".join(
        f"| {row['検査']} | {'合格' if row['合格'] else '不合格'} | {row['詳細']} |"
        for row in checks
    )
    report = (
        f"# {latest['model']['name']} の実行検証\n\n"
        + report_header(latest["model"]["name"], confidence_tier, source_ref)
        + f"- 時間数: {len(rows):,}\n"
        + (f"- 概算 LCOS: {lcos:,.2f} 円/kWh\n\n" if lcos is not None else "- 概算 LCOS: 算出不可\n\n")
        + "| 検査 | 結果 | 詳細 |\n|---|---|---|\n"
        f"{check_lines}\n"
    )
    md_col, csv_col = st.columns(2)
    md_col.download_button("検証レポートを Markdown で保存", report, "energy_sim_verification.md",
                           mime="text/markdown")
    csv_col.download_button("検証結果を CSV で保存", csv_excel(check_frame), "energy_sim_verification.csv",
                            mime="text/csv")

with run_tab:
    st.subheader(model["name"])
    st.write(f'根拠区分　{evidence_label(model["evidence_type"])} / 出典・条件　{model["source"] or "未記入"}')
    st.caption(ASSUMPTIONS)
    st.caption(LEGACY_NOTE)
    st.write(f"往復効率 {spec.charge_efficiency * spec.discharge_efficiency:.1%} / "
             f"充電効率 {spec.charge_efficiency:.1%} / 放電効率 {spec.discharge_efficiency:.1%}")
    st.write(f"容量 {spec.capacity_mwh:,.2f} MWh / 充電出力 {spec.charge_mw:,.2f} MW / "
             f"放電出力 {spec.discharge_mw:,.2f} MW / 待機損失 {spec.standing_loss_per_hour:.4%}/h")
    if st.button("年間シミュレーションを実行", type="primary"):
        rows, summary = simulate(spec, profile)
        snapshot = model.copy()
        snapshot_spec = db.spec_from_record(snapshot)
        st.session_state["latest"] = {
            "model_id": selected,
            "model": snapshot,
            "rows": rows,
            "summary": summary,
            "checks": validate_simulation(rows, summary, snapshot_spec),
            "reproducible": check_reproducibility(snapshot_spec, rows, summary, profile),
        }
    latest = st.session_state.get("latest")
    if latest and latest["model_id"] == selected:
        show_result(latest)
        with st.expander("結果を保存"):
            st.caption("実行時のモデル値と 8,760 時間分の結果を保存します。モデルを後で更新しても保存済みの値は変わりません。")
            if st.button("実行結果を確定して保存", key="save_run", disabled=READONLY):
                try:
                    run_id = db.save_experiment(
                        latest["model"], db.spec_from_record(latest["model"]),
                        latest["rows"], latest["summary"],
                    )
                    st.success(f"実行 ID {run_id} を保存しました。")
                except psycopg.Error as exc:
                    st.error(f"保存できませんでした。{exc}")

with edit_tab:
    st.subheader("モデルの登録・更新")
    st.caption("入力値は仮説としても利用できます。根拠と測定条件を出典欄に記録してください。")
    action = st.radio("保存方法", ["新規登録", "選択中のモデルを更新"])
    with st.form("model_form"):
        name = st.text_input("モデル名", value=model["name"] if action != "新規登録" else "",
                             key=f"model_name_{selected}_{action}")
        a, b = st.columns(2)
        with a:
            capacity = st.number_input("容量 (MWh)", min_value=0.001, value=spec.capacity_mwh)
            charge = st.number_input("充電出力 (MW)", min_value=0.001, value=spec.charge_mw)
            discharge = st.number_input("放電出力 (MW)", min_value=0.001, value=spec.discharge_mw)
            ce = st.number_input("充電効率 (0–1)", min_value=0.0001, max_value=1.0, value=spec.charge_efficiency,
                                 format="%.4f", help="例　0.8 = 80%")
            de = st.number_input("放電効率 (0–1)", min_value=0.0001, max_value=1.0, value=spec.discharge_efficiency,
                                 format="%.4f", help="例　0.8 = 80%")
            loss = st.number_input("時間当たり待機損失率 (0–1未満)", min_value=0.0, max_value=0.9999,
                                   value=spec.standing_loss_per_hour, format="%.6f")
        with b:
            capex = st.number_input("初期設備費 CAPEX (円)", min_value=0.0, value=spec.capex_jpy,
                                    step=1000000.0, format="%.0f", help="入力単位は円です。例: 1億2,000万円 = 120,000,000 円。")
            opex = st.number_input("年間運用費 OPEX (円/年)", min_value=0.0, value=spec.opex_jpy_per_year,
                                   step=100000.0, format="%.0f", help="入力単位は円/年です。")
            st.caption(f"登録値　CAPEX {spec.capex_jpy:,.0f} 円 / OPEX {spec.opex_jpy_per_year:,.0f} 円/年")
            price = st.number_input("充電電力単価 (円/kWh)", min_value=0.0, value=spec.charging_cost_jpy_kwh)
            rate = st.number_input("割引率 (年率, 0–1; 0.04 = 4%)", min_value=0.0, max_value=1.0,
                                   value=spec.discount_rate, format="%.4f")
            life = st.number_input("耐用年数 (年)", min_value=1, value=int(spec.lifetime_years), step=1)
            types = ["hypothesis", "estimate", "measured"]
            evidence = st.selectbox(
                "根拠区分", types, index=types.index(model["evidence_type"]),
                format_func=evidence_label,
            )
            source = st.text_area("出典・条件", value=model["source"])
        submitted = st.form_submit_button("モデルを保存", disabled=READONLY)
    if submitted:
        try:
            updated = StorageSpec(capacity, charge, discharge, ce, de, loss, capex, opex, price, rate, int(life))
            new_id = db.save_model(name, updated, evidence, source, selected if action != "新規登録" else None)
            st.session_state.pop("latest", None)
            st.session_state["pending_model_id"] = new_id
            st.session_state["save_notice"] = f"モデル ID {new_id} を保存しました。"
            st.rerun()
        except psycopg.errors.UniqueViolation:
            st.error("同じ名前のモデルがあります。別の名前を入力するか、更新を選択してください。")
        except (ValueError, psycopg.Error) as exc:
            st.error(str(exc))

with sweep_tab:
    st.subheader("効率と設備費の感度分析")
    st.caption(
        f"往復効率を充電・放電に平方根で等分します（現在値 {spec.charge_efficiency:.1%} / "
        f"{spec.discharge_efficiency:.1%} の非対称性は感度分析では置き換わります）。"
        "他の条件は選択モデルと同じです。"
    )
    rte_range = st.slider("往復効率の範囲 (%)", 1, 100, (30, 90), step=1)
    cost_range = st.slider("設備費倍率の範囲 (%)", 10, 200, (50, 150), step=10)
    sweep_key = (selected, spec, tuple(rte_range), tuple(cost_range))
    if st.button("感度分析を実行"):
        results = []
        for rte in [rte_range[0] + (rte_range[1] - rte_range[0]) * i / 4 for i in range(5)]:
            for multiplier in [cost_range[0] + (cost_range[1] - cost_range[0]) * i / 4 for i in range(5)]:
                efficiency = math.sqrt(rte / 100)
                candidate = replace(spec, charge_efficiency=efficiency, discharge_efficiency=efficiency,
                                    capex_jpy=spec.capex_jpy * multiplier / 100)
                _, summary = simulate(candidate, profile)
                results.append({"往復効率 (%)": round(rte, 2), "設備費倍率 (%)": round(multiplier, 2),
                                "LCOS (円/kWh)": summary["lcos_jpy_kwh"]})
        st.session_state["sweep_result"] = (sweep_key, results)
    saved_sweep = st.session_state.get("sweep_result")
    if saved_sweep and saved_sweep[0] == sweep_key:
        results = saved_sweep[1]
        frame = pd.DataFrame(results)
        _, baseline = simulate(spec, profile)
        baseline_lcos = baseline["lcos_jpy_kwh"]
        st.write("基準モデルの概算 LCOS　" +
                 ("算出不可" if baseline_lcos is None else f"{baseline_lcos:,.2f} 円/kWh"))
        show_costs(spec, baseline)
        st.caption("表の値は円/kWh。行は往復効率、列は設備費倍率です。基準値は元の充放電効率で計算します。"
                   "充電電力費の比率が大きい場合、設備費変更による LCOS の変化率は小さくなります。")
        pivot = frame.pivot_table(index="往復効率 (%)", columns="設備費倍率 (%)",
                                  values="LCOS (円/kWh)", aggfunc="first")
        st.dataframe(pivot.style.format("{:,.2f}", na_rep="算出不可"))
        checks = check_sensitivity_monotonicity(results)
        check_frame = pd.DataFrame([
            {"検査": name, "結果": "判定不可" if passed is None else "合格" if passed else "要確認"}
            for name, passed in checks.items()
        ])
        st.subheader("単調性チェック")
        st.dataframe(check_frame, hide_index=True)
        sensitivity_report = (
            "# 感度分析の検証\n\n" + report_header(model["name"], model["evidence_type"], model["source"])
            + f"- 往復効率範囲: {rte_range[0]}–{rte_range[1]}%\n"
            + f"- 設備費倍率範囲: {cost_range[0]}–{cost_range[1]}%\n"
            + "- 各範囲を5点で探索し、充放電効率は平方根で等分\n"
            + ("- 基準 LCOS: 算出不可\n\n" if baseline_lcos is None else
               f"- 基準 LCOS: {baseline_lcos:,.2f} 円/kWh\n\n")
            + "## 単調性チェック\n\n"
            + "\n".join(f"- {row['検査']}: {row['結果']}" for _, row in check_frame.iterrows())
            + "\n\n## 全結果\n\n" + markdown_results(frame)
        )
        csv_col, md_col = st.columns(2)
        csv_col.download_button("感度分析の全結果を CSV で保存", csv_excel(frame),
                                "energy_sim_sensitivity.csv", mime="text/csv")
        md_col.download_button(
            "感度分析レポートを Markdown で保存",
            sensitivity_report,
            "energy_sim_sensitivity.md", mime="text/markdown",
        )

with history_tab:
    st.subheader("保存済み実行の比較")
    try:
        history = db.list_experiments()
        if history:
            frame = pd.DataFrame([history_record(record) for record in history])
            numeric = [column for column in frame if "（MWh）" in column or "（円/kWh）" in column]
            st.dataframe(frame.style.format("{:,.2f}", subset=numeric, na_rep="算出不可"), hide_index=True)
        else:
            st.info("まだ保存済みの実行はありません。")
    except psycopg.Error as exc:
        st.error(str(exc))
