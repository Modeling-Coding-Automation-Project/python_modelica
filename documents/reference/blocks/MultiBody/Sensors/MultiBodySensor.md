# マルチボディセンサ（MultiBody Sensor）

[ブロック一覧](../../../blocks.md) → マルチボディ → センサ

`Modelica.MultiBody.Sensors.MultiBodySensor`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `p`, `n`, `ref` | マルチボディ | 位置 [m]、姿勢（単位クオータニオン） | 力 [N]、トルク [N·m] の各3成分 |

線路に直列に挿入し、左の `p` から右の `n` に伝わる向きを正とします。下の `ref` は計測の基準端子で、スルー変数は常に 0 です。計測値はすべて自動で記録され、Controller の Read に指定できます。

## パラメータ

設定する物理パラメータはありません。

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `fx` | 伝達力 X | N | — |
| `fy` | 伝達力 Y | N | — |
| `fz` | 伝達力 Z | N | — |
| `tx` | 伝達トルク X | N·m | — |
| `ty` | 伝達トルク Y | N·m | — |
| `tz` | 伝達トルク Z | N·m | — |
| `vx` | 速度 X | m/s | — |
| `vy` | 速度 Y | m/s | — |
| `vz` | 速度 Z | m/s | — |
| `wx` | 角速度 X | rad/s | — |
| `wy` | 角速度 Y | rad/s | — |
| `wz` | 角速度 Z | rad/s | — |
| `dx` | 位置偏差 X | m | — |
| `dy` | 位置偏差 Y | m | — |
| `dz` | 位置偏差 Z | m | — |
| `distance` | 基準点からの距離 | m | — |
| `power` | 仕事率 | W | — |

## 内部の物理方程式

`p` と `n` は同一フレームとして扱い、センサは質量や拘束を追加しません。`ref` は参照位置だけを読み取り、力やトルクを伝えません。位置偏差と距離はワールド座標系で計算します。`ref` を接続しない場合はワールド原点を基準にします。

$$
\Delta \boldsymbol r = \boldsymbol r_p - \boldsymbol r_\mathrm{ref},\qquad
d = \|\Delta \boldsymbol r\|.
$$

`fx`、`fy`、`fz` と `tx`、`ty`、`tz` は、`p` から `n` 側に伝わる力と計測フレーム原点周りのトルクです。剛体の運動方程式から各端子の力とトルクを求め、`n` 側で分岐している端子の分を合計します。外力、重力、接触力、ジョイントの反力を含め、作用点が異なる力は次式で原点に換算します。

$$
\boldsymbol F = \sum_i \boldsymbol F_i,\qquad
\boldsymbol \tau = \sum_i\left(\boldsymbol \tau_i +
(\boldsymbol r_i-\boldsymbol r_p)\times\boldsymbol F_i\right).
$$

仕事率 `power` は、計測フレーム原点の速度と角速度をワールド座標系で表して求めます。

$$
P = \boldsymbol F\cdot\boldsymbol v_p + \boldsymbol\tau\cdot\boldsymbol\omega_p.
$$

`p` から `n` へ仕事が伝わると正になります。静止している支持部では荷重があっても仕事率は 0 W です。閉ループで反力が一意に定まらない場合は、ソルバーが採用した独立な拘束式から最小ノルムの反力を復元します。
