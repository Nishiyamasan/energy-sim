# energy-sim 計算仕様

本書はリポジトリの Python、SQL、テストを静的に読んで整理した仕様である。実測データとの照合、外部文献との突合、テスト実行による今回の確認は行っていない。

## 1. 前提とスコープ

現行の Storage Lab は、**仮説値を初期値とする 8,760 時間のプロトタイプ**である。合成した太陽光発電・需要を 1 時間刻みで与え、単一の電力接続点で貯蔵を運転する。モデル値は DB から取得でき、根拠区分と出典を記録できる。初期モデルの数値は `hypothesis` として登録される。実測との一致や特定技術の性能を保証しない。

- 合成時系列の生成は [core/model.py](../core/model.py) の `synthetic_year`、初期値は [sql/003_storage_lab.sql](../sql/003_storage_lab.sql) の `storage_models` を参照。実測時系列の取り込みや文献値との自動照合は確認できない。
- 設備劣化、交換費、系統購入・売電、ネットワーク制約、運転の最適化は `simulate` に実装されていない。実設備への適用には別途検証が必要である。
- 旧 [sql/001_scenario_economics.sql](../sql/001_scenario_economics.sql) は `scenario_economics`、[sql/002_scenario_economics_seed_and_view.sql](../sql/002_scenario_economics_seed_and_view.sql) は旧データへの投入と `v_scenario_comparison` を定義する。旧 LCOS の固定費分母は `duration_hours × annual_cycles × 1000` で、出力や実際の放電量は含まれない。想定出力の明示がなく、単位の妥当性は要確認である。
- [sql/003_storage_lab.sql](../sql/003_storage_lab.sql) は別のモデル・実行・時間別結果テーブルを作る。現行の `core.model.simulate` は放電量を計算する。旧ビューと計算式・入力・保存先は同一ではなく、旧ビューを現行 LCOS として扱えない。旧ビューの参照は [sim/export_comparison.py](../sim/export_comparison.py) の `fetch_comparison_rows` にある。

## 2. 用語と数式

### 2.1 LCOS

LCOS は貯蔵から送り出す電力 1 kWh 当たりの費用の指標である。この実装は年換算した概算値を使う。記号を次のように置く。

- $C$ は初期設備費（円）、$O$ は年間運用費（円/年）。
- $E_c$ は接続点から充電した年間電力量（MWh）、$E_d$ は接続点へ放電した年間電力量（MWh）。
- $p$ は充電電力単価（円/kWh）、$a$ は資本回収係数。

$$
\mathrm{LCOS} =
\frac{Ca+O+1000E_c p}{1000E_d}
\quad [\mathrm{円/kWh}]
$$

分母は**送出側の放電電力量**である。充電電力量を分母にすると損失を反映した送出単価にならない。変換・待機損失は SOC と実際の放電量に反映される。分母から損失を再度差し引かない。充電電力費は実際に充電した量に掛け、余剰発電の全量には掛けない。単価を機会費用とみなすかどうかは入力の解釈であり、コードは判定しない。

実装は [core/model.py](../core/model.py) の `simulate` の `totals["lcos_jpy_kwh"]`。1 時間刻みの各 MW 値を 1 h 掛けしたものが MWh となる。8760 行、初期 SOC ゼロ、放電量正の場合のみ算出し、それ以外は `None` を返す。8760 行であることだけでは実際の暦やデータの品質は検証できない。年末残量に価値を付けず、同じ年間運用を繰り返す年換算の近似である。年境界の SOC を循環させる処理や寿命全期間の個別割引計算は実装されていない。

年末に残ったエネルギーの充電費は分子に含まれ、その年の放電量には入らない。残量を翌年に利用する評価や残存価値を認める評価と比べ、他条件が同じなら LCOS を高める方向に働く。差の大きさは残量、単価、翌年の運転に依存する。年境界を変えると運転自体も変わるため、補正後の差の符号や大きさは再計算が必要である。

毎年の放電量と費用が一定で、設備費を時点ゼロに一括支出し、年次費用と放電量を各年末に計上する場合を考える。交換費・残存価値がなく、同じ割引率と期間を使うなら、寿命全期間の割引費用を割引放電量で割る式は、ここでの CRF による年換算式と一致する。年ごとに運転や費用が変わる場合は一致を保証しない。

