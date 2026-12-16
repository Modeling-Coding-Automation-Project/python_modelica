# 開発とテスト

[ドキュメント一覧](../README.md) · [環境構築と起動](../guides/getting-started.md)

すべてのコマンドはリポジトリのルートから実行します。

## ソースコードの構成

回路の部品と接続条件は [`src/python_modelica/blocks/`](../../src/python_modelica/blocks/)、方程式からの数値計算と結果の入出力は [`src/python_modelica/simulations/`](../../src/python_modelica/simulations/) にあります。以下の表では両パッケージの共通部分 `src/python_modelica/` を省略しています。

### 部品とシミュレーション

| 場所 | 内容 |
| --- | --- |
| [blocks/electrical.py](../../src/python_modelica/blocks/electrical.py) | 電気部品と熱部品の定義、端子の接続可否・パラメータ・初期値と回路図の検証 |
| [blocks/physical.py](../../src/python_modelica/blocks/physical.py) | 配線から接続点を特定し、[方程式の導出用テンプレート](../../src/python_modelica/templates/diagram_to_sympy_physical.py.jinja)からプロジェクトの `diagram_to_sympy_physical.py` を生成 |
| [blocks/diode.py](../../src/python_modelica/blocks/diode.py) | ダイオードの指数特性、直線近似と逆算に使う数値処理 |
| [blocks/diode_symbolic.py](../../src/python_modelica/blocks/diode_symbolic.py) | ダイオードの SymPy 式の識別と配列計算用の関数 |
| [simulations/settings.py](../../src/python_modelica/simulations/settings.py) | 時間刻み、終了時刻、ソルバー、制御周期の設定と検証 |
| [simulations/controller.py](../../src/python_modelica/simulations/controller.py) | Read・Write の順序と変数の対応、制御時刻での呼び出し、書き込み値の検証 |
| [controller_codegen.py](../../src/python_modelica/controller_codegen.py) | [controller.py の初期生成](../../src/python_modelica/templates/controller.py.jinja)とユーザー処理を保持した引数・戻り値の更新 |
| [simulations/solver.py](../../src/python_modelica/simulations/solver.py) | 解の一意性の判定、微分項の分離、NumPy の計算式への変換、[数値モデルの生成](../../src/python_modelica/templates/sympy_physical_simulator.py.jinja) |
| [simulations/simulator.py](../../src/python_modelica/simulations/simulator.py) | 生成したモデルに共通の初期化、時刻管理、`step()`、前進オイラー法と4次ルンゲ・クッタ法 |
| [simulations/runner.py](../../src/python_modelica/simulations/runner.py) | プロジェクトの [run.py](../../src/python_modelica/templates/run.py.jinja) から呼ぶ処理。数値モデルの更新判定、各時刻の値の記録、NPZ 保存、実行結果の表示 |
| [simulations/progress.py](../../src/python_modelica/simulations/progress.py) | 実行中の計算済みステップ数と総ステップ数を Python の子プロセスから Flask に渡す処理 |
| [simulations/results.py](../../src/python_modelica/simulations/results.py) | 可視化画面専用の読み取り API。プロジェクトの検索、NPZ の検証と変数の取り出し |
| [codegen.py](../../src/python_modelica/codegen.py) | Jinja テンプレートからの Python コード生成と構文チェック。[リポジトリへのパス](../../src/python_modelica/templates/project_path.py.jinja)を実行用のファイルに設定 |
| [validation.py](../../src/python_modelica/validation.py) | 回路図とシミュレーション設定で共通の必須項目と数値の検証 |

