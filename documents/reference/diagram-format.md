# 回路図の JSON 形式

[ドキュメント一覧](../README.md) · [Python API](python-api.md)

プロジェクト直下の `diagram.json` に最上位の図を保存します。[ライブラリ](#サブシステムとポート)を使う場合は、内部の図をライブラリごとに保存します。ライブラリを展開した図のサイズ上限は 8 MiB です。**Example** から挿入できる [交流電源の直列RLC回路](../../src/python_modelica/examples/rlc.json)、[昇圧コンバータ](../../src/python_modelica/examples/boost.json)、[三相電圧形インバータ](../../src/python_modelica/examples/three_phase_inverter/diagram.json)、[物体の冷却](../../src/python_modelica/examples/cooling.json)、[ヒートシンク](../../src/python_modelica/examples/heatsink.json)、[質量とバネの振動](../../src/python_modelica/examples/mass_spring.json)、[回転軸のねじり振動](../../src/python_modelica/examples/torsional_spring.json)、[直方体の落下と衝突](../../src/python_modelica/examples/box_drop.json)、[二重振子](../../src/python_modelica/examples/double_pendulum.json)、[四節リンク](../../src/python_modelica/examples/four_bar.json)、[回転型倒立振子](../../src/python_modelica/examples/rotary_inverted_pendulum.json) も同じ形式です。

## バージョン 1 の構造

ルートには形式のバージョン `version`、ブロックの配列 `blocks`、配線の配列 `connections`、シミュレーション設定 `settings` が必要です。シミュレーション条件を含む空の回路図は次の形です。

```json
{
  "version": 1,
  "blocks": [],
  "connections": [],
  "settings": {"time_step": 0.001, "end_time": 1, "solver": "rk4", "simulation_mode": "normal"}
}
```

ブロックと配線の `id` には、空白以外の文字を含む印字可能な文字列を使います。各ファイル内で、サブシステム内部も含めてブロックと配線の `id` を一意にします。読み込み時にライブラリを展開し、プロジェクト全体で `id` が重複しないように割り当てます。ブロック名は同じ `blocks` 配列の中で、物理部品、サブシステム、ポートを通じて一意にします。

## シミュレーション設定

`settings` には `time_step`、`end_time`、`solver` を指定します。次の表の既定値は新規作成時の値です。読み込んだ JSON に必須項目が欠けている場合はエラーになります。

| 項目 | 意味 | 既定値 |
| --- | --- | --- |
| `time_step` | 固定ステップでは時間刻み、可変ステップでは基準周期（秒）。制御周期とむだ時間の基準になる、0 より大きい有限値 | `0.001` |
| `domain_time_steps` | [ドメイン別のサンプル時間](simulation.md#ドメイン別のサンプル時間)（秒）。キーは `electrical`、`threePhase`、`thermal`、`translational`、`rotational`、`multibody`、`isothermalLiquid`、`thermalLiquid`、`twoPhaseFluid`。値は `time_step` の正の整数倍で、省略したドメインには `time_step` を使用 | 省略時は一括 |
| `output_interval` | 省略可能。可変ステップの[結果の記録](simulation.md#結果の記録)に使う出力間隔（秒）。0 より大きい有限値。基準周期の整数倍でなくても指定できます | 省略時は `time_step` |
| `end_time` | 終了時刻（秒）。0 以上の有限値 | `1` |
| `simulation_mode` | 省略可能。`"normal"` はノーマル、`"numba"` は[アクセラレータ（Numba）](simulation.md#numba-で数値計算を高速化する)、`"cpp"` は[アクセラレータ（C++）](simulation.md#c-で行列計算を実行する) | `"normal"` |
| `solver` | 固定ステップは `"rk4"` または `"euler"`。可変ステップは `"rk45"` または `"radau"` | `"rk4"` |
| `max_step` | 省略可能。可変ステップの最大ステップサイズ（秒）。0 より大きい有限値 | 省略時は `time_step` |
| `rtol` | 省略可能。可変ステップの相対許容誤差。0 より大きい有限値 | `1e-6` |
| `atol` | 省略可能。可変ステップの絶対許容誤差。0 より大きい有限値 | `1e-9` |
| `gravity` | 省略可能。マルチボディの −Z 方向の重力加速度 [m/s²]。0 以上の有限値 | `9.80665` |
| `isothermal_liquid` | プロジェクト共通の[等温液体の設定](#等温液体)を表すオブジェクト | `{"fluid": "Water"}` |
| `thermal_liquid_fluid` | プロジェクト共通の[熱液体の識別子](../guides/thermal-liquid.md#液体の選択) | `"ConstantWater"` |
| `thermal_liquid_concentration` | 水溶液の分率。海水は 0～0.12、ほかの水溶液は質量分率 0～0.6、体積分率 0.1～0.6 | 海水は 0.035、ほかの水溶液は 0.1 |
| `thermal_liquid_basis` | `"mass"` は質量分率、`"volume"` は体積分率。体積分率は 2 種のグリコール水溶液に対応 | `"mass"` |
| `two_phase_fluid` | 省略可能。プロジェクト全体の二相流体に適用する[作動流体の識別子](../guides/two-phase-fluid.md#作動流体の選択)。例は `"R134a"` | `"Water"` |
| `controller_time_step` | 省略可能。制御周期（秒）。`time_step` の正の整数倍 | `time_step` に追従 |

既定値と検証条件は [simulations/settings.py](../../src/python_modelica/simulations/settings.py) にあります。`solver` の値から固定・可変の区別が決まり、固定ステップでは `time_step` ごとに計算結果を記録し、`output_interval`、`max_step`、`rtol`、`atol` は使いません。設定を変更して保存すると、次の [`run.py` の実行時](simulation.md#runpy-で実行する)にモデルが更新されます。

## 機構ビューアの視点

[機構ビューアで保存した視点](../guides/multibody.md#カメラと再生)は、`diagram.json` のルートに `settings` と並ぶ任意項目 `camera` として記録します。`camera` を省略すると、初めて表示するときに機構全体が画面に収まるように視点を決めます。

```json
{
  "camera": {
    "target": [0, 0, 0],
    "distance": 5,
    "yaw": 0.96,
    "pitch": -0.45
  }
}
```

`camera` を指定する場合は次の 4 項目が必要です。すべての数値は有限値です。

| 項目 | 意味 |
| --- | --- |
| `target` | 注視点のワールド座標 [m]。X、Y、Z の順に並べた 3 要素の配列 |
| `distance` | カメラから注視点までの距離 [m]。0 より大きい値 |
| `yaw` | 視線の方位角 [rad]。+X 方向を 0 として +Y 方向に向かう回転が正 |
| `pitch` | 視線の仰角 [rad]。水平が 0、真下が −π/2、真上が π/2 |

移動と回転の追従には、`camera` の次の任意項目を使います。各項目を省略すると対応する追従がオフになります。`name` は階層を含むパーツ名です。両方をオンにする場合は同じ名前を指定します。

- `"followPosition": {"name": "Arm.Body1", "offset": [1, -2, 0.5]}` の `offset` は、保存時のパーツの基準点からカメラまでのワールド座標系での変位 [m] です。
- `"followRotation": {"name": "Arm.Body1", "anchor": [1, 2, 0], "quaternion": [1, 0, 0, 0]}` の `quaternion` は保存時のパーツの姿勢 [W, X, Y, Z] です。`anchor` は視点を復元するためのワールド座標系の基準点 [m] です。移動にも追従するときはパーツの基準点、回転だけに追従するときは初期の基準点に対して各区間の回転だけを適用した点です。

座標と変位の成分は X、Y、Z の順です。手動操作後の視点も保存し、次回は保存時から時刻 0 までの動きを反映します。カメラの向きには `yaw` と `pitch` を使い、画面の上をワールド +Z に保ちます。対象が見つからない場合は必須の 4 項目で視点を復元し、追従を解除します。

任意項目 `camera.navball` は選択したパーツの姿勢と速度を示す計器の表示状態です。`true` で表示し、`false` または省略時は非表示にします。

## 波形の表示設定

[波形画面で選んだ変数と配置](../guides/viewer.md#波形の選択と配置を保存する) は、ルートの任意項目 `waveforms` に保存します。`camera` と `waveforms` はモデルの変更判定から除外します。

| 項目 | 意味 |
| --- | --- |
| `active` | 最後に開いたページの `index` |
| `phasors` | フェーザ表示を選んだときに `true` |
| `sheets` | ページを表示順に並べた配列。各ページに一意の正整数 `index` を設定 |
| `sheets[].name` | 変更したタブ名（任意）。空白だけの名前や改行は使えません。省略すると「グラフ 1」など、`index` に応じた既定の名前を表示します。 |
| `sheets[].layout` | `individual` は変数ごと、`stack` と `side` は物理量ごとの上下と左右、`overlay` はドメインごとの重ね合わせ |
| `sheets[].x` | 時間軸の `time` または横軸に使う結果の列名 |
| `sheets[].selected` | 選択順に並べた変数の配列。各要素に変数名 `key` と波形の配列 `traces` を記録 |
| `traces[]` | 列名 `key`、凡例 `label`、色 `color`（自動色の番号 0～7 または `#RRGGBB`）、線種 `dash`、マーカー `marker`。クオータニオンは成分ごとに記録 |

## 制御コード

ルートの任意項目 `controller_code` に、`Controller.step()` の制御処理を Python のコード文字列で記録できます。改行は JSON で `\n` と表します。生成時に各行共通のインデントを `step()` 内の深さに合わせ、`if` などの内側の字下げは維持します。引数と Write の戻り値は各ブロックの [Read・Write](#コントローラの信号) から生成されます。

`step()` は戻り値の先頭に辞書 `controller` を加えます。制御処理では [`controller["log"]`](../guides/controller.md#内部変数を波形に表示する) に記録する値を、[`controller["simulation"]["end_flag"]`](../guides/controller.md#条件を満たした時点で終了する) に終了条件を指定できます。辞書の初期化と `return` は自動生成されます。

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
| `name` | 所属する図の中での名前。半角英字または `_` で始まり、以降は半角英数字と `_` が使用可能。Modelica の予約語は使用不可 |
| `x`, `y` | 中心座標。右が X 軸の正方向、上が Y 軸の正方向 |
| `rotation` | 図記号の反時計回りの回転角度 [deg]。整数の 0、90、180、270 のいずれか |
| `flipped` | 省略可能な真偽値。既定値は `false`。`true` では回転後の図記号と端子をブロックの中心で左右反転 |
| `commented` | 省略可能な真偽値。既定値は `false`。`true` でブロックを[コメント化](../guides/editor.md#ブロックをコメント化する)し、接続する配線とともに計算対象から除外 |
| `parameters` | 部品ごとのパラメータ名と数値の組み合わせ。[電池セルの特性表](blocks/Electrical/Analog/Sources/BatteryCell.md#ルックアップテーブルの入力例)、非線形インダクタ・非線形変圧器の磁化特性表、[非線形バネとダンパー](../guides/mechanics.md#非線形バネとダンパー)の多項式係数と特性表、[トルクコンバーターの特性表](blocks/Mechanics/Rotational/Driveline/TorqueConverter.md#パラメータ)、[汎用エンジンの出力特性と燃料消費マップ](blocks/Mechanics/Rotational/Driveline/GenericEngine.md#パラメータ)には数値の配列を使用 |
| `initial` | 省略可能。部品ごとの[初期値](#初期値)を有限の数値で指定 |
| `controller` | 省略可能。コントローラが読み書きする信号名を `read` と `write` の配列で指定 |

コメント化したブロックも `blocks` と `connections` に情報を残し、名前・ID・パラメータ・配線を通常どおり検証します。`Subsystem` の `commented` が `true` の場合、子孫の状態を変更せずに内部全体を除外します。`Port` では内部端子と対応する上位端子への配線が両方とも計算から外れます。

[DCモータ、並進・回転運動インターフェース、プロペラ力](../guides/mechanics.md#ドメイン間の駆動に遅れを設定する)、[等温液体の機械端子付き部品](../guides/isothermal-liquid.md#機械端子との間の遅れ)、[熱液体の機械式絞り弁と液圧モーター](../guides/thermal-liquid.md#機械端子との間の遅れ)、[蒸気タービン](blocks/TwoPhaseFluid/Basic/TPTurbine.md)、[熱液体](../guides/thermal-liquid.md#熱端子からの伝達の遅れ)、[二相流体](../guides/two-phase-fluid.md#熱端子からの伝達の遅れ)、[気体](blocks/Gas/Volumes/GasChamber.md)の熱端子付き容器では、`parameters` に `delaySteps`（むだ時間、0 以上の整数）と `timeConstant`（1次遅れの時定数 [s]、0 以上）を指定します。それぞれ省略時は 0 です。回転側の `tau` はトルク [N·m] を表します。

`parameters` と `initial` では、角度・位相を rad（ラジアン）、角速度を rad/s で保存します。エディターはプロパティの入力・表示時にそれぞれ deg（度）、deg/s と相互変換します。例えば回転ジョイントの初期角度に 90 deg、初期角速度に 180 deg/s を入力すると、`initial.phi` は `1.5707963267948966`、`initial.w` は `3.141592653589793` です。

### 初期値

[時間シミュレーション](simulation.md) では、独立した状態変数に対応する初期値を使用します。省略時は各ブロックの既定値を使います。例えば熱質量の `T` は 293.15 K、開放容積と回路タンクの `volume` は 0.1 m³、ボディと球面ジョイントの `qw` は 1 です。[二相流体](#二相流体)の容器では作動流体によって既定値が変わります。

| 部品 | `initial` の項目 | 指定例 |
| --- | --- | --- |
| 電気端子のみの部品（変圧器、非線形磁気部品、JFET、PチャネルMOSFET、サイリスタ、送電路を除く） | 指定する場合は電圧 `v` [V] と電流 `i` [A] の両方が必要 | `{"v": 1.5, "i": 0}` |
| 非線形インダクタ、非線形変圧器 | 磁束 `flux` [Wb]。変圧器では一次電流 `i1` [A]、`L2 > 0` のとき二次電流 `i2` [A] も指定可能 | `{"flux": 0.00001}` |
| N・PチャネルJFET、PチャネルMOSFET | 電圧と電流は回路から計算。初期状態の指定は不要 | `{}` |
| Δ結線負荷、Y結線負荷、三相の RLC回路 | 過渡解析の初期枝電流 `iLa`、`iLb`、`iLc` [A]、初期コンデンサ電圧 `vCa`、`vCb`、`vCc` [V]。省略時は 0 | `{"iLa": 1, "iLb": -1}` |
| 三相交流電圧源、送電路 | 初期値なし | `{}` |
| 変圧器 | 電圧 `v1`、`v2` [V] と電流 `i1`、`i2`、`iCT` [A] の一部または全部。いずれも回路の方程式から決まる | `{"iCT": 0}` |
| DC-DCコンバータ | 入出力電圧 `v1`、`v2` [V]、電流 `i1`、`i2` [A]、熱端子温度 `T` [K]、放熱量 `Q_flow` [W]。いずれも回路の方程式から決まる | `{}` |
| サイリスタ | 電圧 `v`、`vGK`、`vControl` [V] と電流 `i`、`iGK` [A] の一部または全部。内部制御電圧 `vControl` が状態変数 | `{"vControl": 0}` |
| 熱部品 | 温度または温度差 `T` [K] と熱流量 `Q_flow` [W]。一部だけ指定可能。熱質量の初期温度は 0 K 以上 | `{"T": 298.15}` |
| 熱出力付きの抵抗と半導体 | 電気側の初期値に加え `T`、`Q_flow` を指定可能。各項目を個別に省略でき、`Q_flow` はフィルタ出力の初期値 | `{"Q_flow": 0.2}` |
| 誘導電動機 | `iAlpha`、`iBeta`、`i0` [A]、`psiAlpha`、`psiBeta` [Wb]、`phi` [rad]、`w` [rad/s]、`tau` [N·m] の一部または全部。省略時は 0 | `{"w": 52.36, "psiAlpha": 0.4}` |
| PMSM | `id`、`iq`、`i0` [A]、`phi` [rad]、`w` [rad/s]、`tau` [N·m] の一部または全部。中性点が浮いた Y 結線では `i0` は 0 | `{"w": 62.83185307179586}` |
| BLDC | `iAlpha`、`iBeta`、`i0` [A]、`phi` [rad]、`w` [rad/s]、`tau` [N·m] の一部または全部。中性点が浮いた Y 結線では `i0` は 0 | `{"phi": 0, "w": 100}` |
| DCモータ | `v`、`i`、`phi`、`w`、`tau` の一部または全部。[無負荷での起動例](../guides/editor.md#dcモータを回す)では電流 `i`、角度 `phi`、角速度 `w` が状態変数 | `{"i": 0, "phi": 0, "w": 0.5}` |
| ステッピング モーター | `ia`、`ib` [A]、`phi` [rad]、`w` [rad/s]、`tau` [N·m] の一部または全部。省略時は 0 | `{"ia": 1, "ib": 0, "phi": 0}` |
| 密閉容積、分岐・合流、油圧並進変換器、アキュムレータ | 初期ゲージ圧 `pA` [Pa] | `{"pA": 100000}` |
| 配管、開放容積、回路タンク | 配管は中央圧力 `pMid` [Pa]、開放容積と回路タンクは初期液量 `volume` [m³] | `{"volume": 0.05}` |
| 方向切換弁、カウンタバランス弁 | スプール位置 `spool`。方向切換弁は −1～1、カウンタバランス弁は 0～1 | `{"spool": 0.5}` |
| 複動シリンダ | 両室の圧力 `pA`、`pB` [Pa] と並進運動の初期値 | `{"pA": 100000, "pB": 0, "s": 0.02}` |
| 機械・並進運動 | 位置 `s` [m]、速度 `v` [m/s]、力 `f` [N] の一部または全部 | `{"s": 0.05, "v": -0.1}` |
| 機械・回転運動 | 角度 `phi` [rad]、角速度 `w` [rad/s]、トルク `tau` [N·m] の一部または全部 | `{"phi": 0.1, "w": 2}` |
| マルチボディ・ボディ | 原点 `x, y, z` [m]、姿勢 `qw, qx, qy, qz`、速度 `vx, vy, vz` [m/s]、角速度 `wx, wy, wz` [rad/s] の一部または全部 | `{"z": 2, "qw": 1, "qz": 1}` |
| 並進・回転・円筒ジョイント | 並進は `s` [m] と `v` [m/s]、回転は `phi` [rad] と `w` [rad/s]。円筒は両方 | 円筒の場合は `{"s": 0.1, "phi": 1.57}` |
| ユニバーサルジョイント | 角度 `phi1, phi2` と角速度 `w1, w2` | `{"phi1": 0.1, "w2": 0.3}` |
| 平面ジョイント | 変位 `s1, s2`、速度 `v1, v2`、角度 `phi` と角速度 `w` | `{"s2": 0.1, "w": 1}` |
| 球面ジョイント | 相対姿勢 `qw, qx, qy, qz` と `frame_a` で表した相対角速度 `wx, wy, wz` | `{"qw": 1, "qz": 1, "wx": 0.3}` |

熱端子が2つなら `T` は温度差 `p.T - n.T`、1つならその端子の絶対温度です。熱出力付きの抵抗と半導体の `T` は `heatPort` の絶対温度です。

[機械部品](../guides/mechanics.md)の位置・速度・角度・角速度は、並進質量（`Mass`）、回転慣性（`Inertia`）、1端子の部品では基準から見た値です。その他の2端子部品では `p` の値から `n` の値を引いた相対値です。例えば並進バネの `s` は `p.s - n.s` です。並進質量と回転慣性（`Inertia`）の `p` と `n` は一緒に動き、部品に加わる力またはトルクは両端子からの合計です。その他の機械部品では `p` から部品に加わる力またはトルクを正とします。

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

- 三相接地、相順変換、相分離は配線の接続関係を定めます。コントローラの信号はありません。
- [三相交流の電源](#電源)でフェーザ解析を選ぶと、各ブロックの電圧・電流は [Read で複素数として取得](../guides/controller.md#フェーザ解析の電圧と電流を読む)できます。フェーザ解析では `write` を設定できません。
- 部品の `read` には配列を除くパラメータと、上表でその部品に指定できる変数を使えます。接触力ブロックの `gap, fn, ft, fx, fy, fz` も読み取れます。`initial` を省略した場合も、各変数の現在値を取得できます。
- [動力伝達](../guides/mechanics.md#動力伝達)では、摩擦クラッチの `S, M`、トルクコンバーターの `wI, wT, tauT, speedRatio, torqueRatio`、可変速比変速機の `wB, wF, tauF, twist`、これらの部品の `lossPower` を読み取れます。摩擦クラッチの `unidirectional` と `initialLocked`、変速機の `reverse` と `losses` は読み取り専用です。
- 汎用エンジンでは `w, trq, availableTorque, actualThrottle, P, FC` と端子ごとの回転角・角速度・トルクを読み取れます。入力方式に応じた `throttle` または `torqueCommand`、トルク損失率 `torqueLoss`、回転速度制御の設定値 `idleSpeed, redlineSpeed` は運転中に書き換えられます。
- 非線形バネとダンパーのうち、コントローラで読み書きできるパラメータはバネの `preload` だけです。
- ボディと球面ジョイントの姿勢は `"controller": {"read": ["q"]}` で4成分をまとめて指定します。`qw`、`qx`、`qy`、`qz` は `initial` で使うキーです。`read` では個別に指定できません。
- マルチボディの `write` は `WorldForce` と `WorldTorque` の各成分、`FixedWingForce` の `incidence`、`JetForce` の `area` と `intakeDrag` に対応します。機械のインターフェースの軸方向と、ドメイン間の伝達用の `delaySteps` と `timeConstant` は読み取り専用です。等温液体の弁ではスプールの時定数 `timeConstant` を `write` に指定できます。直流電圧源では `V` の代わりに `v`、直流電流源では `I` の代わりに `i` も使えます。同じ `write` 配列に `V` と `v`、または `I` と `i` を同時に指定することはできません。

次の交流電流源は振幅、周波数、位相をそれぞれ読み書きします。位相 `phase` はエディターで deg、JSON と制御コードで rad を使います。エディターが入出力時に単位を変換します。

```json
{
  "id": "iac", "name": "Iac1", "type": "SineCurrent",
  "x": 0, "y": 0, "rotation": 0, "parameters": {"I": 0.25, "f": 50, "phase": 0},
  "controller": {"read": ["I", "f", "phase"], "write": ["I", "f", "phase"]}
}
```

パルス生成器の `V`、`f`、`duty`、三角波生成器の `Vmax`、`Vmin`、`f`、MOSFET の `Vth`、`Ron`、`Goff` はいずれも読み書きできます。各部品の電圧 `v` と電流 `i` は読み取り専用です。昇圧コンバータではパルス生成器 `Pulse1` に `"controller": {"write": ["duty"]}` を設定し、制御コードから `Pulse1_duty` を指定します。これにより、指定値 `Pulse1.duty` と実際の出力電圧 `Pulse1.v` の両方を[可視化](../guides/viewer.md)できます。

機械の駆動源では、並進力源の `F`、並進速度源の `v0`、回転トルク源の `tau0`、回転角速度源の `w0` が指令値です。例えば次の並進力源では、端子間の相対速度 `F1_v` を読み、力の指令値 `F1_F` を書き込みます。並進力源が端子 `p` につながる相手に力 `F` を加えると、力源が受ける反作用は `f = -F` です。回転トルク源も同様に `tau = -tau0` です。

```json
{
  "id": "force", "name": "F1", "type": "ForceSource",
  "x": 0, "y": 0, "rotation": 0, "parameters": {"F": 2},
  "controller": {"read": ["v"], "write": ["F"]}
}
```

### 部品とパラメータ

[ライブラリ](../guides/editor.md#ライブラリから部品を探す)と同じ順に示します。各部品のパラメータはすべて指定します。数値は有限の値を使用し、単位は含めません。例えば 100 Ω の抵抗は `"parameters": {"R": 100}` と表します。

#### 電気 → アナログ

`p` と `n` の2端子を持つ部品では回転前の左側が正端子 `p`、右側が負端子 `n` です。グラウンドは上側の端子 `p` のみです。熱出力抵抗は上側の `p` と下側の `n` が電気端子、右側の `heatPort` が熱端子です。

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| グラウンド | `Ground` | `parameters` は `{}` | 端子 `p` の電位を 0 V に固定 |
| 抵抗 | `Resistor` | R = 1 Ω | 正負ともに可 |
| キャパシタ | `Capacitor` | C = 1 F | C ≥ 0 |
| インダクタ | `Inductor` | L = 1 H | L ≥ 0 |
| [非線形インダクタ](blocks/Electrical/Analog/Basic/NonlinearInductor.md) | `NonlinearInductor` | N = 10、Gp = 1e-9 S、L = 200 µH、Lsat = 100 µH、fluxSat = 13 µWb | `coreMode` で単一飽和点 (0)、磁束と電流の表 (1)、磁束密度と磁界の表 (2) を選択 |
| [送電路](../guides/editor.md#送電路) | `TransmissionLine` | 電気端子 `p1`、`n1`、`p2`、`n2` | [三相の送電路](#三相交流)と共通の設定から `tap` を除いたもの |
| [変圧器](physical-equations.md#変圧器) | `Transformer` | n = 1 | 巻数比 n > 0（一次巻数 / 二次巻線全体の巻数） |
| [非線形変圧器](blocks/Electrical/Analog/Basic/NonlinearTransformer.md) | `NonlinearTransformer` | N1 = 100、N2 = 200、Rm = 100 Ω、L1 = 100 µH、L2 = 0 H | 各巻線に `p1`、`n1` と `p2`、`n2` を使用。`coreMode` は非線形インダクタと共通 |
| 熱出力抵抗 | `ResistorWithHeatTransfer` | R = 1 Ω、tau = 0 s、delaySteps = 0 | R・tau は 0 以上、delaySteps は 0 以上の整数 |
| 理想ダイオード | `IdealDiode` | `parameters` は `{}` | 導通時の電圧と遮断時の電流は 0 |
| 理想スイッチ | `IdealClosingSwitch` | control = 0、Ron = 1e-5 Ω、Goff = 1e-5 S | control は 0（開）か 1（閉）、Ron・Goff は 0 以上 |
| [理想オペアンプ](physical-equations.md#理想オペアンプ) | `IdealOpAmp` | `parameters` は `{}` | 両入力の電位が等しく、入力電流はどちらも 0 |
| 直流電圧源 | `ConstantVoltage` | V = 1 V | 正負ともに可 |
| 交流電圧源 | `SineVoltage` | V = 1 V、f = 1 Hz、phase = 0 rad | いずれも有限値 |
| パルス生成器 | `PulseGenerator` | V = 5 V、f = 100 Hz、duty = 0.5 | V ≥ 0、f > 0、0 ≤ duty ≤ 1 |
| [三角波生成器](physical-equations.md#三角波生成器) | `TriangleGenerator` | Vmax = 5 V、Vmin = 0 V、f = 100 Hz | Vmin < Vmax（どちらも負の値を指定可）、f > 0 |
| 直流電流源 | `ConstantCurrent` | I = 1 A | 正負ともに可 |
| 交流電流源 | `SineCurrent` | I = 1 A、f = 1 Hz、phase = 0 rad | いずれも有限値 |
| [電池セル](blocks/Electrical/Analog/Sources/BatteryCell.md) | `BatteryCell` | capacity = 31 A·h、mass = 0.84 kg、cp = 964.92 J/(kg·K)、socMin = 0.001、socTable、temperatureTable、EmTable、R0Table、R1Table、tauTable | capacity、mass、cp は正、socMin は 0～1。特性表は温度ごとに 1 行、SOC ごとに 1 列。初期値は soc = 0.78、vRC = 0 V、T = 288.15 K |
| [コンパレータ](physical-equations.md#コンパレータ) | `Comparator` | Vref = 0 V、Vps = 15 V、Vns = −15 V、R = 1000 Ω、Vin = 5 V、f = 10 Hz | Vns < Vps、Vns ≤ Vref ≤ Vps、R > 0、Vin ≥ 0、f > 0 |

配置直後の[変圧器](../guides/editor.md#変圧器で交流電圧を下げる)は左側が一次巻線（上から `p1`、`n1`）、右側が二次巻線（上から `p2`、`ct`、`n2`）です。センタータップ `ct` を使わないときは `connections` にその端子を含めません。`controller` では巻数比 `n` を読み書きできます。`v1`、`i1`、`v2`、`i2`、`iCT` は読み取り専用です。

パルス生成器は、周期 `1 / f` 秒のうち最初の `duty / f` 秒間だけ設定電圧 `V` を出力します。デューティー比 `duty` は 40% なら `0.4` と記録します。`0` で常に 0 V、`1` で常に設定電圧になります。

[理想オペアンプとコンパレータ](../guides/editor.md#理想オペアンプとコンパレータを使う)は右側が出力 `out` です。配置直後の理想オペアンプは左上が非反転入力 `p`、左下が反転入力 `n` です。コンパレータは左側が入力 `p`、下側が入出力共通の基準端子 `ref` です。`ref` が未接続のときの基準電位は 0 V です。両部品の `v` は出力電圧、`i` は `out` に流れ込む電流で、コントローラでは読み取り専用です。

コンパレータの `Vin` と `f` は入力が未接続のときに使う台形波の振幅と周波数です。外部入力を使う場合も両値を保存します。分圧比 `k` は電源電圧 `Vps`、`Vns` と基準電圧 `Vref` から計算するため、`parameters` には含めません。入力電圧 `vIn` と分圧電流 `iDivider` は波形表示で確認できます。`initial` や `controller` の信号には指定できません。

グラウンドには初期値を指定する必要がありません。次の例では配線の端点を `{"block": "g", "pin": "p"}` と表します。

```json
{"id": "g", "type": "Ground", "name": "GND1", "x": 0, "y": -120, "rotation": 0, "parameters": {}}
```

#### 電気 → 半導体とコンバータ

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| [DC-DCコンバータ](blocks/Electrical/SemiconductorsAndConverters/DCDCConverter.md) | `DCDCConverter` | Vout = 12 V、ratedPower = 3000 W、efficiency = 0.8、fixedLoss = 1 W | Vout ≥ 0、ratedPower > 0、0 < efficiency ≤ 1、0 ≤ fixedLoss ≤ ratedPower × (1 / efficiency − 1) |
| ダイオード | `Diode` | Ids = 1e-6 A、Vt = 0.04 V、Maxexp = 15、R = 1e8 Ω | Ids ≥ 0、Vt・Maxexp・R は正 |
| [ツェナーダイオード](physical-equations.md#ツェナーダイオード) | `ZenerDiode` | VZ = 15 V、IZ = 0.005 A、ZZ = 10 Ω、SZ = 0.013 V/K、Tj = 298.15 K、Goff = 3e-9 S、Vf = 0.7 V、Ron = 1 Ω | VZ・IZ・ZZ・Ron は正、Tj・Goff・Vf は 0 以上、SZ は正負とも指定可 |
| MOSFET | `MOSFET` | Vth = 2.5 V、Ron = 0.01 Ω、Goff = 1e-8 S | Vth ≥ 0、Ron > 0、Goff ≥ 0 |
| [PチャネルMOSFET](blocks/Electrical/SemiconductorsAndConverters/PChannelMOSFET.md) | `PChannelMOSFET` | Vth = −1.4 V、K = 2 A/V²、lambdaCh = 0、Goff = 1e-10 S | K > 0、lambdaCh、Goff ≥ 0 |
| [NチャネルJFET](blocks/Electrical/SemiconductorsAndConverters/NChannelJFET.md) | `NChannelJFET` | Vth = −2.3 V、beta = 6.2e-4 A/V²、lambdaCh = 0.003 1/V、Is = 5e-10 A、Tj = 298.15 K | beta、Tj > 0、lambdaCh、Is ≥ 0 |
| [PチャネルJFET](blocks/Electrical/SemiconductorsAndConverters/PChannelJFET.md) | `PChannelJFET` | Vth = 2 V、beta = 1e-4 A/V²、lambdaCh = 0、Is = 1e-14 A、Tj = 298.15 K | beta、Tj > 0、lambdaCh、Is ≥ 0 |
| [IGBT](physical-equations.md#igbt) | `IGBT` | Vth = 6 V、Goff = 1e-5 S | Vth ≥ 0、Goff ≥ 0 |
| [サイリスタ](physical-equations.md#サイリスタ) | `Thyristor` | VDRM = 100 V、VRRM = 100 V、VTM = 1.7 V、IH = 0.006 A、ITM = 25 A、VGT = 0.7 V、IGT = 0.005 A、TON = 1e-6 s、TOFF = 15e-6 s、Vt = 0.04 V、Nbv = 0.74、vRef = 0.65 V | すべて正、VTM > 0.7 V、vRef < VGT |

熱出力ダイオードは `DiodeWithHeat`、熱出力ツェナーダイオードは `ZenerDiodeWithHeat`、熱出力MOSFET は `MOSFETWithHeat`、熱出力IGBT は `IGBTWithHeat`、熱出力サイリスタは `ThyristorWithHeat` です。各部品は元の部品の電気端子とパラメータに加え、熱端子 `heatPort` と[一次遅れ・むだ時間](../guides/thermal.md#フィルタとむだ時間)のパラメータを持ちます。`tau`（0 以上、秒）と `delaySteps`（0 以上の整数）はどちらも初期値が 0 です。`controller` では `T`、`Q_flow`、`delaySteps` を読み取り、`tau` を読み書きできます。

ツェナーダイオードの電気端子はアノード `p` とカソード `n` です。温度補正後のツェナー電圧 `B = VZ + SZ * (Tj - 298.15)` に対して `B > IZ * ZZ`、`IZ > Goff * B` を満たす値を指定します。`controller` では上表の 8 パラメータを読み書きでき、`v` と `i` は読み取り専用です。

MOSFET と JFET の回転前の端子は、上がドレイン `D`、左がゲート `G`、下がソース `S` です。配線には大文字の端子名を使います。昇圧コンバータではパルス生成器の正端子 `{"block": "pulse", "pin": "p"}` をゲート `{"block": "q", "pin": "G"}` に接続し、負端子 `n` をソース `S` に接続します。

`v` はドレインとソースの電位差、`i` はドレインから流れ込む電流です。ゲートとソースの電位差がしきい値電圧 `Vth` を超えるとオン抵抗 `Ron`、しきい値以下ではオフコンダクタンス `Goff` が[ドレイン電流を決めます](physical-equations.md#mosfet)。

IGBT の回転前の端子は、上がコレクタ `C`、左がゲート `G`、下がエミッタ `E` です。`controller` ではしきい値電圧 `Vth` とオフコンダクタンス `Goff` を読み書きできます。コレクタ・エミッタ間電圧 `v` とコレクタ電流 `i` は読み取り専用です。

サイリスタの回転前の端子は、左がアノード `A`、上がゲート `G`、右がカソード `K` です。`controller` では全パラメータを読み書きできます。`v`、`i`、`vGK`、`iGK`、`vControl` は読み取り専用です。[AC-DC変換の例](../guides/editor.md#サイリスタによるac-dc変換)では、ゲートとカソードの間に接続した直流電流源の `I` を書き換えて点弧します。

#### 電気 → サーボ機構

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| DCモータ | `DCMotor` | R = 10 Ω、L = 0.2 H、k = 1 N·m/A、J = 1 kg·m²、timeConstant = 0 s、delaySteps = 0 | R ≥ 0、L > 0、k は有限の実数、J > 0、timeConstant ≥ 0、delaySteps は非負整数 |
| [ステッピング モーター](physical-equations.md#ステッピング-モーター) | `StepperMotor` | Rs = 5 Ω、L = 0.005 H、k = 0.05 N·m/A、J = 1e-5 kg·m²、B = 0.001 N·m·s/rad、stepAngle = π/100 rad | Rs・k・B は 0 以上、L・J・stepAngle は正 |

DCモータの回転・左右反転前の上辺には左から電気端子 `p` と回転軸 F（`flange`）、下辺には左から電気端子 `n` と筐体 S（`support`）があります。`phi` と `w` は軸から筐体の値を引いた相対角度と相対角速度です。`support` が未接続の場合、筐体は固定されます。電機子抵抗 `R`、電機子インダクタンス `L`、トルク定数 `k`、ローターの慣性モーメント `J` を指定します。[逆起電力の計算](physical-equations.md#dcモータ)にも同じ `k` を使います。

ステッピング モーターの電気端子は A 相の `ap`（A+）と `an`（A−）、B 相の `bp`（B+）と `bn`（B−）です。回転端子は軸 `R` とケース `C` です。`Rs` と `L` は各巻線の値です。基本ステップ角 `stepAngle` はエディターで度、JSON で rad を使います。例えば 1.8° は `0.031415926535897934` です。巻線電圧 `va`、`vb` [V] と電磁トルク `Te` [N·m] は波形表示と Controller の Read で参照できます。

#### 三相交流

##### 基本素子

| 部品 | `type` | 三相交流端子 | 電気端子 | `parameters` |
| --- | --- | --- | --- | --- |
| 三相接地 | `GroundedNeutral` | `abc` | なし | `{}` |
| 相順変換 | `PhasePermute` | `abc`、`out` | なし | `{"order": 231}`。123、132、213、231、312、321 から選択 |
| 相分離 | `PhaseSplitter` | `abc` | `a`、`b`、`c` | `{}` |
| Δ結線負荷 | `DeltaConnectedLoad` | `abc` | なし | `mode,R,L,C,V,f,P,Q` |
| Y結線負荷 | `WyeConnectedLoad` | `abc` | `n` | `mode,R,L,C,V,f,P,Q` |
| RLC回路 | `ThreePhaseRLC` | `abc`、`out` | なし | `mode,R,L,C` |
| 送電路 | `ThreePhaseTransmissionLine` | `abc`、`out` | なし | `model,length,sections,R,L,C,G,tap` |

`mode` は 0 が直列、1 が並列、2 が定格電力指定（Δ・Y 負荷のみ）です。既定値は `mode=0`、1 枝あたり `R=10` Ω、`L=0` H、`C=0` F です。0 の素子は省略し、少なくとも 1 個は正の値にします。定格指定の既定値は `V=400` V（線間実効値）、`f=60` Hz、`P=1000` W、`Q=0` var です。V と f は正、P は非負、Q は符号付きで、P と Q を同時に 0 にはできません。選択中のモードで使わない項目も保存します。

送電路の既定値は `{"model":0,"length":50000,"sections":1,"R":0.0001,"L":0.000001,"C":0,"G":0,"tap":1}` です。`model` は 0 が π 形、1 が L 形です。長さ [m] と巻数比は正、分割数は 1 ～ 32 の整数です。単位長さあたりの R [Ω/m]、L [H/m]、C [F/m]、G [S/m] は非負で、R と L の少なくとも一方を正にします。

##### 電源

[三相交流電圧源](../guides/editor.md#三相交流の電源と負荷) の `type` は `ThreePhaseVoltageSource`、端子は三相の `abc` と電気の `n`、既定値は `{"V":400,"f":60,"phase":0,"steadyState":0}` です。`V` は線間実効値 [V]、`f` は周波数 [Hz]、`phase` は A 相の位相 [rad] です。プロパティでの位相入力は [deg] です。

`steadyState` は 0 が **通常（過渡解析）**、1 が **[フェーザ解析](../guides/editor.md#フェーザ解析)** です。フェーザ解析では、すべての電源で `steadyState` を 1 にし、`f` をそろえます。各ブロックの電圧・電流は[複素数のフェーザ](simulation.md#フェーザ解析の結果)で出力します。送電路、負荷、三相 RLC 回路とフェーザ解析の電源は Read 専用です。過渡解析の電源では `V`、`f`、`phase` を Controller から変更できます。

##### センサ

[三相交流センサ](blocks/ThreePhase/Sensors/ThreePhaseSensor.md) の `type` は `ThreePhaseSensor` です。`parameters.movingAverageTime` に有効電力・無効電力・皮相電力の移動平均時間を秒単位で指定します。0 または省略時は移動平均を無効にします。負の値は指定できません。Controller では Read のみ可能です。

##### 電気機械

[`PMSM`](physical-equations.md#pmsm)、[`BLDC`](physical-equations.md#bldc)、[`InductionMotor`](physical-equations.md#誘導電動機) の三相端子は巻線の始端 `abc` と終端 `abc2`、単相の電気端子は中性点 `n`、回転端子は回転軸 `R` とケース `C` です。`abc2` が未接続なら巻線終端は内部で中性点 `n` にまとまり、Y 結線になります。`abc2` と `n` は同時に接続できません。

**永久磁石同期モータ（`PMSM`）**

| パラメータ | 既定値 | 制約 |
| --- | --- | --- |
| 極対数 `N` | 6 | 正の整数 |
| 永久磁石の鎖交磁束 `psiM` | 0.03 Wb | 0 以上 |
| d 軸、q 軸、零相インダクタンス `Ld`、`Lq`、`L0` | 0.00022 H、0.00022 H、0.00016 H | 正 |
| 巻線の相抵抗 `Rs` | 0.013 Ω | 0 以上 |
| 回転子の慣性モーメント `J` | 0.01 kg·m² | 0 以上 |
| 粘性減衰係数 `B` | 0 N·m·s/rad | 0 以上 |
| 電気角のオフセット `theta0` | 0 rad | 有限の実数 |

初期値の変数に加え、各巻線の電流 `ia`、`ib`、`ic`、電圧 `va`、`vb`、`vc`、変換後の電圧 `vd`、`vq`、`v0`、電磁トルク `Te` を読み取れます。

**ブラシレス DC モーター（`BLDC`）**

| パラメータ | 既定値 | 制約 |
| --- | --- | --- |
| 極対数 `N` | 2 | 正の整数 |
| 固定子の相抵抗 `Rs` | 0.5 Ω | 0 以上 |
| 各相の巻線インダクタンス `L` | 0.001 H | 正 |
| 各相のトルク定数 `k` | 0.05 N·m/A | 0 以上 |
| 回転子の慣性モーメント `J` | 0.0002 kg·m² | 正 |
| 粘性減衰係数 `B` | 0.0002 N·m·s/rad | 0 以上 |
| 電気角のオフセット `theta0` | 0 rad | 有限の実数。エディターでは deg で入力 |

初期値の変数に加え、各巻線の電流 `ia`、`ib`、`ic`、電圧 `va`、`vb`、`vc`、変換後の電圧 `vAlpha`、`vBeta`、`v0`、逆起電力 `ea`、`eb`、`ec`、電磁トルク `Te` を読み取れます。定数 `k` は機械角速度 1 rad/s 当たりの各相の逆起電力のピーク値 [V] にも対応します。

**誘導電動機（`InductionMotor`）**

回転子定数は固定子側に換算した値を使います。

| パラメータ | 既定値 | 制約 |
| --- | --- | --- |
| 極対数 `N` | 2 | 正の整数 |
| 固定子相抵抗 `Rs` | 1.2 Ω | 0 以上 |
| 回転子相抵抗 `Rr` | 1 Ω | 正 |
| 固定子、回転子漏れインダクタンス `Lls`、`Llr` | 各 0.005 H | 正 |
| 励磁インダクタンス `Lm` | 0.12 H | 正 |
| 回転子の慣性モーメント `J` | 0.01 kg·m² | 0 以上 |
| 粘性減衰係数 `B` | 0.001 N·m·s/rad | 0 以上 |

初期値の変数に加え、巻線電流 `ia`、`ib`、`ic`、巻線電圧 `va`、`vb`、`vc`、静止座標系の電圧 `vAlpha`、`vBeta`、`v0` と電磁トルク `Te` を読み取れます。

[三相交流の配線例](../guides/pmsm.json)のように、`connections` の端点で三相端子を指定します。各相には電気端子と同じ電位の共有と電流保存の条件を適用します。

#### 熱 → 熱伝達

熱絶縁・熱質量・熱基準点は熱端子 `p` が1つです。ほかの熱部品には熱端子 `p` と `n` があります。熱流量 `Q_flow` の正方向は `p` から `n` です。熱出力付きの抵抗と半導体では `heatPort` から熱回路に出る向きを正とします。各部品の式と `tau`、`delaySteps` の使い方は[熱回路のガイド](../guides/thermal.md)を参照してください。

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

#### 等温液体

[等温液体と油圧機器](../guides/isothermal-liquid.md)に各部品の型名、端子、パラメータの意味をまとめています。型名は `ConstPressureSource` や `DoubleActingCylinder` のように指定します。分類ごとのパラメータ名、単位、既定値は[部品定義](../../src/python_modelica/blocks/liquid.py)にあります。

`settings.isothermal_liquid` はサブシステムを含むすべての等温液体回路に適用します。省略すると水（20 ℃）を使い、混入空気の体積分率は 0.005 です。次の例では空気を含まない 20 ℃ の水を使い、圧力とともに体積弾性率が増加します。

```json
{
  "isothermal_liquid": {
    "fluid": "Water",
    "bulk_model": "linear",
    "bulk_gain": 6,
    "air_fraction": 0
  }
}
```

| `isothermal_liquid` の項目 | 意味と範囲 | 既定値 |
| --- | --- | --- |
| `fluid` | [液体の識別子](../guides/isothermal-liquid.md#液体の選択) | 必須 |
| `temperature` | 計算中の液温 [K]。一定値を指定。`Water`、`Custom` では省略 | 293.15 |
| `concentration`、`basis` | 質量分率 `"mass"` は海水で 0～0.12、ほかの水溶液で 0～0.6。グリコール水溶液では体積分率 `"volume"` も選択でき、範囲は 0.1～0.6 | 海水 0.035、ほか 0.1、`"mass"` |
| `density`、`bulk_modulus`、`kinematic_viscosity` | `Custom` の液体の大気圧での密度 [kg/m³]、等温体積弾性率 [Pa]、動粘度 [m²/s]。すべて正 | 998.21、2.1791e9、1.0034e-6 |
| `bulk_model`、`bulk_gain` | 液体の体積弾性率が一定なら `"constant"`、圧力に対して線形なら `"linear"` と正の増加率を指定 | `"constant"`、6 |
| `atmospheric_pressure`、`minimum_pressure` | 大気圧と最低有効圧力。どちらも正の絶対圧 [Pa]。最低有効圧力は大気圧以下で、液体の体積弾性率が正になる値 | 101325、1 |
| `pressure_check` | 下限を割ったときの動作。停止 `"error"`、警告 `"warning"`、通知なし `"none"` | `"error"` |
| `air_fraction` | 大気圧での混合物中の空気の体積分率。0～1。溶解を考慮する場合は 1 未満 | 0.005 |
| `polytropic_index`、`air_density` | 空気のポリトロープ指数と大気圧での空気密度 [kg/m³]。どちらも正 | 1、1.225 |
| `dissolution`、`critical_pressure` | 空気の溶解を考慮する場合は `true`。完全に溶解する絶対圧 [Pa] は大気圧より高く設定 | `false`、3e6 |

`Line`、`NJunction`、`VolumeClosed`、`Accumulator`、`HydraulicDiscBrake`、`FluidPower2MechTrans`、`DoubleActingCylinder` では、`parameters` に[壁の体積変化率](../guides/isothermal-liquid.md#部品の弾性) `wallCompliance` [1/Pa] を指定します。値は 0 以上で、0 は剛体壁です。液体の密度、粘度、体積弾性率はプロジェクト共通の設定と圧力から計算します。

各液体端子の Read 信号名は `p` または `q` の後ろに端子名を付けます。例えば供給端子 `P` なら圧力 `pP` と流量 `qP` です。回転・並進端子を持つ部品には、対応する機械端子の初期値と Read 信号もあります。方向切換弁でスプール位置を測りながら指令を更新する例です。

```json
{
  "id": "valve", "type": "V4_3CC", "name": "Valve1", "x": 0, "y": 0, "rotation": 0,
  "parameters": {"q_nom": 0.001, "dp_nom": 1000000, "control": 0, "timeConstant": 0.01},
  "initial": {"spool": 0},
  "controller": {"read": ["spool", "pP", "qP"], "write": ["control"]}
}
```

#### 熱液体

例えば、エチレングリコールを質量分率 30 % で含む水溶液を使う場合、`settings` に次の 3 項目を含めます。

```json
{
  "thermal_liquid_fluid": "EthyleneGlycol",
  "thermal_liquid_concentration": 0.3,
  "thermal_liquid_basis": "mass"
}
```

水、軽油、Jet-A、エンジン油には濃度を指定しません。`TLPipe` の `parameters.viscosity` はどの液体でも JSON に残ります。`ConstantWater` のときだけこの値を計算に使い、Read と Write を許可します。それ以外では管内温度から粘度を求めます。

[熱液体の一覧](../guides/thermal-liquid.md#ブロックと端子)に各ブロックの型名とパラメータをまとめています。`TLReservoir` は `A`、ほかの部品は `A` と `B` が熱液体端子です。`TLChamber` の `heatPort` は熱端子です。`TLPipe` と `TLChamber` には `"initial": {"T": 293.15}` のように絶対温度 [K] を指定できます。省略時は 293.15 K です。

圧力 `pA` [Pa]、体積流量 `qA` [m³/s]、エンタルピー流量 `HA` [W] のように、末尾に端子名を付けます。混合タンクの熱端子では温度 `T` [K] と熱流量 `Q_flow` [W] も記録します。中間物理量として配管の内部温度 `T` と機械式絞り弁の開度 `liftFraction` を記録します。端子の液温 `TA`、`TB` は Controller の Read で参照できます。[温水によるタンクの加熱の JSON](../../src/python_modelica/examples/liquid_warming.json)を参照してください。

`TLMechanicalValve` の `p` と `n` は並進端子、`TLHydraulicMotor` の `p` と `n` は回転端子です。機械式絞り弁の開度 `liftFraction` は相対変位 `s` から計算します。[遠心力ガバナーの JSON](../../src/python_modelica/examples/centrifugal_governor.json)では、両部品を機械のインターフェースを介してマルチボディ機構に接続しています。

#### 二相流体

[二相流体の各ブロック](blocks.md#二相流体)のパラメータは SI 単位です。`TPReservoir` は `A`、`TPReceiverAccumulator` は液体側の `AL`・`BL` と蒸気側の `AV`・`BV`、ほかの部品は `A`・`B` を持ちます。容器には熱端子 `heatPort`、蒸気タービンには軸 `p` とケース `n` の回転端子があります。

`settings.two_phase_fluid` で物性表を選びます。JSON を直接編集するときは、リザーバーの `pressure` [Pa] と `specificEnthalpy` [J/kg]、容器の `initial` も[指定した流体の圧力範囲と初期状態](../guides/two-phase-fluid.md#作動流体の選択)に合わせてください。明示した数値はそのまま使われます。

| `type` | `parameters` | `initial` の既定値（水） |
| --- | --- | --- |
| `TPReservoir` | `pressure`、`specificEnthalpy` | — |
| `TPMassFlowSource` | `massFlowRate` | — |
| `TPResistance` | `R` | — |
| `TPValve` | `R`、`opening` | — |
| `TPTurbine` | `R`、`efficiency`、`nominalSpeed`、`timeConstant`、`delaySteps` | `{"phi": 0, "w": 0, "tau": 0}` |
| `TPChamber` | `mass`、`timeConstant`、`delaySteps` | `{"h": 83600}` |
| `TPReceiverAccumulator` | `V`、`timeConstant`、`delaySteps` | `{"M": 1, "U": 430000}` |

絶対圧力 `pA` [Pa]、比内部エネルギー `uA` [J/kg]、質量流量 `mA` [kg/s]、エンタルピー流量 `HA` [W] のように、末尾に端子名を付けます。容器の熱端子では温度 `T` [K] と熱流量 `Q_flow` [W] も記録します。中間物理量として端子の温度 `TA` と乾き度 `xA`、容器内の乾き度 `x` と比エンタルピー `h` [J/kg]、気液分離タンクの質量 `M` [kg] と内部エネルギー `U` [J] を記録します。液体の体積割合 `level` は Controller の Read で参照できます。[水の加熱と蒸発の JSON](../../src/python_modelica/examples/water_boiling.json)を参照してください。

`TPTurbine` の定格角速度 `nominalSpeed` は rad/s で保存し、プロパティ欄では deg/s で指定します。[火力発電](../guides/two-phase-fluid.md#火力発電)ではこの軸に PMSM を接続しています。

#### 気体

[排気ノズル](blocks/Gas/Nozzles/GasNozzle.md) `GasNozzle` は気体端子 `A, B` と機械並進端子 `p, n` を持ちます。マルチボディに直接力を加える場合は[ジェット推力](#マルチボディ) `JetForce` と[吸気抵抗](#マルチボディ) `IntakeDrag` が使えます。気体端子には共通の[混合気体の物性](../guides/gas.md#混合気体の物性設定)を適用します。部品ごとの端子とパラメータは[気体のブロック一覧](blocks.md#気体)から確認できます。

#### 機械 → 並進運動

並進の基準と並進端子終端の機械端子は `p` のみ、ほかの部品の機械端子は `p` と `n` です。並進質量の `type` は `Mass`、熱質量は `ThermalMass` です。

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| 並進質量 | `Mass` | m = 1 kg | m > 0 |
| 並進バネ | `TranslationalSpring` | k = 10 N/m、s0 = 0 m | k > 0 |
| 並進ダンパー | `TranslationalDamper` | d = 1 N·s/m | d ≥ 0 |
| [非線形並進バネ](blocks/Mechanics/Translational/Components/NonlinearTranslationalSpring.md) | `NonlinearTranslationalSpring` | 正負対称の多項式、preload = 0 m | 最高次の非ゼロ係数は正 |
| [非線形並進ダンパー](blocks/Mechanics/Translational/Components/NonlinearTranslationalDamper.md) | `NonlinearTranslationalDamper` | 正負対称の多項式 | 係数は 1～5 次の 5 個 |
| 並進慣性 | `TranslationalInerter` | b = 1 kg | b > 0 |
| 並進の基準 | `TranslationalReference` | `parameters` は `{}` | 位置と速度を 0 に固定 |
| 並進端子終端 | `TranslationalFreeEnd` | `parameters` は `{}` | 力を 0 N に固定 |
| 並進ハードストップ | `TranslationalHardStop` | lower = −1 m、upper = 1 m、k = 1000 N/m、d = 10 N·s/m | lower < upper、k > 0、d ≥ 0 |
| 並進接触摩擦 | `TranslationalFriction` | Fc = 1 N、vSmall = 0.01 m/s | Fc ≥ 0、vSmall > 0 |
| 並進力源 | `ForceSource` | F = 1 N | 正負ともに可 |
| 並進速度源 | `TranslationalVelocitySource` | v0 = 1 m/s | 正負ともに可 |
| 並進運動インターフェース | `TranslationalMultibodyInterface` | nx = 1、ny = 0、nz = 0、timeConstant = 0 s、delaySteps = 0 | 軸方向は非ゼロベクトル、timeConstant ≥ 0、delaySteps は非負整数 |

#### 機械 → 回転運動

回転の基準と回転端子終端の機械端子は `p` のみです。汎用エンジン、歯車・減速機・差動装置と、回転と並進をつなぐ部品では軸名を端子名に使います。ほかの部品の機械端子は `p` と `n` です。例えば回転ハードストップの既定の角度範囲は、JSON では −1～1 rad、プロパティ欄では約 −57.3～57.3 deg です。

| 部品 | `type` | パラメータと初期値 | 値の制約 |
| --- | --- | --- | --- |
| 回転慣性（Inertia） | `Inertia` | J = 1 kg·m² | J > 0 |
| 回転バネ | `RotationalSpring` | k = 10 N·m/rad、phi0 = 0 rad | k > 0 |
| 回転ダンパー | `RotationalDamper` | d = 1 N·m·s/rad | d ≥ 0 |
| [非線形回転バネ](blocks/Mechanics/Rotational/Components/NonlinearRotationalSpring.md) | `NonlinearRotationalSpring` | 正負対称の多項式、preload = 0 rad | 最高次の非ゼロ係数は正 |
| [非線形回転ダンパー](blocks/Mechanics/Rotational/Components/NonlinearRotationalDamper.md) | `NonlinearRotationalDamper` | 正負対称の多項式 | 係数は 1～5 次の 5 個 |
| 回転慣性（Rotational Inerter） | `RotationalInerter` | b = 1 kg·m² | b > 0 |
| [摩擦クラッチ](blocks/Mechanics/Rotational/Driveline/FrictionClutch.md) | `FrictionClutch` | tK = 10 N·m、tP = 15 N·m、tM = −15 N·m、wTol = 0.001 rad/s、unidirectional = 0、initialLocked = 0 | tP ≥ tK ≥ 0、tM ≤ 0、wTol > 0。双方向（0）では tM ≤ −tK、一方向（1）では負の滑りを拘束。初期状態は解放（0）または締結（1） |
| [トルクコンバーター](blocks/Mechanics/Rotational/Driveline/TorqueConverter.md) | `TorqueConverter` | capacityScale = 1、speedRatioTable、torqueRatioTable、driveCapacityTable、coastCapacityTable は各 11 点 | capacityScale ≥ 0。4 配列は同じ長さで 2 点以上。速度比は 0 から 1 までの厳密な昇順、トルク比は 1 以上で末尾 1、容量係数は 0 以上で末尾 0 |
| [汎用エンジン](blocks/Mechanics/Rotational/Driveline/GenericEngine.md) | `GenericEngine` | 筐体 `B` と出力軸 `F`。最高出力 230000 W、最高出力時 6858 rpm。慣性有効時の初期回転速度は `parameters.initialSpeed` で指定 | `stallThreshold < stallSpeed < maxSpeed`。開度とトルク損失率は 0～1 |
| [可変速比変速機](blocks/Mechanics/Rotational/Driveline/VariableRatioTransmission.md) | `VariableRatioTransmission` | ratio = 1、reverse = 0、kp = 500000、kv = 200、ratioThreshold = 0.01、losses = 0、efficiency = 0.8、powerThreshold = 0.001、muB = muF = 0 | ratio は正負と 0、reverse と losses は 0 または 1。kp、kv、両しきい値は正、0 < efficiency ≤ 1、muB, muF ≥ 0 |
| 回転の基準 | `RotationalReference` | `parameters` は `{}` | 角度と角速度を 0 に固定 |
| 回転端子終端 | `RotationalFreeEnd` | `parameters` は `{}` | トルクを 0 N·m に固定 |
| 回転ハードストップ | `RotationalHardStop` | lower = −1 rad、upper = 1 rad、k = 1000 N·m/rad、d = 10 N·m·s/rad | lower < upper、k > 0、d ≥ 0 |
| 回転接触摩擦 | `RotationalFriction` | tauC = 1 N·m、wSmall = 0.01 rad/s | tauC ≥ 0、wSmall > 0 |
| 回転トルク源 | `TorqueSource` | tau0 = 1 N·m | 正負ともに可 |
| 回転角速度源 | `AngularVelocitySource` | w0 = 1 rad/s | 正負ともに可 |
| 回転運動インターフェース | `RotationalMultibodyInterface` | nx = 0、ny = 0、nz = 1、timeConstant = 0 s、delaySteps = 0 | 軸方向は非ゼロベクトル、timeConstant ≥ 0、delaySteps は非負整数 |

歯車・減速機・差動装置の端子はすべて `rotational` です。各軸の角度、角速度、トルクを `phi`、`w`、`tau` に端子名を付けて記録します。例えば `wSL` は大きい太陽歯車の角速度です。部品名から個別のパラメータと既定値を確認できます。

| 部品 | `type` | 端子名 |
| --- | --- | --- |
| [単純歯車](blocks/Mechanics/Rotational/Driveline/SimpleGear.md) | `SimpleGear` | `B`、`F` |
| [可変効率単純歯車](blocks/Mechanics/Rotational/Driveline/SimpleGearWithVariableEfficiency.md) | `SimpleGearWithVariableEfficiency` | `B`、`F` |
| [ウォームギヤ](blocks/Mechanics/Rotational/Driveline/WormGear.md) | `WormGear` | `W`、`G` |
| [サイクロイド減速機](blocks/Mechanics/Rotational/Driveline/CycloidalDrive.md) | `CycloidalDrive` | `B`、`F`、`R` |
| [波動歯車減速機](blocks/Mechanics/Rotational/Driveline/HarmonicDrive.md) | `HarmonicDrive` | `B`、`F`、`C` |
| [遊星歯車](blocks/Mechanics/Rotational/Driveline/PlanetaryGear.md) | `PlanetaryGear` | `C`、`R`、`S` |
| [複合遊星歯車](blocks/Mechanics/Rotational/Driveline/CompoundPlanetaryGear.md) | `CompoundPlanetaryGear` | `C`、`R`、`S` |
| [ダブルピニオン遊星歯車](blocks/Mechanics/Rotational/Driveline/DoublePinionPlanetaryGear.md) | `DoublePinionPlanetaryGear` | `C`、`R`、`S` |
| [ラビニヨ式遊星歯車](blocks/Mechanics/Rotational/Driveline/RavigneauxGear.md) | `RavigneauxGear` | `C`、`R`、`SL`、`SS` |
| [差動装置](blocks/Mechanics/Rotational/Driveline/Differential.md) | `Differential` | `D`、`S1`、`S2` |
| [差動制限装置（LSD）](blocks/Mechanics/Rotational/Driveline/LimitedSlipDifferential.md) | `LimitedSlipDifferential` | `D`、`S1`、`S2` |

可変効率単純歯車は `"controller": {"write": ["efficiency"]}` で効率を変更できます。歯車の配列パラメータは `read`、`write` ともに対象外です。ほかの数値パラメータは読み取り専用です。

次の 3 部品では回転端子と並進端子を区別します。並進端子の位置、速度、力のキーには `s`、`v`、`f` に続けて端子名を付けます。例えば送りねじの `vN` はナットの並進速度です。

| 部品 | `type` | 回転端子 | 並進端子 |
| --- | --- | --- | --- |
| [送りねじ](blocks/Mechanics/Rotational/Driveline/Leadscrew.md) | `Leadscrew` | `S` | `N` |
| [ラック＆ピニオン](blocks/Mechanics/Rotational/Driveline/RackAndPinion.md) | `RackAndPinion` | `P` | `R` |
| [シンクロナイザー](blocks/Mechanics/Rotational/Driveline/Synchronizer.md) | `Synchronizer` | `R`、`H` | `S` |

温度依存の特性を使うときは `"controller": {"write": ["temperature"]}` で動作温度を変更できます。シンクロナイザーの移動量 `X1`、`X2` は `read` で取得し、配線にはシフト軸の端子 `S` を使います。

両方の[インターフェース](../guides/mechanics.md#マルチボディと接続する)で、回転・左右反転前の上辺には左から機械端子 `p` とマルチボディ端子 `frame_b`、下辺には左から `n` と `frame_a` があります。軸方向は `frame_a` の座標系で指定し、計算時に正規化します。

並進と回転のいずれでも、バネの `s0`、`phi0` は力またはトルクが 0 になる相対位置・相対角度です。イナーターの `b` は2端子間の相対加速度・相対角加速度に掛ける係数です。接触摩擦の `vSmall`、`wSmall` は速度が 0 付近で摩擦の向きが滑らかに変わる範囲を調整します。ハードストップの下限 `lower` と上限 `upper` を同時に書き込む場合も、更新後に `lower < upper` を満たす必要があります。

#### マルチボディ

座標は m、質量は kg、慣性テンソルは kg·m² で指定します。接続例は[スライダと回転アーム](../guides/multibody.json)と[ボディの固定手順](../guides/multibody.md#ボディを空間に固定する)を参照してください。

| 部品 | `type` | 端子 | `parameters` の既定値 |
| --- | --- | --- | --- |
| 力源 | `WorldForce` | `frame_b` | `fx, fy, fz` は各 0 N |
| トルク源 | `WorldTorque` | `frame_b` | `tx, ty, tz` は各 0 N·m |
| [固定翼力](../guides/multibody.md#固定翼力を接続する) | `FixedWingForce` | `frame_b` | `S` は 1 m²、`rho` は 1.225 kg/m³、`incidence` は 0 rad、`CL0` は 0、`CLalpha` は 5 /rad、`CLmax` は 1.4、`CD0` は 0.02、`k` は 0.06、`windX, windY, windZ` は各 0 m/s |
| [プロペラ力](../guides/multibody.md#プロペラ力を接続する) | `PropellerForce` | `p, n, frame_b, frame_a` | `nx, ny, nz` は (0, 0, 1)、`CT` は 0.1、`CQ` は 0.01、`rho` は 1.225 kg/m³、`timeConstant` は 0 s、`delaySteps` は 0 |
| [ジェット推力](../guides/multibody.md#ジェット推力を接続する) | `JetForce` | `A, B, frame_b, frame_a` | `area` は 0.001 m²、`nx, ny, nz` は (1, 0, 0)、`intakeDrag` は 0 N |
| [吸気抵抗](../guides/multibody.md#吸気抵抗を接続する) | `IntakeDrag` | `A, B, frame_b, frame_a` | `windX, windY, windZ` は各 0 m/s |
| 並進ジョイント | `Prismatic` | `frame_a, frame_b` | `nx, ny, nz` は (1, 0, 0)、`offset_x, offset_y, offset_z` は各 0 |
| 回転ジョイント | `Revolute` | `frame_a, frame_b` | `nx, ny, nz` は (0, 0, 1)、`offset_x, offset_y, offset_z` は各 0 |
| 円筒ジョイント | `Cylindrical` | `frame_a, frame_b` | 回転ジョイントと同じ |
| ユニバーサルジョイント | `Universal` | `frame_a, frame_b` | `nx, ny, nz` は (1, 0, 0)、`n2x, n2y, n2z` は (0, 1, 0)。両軸は非平行。`offset_x, offset_y, offset_z` は各 0 |
| 平面ジョイント | `Planar` | `frame_a, frame_b` | 回転ジョイントと同じ。軸方向は平面法線 |
| 球面ジョイント | `Spherical` | `frame_a, frame_b` | `offset_x, offset_y, offset_z` は各 0 |
| 固定並進 | `FixedTranslation` | `frame_a, frame_b` | `offset_x, offset_y, offset_z` は各 0 |
| 固定回転 | `FixedRotation` | `frame_a, frame_b` | `nx, ny, nz` は (0, 0, 1)、`angle` は 0 rad |
| ボディ | `Body` | `frame_a` | 下表の全項目 |
| [柔軟梁](blocks/MultiBody/Body/FlexibleBeam.md) | `FlexibleBeam` | `frame_a, frame_b` | 自然長 `length` は 1 m、要素数 `elements` は 6。断面・剛性などを含む全項目はリンク先の表を参照 |
| 固定 | `Fixed` | `frame_b` | `parameters` は `{}` |
| 接触力 | `ContactForce` | `frame_a, frame_b` | `k` は 10000 N/m、`c` は 100 N·s/m、`mu` は 0.4、`v_small` は 0.01 m/s |

`PropellerForce` の `initial` は機械回転端子の `phi, w, tau` を使います。`CT` の符号で推力の向きを指定します。`CQ` と `rho` は 0 以上です。`D` は接続先のボディから求めます。直径 `D`、推力 `T` と反トルク `Q` は波形表示と Controller の Read で参照できます。

`JetForce` は気体端子 `A` を入口、`B` を出口とします。`frame_a` と `frame_b` は剛結され、共通原点に正味推力が作用します。出口面積 `area` と吸気抵抗 `intakeDrag` はどちらも 0 以上です。`area = 0` で閉じると、質量流量、エンタルピー流量、総推力は 0 になり、正味推力は `f = -intakeDrag` です。気体ドメインの `GasNozzle` では `area` に正の値が必要です。軸方向は取り付けフレームの局所座標でゼロ以外のベクトルを指定します。総推力 `thrust`、正味推力 `f`、ワールド座標での力 `fx, fy, fz` を記録します。

`IntakeDrag` は気体端子 `A` を外気側、`B` を圧縮機側とします。`windX, windY, windZ` はワールド座標で指定します。剛結された `frame_a` と `frame_b` の共通原点で対気速度 `speed`、抵抗の大きさ `drag`、局所 −X を正とする抵抗成分 `axialDrag`、ワールド座標での力 `fx, fy, fz` を記録します。`JetForce` と併用するときは、抵抗を二重に引かないように `JetForce` の `intakeDrag` を 0 N にします。

ジョイントには上表の軸・支点に加え、次の[バネとダンパー](../guides/multibody.md#ジョイントのバネとダンパーを設定する)の係数を `parameters` に指定します。すべて 0 以上で、無効にする係数には既定値の 0 を指定します。並進の単位はバネ定数が N/m、減衰係数が N·s/m、回転の単位はそれぞれ N·m/rad、N·m·s/rad です。

| ジョイント | バネ定数 | 減衰係数 | 対象 |
| --- | --- | --- | --- |
| `Prismatic` | `k` | `d` | 軸方向の並進 |
| `Revolute` | `k` | `d` | 軸まわりの回転 |
| `Cylindrical`、`Planar` | `k_s`、`k_phi` | `d_s`、`d_phi` | 並進と回転。平面の並進 2 方向は共通 |
| `Universal` | `k1`、`k2` | `d1`、`d2` | 第 1 軸と第 2 軸の回転 |
| `Spherical` | `k` | `d` | 全方向に共通の回転特性 |

| ボディの項目 | 既定値と制約 |
| --- | --- |
| `m` | 1。正の質量 |
| `r_CM_x, r_CM_y, r_CM_z` | 各 0.5。ローカル原点から見た重心位置 |
| `I_11, I_22, I_33` | 各 1/6。重心まわりの慣性テンソルの対角成分 |
| `I_21, I_31, I_32` | 各 0。非対角成分。対称に補った行列が正定値になるよう指定 |
| `shape` | 0 は直方体（既定）、1 は円筒、2 は球、3 はインポート |
| `contactShape` | 0 は凸包近似（既定、省略可）、1 は路面メッシュ、2 は三角形メッシュ。1 と 2 は `shape` が 3 のときのみ指定可 |
| `lengthX, lengthY, lengthZ` | 各 1。正の長さ。直方体は各辺の長さ。円筒は底面の直径 X・Y と高さ Z。球は各軸の直径で、異なる値を指定すると楕円体になる。インポート時は保存時にファイルの外形寸法を反映 |
| `red, green, blue` | (53, 128, 218)。各 0〜255 の整数 |

ブロック直下の `x, y, rotation` は作図用です。3D の初期位置は `initial` の `x, y, z` で指定します。姿勢は実部を先頭とするクオータニオンです。クオータニオンと軸方向のベクトルは長さが 0 にならない値を指定し、計算時に正規化します。機構全体の[初期位置と速度](../guides/multibody.md#初期位置と速度の決まり方)は、固定点または基準となるボディの初期値と、ジョイントの相対運動から求めます。

`FlexibleBeam` は直線の自然状態で `frame_a` のローカル +Z 軸に沿います。曲がった自然形状には `kappa1, kappa2, kappa3` を指定します。端点の初期位置と姿勢は接続先から決まり、梁自体に `initial` は指定しません。ロープのように軸方向の圧縮力を伝えない場合は `tensionOnly` を 1 にします。

`parameters.initialRotations` には端子 A から B の順に、隣り合う断面の相対回転を `[rx, ry, rz]` の行で指定します。各行は要素の始点のローカル座標系で表した回転ベクトルで、長さは π rad 未満です。エディターの表示単位にかかわらず、JSON ではラジアンを使います。例えば `elements` が 3 のとき、`"initialRotations": [[0, 0, 0], [0, 1.5707963267948966, 0], [0, 0, 0]]` は中央の要素だけを Y 軸まわりに 90° 曲げます。

`parameters.initialStrains` は省略可能です。初期ひずみを指定する場合は、`initialRotations` と同じ行数で各要素の `[せん断 X, せん断 Y, 軸ひずみ Z]` を入力します。各値は要素中央のローカル座標で表した無次元の有限値で、Z は −1 より大きい値です。省略時または空配列 `[]` の場合は初期ひずみを指定せず、従来どおり取付条件から伸縮を決めます。

`initialRotations` を省略するか空配列 `[]` にすると自動配置になります。`parameters.initialStraightA`、`parameters.initialStraightB` は各端子から直線状に並べる要素数です。どちらも 0 以上の整数で、自動配置では合計を `elements` 未満にします。省略時はそれぞれ 0 です。両方が 0 のときは自然形状を基に配置し、それ以外では両端の姿勢の差を中央の要素に均等に配分します。手動・自動ともに、初期形状の指定は自然曲率や運動中の変形には制約を加えません。

`Body` または `FlexibleBeam` のブロック直下に `"visible": false` を指定すると、機構ビューアで開いたときにその部品が非表示になります。省略時は `true` です。**パーツ** 欄で表示を切り替えられます。非表示の間も質量や接触力は計算され、位置と姿勢が記録されます。

`parameters.shape` が 3 のときだけ、`Body` のブロック直下に `"mesh": "./model.fbx"` のような相対パスを指定します。[マルチコプターの例](../../src/python_modelica/examples/multicopter/diagram.json)では機体と各プロペラが別のファイルを参照します。[対応形式と座標系](../guides/multibody.md#3d-ファイルを読み込む)に従い、表示と接触計算の両方でファイル内の原点を使います。絶対パス、親ディレクトリへの移動、シンボリックリンクは使えません。

`Fixed` はワールドの原点 (0, 0, 0) と単位回転を使います。[ボディと同じフレームに接続した場合](../guides/multibody.md#ボディを空間に固定する)は、最初のボディの `initial` にある位置とクオータニオンで固定します。`Fixed` 自身に `initial` は不要です。

**接触力ブロックの項目** は[球の落下と反発](../guides/contact.json)も参照してください。

- `FlexibleBeam` のいずれかの端子を `ContactForce` に接続すると、梁の各節点で半径 `radius` の球を使って接触を判定します。節点間に隙間があると小さな物体が通過することがあるため、必要に応じて要素数を増やしてください。
- `ContactForce` の両端に異なるボディをつなぎます。`frame_a` と `frame_b` は交換できます。[接触形状と寸法](../guides/multibody.md#接触形状と力の指定)には各 `Body` の基本形状と寸法、またはインポートした `mesh` と `parameters.contactShape` を使います。片側にボディを持たない `Fixed` をつなぐと、そのフレームの XY 平面が接触面になります。`contactShape` は `MagicFormulaTire3D`、`FialaTire3D`、`BrushTire3D` の路面判定には影響しません。
- `parameters` には接触剛性 `k`、減衰係数 `c`、摩擦係数 `mu`、摩擦の遷移速度 `v_small` を指定します。剛性と遷移速度には正の値、減衰係数と摩擦係数には 0 以上を指定します。
- 出力は最小隙間 `gap` [m]、法線力の合計 `fn` [N]、接線力の合力の大きさ `ft` [N]、端子 A に作用する合力のワールド座標成分 `fx, fy, fz` [N] です。初期値の指定は不要です。

## サブシステムとポート

`Subsystem` の内部の図は `version`、`blocks`、`connections` の3項目で構成し、さらにサブシステムを含められます。`settings` と `controller_code` はルートでのみ指定します。[タイプの選択](../guides/editor.md#サブシステムの内部をライブラリで共有する)によって保存先が決まります。

ライブラリペインから配置した直後のサブシステムはノーマルで、`diagram` の値は `{"version": 1, "blocks": [], "connections": []}` です。

| タイプ | プロジェクトに保存する `Subsystem` の項目 |
| --- | --- |
| ノーマル | `diagram` に内部の図を保存します。 |
| ライブラリ | `library` に参照先のフォルダの相対パスを保存し、`diagram` は省略します。例えば `"name": "PWM6", "library": "./PWM_Low"` は `PWM_Low/diagram.json` を参照します。 |

エディターの **ライブラリ名** に `./PWM_Low/diagram.json` と入力した場合も、`library` に保存するのは `./PWM_Low` です。ライブラリの中から参照する場合も、相対パスの起点はプロジェクト直下です。`PWM_Low` と `./PWM_Low` は同じ定義を参照します。区切りには `/` または `\`（JSON 内では `\\`）を使えます。フォルダ名は日本語、途中の空白、ハイフン、数字で始まる名前にも対応します。

各フォルダ名に Windows の禁止文字・予約名や末尾の空白・ピリオドは使えません。絶対パス、親ディレクトリへの移動、空の階層、`__pycache__`、シンボリックリンク、ライブラリの循環参照も禁止しています。

**File → JSON を書き出す** で作成したファイルや Python API の `ProjectStore.load()` が返す図には、各参照元の `library` と展開済みの `diagram` が両方入ります。同じライブラリを参照する内部の図は、ブロックと配線の ID を除いて同じ内容にします。

サイズを手動で変更した場合は、`Subsystem` に `width` と `height` を対で保存します。どちらも `x`、`y` と同じ座標系の正の有限値で、本体を回転する前の幅と高さです。両方を省略すると自動でサイズが決まります。表示時には端子の数や向きに応じて最小サイズが適用されます。

`Port`（`Modelica.Blocks.Routing.Port`）はサブシステム内にのみ配置できます。下位ではポートの端子 `p` を使います。上位の配線では `block` にサブシステムの `id`、`pin` に内部の `Port` の `id` を指定します。ライブラリを参照する場合、プロジェクトに保存する `pin` は参照先の `diagram.json` にある `Port` の `id` です。

ポートの `domain` は `electrical`（電気）、`threePhase`（三相交流）、`thermal`（熱）、`translational`（並進運動）、`rotational`（回転運動）、`multibody`（マルチボディ）、`isothermalLiquid`（等温液体）、`thermalLiquid`（熱液体）、`twoPhaseFluid`（二相流体）、`gas`（気体）のいずれかです。未接続のときや未確定のポート同士だけをつないでいる間は省略できます。物理部品の端子につなぐと、階層をまたいでつながっているポートすべてに同じドメインを設定します。

外部端子の向きは `Port` の回転と左右反転に、親の `Subsystem` の回転と左右反転を順に適用して決めます。左右反転は角度 $a$ を $180°-a$ に写します。角度は 360° 周期です。0° は右辺、90° は上辺、180° は左辺、270° は下辺です。

どちらのブロックも `parameters` は `{}` とし、`initial` と `controller` を指定しません。モデル生成時はポートの両側を同じ接続点として扱い、物理部品だけを計算対象とします。

内部の抵抗の `name` には `R1` のように部品自身の名前だけを保存します。モデル生成時に外側から順にサブシステム名を `.` でつなぎ、例えば `LoadA.Cell.R1` として識別します。この抵抗の電流は [Controller](../guides/controller.md) で `components.LoadA.Cell.R1.i`、計算結果で `LoadA.Cell.R1_i` になります。

次の例では、上位の `Load.input` と内部の `Port1.p` が同じ端子を表します。`input` はポートの ID です。ここでは階層をまたぐ配線だけを示しています。シミュレーションには戻りの配線とグラウンドが必要です。

```json
{
  "version": 1,
  "settings": {"time_step": 0.001, "end_time": 1, "solver": "rk4"},
  "blocks": [
    {"id":"v", "type":"ConstantVoltage", "name":"V1", "x":-240, "y":0, "rotation":0, "parameters":{"V":12}},
    {"id":"load", "type":"Subsystem", "name":"Load", "x":0, "y":0, "rotation":0, "parameters":{},
     "diagram":{
       "version":1,
       "blocks":[
         {"id":"input", "type":"Port", "name":"Port1", "x":-220, "y":0, "rotation":180, "parameters":{}, "domain":"electrical"},
         {"id":"r", "type":"Resistor", "name":"R1", "x":0, "y":0, "rotation":0, "parameters":{"R":100}}
       ],
       "connections":[{"id":"inner","from":{"block":"input","pin":"p"},"to":{"block":"r","pin":"p"}}]
     }}
  ],
  "connections": [{"id":"outer","from":{"block":"v","pin":"n"},"to":{"block":"load","pin":"input"}}]
}
```

## 配線

`connections` の各要素には `id` と両端の `from`、`to` を指定します。端点は `{"block": "r", "pin": "p"}` のようにブロック ID と端子名の組み合わせで表します。ブロック名を変えても接続は保たれます。

両端は対等で、信号の向きはありません。同じドメインの端子同士を接続します。並進運動と回転運動も別のドメインです。異なるドメインの直接接続、同じ端子への自己接続、両端を入れ替えただけの重複配線は無効です。中継点を指定する場合は、`points` に `x` と `y` を持つオブジェクトを通過順に並べます。

既存の配線に端子を接続した場合も、エディターはその端子と既存の配線の片端を結ぶ配線を1本追加します。分岐の位置は両方の配線の `points` に保存します。新しい端子から分岐点までの区間では、手動で指定した中継点だけを保存し、自動で曲げる位置は描画時に端子の位置と向きから求めます。接続関係は `from` と `to` をたどって判定するため、座標が一致するだけの配線はつながりません。

辺をドラッグすると、自動で曲げた位置も含めて編集後の経路を `points` に保存します。端子に接する辺を動かした場合は、端子と移動した辺を結ぶ折れ点が追加されます。`from` と `to` は変わりません。

### 例　電圧源と抵抗を1本の配線でつなぐ

この例は中継点 `points` の指定方法を示します。次の例では熱出力抵抗を使ってシミュレーションまで行います。

```json
{
  "version": 1,
  "settings": {"time_step": 0.001, "end_time": 1, "solver": "rk4"},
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
  "settings": {"time_step": 0.001, "end_time": 1, "solver": "rk4"},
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
