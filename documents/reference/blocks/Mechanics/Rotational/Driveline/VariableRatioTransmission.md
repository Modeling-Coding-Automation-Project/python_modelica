# 可変速比変速機（Variable Ratio Transmission）

[ブロック一覧](../../../../blocks.md) → 機械 → 回転運動 → 動力伝達

`Modelica.Mechanics.Rotational.Driveline.VariableRatioTransmission`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `p`, `n` | 回転運動 | 角度 [rad]、角速度 [rad/s] | トルク [N·m] |

左の `p` が入力軸 B、右の `n` が出力軸 F です。`phi` と `w` は B から F の値を引いた相対量です。`tau = p.tau`、`tauF = n.tau` は各軸からブロックに加わる向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `ratio` | 変速比 | — | 1 | 有限の実数 |
| `reverse` | 出力軸の回転方向 | — | 0 | 0 同方向、1 逆方向 |
| `kp` | 入力軸側のねじり剛性 | N·m/rad | 500000.0 | 正 |
| `kv` | 入力軸側の減衰係数 | N·m·s/rad | 200 | 正 |
| `ratioThreshold` | 切り離しの変速比しきい値 | — | 0.01 | 正 |
| `losses` | 伝達損失モデル | — | 0 | 0 伝達損失なし、1 一定効率 |
| `efficiency` | 伝達効率 | — | 0.8 | 0 より大きく 1 以下 |
| `powerThreshold` | 出力軸の動力しきい値 | W | 0.001 | 正 |
| `muB` | 入力軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `muF` | 出力軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `phi` | 相対角度 | rad | 0 |
| `w` | 相対角速度 | rad/s | 0 |
| `tau` | トルク | N·m | 0 |

## 記録する中間物理量

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `wB` | 入力軸角速度 | rad/s | — |
| `wF` | 出力軸角速度 | rad/s | — |
| `tauF` | 出力軸トルク | N·m | — |
| `twist` | 伝達部のねじれ角 | rad | — |
| `lossPower` | 損失動力 | W | — |

初期値は独立な状態変数に使います。接続条件や代数式で決まる量は初期時刻にも計算されます。

## 内部の物理方程式

### 変速比と切り離し

両軸の間にねじり剛性 `kp` と減衰係数 `kv` を持つ伝達部を置きます。[Controller](../../../../../guides/controller.md) の Write で `ratio` を変えると、ねじれを保ったまま変速できます。正の変速比での出力方向は `reverse` で選びます。負の変速比を指定するとその方向が反転します。

入力軸と出力軸の角速度を $\omega_B,\omega_F$、方向を含む変速比を $g$、伝達部に生じる速度差を $d$ とします。

$$
g=(1-2\,\mathrm{reverse})\,\mathrm{ratio},\qquad
d=g\omega_F-\omega_B
$$

両軸が同期すると $d=0$ です。例えば同方向で変速比 2 のとき、入力軸が 100 rad/s なら同期時の出力軸は 50 rad/s です。記録される `w` は単純な角速度差 $\omega_B-\omega_F$ です。

変速比が 0 に近づくと、伝達の強さ $\alpha$ を滑らかに下げます。

$$
u=\min\!\left(1,\frac{|g|}{\mathrm{ratioThreshold}}\right),\qquad
\alpha=u^2(3-2u)
$$

### ねじれと伝達トルク

伝達部のねじれ角 `twist` を $\psi$、入力軸から伝達部に加わるトルクを $T_B$ とします。

$$
\dot\psi=\alpha d-(1-\alpha)\frac{k_p}{k_v}\psi,\qquad
T_B=-\alpha(k_p\psi+k_vd)
$$

初期値 `tau` はバネにあらかじめ与えるトルクで、$\psi(0)=-\mathrm{initial.tau}/k_p$ です。実際の入力軸トルクは、締結の程度、速度差、軸の粘性摩擦にも依存します。変速比 0 では軸間の伝達トルクは 0 になり、ねじれは時定数 $k_v/k_p$ で減衰します。

### 効率と損失

伝達損失なしでは、出力軸から伝達部に加わるトルクは $T_F=-gT_B$ です。一定効率では、効率 `efficiency` を $\eta$、動力のしきい値 `powerThreshold` を $P_0$ として、動力の向きが切り替わる付近を滑らかにつなぎます。

$$
D=gT_B,\qquad h=(1-\eta)\tanh\!\left(\frac{4D\omega_F}{P_0}\right),\qquad
T_F=-D\frac{1+\eta-h}{1+\eta+h}
$$

動力の大きさがしきい値より十分に大きいとき、入力軸が出力軸を駆動すると $T_F\simeq-\eta D$、出力軸から入力軸へ動力を戻すと $T_F\simeq-D/\eta$ です。

両軸の粘性摩擦係数 `muB` と `muF` を $\mu_B,\mu_F$ とすると、各端子のトルクは次のようになります。

$$
\tau=T_B+\mu_B\omega_B,\qquad
\tau_F=T_F+\mu_F\omega_F
$$

損失動力 `lossPower` は、両端子から流入する動力の和からバネにエネルギーが蓄えられる速さを引いた値です。ねじり剛性が一定の区間では次の式になります。

$$
P_{\rm loss}=\tau\omega_B+\tau_F\omega_F-\frac{d}{dt}\left(\frac{k_p\psi^2}{2}\right)
$$

伝達損失なしを選んでも、伝達部の減衰、切り離しに伴うねじれの緩和、両軸に設定した粘性摩擦による損失は残ります。
