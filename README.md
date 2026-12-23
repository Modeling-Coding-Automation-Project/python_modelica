# Python Modelica

Python Modelica は、[Windows アプリ](documents/guides/windows.md)と[ブラウザ](documents/guides/getting-started.md)で使えるプラントモデリングツールです。OpenModelica の表現を参考に、電気回路、[三相交流と PMSM](documents/guides/editor.md#三相交流で-pmsm-を駆動する)、熱回路、[並進・回転の機械系](documents/guides/mechanics.md)、[3 次元のマルチボディ機構](documents/guides/multibody.md)を作図できます。部品の端子を接続するときに信号の向きを指定する必要はありません。

[部品ライブラリ](documents/guides/editor.md#ライブラリから部品を探す)には、電源、抵抗、[変圧器](documents/guides/editor.md#変圧器で交流電圧を下げる)、理想スイッチ、熱源、熱質量、並進質量、回転慣性、バネなどがあります。メニューバーの **Example** から [昇圧コンバータの PI 制御](documents/guides/controller.md)、[LLC共振コンバータ](documents/guides/editor.md#llc共振コンバータ)、[三相電圧形インバータの PWM 制御](documents/guides/editor.md#三相電圧形インバータの-pwm-制御)、[PMSMの回転数制御](documents/guides/controller.md#pmsmの回転数制御)、[物体の冷却とヒートシンクの温度変化](documents/guides/thermal.md)、[並進と回転の減衰振動](documents/guides/mechanics.md)、[直方体の落下と衝突](documents/guides/multibody.md#傾けた直方体を水平な床に落とす)、[二重振子の減衰振動](documents/guides/multibody.md#二重振子の減衰振動を見る)、[四節リンクの閉ループ運動](documents/guides/multibody.md#閉ループを組む)、[回転型倒立振子の直立制御](documents/guides/controller.md#回転型倒立振子を直立させる) を試せます。

回路図は JSON で保存・復元できます。プロジェクトを保存すると、[SymPy で回路の方程式を導出する Python ファイル](documents/reference/physical-equations.md) が自動生成されます。陽的に解ける回路は、[シミュレーションを実行](documents/reference/simulation.md)し、NPZ 形式の計算結果を[グラフ表示](documents/guides/viewer.md)できます。機構ビューアでは、[スライダと回転アーム](documents/guides/multibody.json)などの初期姿勢を確認し、計算後の動きを再生できます。Modelica の `.mo` ファイルの入出力は未対応です。

## リポジトリ構成

| 場所 | 役割 |
| --- | --- |
| [run_python_modelica.py](run_python_modelica.py) | エディター、波形の可視化画面、機構ビューアの起動スクリプト |
| [bin/](bin/) | Windows 版のビルド先。EXE は GitHub Actions の成果物として配布 |
| [src/](src/) | Python・Flask のバックエンドと TypeScript のブラウザエディター |
| [tests/](tests/) | 物理モデル、シミュレーション、API、ブラウザ操作などの[テストの分類と実行方法](documents/development/workflow.md#テスト) |
| [docker/](docker/)・[.devcontainer/](.devcontainer/) | 開発環境の設定 |
| [work/](work/) | プロジェクトの既定の保存先 |
| [documents/](documents/README.md) | 操作ガイド、仕様、開発者向けの文書 |

操作方法や開発手順は [ドキュメント一覧](documents/README.md) からお読みください。


## サポート

新規にissueを作成して、詳細をお知らせください。

## 貢献

コミュニティからのプルリクエストを歓迎します。もし大幅な変更を考えているのであれば、提案する修正についての議論を始めるために、issueを開くことから始めてください。

また、プルリクエストを提出する際には、関連するテストが必要に応じて更新または追加されていることを確認してください。

## ライセンス

[MIT License](./LICENSE.txt)
