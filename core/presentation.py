"""Formatting and explanatory reports for the Streamlit interface."""
from datetime import timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .database import ENGINE_VERSION, PROFILE_NAME
from .model import capital_recovery_factor

EVIDENCE_LABELS = {"hypothesis": "仮説", "estimate": "推定", "estimated": "推定", "measured": "実測"}
ASSUMPTIONS = "合成 8,760 時間、系統買電なし、劣化・設備交換費は未反映の概算です。"
LEGACY_NOTE = "旧 SQL 001/002 の比較表は入力と LCOS 計算式が異なります。現行結果との直接比較には注意してください。"


def evidence_label(value):
    return EVIDENCE_LABELS.get(value, "未確認")


def jst_text(value):
    """Format an aware database timestamp without guessing a naive timezone."""
    if value.tzinfo is None:
        return value.strftime("%Y-%m-%d %H:%M:%S") + "（時差不明）"
    try:
        jst = ZoneInfo("Asia/Tokyo")
    except ZoneInfoNotFoundError:
        from datetime import timedelta
        jst = timezone(timedelta(hours=9), "JST")
    return value.astimezone(jst).strftime("%Y-%m-%d %H:%M:%S JST")


def cost_breakdown(spec, summary):
    capital = spec.capex_jpy * capital_recovery_factor(spec.discount_rate, spec.lifetime_years)
    operating = spec.opex_jpy_per_year
    charging = summary["charge_mwh"] * 1000 * spec.charging_cost_jpy_kwh
    total = capital + operating + charging
    return {"年換算設備費（円/年）": capital, "運用費（円/年）": operating,
            "充電電力費（円/年）": charging,
            "充電電力費比率（%）": 100 * charging / total if total > 0 else None}


def history_record(record):
    snapshot, summary = record["model_snapshot"], record["summary"]
    return {
        "実行 ID": record["id"], "モデル": snapshot["name"],
        "概算 LCOS（円/kWh）": summary.get("lcos_jpy_kwh"),
        "放電量（MWh）": summary.get("discharge_mwh"),
        "変換・待機損失（MWh）": summary.get("loss_mwh"),
        "未供給（MWh）": summary.get("unmet_mwh"),
        "充電量（MWh）": summary.get("charge_mwh"),
        "出力抑制（MWh）": summary.get("curtailed_mwh"),
        "根拠区分": evidence_label(snapshot.get("confidence_tier", snapshot.get("evidence_type"))),
        "出典・条件": snapshot.get("source_ref", snapshot.get("source", "")),
        "プロファイル": record.get("profile_name", ""),
        "エンジン版": record.get("engine_version", ""),
        "保存日時": jst_text(record["created_at"]),
    }


def csv_excel(frame):
    return frame.to_csv(index=False).encode("utf-8-sig")


def report_header(name, evidence_type, source, profile=PROFILE_NAME, version=ENGINE_VERSION):
    return (f"- モデル: {name}\n- 根拠区分: {evidence_label(evidence_type)}\n"
            f"- 出典・条件: {source or '未記入'}\n- プロファイル: {profile}\n"
            f"- エンジン版: {version}\n- 前提: {ASSUMPTIONS}\n")
