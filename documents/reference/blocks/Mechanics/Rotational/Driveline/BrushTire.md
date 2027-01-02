# Brushタイヤ（Tire (Brush)）

[ブロック一覧](../../../../blocks.md) → 機械 → 回転運動 → 動力伝達

`Modelica.Mechanics.Rotational.Driveline.BrushTire`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `A` | 回転運動 | 角度 [rad]、角速度 [rad/s] | トルク [N·m] |
| `H` | 並進運動 | 位置 [m]、速度 [m/s] | 力 [N] |

A を回転軸、H をハブの並進運動に接続します。車輪の周速がハブ速度を上回ると駆動力が生じます。外部で車輪の慣性をすべて表す場合は J を 0 にします。

力とトルクは各端子からブロックに加わる向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `radius` | タイヤ半径 | m | 0.3 | 正 |
| `normalLoad` | 垂直荷重 | N | 3000 | 0 以上 |
| `Cx` | 縦すべり剛性 | N | 60000 | 正 |
| `muStatic` | 静止摩擦係数 | — | 1 | 0 以上 |
| `muSliding` | 動摩擦係数 | — | 0.85 | 0 以上 |
| `relaxationX` | 縦方向の緩和長（0 で遅れなし） | m | 0 | 0 以上 |
| `vLow` | スリップ率の分母の下限速度 | m/s | 1 | 正 |
| `slipMin` | 最小スリップ率 | — | -1.5 | 有限の実数 |
| `slipMax` | 最大スリップ率 | — | 1.5 | 有限の実数 |
| `rollingResistance` | 転がり抵抗係数 | — | 0 | 0 以上 |
| `J` | 車輪の慣性モーメント | kg·m² | 1 | 0 以上 |
| `initialSpeed` | 車輪の初期角速度 | rad/s（入力は deg/s） | 0 | 有限の実数 |

組み合わせの条件は `slipMin < 0 < slipMax`、`0 ≤ muSliding ≤ muStatic` です。

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `phiA` | 車軸 A の角度 | rad | — |
| `wA` | 車軸 A の角速度 | rad/s | — |
| `tauA` | 車軸 A のトルク | N·m | — |
| `sH` | ハブ H の位置 | m | — |
| `vH` | ハブ H の速度 | m/s | — |
| `fH` | ハブ H の力 | N | — |
| `slip` | 縦スリップ率 | — | — |
| `fx` | 前後力 | N | — |
| `lossPower` | 損失動力 | W | — |

## 内部の物理方程式

車軸 A と並進ハブ H の相対運動から前後力を求めます。車輪半径 $R$、角速度 $\omega$、ハブ速度 $v$、垂直荷重 $N$ を使います。周速がハブ速度を上回ると縦スリップ率 $\kappa$ が正になります。

$$
\kappa=\operatorname{sat}\left(\frac{R\omega-v}{\max(|v|,v_{\rm low})}\right)
$$

分母の下限と `slipMin`、`slipMax` の境界は [Magic Formulaタイヤ](MagicFormulaTire.md) と同じ二次式で滑らかにつなぎます。`relaxationX` が 0 のときは $s=\kappa$ です。正の緩和長 $L$ を設定すると、力の計算に使う $s$ は初期値 0 から次の式に従って変化します。

$$
\dot s=\max(|v|,v_{\rm low})(\kappa-s)/L
$$

荷重が 0 のときは力が消え、$s$ は 0 に向かいます。出力 `slip` は遅れを加える前の $\kappa$ です。プロパティのグラフは定常状態を示します。例えば $L=0.25$ m、速度 10 m/s では時定数は 0.025 s です。固定ステップでは時定数に比べて十分短い刻みを使います。

トレッドを細かな弾性毛の列として扱います。接地圧は前端と後端で 0 となる放物線分布です。縦すべり剛性を $C_x$、静止・動摩擦係数を $\mu_s,\mu_k$ とします。接地長に対して後端から滑る領域の割合 $q$ を求め、粘着域の弾性力と滑り域の摩擦力を足します。

$$
X=C_xs,\quad q=\min\left(1,\frac{|X|}{3\mu_sN}\right),\qquad
F_x=X(1-q)^2+\operatorname{sgn}(X)\mu_kNq^2(3-2q)
$$

$\mu_s N=0$ のときは $F_x=0$ です。微小滑りでは $F_x\simeq C_xs$、全面が滑ると $|F_x|=\mu_kN$ です。

転がり抵抗係数 $c_r$、車輪慣性 $J$ から、軸トルク、ハブ反力、接触部の動力差を計算します。

$$
T_r=c_r RN\tanh(R\omega/v_{\rm low}),\quad
\tau_A=J\dot\omega+RF_x+T_r,\quad f_H=-F_x,\quad
P_{\rm loss}=F_x(R\omega-v)+T_r\omega
$$

`J` を 0 にすると、車輪慣性を外部の回転慣性だけで表せます。Controller の Write では `normalLoad`、`Cx`、`muStatic`、`muSliding` を変更できます。 旋回時の駆動力と横力の配分には、[マルチボディの Brushタイヤ](../../../MultiBody/ContactForces/BrushTire3D.md) を使います。
