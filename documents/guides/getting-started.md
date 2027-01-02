# 環境構築と起動

[ドキュメント一覧](../README.md)

利用する環境に合わせて、以下のいずれかの手順で起動します。コマンドはリポジトリのルートで実行します。

## Docker Compose

ホスト側のターミナルで実行します。

```sh
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml exec python_modelica_env python run_python_modelica.py
```

[Compose 設定](../../docker/docker-compose.yml) により、ホストの `127.0.0.1` でポート 5000、5001、5002 が公開されます。リポジトリはコンテナの `/workspace` にマウントされ、既定の保存先 `/workspace/work/` はホストの `work/` に対応します。

機構ビューアの MP4 出力に NVIDIA GPU を使う場合は、Docker から GPU を利用できるホストで [NVIDIA 用の追加設定](../../docker/docker-compose.nvidia.yml) を併用します。次のコマンドで FFmpeg を追加したイメージをビルドし、コンテナから GPU を 1 台使えるようにします。GPU のない環境では上の通常の起動手順を使ってください。

```sh
docker compose -f docker/docker-compose.yml -f docker/docker-compose.nvidia.yml up -d --build
docker compose -f docker/docker-compose.yml -f docker/docker-compose.nvidia.yml exec python_modelica_env python run_python_modelica.py
```

## Dev Container

VS Code でリポジトリを Dev Container として開きます。環境設定を変更した場合はコンテナを再ビルドします。Python 仮想環境、Node.js、npm、TypeScript はコンテナに含まれ、ポート 5000、5001、5002 が転送されます。

ホスト上の Docker で一時コンテナを起動し、NVIDIA GPU にアクセスできるか確認します。利用できる場合は GPU 1 台と動画エンコード用 FFmpeg を有効にし、確認に失敗した場合はログに理由を表示して通常の CPU 環境を使います。初回の確認には `ubuntu:26.04` イメージの取得が必要な場合があります。Docker 自体やイメージの取得に失敗した場合は起動を中止します。GPU の状態が変わった場合は Dev Container を再ビルドしてください。

コンテナ内のターミナルで実行します。

```sh
python run_python_modelica.py
```

## ローカル環境

Python 3.10 以降、Node.js、npm を用意します。使用する Python 環境に Flask、SymPy、NumPy、SciPy、Plotly を、npm で TypeScript をインストールします。

```sh
python -m pip install "Flask>=3.0" sympy numpy scipy plotly assimp_py==1.2.0
python -m pip install -r tools/requirements-help.txt
npm install -g typescript@5.9.3
python run_python_modelica.py
```

