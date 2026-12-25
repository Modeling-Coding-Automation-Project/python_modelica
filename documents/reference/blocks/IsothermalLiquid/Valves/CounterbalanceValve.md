# カウンタバランス弁（Counterbalance Valve）

[ブロック一覧](../../../blocks.md) → 等温液体 → 弁

`Modelica.IsothermalLiquid.Valves.CounterbalanceValve`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `A`, `B`, `LS` | 等温液体 | ゲージ圧 [Pa] | 体積流量 [m³/s] |

接続点で圧力は等しく、体積流量の和は 0 です。各端子で部品へ流れ込む向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `q_nom` | 定格体積流量 | m³/s | 0.001 | 正 |
| `dp_nom` | 定格圧力差 | Pa | 1000000.0 | 正 |
| `dp_open` | 全開圧力差 | Pa | 10500000.0 | 正 |
| `dp_crack` | 開き始めの圧力差 | Pa | 10000000.0 | 正 |
| `pilotRatio` | パイロット比 | — | 3 | 正 |
| `timeConstant` | スプール時定数 | s | 0.01 | 正 |

組み合わせの条件は `dp_crack < dp_open` です。

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `pA` | A の圧力 | Pa | — |
| `qA` | A の体積流量 | m³/s | — |
| `pB` | B の圧力 | Pa | — |
| `qB` | B の体積流量 | m³/s | — |
| `pLS` | LS の圧力 | Pa | — |
| `qLS` | LS の体積流量 | m³/s | — |
| `spool` | スプール位置 | — | 0 |

初期値は独立な状態変数に使います。接続条件や代数式で決まる量は初期時刻にも計算されます。

## 内部の物理方程式

差圧を $\Delta p=p_A-p_B$、A から B への流量を $q=q_A=-q_B$ とします。

パイロット圧を含む有効差圧は $p_e=\Delta p+\mathrm{pilotRatio}\,(p_{LS}-p_B)$ です。LS 端子は $q_{LS}=0$ です。

目標開度 $u=C((p_e-\Delta p_{\rm crack})/(\Delta p_{\rm open}-\Delta p_{\rm crack}))$ に対し、スプール位置 $x$（`spool`）は $\mathrm{timeConstant}\,\dot x=u-x$ に従います。
流量は $q=G\,C(x)\max(0,S(\Delta p))$ で、B から A への逆流を止めます。

$C(y)=\min(1,\max(0,y))$ は値を 0～1 に制限する関数です。

流量係数は $G=q_{\rm nom}/\sqrt{\Delta p_{\rm nom}}$ です。

差圧 $z$ [Pa] に対して $S(z)=z/\sqrt{\max(|z|,1000)}$ を使います。差圧の絶対値が 1,000 Pa 未満の範囲では流量が差圧に比例します。
