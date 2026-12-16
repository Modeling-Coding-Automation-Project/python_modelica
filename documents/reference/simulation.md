# 時間シミュレーション

[ドキュメント一覧](../README.md) · [方程式の導出](physical-equations.md) · [JSON 形式](diagram-format.md)

以下の例では、エディターの **Example** を開き、**電気** の [**理想昇圧コンバータ**](../../src/python_modelica/examples/boost.json) を選びます。既定の保存先に `my_elec` という名前で保存し、リポジトリのルートでコマンドを実行してください。**熱** の [**ヒートシンク**](../guides/thermal.md) も同じ手順で実行できます。

昇圧コンバータは入力 12 V、時間刻み 50 µs、終了時刻 0.1 秒です。出力電圧の指令値は全期間を通して 20 V です。[PI 制御と PWM によるスイッチの切り替え](../guides/controller.md)を含める場合は、ブラウザの **実行**、`run.py` または生成した数値モデルを使います。

| 目的 | 実行方法 |
| --- | --- |
| 全時刻の計算結果を `result.npz` に保存する | [ブラウザの **実行**](#ブラウザで実行する) または [`python work/my_elec/run.py`](#runpy-で実行する) |
| 各ステップで値を読み取ったり、パラメータを変更したりする | [数値モデルを生成](#数値計算用の-python-ファイルを生成する)して [`step()` を呼び出す](#生成したモデルを1ステップずつ実行する) |
| コントローラを使わず、同じ方程式を異なる条件で解く | [Python から `solve()` を呼び出す](#python-でソルバーを直接呼び出す) |

## ブラウザで実行する

[独立した電気回路ごとにグラウンドを接続](../guides/editor.md#グラウンドで-0-v-の基準を指定する)します。熱回路では、熱基準点（0 K）や初期温度を持つ熱質量を接続し、各接続点の温度が定まるようにします。以前のバージョンで作成したプロジェクトは、**Ctrl+S** で `run.py` と方程式の生成ファイルを更新してください。

[プロパティで計算条件を設定](../guides/editor.md#シミュレーションを実行する)し、右上の **実行** を押します。変更があれば保存した後、Flask サーバーがプロジェクトの `run.py` を Python の別プロセスで起動します。完了時は画面下部に **実行完了**、失敗時はダイアログにエラーの内容が表示されます。

実行対象はプロジェクトフォルダ内の Python ファイルです。信頼できるプロジェクトだけを実行してください。

## 数値計算用の Python ファイルを生成する

プロジェクトを保存すると、`diagram.json`、`diagram_to_sympy_physical.py`、`run.py` が作られます。理想昇圧コンバータでは Read と Write を設定しているため、初回保存時に `diagram.json` の `controller_code` を組み込んだ `controller.py` も生成されます。

リポジトリのルートで次のコマンドを実行すると、`work/my_elec/sympy_physical_simulator.py` が生成されます。この時点では `result.npz` を変更しません。

```sh
python src/solve_sympy_physical.py work/my_elec
```

引数には任意のプロジェクトフォルダを指定できます。省略した場合は、現在のフォルダに `diagram.json` があればそのフォルダを、なければリポジトリの `work/my_elec` を使います。Python からも生成でき、戻り値は生成先を示す `Path` です。

```python
from src.python_modelica.simulations.solver import generate_simulator

path = generate_simulator("work/my_elec")
print(path)
```

[`DiagramToSympyPhysical.generate()`](physical-equations.md#実行例) が返す微分代数方程式と補助式を NumPy の計算式に変換します。`sympy_physical_simulator.py` には、回路ごとの数値式、変数名、物理パラメータ、状態変数の初期値、時間刻み、終了時刻が入ります。

**積分法は数値モデルの生成時に決まります。** [`diagram.json` の `settings.solver`](diagram-format.md#シミュレーション設定) に従い、[共通のシミュレーション処理](../../src/python_modelica/simulations/simulator.py)にある前進オイラー法（`euler`）または4次ルンゲ・クッタ法（`rk4`）を参照します。`SympyPhysicalSimulator()` と `step()` には積分法を指定する引数がありません。積分法を変更するには、エディターで設定を保存して再生成します。

## 生成したモデルを1ステップずつ実行する

Read または Write を設定した場合は、プロジェクトに保存した [`controller.py`](../guides/controller.md) も使います。`SympyPhysicalSimulator()` の初期化時に時刻 0 の制御を行い、以降は `step()` が制御時刻に到達したときに呼び出します。`run.py` やブラウザからの実行でも同じ順序です。

生成済みのモデルの実行には **Python 標準ライブラリ、NumPy、リポジトリの共通コード** が必要です。次のコマンドで終了時刻まで計算し、最終値を表示できます。全時刻の結果をファイルに保存するには [`run.py`](#runpy-で実行する) を使います。

```sh
python work/my_elec/sympy_physical_simulator.py
```

生成ファイルにはリポジトリへのパスが設定されています。移動して参照先が変わる場合は、`src/` の親にあたるリポジトリのルートを Python のモジュール検索パス（`PYTHONPATH` など）に含めてください。プロジェクトごと移動した場合は、新しい場所を指定して[数値モデルを再生成](#数値計算用の-python-ファイルを生成する)することもできます。

同じフォルダの別の Python ファイルから、次のように1ステップずつ計算できます。出力抵抗の電圧 `R1_v` と、各時刻でのスイッチ指令 `SW1_control`（0 で開、1 で閉）を表示します。

```python
from sympy_physical_simulator import SympyPhysicalSimulator

sim = SympyPhysicalSimulator()
print(sim.time, sim.R1_v, sim.SW1_control)  # 時刻 0 の値
while sim.step():
    print(sim.time, sim.R1_v, sim.SW1_control)
```

| メンバー | 内容 |
| --- | --- |
| `time`、`time_step`、`end_time` | 現在時刻、時間刻み、終了時刻（秒）。初期設定は保存した値で、`SympyPhysicalSimulator(end_time=0.01)` のように指定することもできます。 |
| `C1_v`、`R1_i`、`Mass1_T`、`Rheat1_Q_flow` など | 部品の電圧・電流、温度または温度差・熱流量。初期化時と各ステップの終了時に拘束条件を満たす値に更新されます。 |
| `R1_R`、`C1_C`、`V1_V` など | 物理パラメータ。例えば `sim.R1_R = 80.0` とすると次のステップから抵抗値を変更できます。交流電圧源 `Vac1` の振幅は `Vac1_V`、周波数は `Vac1_f`、位相は `Vac1_phase` [rad] です。 |
| `variable_names` | 各時刻で記録する変数名の一覧。値は `getattr(sim, name)` で参照できます。 |
| `step()` | 1ステップ進むと `True` を返します。最後の刻みを短くして終了時刻に合わせ、以後は値を変えずに `False` を返します。 |

昇圧コンバータの制御周期は時間刻みに追従します。例の制御コードは 50 µs ごとに呼ばれる前提で積分量と PWM の周期を計算します。制御周期を変えるときは、`Controller.step()` 内の `dt` も同じ秒数に合わせてください。

回路の接続や積分法、熱出力抵抗のむだ時間 `delaySteps` を変更した場合、抵抗値を 0 Ω にするなど方程式の解き方が変わる場合は、エディターで変更を保存して再生成してください。生成ファイル内の手書きの変更は再生成時に上書きされます。

## run.py で実行する

プロジェクトを保存すると、`diagram.json` と同じフォルダに `run.py` が生成されます。リポジトリのルートから `my_elec` を実行する例です。

```sh
python work/my_elec/run.py
```

プロジェクトフォルダ内からは `python run.py` で実行できます。`run.py` は自身のあるフォルダを [`simulations/runner.py`](../../src/python_modelica/simulations/runner.py) に渡します。ブラウザの **実行** も同じ処理を通ります。コマンドでの実行時は Flask サーバーを起動する必要はありません。

`runner` は `sympy_physical_simulator.py` がないとき、旧形式のとき、または `diagram.json` と `diagram_to_sympy_physical.py` のどちらかが変わったときに数値モデルを自動生成します。`settings` を省略した図では、シミュレーション設定の既定値が変わったときにも再生成します。同じ入力で再実行するときは生成済みの数値式を使います。時刻 0 と各 `step()` 後の値を記録し、`result.npz` に保存します。コマンドで実行すると終了時刻、計算点数、各変数の最終値も表示します。

全時刻の結果を使う場合は、リポジトリのルートで次のコードを実行します。

```python
from work.my_elec.run import run

result = run()
print(result.time)
print(result.variables["R1_v"])
```

Python からプロジェクトフォルダを指定する場合は、次のように共通処理を直接呼び出せます。

```python
from src.python_modelica.simulations import runner

result = runner.run("work/my_elec")
```

以前の `run.py` からの呼び出しは [`src/simulation_runner.py`](../../src/simulation_runner.py) が引き継ぎます。プロジェクトを移動してリポジトリへの参照先が変わったときは、エディターで保存し直してください。保存のたびに `run.py` は上書きされるため、独自の処理は別のファイルに記述してください。

## 計算結果を読み込む

ブラウザの **実行**、コマンドでの `run.py` の実行、Python からの `run()` は、いずれもプロジェクトフォルダに `result.npz` を保存します。[可視化画面](../guides/viewer.md)で電圧・電流・温度・熱流量をグラフ表示できます。Python では時刻を `time`、各変数を `C1_v` のような変数名で取得できます。グラウンド `GND1` の電位と電流は `GND1_v`、`GND1_i`、熱質量 `Mass1` の温度と流入する熱流量は `Mass1_T`、`Mass1_Q_flow` です。

```python
import numpy as np

with np.load("work/my_elec/result.npz", allow_pickle=False) as data:
    print(data.files)
    time = data["time"]
    voltage = data["R1_v"]
    print(len(time), time[-1])  # 2001 0.1
    for start, stop in [(0.04, 0.05), (0.09, 0.1)]:
        window = (start <= time) & (time < stop)
        print(f"{voltage[window].mean():.2f} V")  # 19.87 V、19.99 V
```

PWM によって瞬時電圧が変動するため、40～50 ms と 90～100 ms の各区間で 10 ms（2 kHz の PWM で20周期）の平均を取り、出力が 20 V 付近に保たれていることを確認します。`SW1_control` は制御で書き換えるパラメータなので `result.npz` には含まれません。スイッチの動作は `SW1_i` や `SW1_v` で確認できます。

次の計算に成功するとファイルが置き換わります。回路図を保存しただけの場合や、計算またはファイルの書き込みに失敗した場合は、直前に成功した結果が残ります。

## Python でソルバーを直接呼び出す

`SympyPhiscalSolver.solve()` は、方程式、計算条件、部品パラメータを引数にして計算します。`sympy_physical_simulator.py` を生成せずに Python 上で条件を変更して試せます。**直接呼び出しでは `controller.py` を読み込みません。** PI 制御を含めて計算する場合は [`runner.run()`](python-api.md#シミュレーションを実行する) を使ってください。

昇圧コンバータの例では `parameters.SW1.control` の保存値が 0 なので、スイッチは開いたままです。キャパシタの初期電圧 12 V とインダクタの初期電流 1.2 A が、入力 12 V、負荷 10 Ω での定常状態に一致するため、出力電圧は 12 V を保ちます。

```python
from src.python_modelica.simulations.solver import SimulationSettings, SympyPhiscalSolver
from work.my_elec.diagram_to_sympy_physical import (
    DiagramToSympyPhysical, my_elec_parameters,
)

model = DiagramToSympyPhysical()
equations = model.generate()
settings = SimulationSettings.from_json("work/my_elec/diagram.json")
parameters = my_elec_parameters()
solver = SympyPhiscalSolver()
result = solver.solve(equations, settings, parameters)

print(result.time[-1])                 # 終了時刻 [s]
print(result.variables["R1_v"][-1])    # 終了時の出力電圧 [V]（12.0）
print(result.variables["R1_i"][:5])    # 最初の5点の抵抗電流 [A]
```

`solve()` を直接呼ぶ場合、ファイル保存は任意です。`result.save_npz("work/my_elec/switch_open.npz")` で制御付きの `result.npz` と分けて保存できます。

`parameters = model.parameters` としても同じ保存値から開始できます。プロジェクト名を変えた場合もこの書き方が使えます。

## Python で計算条件を変更する

直前のコードに続けて、スイッチを開いたままキャパシタの初期電圧と抵抗値を変更し、同じ方程式で再計算します。

```python
parameters.C1.v = 0.25
parameters.R1.R = 100
settings = SimulationSettings(time_step=1e-6, end_time=0.001, solver="euler")
second = solver.solve(equations, settings, parameters)
print(second.variables["C1_v"][0])  # 0.25
```

- `settings` の各項目は[画面の設定](../guides/editor.md)と対応します。既定では時間刻み 0.001 秒、終了時刻 1 秒、4次ルンゲ・クッタ法（`rk4`）です。前進オイラー法は `euler` で指定します。
- 時刻 0 の独立した状態変数には各ブロックの[初期値](diagram-format.md#初期値)を使います。例えば `parameters.C1.v` はキャパシタ電圧、`parameters.L1.i` はインダクタ電流、`parameters.Mass1.T` は熱質量の温度です。既定値は熱質量の温度が 293.15 K、ほかは 0 です。
- 熱出力抵抗の `parameters.Rheat1.Q_flow` はフィルタ出力の初期値です。発熱には時定数 `tau` [s] の一次遅れを適用した後、`delaySteps` ステップのむだ時間を適用します。それぞれ 0 を指定すると、その処理を省きます。むだ時間はシミュレーションの時間刻みを単位とし、制御周期を変更してもステップ数は変わりません。
- 代数変数と補助変数は、時刻 0 でも回路の拘束条件に従います。例えば抵抗電流は両端電圧と抵抗値から決まります。並列のキャパシタでは、簡約後の微分項に残った電圧の初期値を共有します。

## 戻り値

`runner.run(project)` と `solve(equations, settings, parameters)` は `SimulationResult` データクラスを返します。

| フィールド | 内容 |
| --- | --- |
| `time` | 0 秒から終了時刻までの1次元 NumPy 配列。終了時刻が時間刻みの整数倍でなければ最後の1ステップを短くします。終了時刻が 0 のときは初期値の1点です。 |
| `variables` | 変数名から `time` と同じ長さの1次元 NumPy 配列を取得する辞書。部品の電圧と電流は `R1_v`、`R1_i`、温度と熱流量は `Mass1_T`、`Mass1_Q_flow` などです。接続点の電位や温度には `u0`、`theta2` などの名前が付きます。 |

各配列の同じ添字が同じ時刻に対応します。`model.generate()` の戻り値をそのまま渡すと、補助式から復元した変数も取得できます。`dae, auxiliary = model.generate()` と分けて `dae` だけを渡した場合は、DAE に現れる変数だけが返ります。

## 計算方法と適用範囲

[ソルバー](../../src/python_modelica/simulations/solver.py) は物理パラメータを代入し、時間に関する1階微分と代数変数を同時に解きます。数値モデルの生成時は、保存時のパラメータで解の一意性を確認した後、パラメータを記号として残した式を導出します。SymPy の `cse` で共通部分式をまとめ、`NumPyPrinter` で微分項の右辺と補助式を Python コードに変換します。`solve()` を直接呼ぶ場合は、`lambdify` に `cse=True` を指定して NumPy 用の関数を作り、積分後に各時刻の代数変数と補助変数をまとめて求めます。直流回路などで微分項がない場合も、各時刻の値を配列で返します。

交流電源を使うときは波形の周期に対して十分に短い時間刻みを指定してください。例えば 50 Hz の周期は 0.02 秒なので、時間刻み 0.0001 秒で1周期が200ステップになります。`Controller.step()` から[理想スイッチを切り替える](../guides/controller.md#スイッチと交流電源を制御する)場合は、切り替え後も回路の解が一意に決まる必要があります。例えば `Ron = 0` のスイッチを直流電圧源の両端に直結したまま閉じると、電圧源が短絡します。

[熱出力抵抗](../guides/thermal.md)を含む場合、電気回路の電流から発熱を計算して熱回路の方程式に渡します。温度が一意に定まらない場合や、熱放射を含む非線形の連立方程式を陽的に解けない場合は、積分前に `NonExplicitSystemError` が発生します。

[理想ダイオード](physical-equations.md#部品式)（`IdealDiode`）では、電流 [A] と逆電圧 [V] の数値を $x, y$ とし、合計 $d=x+y$ を使って線形式を解きます。$x=ad+b$、$y=cd-b$（$a,c\ge 0$、$a+c=1$）の形にできるとき、[`ideal_diode_gap()`](../../src/python_modelica/blocks/diode.py) が $\min(x,y)=0$ を満たす $d$ を求めます。ダイオードごとに独立して一意に解ける回路が対象です。積分中に電流や電圧が一意に決まらなくなったり、相補条件を満たせなくなったりすると計算を停止します。

[ダイオード](physical-equations.md#部品式)（`Diode`）は、電圧が既知の場合と、電圧を独立に逆算できる場合に対応します。後者では $f(z)+kz=b$（$k\ge 0$）の形に整理し、直線領域では一次式を使います。指数領域では、生成したモデルが [`blocks/diode.py`](../../src/python_modelica/blocks/diode.py) の対数変換とニュートン法を使います。`solve()` を直接呼ぶ場合は [`blocks/diode_symbolic.py`](../../src/python_modelica/blocks/diode_symbolic.py) を通じて SciPy の `wrightomega` を使います。

グラウンドが未接続で[接続点の電位が一意に決まらない回路](physical-equations.md#端子と接続条件)は、SymPy の `linsolve` で解に自由変数が残るため、積分前に `NonExplicitSystemError` が発生します。電流の分担が一意に決まらない並列電圧源、矛盾する拘束条件、複数のダイオードの非線形拘束を個別に分離できない回路などでも同じ例外が発生します。一般の陰的 DAE や高階微分には対応していません。

どちらの積分法も固定刻みです。回路の変化に対して時間刻みが大きいと計算が不安定になるため、時間刻みを半分にした結果と比較すると精度を確認できます。
