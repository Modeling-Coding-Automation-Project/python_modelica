# Windows アプリのビルド

[ドキュメント一覧](../README.md) · [Windows 版の操作ガイド](../guides/windows.md)

## GitHub Actions

### develop の検証

[Windows EXE tests](../../.github/workflows/windows-tests.yml) は `develop` へのプッシュごとに起動します。Actions から手動実行もできます。[Linux のテスト](../../.github/workflows/tests.yml) と並行して、次の順で Windows 版を検証します。

1. 配布版と[共通の手順](../../.github/actions/windows-build/action.yml)で EXE を一度ビルドします。通常起動で実行環境をダウンロードし、デバッグ起動でその環境を再利用します。エディター、シミュレーション、波形表示に加え、取得した C++ コンパイラーによるビルドと生成したモジュールの再利用も確認します。
2. Python 4 ジョブとブラウザ 6 ジョブが同じ EXE を取得し、それぞれ独立した `windows-2022` 環境で起動します。各ジョブのランナーが外部ソフトウェアを配布元から取得します。ジョブ間で共有する `windows-test-exe` の保存期間は 1 日です。
3. 各ジョブは EXE が作成した実行環境にテストと検証用データをコピーし、その環境の `python.exe` で pytest を実行します。テストツールは専用フォルダに追加し、配布版のライブラリを優先して読み込みます。ブラウザテストでは同梱の JavaScript を Playwright の Chromium で検証します。

起動テストでは Qt WebEngine の GPU アクセラレーションを無効にしています。実機の GPU やドライバーに依存する描画の確認は別途必要です。

### 配布用ビルド

[Windows application](../../.github/workflows/windows.yml) は GitHub Release の公開時と手動実行時に起動します。`windows-2022` ランナー上で TypeScript をコンパイルし、`bin/python_modelica.exe` を生成します。EXE だけを作業ツリー外にコピーし、起動と一連の操作を検証してから、次の構成を `python-modelica-windows-x64` という名前の成果物として公開します。

```text
bin/
  python_modelica.exe
README.md
LICENSE.txt
```

`README.md` には [Windows 版の操作ガイド](../guides/windows.md) が入ります。リリース公開時は、単体の `python_modelica.exe` と上記一式をまとめた `python-modelica-windows-x64.zip` を該当リリースにも添付します。起動テストで作成した `_runtime` とダウンロードした外部ファイルは、どちらの成果物にも含めません。

