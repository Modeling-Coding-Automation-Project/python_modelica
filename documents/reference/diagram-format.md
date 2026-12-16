# 回路図の JSON 形式

[ドキュメント一覧](../README.md) · [Python API](python-api.md)

プロジェクトごとに1つの `diagram.json` に回路図を保存します。1ファイルの上限は 8 MiB です。**Example** から挿入できる [理想昇圧コンバータ](../../src/python_modelica/examples/boost.json) と [ヒートシンク](../../src/python_modelica/examples/heatsink.json) も同じ形式です。

## バージョン 1 の構造

ルートには形式のバージョン `version`、ブロックの配列 `blocks`、配線の配列 `connections` を指定します。シミュレーション条件を含む空の回路図は次の形です。

```json
{
  "version": 1,
  "blocks": [],
  "connections": [],
  "settings": {"time_step": 0.001, "end_time": 1, "solver": "rk4"}
}
```

ブロックと配線はそれぞれ空でない文字列の `id` を持ちます。同じ図の中では、ブロックと配線を通して一意にします。

## シミュレーション設定

`settings` を指定する場合は `time_step`、`end_time`、`solver` が必須です。旧形式の図で `settings` がない場合は既定値が使われ、エディターで次に保存するときに追加されます。

| 項目 | 意味 | 既定値 |
| --- | --- | --- |
| `time_step` | 時間刻み（秒）。0 より大きい有限値 | `0.001` |
| `end_time` | 終了時刻（秒）。0 以上の有限値 | `1` |
| `solver` | 4次ルンゲ・クッタ法 `"rk4"` または前進オイラー法 `"euler"` | `"rk4"` |
| `controller_time_step` | 省略可能。制御周期（秒）。`time_step` の正の整数倍 | `time_step` に追従 |