数値モデル `sympy_physical_simulator.py` には回路ごとの式、変数、物理パラメータ、初期値、計算条件が入ります。積分には生成時に選んだ `simulations/simulator.py` の関数を使います。回路を編集したときの[再生成と実行の手順](../reference/simulation.md#runpy-で実行する)も参照してください。

従来の生成コマンドは [src/solve_sympy_physical.py](../../src/solve_sympy_physical.py) で実行できます。[src/simulation_runner.py](../../src/simulation_runner.py) は以前の `run.py` などからの呼び出しに対応します。新しい Python コードで数値計算を行う場合は [simulations パッケージを直接利用](../reference/python-api.md#シミュレーションを実行する)します。

### エディターと可視化画面

| 場所 | 内容 |
| --- | --- |
| [app.py](../../src/python_modelica/app.py) | Flask アプリの初期化、TypeScript のビルド、起動オプション |
| [projects.py](../../src/python_modelica/projects.py) | プロジェクトの保存・復元と HTTP API |
| [results.ts](../../src/python_modelica/frontend/results.ts) | 波形の分割受信、再試行と再利用 |
| [plot-samples.ts](../../src/python_modelica/frontend/plot-samples.ts) | 大きな波形の表示範囲に応じた描画点の選択 |
| [viewer.ts](../../src/python_modelica/frontend/viewer.ts)・[charts.ts](../../src/python_modelica/frontend/charts.ts) | 変数選択、結果の更新、Plotly によるグラフ表示と計測 |
| [editor.py](../../src/python_modelica/editor.py) | Python からブラウザへの表示コマンドの配信、プロジェクトの問い合わせと実行完了の通知 |
| [examples.ts](../../src/python_modelica/frontend/examples.ts) | [例の回路図](../../src/python_modelica/examples/)からサムネイルを生成し、エディター内の選択ダイアログで分野ごとに横並びに表示 |
| [frontend/](../../src/python_modelica/frontend/) | TypeScript による作図、入力、ファイル操作 |
| [templates/](../../src/python_modelica/templates/)・[static/](../../src/python_modelica/static/) | 画面の HTML、スタイル、アイコン |
| [tests/](../../tests/) | [機能別のテストと共通処理](#テスト) |

### ライブラリの分類と順序

エディターは [`CATALOG`](../../src/python_modelica/blocks/electrical.py) の `modelicaClass` と並び順を使って、[`panels.ts`](../../src/python_modelica/frontend/panels.ts) でライブラリのツリーを組み立てます。例えば `Modelica.Electrical.Analog.Ideal.IdealClosingSwitch` は **Electrical → Analog → Ideal** の下に表示されます。

部品を追加する際は `appendix/ModelicaStandardLibrary/Modelica/Electrical/Analog/` と各サブパッケージの `package.order` で順序を確認します。現在対応している部品だけを登録します。カテゴリ、部品、パラメータの表示名は [`editor.json`](../../src/python_modelica/locales/editor.json)、エディターと可視化画面で使う図記号は [`symbols.ts`](../../src/python_modelica/frontend/symbols.ts) にあります。

## 表示文言とエラーメッセージ

文言は [locales/](../../src/python_modelica/locales/) に集約しています。各キーに `ja` と `en` の両方を用意し、値を埋め込むときは両言語で同じ名前のプレースホルダーを使います。

| ファイル | 用途 |
| --- | --- |
| `ui.json` | 両画面の見出し、ツールチップ、アクセシビリティ用ラベル |
| `editor.json` | 部品、パラメータ、プロジェクト操作、入力チェック |
| `viewer.json` | 変数、グラフ、計測、書き出し |
| `server.json` | Python 側の検証、保存、計算、結果取得 |
| `app.json`・`launcher.json` | Flask 共通の応答、デスクトップのダイアログ、Windows 起動処理 |

Python では [i18n.py](../../src/python_modelica/i18n.py) の `tr()`、TypeScript では [i18n.ts](../../src/python_modelica/frontend/i18n.ts) の `t()` でキーを参照します。HTML 内の固定ラベルには [language.html](../../src/python_modelica/templates/language.html) の `label()`、`attr()`、`tip()` を使います。動的に生成した要素には `data-i18n` や `data-i18n-title` を指定できます。数値を含む表示やグラフは `onLanguageChange()` で更新します。

同じホストで動くエディター、可視化画面、Flask は `pm_language` Cookie を共有します。Flask はリクエストごとに言語を設定し、シミュレーションの子プロセスには `PYTHON_MODELICA_LANG` で渡します。設定は `diagram.json` に含めません。Windows 版は言語だけを Qt のユーザー設定に保存します。

## エディターと可視化画面の通信

`run_python_modelica.py` で起動する2つの Flask アプリは、同じプロセス内で `EditorBridge` を共有します。各タブは自分のポートの API とだけ通信します。

### 実行中の進捗

エディターは実行中だけ約1秒ごとに `GET /api/projects/progress?path=...` で対象プロジェクトの進捗を取得します。`progress` には計算済みステップ数 `completed` と総ステップ数 `total` が入ります。準備中や実行していないときは `null` です。両者が等しくなった後も、実行リクエストが成功するまでは保存完了として扱いません。

Flask は実行ごとに一時ディレクトリを作り、環境変数 `PYTHON_MODELICA_PROGRESS` で進捗ファイルのパスを `run.py` に渡します。計算中は最大で毎秒5回、最終ステップでは即座にファイルを置き換えます。実行が成功した場合も失敗した場合も一時ディレクトリを削除します。

### 実行完了の通知

可視化タブはポート 5001 の `GET /api/results/events` に接続し、Server-Sent Events（SSE）で通知を受け取ります。ポート 5000 の `POST /api/projects/run` で Python が正常終了し、新しい `result.npz` の生成を確認すると、`EditorBridge` が `simulation-complete` イベントで対象プロジェクトの相対パスを通知します。各タブはそのパスの結果を読み直します。再接続時は `Last-Event-ID` を参照し、切断中に実行が完了していれば最新の1件を送ります。

### 初回表示と手動の再読み込み

1. 可視化画面の初回表示時（プロジェクト指定なし）と手動の再読み込み時に、ポート 5001 の `GET /api/results/editor` がエディターに問い合わせます。
2. 各エディターはポート 5000 の `GET /api/events` で `result-request` イベントを受け取り、`POST /api/editor/result` に問い合わせ ID、プロジェクトの相対パス、最終操作時刻、未保存・実行中の状態を返します。
3. `EditorBridge` は最長1秒間で集まった応答から、最後に操作したタブを選びます。可視化側のサーバーは保存先の範囲とファイルの存在を確認し、`my_elec/result.npz` のような相対パスを返します。結果がない場合は `result` が `null` になります。
4. 可視化画面は対象プロジェクトの相対パスを `GET /api/results/data` に渡します。ポート 5001 の Flask がプロジェクト内の `result.npz` を直接開き、変数一覧、点数、開始・終了時刻、更新情報を JSON で返します。ここでは波形や時刻の配列は送信しません。

### 選択した波形の取得

グラフに変数を追加すると、ブラウザは `GET /api/results/series` にプロジェクトの相対パス `path`、一覧で取得した版を示す `revision`、系列名 `key` を渡します。`key` に指定できるのは `time` と、回路図の各ブロックの電圧・電流・温度または温度差・熱流量（例 `C1_v`、`R1_i`、`Mass1_T`、`Rheat1_Q_flow`）です。横軸に選んだ変数も必要に応じて取得します。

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

テストには pytest を使用します。

```sh
python -m pip install pytest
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

[GitHub Actions のテスト](../../.github/workflows/tests.yml) は `develop` ブランチへのプッシュ時に、Playwright と Chromium を含む実行環境を用意して上記のコマンドを実行します。新しいテストは `tests/` 以下に `test_*.py` として追加すると自動で収集されます。新たな依存関係が必要な場合は、同じ変更で `tests.yml` の `Install test dependencies` も更新し、実行ログで意図しないスキップがないか確認してください。

対象を絞るときは、確認したい機能のフォルダやテストファイルを指定します。フォルダを指定すると、その下のサブフォルダも対象になります。

| フォルダ | 確認する内容 |
| --- | --- |
| [tests/blocks/](../../tests/blocks/) | 部品の定義、回路図の検証、電気・熱回路の方程式 |
| [tests/simulations/](../../tests/simulations/) | ソルバー、数値モデルの生成、ステップ実行 |
| [tests/simulations/controller/](../../tests/simulations/controller/) | `controller.py` の生成と更新、制御周期、Read・Write |
| [tests/examples/](../../tests/examples/) | 同梱の理想昇圧コンバータとヒートシンクの計算結果 |
| [tests/api/](../../tests/api/) | プロジェクトの保存と読み込み、エディターの操作、実行と結果取得の API |
| [tests/i18n/](../../tests/i18n/) | 日英の翻訳データ、言語選択、エラーメッセージ |
| [tests/browser/](../../tests/browser/) | [エディター](../../tests/browser/editor/)、[可視化画面](../../tests/browser/viewer/)、デスクトップ版のブラウザ操作 |

複数のテストで使う回路の作成、生成したモデルの読み込み、結果データの準備は [tests/support/](../../tests/support/) にまとめています。

例えば、方程式の導出とシミュレーションをまとめて確認するには、次のコマンドを実行します。

```sh
python -m pytest -q tests/blocks/test_physical.py tests/simulations
```

ブラウザテストではテスト用サーバーと一時保存先を用意します。エディターの操作だけを確認する場合は、次のコマンドの `tests/browser` を `tests/browser/editor` に変更します。

```sh
python -m pytest -q tests/browser
```
