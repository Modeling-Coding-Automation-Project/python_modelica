# 開発とテスト

[ドキュメント一覧](../README.md) · [環境構築と起動](../guides/getting-started.md)

すべてのコマンドはリポジトリのルートから実行します。

## ソースコードの構成

回路の部品と接続条件は [`src/python_modelica/blocks/`](../../src/python_modelica/blocks/)、方程式からの数値計算と結果の入出力は [`src/python_modelica/simulations/`](../../src/python_modelica/simulations/) にあります。以下の表では両パッケージの共通部分 `src/python_modelica/` を省略しています。

### 部品とシミュレーション

| 場所 | 内容 |
| --- | --- |
| [blocks/electrical.py](../../src/python_modelica/blocks/electrical.py) | 物理部品のカタログ、端子の接続可否・パラメータ・初期値と回路図の検証 |
| [blocks/physical.py](../../src/python_modelica/blocks/physical.py) | 配線から接続点を特定し、[方程式の導出用テンプレート](../../src/python_modelica/templates/diagram_to_sympy_physical.py.jinja)からプロジェクトの `diagram_to_sympy_physical.py` を生成 |
| [blocks/thermal_liquid.py](../../src/python_modelica/blocks/thermal_liquid.py) | 熱液体の部品定義、合流点での混合と流向に応じた温度の計算 |
| [blocks/two_phase.py](../../src/python_modelica/blocks/two_phase.py)、[two_phase_network.py.jinja](../../src/python_modelica/templates/two_phase_network.py.jinja) | 二相流体の部品定義と容器内の質量・エネルギー収支 |
| [blocks/two_phase_flow.py](../../src/python_modelica/blocks/two_phase_flow.py)、[blocks/water.py](../../src/python_modelica/blocks/water.py) | 圧力・質量流量・合流点の混合と水の気液平衡 |
| [blocks/refrigerants.py](../../src/python_modelica/blocks/refrigerants.py)、[blocks/refrigerant_data/](../../src/python_modelica/blocks/refrigerant_data/) | [二相流体の作動流体](../guides/two-phase-fluid.md#作動流体の選択)の選択、冷媒の物性表と補間 |
| [thermal_liquid_network.py.jinja](../../src/python_modelica/templates/thermal_liquid_network.py.jinja) | 熱液体の圧力と流量の接続条件、熱輸送、熱端子との連成 |
| [blocks/liquid.py](../../src/python_modelica/blocks/liquid.py) | 等温液体の部品定義、端子、初期値、測定信号とパラメータの検証 |
| [liquid_network.py.jinja](../../src/python_modelica/templates/liquid_network.py.jinja) | 等温液体の部品式、圧力と流量の接続条件、機械端子との連成 |
| [blocks/liquid_symbolic.py](../../src/python_modelica/blocks/liquid_symbolic.py)・[blocks/liquid_flow.py](../../src/python_modelica/blocks/liquid_flow.py) | 非線形な流量特性の抽出、管路の摩擦、絞りの流量計算と接続点の流量収支 |
| [blocks/diode.py](../../src/python_modelica/blocks/diode.py) | ダイオードの指数特性、直線近似と逆算に使う数値処理 |
| [blocks/diode_symbolic.py](../../src/python_modelica/blocks/diode_symbolic.py) | ダイオードの SymPy 式の識別と配列計算用の関数 |
| [blocks/radiation_symbolic.py](../../src/python_modelica/blocks/radiation_symbolic.py)・[radiation.py](../../src/python_modelica/blocks/radiation.py) | 放射を含む熱収支から温度の式を抽出し、非負の絶対温度を求める処理 |
| [blocks/mechanics.py](../../src/python_modelica/blocks/mechanics.py) | 並進運動・回転運動の独立な座標の選択と各端子の運動の対応付け |
| [blocks/multibody.py](../../src/python_modelica/blocks/multibody.py) | 3 次元のフレームを使う部品の定義、慣性テンソル・軸方向・姿勢の検証 |
| [simulations/multibody.py](../../src/python_modelica/simulations/multibody.py) | 全域木の選択、閉路の組立、拘束と運動方程式の同時求解、位置・速度の補正 |
| [simulations/spatial_symbolic.py](../../src/python_modelica/simulations/spatial_symbolic.py) | Newton–Euler 方程式とジョイントの拘束式の導出、NumPy 用の式生成 |
| [simulations/spatial.py](../../src/python_modelica/simulations/spatial.py)・[joints.py](../../src/python_modelica/simulations/joints.py) | フレームの相対運動とヤコビ行列、各ジョイントの運動と測定 |
| [simulations/contact.py](../../src/python_modelica/simulations/contact.py) | 接触するボディと平面の特定、法線力と摩擦力、接触時の刻み制限 |
| [simulations/contact_geometry.py](../../src/python_modelica/simulations/contact_geometry.py) | ボディの形状と寸法から接触点、法線、符号付き隙間を計算 |
| [simulations/settings.py](../../src/python_modelica/simulations/settings.py) | 時間刻み・基準周期、出力間隔、終了時刻、積分法、最大ステップサイズと許容誤差、制御周期、重力加速度、作動流体の設定と検証 |
| [simulations/pulse.py](../../src/python_modelica/simulations/pulse.py) | パルス生成器、三角波生成器、コンパレータの内蔵波形と、電圧の切り替わりや折り返しに合わせた積分区間の分割 |
| [simulations/controller.py](../../src/python_modelica/simulations/controller.py) | Read・Write の順序と変数の対応、制御時刻での呼び出し、書き込み値の検証 |
| [controller_codegen.py](../../src/python_modelica/controller_codegen.py) | [controller.py の初期生成](../../src/python_modelica/templates/controller.py.jinja)とユーザー処理を保持した引数・戻り値の更新 |
| [simulations/solver.py](../../src/python_modelica/simulations/solver.py) | 解の一意性の判定、微分項の分離、NumPy の計算式への変換、[数値モデルの生成](../../src/python_modelica/templates/sympy_physical_simulator.py.jinja) |
| [simulations/cpp.py](../../src/python_modelica/simulations/cpp.py)・[cpp_networks.py](../../src/python_modelica/simulations/cpp_networks.py) | 行列の寸法と非ゼロになり得る要素の判定、`numpy_deploy.py` による行列型の生成、C++ 関数の定義 |
| [simulations/cpp_rk4.py](../../src/python_modelica/simulations/cpp_rk4.py)・[cpp_rk4.hpp](../../src/python_modelica/simulations/cpp_rk4.hpp) | SymPy の式から各段の計算を生成し、固定ステップの RK4 の4段と状態更新を C++ で一括実行 |
| [simulations/cpp_adaptive.hpp](../../src/python_modelica/simulations/cpp_adaptive.hpp)・[cpp_rk45.hpp](../../src/python_modelica/simulations/cpp_rk45.hpp)・[cpp_radau.hpp](../../src/python_modelica/simulations/cpp_radau.hpp) | 状態ベクトルと時間微分を求める関数を受け取り、可変ステップでの積分、誤差判定、記録時刻への補間を C++ で実行 |
| [simulations/motion_sparsity.py](../../src/python_modelica/simulations/motion_sparsity.py)・[cpp_radau_plan.hpp](../../src/python_modelica/simulations/cpp_radau_plan.hpp)・[cpp_sparse_lu.hpp](../../src/python_modelica/simulations/cpp_sparse_lu.hpp) | Radau の機構の依存関係解析、ヤコビ行列の列の彩色、実数・複素数の疎 LU 分解 |
| [simulations/cpp_matrix.hpp](../../src/python_modelica/simulations/cpp_matrix.hpp)・[cpp_build.py](../../src/python_modelica/simulations/cpp_build.py) | NumPy 配列と C++ 行列の変換、LU 分解による求解、pybind11 [拡張モジュールのビルドと再利用](../reference/simulation.md#初回のビルドと再利用) |
| [simulations/simulator.py](../../src/python_modelica/simulations/simulator.py) | 生成したモデルに共通の初期化、時刻管理、`step()`、固定・可変ステップの積分 |
| [simulations/sampling.py](../../src/python_modelica/simulations/sampling.py) | 可変ステップの補間式から記録時刻の状態量を求め、制御や遅延の履歴を進めずに出力値を計算 |
| [simulations/runner.py](../../src/python_modelica/simulations/runner.py) | プロジェクトの [run.py](../../src/python_modelica/templates/run.py.jinja) から呼ぶ処理。数値モデルの更新判定、各時刻の値の記録、NPZ 保存、実行結果の表示 |
| [simulations/signals.py](../../src/python_modelica/simulations/signals.py) | 結果ファイルと波形画面で共有する[記録対象](../reference/simulation.md#計算結果を読み込む)と単位 |
| [simulations/progress.py](../../src/python_modelica/simulations/progress.py) | 計算済みのステップ数と全ステップ数を Python の子プロセスから Flask に渡す処理 |
| [simulations/results.py](../../src/python_modelica/simulations/results.py) | 可視化画面専用の読み取り API。プロジェクトの検索、NPZ の検証と変数の取り出し |
| [codegen.py](../../src/python_modelica/codegen.py) | Jinja テンプレートからの Python コード生成と構文チェック。[リポジトリへのパス](../../src/python_modelica/templates/project_path.py.jinja)を実行用のファイルに設定 |
| [validation.py](../../src/python_modelica/validation.py) | 回路図とシミュレーション設定で共通の必須項目と数値の検証 |

数値モデル `sympy_physical_simulator.py` にはモデルごとの式、変数、物理パラメータ、初期値、計算条件が入ります。生成クラスが継承する `PhysicalSimulator.step()` が `time_step`（固定では時間刻み、可変では基準周期）ずつ計算を進めます。可変ステップの[出力間隔](../reference/simulation.md#結果の記録)は `output_interval` で指定します。マルチボディを含む場合は `MultibodySystem.step()` が剛体の運動を計算します。[数値モデルの再生成と実行の手順](../reference/simulation.md#runpy-で実行する)も参照してください。

コマンドラインから数値モデルを生成するには [src/solve_sympy_physical.py](../../src/solve_sympy_physical.py) を使います。Python コードから数値計算を行う場合は [simulations パッケージを直接利用](../reference/python-api.md#シミュレーションを実行する)します。

### エディターと可視化画面

| 場所 | 内容 |
| --- | --- |
| [app.py](../../src/python_modelica/app.py) | Flask アプリの初期化、TypeScript のビルド、起動オプション |
| [projects.py](../../src/python_modelica/projects.py) | プロジェクトの保存・復元と HTTP API |
| [mechanism.py](../../src/python_modelica/mechanism.py) | 機構ビューア用のプロジェクト一覧、初期姿勢・接触形状・計算結果の配信 |
| [mechanism.ts](../../src/python_modelica/frontend/mechanism.ts)・[mechanism-scene.ts](../../src/python_modelica/frontend/mechanism-scene.ts)・[mechanism-render.ts](../../src/python_modelica/frontend/mechanism-render.ts) | 機構ビューアの操作、位置と姿勢の補間、カメラと 3D 描画 |
| [mechanism-parts.ts](../../src/python_modelica/frontend/mechanism-parts.ts)・[mechanism-markers.ts](../../src/python_modelica/frontend/mechanism-markers.ts)・[mechanism-vectors.ts](../../src/python_modelica/frontend/mechanism-vectors.ts) | パーツの複数選択、ワールド座標の表示、ジョイントの座標軸と力・トルクの投影 |
| [mechanism-video.ts](../../src/python_modelica/frontend/mechanism-video.ts)・[mechanism-capture.ts](../../src/python_modelica/frontend/mechanism-capture.ts)・[mechanism_video.py](../../src/python_modelica/mechanism_video.py) | 機構ビューアの動画設定、描画レイヤーの合成、MP4・AVI の生成 |
| [subsystem-tree.ts](../../src/python_modelica/frontend/subsystem-tree.ts) | 機構ビューアと波形表示で、階層名を含むブロック名からサブシステムのツリーを構築 |
| [results.ts](../../src/python_modelica/frontend/results.ts) | 波形の分割受信、再試行と再利用 |
| [plot-samples.ts](../../src/python_modelica/frontend/plot-samples.ts) | 大きな波形の表示範囲に応じた描画点の選択 |
| [viewer.ts](../../src/python_modelica/frontend/viewer.ts)・[charts.ts](../../src/python_modelica/frontend/charts.ts) | 変数選択、結果の更新、Plotly によるグラフ表示と計測 |
| [editor.py](../../src/python_modelica/editor.py) | Python からブラウザへの表示コマンドの配信、プロジェクトの問い合わせと実行完了の通知 |
| [examples.ts](../../src/python_modelica/frontend/examples.ts) | [例の回路図](../../src/python_modelica/examples/)と[機構ビューアの画像](../../src/python_modelica/static/examples/)を使い、例のカードを分野ごとに表示 |
| [frontend/](../../src/python_modelica/frontend/) | TypeScript による作図、入力、ファイル操作 |
| [templates/](../../src/python_modelica/templates/)・[static/](../../src/python_modelica/static/) | 画面の HTML、スタイル、アイコン |
| [tests/](../../tests/) | [機能別のテストと共通処理](#テスト) |

### Example のブロック図とサムネイル

単一ファイルの例は `src/python_modelica/examples/<例名>.json` に置きます。ライブラリを使う例は [三相電圧形インバータ](../../src/python_modelica/examples/three_phase_inverter/) のように `examples/<例名>/diagram.json` と、そこから参照する各ライブラリの `diagram.json` を相対パスのまま配置します。エディターが参照を展開し、プロジェクト保存時に各ライブラリを保存先に書き出します。

機構ビューアの 3D 表示部分を撮影し、例の JSON と同じファイル名で `src/python_modelica/static/examples/` に PNG 画像を置きます。例えば `four_bar.json` には `four_bar.png` を使います。画像の表示領域は約 16 対 9 です。画面幅によって周囲が少し切れるため、機構の端に余白を残して撮影します。

エディターの起動時に同名の PNG があるかを確認し、画像がない例ではブロック図を描画します。機構の形状を変更したときは画像も撮り直します。

### ライブラリの分類と順序

エディターは [`CATALOG`、`PORT`、`SUBSYSTEM`](../../src/python_modelica/blocks/electrical.py) の `modelicaClass` と並び順を使って、[`panels.ts`](../../src/python_modelica/frontend/panels.ts) でライブラリのツリーを組み立てます。例えば `Modelica.Electrical.Analog.Basic.IdealClosingSwitch` は **Electrical → Analog → Basic** に、`Modelica.Electrical.Analog.Circuits.Comparator` は **Electrical → Analog → Circuits** に表示されます。

マルチボディの部品は [`multibody.components()`](../../src/python_modelica/blocks/multibody.py)、等温液体の部品は [`liquid.components()`](../../src/python_modelica/blocks/liquid.py)、熱液体の部品は [`thermal_liquid.components()`](../../src/python_modelica/blocks/thermal_liquid.py)、二相流体の部品は [`two_phase.components()`](../../src/python_modelica/blocks/two_phase.py) で定義し、`CATALOG` に含めます。サブシステムの端子を表す `PORT` は [`app.py`](../../src/python_modelica/app.py) が表示用の一覧に加えます。カテゴリ、部品、パラメータの表示名は [`editor.json`](../../src/python_modelica/locales/editor.json)、エディターと可視化画面で使う図記号は [`symbols.ts`](../../src/python_modelica/frontend/symbols.ts) と [`liquid-symbols.ts`](../../src/python_modelica/frontend/liquid-symbols.ts) にあります。

### 冷媒の物性表の更新

冷媒の物性表を再生成する場合は CoolProp 8.1.0 をインストールし、[流体定義](../../appendix/CoolProp/dev/fluids/)を用意して `python bin/generate_refrigerants.py` を実行します。[生成スクリプト](../../bin/generate_refrigerants.py)は冷媒ごとの物性表、既定値をまとめた `catalog.json`、ライセンスを `src/python_modelica/blocks/refrigerant_data/` に出力します。通常のシミュレーションには同梱の表を使います。

同梱した表の生成には CoolProp のコミット `e965eb08983991dc7c35515c43b9b594508bffec` に含まれる流体定義を使用しています。`catalog.json` の `source` は `dev/fluids` 内のファイルの拡張子を除いた名前です。圧力の単位は Pa、温度は K、モル質量は kg/mol です。

各冷媒の JSON ファイルは圧力順に並べた `[圧力, 液相, 蒸気相]` の配列です。各相の先頭は飽和温度、続く 33 点は比エンタルピー [J/kg] と比体積 [m³/kg] の組です。点の番号を $i=0,\ldots,32$ として、飽和温度から温度限界までの差に $(i/32)^2$ を掛けて飽和温度に加えます。液相の温度限界には `minT`、蒸気相には `maxT` を使います。

### ブロックリファレンスの更新

ブロックを追加するときは、[signals.py](../../src/python_modelica/simulations/signals.py) の `_port_units` で端子やマルチボディの運動に対応する量を、`_internal_units` でブロックの物理計算に使う中間物理量を確認します。`GET /api/results/data` は中間物理量の信号に `internal: true` を付けます。Write 対象のパラメータは回路図の Controller 設定から追加されます。

[ブロック一覧](../reference/blocks.md)と各ブロックの仕様表は [bin/block_reference.py](../../bin/block_reference.py) で更新します。新しいブロックは `modelicaClass` から先頭の `Modelica.` を除き、分類をディレクトリに、型名をファイル名にします。例えば `Modelica.TwoPhaseFluid.Basic.TPValve` のページは [blocks/TwoPhaseFluid/Basic/TPValve.md](../reference/blocks/TwoPhaseFluid/Basic/TPValve.md) です。

1. 新規ページに見出し `## 内部の物理方程式` を作り、式と仮定、符号、適用範囲を書きます。既存ページの式を変更する場合も、この見出し以降を編集します。
2. リポジトリ直下で `python bin/block_reference.py` を実行します。物理方程式の記述を保持し、一覧、端子、パラメータ、記録変数などを更新します。
3. `python bin/block_reference.py --check` で未作成・余分なページ、物理方程式の未記入、一覧・仕様表の更新漏れを検出します。

## 表示文言とエラーメッセージ

文言は [locales/](../../src/python_modelica/locales/) に集約しています。各キーに `ja` と `en` の両方を用意し、値を埋め込むときは両言語で同じ名前のプレースホルダーを使います。

| ファイル | 用途 |
| --- | --- |
| `ui.json` | 各画面の見出し、ツールチップ、アクセシビリティ用ラベル |
| `editor.json` | 部品、パラメータ、プロジェクト操作、入力チェック |
| `viewer.json` | 変数、グラフ、計測、書き出し |
| `mechanism.json` | 機構ビューア、カメラと再生の操作 |
| `server.json` | Python 側の検証、保存、計算、結果取得 |
| `app.json`・`launcher.json` | Flask 共通の応答、デスクトップのダイアログ、Windows 起動処理 |

Python では [i18n.py](../../src/python_modelica/i18n.py) の `tr()`、TypeScript では [i18n.ts](../../src/python_modelica/frontend/i18n.ts) の `t()` でキーを参照します。HTML 内の固定ラベルには [language.html](../../src/python_modelica/templates/language.html) の `label()`、`attr()`、`tip()` を使います。動的に生成した要素には `data-i18n` や `data-i18n-title` を指定できます。数値を含む表示やグラフは `onLanguageChange()` で更新します。

同じホストで動くエディター、可視化画面、機構ビューア、Flask は表示言語の `pm_language` と配色の `pm_theme` を Cookie で共有します。Flask はリクエストごとに言語と配色を設定し、シミュレーションの子プロセスには言語を `PYTHON_MODELICA_LANG` で渡します。配色の変更時に再描画が必要な要素は [theme.ts](../../src/python_modelica/frontend/theme.ts) の `onThemeChange()` で更新します。設定は `diagram.json` に含めません。Windows 版は表示言語と配色を Qt のユーザー設定に保存します。

## エディターと可視化画面の通信

`run_python_modelica.py` で 3 つの Flask アプリが起動し、エディター、波形の可視化画面、機構ビューアは同じプロセス内で `EditorBridge` を共有します。各タブは自分のポートの API とだけ通信します。

機構ビューアは `PUT /api/mechanism/camera`、波形画面は `PUT /api/results/waveforms` で表示設定を保存します。どちらから保存しても、同じプロジェクトの [`camera`](../reference/diagram-format.md#機構ビューアの視点) と [`waveforms`](../reference/diagram-format.md#波形の表示設定) を `diagram.json` にまとめて書き込みます。エディターの未保存状態や計算結果の有効性は変わりません。エディターの JSON 書き出しにも保存した設定が反映されます。

エディターでプロジェクトを保存すると、次の両方の設定を問い合わせます。ビューアから保存するときはもう一方の設定を問い合わせます。各画面で同じプロジェクトを開いているタブのうち、最後に操作されたタブの応答を使います。

| 画面 | SSE 接続先 | イベント | 応答先 |
| --- | --- | --- | --- |
| 機構ビューア | `GET /api/mechanism/events` | `camera-request` | `POST /api/mechanism/camera/reply` |
| 波形画面 | `GET /api/results/events` | `waveform-request` | `POST /api/results/waveforms/reply` |

応答がない場合や結果を読み込む前の波形画面から `waveforms: null` が返った場合は、保存済みの設定を維持します。実行直前の自動保存では `beforeRun` を送信し、波形の編集は保存しません。波形画面は `GET /api/results/data` で受け取った設定を、初回の結果読み込み時に現在の信号名と照合します。

[機構ビューア](../guides/multibody.md)はポート 5002 の `GET /api/mechanism/projects` から保存済みのボディを含むプロジェクトの一覧を取得します。`GET /api/mechanism` には対象の `path`、取得済みの `revision` と `preview=1` を渡します。図や結果に変更がなければ HTTP 204 を返し、変更があれば初期姿勢を JSON で返します。利用できる時系列がある場合は `playback` が `true` になります。接触力ブロックがある場合は、対象のボディのインデックスや固定平面の位置と座標軸を `proxies` に含めます。

インポート形状は `GET /api/mechanism/mesh` で取得します。`X-Mesh-Bytes` は展開後のバイト数です。転送が途中で切れた場合、同じファイルのバージョン `v` を指定し、展開済みバイト数を `offset` に渡して続きから取得します。

初期姿勢を表示後、`GET /api/mechanism/playback` に `path`、`revision`、先頭サンプル番号 `offset` を渡して時系列を分割取得します。`X-Playback-Samples` は全サンプル数、`X-Chunk-Samples` は 1 回の最大サンプル数です。各行は時刻、ボディ・ジョイント・駆動源の順の位置と姿勢、各駆動源の XYZ 成分をリトルエンディアンの Float64 で格納します。形状と時系列はブラウザが対応していれば gzip 圧縮します。取得中に版が変わった場合は HTTP 409 を返し、ビューアは最新の初期姿勢から読み直します。

`preview=1` を省いた場合は時系列も JSON に含めます。`bodies`、`joints`、`sources` はボディの `frame_a`、ジョイントと駆動源の `frame_b` の初期位置・姿勢をワールド座標で持ちます。`frames`、`jointFrames`、`sourceFrames` の各配列は対応するパーツと同順で、共通の `time` の各時刻に `x, y, z, qw, qx, qy, qz` の 7 値を並べます。ボディと同じフレームにはそのボディの記録を使えます。中間フレームが必要な場合は `result.npz` の浮動ベースの位置・姿勢とジョイントの一般化座標から `MultibodySystem.motions` で復元します。

`sources` の `vector` は力またはトルクのワールド座標成分です。Write 対象を含む駆動源は、計算結果から各記録時刻の XYZ 成分を取り出し、`sourceVectors` の対応する行に並べます。定数だけの駆動源は空の行を返し、表示には `vector` を使います。

ベクトル表示をオンにすると、`GET /api/mechanism/vectors` に再生中の `path`、`revision` と、展開後のバイト位置 `offset` を渡します。`X-Vector-Bytes` は JSON 全体のバイト数、`X-Chunk-Bytes` は 1 回の転送上限（512 KiB）です。ビューアは受信長を確認し、転送が途切れた部分だけを最大 2 回再取得します。全バイトを結合してから JSON を読み取ります。`offset` を省略すると従来どおり JSON 全体を返します。

`reference` は全記録時刻の非ゼロの大きさから力とトルク別に求めた中央値です。`interfaces` は可動側のローカル軸と符号付きの値を持ちます。`contacts` はボディ名、ローカル重心、接触中の再生サンプル番号ごとの 9 成分（ローカル作用点、ワールド座標の力と重心まわりのトルク）を持ちます。ビューアは補間した位置・姿勢でローカル軸と作用点を変換します。版が変わるまで同じデータを再利用します。

### 機構ビューアの動画出力

`POST /api/mechanism/videos` に `width`、`height`、`frames`、`format`（`mp4` または `avi`、省略時は `mp4`）を送ります。応答の `id` は動画の ID、`encoder` は選択された処理方式です。

ビューアが指定した区間を等間隔に分割し、通常の再生と同じ補間、カメラ追従、描画を各時刻で行います。WebGL の描画直後に計器などのレイヤーを合成し、`PUT /api/mechanism/videos/<id>/<index>` に 0 番から順に JPEG を 1 枚ずつ送信します。各フレームを送信中に次の 1 枚を描画し、応答を待ってから送ります。

サーバーは Pillow で画像のサイズと内容を確認します。MP4 では指定解像度の 1 フレームを `h264_nvenc` で試験圧縮し、利用できなければ `libx264` を選びます。本番の画像は RGB に展開して FFmpeg に渡します。AVI では `encoder` が `mjpeg` となり、受信した JPEG データを FFmpeg の `-c:v copy` でそのまま格納します。

`POST /api/mechanism/videos/<id>/finish` で動画を確定し、MP4 は `video/mp4`、AVI は `video/x-msvideo` で返します。保存先のパスはクライアント側で扱います。中止時は `DELETE /api/mechanism/videos/<id>` で破棄します。未完了のまま 120 秒通信がない場合も一時ファイルとエンコーダーを解放します。

### 実行中の進捗

エディターは実行中だけ約1秒ごとに `GET /api/projects/progress?path=...` で対象プロジェクトの進捗を取得します。`progress` には完了した `step()` の回数 `completed` と全ステップ数 `total` が入ります。可変ステップの内部積分回数や記録点数は進捗に含めません。準備中や実行していないときは `null` です。両者が等しくなった後も、実行リクエストが成功するまでは保存完了として扱いません。

Flask はプロジェクト内に実行ごとの一時ディレクトリを作り、環境変数 `PYTHON_MODELICA_PROGRESS` で進捗ファイルのパス、`PYTHON_MODELICA_STAGED_RESULT` で結果の一時保存先を `run.py` に渡します。進捗ファイルは計算中に最大で毎秒5回、最終ステップでは即座に更新します。子プロセスが正常終了した場合だけ、一時保存した結果で `result.npz` を置き換えます。

エディターは `POST /api/projects/run` に実行ごとの `runId` を付けます。**キャンセル** を押すと、`POST /api/projects/cancel` に同じ `path` と `runId` を送ります。両方が一致する実行だけを停止し、元の実行リクエストは子プロセスの終了後に `{"cancelled": true}` を返します。キャンセル時には可視化画面への完了通知を送りません。成功・失敗・キャンセルのいずれの場合も一時ディレクトリを削除します。

### 実行完了の通知

可視化タブはポート 5001 の `GET /api/results/events` に接続し、Server-Sent Events（SSE）で通知を受け取ります。ポート 5000 の `POST /api/projects/run` で Python が正常終了し、新しい `result.npz` の生成を確認すると、`EditorBridge` が `simulation-complete` イベントで対象プロジェクトの相対パスを通知します。各タブはそのパスの結果を読み直します。再接続時は `Last-Event-ID` を参照し、切断中に実行が完了していれば最新の1件を送ります。

### 初回表示と手動の再読み込み

1. 可視化画面の初回表示時（プロジェクト指定なし）と手動の再読み込み時に、ポート 5001 の `GET /api/results/editor` がエディターに問い合わせます。
2. 各エディターはポート 5000 の `GET /api/events` で `result-request` イベントを受け取り、`POST /api/editor/result` に問い合わせ ID、プロジェクトの相対パス、最終操作時刻、未保存・実行中の状態を返します。
3. `EditorBridge` は最長1秒間で集まった応答から、最後に操作したタブを選びます。可視化側のサーバーは保存先の範囲とファイルの存在を確認し、`my_elec/result.npz` のような相対パスを返します。結果がない場合は `result` が `null` になります。
4. 可視化画面は対象プロジェクトの相対パスを `GET /api/results/data` に渡します。ポート 5001 の Flask がプロジェクト内の `result.npz` を直接開き、変数一覧、点数、開始・終了時刻、更新情報を JSON で返します。ここでは波形や時刻の配列は送信しません。

### 選択した波形の取得

[フェーザ解析](../reference/simulation.md#フェーザ解析の結果)では、`GET /api/results/data` が共通の `frequency` [Hz] と、各信号の `phasor` に `amplitude`（波高値）、`phase` [rad]、`rms`（実効値）を返します。振幅 0 の位相は API では 0、[画面](../guides/viewer.md#フェーザを確認する)では「—」です。`GET /api/results/series` は指定したフェーザから瞬時波形を再構成します。

グラフに変数を追加すると、ブラウザは `GET /api/results/series` にプロジェクトの相対パス `path`、一覧で取得した版を示す `revision`、系列名 `key` を渡します。時刻には `time`、スカラー変数には `GET /api/results/data` の `signals` にある `key` を指定します。電気・熱・機械の物理量（`C1_v`、`Mass1_T`、`M1_s`）、マルチボディの運動や接触力（`Body1_z`、`Contact_fn`）、Write に設定したパラメータ（`Pulse1_duty`）も[波形として取得](../guides/viewer.md)できます。横軸に選んだ変数も必要に応じて取得します。

クオータニオンは `signals` にブロックごとに1件入ります。例えば `Body1_q` は一覧の選択に使うキーです。系列の取得には `components` の各値（`Body1_qw`、`Body1_qx`、`Body1_qy`、`Body1_qz`）を使い、4系列をそろえて1枠に描画します。

#### 波形の分割転送

`GET /api/results/data` は全点数 `samples` と 1 回の取得上限 `chunkSamples` を返します。現在の上限は 65,536 点（512 KiB）です。時刻配列にも同じ上限を適用します。

ブラウザは `GET /api/results/series` に先頭のサンプル番号 `offset`（0 始まり）と点数 `count` を追加します。例えば 100,000 点の系列は次の 2 回で取得します。

| `offset` | `count` | 応答本文のバイト数 |
| ---: | ---: | ---: |
| 0 | 65,536 | 524,288 |
| 65,536 | 34,464 | 275,712 |

応答は `application/octet-stream` で、各サンプルを時刻順にリトルエンディアンの 64 ビット浮動小数点数で並べます。`offset` と `count` を両方省略できるのは上限以内の系列のみです。範囲外の指定は HTTP 400 になります。

ブラウザは各応答が `count × 8` バイトであることを確認し、あらかじめ確保した `Float64Array` の該当位置に書き込みます。通信の中断や長さの不一致があれば、該当区間だけを 1 回再取得します。1 系列内では先頭から順に読み、同時に最大 2 系列を取得します。

同じプロジェクトの同じ版では、時刻と取得済みの波形を再利用します。取得中に回路図や結果が更新されると、サーバーは HTTP 409 を返します。ブラウザは更新を確認し、新しい版の情報に基づいて表示中の系列を読み直します。

サーバーは圧縮 NPZ の同じ系列を区間ごとに展開する負荷を抑えるため、展開済みの配列を最大 256 MiB、256 系列まで保持します。ブラウザは表示に必要な配列を全点保持し、非表示の配列は合計 128 MiB まで再利用します。このため、同時に表示する系列が増えると必要なメモリも増えます。

## ヘルプの生成

`documents/` 配下の Markdown とリポジトリ直下の `README.md` がヘルプの原本です。ブラウザ版はサーバーを起動して最初に **Help** を開いたときに HTML を生成します。ドキュメントを変更した後や、アプリを起動せずに読みたい場合は、リポジトリ直下で次のコマンドを実行してください。

```sh
python -m pip install -r tools/requirements-help.txt
python tools/build_help.py
```

目次は `build/help/documents/README.html` です。ページ間のリンクは相対パスで、数式は MathML で表示します。リンク先の画像や作例の JSON も `build/help` に入ります。生成された HTML は直接編集せず、Markdown を更新して再生成してください。

## TypeScript の確認

型チェックだけを行う場合は次のコマンドを使います。

```sh
tsc --project src/python_modelica --noEmit
```

サーバー起動時に TypeScript は自動でコンパイルされます。開発中に変更を監視する場合は、別のターミナルで以下を実行し、コンパイル後にブラウザを再読み込みします。

```sh
tsc --project src/python_modelica --watch
```

[tsconfig.json](../../src/python_modelica/tsconfig.json) で指定した出力先 `src/python_modelica/static/build/` と、既定の作業フォルダ `work/` 内のプロジェクトは Git 管理の対象外です。

## テスト

テストには pytest を使用します。[Numba による高速化](../reference/simulation.md#numba-で数値計算を高速化する)の比較テストは Numba があるときに実行します。C++ のテストでは実際に拡張モジュールをビルドするため、[コンパイラーと CMake](../guides/getting-started.md#c-モードの準備)も用意します。

```sh
git submodule update --init
python -m pip install pytest numba pybind11 assimp_py==1.2.0 Pillow imageio-ffmpeg==0.6.0
```

ブラウザテストも実行する場合は、同じ Python 環境に Playwright と Chromium を用意します。Playwright が未インストールの場合、ブラウザテストはスキップされます。

```sh
python -m pip install playwright
python -m playwright install --only-shell chromium
```

全テストを実行します。`-ra` を付けると、スキップされたテストとその理由も最後に表示されます。

```sh
python -m pytest -q -ra tests
```

`develop` ブランチへのプッシュ時には、[Linux のテスト](../../.github/workflows/tests.yml) と [Windows 配布版のテスト](windows.md#develop-の検証) が起動します。Windows では EXE をビルドし、起動を確認してからテストを実行します。

Linux と Windows のそれぞれで、Python テストを6ジョブ、ブラウザテストを6ジョブに分けます。すべてのジョブが同じ[実行時間の記録](../../.github/test-durations.json)を参照します。いずれかのテストジョブが失敗しても、ほかのテストジョブは最後まで実行します。

- **Python 1～6** では、`tests/` から `tests/browser/` を除いたテストを対象にします。[CI 用の pytest プラグイン](../../tests/ci_groups.py)がテスト時間をファイルごとに集計し、時間のかかるファイルから順に、合計時間が最も短いジョブへ割り当てます。ジョブ内では2ワーカーのうち負荷の軽い方に割り当て、`pytest-xdist` の `loadgroup` で実行します。同じファイルのテストをまとめると、モジュール単位で行う C++ のコンパイルなどを一度で済ませられます。OpenBLAS は各ワーカーで1スレッドに制限します。
- **Browser 1～6** では、`tests/browser/` のテストを収集順に並べ、予想実行時間の合計を目安に6分割します。ブラウザテストの所要時間が未登録のときは、件数を基準に分割します。同じパッケージ内のテストをまとめることで、テスト用サーバーの起動回数を抑えます。

新しいテストは `tests/` 以下に `test_*.py` として追加すると自動で収集されます。依存関係を追加するときは `tests.yml` の `Install test dependencies`（共通）または `Install browser dependencies`（ブラウザ専用）を更新し、実行ログで意図しないスキップがないか確認してください。

リポジトリのルートで次のコマンドを実行すると、各テストの先頭ジョブを再現できます。例えば3番目のジョブを実行するには、Python では `--ci-group 3/6`、ブラウザでは `--group 3` を指定します。

```sh
python -m pip install pytest-split==0.11.0 pytest-xdist==3.9.0
OPENBLAS_NUM_THREADS=1 python -m pytest -q -ra tests --ignore=tests/browser \
  -p tests.ci_groups --ci-group 1/6 --durations-path .github/test-durations.json \
  -n 2 --dist=loadgroup --durations=10
python -m pytest -q -ra tests/browser --splits 6 --group 1 \
  --durations-path .github/test-durations.json --durations=10
```

実行時間に偏りが出たら、各ジョブの末尾に表示される所要時間の上位10件を確認します。Python テストの時間をまとめて再計測するには、次のコマンドを実行します。

```sh
mkdir -p build
OPENBLAS_NUM_THREADS=1 python -m pytest -q -ra tests --ignore=tests/browser \
  -n 2 --dist=loadfile --store-durations --clean-durations --durations-path build/python-durations.json
```

`build/python-durations.json` には、準備と後片付けを含む秒数がテスト ID ごとに保存されます。0.5秒以上の項目を目安に `.github/test-durations.json` を更新し、リポジトリに含めます。パラメータ化したテストは `[...]` を含む ID ごとに記録します。未記録のテストや新規テストには、0.5秒未満のテストの平均をもとに1件あたり0.05秒を見込みます。

対象を絞るときは、確認したい機能のフォルダやテストファイルを指定します。フォルダを指定すると、その下のサブフォルダも対象になります。

| フォルダ | 確認する内容 |
| --- | --- |
| [tests/blocks/](../../tests/blocks/) | 部品の定義、回路図の検証、サブシステム、電気・熱回路の方程式 |
| [tests/simulations/](../../tests/simulations/) | 固定・可変ステップの積分、数値モデルの生成、ジョイントの拘束、接触力 |
| [tests/simulations/controller/](../../tests/simulations/controller/) | `controller.py` の生成と更新、制御周期、Read・Write |
| [tests/examples/](../../tests/examples/) | 交流電源の直列RLC回路、昇圧コンバータ、三相電圧形インバータ、PMSMと誘導電動機の回転数制御、物体の冷却、ヒートシンク、減衰振動、台車とアーム、四節リンク、直方体の落下と衝突、二重振子、回転型倒立振子の計算結果 |
| [tests/api/](../../tests/api/) | プロジェクトの保存と読み込み、エディターの操作、実行と結果取得の API |
| [tests/i18n/](../../tests/i18n/) | 日英の翻訳データ、言語選択、エラーメッセージ |
| [tests/browser/](../../tests/browser/) | [エディター](../../tests/browser/editor/)、[機構ビューア](../../tests/browser/editor/test_mechanism.py)、[波形の可視化画面](../../tests/browser/viewer/)、デスクトップ版のブラウザ操作 |

複数のテストで使う回路の作成、生成したモデルの読み込み、結果データの準備は [tests/support/](../../tests/support/) にまとめています。

例えば、方程式の導出とシミュレーションをまとめて確認するには、次のコマンドを実行します。

```sh
python -m pytest -q tests/blocks/test_physical.py tests/simulations
```

ブラウザテストではテスト用サーバーと一時保存先を用意します。エディターの操作だけを確認する場合は、次のコマンドの `tests/browser` を `tests/browser/editor` に変更します。

```sh
python -m pytest -q tests/browser
```
