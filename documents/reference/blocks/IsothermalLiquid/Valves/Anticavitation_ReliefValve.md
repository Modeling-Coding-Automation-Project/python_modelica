# キャビテーション防止リリーフ弁（Anti-Cavitation Relief Valve）

[ブロック一覧](../../../blocks.md) → 等温液体 → 弁

`Modelica.IsothermalLiquid.Valves.Anticavitation_ReliefValve`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `A`, `B` | 等温液体 | ゲージ圧 [Pa] | 体積流量 [m³/s] |

接続点で圧力は等しく、体積流量の和は 0 です。各端子で部品へ流れ込む向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `q_nom` | 定格体積流量 | m³/s | 0.001 | 正 |
| `dp_open` | 全開圧力差 | Pa | 10500000.0 | 正 |
| `dp_crack` | 開き始めの圧力差 | Pa | 10000000.0 | 正 |
| `dp_check` | 逆止弁の圧力差 | Pa | 6000 | 正 |

組み合わせの条件は `dp_crack < dp_open` です。

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `pA` | A の圧力 | Pa | — |
| `qA` | A の体積流量 | m³/s | — |
| `pB` | B の圧力 | Pa | — |
| `qB` | B の体積流量 | m³/s | — |

## 内部の物理方程式

差圧を $\Delta p=p_A-p_B$、A から B への流量を $q=q_A=-q_B$ とします。

リリーフ側の開度は $u=C((\Delta p-\Delta p_{\rm crack})/(\Delta p_{\rm open}-\Delta p_{\rm crack}))$、補給側は $u_c=C(-\Delta p/\Delta p_{\rm check})$ です。補給は B から A に向かうので、正味の流量は

$$
q=q_{\rm nom}\left(\frac{u S(\Delta p)}{\sqrt{\Delta p_{\rm open}}}
-\frac{u_c S(-\Delta p)}{\sqrt{\Delta p_{\rm check}}}\right).
$$

$C(y)=\min(1,\max(0,y))$ は値を 0～1 に制限する関数です。

差圧 $z$ [Pa] に対して $S(z)=z/\sqrt{\max(|z|,1000)}$ を使います。差圧の絶対値が 1,000 Pa 未満の範囲では流量が差圧に比例します。