既定値と検証条件は [simulations/settings.py](../../src/python_modelica/simulations/settings.py) にあります。`solver` は[数値モデルの生成時](simulation.md#数値計算用の-python-ファイルを生成する)に積分法を決めます。設定を変更して保存すると、次の [`run.py` の実行時](simulation.md#runpy-で実行する)にモデルが更新されます。

## 制御コード

ルートの任意項目 `controller_code` に、`Controller.step()` の制御処理を Python のコード文字列で記録できます。改行は JSON で `\n` と表します。生成時に各行共通のインデントを `step()` 内の深さに合わせ、`if` などの内側の字下げは維持します。引数と戻り値は各ブロックの [Read・Write](#コントローラの信号) から生成されます。

例えば直流電圧源 `V1` の `v` を Write に設定した図で、電圧を 0.05 秒後に 12 V から 6 V に切り替えるには、ルートに次の項目を追加します。

```json
{
  "controller_code": "if time < 0.05:\n    V1_v = 12.0\nelse:\n    V1_v = 6.0"
}
```

図の読み込みと保存では構文を検査します。Read または Write を設定して保存すると、この処理を含む `controller.py` が生成されます。制御処理はシミュレーション時に通常の Python コードとして実行されるため、受け取った図は内容と提供元を確認してから実行してください。手編集したファイルの扱いは[編集したコードの保存](../guides/controller.md#編集したコードの保存)を参照してください。

## ブロック

| 項目 | 内容 |
| --- | --- |
| `id` | 配線から参照する識別子 |
| `type` | 下表の部品種別 |
| `name` | 図に表示する一意の名前。半角英字または `_` で始まり、以降は半角英数字と `_` が使用可能。Modelica の予約語は使用不可 |
| `x`, `y` | 中心座標。右が X 軸の正方向、上が Y 軸の正方向 |
| `rotation` | 反時計回りの回転角度。整数の 0、90、180、270 のいずれか |
| `parameters` | 部品ごとのパラメータ名と数値の組み合わせ |
| `initial` | 省略可能。部品ごとの[初期値](#初期値)を有限の数値で指定 |
| `controller` | 省略可能。コントローラが読み書きする信号名を `read` と `write` の配列で指定 |

### 初期値

[時間シミュレーション](simulation.md) では、独立した状態変数に対応する初期値を使用します。省略時は熱質量の `T` が 293.15 K、ほかの値は 0 です。

| 部品 | `initial` の項目 | 指定例 |
| --- | --- | --- |
| 電気部品（熱出力抵抗を除く） | 指定する場合は電圧 `v` [V] と電流 `i` [A] の両方が必要 | `{"v": 1.5, "i": 0}` |
| 熱部品 | 温度または温度差 `T` [K] と熱流量 `Q_flow` [W]。一部だけ指定可能。熱質量の初期温度は 0 K 以上 | `{"T": 298.15}` |
| 熱出力抵抗 | `v`、`i`、`T`、`Q_flow` の一部または全部。`Q_flow` はフィルタ出力の初期値 | `{"Q_flow": 0.2}` |

熱端子が2つなら `T` は温度差 `p.T - n.T`、1つならその端子の絶対温度です。熱出力抵抗の `T` は `heatPort` の絶対温度です。

### コントローラの信号

次の直流電圧源は、現在の電流 `V1_i` を読み取り、端子電圧 `V1_v` を書き込みます。

```json
{
  "id": "v", "name": "V1", "type": "ConstantVoltage",
  "x": 0, "y": 0, "rotation": 270, "parameters": {"V": 12},
  "controller": {"read": ["i"], "write": ["v"]}
}
```

`read` と `write` はそれぞれ省略可能で、同じ配列内では重複を許しません。各配列の順序が [Controller.step の引数と戻り値](../guides/controller.md) に反映されます。

- `read` には部品の全パラメータと、上表でその部品に指定できる変数を使えます。`initial` を省略した場合も、各変数の現在値を取得できます。
- `write` には `delaySteps` を除く部品のパラメータを指定できます。直流電圧源では `V` の代わりに `v`、直流電流源では `I` の代わりに `i` も使えます。同じ `write` 配列に `V` と `v`、または `I` と `i` を同時に指定することはできません。

次の交流電流源は振幅、周波数、位相をそれぞれ読み書きします。`phase` は従来どおり rad で保存します。エディターは入力した deg を rad に変換し、プロジェクトを開くときは rad から deg に戻して表示します。

```json
{
  "id": "iac", "name": "Iac1", "type": "SineCurrent",
  "x": 0, "y": 0, "rotation": 0, "parameters": {"I": 0.25, "f": 50, "phase": 0},
  "controller": {"read": ["I", "f", "phase"], "write": ["I", "f", "phase"]}
}
```

### 部品とパラメータ

[ライブラリ](../guides/editor.md#ライブラリから部品を探す)と同じ順に示します。各部品のパラメータはすべて指定します。数値は有限の値を使用し、単位は含めません。例えば 100 Ω の抵抗は `"parameters": {"R": 100}` と表します。

#### 電気 → アナログ

2端子の部品では回転前の左側が正端子 `p`、右側が負端子 `n` です。グラウンドは上側の端子 `p` のみです。熱出力抵抗は上側の `p` と下側の `n` が電気端子、右側の `heatPort` が熱端子です。

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| グラウンド | `Ground` | `parameters` は `{}` | 端子 `p` の電位を 0 V に固定 |
| 抵抗 | `Resistor` | R = 1 Ω | 正負ともに可 |
| キャパシタ | `Capacitor` | C = 1 F | C ≥ 0 |
| インダクタ | `Inductor` | L = 1 H | L ≥ 0 |
| 熱出力抵抗 | `ResistorWithHeatTransfer` | R = 1 Ω、tau = 0 s、delaySteps = 0 | R・tau は 0 以上、delaySteps は 0 以上の整数 |
| 理想ダイオード | `IdealDiode` | `parameters` は `{}` | 導通時の電圧と遮断時の電流は 0 |
| 理想スイッチ | `IdealClosingSwitch` | control = 0、Ron = 1e-5 Ω、Goff = 1e-5 S | control は 0（開）か 1（閉）、Ron・Goff は 0 以上 |
| ダイオード | `Diode` | Ids = 1e-6 A、Vt = 0.04 V、Maxexp = 15、R = 1e8 Ω | Ids ≥ 0、Vt・Maxexp・R は正 |
| 直流電圧源 | `ConstantVoltage` | V = 1 V | 正負ともに可 |
| 交流電圧源 | `SineVoltage` | V = 1 V、f = 1 Hz、phase = 0 rad | いずれも有限値 |
| 直流電流源 | `ConstantCurrent` | I = 1 A | 正負ともに可 |
| 交流電流源 | `SineCurrent` | I = 1 A、f = 1 Hz、phase = 0 rad | いずれも有限値 |

従来の「電圧源」は「直流電圧源」に表示名が変わりました。`type` は引き続き `ConstantVoltage`、電圧パラメータは `V` で、既存の JSON はそのまま開けます。

グラウンドには初期値を指定する必要がありません。次の例では配線の端点を `{"block": "g", "pin": "p"}` と表します。

```json
{"id": "g", "type": "Ground", "name": "GND1", "x": 0, "y": -120, "rotation": 0, "parameters": {}}
```

#### 熱 → 熱伝達

熱絶縁・熱質量・熱基準点は熱端子 `p` が1つです。ほかの熱部品には熱端子 `p` と `n` があります。熱流量 `Q_flow` の正方向は `p` から `n` です。熱出力抵抗では `heatPort` から熱回路に出る向きを正とします。各部品の式と熱出力抵抗の `tau`、`delaySteps` の使い方は[熱回路のガイド](../guides/thermal.md)を参照してください。

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| 温度源 | `TemperatureSource` | T0 = 293.15 K | 温度差。正負ともに可 |
| 熱流量源 | `HeatFlowRateSource` | Q0 = 1 W | 正負ともに可 |
| 熱伝導 | `ConductiveHeatTransfer` | k = 1 W/(m·K)、A = 1 m²、L = 1 m | すべて正 |
| 熱対流 | `ConvectiveHeatTransfer` | h = 1 W/(m²·K)、A = 1 m² | 両方とも正 |
| 熱放射 | `RadiativeHeatTransfer` | epsilon = 1、A = 1 m² | 0 ≤ epsilon ≤ 1、A > 0 |
| 熱絶縁 | `PerfectInsulator` | `parameters` は `{}` | 端子の熱流量を 0 W に固定 |
| 熱質量 | `ThermalMass` | m = 1 kg、c = 1 J/(kg·K) | 両方とも正 |
| 熱抵抗 | `ThermalResistance` | R = 1 K/W | R > 0 |
| 熱基準点 | `ThermalReference` | `parameters` は `{}` | 端子の温度を 0 K に固定 |

## 配線

`connections` の各要素には `id` と両端の `from`、`to` を指定します。端点は `{"block": "r", "pin": "p"}` のようにブロック ID と端子名の組み合わせで表します。ブロック名を変えても接続は保たれます。

両端は対等で、信号の向きはありません。電気端子同士、熱端子同士を接続します。電気端子と熱端子の直接接続、同じ端子への自己接続、両端を入れ替えただけの重複配線は無効です。中継点を指定する場合は、`points` に `x` と `y` を持つオブジェクトを通過順に並べます。

既存の配線に端子を接続した場合も、エディターはその端子と既存の配線の片端を結ぶ配線を1本追加します。分岐の位置は両方の配線の `points` に保存します。新しい端子から分岐点までの区間では、手動で指定した中継点だけを保存し、自動で曲げる位置は描画時に端子の位置と向きから求めます。接続関係は `from` と `to` をたどって判定するため、座標が一致するだけの配線はつながりません。

### 例　電圧源と抵抗を1本の配線でつなぐ

```json
{
  "version": 1,
  "blocks": [
    {"id": "v", "type": "ConstantVoltage", "name": "V1", "x": -120, "y": 0, "rotation": 0, "parameters": {"V": 12}},
    {"id": "r", "type": "Resistor", "name": "R1", "x": 120, "y": 80, "rotation": 0, "parameters": {"R": 100}}
  ],
  "connections": [
    {
      "id": "w1",
      "from": {"block": "v", "pin": "n"},
      "to": {"block": "r", "pin": "p"},
      "points": [{"x": 0, "y": 0}, {"x": 0, "y": 80}]
    }
  ]
}
```

### 例　熱出力抵抗と熱質量をつないで計算する

直流電圧源と熱出力抵抗を使う例です。熱端子 `heatPort` から熱質量に熱を伝え、コントローラで熱質量の温度と熱流量を読み取ります。

```json
{
  "version": 1,
  "blocks": [
    {"id": "v", "type": "ConstantVoltage", "name": "V1", "x": -200, "y": 0, "rotation": 270,
     "parameters": {"V": 10}},
    {"id": "g", "type": "Ground", "name": "GND1", "x": -200, "y": -160, "rotation": 0, "parameters": {}},
    {"id": "r", "type": "ResistorWithHeatTransfer", "name": "Rheat1", "x": 0, "y": 0, "rotation": 0,
     "parameters": {"R": 10, "tau": 0.5, "delaySteps": 2}},
    {"id": "m", "type": "ThermalMass", "name": "Mass1", "x": 200, "y": 0, "rotation": 0,
     "parameters": {"m": 0.2, "c": 500}, "initial": {"T": 298.15}, "controller": {"read": ["T", "Q_flow"]}}
  ],
  "connections": [
    {"id": "w1", "from": {"block": "v", "pin": "p"}, "to": {"block": "r", "pin": "p"}},
    {"id": "w2", "from": {"block": "v", "pin": "n"}, "to": {"block": "r", "pin": "n"}},
    {"id": "w3", "from": {"block": "v", "pin": "n"}, "to": {"block": "g", "pin": "p"}},
    {"id": "heat", "from": {"block": "r", "pin": "heatPort"}, "to": {"block": "m", "pin": "p"}}
  ]
}
```

既定の計算条件では 1 秒後の `Mass1.T` は約 298.20655 K、`Rheat1.Q_flow` は約 8.64 W です。[可視化画面](../guides/viewer.md)で両方の波形を確認できます。

JSON の検証条件は[部品の定義と検証処理](../../src/python_modelica/blocks/electrical.py)にあります。
