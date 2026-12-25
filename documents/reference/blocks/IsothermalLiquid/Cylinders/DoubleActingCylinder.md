# 複動シリンダ（Double-Acting Cylinder）

[ブロック一覧](../../../blocks.md) → 等温液体 → シリンダ

`Modelica.IsothermalLiquid.Cylinders.DoubleActingCylinder`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `A`, `B` | 等温液体 | ゲージ圧 [Pa] | 体積流量 [m³/s] |
| `p`, `n` | 並進運動 | 位置 [m]、速度 [m/s] | 力 [N] |

接続点で圧力は等しく、体積流量の和は 0 です。各端子で部品へ流れ込む向きを正とします。

`s` と `v` は `p` から `n` の値を引いた相対量です。`f = p.f = −n.f` です。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `boreDiameter` | シリンダ内径 | m | 0.05 | 正 |
| `rodDiameter` | ロッド径 | m | 0.01 | 0 以上 |
| `strokeLength` | ストローク | m | 0.1 | 正 |
| `deadVolume` | 死容積 | m³ | 0.0001 | 正 |
| `bulkModulus` | 体積弾性率 | Pa | 1500000000.0 | 正 |
| `pistonMass` | ピストン質量 | kg | 1 | 正 |
| `damping` | 並進粘性減衰係数 | N·s/m | 100 | 0 以上 |
| `stopStiffness` | 端部のバネ定数 | N/m | 1000000.0 | 正 |
| `stopDamping` | 端部の減衰係数 | N·s/m | 1000 | 0 以上 |
| `leakage` | 内部漏れ係数 | m³/(s·Pa) | 1e-12 | 0 以上 |

組み合わせの条件は `rodDiameter < boreDiameter` です。

密度・粘度・体積弾性率の入力と Read・Write はブロックごとに指定する場合に有効です。[共通の液体](../../../../guides/isothermal-liquid.md#液体の選択)を選ぶと圧力に応じて物性値を計算します。

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `pA` | A の圧力 | Pa | 0 |
| `qA` | A の体積流量 | m³/s | — |
| `pB` | B の圧力 | Pa | 0 |
| `qB` | B の体積流量 | m³/s | — |
| `s` | 相対位置 | m | 0 |
| `v` | 相対速度 | m/s | 0 |
| `f` | 力 | N | 0 |

初期値は独立な状態変数に使います。接続条件や代数式で決まる量は初期時刻にも計算されます。

初期位置は `0 ≤ s ≤ strokeLength` の範囲で指定します。

## 内部の物理方程式

内径 `boreDiameter` を $D$、ロッド径 `rodDiameter` を $d$ とします。ピストン側・ロッド側の有効面積は $A_1=\pi D^2/4$、$A_2=\pi(D^2-d^2)/4$ です。ストローク長 $L$、死容積 $V_0$、$s_c=\min(L,\max(0,s))$ に対して $V_A=V_0+A_1s_c,\ V_B=V_0+A_2(L-s_c)$ とします。

両室の体積弾性率を $K_A,K_B$ とします。ブロックごとに指定する場合は両室に `bulkModulus` を使い、共通の液体を選んだ場合は各室の圧力で計算します。室間漏れ $q_l=\mathrm{leakage}\,(p_A-p_B)$、速度 $v=\dot s$ に対し、

$$
q_A=A_1 v+q_l+\frac{V_A}{K_A}\dot p_A,\qquad
q_B=-A_2 v-q_l+\frac{V_B}{K_B}\dot p_B .
$$

機械端子 p から受ける力は $f=m\dot v+bv+k(s-s_c)+F_d-A_1p_A+A_2p_B$ です。$m,b,k$ は順に `pistonMass`、`damping`、`stopStiffness` です。下端で $s\leq0,\ v<0$ または上端で $s\geq L,\ v>0$ のときだけ $F_d=\mathrm{stopDamping}\,v$ とし、ほかは 0 とします。
