# 誘導電動機（Induction Motor）

[ブロック一覧](../../../blocks.md) → 三相交流 → 電気機械

`Modelica.ThreePhase.Electromechanical.InductionMotor`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `abc`, `abc2` | 三相交流 | 各相の電位 [V] | 各相の電流 [A] |
| `n` | 電気 | 電位 [V] | 電流 [A] |
| `R`, `C` | 回転運動 | 角度 [rad]、角速度 [rad/s] | トルク [N·m] |

三相端子は a、b、c の3本を束ねます。各相で接続点の電位を共有し、端子から流入する電流の和を 0 とします。

`abc` が各巻線の始端です。終端 `abc2` を開放すると各相の終端を中性点 `n` にまとめます。`abc2` と `n` は同時に接続できません。巻線電圧は始端から終端を引いた値、巻線電流は始端への流入が正です。

`phi` と `w` はケース `C` に対する回転軸 `R` の角度と角速度です。`tau` は軸を通して外部からモータに作用するトルクです。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `N` | 極対数 | — | 2 | 正の整数 |
| `Rs` | 固定子の相抵抗 | Ω | 1.2 | 0 以上 |
| `Rr` | 回転子の相抵抗（一次換算） | Ω | 1 | 正 |
| `Lls` | 固定子の漏れインダクタンス | H | 0.005 | 正 |
| `Llr` | 回転子の漏れインダクタンス（一次換算） | H | 0.005 | 正 |
| `Lm` | 励磁インダクタンス | H | 0.12 | 正 |
| `J` | 回転子の慣性モーメント | kg·m² | 0.01 | 0 以上 |
| `B` | 回転子の粘性減衰係数 | N·m·s/rad | 0.001 | 0 以上 |

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `iAlpha` | 固定子 α 軸電流 | A | 0 |
| `iBeta` | 固定子 β 軸電流 | A | 0 |
| `i0` | 零相電流 | A | 0 |
| `psiAlpha` | 回転子 α 軸鎖交磁束 | Wb | 0 |
| `psiBeta` | 回転子 β 軸鎖交磁束 | Wb | 0 |
| `ia` | a 相電流 | A | — |
| `ib` | b 相電流 | A | — |
| `ic` | c 相電流 | A | — |
| `va` | a 相電圧 | V | — |
| `vb` | b 相電圧 | V | — |
| `vc` | c 相電圧 | V | — |
| `vAlpha` | 固定子 α 軸電圧 | V | — |
| `vBeta` | 固定子 β 軸電圧 | V | — |
| `v0` | 零相電圧 | V | — |
| `Te` | 電磁トルク | N·m | — |
| `phi` | 相対角度 | rad | 0 |
| `w` | 相対角速度 | rad/s | 0 |
| `tau` | トルク | N·m | 0 |

初期値は独立な状態変数に使います。接続条件や代数式で決まる量は初期時刻にも計算されます。

## 内部の物理方程式

各相の電圧または電流を $a,b,c$ と略記し、$\alpha=(2a-b-c)/3,\ \beta=(b-c)/\sqrt{3}$、零相成分を $(a+b+c)/3$ とします。Y 結線では `n` からの流入電流は $-3i_0$ です。

固定子電流と電圧の $\alpha,\beta$ 成分を $\mathbf i,\mathbf v$、固定子側に換算した回転子鎖交磁束を $\boldsymbol\psi$ とします。$L_r=L_{\ell r}+L_m,\ k=L_m/L_r,\ L_\sigma=L_{\ell s}+kL_{\ell r}$ として巻線と回転子を連成します。

$$
\begin{aligned}
\dot{\boldsymbol\psi}&=\frac{R_r}{L_r}(L_m\mathbf i-\boldsymbol\psi)+N\omega
\begin{bmatrix}-\psi_\beta\\\psi_\alpha\end{bmatrix},\\
\mathbf v&=R_s\mathbf i+L_\sigma\dot{\mathbf i}+k\dot{\boldsymbol\psi},\\
v_0&=R_s i_0+L_{\ell s}\dot i_0,\\
T_e&=\tfrac32 Nk(\psi_\alpha i_\beta-\psi_\beta i_\alpha).
\end{aligned}
$$

軸の絶対角速度を $\omega_R$、ケースとの相対角速度を $\omega$（`w`）とすると、$J\dot\omega_R=T_e-B\omega+\tau$ です。ケースには駆動トルク $T_e-B\omega$ と逆向きの反作用があります。
