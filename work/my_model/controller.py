"""Python Modelica controller.py"""


class Controller:
    # 保存時に step の引数と自動生成行が更新されます。
    def step(self, time):
        G1_V = 15.0  # 自動生成 ce6030a0db00
        G2_V = 0.0  # 自動生成 bd27c5d42fab
        G3_V = 0.0  # 自動生成 7ac4eeb068eb
        G4_V = 15.0  # 自動生成 6092ecd53564
        G5_V = 15.0  # 自動生成 9f2350a678d8
        G6_V = 0.0  # 自動生成 03c21c5af4f3
        # >>> 制御処理  # 自動生成 5428f94c3914
        # 50 Hz の 1 周期を 60° ずつ 6 区間に分ける。制御周期は 1 / (6 × 50) 秒。
        frequency = 50.0
        sector = round(time * 6 * frequency) % 6
        gate = 15.0

        # 上アームは U、V、W の順に 120° ずつ遅らせて 180° 導通させる。
        G1_V = gate if sector < 3 else 0.0
        G3_V = gate if (sector - 2) % 6 < 3 else 0.0
        G5_V = gate if (sector - 4) % 6 < 3 else 0.0

        # 下アームは同じ相の上アームと相補動作する。
        G2_V = gate - G1_V
        G4_V = gate - G3_V
        G6_V = gate - G5_V
        # <<< 制御処理
        return G1_V, G2_V, G3_V, G4_V, G5_V, G6_V  # 自動生成 cd857e78f34f
