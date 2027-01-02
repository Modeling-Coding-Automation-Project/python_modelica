# Python Modelica ドキュメント

[リポジトリの全体像](../README.md)

## 使い方

- [Windows アプリの起動と使い方](guides/windows.md) — 配布ファイルの入手、プロジェクトの保存先、計算と可視化
- [環境構築と起動](guides/getting-started.md) — Docker Compose、Dev Container、ローカル環境での起動と保存先の設定
- [エディターの操作](guides/editor.md) — プロジェクトの作成、部品の配置、配線、保存・復元、ショートカット
- [熱回路と電気部品の発熱](guides/thermal.md) — 物体の冷却、ヒートシンクの温度上昇、熱端子の接続、抵抗や半導体の発熱と遅れ
- [等温液体と油圧機器](guides/isothermal-liquid.md) — 圧力と体積流量、配管・弁の選択、油圧リフト、油圧ブレーキ、油圧ショベルの操作
- [熱液体の流れと熱輸送](guides/thermal-liquid.md) — 液体と濃度の選択、温度による物性の変化、温水によるタンクの加熱、[遠心力ガバナー](guides/thermal-liquid.md#遠心力ガバナー)
- [二相流体の作動流体と蒸発](guides/two-phase-fluid.md) — 冷媒の選び方、使用できる圧力範囲、水と R134a の加熱例、[地中熱源ヒートポンプ](guides/two-phase-fluid.md#地中熱源ヒートポンプ)、[火力発電](guides/two-phase-fluid.md#火力発電)
- [気体と熱交換・ジェット推進](guides/gas.md) — 3 成分の混合物性、温度依存の比熱表、EV の熱管理、燃焼室とノズル、吸気抵抗と戦闘機の燃料制御
- [並進運動と回転運動](guides/mechanics.md) — 質量と回転慣性を駆動するモデルの組み方、端子の向き、[摩擦クラッチとトルクコンバーター](guides/mechanics.md#動力伝達)、摩擦と接触
- [マルチボディと機構ビューア](guides/multibody.md) — 剛体の配置、[柔軟梁・ケーブル・ロープ](guides/multibody.md#柔軟梁ケーブルロープ)、ジョイント、閉ループ、接触力、固定翼力、[ジェット推力](guides/multibody.md#ジェット推力を接続する)と[吸気抵抗](guides/multibody.md#吸気抵抗を接続する)、カメラ操作と再生
- [Python でコントローラを実装する](guides/controller.md) — ログと終了条件、Read・Write、制御周期、`Controller.step()` の記述例と更新方法
- [計算結果の可視化](guides/viewer.md) — 各ドメインの波形、2点計測、HTML・CSV・PNG の書き出し

## エディターで開ける作例

**File → JSON を読み込む** で次のファイルを開き、プロジェクトを保存して実行します。四節リンクは **Example → マルチボディ → 四節リンク** からも開けます。

| 作例 | 確認できる動作 |
| --- | --- |
| [DCモータ](guides/dc-motor.json) | 電源投入後の電流と軸の角速度 |
| [質量・バネ・ダンパー](guides/mechanics.json) | 並進運動と回転運動の減衰振動 |
| [台車とアーム](guides/multibody.json) | 並進ジョイントと回転ジョイントをつないだ運動 |
| [四節リンク](../src/python_modelica/examples/four_bar.json) | 2 つの固定点を結ぶ閉ループの運動 |
| [球の落下と反発](guides/contact.json) | 床との隙間、接触時の法線力と反発高さ |

[戦闘機の飛行制御](guides/multibody.md#戦闘機の飛行制御)、[四輪ハイブリッド車 スキッドパッド](guides/multibody.md#四輪ハイブリッド車-スキッドパッド)、[四輪ハイブリッド車　ニュルブルクリンク](guides/multibody.md#四輪ハイブリッド車-ニュルブルクリンク)は **Example → マルチボディ** から開くと、保存時に 3D モデルもプロジェクトにコピーされます。

## リファレンス

- [ブロックリファレンス](reference/blocks.md) — ライブラリの分類から各ブロックのポート、アクロス変数、スルー変数、パラメータ、物理方程式を確認
- [回路図の JSON 形式](reference/diagram-format.md) — ブロックと接続の構造、端子、座標、部品ごとのパラメータ
- [SymPy による方程式の導出](reference/physical-equations.md) — 部品式、接続条件、微分代数方程式、剛体の運動方程式と拘束式
- [時間シミュレーション](reference/simulation.md) — 数値モデルの生成、固定・可変ステップの設定、ステップ実行、NPZ の保存と読み込み
- [Example の計算時間](reference/example-timings.md) — 第 1・2 段階の運動学・接触力の一括化前後とノーマル、Numba を比較
- [質量行列・荷重の一括化による効果](reference/example-timings-stage3.md) — 全 Example で第 3 段階の変更前後の C++ を比較
- [出力更新と波形記録の効率化による効果](reference/example-timings-stage4.md) — 第 4 段階の C++ の計算時間と全信号の照合結果
- [閉ループ拘束の一括計算による効果](reference/example-timings-stage5.md) — 第 5 段階の C++ の計算時間、拘束誤差と全信号の照合結果
- [閉ループ拘束の特異値分解を C++ で行う効果](reference/example-timings-svd.md) — 4 例の計算時間、再分解を省く条件と計算精度
- [Python API](reference/python-api.md) — エディターを起動せずにコンパイル・実行する方法、ブラウザの表示操作、プロジェクトの読み書き、回路図の検証

## 開発

- [開発とテスト](development/workflow.md) — ソースコードの構成、TypeScript のビルド、Python とブラウザのテスト
- [Windows アプリのビルド](development/windows.md) — GitHub Actions、ローカルビルド、初回起動時の実行環境の取得、動作検証
