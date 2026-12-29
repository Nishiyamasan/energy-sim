"""Streamlit interface for the energy storage lab."""
from dataclasses import asdict, replace
import math

import pandas as pd
import psycopg
import streamlit as st

from core import database as db
from core.model import StorageSpec, simulate, synthetic_year

st.set_page_config(page_title="Energy Storage Lab", layout="wide")
st.title("Energy Storage Lab")
st.caption("貯蔵方式の仮説を登録し、同じ年間プロファイルで比較します。")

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
selected = st.sidebar.selectbox("保存済みモデル", list(labels), format_func=labels.get)
model = by_id[selected]
spec = db.spec_from_record(model)
profile = synthetic_year()
run_tab, edit_tab, sweep_tab, history_tab = st.tabs(["実行・結果", "モデル編集", "条件探索", "保存済み比較"])

def show_result(rows, summary):
    cols = st.columns(4)
    cols[0].metric("放電量", f'{summary["discharge_mwh"]:,.1f} MWh')
    cols[1].metric("変換・待機損失", f'{summary["loss_mwh"]:,.1f} MWh')
    cols[2].metric("未供給", f'{summary["unmet_mwh"]:,.1f} MWh')
    lcos = summary["lcos_jpy_kwh"]
    cols[3].metric("概算 LCOS", "算出不可" if lcos is None else f"{lcos:,.2f} 円/kWh")
    st.write(f'充電量 {summary["charge_mwh"]:,.1f} MWh / 出力抑制 {summary["curtailed_mwh"]:,.1f} MWh')
    start_day = st.slider("表示開始日", 1, 359, 1, key="chart_day")
    frame = pd.DataFrame(rows).set_index("hour")
    week = frame.loc[(start_day - 1) * 24:(start_day + 6) * 24 - 1]
    st.caption("選択した7日間の電力（MW）")
    st.line_chart(week[["generation_mw", "demand_mw", "charge_mw", "discharge_mw", "unmet_mw"]])
    st.caption("貯蔵量（MWh）")
    st.line_chart(week[["soc_mwh"]])

with run_tab:
    st.subheader(model["name"])
    st.write(f'根拠区分: {model["evidence_type"]} / 出典: {model["source"] or "未記入"}')
    st.write(f"往復効率 {spec.charge_efficiency * spec.discharge_efficiency:.1%} / "
             f"容量 {spec.capacity_mwh:g} MWh / 放電出力 {spec.discharge_mw:g} MW")
    if st.button("年間シミュレーションを実行", type="primary"):
        rows, summary = simulate(spec, profile)
        st.session_state["latest"] = (selected, rows, summary)
        st.session_state["run_model"] = model.copy()
    latest = st.session_state.get("latest")
    if latest and latest[0] == selected:
        _, rows, summary = latest
        show_result(rows, summary)
        with st.expander("結果を保存"):
            if st.button("実行結果を確定して保存", key="save_run"):
                try:
                    snapshot_model = st.session_state.get("run_model")
                    if snapshot_model is None:
                        st.error("モデルを再実行してください。")
                    else:
                        run_id = db.save_experiment(snapshot_model, db.spec_from_record(snapshot_model), rows, summary)
                        st.success(f"実行 ID {run_id} を保存しました。")
                except psycopg.Error as exc:
                    st.error(f"保存できませんでした。{exc}")

with edit_tab:
    st.subheader("モデルの登録・更新")
    st.caption("入力値は仮説としても利用できます。根拠と測定条件を出典欄に記録してください。")
    with st.form("model_form"):
        name = st.text_input("モデル名", value=model["name"])
        a, b = st.columns(2)
        with a:
            capacity = st.number_input("容量 (MWh)", min_value=0.001, value=spec.capacity_mwh)
            charge = st.number_input("充電出力 (MW)", min_value=0.001, value=spec.charge_mw)
            discharge = st.number_input("放電出力 (MW)", min_value=0.001, value=spec.discharge_mw)
            ce = st.number_input("充電効率 (0–1)", min_value=0.0001, max_value=1.0, value=spec.charge_efficiency, format="%.4f")
            de = st.number_input("放電効率 (0–1)", min_value=0.0001, max_value=1.0, value=spec.discharge_efficiency, format="%.4f")
            loss = st.number_input("時間当たり待機損失率 (0–1未満)", min_value=0.0, max_value=0.9999,
                                   value=spec.standing_loss_per_hour, format="%.6f")
        with b:
            capex = st.number_input("初期設備費 (円)", min_value=0.0, value=spec.capex_jpy, step=1000000.0)
            opex = st.number_input("年間運用費 (円)", min_value=0.0, value=spec.opex_jpy_per_year, step=100000.0)
            price = st.number_input("充電電力単価 (円/kWh)", min_value=0.0, value=spec.charging_cost_jpy_kwh)
            rate = st.number_input("割引率 (0–1など)", min_value=0.0, value=spec.discount_rate, format="%.4f")
            life = st.number_input("耐用年数", min_value=1, value=int(spec.lifetime_years), step=1)
            types = ["hypothesis", "estimate", "measured"]
            evidence = st.selectbox("根拠区分", types, index=types.index(model["evidence_type"]))
            source = st.text_area("出典・条件", value=model["source"])
        action = st.radio("保存方法", ["新規登録", "選択中のモデルを更新"])
        submitted = st.form_submit_button("モデルを保存")
    if submitted:
        try:
            updated = StorageSpec(capacity, charge, discharge, ce, de, loss, capex, opex, price, rate, int(life))
            new_id = db.save_model(name, updated, evidence, source, selected if action != "新規登録" else None)
            st.success(f"モデル ID {new_id} を保存しました。")
            st.session_state.pop("latest", None)
            st.rerun()
        except (ValueError, psycopg.Error) as exc:
            st.error(str(exc))

with sweep_tab:
    st.subheader("効率と設備費の感度分析")
    st.caption("往復効率を充電・放電に平方根で等分します。他の条件は選択モデルと同じです。")
    rte_range = st.slider("往復効率の範囲 (%)", 1, 100, (30, 90), step=1)
    cost_range = st.slider("設備費倍率の範囲 (%)", 10, 200, (50, 150), step=10)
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
        frame = pd.DataFrame(results)
        st.dataframe(frame.pivot_table(index="往復効率 (%)", columns="設備費倍率 (%)",
                                       values="LCOS (円/kWh)", aggfunc="first"), use_container_width=True)

with history_tab:
    st.subheader("保存済み実行の比較")
    try:
        history = db.list_experiments()
        if history:
            records = [{"ID": r["id"], "モデル": r["model_snapshot"]["name"],
                        "日時": str(r["created_at"]), **r["summary"]} for r in history]
            st.dataframe(pd.DataFrame(records), use_container_width=True)
        else:
            st.info("まだ保存済みの実行はありません。")
    except psycopg.Error as exc:
        st.error(str(exc))
