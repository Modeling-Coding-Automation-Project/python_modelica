# 環境構築と起動

[ドキュメント一覧](../README.md)

利用する環境に合わせて、以下のいずれかの手順で起動します。コマンドはリポジトリのルートで実行します。

## Docker Compose

ホスト側のターミナルで実行します。

```sh
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml exec python_modelica_env python run_python_modelica.py
```

[Compose 設定](../../docker/docker-compose.yml) により、ホストの `127.0.0.1` でポート 5000 と 5001 が公開されます。リポジトリはコンテナの `/workspace` にマウントされ、既定の保存先 `/workspace/work/` はホストの `work/` に対応します。

## Dev Container

VS Code でリポジトリを Dev Container として開きます。環境設定を変更した場合はコンテナを再ビルドします。Python 仮想環境、Node.js、npm、TypeScript はコンテナに含まれ、ポート 5000 と 5001 が転送されます。

コンテナ内のターミナルで実行します。

```sh
python run_python_modelica.py
```

## ローカル環境

Python 3.10 以降、Node.js、npm を用意します。使用する Python 環境に Flask、SymPy、NumPy、SciPy、Plotly を、npm で TypeScript をインストールします。

```sh
python -m pip install "Flask>=3.0" sympy numpy scipy plotly
npm install -g typescript@5.9.3
python run_python_modelica.py
```

## 画面を開く

起動時に TypeScript がコンパイルされ、エディターと可視化画面が同じホストの別々のポートで起動します。ブラウザでそれぞれの画面を開けます。

| 画面 | 既定の URL | 用途 |
| --- | --- | --- |
| エディター | [http://127.0.0.1:5000/](http://127.0.0.1:5000/) | 回路図の作成、保存、シミュレーションの実行 |
| 可視化画面 | [http://127.0.0.1:5001/](http://127.0.0.1:5001/) | シミュレーション結果のグラフ表示 |

エディターでは「無題」の空のキャンバスでそのまま作図できます。**Example** をクリックすると、[エディター内の一覧](editor.md#サンプルを挿入する)から [**理想昇圧コンバータ**](controller.md) と [**ヒートシンク**](thermal.md) のどちらかを選べます。可視化画面は Python パッケージに同梱された `plotly.min.js` をローカルから読み込みます。

両方のサーバーを停止するには、起動したターミナルで `Ctrl+C` を押します。

## 保存先とポートを変更する

両画面で扱うプロジェクトの起点は、既定で Flask サーバー側の `work/` です。`--root` で共通の起点を変更できます。指定先が存在しなければ作成されます。`--host` も両画面に共通です。エディターのポートは `--port`、可視化画面のポートは `--viewer-port` で個別に指定します。

```sh
python run_python_modelica.py --root /path/to/projects --port 5000 --viewer-port 5001
```

この例では保存先を変更し、ポートは既定値を明示しています。別のポートを使う場合は、両画面に異なる番号を指定してください。コンテナでポートを変更した場合は、公開・転送設定も合わせてください。認証のないローカル開発用サーバーです。

次は [エディターの操作](editor.md) で、回路図を作成して保存する手順を確認できます。