年金現価係数を $A=\sum_{t=1}^{n}(1+r)^{-t}=1/a$ とすると、全期間の比は $[C+(O+1000E_cp)A]/[1000E_d A]$ となる。分子・分母を $A$ で割ると 2.1 の式になる。これは [core/model.py](../core/model.py) の `capital_recovery_factor` と `simulate` の式から導かれる関係で、全期間割引計算の実装や専用テストは未確認である。

### 2.2 資本回収係数

割引率 $r$ は年率、耐用年数 $n$ は年数である。初期設備費を毎年の一定額に換算する係数を CRF と呼ぶ。

$$
a=\begin{cases}
1/n & r=0\\
\dfrac{r(1+r)^n}{(1+r)^n-1} & r>0
\end{cases}
$$

実装は同値な $r/[1-(1+r)^{-n}]$ を `log1p` と `expm1` で計算する。年換算設備費 $Ca$ に年間 OPEX と充電電力費を加える。Python の入力検証は割引率・費用を非負、耐用年数を正の整数とする。UI の割引率入力は 0〜1 に制限される。対応箇所は [core/model.py](../core/model.py) の `capital_recovery_factor`、`StorageSpec.validate`、`simulate` と [app.py](../app.py) のモデル編集フォーム。

### 2.3 効率

充電効率 $\eta_c$ は入力電力のうち貯蔵に入る比率、放電効率 $\eta_d$ は貯蔵から取り出すエネルギーのうち接続点に届く比率である。変換のみの往復効率は $\eta_c\eta_d$。待機損失や期間端の残量がある場合、期間合計の放電量 / 充電量がこの積に一致するとは限らない。

感度分析では指定した往復効率 $R$ に対し $\eta_c=\eta_d=\sqrt{R}$ と置く。これは比較のための対称化であり、実設備の充放電効率が等しいという実測上の主張ではない。待機損失率は選択モデルのまま残る。対応箇所は [core/model.py](../core/model.py) の `simulate`、[app.py](../app.py) の「条件探索」内の `math.sqrt(rte / 100)` と `replace`。

### 2.4 根拠区分とスナップショット

DB の `storage_models.evidence_type` は `measured`、`estimate`、`hypothesis` のいずれかで、`source` に出典・条件を自由記述する。保存時に `estimate` を `estimated` に変換して `confidence_tier` に入れ、`source_ref` に `source` をコピーする。根拠区分や出典の真偽を自動判定する処理は確認できない。区分はモデル単位であり、各パラメータ個別の根拠は構造化されていない。

`save_experiment` は入力値、名称、根拠情報を JSONB の `model_snapshot` に保存する。UI は実行時のモデル辞書をセッションにコピーし、その値を保存時に使う。後から `save_model` でモデルを更新しても既存スナップショットは更新されない。DB の更新を禁止するトリガーや権限設定はこの SQL にないため、DB 管理者による直接変更まで防ぐ不変性は保証しない。エンジン版は文字列 `1.0`、プロファイル名は既定で `synthetic_8760_v1` となる。コードのハッシュや全実行環境の保存は確認できない。

対応箇所は [core/database.py](../core/database.py) の `save_model`、`save_experiment`、[sql/003_storage_lab.sql](../sql/003_storage_lab.sql) の `storage_models` と `storage_experiments`、[app.py](../app.py) の `canonical_confidence_tier` と実行・保存処理。更新後も保存値が変わらないことを [tests/test_database.py](../tests/test_database.py) の `DatabaseTests.test_experiment_round_trip` が任意の DB 統合テストとして検査する。

## 3. 1 時間ステップの制約と順序

以下では前時点の貯蔵量を $S$（MWh）、容量を $K$（MWh）、待機損失率を $\lambda$（1 時間当たり）とする。充電・放電電力 $P_c,P_d$ は接続点側の MW で、ここでは $\Delta t=1\,\mathrm{h}$ である。