起動テストの後、`PATH` を実行環境と Windows のシステムフォルダに限定し、取得した Python で [smoke_cpp.py](../../src/windows/smoke_cpp.py) を実行します。**二重振子**、**直方体の落下と衝突**、**三相マトリックスコンバータ**、**三相電圧形インバータ** の終了時刻を短くして [C++ モード](../reference/simulation.md#c-で行列計算を実行する) で計算し、各プロジェクトの `build` に拡張モジュール（`.pyd`）が生成されることを確認します。次にコンパイラーを一時的に退避し、再実行時に同じモジュールを使って初回と同じ波形を得られることを確認します。

## Windows でローカルビルドする

Windows x64、Git、CPython 3.13.17 x64、Node.js 24 と npm、.NET Framework 4.8 の C# コンパイラーを使います。ビルド時は GitHub と npm レジストリに加え、wheel の取得先を調べるため PyPI にも接続します。起動テストには [実行環境の取得先](#配布と起動の仕組み) への接続も必要です。

リポジトリ直下で PowerShell を開いて実行します。ビルド時にサブモジュールのファイルを照合用に読み取るため、先に `git submodule update --init` を実行します。

```powershell
git submodule update --init
python -m pip install -r tools/requirements-help.txt
npx --yes --package typescript@5.9.3 tsc --project src/python_modelica
python src/windows/build.py
$test = Start-Process -FilePath .\bin\python_modelica.exe -ArgumentList '--smoke-test' -Wait -PassThru
$test.ExitCode
```

[`desktop_smoke.py`](../../src/python_modelica/desktop_smoke.py) は、フォルダ選択の応答に一時ディレクトリを使います。Qt 版のエディター内で **Example** を開いて昇圧コンバータを挿入し、日本語と空白を含むプロジェクトを保存して実行します。`result.npz` の生成と、別ウィンドウで選んだ `R1.v` の Plotly データを確認すると、終了コード 0 を返します。失敗時は `bin/python_modelica.log` を確認してください。通常起動では Windows のフォルダ選択、キャンセル、既存プロジェクトの再オープンも確認してください。

ビルド時に [ヘルプの HTML](workflow.md#ヘルプの生成) を生成し、アプリ内の `src/help` に格納します。ヘルプの変換用パッケージはビルド環境でのみ使用します。起動テストではシミュレーション結果画面から **Help** を開き、目次が表示されることも確認します。

## 配布と起動の仕組み

[build.py](../../src/windows/build.py) はアプリの Python コード、コンパイル済み JavaScript、テンプレート、作例、データ、初回セットアップ用のコードと依存関係の一覧（`downloads.json`）をまとめてランチャーに埋め込みます。PyPI のメタデータから [requirements.txt](../../src/windows/requirements.txt) の SHA-256 に一致する wheel の URL を選びます。Python 本体や Qt、FFmpeg、コンパイラーなどの外部バイナリは、利用者の PC で初回起動時に取得します。

[Launcher.cs](../../src/windows/Launcher.cs) が EXE と同じ階層の `_runtime` 内に一時フォルダを作り、一覧にあるファイルを順に取得・検証します。進捗画面には受信量を表示し、検証が済んだものを完了一覧に加えます。すべての検証後に CPython とアプリを展開し、[bootstrap.py](../../src/windows/bootstrap.py) が Clang の配置と、取得済み wheel からのオフラインインストールを行います。

| 取得先 | 取得するもの | 用途 |
| --- | --- | --- |
| NuGet（`api.nuget.org`） | CPython 3.13.17 x64 の `python` パッケージ | Python、pip、C++ モードで使う `include` と `libs/python313.lib` |
| PyPI（`pypi.org`、`files.pythonhosted.org`） | [依存パッケージ](../../src/windows/requirements.txt) の wheel | Qt WebEngine、数値計算、波形表示、動画出力、pybind11 など |
| GitHub Releases | LLVM-MinGW 20261215 の UCRT x64 版 | Clang、LLD、ヘッダー、ライブラリなどを `llvm-mingw/` に配置 |
| GitHub（`codeload.github.com`） | `base_utility_cpp`、`python_math_to_cpp`、`python_numpy_to_cpp` の指定コミット | 行列計算のヘッダーと `numpy_deploy.py` などを `external_libraries/` に配置 |

CPython と LLVM-MinGW の配布ファイル、および各 wheel は SHA-256 を照合します。サブモジュールはビルド時に `HEAD` が指すコミットから必要な各ファイルの SHA-256 を求め、初回起動時に GitHub から取得したファイルと照合します。ローカルでサブモジュールを編集しただけでは配布版に反映されません。

すべての準備が完了したら、一時フォルダから `_runtime` 内のアプリのハッシュに対応するフォルダに実行環境を移します。同じ EXE の次回起動時にはその環境を使うので、[C++ モード](../guides/windows.md#c-で行列計算を実行する) を含めてオフラインで動作します。

ランチャーは初回セットアップ後も次回以降も、Python の起動中に進捗バー付きのウィンドウを表示します。Qt WebEngine が最初のページを読み込むと、`desktop.py` はエディターを表示して標準出力でランチャーに通知します。ランチャーは通知を受け取るか、Python が起動途中で終了すると、起動中のウィンドウを閉じます。

- [cpp_build.py](../../src/python_modelica/simulations/cpp_build.py) は取得した Clang を直接起動し、libc++ と libunwind を静的にリンクします。コンパイラーの配布 ZIP のハッシュとコンパイルオプションも、ビルド済みモジュールを再利用する際に照合します。
- [desktop.py](../../src/python_modelica/desktop.py) がエディター、可視化画面、機構ビューアの Flask をループバックの空きポートで起動します。Qt WebEngine がローカルの各リクエストに起動ごとの識別子を付けます。3 画面で `EditorBridge` と `DesktopProjectStore` を共有し、ネイティブダイアログで指定した保存先とプロジェクトをセッション内で管理します。
- 実行環境の `python313._pth` が標準ライブラリ、アプリと依存パッケージを指定します。プロジェクト内の `run.py` は同じ Python の別プロセスで実行します。Windows 版で生成する Python コードは展開先を記録せず、プロジェクト自身をモジュール検索先に加えます。ソース版と Windows 版を切り替えた際は、数値モデルを再生成します。

## 依存関係を更新するとき

- CPython のバージョンを変更するときは、ワークフローの設定と NuGet パッケージのバージョン、SHA-256 を合わせます。マイナーバージョンを変える場合は ABI、`._pth` 名、`.lib` 名、依存 wheel の対応状況も確認します。
- Python パッケージを変更するときは、対象の CPython と Windows x64 に対応する wheel を選び、`requirements.txt` のバージョンと SHA-256 を更新します。Qt を更新した場合は WebEngine、プラグイン、ランタイム DLL、ライセンスファイルを確認します。
- LLVM-MinGW を変更するときは配布 ZIP のバージョンと SHA-256、展開対象のファイル一覧を更新します。サブモジュールを変更するときは、このリポジトリに記録したコミットを GitHub から取得できることを確認します。

更新後は **Windows application** を手動で実行し、新しい実行環境の作成と再利用を検証します。
