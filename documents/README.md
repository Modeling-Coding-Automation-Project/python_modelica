# Python Modelica ドキュメント

[リポジトリの全体像](../README.md)

## 使い方

- [Windows アプリの起動と使い方](guides/windows.md) — 配布ファイルの入手、プロジェクトの保存先、計算と可視化
- [環境構築と起動](guides/getting-started.md) — Docker Compose、Dev Container、ローカル環境での起動と保存先の設定
- [エディターの操作](guides/editor.md) — プロジェクトの作成、部品の配置、配線、保存・復元、ショートカット
- [熱回路と電気回路を組み合わせる](guides/thermal.md) — 熱端子の接続、温度と熱流量、熱出力抵抗の発熱と遅れ
- [Python でコントローラを実装する](guides/controller.md) — Read・Write、制御周期、`Controller.step()` の記述例と更新方法
- [計算結果の可視化](guides/viewer.md) — 電圧・電流・温度・熱流量のグラフ、2点計測、HTML・CSV・PNG の書き出し

## リファレンス

- [回路図の JSON 形式](reference/diagram-format.md) — ブロックと接続の構造、端子、座標、部品ごとのパラメータ
- [SymPy による方程式の導出](reference/physical-equations.md) — 自動生成のタイミング、部品式、接続条件、微分代数方程式と補助式
- [時間シミュレーション](reference/simulation.md) — 数値モデルの生成、積分法の選択、ステップ実行、NPZ の保存と読み込み
- [Python API](reference/python-api.md) — ブラウザの表示操作、プロジェクトの読み書きと実行、回路図の検証

## 開発

- [開発とテスト](development/workflow.md) — ソースコードの構成、TypeScript のビルド、Python とブラウザのテスト
- [Windows アプリのビルド](development/windows.md) — GitHub Actions、ローカルビルド、同梱する実行環境、動作検証

## 文書を追加するとき

操作手順は `guides/`、データ形式や API の仕様は `reference/`、開発者向けの手順は `development/` に、話題ごとに Markdown ファイルを置きます。この一覧に相対リンクを追加すると、リポジトリ直下の README を変更せずに案内できます。