1. **入力検証**　`StorageSpec.validate` は有限値、正の容量・出力、$0<\eta_c,\eta_d\le1$、$0\le\lambda<1$ などを確認する。初期 SOC は既定でゼロ、指定時は 0〜容量の範囲とする。各時点の発電・需要は有限の非負値を要求する。
2. **待機損失**　先に $L_s=\lambda S$ を差し引き、$S'=S-L_s$ とする。充電した直後の量には同じステップの待機損失を掛けない。
3. **需給差**　発電から需要を引き、$D=G-Q$ とする。余剰時は充電、不足時は放電する。両者は同時に正にならず、系統からの追加購入はない。
4. **充電**　充電上限を $P_{c,\max}$ とすると、$P_c=\min(\max(D,0),P_{c,\max},\max(0,K-S')/\eta_c)$。余った発電は出力抑制として記録する。
5. **放電**　放電上限を $P_{d,\max}$ とすると、$P_d=\min(\max(-D,0),P_{d,\max},S'\eta_d)$。不足のうち放電で補えない量を未供給として記録する。
6. **残量と損失**　$S_{next}=S'+P_c\eta_c-P_d/\eta_d$（1 h を掛けたエネルギーとして扱う）。変換損失は $P_c(1-\eta_c)+P_d(1/\eta_d-1)$ に 1 h を掛けた値で、待機損失を加えて `loss_mwh` とする。出力 SOC の記録時は負値をゼロに丸める。

対応実装は [core/model.py](../core/model.py) の `simulate`。保存則は $S+P_c\Delta t-P_d\Delta t-L=S_{next}$、需給収支は $G+P_d+U=Q+P_c+C_{curt}$ である。$U$ は未供給、$C_{curt}$ は出力抑制。現在の時間幅は固定なので、別の時間幅に拡張する場合はエネルギーと電力の換算を変更する必要がある。

### 検査との対応

| 検査 | 実装・テスト |
|---|---|
| 時間別の蓄電量収支 | `validate_simulation`、[tests/test_conservation.py](../tests/test_conservation.py) の `test_hourly_balance` |
| 需給収支・残量と出力の上下限・集計値 | `validate_simulation`、同ファイルの `test_automatic_invariant_checks` |
| 同時充放電・出力制限 | 同ファイルの `test_limits` |
| 損失ゼロ・初期 SOC | 同ファイルの `test_lossless`、`test_initial_soc` |
| 容量・待機損失・不正入力 | [tests/test_model.py](../tests/test_model.py) の `test_standing_loss_and_capacity`、`test_invalid_input` |
| 再計算との一致 | `check_reproducibility`、`test_automatic_invariant_checks`、`test_initial_soc` |

`validate_simulation` は残差と上限判定に絶対許容差 $10^{-8}$ を使い、集計値には相対・絶対許容差を使う。破損した SOC を検出するテストがある。`check_reproducibility` は与えた仕様・プロファイル・初期 SOC で再計算し、値を許容差付きで照合する。同じ実装同士の一致は物理モデルの外部妥当性を証明しない。UI の検証表示は [app.py](../app.py) の `show_result` を参照。

## 4. 感度分析で直感とズレる挙動

### 設備費を変えても LCOS の変化率が小さい

他の入力が同じなら、設備費を倍率 $m$ にしたときの LCOS 差は

$$
\Delta\mathrm{LCOS}=\frac{(m_2-m_1)Ca}{1000E_d}
$$

となる。充電電力費 $1000E_cp$ が大きいと、固定費が変わっても**総 LCOS に対する変化率**は小さく見える。放電量が一定なら設備費に対する絶対差は上式どおりである。設備費がゼロ、放電量がゼロ、または表示丸めの影響がある場合は解釈に注意する。放電量ゼロでは LCOS 自体を算出しない。

根拠は [core/model.py](../core/model.py) の `simulate`、[app.py](../app.py) の条件探索での `capex_jpy=spec.capex_jpy * multiplier / 100`、[tests/test_model.py](../tests/test_model.py) の `test_capex_multiplier_changes_annualized_cost`。同テストは設備費だけを変えた差を式と照合する。

### 効率を上げたとき

効率が変わると充電量、放電量、抑制量も変わり得るため、単純に LCOS を往復効率で割った値にはならない。UI は往復効率と設備費倍率をそれぞれ 5 点に振り、各組み合わせを再計算する。`check_sensitivity_monotonicity` は設備費倍率ごとに効率上昇時の LCOS 非増加、効率ごとに設備費上昇時の LCOS 非減少を許容差 $10^{-9}$ で調べる。比較点が一つ以下の群は飛ばし、比較対象に `None` があれば判定不可となる。検査は与えられた点での方向確認であり、あらゆる運転条件での単調性の証明ではない。

対応箇所は [core/model.py](../core/model.py) の `check_sensitivity_monotonicity`、[app.py](../app.py) の条件探索、[tests/test_model.py](../tests/test_model.py) の `test_sensitivity_monotonicity_check`。同テストは人工的な結果列を使い、違反を検出することを確認する。

## 5. 面接 Q&A

**Q. 往復効率の根拠は何か。**  
A. 初期モデルの効率は仮説値で、実測・文献による裏付けは確認できていない。計算式と検証の枠組みを先に実装した。実行モデルでは充電効率と放電効率を個別入力し、その積を表示する。感度分析では平方根で対称化する。登録済みモデルの根拠は `source` を確認する。確認先は [sql/003_storage_lab.sql](../sql/003_storage_lab.sql) の初期値、[core/model.py](../core/model.py) の `StorageSpec`、`simulate` と [app.py](../app.py) の条件探索。

**Q. 充放電の順序で残量が負にならないか。**  
A. 待機損失を先に適用し、充電は空き容量、放電は効率を考慮した利用可能量で制限する。余剰と不足は排他的なので同時充放電しない。確認先は `simulate` と [tests/test_conservation.py](../tests/test_conservation.py) の `test_limits`、`test_hourly_balance`。

**Q. LCOS の分母は適切か。**  
A. 接続点へ送出した年間放電量を kWh に換算する。損失は放電量に反映済みで二重控除しない。年末残量や年境界の扱いに制約があり、長期評価では追加検証が必要である。確認先は `simulate` と [tests/test_model.py](../tests/test_model.py) の `test_annual_cost`。

**Q. 割引率を上げると符号と大きさはどうなるか。**  
A. 他条件一定で設備費が正なら CRF の上昇に伴い LCOS は上がる。差は $C[a(r_2,n)-a(r_1,n)]/(1000E_d)$。設備費ゼロならこの項の差はゼロである。例えば 20 年では CRF は 0% で 0.05、4% で約 0.0736。実装は `capital_recovery_factor` と `simulate`。割引率を振る専用テストは未確認であり、`test_annual_cost` は 0% と 4% の式を使用する。

**Q. 妥当性は何で判断し、何が未確認か。**  
A. 保存則、上限、集計、再計算一致を検査する。これは実装の内部整合性を確認する材料である。実測照合、文献値の検証、季節間運転の年境界、設備劣化の妥当性は未確認。確認先は `validate_simulation`、`check_reproducibility`、[tests/test_conservation.py](../tests/test_conservation.py) と [tests/test_database.py](../tests/test_database.py)。

**Q. 劣化や交換費を無視すると、どの方式が有利に見えるか。**  
A. 交換が頻繁な方式や、使用に伴う性能低下が大きい方式の費用を過小評価し得る。どの方式が最も有利に見えるかは寿命、運転回数、交換費に依存し、現行モデルからは順位を確定できない。確認先は [core/model.py](../core/model.py) の `StorageSpec`、`simulate`。交換・劣化の項はない。

**Q. 3 方式を同じモデルで比較してよいか。**  
A. 電力接続点の入出力にそろえた概算比較はできる。水素・アンモニアの製造、輸送、再変換などを個別設備として計算する処理はない。比較境界に含める工程の損失と費用を入力値に反映し、用途が異なる場合は別途検証する。確認先は [core/model.py](../core/model.py) の `simulate` と [sql/003_storage_lab.sql](../sql/003_storage_lab.sql) の `storage_models`。

**Q. 水素の長期貯蔵の価値は評価できていますか。**
A. 季節間貯蔵の価値はまだ評価できていない。合成プロファイルは日内変動と季節変動を持つが、季節をまたぐ貯蔵の評価に十分かは未確認である。容量 6,000 MWh に対して最大約 132 MWh という値は、今回の静的確認では再計算していない。確認時は水素モデルの入力値と `simulate` の `soc_mwh` 最大値を併記する。設備費は容量と連動しないため、容量を変える際は別途見直す。確認先は [core/model.py](../core/model.py) の `synthetic_year`、`simulate` と [sql/003_storage_lab.sql](../sql/003_storage_lab.sql) の初期値。

## 6. 口頭説明用の 30 秒サマリー

仮の発電量と需要を 1 時間ずつ比較し、余った電気を貯め、不足時に取り出します。容量、出力、充放電の効率、待機損失を反映して残量を更新します。年間の放電量と設備費・運用費・充電電力費から、送り出した電気 1 kWh 当たりの概算費用を計算します。今は仮説値を使う試作で、実測による性能確認は今後の課題です。
