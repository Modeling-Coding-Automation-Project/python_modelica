# 固定並進（Fixed Translation）

[ブロック一覧](../../../blocks.md) → マルチボディ → 固定変換

`Modelica.MultiBody.Transforms.FixedTranslation`

## ポートと変数

| 端子 | ドメイン | アクロス変数 | スルー変数 |
| --- | --- | --- | --- |
| `frame_a`, `frame_b` | マルチボディ | 位置 [m]、姿勢（単位クオータニオン） | 力 [N]、トルク [N·m] の各3成分 |

直接つないだフレームの位置と姿勢は一致し、同じ座標系に換算した力とトルクは接続点で釣り合います。

## パラメータ

| キー | 意味 | 内部単位 | 既定値 | 設定範囲 |
| --- | --- | --- | --- | --- |
| `offset_x` | 移動量 X | m | 0 | 有限の実数 |
| `offset_y` | 移動量 Y | m | 0 | 有限の実数 |
| `offset_z` | 移動量 Z | m | 0 | 有限の実数 |

## 内部の物理方程式

A、B は `frame_a`、`frame_b` です。ワールド座標で各原点の位置を $x_A,x_B$、各ローカル座標からワールドへの回転行列を $R_A,R_B$ とします。A から見た B の位置は $r=R_A^\mathsf{T}(x_B-x_A)$、姿勢は $R=R_A^\mathsf{T}R_B$ です。

$o$ は A の座標で指定した支点（`offset_x`、`offset_y`、`offset_z`）です。

$r=o,\ R=I$ に固定します。ワールドでの速度は $v_B=v_A+\omega_A\times(R_A o)$、$\omega_B=\omega_A$ です。B で受けた力 $F$ とモーメント $M$ は A の原点に換算すると力 $F$、モーメント $M+(R_A o)\times F$ です。
