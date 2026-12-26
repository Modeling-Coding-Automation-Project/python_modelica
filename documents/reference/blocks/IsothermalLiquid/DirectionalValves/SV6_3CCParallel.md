# クローズド式セクショナル弁（並列）（Parallel Closed Center Sectional Valve）

[ブロック一覧](../../../blocks.md) → 等温液体 → 方向切換弁

`Modelica.IsothermalLiquid.DirectionalValves.SV6_3CCParallel`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `P1in`, `P1out`, `T2in`, `T2out`, `A`, `B`, `LSin`, `LSout`, `LSin1`, `LSout1` | 等温液体 | ゲージ圧 [Pa] | 体積流量 [m³/s] |

接続点で圧力は等しく、体積流量の和は 0 です。各端子で部品へ流れ込む向きを正とします。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `q_nom` | 定格体積流量 | m³/s | 0.001 | 正 |
| `dp_nom` | 定格圧力差 | Pa | 1000000.0 | 正 |
| `control` | スプール指令（−1～1） | — | 0 | −1～1 |
| `timeConstant` | スプール時定数 | s | 0.01 | 正 |
| `dp_relief` | リリーフ圧力差 | Pa | 10000000.0 | 正 |
| `p_margin` | 圧力マージン | Pa | 1000000.0 | 正 |

## 記録する物理量と初期値

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `pP1in` | P1in の圧力 | Pa | — |
| `qP1in` | P1in の体積流量 | m³/s | — |
| `pP1out` | P1out の圧力 | Pa | — |
| `qP1out` | P1out の体積流量 | m³/s | — |
| `pT2in` | T2in の圧力 | Pa | — |
| `qT2in` | T2in の体積流量 | m³/s | — |
| `pT2out` | T2out の圧力 | Pa | — |
| `qT2out` | T2out の体積流量 | m³/s | — |
| `pA` | A の圧力 | Pa | — |
| `qA` | A の体積流量 | m³/s | — |
| `pB` | B の圧力 | Pa | — |
| `qB` | B の体積流量 | m³/s | — |
| `pLSin` | LSin の圧力 | Pa | — |
| `qLSin` | LSin の体積流量 | m³/s | — |
| `pLSout` | LSout の圧力 | Pa | — |
| `qLSout` | LSout の体積流量 | m³/s | — |
| `pLSin1` | LSin1 の圧力 | Pa | — |
| `qLSin1` | LSin1 の体積流量 | m³/s | — |
| `pLSout1` | LSout1 の圧力 | Pa | — |
| `qLSout1` | LSout1 の体積流量 | m³/s | — |

## 記録する中間物理量

| 変数 | 意味 | 内部単位 | 初期値の既定値 |
| --- | --- | --- | --- |
| `spool` | スプール位置 | — | 0 |

初期値は独立な状態変数に使います。接続条件や代数式で決まる量は初期時刻にも計算されます。

## 内部の物理方程式

スプール位置 $x$（`spool`）は $\mathrm{timeConstant}\,\dot x=\mathrm{control}-x$ に従います。
端子 $i,j$ 間の流量は $q_{ij}=G\,u\,S(p_i-p_j)$ です。端子 $i$ の流入量には $q_{ij}$、端子 $j$ には $-q_{ij}$ を加えます。流路ごとの係数 $u$ は次のとおりです。

| 係数 | 端子対 |
| --- | --- |
| 正側 $u_+=C(x)$ | P1in–A、B–T2in |
| 負側 $u_-=C(-x)$ | P1in–B、A–T2in |
| 中立側 $u_0=1-u_+-u_-$ | LSout–T2in |

P1in–P1out、T2in–T2out、LSin1–LSout1 はスプール位置によらず $u=10$ で常時接続します。

供給側 P1in と A または B を結ぶ流路では、圧力補償のため上表の係数に $C((p_{P1in}-p_{LSin1})/p_{\rm margin})$ を掛けます。

LSin、A、B の各端子 $i$ から LSout への逆止弁を追加し、係数を $u=C((p_i-p_{LSout})/6000)$ とします。

A、B の各端子 $i$ に対し、T2in から $i$ へ補給する逆止弁を設けます。$z=p_i-p_{T2in}$ [Pa] とすると、その係数は $u=C(-z/6000)$ です。

さらに $i$ から T2in へのリリーフ流路を設け、$u=C((z-\Delta p_{\rm relief})/(0.05\Delta p_{\rm relief}))$ とします。

$C(y)=\min(1,\max(0,y))$ は値を 0～1 に制限する関数です。

流量係数は $G=q_{\rm nom}/\sqrt{\Delta p_{\rm nom}}$ です。

差圧 $z$ [Pa] に対して $S(z)=z/\sqrt{\max(|z|,1000)}$ を使います。差圧の絶対値が 1,000 Pa 未満の範囲では流量が差圧に比例します。
