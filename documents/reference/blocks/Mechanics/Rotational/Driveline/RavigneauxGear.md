# ラビニヨ式遊星歯車（Ravigneaux Gear）

[ブロック一覧](../../../../blocks.md) → 機械 → 回転運動 → 動力伝達

`Modelica.Mechanics.Rotational.Driveline.RavigneauxGear`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `C`, `R`, `SL`, `SS` | 回転運動 | 角度 [rad]、角速度 [rad/s] | トルク [N·m] |

大サンギヤ SL と小サンギヤ SS はキャリア C とリングギヤ R を共有します。C を固定すると SL と SS は逆向きに回転します。

角度と角速度は各端子の値です。端子トルクは各軸からブロックに加わる向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `largeRatio` | 歯数比（R / SL） | — | 2 | 正 |
| `smallRatio` | 歯数比（R / SS） | — | 3 | 正 |
| `losses` | かみ合い損失モデル | — | 0 | 0 伝達損失なし、1 一定効率 |
| `efficiency` | 大サンギヤ側の伝達効率 | — | 0.9604 | 0 より大きく 1 以下 |
| `smallEfficiency` | 小サンギヤ側の伝達効率 | — | 0.950796 | 0 より大きく 1 以下 |
| `powerThreshold` | 動力しきい値 | W | 0.001 | 正 |
| `muC` | C 軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `muR` | R 軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `muSL` | SL 軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `muSS` | SS 軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `JC` | C 軸の慣性モーメント | kg·m² | 0 | 0 以上 |
| `JR` | R 軸の慣性モーメント | kg·m² | 0 | 0 以上 |
| `JSL` | SL 軸の慣性モーメント | kg·m² | 0 | 0 以上 |
| `JSS` | SS 軸の慣性モーメント | kg·m² | 0 | 0 以上 |

組み合わせの条件は `1 < largeRatio < smallRatio` です。

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `phiC` | 端子 C の角度 | rad | — |
| `wC` | 端子 C の角速度 | rad/s | — |
| `tauC` | 端子 C のトルク | N·m | — |
| `phiR` | リングギヤ R の角度 | rad | — |
| `wR` | リングギヤ R の角速度 | rad/s | — |
| `tauR` | リングギヤ R のトルク | N·m | — |
| `phiSL` | 大サンギヤ SL の角度 | rad | — |
| `wSL` | 大サンギヤ SL の角速度 | rad/s | — |
| `tauSL` | 大サンギヤ SL のトルク | N·m | — |
| `phiSS` | 小サンギヤ SS の角度 | rad | — |
| `wSS` | 小サンギヤ SS の角速度 | rad/s | — |
| `tauSS` | 小サンギヤ SS のトルク | N·m | — |
| `lossPower` | 損失動力 | W | — |

## 内部の物理方程式

同じキャリア C とリングギヤ R に対し、大サンギヤ SL は遊星歯車 1 段、小サンギヤ SS は 2 段を介してかみ合います。$g_L=N_R/N_{SL}$（`largeRatio`）、$g_s=N_R/N_{SS}$（`smallRatio`）で、$1<g_L<g_s$ です。

$$
\begin{aligned}
\omega_{SL}-\omega_C&=-g_L(\omega_R-\omega_C),\\
\omega_{SS}-\omega_C&=g_s(\omega_R-\omega_C).
\end{aligned}
$$

4 軸のうち独立な角速度は 2 つです。既定の歯数比で C を固定し R を 10 rad/s で回すと、SL は −20 rad/s、SS は 30 rad/s で回ります。

2 経路の拘束トルクを $T_L,T_s$ とすると、軸慣性と損失を除いたトルクは次のようになります。

$$
\begin{aligned}
\tau_{SL}&=T_L,\qquad \tau_{SS}=T_s,\\
\tau_R&=g_LT_L-g_sT_s,\\
\tau_C&=-(1+g_L)T_L+(g_s-1)T_s.
\end{aligned}
$$

[かみ合い損失](SimpleGear.md#かみ合い損失) は 2 つの経路について個別に計算します。大サンギヤ側は $u_L=\omega_{SL}-\omega_C$ と `efficiency`、小サンギヤ側は $u_s=\omega_{SS}-\omega_C$ と `smallEfficiency` を使います。
