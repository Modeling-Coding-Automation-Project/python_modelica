# Windows アプリのビルド

[ドキュメント一覧](../README.md) · [Windows 版の操作ガイド](../guides/windows.md)

## GitHub Actions

### develop の検証

[Windows EXE tests](../../.github/workflows/windows-tests.yml) は `develop` へのプッシュごとに起動します。Actions から手動実行もできます。[Linux のテスト](../../.github/workflows/tests.yml) と並行して、次の順で Windows 版を検証します。

1. 配布版と[共通の手順](../../.github/actions/windows-build/action.yml)で EXE を一度ビルドします。通常起動とデバッグ起動でエディター、シミュレーション、波形表示を検査し、同梱の C++ コンパイラーによるビルドと再利用も確認します。
2. Python 4 ジョブとブラウザ 6 ジョブが同じ EXE を取得し、それぞれ独立した `windows-2022` 環境で起動します。ジョブ間で共有する `windows-test-exe` の保存期間は 1 日です。
3. 各ジョブは EXE が展開した環境にテストと検証用データをコピーし、組み込みの `python.exe` で pytest を実行します。テストツールは専用フォルダに追加し、配布版のライブラリを優先して読み込みます。ブラウザテストでは同梱の JavaScript を Playwright の Chromium で検証します。

起動テストでは Qt WebEngine の GPU アクセラレーションを無効にしています。実機の GPU やドライバーに依存する描画の確認は別途必要です。

### 配布用ビルド

[Windows application](../../.github/workflows/windows.yml) は GitHub Release の公開時と手動実行時に起動します。`windows-2022` ランナー上で TypeScript をコンパイルし、`bin/python_modelica.exe` を生成します。EXE だけを作業ツリー外にコピーし、起動と一連の操作を検証してから、次の構成を `python-modelica-windows-x64` という名前の成果物として公開します。

```text
bin/
  python_modelica.exe
README.md
LICENSE.txt
```

`README.md` には [Windows 版の操作ガイド](../guides/windows.md) が入ります。リリース公開時は、単体の `python_modelica.exe` と上記一式をまとめた `python-modelica-windows-x64.zip` を該当リリースにも添付します。

起動テストの後、`PATH` を展開先と Windows のシステムフォルダに限定し、組み込み Python で [smoke_cpp.py](../../src/windows/smoke_cpp.py) を実行します。**二重振子**、**三相マトリックスコンバータ**、**三相電圧形インバータ** の終了時刻を短くして [C++ モード](../reference/simulation.md#c-で行列計算を実行する) で計算し、各プロジェクトの `build` に拡張モジュール（`.pyd`）が生成されることを確認します。次に同梱コンパイラーを一時的に退避し、再実行時に同じモジュールを使って初回と同じ波形を得られることを確認します。

## Windows でローカルビルドする

Windows x64、Git、CPython 3.13.17 x64 と pip、Node.js 24 と npm、.NET Framework 4.8 の C# コンパイラーを使います。ビルド時に GitHub、Python.org、PyPI、npm レジストリへのアクセスが必要です。配布版は [C++ モード](../guides/windows.md#c-で行列計算を実行する) を含めてオフラインで動作します。

リポジトリ直下で PowerShell を開いて実行します。

```powershell
git submodule update --init
npx --yes --package typescript@5.9.3 tsc --project src/python_modelica
python src/windows/build.py
$test = Start-Process -FilePath .\bin\python_modelica.exe -ArgumentList '--smoke-test' -Wait -PassThru
$test.ExitCode
```

[`desktop_smoke.py`](../../src/python_modelica/desktop_smoke.py) は、フォルダ選択の応答に一時ディレクトリを使います。Qt 版のエディター内で **Example** を開いて昇圧コンバータを挿入し、日本語と空白を含むプロジェクトを保存して実行します。`result.npz` の生成と、別ウィンドウで選んだ `R1.v` の Plotly データを確認すると、終了コード 0 を返します。失敗時は `bin/python_modelica.log` を確認してください。通常起動では Windows のフォルダ選択、キャンセル、既存プロジェクトの再オープンも確認してください。

## 配布と起動の仕組み

- [build.py](../../src/windows/build.py) が CPython 3.13.17 の Windows 組み込み用配布パッケージを取得し、SHA-256 を照合します。[依存パッケージ](../../src/windows/requirements.txt) は Windows x64 の wheel から配置します。Qt WebEngine のプロセスとリソース、Plotly、コンパイル済み JavaScript、Python コード、テンプレートなどを ZIP にまとめ、ランチャーのリソースに埋め込みます。
- C++ モード用に pybind11 と、ビルドに使った CPython の `include` と `libs/python313.lib` を同梱します。`external_libraries` には各サブモジュールの `LICENSE.txt` と、`base_utility`、`base_math`、`python_math`、`base_matrix`、`python_numpy` の 5 フォルダを配置します。`python_numpy` には行列の型を生成する `numpy_deploy.py` も含まれます。
- LLVM-MinGW 20261215 の UCRT x64 版は配布 ZIP の SHA-256 を検証し、Clang、LLD、ヘッダー、ライブラリ、ライセンスを `llvm-mingw/` に格納します。組み込み Python は [cpp_build.py](../../src/python_modelica/simulations/cpp_build.py) から同梱の Clang を直接起動し、libc++ と libunwind を静的にリンクします。コンパイラーの配布 ZIP のハッシュとコンパイルオプションも、ビルド済みモジュールを再利用する際に照合します。
- [Launcher.cs](../../src/windows/Launcher.cs) は初回に ZIP の SHA-256 を確認し、`bin/_runtime` の一時フォルダへ展開します。展開完了後にハッシュ先頭 24 文字のフォルダ名へ変更します。次回はそのフォルダの Python を直接起動します。初回起動時に外部からのダウンロードは行いません。
- [desktop.py](../../src/python_modelica/desktop.py) がエディター、可視化画面、機構ビューアの Flask をループバックの空きポートで起動します。Qt WebEngine がローカルの各リクエストに起動ごとの識別子を付けます。3 画面で `EditorBridge` と `DesktopProjectStore` を共有し、ネイティブダイアログで指定した保存先とプロジェクトをセッション内で管理します。
- 同梱の `python313._pth` が標準ライブラリ、アプリと依存パッケージを指定します。プロジェクト内の `run.py` は同じ Python の別プロセスで実行します。Windows 版で生成する Python コードは展開先を記録せず、プロジェクト自身をモジュール検索先に加えます。ソース版と Windows 版を切り替えた際は、数値モデルを再生成します。

## 依存関係を更新するとき

CPython を変更するときはワークフロー、ビルドスクリプト内のバージョンと公式配布 ZIP の SHA-256 を合わせます。マイナーバージョンを変える場合は ABI、標準ライブラリ ZIP 名、`._pth` 名、`.lib` 名、依存 wheel の対応状況も確認します。Qt を更新した場合は WebEngine、プラグイン、ランタイム DLL、ライセンスファイルが含まれることを確認し、配布 EXE の動作検証を再実行します。

LLVM-MinGW を更新するときは `build.py` の `LLVM_MINGW`、`LLVM_SHA256` と `extract_compiler` のファイル一覧を確認し、Windows application を手動実行して検証します。