[アクセラレータ（Numba）](../reference/simulation.md#numba-で数値計算を高速化する) を選ぶ場合は、同じ Python 環境に `python -m pip install numba` で Numba もインストールします。

[機構ビューアの動画出力](multibody.md#動画を出力する) を使う場合は、アプリを起動する環境に次のパッケージを追加します。Windows 配布版では初回起動時に自動で取得します。Docker イメージには含まれています。

```sh
python -m pip install Pillow imageio-ffmpeg==0.6.0
```

MP4 の GPU 圧縮には、H.264 の NVENC に対応した NVIDIA GPU、ドライバー、`h264_nvenc` を利用できる FFmpeg が必要です。Windows 配布版では初回起動時に `imageio-ffmpeg` とともに FFmpeg を取得します。Linux で同梱版が NVENC を使えない場合は `PATH` 上の `ffmpeg` も自動で試します。使用する FFmpeg を指定する場合は起動前に環境変数 `IMAGEIO_FFMPEG_EXE` に実行ファイルのパスを設定します。コンテナでは、その中から GPU と動画エンコード用のドライバーを利用できる構成にしてください。NVENC が使えない場合は CPU で出力できます。

## C++ モードの準備

[Windows 配布版](windows.md#c-で行列計算を実行する) では、初回起動時にコンパイラーと必要なライブラリを自動でダウンロードします。追加の準備は不要です。

[アクセラレータ（C++）](../reference/simulation.md#c-で行列計算を実行する) をソースから使う場合は、リポジトリのルートで次のコマンドを実行し、行列計算に使う 3 つのサブモジュールを `external_libraries/` に取得します。リポジトリの更新後も同じコマンドでバージョンを合わせます。

```sh
git submodule update --init
```

**アクセラレータ（C++）** を選んだとき、必要なファイルが見つからない場合は、選択欄の下に不足しているサブモジュール名が表示されます。上記のコマンドを実行してから **再確認** を押すと、エディターを開いたまま取得結果を確認できます。

ビルドには CMake 3.18 以降、C++17 対応のコンパイラー、実行する Python と同じバージョンの開発用ファイル、pybind11 が必要です。

- **Docker Compose と Dev Container** では、ホストで上記のコマンドを実行します。ビルドツールと pybind11 はイメージに含まれます。
- **Ubuntu** で標準の Python を使う場合は `sudo apt install build-essential cmake python3-dev` を実行し、アプリを起動する Python 環境に `python -m pip install pybind11` で pybind11 を追加します。
- **Windows** でソースから使う場合は、例えば Visual Studio 2022 Build Tools の「C++ によるデスクトップ開発」で MSVC と Windows SDK をインストールし、CMake 3.21 以降の `cmake` を `PATH` から実行できるようにします。Python の開発用ヘッダーとライブラリを含む構成で Python をインストールし、`python -m pip install pybind11` を実行します。

## 画面を開く

起動時に TypeScript がコンパイルされ、エディター、可視化画面、機構ビューアが同じホストの別々のポートで起動します。ブラウザでそれぞれの画面を開けます。

| 画面 | 既定の URL | 用途 |
| --- | --- | --- |
| エディター | [http://127.0.0.1:5000/](http://127.0.0.1:5000/) | 回路図の作成、保存、シミュレーションの実行 |
| 可視化画面 | [http://127.0.0.1:5001/](http://127.0.0.1:5001/) | シミュレーション結果のグラフ表示 |
| [機構ビューア](multibody.md) | [http://127.0.0.1:5002/](http://127.0.0.1:5002/) | 保存したボディの初期姿勢の確認と運動の再生 |

どの画面でもメニューバー末尾の **Help** をクリックすると、[ドキュメントの目次](../README.md) が別のタブに開きます。初回に生成された `build/help/documents/README.html` は、サーバーを停止した後もブラウザで直接開けます。別の PC で読む場合は `build/help` フォルダごとコピーしてください。

エディターでは「無題」の空のキャンバスでそのまま作図できます。**Example** をクリックすると、[エディター内の一覧](editor.md#サンプルを挿入する)から電気・三相交流・熱・並進運動・回転運動・マルチボディ・等温液体・熱液体・二相流体の作例を選べます。可視化画面は Python パッケージに同梱された `plotly.min.js` をローカルから読み込みます。

Windows のブラウザから Dev Container 内のエディターを開いて白い画面のままになる場合は、ターミナルに 3 つの URL が表示されてから、VS Code の「ポート」で 5000 番に対応するローカルアドレスを開いてください。Firefox では `Ctrl+Shift+E` でネットワークモニターを開き、`Ctrl+F5` で再読み込みすると、最初の HTML と `/static/build/app.js` の読み込み状況を確認できます。初期化後に `/api/events` が接続中のままになるのは正常です。

すべてのサーバーを停止するには、起動したターミナルで `Ctrl+C` を押します。

## 起動時にプロジェクトを開く

保存済みのプロジェクトを開くには、`diagram.json` のあるフォルダを指定します。絶対パスと、コマンドを実行する場所からの相対パスを使えます。

```sh
python run_python_modelica.py "work/回路 1"
```

ブラウザでエディターの URL を開くと、そのプロジェクトの最新の保存内容が表示されます。フォルダを省略すると、従来どおり「無題」で始まります。`diagram.json` がない場合や内容が不正な場合は、ターミナルにエラーを表示して起動を中止します。

`work/` の外にあるプロジェクトを指定した場合、3 画面で扱える範囲はそのフォルダ内に限られます。同じ階層のプロジェクトも扱う場合は、次のように共通の保存先を `--root` で指定します。起動時に開くプロジェクトもその中に置いてください。

```sh
python run_python_modelica.py --root /path/to/projects "/path/to/projects/回路 1"
```

## 保存先とポートを変更する

ブラウザ版の 3 画面で扱えるプロジェクトは、Flask サーバー側の `--root` 以下に限られます。既定の保存先はリポジトリ直下の `work/` です。指定先が存在しなければ作成されます。

3 画面共通の待ち受けアドレスは `--host` で指定します。省略時は環境変数 `PYTHON_MODELICA_HOST`、未設定なら `127.0.0.1` を使います。Docker Compose ではコンテナ内で `0.0.0.0` に設定し、ホストの `127.0.0.1` にポートを公開します。ポートはエディターに `--port`、可視化画面に `--viewer-port`、機構ビューアに `--mechanism-port` を指定します。

```sh
python run_python_modelica.py --root /path/to/projects --port 5000 --viewer-port 5001 --mechanism-port 5002
```

この例では保存先を変更し、ポートは既定値を明示しています。別のポートを使う場合は、各画面に異なる番号を指定してください。コンテナでポートを変更した場合は、公開・転送設定も合わせてください。認証のないローカル開発用サーバーです。

次は [エディターの操作](editor.md) で、回路図を作成して保存する手順を確認できます。
