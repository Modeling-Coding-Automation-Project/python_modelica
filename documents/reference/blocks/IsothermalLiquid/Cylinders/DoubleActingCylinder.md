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
| `wallCompliance` | 壁の体積変化率 | 1/Pa | 0 | 0 以上 |
| `pistonMass` | ピストン質量 | kg | 1 | 正 |
| `damping` | 並進粘性減衰係数 | N·s/m | 100 | 0 以上 |
| `stopStiffness` | 端部のバネ定数 | N/m | 1000000.0 | 正 |
| `stopDamping` | 端部の減衰係数 | N·s/m | 1000 | 0 以上 |
| `leakage` | 内部漏れ係数 | m³/(s·Pa) | 1e-12 | 0 以上 |
| `timeConstant` | 1次遅れの時定数 | s | 0 | 0 以上 |
| `delaySteps` | むだ時間（ステップ数） | — | 0 | 0 以上の整数 |

組み合わせの条件は `rodDiameter < boreDiameter` です。

式中の $\mathcal{D}(x)$ は [むだ時間と1次遅れ](../../../physical-equations.md#駆動信号のむだ時間と1次遅れ)を順に適用した値です。両方が 0 なら入力をそのまま使います。伝達用の `delaySteps` と `timeConstant` は Controller の Read 専用です。

[壁の体積変化率](../../../../guides/isothermal-liquid.md#部品の弾性)は、圧力が 1 Pa 上がるときに壁の変形によって容積が増える割合です。0 で剛体壁とし、液体の圧縮は引き続き計算します。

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

各室の圧力で求めた液体の体積弾性率を $K_A,K_B$、両室に共通の壁の体積変化率を $c_w$ とします。室間漏れ $q_l=\mathrm{leakage}\,(p_A-p_B)$、速度 $v=\dot s$ に対し、

$$
q_A=A_1 v+q_l+V_A(1/K_A+c_w)\dot p_A,\qquad
q_B=-A_2 v-q_l+V_B(1/K_B+c_w)\dot p_B .
$$

機械端子 p から受ける力は $f=m\dot v+bv+k(s-s_c)+F_d-\mathcal{D}(A_1p_A-A_2p_B)$ です。$m,b,k$ は順に `pistonMass`、`damping`、`stopStiffness` です。下端で $s\leq0,\ v<0$ または上端で $s\geq L,\ v>0$ のときだけ $F_d=\mathrm{stopDamping}\,v$ とし、ほかは 0 とします。
