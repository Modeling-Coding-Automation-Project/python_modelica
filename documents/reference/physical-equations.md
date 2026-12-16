# SymPy による方程式の導出

[ドキュメント一覧](../README.md) · [回路図の JSON 形式](diagram-format.md) · [Python API](python-api.md)

## 生成されるファイル

プロジェクトの作成、初回保存、名前を付けて保存、上書き保存では、同じフォルダに次のファイルを保存します。

| ファイル | 内容 |
| --- | --- |
| `diagram.json` | ブロック、パラメータ、初期値、配置、配線、シミュレーション設定、任意の制御コード `controller_code` |
| `diagram_to_sympy_physical.py` | 保存した図から生成した部品別のデータクラスと方程式の導出処理 |
| `run.py` | プロジェクトの場所を指定して[共通のシミュレーション処理](simulation.md#runpy-で実行する)を呼び出すスクリプト |
| `controller.py` | Read または Write を設定した場合に生成・更新する[コントローラ](../guides/controller.md)。初回生成時に `controller_code` があれば `Controller.step()` に挿入 |

未保存の編集、プロジェクトを開く操作、単独の JSON の読み込み・書き出しでは生成しません。以前作成したプロジェクトには、次の保存時に Python ファイルが追加されます。`diagram_to_sympy_physical.py` と `run.py` は保存のたびに上書きされます。

保存時に [`blocks/physical.py`](../../src/python_modelica/blocks/physical.py) が検証済みの回路図から接続点を特定し、`diagram_to_sympy_physical.py` を生成します。方程式の導出は、このファイルの `generate()` を呼び出したときに行われます。導出には Python と SymPy だけが必要です。

[数値モデルの生成コマンド](simulation.md#数値計算用の-python-ファイルを生成する)または [`run.py`](simulation.md#runpy-で実行する) を実行すると、導出した方程式から `sympy_physical_simulator.py` が作られます。[生成した数値モデルの実行](simulation.md#生成したモデルを1ステップずつ実行する)には NumPy とリポジトリの共通コードを使います。環境の準備は[環境構築と起動](../guides/getting-started.md)を参照してください。

## 実行例

**Example** を開き、**電気** の [**理想昇圧コンバータ**](../../src/python_modelica/examples/boost.json) を選びます。既定の保存先に `my_elec` として保存すると、リポジトリのルートから次のコマンドで連立方程式を表示できます。

```sh
python work/my_elec/diagram_to_sympy_physical.py
```

Python から利用する場合は、プロジェクトフォルダ内の別のスクリプトに以下を記述します。

```python
from diagram_to_sympy_physical import DiagramToSympyPhysical

model = DiagramToSympyPhysical()
dae, auxiliary = model.generate()

for equation in dae:
    print(equation)

# 補助式から、負荷抵抗とインダクタの両端電圧を取り出す
restore = {eq.lhs: eq.rhs for eq in auxiliary}
print(restore[model.blocks["R1"].v])             # C1_v(t)
voltage = restore[model.blocks["L1"].v]
print(voltage)                                   # V1_V - C1_v(t) - D1_v(t)
print(voltage.xreplace(model.parameter_values))   # -C1_v(t) - D1_v(t) + 12
```

`generate()` は引数を取らず、次の2つのリストをタプルで返します。各要素は SymPy の等式（`sympy.Equality`）です。空の図では `([], [])` を返します。

| 戻り値 | 内容 |
| --- | --- |
| `dae` | 冗長な変数を消去した微分代数方程式（DAE）です。解くべき微分式と代数的な拘束式が入ります。 |
| `auxiliary` | 消去した変数を左辺、その値を復元する式を右辺に持つ補助式です。右辺は時刻、DAE の変数とその時間微分、パラメータ、定数で表され、他の補助式の計算結果を必要としません。 |

パラメータはどちらのリストでも記号のままです。保存した数値を使う場合は、上の例のように `.xreplace(model.parameter_values)` で代入します。例えばインダクタンス 0.0082 H の値は有理数 41/5000 として扱います。DAE 全体に代入する場合は `[eq.xreplace(model.parameter_values) for eq in dae]` とします。

時間変数は `model.t` です。ブロックごとに名前を使った `@dataclass` を生成するため、`model.blocks["R1"].R` と `model.blocks["L1"].L` はそれぞれ `R1_R` と `L1_L` になります。Python の予約語や生成コード内の名前と衝突する場合などはクラス名に `_Block_` を付けます。`model.blocks` のキーには常に図上の名前を使えます。

## 数値パラメータと初期値

抵抗 `R1` には記号を保持するクラス `R1` と、数値を保持するデータクラス `R1_parameters` が生成されます。後者は抵抗値 `R`、初期電圧 `v`、初期電流 `i` を持ちます。プロジェクト名が `my_elec` の場合、全ブロックの数値は `my_elec_parameters` にまとめられます。

`model.parameters` はプロジェクト用データクラスのインスタンスです。`model.parameters.R1.R` を変更すると、次に読み取る `model.parameter_values` に反映されます。初期値は [時間シミュレーション](simulation.md) で使用します。Python 上での変更は保存済みの JSON には反映されません。

フォルダ名に空白などがある場合はクラス名で `_` に置換し、先頭が数字なら `Project_` を付けます。名前の衝突や Python の予約語は `_Block_` を付けて回避します。

## 端子と接続条件

配線でつながった端子は、電気回路では電位を、熱回路では温度を共有します。配線の向き、曲がり方、部品の表示位置は方程式に影響しません。

### 電気端子

1. 配線で直接または間接につながった電気端子を1つの接続点にまとめます。
2. 電気端子が2つのブロックでは両端の電位差を `v = p.v - n.v`、正端子からブロックに流れ込む電流を `i = p.i = -n.i` とします。端子電位がアクロス変数、電流がスルー変数です。
3. 接続点ごとに、各端子から部品へ流れ込む電流の総和を 0 とします。分岐があっても各端子は一度だけ数えます。未接続端子の電流は 0 です。
4. グラウンド（`Modelica.Electrical.Analog.Basic.Ground`）には端子 `p` が1つあり、接続点の電位を `p.v = 0` に固定します。各接続点で電流保存式を立て、グラウンドへ流れ込む電流 `p.i` を求めます。
5. 独立した電気回路ごとに基準電位が必要です。グラウンドが接続されていない回路では、すべての接続点の電位に同じ関数 $a(t)$ を加えても電位差と電流保存式は変わりません。`generate()` はこの自由度を残した方程式を返し、`solve()` は解が一意に決まらないことを検出して時間積分の前に停止します。

例えば 1 V の直流電圧源 `V1` とキャパシタ `C1` の負端子をつないだとします。共通点の電位を $U(t)$、キャパシタの両端電圧を $v_C(t)$ とすると、各端子の電位は次のようになります。

$$
\begin{aligned}
\mathrm{V1.n.v} &= \mathrm{C1.n.v} = U(t) \\
\mathrm{V1.p.v} &= U(t) + 1\,\mathrm{V} \\
\mathrm{C1.p.v} &= U(t) + v_C(t)
\end{aligned}
$$

キャパシタの初期電圧は $v_C(0)$ を指定します。共通点にグラウンドを接続すると $U(t)=0$ が定まります。

例えば電圧源の負端子と抵抗の一端を別々のグラウンドに接続すると、両点はともに 0 V になり、各グラウンドを流れる電流を個別に計算できます。同じ接続点に複数のグラウンドを直結すると電流の分担が一意に決まりません。その場合は、接続点にグラウンドを1つだけ残してください。

### 熱端子

熱端子では温度 `T` がアクロス変数、部品に流れ込む熱流量 `Q_flow` がスルー変数です。各接続点で端子の熱流量の総和を 0 とします。熱端子が2つの部品では `T = p.T - n.T`、`Q_flow = p.Q_flow = -n.Q_flow` です。熱端子が1つの部品では `T` はその端子の絶対温度です。

熱出力抵抗の `Q_flow` は熱回路への放熱を正とするため、端子に流れ込む熱流量とは `heatPort.Q_flow = -Q_flow` の関係にあります。[熱回路のガイド](../guides/thermal.md)に各熱部品の方程式と計算例があります。

## 部品式

電気部品の式は `appendix/ModelicaStandardLibrary/Modelica/Electrical/Analog/` の各部品と `Interfaces/OnePort.mo` を参照しています。熱出力抵抗は抵抗と同じ電気特性を持ち、ジュール熱を熱回路に渡します。抵抗値の温度依存性は含みません。

| 部品 | 方程式 |
| --- | --- |
| グラウンド | $p.v = 0$ |
| 抵抗 | $v = R i$ |
| 熱出力抵抗 | $v = R i$、遅れを適用する前の発熱は $P = R i^2$ |
| キャパシタ | $i = C \frac{dv}{dt}$ |
| インダクタ | $v = L \frac{di}{dt}$ |
| 理想スイッチ | 開なら $i=G_{\mathrm{off}}v$、閉なら $v=R_{\mathrm{on}}i$ |
| 理想ダイオード | $i \ge 0,\ v \le 0,\ iv = 0$ |
| ダイオード | $i = I_{ds}(f(v/V_t)-1) + v/R$ |
| 直流電圧源 | $v = V$ |
| 交流電圧源 | $v = V\sin(2\pi f t + \mathrm{phase})$ |
| 直流電流源 | $i = I$ |
| 交流電流源 | $i = I\sin(2\pi f t + \mathrm{phase})$ |

交流電源では $f$ は周波数 [Hz]、$t$ は時刻 [s]、`phase` は位相 [rad] です。振幅は電圧源の `V`、電流源の `I` で指定します。オフセットと開始時刻はどちらも 0 です。電流源も `OnePort` の符号規約に従うので、電流源と抵抗の `p` 同士、`n` 同士を結ぶと、抵抗には電流源の電流と逆符号の電流が流れます。

理想スイッチは `Ideal/IdealClosingSwitch.mo` と `Interfaces/IdealSwitch.mo` に対応します。`control` が 0 なら開、1 なら閉です。制御信号は[コントローラ](../guides/controller.md#スイッチと交流電源を制御する)からも指定でき、電気端子は `p` と `n` の2つです。`Goff = 0` では開いたときの電流が 0、`Ron = 0` では閉じたときの電圧が 0 になります。このときも両式は各パラメータによる除算を必要としません。

理想ダイオード（`IdealDiode`）は `Ideal/IdealDiode.mo` と `Interfaces/IdealSemiconductor.mo` のオン抵抗、オフコンダクタンス、順方向しきい電圧をすべて 0 に固定したモデルです。順方向に電流が流れるときは電圧降下が 0 V、逆電圧がかかるときは電流が 0 A になります。電流を A、電圧を V で表した数値に対して、上表の相補条件を SymPy の `Min(i, -v) = 0` で表します。

ダイオード（`Diode`）では $z=v/V_t$、$m=\mathrm{Maxexp}$ として、次の関数を SymPy の `Piecewise` で表現します。

$$
f(z) =
\begin{cases}
e^z & z \le m \\
e^m (1+z-m) & z > m
\end{cases}
$$

切り替え点で値と一次微分が連続するため、このダイオードは `Piecewise` で指数式と直線の両方を表現できます。

## 式の簡約と変数の復元

`generate()` は変数の係数が $+1$ または $-1$ の線形な関係を使い、その変数を他の式から消去します。抵抗値、静電容量、インダクタンスが 0 の場合も扱えるように、これらのパラメータで割る操作は行いません。キャパシタ電圧やインダクタ電流を優先して残し、並列キャパシタのように同じ電圧を共有する場合は1つにまとめます。

消去に使った関係を逆順にたどり、右辺に残った補助変数をすべて置き換えます。DAE と補助式の簡約には `sympy.simplify` を使います。複数のダイオードの条件が組み合わさって式が膨らむのを防ぐため、簡約中は各 `Piecewise` と `Min` を一時的に1つずつの記号として扱います。

理想昇圧コンバータでは、インダクタ電流 $i_L$ とキャパシタ電圧 $v_C$ が状態変数です。理想ダイオードの電圧 $v_D$ と負荷抵抗の電流 $i_R$ が代数変数として残ります。

`generate()` が返す DAE は4本です。理想スイッチに例題の設定 $R_{\mathrm{on}}=0$、$G_{\mathrm{off}}=0$ を代入すると、次の関係を表します。

$$
\begin{aligned}
L \frac{di_L}{dt} &= V - v_C - v_D \\
0 &=
\begin{cases}
C \frac{dv_C}{dt} + i_R - i_L & (\mathrm{SW1\_control}=0) \\
v_C + v_D & (\mathrm{SW1\_control}=1)
\end{cases} \\
0 &= \min\left(C \frac{dv_C}{dt} + i_R,\ -v_D\right) \\
v_C &= R_1 i_R
\end{aligned}
$$

この例では $i_L$ と $v_C$ がともに正のまま推移します。スイッチが開くと、インダクタ電流がダイオードに流れ、$v_D=0$ になります。スイッチが閉じると、ダイオードには逆電圧 $v_D=-v_C$ がかかって電流が止まり、キャパシタから負荷へ電流が流れます。

補助式は13本です。ダイオードの電流は $i_D=C\,dv_C/dt+i_R$、スイッチの電流は $i_{SW1}=i_L-C\,dv_C/dt-i_R$ として復元できます。負荷抵抗とキャパシタは並列なので、抵抗電圧は $v_{R1}=v_C$ です。[制御付きの実行](simulation.md#runpy-で実行する)では、`Controller.step()` が抵抗電圧 `R1_v` を読み、`SW1_control` を切り替えます。

並列の理想電圧源のように電流の分担が一意に決まらない場合は、電流の関係を DAE に残します。矛盾する条件も保持します。例えば 12 V の直流電圧源の両端を短絡すると $12=0$ に相当する式が残ります。`generate()` が返した方程式から微分項を分離して時間積分する手順は、[時間シミュレーション](simulation.md#計算方法と適用範囲)で説明します。
