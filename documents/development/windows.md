# Windows アプリのビルド

[ドキュメント一覧](../README.md) · [Windows 版の操作ガイド](../guides/windows.md)

## GitHub Actions

[Windows application](../../.github/workflows/windows.yml) は GitHub Release の公開時と手動実行時に起動します。`windows-2022` ランナー上で TypeScript をコンパイルし、`bin/python_modelica.exe` を生成します。EXE だけを作業ツリー外にコピーし、起動と一連の操作を検証してから、次の構成を `python-modelica-windows-x64` という名前の成果物として公開します。

```text
bin/
  python_modelica.exe
README.md
LICENSE.txt
```

`README.md` には [Windows 版の操作ガイド](../guides/windows.md) が入ります。リリース公開時は、単体の `python_modelica.exe` と上記一式をまとめた `python-modelica-windows-x64.zip` を該当リリースにも添付します。

起動テストの後、展開した Python を使って **二重振子** の例を [C++ モード](../reference/simulation.md#c-で行列計算を実行する) で実行します。プロジェクトの `build` に拡張モジュール（`.pyd`）が生成されることも確認します。

## Windows でローカルビルドする

Windows x64、Git、CPython 3.13.17 x64 と pip、Node.js 24 と npm、.NET Framework 4.8 の C# コンパイラーを使います。ビルド時に GitHub、Python.org、PyPI、npm レジストリへのアクセスが必要です。利用者の PC で CMake と C++17 対応の x64 コンパイラーが必要なのは、[C++ モードを使う場合](../guides/windows.md#c-で行列計算を実行する)だけです。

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

- [build.py](../../src/windows/build.py) が [CPython 3.13.17](https://www.python.org/downloads/release/python-31317/) の [Windows 組み込み用配布](https://docs.python.org/3.13/using/windows.html#the-embeddable-package) を取得し、SHA-256 を照合します。[依存パッケージ](../../src/windows/requirements.txt) は Windows x64 の wheel から配置します。[Qt WebEngine のプロセスとリソース](https://doc.qt.io/qtwebengine/qtwebengine-deploying.html)、Plotly、コンパイル済み JavaScript、Python コード、テンプレートなどを ZIP にまとめ、ランチャーのリソースに埋め込みます。
- C++ モード用に pybind11 と、ビルドに使った CPython の `include` と `libs/python313.lib` を同梱します。`external_libraries` には各サブモジュールの `LICENSE.txt` と、`base_utility`、`base_math`、`python_math`、`base_matrix`、`python_numpy` の 5 フォルダを配置します。`python_numpy` には行列の型を生成する `numpy_deploy.py` も含まれます。
- [Launcher.cs](../../src/windows/Launcher.cs) は初回に ZIP の SHA-256 を確認し、`bin/_runtime` の一時フォルダへ展開します。展開完了後にハッシュ先頭 24 文字のフォルダ名へ変更します。次回はそのフォルダの Python を直接起動します。初回起動時に外部からのダウンロードは行いません。
- [desktop.py](../../src/python_modelica/desktop.py) がエディター、可視化画面、機構ビューアの Flask をループバックの空きポートで起動します。Qt WebEngine がローカルの各リクエストに起動ごとの識別子を付けます。エディターと可視化画面は `EditorBridge` を、3 画面は `DesktopProjectStore` を共有し、ネイティブダイアログで指定した保存先とプロジェクトをセッション内で管理します。
- 同梱の `python313._pth` が標準ライブラリ、アプリと依存パッケージを指定します。プロジェクト内の `run.py` は同じ Python の別プロセスで実行します。Windows 版で生成する Python コードは展開先を記録せず、プロジェクト自身をモジュール検索先に加えます。ソース版と Windows 版を切り替えた際は、数値モデルを再生成します。

## 依存関係を更新するとき

CPython を変更するときはワークフロー、ビルドスクリプト内のバージョンと公式配布 ZIP の SHA-256 を合わせます。マイナーバージョンを変える場合は ABI、標準ライブラリ ZIP 名、`._pth` 名、`.lib` 名、依存 wheel の対応状況も確認します。Qt を更新した場合は WebEngine、プラグイン、ランタイム DLL、ライセンスファイルが含まれることを確認し、配布 EXE の動作検証を再実行します。
