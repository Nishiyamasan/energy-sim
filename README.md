# Energy Storage Lab

エネルギー貯蔵の仮説を PostgreSQL に登録し、Python と Streamlit で年間の運用と概算費用を比較する試作です。

## Windows PowerShell での起動

プロジェクトのルートで実行します。既存の `sim/.venv` を使用する例です。

```powershell
docker compose up -d db
docker compose ps
if (!(Test-Path .\sim\.venv\Scripts\python.exe)) { py -m venv sim/.venv }
& .\sim\.venv\Scripts\python.exe -m pip install -r requirements-lab.txt
& .\sim\.venv\Scripts\python.exe -m core.migrate
& .\sim\.venv\Scripts\python.exe -m streamlit run app.py
```

ブラウザで表示された Local URL を開きます。仮想環境がなければ、先に `py -m venv sim/.venv` を実行してください。

既定の接続先は localhost:5432 の energy_sim です。変更する場合は `DATABASE_URL` または `ENERGY_SIM_DSN`、もしくは `PGHOST`、`PGPORT`、`PGDATABASE`、`PGUSER`、`PGPASSWORD` を設定します。既存の DB ボリュームにも `core.migrate` を実行できます。新しいテーブルを作成し、同名の既存モデルは上書きしません。従来の SQL とレポートはそのまま残ります。

既存の WSL 仮想環境を使う場合は、WSL でプロジェクトのルートに移動し、次を実行します。

```bash
cd /mnt/c/src/energy-sim
docker compose up -d db
test -x ./sim/.venv-wsl/bin/python || python3 -m venv sim/.venv-wsl
./sim/.venv-wsl/bin/python -m pip install -r requirements-lab.txt
./sim/.venv-wsl/bin/python -m core.migrate
./sim/.venv-wsl/bin/python -m streamlit run app.py
```

## 使い方

1. 「モデル編集」で容量、充放電出力、効率、待機損失、費用、耐用年数を入力して新規登録します。
2. 根拠区分と出典・測定条件を記録します。初期モデルはすべて仮説値です。
3. 左側でモデルを選び、「実行・結果」で年間計算します。結果を保存すると、実行時のモデル値と時間別結果を DB に保存します。
4. 「条件探索」で往復効率と設備費を変化させ、概算 LCOS を比較します。
5. 「保存済み比較」で過去の実行結果を確認します。

## 計算の前提

- 合成した 8,760 時間の太陽光発電と需要を使用します。実測データではありません。
- 余剰発電を充電し、不足時に放電します。系統からの購入、売電、最適化運転は扱いません。
- 初期貯蔵量はゼロです。充放電出力、容量、効率、時間当たりの待機損失を適用します。年末残量は翌年に繰り越しません。
- 概算 LCOS は年換算設備費、年間運用費、充電量に応じた電力費の合計を年間放電量で割ります。同じ年間運用が続くと仮定し、設備交換・劣化・残存価値は未反映です。放電量がゼロの場合は算出しません。
- 季節間貯蔵の評価では複数年の気象、年境界の貯蔵量、設備寿命などの検証が必要です。
- 感度分析では充電効率と放電効率を往復効率の平方根に設定します。

## 検証

```powershell
& .\sim\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

DB 統合テストは `ENERGY_SIM_DB_TEST=1` を設定した場合に実行されます。テストの書き込みはロールバックされます。
Streamlit の画面テストは `ENERGY_SIM_UI_TEST=1` を設定して同じテストコマンドを実行します。どちらも起動済みの DB が必要です。

物理計算と費用計算は `core/model.py`、DB 操作は `core/database.py`、スキーマは `sql/003_storage_lab.sql` にあります。
