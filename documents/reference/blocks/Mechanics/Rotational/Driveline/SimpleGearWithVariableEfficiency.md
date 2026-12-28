# 可変効率単純歯車（Simple Gear with Variable Efficiency）

[ブロック一覧](../../../../blocks.md) → 機械 → 回転運動 → 動力伝達

`Modelica.Mechanics.Rotational.Driveline.SimpleGearWithVariableEfficiency`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `B`, `F` | 回転運動 | 角度 [rad]、角速度 [rad/s] | トルク [N·m] |

Controller の Write で efficiency を変更できます。実際の伝達効率は下限から 1 までの範囲に制限されます。

角度と角速度は各端子の値です。端子トルクは各軸からブロックに加わる向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `ratio` | 歯数比（F / B） | — | 2 | 正 |
| `reverse` | 出力軸の回転方向 | — | 1 | 0 同方向、1 逆方向 |
| `efficiency` | 伝達効率の指令値 | — | 1 | 有限の実数 |
| `minEfficiency` | 効率の下限 | — | 0.01 | 0 より大きく 1 以下 |
| `powerThreshold` | 動力しきい値 | W | 0.001 | 正 |
| `muB` | B 軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `muF` | F 軸の粘性摩擦係数 | N·m·s/rad | 0 | 0 以上 |
| `JB` | B 軸の慣性モーメント | kg·m² | 0 | 0 以上 |
| `JF` | F 軸の慣性モーメント | kg·m² | 0 | 0 以上 |

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `phiB` | 入力軸 B の角度 | rad | — |
| `wB` | 入力軸 B の角速度 | rad/s | — |
| `tauB` | 入力軸 B のトルク | N·m | — |
| `phiF` | 出力軸 F の角度 | rad | — |
| `wF` | 出力軸 F の角速度 | rad/s | — |
| `tauF` | 出力軸 F のトルク | N·m | — |
| `lossPower` | 損失動力 | W | — |

## 内部の物理方程式

歯数比 $g=$ `ratio` と方向 $\sigma$（同方向で $+1$、逆方向で $-1$）を使い、速度を $\omega_B=\sigma g\omega_F$ に保ちます。ギヤのかみ合いに使う効率をシミュレーション中に変更できます。

$$
\eta=\min(1,\max(\eta_{\min},\eta_{\mathrm{cmd}}))
$$

$\eta_{\mathrm{cmd}}$ は `efficiency`、$\eta_{\min}$ は `minEfficiency` です。[単純歯車のかみ合い損失](SimpleGear.md#かみ合い損失)の計算にこの $\eta$ を使います。速度比は変わりません。

例えばブロック名が `VariableEffGear1` の場合、`efficiency` の **Write** をオンにして [Controller](../../../../../guides/controller.md) に次の処理を入れると、0.5 秒で効率指令が 95 % から 80 % に変わります。

```python
VariableEffGear1_efficiency = 0.95 if time < 0.5 else 0.8
```

波形の `efficiency` はコントローラが書いた指令値です。指令が下限を下回っても、トルクの計算には下限の効率が使われます。

B を 10 rad/s で駆動し、F と回転の基準の間に減衰係数 1 N·m·s/rad の回転ダンパーをつなぐと、F の角速度は −5 rad/s で一定です。上の指令で得られる損失動力は約 1.32 W から 6.25 W に増えます。
