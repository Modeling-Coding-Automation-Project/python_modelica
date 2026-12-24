# 時間シミュレーション

[ドキュメント一覧](../README.md) · [方程式の導出](physical-equations.md) · [JSON 形式](diagram-format.md)

以下の例では、エディターの **Example** を開き、**電気** の [**昇圧コンバータ**](../../src/python_modelica/examples/boost.json) を選びます。既定の保存先に `my_elec` という名前で保存し、リポジトリのルートでコマンドを実行してください。**熱** の [**ヒートシンク**](../guides/thermal.md#ヒートシンクの温度上昇を調べる) も同じ手順で実行できます。

昇圧コンバータは入力 12 V、時間刻み 50 µs、終了時刻 0.1 秒です。出力電圧の指令値は全期間を通して 20 V です。[PI 制御によるデューティー比の調整](../guides/controller.md)を含める場合は、ブラウザの **実行**、`run.py` または生成した数値モデルを使います。

| 目的 | 実行方法 |
| --- | --- |
| 全時刻の計算結果を `result.npz` に保存する | [ブラウザの **実行**](#ブラウザで実行する) または [`python work/my_elec/run.py`](#runpy-で実行する) |
| 各ステップで値を読み取ったり、パラメータを変更したりする | [数値モデルを生成](#数値計算用の-python-ファイルを生成する)して [`step()` を呼び出す](#生成したモデルを1ステップずつ実行する) |
| コントローラを使わず、同じ方程式を異なる条件で解く | [Python から `solve()` を呼び出す](#python-でソルバーを直接呼び出す) |

## ブラウザで実行する

[独立した電気回路ごとにグラウンドを接続](../guides/editor.md#グラウンドで-0-v-の基準を指定する)します。熱回路では、熱基準点（0 K）や初期温度を持つ熱質量を接続し、各接続点の温度が定まるようにします。[機械系](../guides/mechanics.md)では、各系に基準または絶対運動を持つ部品（並進質量、回転慣性）を接続します。[マルチボディ](../guides/multibody.md)ではボディを自由に動かすことも、[固定ブロック](../guides/multibody.md#ボディを空間に固定する)で位置と姿勢を拘束することもできます。ジョイントの親端子を空けると、親フレームがワールド原点に固定されます。

[プロパティで計算条件を設定](../guides/editor.md#シミュレーションを実行する)し、右上の **実行** を押します。変更があれば保存した後、Flask サーバーがプロジェクトの `run.py` を Python の別プロセスで起動します。[計算中も編集でき、保存を指示した場合は計算終了後に保存します](../guides/editor.md#実行中の編集と保存)。失敗時はダイアログにエラーの内容が表示されます。

実行対象はプロジェクトフォルダ内の Python ファイルです。信頼できるプロジェクトだけを実行してください。

## 固定ステップと可変ステップ

**ステップ方式** で計算方法を選びます。各ドメインの結果は同じ時刻に記録されます。

| 方式 | ソルバー | 選び方 |
| --- | --- | --- |
| 固定 | 4次ルンゲ・クッタ法（`rk4`）、前進オイラー法（`euler`） | 指定した時間刻みで進めます。変化の速さに対して十分に小さくします。 |
| 可変 | RK45（`rk45`） | まず試す候補です。局所誤差の推定値に応じて刻みを調節します。 |
| 可変 | Radau（`radau`） | 高い剛性や強い減衰により RK45 が極端に細かい刻みを要する場合に試せる陰解法です。 |

可変ステップは [SciPy の `solve_ivp`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html) を使います。**最大ステップサイズ**（`max_step`）で積分刻みの上限を指定します。**相対許容誤差**（`rtol`）と **絶対許容誤差**（`atol`）は、状態量 $y$ の局所誤差を評価する尺度 $\mathrm{atol} + \mathrm{rtol} \times |y|$ を決めます。ゼロに近い値の精度には絶対許容誤差が影響します。

**基準周期**（`time_step`）は可変ステップでの制御周期やむだ時間の基準です。基準周期ごとに計算を進め、区間内の積分刻みはソルバーが調整します。接触のような短時間の変化を捉えるには、最大ステップサイズを小さくして反発高さや接触力が収束するか確認してください。

### ドメイン別のサンプル時間

**サンプル時間の指定** で **ドメイン別** を選択し、各周期を秒単位で入力します。全体の時間刻みを 0.0002 秒にしてマルチボディを 0.002 秒にすると、マルチボディを 10 ステップに 1 回更新します。`diagram.json` の設定は `"domain_time_steps": {"multibody": 0.002}` と書けます。全体の時間刻みを変更すると、元の時間刻みと同じだった欄は新しい値に追従します。

- ほかのドメインと連立して解く必要がある場合、関係するドメインは全体の周期で計算します。例えば BLDC と回転軸、[油圧シリンダ](../guides/isothermal-liquid.md#シリンダ)と並進質量はそれぞれ一緒に計算します。[熱液体](../guides/thermal-liquid.md)の混合タンクは、熱端子を熱回路に接続すると熱と熱液体を全体の周期で計算します。熱端子を空けた場合は熱液体の周期を適用できます。[二相流体](../guides/two-phase-fluid.md)の定質量チャンバーと気液分離タンクも、熱回路に接続すると全体の周期で計算し、接続しない場合は `twoPhaseFluid` の周期を適用できます。
- 熱出力、DC モータ、運動インターフェース、プロペラ力などの伝達経路を一次遅れやむだ時間で分離すると、各側を異なる周期で積分できます。遅れのない経路が別に残る場合は、連立する側に全体の周期を使います。
- むだ時間の 1 ステップは常に全体の周期です。遅い側へ渡す力やトルクは、各ステップで遅れを反映した後に、更新区間の長さで重み付けして平均します。速度を指定する駆動源では区間内の移動量を積算します。
- 更新時刻の間は、コントローラと記録用の波形に直近の確定値を使います。終了時刻に端数が残る場合は、最後の更新から終了時刻までを計算します。可変ステップでは各更新区間の内部でソルバーが積分刻みを調整します。
- 周期を長くすると接触や急な負荷変動を捉えにくくなります。**一括** の結果と同じ時刻で比較して、位置や速度、力の誤差が許容範囲か確認してください。

### 結果の記録

固定ステップでは時間刻み（`time_step`）ごとに記録します。可変ステップでは **結果の記録 → 出力間隔**（`output_interval`）を秒単位で指定します。省略時は基準周期と同じです。出力間隔を変えても、積分の刻み方、制御時刻、むだ時間は変わりません。

全体の周期で更新されるドメインでは、記録時刻がソルバーの計算点の間にある場合に、RK45 または Radau の補間式でその時刻の状態量を求め、電圧や接触力などの関連する値を計算します。コントローラが書き込んだ値は、次の書き込みまで一定です。出力間隔が長いと、短いパルスや衝突時のピークが記録点の間に収まって波形に現れないことがあります。

例えば基準周期 1 ms、制御周期 5 ms、出力間隔 2.5 ms、終了時刻 8 ms に設定すると、記録時刻は 0、2.5、5、7.5、8 ms です。2.5 ms では時刻 0 の Write 値、5 ms 以降は 5 ms に書き込んだ値を記録します。

## Numba で数値計算を高速化する

キャンバスの空白をクリックし、**プロパティ → シミュレーション設定 → シミュレーションモード** で **アクセラレータ（Numba）** を選びます。通常の計算に戻すには **ノーマル** を選びます。モードはプロジェクトごとに保存され、ステップ方式やソルバーを切り替えても維持されます。

エディターの **実行** とコマンドでの `python run.py` は、起動時に `diagram.json` の `settings.simulation_mode` を読み取ります。`run.py` は数値計算モジュールを読み込む前に、実行プロセスの環境変数 `PYTHON_MODELICA_NUMBA` を設定します。アクセラレータ（`"numba"`）では `1`、ノーマル（`"normal"` または省略）では `0` です。サーバーの再起動や環境変数の手動設定は不要です。

アクセラレータでは次の計算に Numba を使います。コンパイルした数値関数は `nogil=True` で実行中に Python の GIL を解放します。

- **生成した数値式**　電気・三相交流・熱・機械などの状態の時間微分、ドメイン間の受け渡し、むだ時間への入力、出力変数の計算を関数ごとにコンパイルします。例えばマルチコプターでは、4 基の BLDC の電流や回転運動の式と、プロペラ力ブロックを介して受け渡す量の計算が対象です。Controller の Write で変えたパラメータは呼び出しごとに渡します。
- **マルチボディの座標変換**　回転行列、クオータニオンの積、フレームの並進を計算します。
- **剛体の運動方程式**　生成されたボディごとの力とモーメントの式を評価し、座標変換を行って質量行列と右辺に加算します。ワールドに固定された剛体の慣性は加算しません。
- **ジョイントの運動**　ワールドに固定した基点から回転ジョイント、固定並進、固定回転だけをたどる機構では、各フレームの位置・姿勢や速度の計算をまとめて実行します。自由に動く基点やほかの種類のジョイントを含む場合は、ジョイントごとに計算します。
- **閉ループ機構**　ループを閉じるフレーム間の相対運動と、拘束条件に使うヤコビアンや加速度の項を計算します。
- **接触判定**　直方体の投影が相手の直方体の一面に収まる場合、8 頂点と面の距離をまとめて求めます。球や楕円体が直方体から確実に離れている場合は、接触力だけを求めるときに詳細判定を省きます。結果の記録時には距離も計算します。

生成した式が四則演算・べき乗・対応する数学関数などで構成される場合にコンパイルします。専用の非線形ソルバーや配列を使う条件分岐などを含む関数では Python と NumPy の式を使います。SymPy による方程式の導出、Controller の制御コード、結果ファイルの圧縮は対象外です。

ローカルの Python 環境でアクセラレータを使用するには、実行環境に `python -m pip install numba` で Numba をインストールしてください。Docker イメージと Windows 版のビルドには Numba が含まれます。

初回実行にはコンパイル時間がかかります。次の実行からは同じ計算にディスク上のキャッシュを再利用できます。ボディの質量などを変更して計算コードが再生成されると、ボディの力とモーメントの式も再コンパイルされます。短時間のシミュレーションでは、読み込みやコンパイルにかかる時間が計算時間の短縮分を上回る場合があります。

## 数値計算用の Python ファイルを生成する

プロジェクトを保存すると、`diagram.json`、`diagram_to_sympy_physical.py`、`run.py` が作られます。昇圧コンバータでは Read と Write を設定しているため、初回保存時に `diagram.json` の `controller_code` を組み込んだ `controller.py` も生成されます。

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

電気・熱・等温液体・熱液体・二相流体・並進運動・回転運動では、[`DiagramToSympyPhysical.generate()`](physical-equations.md#実行例) が返す微分代数方程式と補助式を NumPy の計算式に変換します。マルチボディでは[フレームの接続から組み立てる運動方程式](physical-equations.md#マルチボディのフレーム)を使います。マルチボディを含むモデルでは `generate_multibody()` で各部品の式を確認できます。

`sympy_physical_simulator.py` には、モデルごとの数値式、変数名、物理パラメータ、状態変数の初期値、時間刻みまたは基準周期、出力間隔、終了時刻、積分法の設定が入ります。

数値モデルの生成時に [`diagram.json` の `settings.solver`](diagram-format.md#シミュレーション設定) から積分法が決まります。積分法や許容誤差を変更するには、エディターで設定を保存して再生成します。

## 独立した計算の並列実行

[DCモータと機械のインターフェースに遅れを設定](../guides/mechanics.md#ドメイン間の駆動に遅れを設定する)すると、計算を分割できる部分では、`time_step` ごとに信号を受け渡します。

- DCモータの電流と機械側の状態を別々に積分できる場合は、各グループの微分式を生成します。
- 機械とマルチボディをつなぐ全インターフェースに遅れがある場合、機構を独立に積分します。遅れなしの接続が残る場合、その接続に必要な値を積分の各段で同時に求めます。

既定は逐次実行です。並列実行では、呼び出し元のスレッドと最大 8 本のワーカースレッドが同じプロセスのメモリを共有します。実際の並列度は同時に計算できるグループ数によって決まります。環境変数 `PYTHON_MODELICA_PARALLEL=1` を設定してエディターを起動するか、次のようにプロジェクトを実行すると、独立した計算を複数のスレッドに割り当てます。

```sh
PYTHON_MODELICA_PARALLEL=1 python work/my_model/run.py
```

独立した複数の計算が同じ時刻に必要な場合だけワーカーを使い、全グループの結果がそろってから状態を反映します。時間刻みが 200 µs、マルチボディの周期が 2 ms の[マルチコプター](../guides/multibody.md#制御周期とフィードバック)では、10 ステップに 1 回だけ待ち合わせます。途中の 9 ステップでもモーターの制御、むだ時間の更新、トルクの積算は続けます。互いに整数倍でない周期では更新時刻が重なったときに並列実行します。終了時には各グループの残り時間を計算します。

小規模モデルではスレッドの待ち合わせによって計算時間が増える場合があります。速度を比較するときは同じモデル・同じ遅れの設定で環境変数だけを切り替えてください。遅れは物理応答を変えるため、モデルに必要な値を設定してください。時間刻みや基準周期を変えて精度を比較するときは、制御周期やむだ時間が秒単位で同じになるように合わせます。

## 生成したモデルを1ステップずつ実行する

生成された `SympyPhysicalSimulator` は、[共通クラス `PhysicalSimulator`](../../src/python_modelica/simulations/simulator.py) の `step()` を継承します。機械とマルチボディを遅れなしのインターフェースでつなぐ場合、[`CoupledMotion.step()`](../../src/python_modelica/simulations/interfaces.py) が両側の運動を[同時に積分](physical-equations.md#機械とマルチボディの連成)します。独立したマルチボディモデルでは [`MultibodySystem.step()`](../../src/python_modelica/simulations/multibody.py) が機構の運動を計算します。

Read または Write を設定した場合は、プロジェクトに保存した [`controller.py`](../guides/controller.md) も使います。`SympyPhysicalSimulator()` の初期化時に時刻 0 の制御を行い、以降は `step()` が制御時刻に到達したときに呼び出します。`run.py` やブラウザからの実行でも同じ順序です。

生成済みのモデルの実行には **Python 標準ライブラリ、NumPy、リポジトリの共通コード** が必要です。可変ステップには SciPy も使います。次のコマンドで終了時刻まで計算し、最終値を表示できます。全時刻の結果をファイルに保存するには [`run.py`](#runpy-で実行する) を使います。

```sh
python work/my_elec/sympy_physical_simulator.py
```

生成ファイルにはリポジトリへのパスが設定されています。移動して参照先が変わる場合は、`src/` の親にあたるリポジトリのルートを Python のモジュール検索パス（`PYTHONPATH` など）に含めてください。プロジェクトごと移動した場合は、新しい場所を指定して[数値モデルを再生成](#数値計算用の-python-ファイルを生成する)することもできます。

同じフォルダの別の Python ファイルから、次のように1ステップずつ計算できます。出力抵抗の電圧 `R1_v` と、パルス生成器への指令 `Pulse1_duty` とゲート電圧 `Pulse1_v` を表示します。

```python
from sympy_physical_simulator import SympyPhysicalSimulator

sim = SympyPhysicalSimulator()
print(sim.time, sim.R1_v, sim.Pulse1_duty, sim.Pulse1_v)  # 時刻 0 の値
while sim.step():
    print(sim.time, sim.R1_v, sim.Pulse1_duty, sim.Pulse1_v)
```

| メンバー | 内容 |
| --- | --- |
| `time`、`time_step`、`end_time` | 現在時刻、時間刻み（可変では基準周期）、終了時刻（秒）。初期設定は保存した値で、`SympyPhysicalSimulator(end_time=0.01)` のように指定することもできます。 |
| `output_interval` | 可変ステップで[結果を記録](#結果の記録)する間隔（秒）。省略時は `time_step` ごとに記録します。 |
| `C1_v`、`R1_i`、`Mass1_T`、`Rheat1_Q_flow` など | 部品の電圧・電流、温度または温度差・熱流量。初期化時と各ステップの終了時に拘束条件を満たす値に更新されます。 |
| `Body1_x`、`Body1_q`、`Prismatic1_s`、`Revolute1_phi` など | [マルチボディ](diagram-format.md#マルチボディ)のボディの位置・姿勢・速度・角速度とジョイントの運動。 |
| `Contact_gap`、`Contact_fn`、`Contact_ft` | [球の落下と反発](../guides/multibody.md#球を床に落とす)の接触力ブロックの最小隙間 [m]、法線力 [N]、接線力の大きさ [N]。 |
| `Contact_fx`、`Contact_fy`、`Contact_fz` | 接触力ブロックの端子 A に作用する合力のワールド座標成分 [N]。 |
| `M1_s`、`M1_v`、`M1_f`、`J1_phi`、`J1_w`、`J1_tau` | 並進の位置・速度・力、回転の角度・角速度・トルク。 |
| `R1_R`、`C1_C`、`V1_V` など | 物理パラメータ。例えば `sim.R1_R = 80.0` とすると次のステップから抵抗値を変更できます。交流電圧源 `Vac1` の振幅は `Vac1_V`、周波数は `Vac1_f`、位相は `Vac1_phase` [rad] です。 |
| `variable_names` | 各時刻で記録する物理変数と Write 対象パラメータの名前の一覧。値は `getattr(sim, name)` で参照できます。 |
| `step()` | `time_step` だけ進むと `True` を返します。可変ステップでは出力間隔にかかわらず、この間に複数回積分することがあります。最後の区間は終了時刻に合わせ、以後は値を変えずに `False` を返します。 |

`sim.Body1_q` と `sim.Spherical1_q` はそれぞれボディのワールド姿勢と球面ジョイントの相対姿勢を表す `Quaternion(w, x, y, z)` です。`variable_names` と `result.npz` では、例えば `Body1_q` を `Body1_qw`、`Body1_qx`、`Body1_qy`、`Body1_qz` の4列で記録します。

サブシステムを含む図では、`sim.components.LoadA.R1.R = 200.0` で `LoadA` 内の抵抗値を変更し、`sim.step()` の後に `sim.components.LoadA.R1.i` で電流を取得できます。`getattr(sim, "LoadA.R1_i")` でも同じ値が得られます。最上位の部品には `sim.R1_i` でアクセスできます。

昇圧コンバータの制御周期は時間刻みに追従します。例の制御コードは 50 µs ごとに呼ばれる前提で積分項を更新します。PWM の周波数はパルス生成器の `f` で設定します。制御周期を変えるときは、`Controller.step()` 内の `dt` も同じ秒数に合わせてください。

回路の接続や積分法、むだ時間 `delaySteps` や時定数 `timeConstant` を変更した場合、抵抗値を 0 Ω にするなど方程式の解き方が変わる場合は、エディターで変更を保存して再生成してください。生成ファイル内の手書きの変更は再生成時に上書きされます。

マルチボディでは、各 `step()` の開始時に力源 `WorldForce` とトルク源 `WorldTorque` の値を読み取り、同じステップの間は保持します。ボディの質量や慣性テンソル、ジョイントの軸などを変更するときは、設定を保存して数値モデルを再生成してください。

## run.py で実行する

プロジェクトを保存すると、`diagram.json` と同じフォルダに `run.py` が生成されます。リポジトリのルートから `my_elec` を実行する例です。

```sh
python work/my_elec/run.py
```

プロジェクトフォルダ内からは `python run.py` で実行できます。`run.py` は自身のあるフォルダを [`simulations/runner.py`](../../src/python_modelica/simulations/runner.py) に渡します。ブラウザの **実行** も同じ処理を通ります。コマンドでの実行時は Flask サーバーを起動する必要はありません。

`runner` は `sympy_physical_simulator.py` がないとき、または `diagram.json` のモデル情報や `diagram_to_sympy_physical.py` が変わったときに数値モデルを自動生成します。[機構ビューアの視点](diagram-format.md#機構ビューアの視点)だけを変更した場合は、生成済みの数値式を再利用します。計算結果は `result.npz` に保存します。コマンドで実行すると、終了時刻と点数に加えて、過渡解析では各変数の最終値、[フェーザ解析](#フェーザ解析の結果)では各変数の振幅と位相 [°] を表示します。

[ライブラリ](diagram-format.md#サブシステムとポート)を参照するプロジェクトでは、参照先の `diagram.json` の変更も自動生成の対象です。数値モデルの生成時に、展開した図から物理式を一時生成するため、保存済みの `diagram_to_sympy_physical.py` に加えた手編集は反映されません。JSON を直接編集して Controller の入出力を変えた場合は、実行前にエディターでプロジェクトを開いて保存し、`controller.py` を更新してください。

内部の部品の計算結果にはサブシステム名が付きます。例えば可視化画面での `LoadA.R1.i` は、Python では `result.variables["LoadA.R1_i"]`、`result.npz` ではキー `LoadA.R1_i` に対応します。可視化には図の階層と一致する信号名が必要です。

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

プロジェクトを移動してリポジトリへの参照先が変わったときは、エディターで保存し直してください。保存のたびに `run.py` は上書きされるため、独自の処理は別のファイルに記述してください。

## 計算結果を読み込む

ブラウザの **実行**、コマンドでの `run.py` の実行、Python からの `run()` は、いずれもプロジェクトフォルダに `result.npz` を保存します。[可視化画面](../guides/viewer.md)で各ドメインの物理変数と、Write を設定したパラメータをグラフ表示できます。Python では時刻を `time`、各変数を `C1_v` のような変数名で取得できます。グラウンド `GND1` の電位と電流は `GND1_v`、`GND1_i`、熱質量 `Mass1` の温度と流入する熱流量は `Mass1_T`、`Mass1_Q_flow` です。

### 過渡解析の結果

各記録時刻の Write 対象パラメータには、その時刻までに最後に書き込まれた値を記録します。制御時刻と一致した場合は、その時刻の制御を反映した値です。時刻 0 と終了時刻を必ず含み、各配列の長さは `time` と同じです。Read だけを設定したパラメータや未指定のパラメータは記録しません。

キーには書き込み先のパラメータ名を使います。例えば直流電圧源 `V1` の `v` を Write に指定した場合、設定値 `V1_V` と端子電圧 `V1_v` が両方保存されます。直流電流源も同様に `I1_I` と `I1_i` を区別します。交流源の位相 `phase` は rad で記録します。

```python
import numpy as np

with np.load("work/my_elec/result.npz", allow_pickle=False) as data:
    print(data.files)
    time = data["time"]
    voltage = data["R1_v"]
    duty = data["Pulse1_duty"]
    print(len(time), time[-1])  # 2001 0.1
    for start, stop in [(0.04, 0.05), (0.09, 0.1)]:
        window = (start <= time) & (time < stop)
        print(f"{voltage[window].mean():.2f} V")  # 19.77 V、20.01 V
        print(f"{duty[window].mean():.0%}")  # 両区間とも 40%
```

PWM によって瞬時電圧が変動するため、40～50 ms と 90～100 ms の各区間で 10 ms（1.9 kHz の PWM で19周期）の平均を取ります。デューティー比の指令値には `Pulse1_duty`、実際のゲート電圧には `Pulse1_v` を使います。

次の計算に成功するとファイルが置き換わります。回路図を保存しただけの場合や、計算またはファイルの書き込みに失敗した場合は、直前に成功した結果が残ります。

### フェーザ解析の結果

[フェーザ解析](physical-equations.md#平衡三相のフェーザ解析)の `result.npz` は、電圧・電流を変数ごとに 1 個の複素数（`complex128` の 0 次元配列）で保存します。`frequency` は共通の周波数 [Hz] を表すスカラー、`time` は瞬時波形の表示時刻を表す 1 次元配列です。時間刻みや終了時刻を変えても、フェーザの値は変わりません。

例えば [IEEE 39 母線システム](../guides/editor.md#ieee-39-母線システム)を `work/ieee_39_bus` に保存して実行すると、次のように電源 `Gen31` の B 相電圧を確認できます。

```python
import numpy as np

with np.load("work/ieee_39_bus/result.npz", allow_pickle=False) as data:
    v = data["Gen31_vb"].item()
    f = data["frequency"].item()
    print(abs(v))                # 振幅 [V]  約 17639.6
    print(np.angle(v, deg=True))  # 位相 [°]  −120
    print(abs(v) / np.sqrt(2))   # 実効値 [V]  約 12473.1
    waveform = np.imag(v * np.exp(2j * np.pi * f * data["time"]))
```

## Python でソルバーを直接呼び出す

`SympyPhiscalSolver.solve()` は、方程式、計算条件、部品パラメータを引数にして計算します。`sympy_physical_simulator.py` を生成せずに Python 上で条件を変更して試せます。**直接呼び出しでは `controller.py` を読み込みません。** PI 制御を含めて計算する場合は [`runner.run()`](python-api.md#シミュレーションを実行する) を使ってください。

昇圧コンバータの例では、パルス生成器が `parameters.Pulse1.duty` の保存値 0.4 を全期間にわたって使います。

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
print(result.variables["R1_v"][-1])    # 終了時の出力電圧 [V]（約 20.40）
print(result.variables["R1_i"][:5])    # 最初の5点の抵抗電流 [A]
```

`solve()` を直接呼ぶ場合、ファイル保存は任意です。`result.save_npz("work/my_elec/fixed_duty.npz")` で制御付きの `result.npz` と分けて保存できます。

`parameters = model.parameters` としても同じ保存値から開始できます。プロジェクト名を変えた場合もこの書き方が使えます。

## Python で計算条件を変更する

直前のコードに続けて、デューティー比を固定したままキャパシタの初期電圧と抵抗値を変更し、同じ方程式で再計算します。

```python
parameters.C1.v = 0.25
parameters.R1.R = 100
settings = SimulationSettings(time_step=1e-6, end_time=0.001, solver="euler")
second = solver.solve(equations, settings, parameters)
print(second.variables["C1_v"][0])  # 0.25
```

- `settings` の各項目は[画面の設定](../guides/editor.md)と対応します。既定では時間刻み 0.001 秒、終了時刻 1 秒、4次ルンゲ・クッタ法（`rk4`）です。可変ステップの例は `SimulationSettings(solver="rk45", time_step=0.001, output_interval=0.0025, max_step=0.0001, rtol=1e-6, atol=1e-9)` です。
- 時刻 0 の独立した状態変数には各ブロックの[初期値](diagram-format.md#初期値)を使います。例えば `parameters.C1.v` はキャパシタ電圧、`parameters.L1.i` はインダクタ電流、`parameters.Mass1.T` は熱質量の温度です。並進質量の位置・速度は `parameters.M1.s` と `parameters.M1.v`、回転慣性の角度・角速度は `parameters.J1.phi` と `parameters.J1.w` で指定します。既定値は熱質量の温度が 293.15 K、ボディと球面ジョイントの `qw` が 1、ほかは 0 です。
- マルチボディの[閉ループ](physical-equations.md#閉ループ)では、初期化時と各計算ステップの終端で拘束条件に合わせて位置と速度を補正します。
- 熱出力付きの抵抗と半導体の `Q_flow`（例 `parameters.Rheat1.Q_flow`）はフィルタ出力の初期値です。発熱には時定数 `tau` [s] の一次遅れを適用した後、`delaySteps` ステップのむだ時間を適用します。それぞれ 0 を指定すると、その処理を省きます。むだ時間の単位は `time_step`（可変ステップでは基準周期）です。制御周期を変更してもステップ数は変わりません。
- 代数変数と補助変数は、時刻 0 でも回路の拘束条件に従います。例えば抵抗電流は両端電圧と抵抗値から決まります。並列のキャパシタでは、簡約後の微分項に残った電圧の初期値を共有します。

## 戻り値

`runner.run(project)` と `solve(equations, settings, parameters)` は `SimulationResult` データクラスを返します。

| フィールド | 内容 |
| --- | --- |
| `time` | 0 秒から終了時刻までの1次元 NumPy 配列。終了時刻が[記録間隔](#結果の記録)の整数倍でなければ最後の出力区間を短くします。終了時刻が 0 のときは初期値の1点です。 |
| `variables` | 変数名を指定すると、`time` と同じ長さの実数の 1 次元 NumPy 配列を取得できます。部品の電圧と電流は `R1_v`、`R1_i`、温度と熱流量は `Mass1_T`、`Mass1_Q_flow` などです。接続点の電位や温度には `u0`、`theta2` などの名前が付きます。フェーザ解析では参照時に瞬時波形を再構成します。 |
| `phasors` | フェーザ解析の変数名と複素数の対応を持つ辞書。例えば `result.phasors["Gen31_vb"]` は B 相電圧のフェーザです。過渡解析では `None` です。 |
| `frequency` | フェーザ解析の周波数 [Hz]。過渡解析では `None` です。 |

各配列の同じ添字が同じ時刻に対応します。`solve()` に `model.generate()` の戻り値をそのまま渡すと、補助式から復元した変数も取得できます。`dae, auxiliary = model.generate()` と分けて `dae` だけを渡した場合は、補助式からの復元を省きます。マルチボディの計算結果は、どちらの場合も `parameters` の部品とフレームの接続情報から求めます。

## 計算方法と適用範囲

[等温液体の接続点](physical-equations.md#等温液体端子)では、絞りの非線形特性が残る場合に SciPy を使って流量収支を解きます。

電気・熱・並進運動・回転運動では、[ソルバー](../../src/python_modelica/simulations/solver.py) が時間に関する1階微分と代数変数を陽的に求められる方程式を扱います。数値モデルの生成時は、保存時のパラメータで解の一意性を確認した後、パラメータを記号として残した式を導出します。SymPy の `cse` で共通部分式をまとめ、`NumPyPrinter` で微分項の右辺と補助式を Python コードに変換します。`solve()` を直接呼ぶ場合は、`lambdify` に `cse=True` を指定して NumPy 用の関数を作り、各記録時刻の代数変数と補助変数を求めます。直流回路などで微分項がない場合も、各時刻の値を配列で返します。

[三相マトリックスコンバータ](../guides/editor.md#三相マトリックスコンバータ)などでスイッチの組み合わせが多いときは、記号式の展開を抑えるために、電気回路の連立一次方程式を行列の形でコードに残します。生成したコードは積分の各段でその時点の導通状態を係数に反映し、`numpy.linalg.solve` で解きます。同じ段の電流、電圧、熱出力の計算にはこの解を共用します。

パルス生成器の出力が状態変数の変化に影響する場合、[パルスの切り替え時刻で積分区間を分割](../../src/python_modelica/simulations/pulse.py)します。各区間ではオン・オフを固定し、制御の呼び出しと結果の記録は設定した周期を保ちます。記録時刻の間に収まる短いパルスも積分に反映されます。波形で確認するには、固定ステップの時間刻みまたは可変ステップの出力間隔を短くしてください。

[三角波生成器](physical-equations.md#三角波生成器)の出力が状態変数の変化に影響する場合は、電圧が最大値または最小値に達して傾きが変わる時刻で積分区間を分けます。制御周期と記録間隔は変わりません。

交流波形の記録間隔は周期に対して十分に短くします。例えば 50 Hz の周期は 0.02 秒なので、記録間隔 0.0001 秒で 1 周期を 200 区間に分けられます。`Controller.step()` から[理想スイッチを切り替える](../guides/controller.md#スイッチと交流電源を制御する)場合は、切り替え後も回路の解が一意に決まる必要があります。例えば `Ron = 0` のスイッチを直流電圧源の両端に直結したまま閉じると、電圧源が短絡します。

[熱出力付きの抵抗や半導体](../guides/thermal.md#電気部品の発熱を熱回路に渡す)を含む場合、電気回路の電圧と電流から発熱を計算して熱回路の方程式に渡します。温度が一意に定まらない場合や、熱放射を含む非線形の連立方程式を陽的に解けない場合は、積分前に `NonExplicitSystemError` が発生します。

[理想ダイオード](physical-equations.md#部品式)（`IdealDiode`）では、電流 [A] と逆電圧 [V] の数値を $x, y$ とし、合計 $d=x+y$ を使って線形式を解きます。$x=ad+b$、$y=cd-b$（$a,c\ge 0$、$a+c=1$）の形にできるとき、[`ideal_diode_gap()`](../../src/python_modelica/blocks/diode.py) が $\min(x,y)=0$ を満たす $d$ を求めます。

[LLC共振コンバータ](../guides/editor.md#llc共振コンバータ)の整流ダイオードのように、2 個の理想ダイオードが互いに逆向きの電圧変化を受ける場合は、[`ideal_diode_pair()`](../../src/python_modelica/blocks/diode.py) が両方の相補条件を同時に解きます。逆電圧を $y_1=a(d_1-d_2)+b_1$、$y_2=a(d_2-d_1)+b_2$ と表せる組が対象です。逆電圧の和 $s=b_1+b_2$ は導通状態に依存しません。両方がオフのときは $d_i=y_i$ なので $(1-2a)y_1=b_1-as$ となります。どちらかの逆電圧が負になる場合は、その素子を導通させて逆電圧を 0 にし、もう一方に $s$ をかけます。積分中に電流や電圧が一意に決まらなくなったり、相補条件を満たせなくなったりすると計算を停止します。

[ダイオード](physical-equations.md#部品式)（`Diode`）は、電圧が既知の場合と、電圧を独立に逆算できる場合に対応します。後者では $f(z)+kz=b$（$k\ge 0$）の形に整理し、直線領域では一次式を使います。指数領域では、生成したモデルが [`blocks/diode.py`](../../src/python_modelica/blocks/diode.py) の対数変換とニュートン法を使います。`solve()` を直接呼ぶ場合は [`blocks/diode_symbolic.py`](../../src/python_modelica/blocks/diode_symbolic.py) を通じて SciPy の `wrightomega` を使います。

[ツェナーダイオード](physical-equations.md#ツェナーダイオード)の端子電圧が既知なら、その電圧に対応する区間の式から電流を計算します。端子電圧が未知なら、順方向導通、漏れ電流、逆方向降伏の各区間の条件を確認しながら、回路の電圧と電流を連立して求めます。

[サイリスタ](physical-equations.md#サイリスタ)のアノードやゲートの電圧が未知のときは、積分の各段で [`semiconductor_gaps()`](../../src/python_modelica/blocks/igbt.py) が回路の電圧と電流を連立して求めます。内部制御電圧 `vControl` をその段の値に固定し、ゲート特性の区間や逆方向降伏域の接線を更新して反復します。確定した電圧と電流から `vControl` の時間微分を求めます。

サイリスタの既定値はターンオン時間 `TON` が 1 µs、ターンオフ時間 `TOFF` が 15 µs です。固定ステップの 4 次ルンゲクッタ法では、まず時間刻みを **1 µs（0.000001 秒）** に設定し、さらに半分にして点弧・消弧時の電流波形を比較してください。回路の時定数が短い場合は、より細かい時間刻みが必要です。

グラウンドが未接続で[接続点の電位が一意に決まらない回路](physical-equations.md#端子と接続条件)は、SymPy の `linsolve` で解に自由変数が残るため、積分前に `NonExplicitSystemError` が発生します。電流の分担が一意に決まらない並列電圧源、矛盾する拘束条件、ダイオードの拘束を上記の形式で解けない回路などでも同じ例外が発生します。

回路の変化に対して時間刻みが大きいと計算が不安定になるため、固定ステップでは時間刻みを半分にした結果と比較すると精度を確認できます。可変ステップでは最大ステップサイズや許容誤差を小さくして比較します。
