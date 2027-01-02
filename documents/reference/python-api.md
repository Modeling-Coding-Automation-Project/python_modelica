# Python API

[ドキュメント一覧](../README.md) · [回路図の JSON 形式](diagram-format.md)

[環境構築](../guides/getting-started.md)で用意した Python を使います。リポジトリのルートで実行するか、別の場所から使う場合はルートを `PYTHONPATH` に追加してください。ブラウザの表示を操作する `Editor` 以外は、エディターやサーバーを起動せずに使えます。

## 制御コードを JSON に書き出して復元する

`controller.py` を編集したら、次の2行で制御処理を `work/my_elec/diagram.json` に反映し、その JSON から別のプロジェクトを作成できます。両方ともエディターを起動せずに使えます。

```sh
python -m src.python_modelica export-controller work/my_elec
python -m src.python_modelica create-project work/my_elec/diagram.json work/my_copy
```

Python では同じ操作を次のように呼び出します。戻り値はそれぞれ JSON ファイルと作成先フォルダの絶対パスです（`Path`）。

```python
from src.python_modelica import export_controller, create_project_from_json

json_file = export_controller("work/my_elec")
project = create_project_from_json(json_file, "work/my_copy")
```

### 書き出す範囲と保存先

`export_controller(project, json_file=None)` の第1引数はプロジェクトフォルダまたは `controller.py` のパスです。`Controller.step()` の `# >>> 制御処理` と `# <<< 制御処理` の間を [`controller_code`](diagram-format.md#制御コード) に書き込みます。自動生成の初期案内、区間外の import や補助メソッドは含みません。元の Python ファイルは変更しません。

- 第2引数を省略すると、同じフォルダの `diagram.json` を更新します。エディターで開いている場合は、書き出し後にプロジェクトを開き直してください。
- 既存の JSON を指定すると、その図の `controller_code` を更新します。制御処理で使うブロック名や Read・Write の設定は、指定した図に合わせてください。
- 新しいファイル名を指定すると、プロジェクトの図とサブシステムの定義を1つの JSON にまとめます。例えば `python -m src.python_modelica export-controller work/my_elec share/model.json` で書き出せます。外部の3Dモデルは JSON に埋め込まれないため、共有時は参照先のファイルも相対パスを保って配置してください。

### プロジェクトの作成

`create_project_from_json(json_file, project)` の第1引数に JSON ファイル、第2引数に作成先フォルダを指定します。フォルダがなければ作成し、`diagram.json` として保存して `controller.py`、`run.py`、`diagram_to_sympy_physical.py` を生成します。外部参照のサブシステムは入力 JSON のあるフォルダを基準に読み込みます。既存のプロジェクトファイルと競合する場合は上書きせずに停止します。

制御処理の復元には JSON の内容を使います。Read・Write がどちらも未設定でも `controller.py` は生成しますが、シミュレーションで呼び出すには少なくとも1つの信号を設定してください。どちらのコマンドも制御処理を実行しません。受け取ったコードの内容を確認したうえで、下記の `run_simulation(project)` で実行できます。

## プロジェクトをコンパイル・実行する

エディターの **コンパイル** と **実行** に対応する関数です。どちらにも `diagram.json` のあるフォルダを文字列または `Path` で渡します。絶対パスと、現在の作業フォルダからの相対パスを使えます。プロジェクト内の Python コードを使用するので、信頼できるプロジェクトで実行してください。

```python
from pathlib import Path
from src.python_modelica import compile_project, run_simulation

project = Path("work/my_elec")
compile_project(project)  # 事前にコンパイルする場合
report = run_simulation(project)
print(project / report["result"])
```

- `compile_project(project)` は図を保存し、`run.py` と `diagram_to_sympy_physical.py` を再生成してから、[設定したモードでコンパイル](../guides/editor.md#実行前にコンパイルする)します。`Controller.step()` は呼び出さず、前回の `result.npz` を残します。戻り値の `compiled` は `True` です。
- `run_simulation(project)` は保存済みの `run.py` を別プロセスで実行し、成功時に `result.npz` を更新します。事前のコンパイルは省略できます。生成された Python ファイルがない場合や、フォルダを移動して共通コードの参照先が変わった場合は、一度 `compile_project(project)` を実行してください。

コントローラで[終了条件](../guides/controller.md#条件を満たした時点で終了する)を指定し、設定した終了時刻より早く条件を満たした場合も正常終了します。実際の終了時刻は `result.npz` の `time` の末尾、または [`runner.run()`](#シミュレーションを実行する) の戻り値の `time[-1]` で確認できます。

コンパイル中は「コンパイル中…」「準備中」と表示します。`run_simulation()` はエディター左下と同じ進捗率を使い、ターミナルの同じ行でバーを更新します。100% に達すると「結果を保存中」と表示し、保存後に実行完了と処理時間を表示します。短い計算では途中の進捗率を表示せずに完了することがあります。標準出力をファイルにリダイレクトした場合は、更新ごとに改行します。

```text
[################----------------]    50%
```

どちらの関数も処理時間（秒）を `elapsedSeconds` に含む辞書を返します。実行時には `result` にファイル名が入り、モデルの警告があれば `warning` も返します。子プロセスで失敗すると `SimulationError` が発生します。計算結果を直接 Python のオブジェクトで受け取る場合は [`runner.run()`](#シミュレーションを実行する) を使えます。

## ブラウザの表示を操作する

[エディターを起動](../guides/getting-started.md)し、**Example** を開いて **電気** の [**昇圧コンバータ**](../../src/python_modelica/examples/boost.json) を選びます。別の Python プロセスで以下を実行すると、出力抵抗 `R1` を選び、図全体を表示して配線ツールに切り替えます。

```python
from src.python_modelica import Editor

editor = Editor()
editor.select("R1")
editor.fit()
editor.set_tool("wire")
```

| 呼び出し | 動作 |
| --- | --- |
| `Editor(url="http://127.0.0.1:5000")` | 接続先を指定します。ポートを変更した場合は URL も合わせます。 |
| `editor.select(name)` | 最上位の部品は `editor.select("R1")`、サブシステム内の部品は `editor.select("LoadA.R1")` のように最上位からの階層を含めて指定します。 |
| `editor.fit()` | 図全体が見えるように表示範囲を調整します。 |
| `editor.set_tool(tool)` | `"select"`（選択）、`"hand"`（移動）、`"wire"`（配線）に切り替えます。 |

各操作はサーバーに接続中のすべてのエディタータブに送られます。戻り値は配信待ちキューにコマンドを追加できたタブ数です。ブラウザは Server-Sent Events でコマンドを受信します。ダイアログの表示中、入力欄の編集中、シミュレーションの実行中、プロジェクトを閉じた状態ではコマンドを無視します。

## プロジェクトを読み書きする

`ProjectStore` はファイルを直接操作するため、サーバーを起動せずに使えます。以下は昇圧コンバータを既定の保存先に `my_elec` として保存済みの場合の例です。

```python
from pathlib import Path
from src.python_modelica import ProjectStore

store = ProjectStore(Path("work"))
project = store.load("my_elec")
print(project["diagram"]["blocks"])
print(project["diagram"]["controller_code"])  # 図に保存した PI 制御のコード
```

パスは `ProjectStore` に渡したフォルダを起点に、`"実験/回路1"` のように指定します。起点自体は空文字列 `""` です。ブラウザと同じファイルを扱うには、サーバーの `--root` に合わせてください。

| 呼び出し | 動作 |
| --- | --- |
| `store.folders(path="")` | 直下のフォルダと、各フォルダにプロジェクトがあるかどうかを取得します。 |
| `store.create(parent, name, diagram, *, source_path=None)` | 親フォルダの中に新しいフォルダを作り、回路図を保存します。保存元のプロジェクトの相対パスを `source_path` に指定し、保存元と `controller_code` が同じ場合は、コントローラの手編集も引き継ぎます。 |
| `store.load(path)` | プロジェクトの `diagram.json` を読み込みます。 |
| `store.save(path, diagram, revision)` | ディスク上の内容が指定の版と一致するときに上書きします。 |
| `store.run(path, revision)` | 指定した版のプロジェクトで `run.py` を実行し、結果ファイル名と処理時間を返します。`on_progress` に関数を渡すと、実行中の進捗を辞書で受け取れます。 |
| `store.progress(path)` | 同じ `ProjectStore` で実行中の進捗を取得します。`completed` は完了した `step()` の回数、`total` は全ステップ数です。実行中の処理がない場合や最初の進捗報告の前は `None` を返します。 |

`create` と `save` は、回路図とともに [方程式を導出する Python ファイル](physical-equations.md) と [シミュレーション用の `run.py`](simulation.md) を生成します。Read または Write を設定した場合は [`controller.py`](../guides/controller.md) も生成・更新します。初回生成時に `controller_code` があれば、`Controller.step()` にその処理を挿入します。`load` はファイルを変更せず、`controller.py` の手編集を回路図に取り込むこともありません。

`create`、`load`、`save` は `path`、`diagram`、`revision` を含む辞書を返します。次の保存には直前に返された `revision` を渡します。ファイルが別の操作で変更されていると `RevisionConflict` が発生します。Python で保存した内容は、ブラウザでプロジェクトを開き直すと反映されます。

実行中に同じ `ProjectStore` から同一プロジェクトに上書き保存や再実行を要求すると、`RevisionConflict` が発生します。[エディターでの保存待ち](../guides/editor.md#実行中の編集と保存)はブラウザ側で処理します。Python プロセスが異常終了した場合は `SimulationError` でエラーメッセージを取得できます。

## シミュレーションを実行する

保存したプロジェクトのフォルダを `runner.run()` に渡すと、現在の Python プロセスで計算し、プロジェクト内の `result.npz` に結果を保存します。戻り値の [`SimulationResult`](simulation.md#戻り値) からも各時刻の値を取得できます。昇圧コンバータでは、`controller.py` の PI 制御でパルス生成器のデューティー比を調整したときの出力電圧を次のように取得できます。外部から受け取った図やプロジェクトは、制御コードを含めて内容を確認し、信頼できるものだけを実行してください。

```python
from src.python_modelica.simulations import runner

result = runner.run("work/my_elec")
print(result.time[-1], result.variables["R1_v"][-1])  # 0.1 秒時点の瞬時電圧は約 20.44 V
print(result.variables["Pulse1_duty"][-1])  # 同じ時刻のデューティー比は約 0.397
```

- [フェーザ解析](simulation.md#フェーザ解析の結果)では `result.phasors` で電圧・電流の複素数、`result.frequency` で周波数 [Hz] を取得できます。`result.variables` は参照した変数の瞬時波形を返します。
- 1ステップずつ実行する場合は、[`generate_simulator()` で数値モデルを生成](simulation.md#数値計算用の-python-ファイルを生成する)し、[`SympyPhysicalSimulator.step()`](simulation.md#生成したモデルを1ステップずつ実行する) を呼び出します。
- 方程式を直接解く場合は、[`src.python_modelica.simulations.solver` の `SympyPhiscalSolver.solve()`](simulation.md#python-でソルバーを直接呼び出す) に方程式、計算条件、部品パラメータを渡します。この方法ではコントローラを実行しないため、パルス生成器は例に保存された一定のデューティー比 0.4 で動作します。

## 部品定義と回路図を検証する

[`blocks/electrical.py`](../../src/python_modelica/blocks/electrical.py) の `CATALOG` には各部品のライブラリ上のクラス名、名前の接頭辞、端子の一覧 `pins`、変数の初期値 `initial`、パラメータの既定値と単位が含まれます。例えば交流電圧源では `modelicaClass` が `Modelica.Electrical.Analog.Sources.SineVoltage`、JSON の `type` が `SineVoltage`、接頭辞 `prefix` が `Vac` です。

`pinDomains` は端子名ごとの種類を示します。例えば熱出力抵抗では `{"p": "electrical", "n": "electrical", "heatPort": "thermal"}` です。`validate_diagram` は有効な[回路図](diagram-format.md#部品とパラメータ)をそのまま返し、電気端子と熱端子の直接接続や不正な値がある場合は `ValueError` を送出します。

```python
import json
from pathlib import Path
from src.python_modelica import CATALOG, validate_diagram

print([component["type"] for component in CATALOG])
sample = Path("src/python_modelica/examples/boost.json")
diagram = validate_diagram(json.loads(sample.read_text(encoding="utf-8")))
print(len(diagram["connections"]))  # 11
```

サブシステムを[ライブラリ化](diagram-format.md#サブシステムとポート)したプロジェクトでは、`ProjectStore(Path("work")).load("my_model")["diagram"]` で参照先まで展開・検証した図を取得できます。`ProjectStore` は `src.python_modelica` からインポートします。直下の `diagram.json` 単体には参照先の内部配線は含まれません。
