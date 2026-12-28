# Python Modelica

Python Modelica は、ブロック図で物理システムをモデル化し、時間の経過に伴う変化をシミュレーションできるツールです。Windows アプリとブラウザで利用できます。

電気・熱・機械などの異なる分野の部品を組み合わせて、ひとつのモデルを作成できます。部品の端子をつなぐと、部品の特性と接続関係からシステムの方程式を自動で導出します。Python で制御ロジックを組み込み、計算結果を波形や 3D アニメーションで確認できます。

## はじめに

- [Windows アプリの入手と起動](documents/guides/windows.md)
- [ブラウザで使うための環境構築と起動](documents/guides/getting-started.md)
- [ドキュメント一覧](documents/README.md) — 操作方法、作例、仕様、開発手順

## 参考資料

[気体ドメイン](documents/guides/gas.md)の既定の定圧比熱表は [Modelica Standard Library](https://github.com/modelica/ModelicaStandardLibrary) の理想気体の物性式から計算しています。

熱液体ドメインの熱物性値については、一部FuelLibを参考に作成しています。

[FuelLib](https://github.com/NatLabRockies/FuelLib)

二相流体ドメインの熱物性値については、一部CoolPropを参考に作成しています。

[CoolProp](https://github.com/CoolProp/CoolProp)

## サポートと貢献

不具合の報告や機能の提案は GitHub の Issue でお知らせください。プルリクエストも歓迎します。大きな変更は事前に Issue でご相談のうえ、必要に応じて関連するテストを追加・更新してください。

## ライセンス

[MIT License](LICENSE.txt)
