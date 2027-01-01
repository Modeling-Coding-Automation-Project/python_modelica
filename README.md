# Python Modelica

Python Modelica は、ブロック図で物理システムをモデル化し、時間の経過に伴う変化をシミュレーションできるツールです。Windows アプリとブラウザで利用できます。

電気・熱・機械などの異なる分野の部品を組み合わせて、ひとつのモデルを作成できます。部品の端子をつなぐと、部品の特性と接続関係からシステムの方程式を自動で導出します。Python で制御ロジックを組み込み、計算結果を波形や 3D アニメーションで確認できます。

## はじめに

- [Windows アプリの入手と起動](documents/guides/windows.md) — 初回起動時にインターネット接続が必要です。
- [ブラウザで使うための環境構築と起動](documents/guides/getting-started.md)
- [Python API でプロジェクトをコンパイル・実行する](documents/reference/python-api.md) — エディターを起動せずに、ターミナルで進捗を確認できます。
- [ドキュメント一覧](documents/README.md) — 操作方法、作例、仕様、開発手順

## 参考資料

- [FuelLib](https://github.com/NatLabRockies/FuelLib) — 等温液体と熱液体で、ジェット燃料の物性値の一部に使用しています。
- [CoolProp](https://github.com/CoolProp/CoolProp) — 等温液体、熱液体、二相流体の物性値の一部に使用しています。
- [OpenStreetMap](https://www.openstreetmap.org/) — 本デモの自動車走行コース、電車走行コースは、OpenStreetMapの情報を用いています。
- [国土地理院](https://www.gsi.go.jp/) - 本デモの電車走行コースは、国土地理院の情報を用いています。
- [Franka Emika Panda](https://github.com/frankarobotics/franka_description) - 本デモのロボットアームは、Franka Emika Pandaのモデル情報を用いています。

## サポートと貢献

不具合の報告や機能の提案は GitHub の Issue でお知らせください。プルリクエストも歓迎します。大きな変更は事前に Issue でご相談のうえ、必要に応じて関連するテストを追加・更新してください。

## ライセンス

本体には [MIT License](LICENSE.txt) を適用しています。Windows 版が初回起動時に取得する外部ソフトウェアには、それぞれのライセンスが適用されます。
