"""Refresh catalog tables in the Japanese block reference.

Run python bin/block_reference.py from the repository. Each Markdown file's
text after the equations heading is hand-written and stays intact. To add a
block, create its Markdown file with that heading and its equations first.
"""

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["PYTHON_MODELICA_LANG"] = "ja"

from src.python_modelica.blocks import gas, gears, linear_drives, liquid, multibody, nonlinear_mechanics, power, sensors, tire
from src.python_modelica.blocks.electrical import (
    AC_MOTOR_STATES, CATALOG, FLUID_TRANSFERS, PORT, SUBSYSTEM, electrical_model,
)
from src.python_modelica.i18n import messages
from src.python_modelica.simulations.signals import signals as recorded_signals


BASE = ROOT / "documents/reference"
EQUATIONS = "## 内部の物理方程式"
CATEGORIES = {
    ("Thermal", "Sources"): "ThermalSources",
    ("Mechanics", "Components"): "MechanicalComponents",
    ("Mechanics", "Sources"): "MechanicalSources",
    ("MultiBody", "Sources"): "MechanicalSources",
    ("IsothermalLiquid", "Sources"): "LiquidSources",
    ("Gas", "Sources"): "LiquidSources",
    ("ThermalLiquid", "Sources"): "LiquidSources",
    ("TwoPhaseFluid", "Sources"): "LiquidSources",
}
# Connection variables belong to a port. Result keys often denote a difference
# between two ports, a net effort, or a stream value and are listed separately.
DOMAINS = {
    "electrical": ("電気", "電位 [V]", "電流 [A]"),
    "threePhase": ("三相交流", "各相の電位 [V]", "各相の電流 [A]"),
    "thermal": ("熱", "温度 [K]", "熱流量 [W]"),
    "translational": ("並進運動", "位置 [m]、速度 [m/s]", "力 [N]"),
    "rotational": ("回転運動", "角度 [rad]、角速度 [rad/s]", "トルク [N·m]"),
    "multibody": ("マルチボディ", "位置 [m]、姿勢（単位クオータニオン）", "力 [N]、トルク [N·m] の各3成分"),
    "isothermalLiquid": ("等温液体", "ゲージ圧 [Pa]", "体積流量 [m³/s]"),
    "gas": ("気体", "絶対圧 [Pa]", "質量流量 [kg/s]、エンタルピー流量 [W]"),
    "thermalLiquid": ("熱液体", "ゲージ圧 [Pa]", "体積流量 [m³/s]、エンタルピー流量 [W]"),
    "twoPhaseFluid": ("二相流体", "絶対圧 [Pa]、比内部エネルギー [J/kg]", "質量流量 [kg/s]、エネルギー流量 [W]"),
}
RULES = {
    None: "有限の実数", "positive": "正", "nonnegative": "0 以上", "atLeastOne": "1 以上",
    "nonpositive": "0 以下", "directionality": "0 双方向、1 一方向", "initialLock": "0 解放、1 締結",
    "parameterization": "0 多項式、1 ルックアップテーブル", "symmetry": "0 正負対称、1 正負を個別に指定",
    "interpolation": "0 線形、1 滑らか（PCHIP）", "extrapolation": "0 線形、1 端点の値を保持、2 範囲外でエラー",
    "reverse": "0 同方向、1 逆方向", "losses": "0 伝達損失なし、1 一定効率",
    "gearLosses": "0 伝達損失なし、1 一定効率、2 負荷に応じた効率",
    "gearBacklash": "0 なし、1 あり",
    "gearInterpolation": "0 線形、1 滑らか（PCHIP）", "gearExtrapolation": "0 線形、1 端点の値を保持",
    "engineInput": "0 スロットル開度、1 トルク指令",
    "engineModel": "0 多項式、1 トルクテーブル、2 出力テーブル",
    "engineType": "0 火花点火、1 ディーゼル、2 最大トルクを指定",
    "engineSwitch": "0 無効、1 有効",
    "engineFuel": "0 無効、1 回転あたり、2 流量、3 正味燃料消費率（トルク）、4 正味燃料消費率（平均有効圧力）",
    "engineCycle": "1 で 2 ストローク、2 で 4 ストローク",
    "driveLosses": "0 伝達損失なし、1 一定効率、2 温度に応じた効率",
    "rackGeometry": "0 ピッチ円半径、1 歯数と円ピッチ",
    "syncDog": "0 摩擦クラッチ近似、1 バックラッシを含む動的モデル", "syncStop": "0 なし、1 あり",
    "positiveInteger": "正の整数", "nonnegativeInteger": "0 以上の整数", "delaySteps": "0 以上の整数",
    "lineSections": "1～32 の整数", "phaseOrder": "123、132、213、231、312、321",
    "beamElements": "1～64 の整数", "tensionOnly": "0 引張と圧縮、1 引張のみ",
    "beamRotations": "空配列または要素数 × 3 の配列、各行のベクトルの長さは π 未満",
    "beamStrains": "空配列または初期回転と同じ行数の 3 列の配列、軸ひずみは −1 より大きい値",
    "loadMode": "0 直列、1 並列、2 定格電力", "rlcMode": "0 直列、1 並列",
    "lineModel": "0 π 形、1 L 形", "steadyState": "0 過渡解析、1 フェーザ解析",
    "shape": "0 直方体、1 円筒、2 球、3 インポート", "rgb": "0～255 の整数",
    "contactShape": "0 凸包近似、1 路面メッシュ、2 三角形メッシュ（インポート時のみ選択可）",
    "control": "0 開、1 閉", "fraction": "0～1", "duty": "0～1", "epsilon": "0～1",
    "coreMode": "0 単一飽和点、1 磁束と電流、2 磁束密度と磁界",
    "coreTable": "2 点以上の単調増加配列",
    "signedFraction": "−1～1",
    "twoPhasePressure": "作動流体の物性表の圧力範囲内",
}
BOUNDS = {
    "NonlinearInductor": "`Lsat ≤ L`",
    "NonlinearTransformer": "`Lsat ≤ L`",
    "TriangleGenerator": "`Vmin < Vmax`",
    "Comparator": "`Vns < Vps`、`Vns ≤ Vref ≤ Vps`",
    "DCDCConverter": "`fixedLoss ≤ ratedPower × (1 / efficiency − 1)`",
    "Thyristor": "`vRef < VGT`、`VTM > 0.7 V`",
    "ZenerDiode": "補正電圧 `B = VZ + SZ (Tj − 298.15)` に対し `B > IZ × ZZ`、`IZ > Goff × B`",
    "TranslationalHardStop": "`lower < upper`",
    "RotationalHardStop": "`lower < upper`",
    "FrictionClutch": "`tP ≥ tK`、双方向ではさらに `tM ≤ −tK`",
    "ForceActuatedFrictionClutch": "`静止摩擦係数 > 動摩擦係数`",
    "MagicFormulaTire": "`slipMin < 0 < slipMax`",
    "MagicFormulaTire3D": "`slipMin < 0 < slipMax`",
    **{kind: "`slipMin < 0 < slipMax`、`0 ≤ muSliding ≤ muStatic`"
       for kind in ("FialaTire", "BrushTire", "FialaTire3D", "BrushTire3D")},
    "FlexibleBeam": ("`√(kappa1² + kappa2² + kappa3²) × length / elements < π`、"
                     "自動配置の場合は `initialStraightA + initialStraightB < elements`"),
    "GenericEngine": ("`stallThreshold < stallSpeed < maxSpeed`、両回転速度制御を使う場合は `idleSpeed < redlineSpeed`、"
                      "多項式で最大トルクを指定する場合は `maxTorque × torqueSpeed × π / 30 < maxPower`"),
    "CycloidalDrive": "`teeth < ringTeeth`",
    "HarmonicDrive": "`teeth < ringTeeth`",
    "RavigneauxGear": "`1 < largeRatio < smallRatio`",
    "LimitedSlipDifferential": "`静止摩擦係数 > 使用する動摩擦係数の最大値`",
    "Leadscrew": "`friction × tan(leadAngle) < cos(halfAngle)`（摩擦係数と角度から計算する場合）",
    "Synchronizer": ("`innerDiameter < outerDiameter`、`coneGap < dogGap`、`overlap < toothHeight`、"
                     "`backlash < 2π / teeth`、各動作点で `静止摩擦係数 > 動摩擦係数`"),
    **{kind: f"`{lo} < {hi}`" for kind, (lo, hi) in liquid.BOUNDS.items()},
}
INITIAL_LIMITS = {
    **{kind: "絶対圧力 `P` は正、温度 `T` は混合気体の物性表の範囲内で指定します。" for kind in gas.STORAGE},
    "TPChamber": "比エンタルピー `h` は 0 以上です。",
    "TPReceiverAccumulator": "質量 `M` は正、全内部エネルギー `U` は 0 以上です。",
    "TLChamber": "絶対温度 `T` は 0 K 以上です。",
    "TLPipe": "絶対温度 `T` は 0 K 以上です。",
    "VolumeOpen": "液量は `0 ≤ volume ≤ Vmax` の範囲で指定します。",
    "CircuitTank": "液量は `0 ≤ volume ≤ Vmax` の範囲で指定します。",
    "DoubleActingCylinder": "初期位置は `0 ≤ s ≤ strokeLength` の範囲で指定します。",
}


def table(columns, rows):
    return "\n".join("| " + " | ".join(row) + " |" for row in [columns, ["---"] * len(columns), *rows])


def category_names(names):
    return [messages()["editor.category." + CATEGORIES.get((names[0], name), name)]["ja"] for name in names]


def ports(block):
    kind = block["type"]
    if kind in ("Port", "Subsystem"):
        return ("内部端子 `p` と上位の対応端子は同一の接続点です。" if kind == "Port" else
                "内部の `Port` ごとに外部端子が1つできます。空のサブシステムに端子はありません。") + (
            "各端子のドメインは接続先に合わせます。同じ接続点ではアクロス変数を共有し、"
            "スルー変数の和は 0 になります。例えば電気では電位 [V] と電流 [A] が対応します。"
            "異なるドメインを変換する機能はありません。")
    pins = block["pinDomains"]
    groups = dict.fromkeys(pins.values())
    result = [table(["端子", "ドメイン", "アクロス変数", "スルー変数"], (
        [", ".join(f"`{pin}`" for pin in pins if pins[pin] == domain), *DOMAINS[domain]] for domain in groups))]
    if kind in sensors.SPECS:
        result.append("線路に直列に挿入し、左の `p` から右の `n` に伝わる向きを正とします。"
                      "下の `ref` は計測の基準端子で、スルー変数は常に 0 です。"
                      "計測値はすべて自動で記録され、Controller の Read に指定できます。")
        return "\n\n".join(result)
    if kind in linear_drives.MODELS:
        hint = "MagicFormulaTire" if kind in tire.ROTATIONAL else kind
        result.append(messages()["editor.hint." + hint]["ja"])
        result.append("力とトルクは各端子からブロックに加わる向きを正とします。")
        return "\n\n".join(result)
    if "multibody" in groups:
        result.append("直接つないだフレームの位置と姿勢は一致し、同じ座標系に換算した力とトルクは接続点で釣り合います。")
        if kind in tire.SPATIAL:
            result.append(messages()["editor.hint.MagicFormulaTire3D"]["ja"])
    if "isothermalLiquid" in groups:
        result.append("接続点で圧力は等しく、体積流量の和は 0 です。各端子で部品へ流れ込む向きを正とします。")
    if "gas" in groups:
        if kind == "IntakeDrag":
            result.append("気体端子 `A` と `B` は、接続先のリザーバー、気体チャンバー、燃焼室のいずれか1つと"
                          "絶対圧力と温度を共有します。リザーバーと圧縮機の間に直接入れられます。")
        else:
            result.append("気体の接続点にはリザーバー、気体チャンバー、燃焼室のいずれかの端子を1つ接続し、絶対圧力を共有します。"
                          "ブロックへの流入を正として、質量流量とエンタルピー流量の和はそれぞれ 0 です。"
                          "流路の温度は流れが運ぶ比エンタルピーから決まります。")
        result.append("[混合気体の物性設定](../../../../guides/gas.md)で指定した3成分の質量分率、比気体定数、"
                      "温度に応じた定圧比熱をプロジェクト全体で共有します。")
    if "thermalLiquid" in groups:
        result.append("接続点ごとに圧力を共有し、流入を正として体積流量とエンタルピー流量の各総和を 0 とします。"
                      "温度は流れの向きで決まります。合流時は単位体積あたりの顕熱を体積流量で加重平均し、混合温度に換算します。")
        result.append(
            "[液体の種類と濃度](../../../../guides/thermal-liquid.md#液体の選択)はプロジェクト全体で共通です。")
    if "twoPhaseFluid" in groups:
        result.append("接続点で圧力と混合後の比内部エネルギーを共有します。"
                      "ブロックへの流入を正として、質量流量とエンタルピー流量はそれぞれ合計が 0 になります。")
        result.append("[作動流体](../../../../guides/two-phase-fluid.md#作動流体の選択)はプロジェクト全体で共通です。"
                      "以下の表には水の既定値を示します。")
    if "threePhase" in groups:
        result.append(
            "三相端子は a、b、c の3本を束ねます。各相で接続点の電位を共有し、端子から流入する電流の和を 0 とします。")
    if kind in AC_MOTOR_STATES and kind != "StepperMotor":
        result.append("`abc` が各巻線の始端です。終端 `abc2` を開放すると各相の終端を中性点 `n` にまとめます。"
                      "`abc2` と `n` は同時に接続できません。巻線電圧は始端から終端を引いた値、巻線電流は始端への流入が正です。")
    if pins.get("p") == "electrical" and pins.get("n") == "electrical" and kind != "IdealOpAmp":
        result.append(
            "`v = p.v − n.v`、`i = p.i = −n.i` です。電流は `p` から部品に流入する向きが正です。")
    if list(groups) == ["thermal"]:
        result.append("`T = p.T − n.T` は温度差、`Q_flow` は `p` から `n` へ流れる向きが正です。" if "n" in pins
                      else "`T` は `p` の絶対温度、`Q_flow` は `p` から部品に流入する向きが正です。")
    for domain, pos, speed, force in (("translational", "s", "v", "f"), ("rotational", "phi", "w", "tau")):
        if domain not in groups:
            continue
        if kind in ("Mass", "Inertia"):
            result.append(
                f"両端は一体で動きます。`{pos}` と `{speed}` は両端に共通、`{force} = p.{force} + n.{force}` です。")
        elif kind in nonlinear_mechanics.MODELS:
            result.append(f"左の R が `p`、右の C が `n` です。`{pos}` と `{speed}` は R から C の値を引いた相対量です。"
                          f"`{force} = p.{force} = −n.{force}` で、R からブロックに加わる向きを正とします。")
        elif kind in gears.MODELS:
            result.append(messages()["editor.hint." + kind]["ja"])
            result.append("角度と角速度は各端子の値です。端子トルクは各軸からブロックに加わる向きを正とします。")
        elif kind == "VariableRatioTransmission":
            result.append("左の `p` が入力軸 B、右の `n` が出力軸 F です。`phi` と `w` は B から F の値を引いた相対量です。"
                          "`tau = p.tau`、`tauF = n.tau` は各軸からブロックに加わる向きを正とします。")
        elif kind == "FrictionClutch":
            result.append("左の `p` が基準軸 B、右の `n` が従動軸 F です。`phi` と `w` は B から F の値を引いた相対量で、"
                          "滑り角速度は逆向きの `S = −w` です。`tau = p.tau = −n.tau` です。")
        elif kind == "GenericEngine":
            result.append("基準軸 `B` を未接続にすると固定します。出力軸 `F` の相対角速度は `w = wF − wB` です。"
                          "端子トルクは軸からブロックに加わる向きが正です。負荷へ渡るトルクは `−tauF` です。")
        elif kind == "TorqueConverter":
            result.append("左の `p` がインペラ I、右の `n` がタービン T です。`phi` と `w` は I から T の値を引いた相対量です。"
                          "`tau = p.tau`、`tauT = n.tau` は各軸から部品に加わる向きを正とします。"
                          "ステータが反力を受けるため、両トルクの和は 0 とは限りません。")
        elif pins.get("n") == domain:
            result.append(
                f"`{pos}` と `{speed}` は `p` から `n` の値を引いた相対量です。`{force} = p.{force} = −n.{force}` です。")
        elif kind in AC_MOTOR_STATES or kind == "DCMotor":
            rotor, case = (
                "flange", "support") if kind == "DCMotor" else ("R", "C")
            result.append(f"`phi` と `w` はケース `{case}` に対する回転軸 `{rotor}` の角度と角速度です。"
                          "`tau` は軸を通して外部からモータに作用するトルクです。")
    return "\n\n".join(result)


def gear_rule(kind, key, validation):
    if validation == "fraction":
        return "0 より大きく 1 以下"
    if validation == "gearTable":
        if key == "temperatureTable":
            return "正、重複のない昇順"
        if key in ("speedTable", "torqueTable"):
            return "0 以上、重複のない昇順"
        return "0 より大きく 1 以下" if key in ("efficiencyTable", "backEfficiencyTable") else "正"
    if key == "frictionModel":
        if kind == "Synchronizer":
            return "0 一定、1 滑り角速度に応じた摩擦係数、2 温度に応じた摩擦係数"
        if kind == "Leadscrew":
            return "0 摩擦係数と角度、1 効率を指定"
        return "0 歯面摩擦と形状、1 効率を指定" if kind == "WormGear" else "0 一定、1 ルックアップテーブル"
    if key == "reverse" and kind.endswith("Differential"):
        return "0 中心線の右側、1 中心線の左側"
    if key == "reverse" and kind in ("WormGear", "Leadscrew"):
        return "0 右ねじ、1 左ねじ"
    if key == "reverse" and kind in ("RackAndPinion", "Synchronizer"):
        return "0 正方向、1 負方向"
    if validation == "driveExtrapolation":
        return RULES["extrapolation"]
    if key == "ratio" and (kind == "WormGear" or kind.endswith("PlanetaryGear")):
        return "1 より大きい"
    if key in ("leadAngle", "pressureAngle", "coneAngle"):
        return "0 より大きく π/2 未満"
    if key == "halfAngle":
        return "0 以上 π/2 未満"
    if key == "helixAngle":
        return "−π/2 より大きく π/2 未満"
    return RULES[validation]


def parameters(block):
    kind = block["type"]
    if kind == "Subsystem":
        return ("物理パラメータはありません。名前とタイプ（ノーマル／ライブラリ）を設定します。"
                "ライブラリ名 `library` はプロジェクトからの相対パスです。例えば `./PWM_Low` は "
                "`PWM_Low/diagram.json` を参照します。")
    if kind == "Port":
        return "物理パラメータはありません。名前と接続ドメインを設定できます。端子の向きは回転操作で変更します。"
    if not block["parameters"]:
        return "設定する物理パラメータはありません。"

    def row(p):
        unit = p["unit"] or "—"
        if p["displayUnit"] != p["unit"]:
            unit += f"（入力は {p['displayUnit']}）"
        if kind in gears.MODELS or kind in linear_drives.MODELS:
            default = p["default"]
            return [f"`{p['name']}`", p["label"], unit,
                    f"{default:.12g}" if isinstance(
                        default, float) else str(default),
                    gear_rule(kind, p["name"], p.get("validation"))]
        if kind in ("GasCompressor", "DCDCConverter", "VariableRatioTransmission") and p["name"] == "efficiency":
            return ["`efficiency`", p["label"], unit, str(p["default"]), "0 より大きく 1 以下"]
        if p.get("validation") == "mechanicalTable":
            if p["name"] in ("coefficients", "negativeCoefficients"):
                rule = "1～5 次の係数を 5 個"
                if kind.endswith("Spring"):
                    rule += "、最高次の非ゼロ係数は正"
                return [f"`{p['name']}`", p["label"], unit + "（1 次）", str(p["default"]), rule]
            rule = "重複のない昇順" if p["name"] == "inputTable" else "入力が 0 のとき出力も 0"
            return [f"`{p['name']}`", p["label"], unit, f"{len(p['default'])} 点", rule]
        if p.get("validation") == "converterTable":
            rule = {"speedRatioTable": "0 から 1 までの厳密な昇順",
                    "torqueRatioTable": "1 以上、末尾は 1"}.get(p["name"], "0 以上、末尾は 0")
            return [f"`{p['name']}`", p["label"], unit, f"{len(p['default'])} 点", rule]
        if p.get("validation") == "engineTable":
            key, data = p["name"], p["default"]
            if isinstance(data[0], list):
                size = f"{len(data)} 行 × {len(data[0])} 列"
                rule = "0 以上、行は回転速度、列は負荷"
            else:
                size = f"{len(data)} 点"
                rule = "0 以上、回転速度と同じ点数" if key in (
                    "torqueTable", "powerTable") else "0 以上、重複のない昇順"
            return [f"`{key}`", p["label"], unit, size, rule]
        if p.get("validation") == "batteryTable":
            key, data = p["name"], p["default"]
            if key in ("socTable", "temperatureTable"):
                size = f"{len(data)} 点"
                limit = "0～1" if key == "socTable" else "0 以上"
                rule = f"{limit}、昇順で重複のない 2 点以上"
            else:
                size = f"{len(data)} 行 × {len(data[0])} 列"
                rule = "有限の実数" if key == "EmTable" else "正"
            return [f"`{key}`", p["label"], unit, size, rule]
        return [f"`{p['name']}`", p["label"], unit, str(p["default"]), RULES[p.get("validation")]]

    result = [table(["キー", "意味", "内部単位", "既定値", "設定範囲"],
                    map(row, block["parameters"]))]
    if limits := BOUNDS.get(electrical_model(kind)):
        result.append("組み合わせの条件は " + limits + " です。")
    if any(p.get("validation") == "gearTable" for p in block["parameters"]):
        outside = ("範囲外では端点の接線に沿って延長するか、端点の値を保つか、エラーで計算を停止します。"
                   if kind in linear_drives.MODELS else "範囲外では端点の接線に沿って延長するか、端点の値を保ちます。")
        result.append(
            "テーブルの入力と出力は同じ点数で指定します。線形補間には 2 点以上、滑らかな補間には 3 点以上必要です。" + outside)
    if kind == "Synchronizer":
        result.append("**温度に応じた摩擦係数** を選び、**温度別の摩擦・トルク表を編集** で特性を指定します。"
                      "動作温度 `temperature` から動摩擦係数と静止摩擦係数を求めます。"
                      "ドグクラッチの **摩擦クラッチ近似** を使う場合は最大伝達トルクも同じ温度から求めます。"
                      "温度は Controller の Write で更新できます。ブロック内部の熱収支は計算しません。")
    elif kind in ("Leadscrew", "RackAndPinion"):
        result.append("**温度に応じた効率** を選び、**温度と伝達効率のテーブルを編集** で特性を指定します。"
                      "動作温度 `temperature` から効率を求め、外挿時も 0 より大きく 1 以下に制限します。"
                      "温度は Controller の Write で更新できます。ブロック内部の熱収支は計算しません。")
    if kind == "TorqueConverter":
        curves = [p for p in block["parameters"]
                  if p.get("validation") == "converterTable"]
        defaults = zip(*(p["default"] for p in curves), strict=True)
        result.append("4 つの配列は同じ長さで、それぞれ 2 点以上を指定します。既定の特性は次のとおりです。")
        result.append(table([f"`{p['name']}`" for p in curves],
                      (map(str, values) for values in defaults)))
    if kind in nonlinear_mechanics.MODELS:
        result.append("プロパティの **特性の指定方法** で多項式かルックアップテーブルを選ぶと、対応する編集ボタンが表示されます。"
                      "編集画面のグラフをクリックまたはドラッグすると、入力に対応する出力を確認できます。")
        result.append("**多項式係数を編集** では 1 次から 5 次までの係数を順に入力し、使わない次数には 0 を入れます。"
                      "正負対称では両側に `coefficients` を使い、正負を個別に指定すると負側には `negativeCoefficients` を使います。")
        result.append("**ルックアップテーブルを編集** では、上段の入力と下段の出力を同じ点数で指定します。"
                      "線形補間は 2 点以上、滑らかな補間は 3 点以上必要です。原点を省略すると計算時に (0, 0) を補います。"
                      "既定のテーブルは次のとおりです。")
        axis, effort = ([f"`{p['name']}`", *map(str, p["default"])] for p in block["parameters"]
                        if p["name"] in ("inputTable", "effortTable"))
        result.append(table(axis, [effort]))
        result.append("点と点の間は直線、または傾きが連続する区分 3 次エルミート補間（PCHIP）で結びます。"
                      "範囲外では、端点の接線に沿って延長するか、端点の値を保つか、エラーで計算を停止します。"
                      "テーブルの正負の特性は入力した点で決まり、多項式の対称性の設定は使いません。")
    if kind in FLUID_TRANSFERS:
        result.append(r"式中の $\mathcal{D}(x)$ は [むだ時間と1次遅れ](../../../physical-equations.md#駆動信号のむだ時間と1次遅れ)"
                      "を順に適用した値です。両方が 0 なら入力をそのまま使います。"
                      "伝達用の `delaySteps` と `timeConstant` は Controller の Read 専用です。")
    if any(p["name"] == "wallCompliance" for p in block["parameters"]):
        result.append("[壁の体積変化率](../../../../guides/isothermal-liquid.md#部品の弾性)は、圧力が 1 Pa 上がるときに"
                      "壁の変形によって容積が増える割合です。0 で剛体壁とし、液体の圧縮は引き続き計算します。")
    if kind == "TLPipe":
        result.append("粘度 `viscosity` の入力と Read・Write は **水（物性値一定）** で有効です。"
                      "ほかの液体では管内の温度から粘度を求めます。")
    if kind in power.LINES:
        result.append("`R` と `L` の少なくとも一方を正にします。")
    if kind in power.RLC:
        result.append("直列・並列では `R`、`L`、`C` のうち少なくとも1つを正にし、0 の素子を省きます。"
                      + ("定格電力指定では `P` と `Q` の両方を 0 にはできません。" if kind in power.LOADS else ""))
    if any(p["name"] == "nx" for p in block["parameters"]):
        result.append("軸ベクトルはゼロ以外を指定します。" +
                      ("2軸を平行にすることはできません。" if kind == "Universal" else ""))
    if kind == "Body":
        result.append("慣性テンソルは重心まわりの対称正定値行列です。直方体は各辺の長さ、円筒は底面の2直径と高さ、球は3軸の直径を指定します。"
                      "インポート時は `mesh` にプロジェクトからの相対パス（OBJ、mm 単位の STL、FBX、GLB）を指定します。")
    return "\n\n".join(result)


def signal_label(kind, key, unit):
    if kind in tire.ROTATIONAL or kind in tire.SPATIAL:
        label = key if key == "lossPower" else "tire." + key
        return messages()["editor.controller." + label]["ja"]
    if kind == "GenericEngine":
        return messages()["editor.controller.engine." + key]["ja"]
    if kind in ("FrictionClutch", "ForceActuatedFrictionClutch") and key == "M":
        return messages()["editor.controller.clutchState"]["ja"]
    if kind in linear_drives.MODELS and kind not in ("HelicalGear", "ForceActuatedFrictionClutch"):
        return messages()["editor.controller.drive." + key]["ja"]
    if (kind in gears.MODELS or kind in linear_drives.MODELS) and key != "lossPower":
        return messages()["editor.controller.gear." + key]["ja"]
    if kind == "DCDCConverter" and key in ("v1", "i1", "v2", "i2"):
        return messages()["editor.controller.converter." + key]["ja"]
    if kind in gas.PORTS and key == "exitVelocity":
        return messages()["editor.controller.exitVelocity"]["ja"]
    if kind == "JetForce" and key in ("f", "thrust"):
        return messages()["editor.controller.jet." + key]["ja"]
    if kind == "IntakeDrag" and key in ("speed", "drag", "axialDrag"):
        return messages()["editor.controller.intake." + key]["ja"]
    if kind in ("JetForce", "IntakeDrag") and key in ("fx", "fy", "fz"):
        return messages()["editor.controller.frame." + key]["ja"]
    if kind == "FixedWingForce":
        return messages()["editor.controller.wing." + key]["ja"]
    if kind == "FlexibleBeam":
        return messages()["editor.controller.beam." + key]["ja"]
    if kind == "FrictionClutch" and key == "S":
        return messages()["editor.controller.slipSpeed"]["ja"]
    if kind == "TorqueConverter" and key in ("wI", "wT"):
        return messages()["editor.controller." + key]["ja"]
    if kind == "VariableRatioTransmission" and key in ("wB", "wF", "twist"):
        return messages()["editor.controller." + key]["ja"]
    if kind in sensors.SPECS:
        if kind == "TranslationalSensor" and key == "v":
            key = "relativeVelocity"
        elif key not in ("va", "vb", "vc", "ia", "ib", "ic", "temperature", "h", "x"):
            if key == "power":
                if kind == "ElectricalSensor":
                    key = "electricPower"
                elif kind in ("IsothermalLiquidSensor", "ThermalLiquidSensor"):
                    key = "hydraulicPower"
            key = "sensor." + key
        return messages()["editor.controller." + key]["ja"]
    if kind == "NonlinearInductor" and key == "iMag":
        return "巻線電流"
    if unit == "m/s":
        return "速度" + key[1:].upper()
    if unit == "rad/s":
        return "角速度" + key[1:].upper()
    if unit == "rad":
        return "角度" + key[3:]
    if unit == "m" and key.startswith(("s", "x", "y", "z")):
        return "位置" + key.lstrip("s").upper()
    if key == "T" and unit == "K":
        return "温度差" if kind in ("TemperatureSource", "HeatFlowRateSource", "ThermalResistance",
                                 "ConductiveHeatTransfer", "ConvectiveHeatTransfer", "RadiativeHeatTransfer") else "温度"
    special = {"i": "電流", "v": "電圧", "f": "力", "tau": "トルク", "q": "姿勢クオータニオン",
               "vIn": "入力電圧", "Q_flow": "熱流量"}
    if key in special:
        return special[key]
    if kind == "DeltaConnectedLoad" and key in ("iab", "ibc", "ica"):
        return messages()["viewer.deltaCurrent"]["ja"].format(start=key[1], end=key[2])
    if kind == "TransmissionLine" or kind == "ThreePhaseTransmissionLine" and not key.endswith("2"):
        key = "line_" + key
    if kind == "DeltaConnectedLoad" and key in ("va", "vb", "vc"):
        key = "delta_" + key
    if (kind.startswith("TP") or kind in gas.PORTS) and key in ("pA", "pB"):
        key = "absolute_" + key
    return messages()["editor.controller." + key]["ja"]


def signals(block):
    kind = block["type"]
    if kind in ("Port", "Subsystem"):
        return ""
    initial = {} if kind in (
        "ContactForce", "FixedWingForce", *tire.SPATIAL) else block["initial"]
    rows, intermediate, logged = [], [], set()
    for signal in recorded_signals([{"name": kind, "type": kind}]):
        key = signal["quantity"]
        logged.add(key)
        label = signal_label(kind, key, signal["unit"])
        if signal.get("difference") and signal["unit"] in ("m", "m/s", "rad", "rad/s"):
            label = "相対" + label
        if key == "q":
            label += "（qw, qx, qy, qz）"
            value = ", ".join(str(initial[k]) for k in multibody.QUATERNION)
        else:
            value = str(initial.get(key, "—"))
        group = intermediate if signal.get("internal") else rows
        group.append([f"`{key}`", label, signal["unit"] or "—", value])
    if not rows and not intermediate:
        return ""
    headers = ["変数", "意味", "内部単位", "初期値の既定値"]
    result = ["## 記録する物理量と初期値", table(headers, rows)] if rows else []
    if intermediate:
        result.extend(["## 記録する中間物理量", table(headers, intermediate)])
    if kind == "FlexibleBeam":
        result.append("各節点についても[ボディ](Body.md)と同じ位置、姿勢、速度、角速度を記録します。"
                      "波形ビューアでは端子 A が `node0`、端子 B が `nodeN`（N は要素数）です。"
                      "例えば `elements = 6` なら `FlexibleBeam1.node3.z` は梁の中央のワールド Z 座標です。")
    if kind in power.LINES:
        phase = "a" if kind == "ThreePhaseTransmissionLine" else ""
        result.extend(["## 記録する中間物理量",
                       "過渡解析では送電端から順に、各区間の電流 [A] と区間の境界の電圧 [V] を記録します。"
                       "電流の添字は 0 から、境界の電圧の添字は 1 から始まります。"
                       f"例えば `sections = 2` のとき、{'A 相の' if phase else ''}電流は `iLine{phase}_0` と "
                       f"`iLine{phase}_1`、中間点の電圧は `vLine{phase}_1` です。"
                       + ("B 相と C 相では `a` を `b`、`c` に置き換えます。" if phase else "")])
    if kind in power.RLC:
        result.append("インダクタを使わない場合は `iLa`、`iLb`、`iLc` を、コンデンサを使わない場合は "
                      "`vCa`、`vCb`、`vCc` を 0 として記録します。")
    if kind == "DeltaConnectedLoad":
        result.append("枝電流 `iab`、`ibc`、`ica` は過渡解析でのみ記録します。")
    if initial:
        result.append("初期値は独立な状態変数に使います。接続条件や代数式で決まる量は初期時刻にも計算されます。")
    if kind in INITIAL_LIMITS:
        result.append(INITIAL_LIMITS[kind])
    if "qw" in initial:
        result.append(
            "姿勢 `q` はスカラー成分を先頭とする4成分の組です。長さが 0 の値は指定できません。計算時に単位長さに正規化します。")
    read_only = [[f"`{key}`", signal_label(kind, key, unit), unit or "—", str(initial.get(key, "—"))]
                 for key, unit in block.get("measurements", {}).items() if key not in logged]
    if read_only:
        result.extend(["## Controller で読み取れる内部量",
                       "次の量は Read で参照できます。`result.npz` への記録と波形表示の対象外です。",
                       table(headers, read_only)])
    return "\n\n".join(result)


def references():
    sections = ["# ブロックリファレンス", "[ドキュメント一覧](../README.md) · [回路図の JSON 形式](diagram-format.md) · "
                "[方程式の導出](physical-equations.md)",
                "ライブラリの順に並べています。名前を選ぶと、端子の役割、変数の符号と単位、パラメータ、内部の式を確認できます。"
                "ファイル名は `diagram.json` の `type` と同じです。",
                "アクロス変数は同じ接続点で共有する量、スルー変数は接続点で収支をとる量です。"
                "結果にはこれらの変数と、マルチボディの運動に関する物理量、ブロック内部の物理計算に使う中間物理量を記録します。"
                "センサの計測値も記録します。パラメータは Controller で Write に指定したものを記録します。"
                "各ブロックの表では、[記録する量](simulation.md#計算結果を読み込む)と Read だけで参照できる量を区別しています。",
                "表の既定値は内部単位で示します。プロパティ欄の角度と角速度には deg と deg/s を使います。"
                "単位欄の「—」は無次元、初期値欄の「—」は初期値の指定がないことを表します。"]
    current = None
    links = []
    for block in [*CATALOG, PORT, SUBSYSTEM]:
        kind = block["type"]
        parts = block["modelicaClass"].split(".")[1:-1]
        family, *names = category_names(parts)
        path = BASE.joinpath("blocks", *parts, kind + ".md")
        label = messages()["editor.block." + kind]
        title = label["ja"] + ("（" + label["en"] +
                               "）" if label["ja"] != label["en"] else "")
        if current != parts:
            if links:
                sections.append("\n".join(links))
            if current is None or current[0] != parts[0]:
                sections.append("## " + family)
            sections.append("### " + " → ".join(names))
            current, links = parts, []
        links.append(f"- [{title}]({path.relative_to(BASE).as_posix()})")
        up = "../" * (len(parts) + 1)
        nav = f"[ブロック一覧]({up}blocks.md) → " + " → ".join([family, *names])
        text = [f"# {title}", nav, f"`{block['modelicaClass']}`", "## ポートと変数",
                ports(block), "## パラメータ", parameters(block), signals(block), EQUATIONS]
        yield path, "\n\n".join(field for field in text if field)
    sections.append("\n".join(links))
    yield BASE / "blocks.md", "\n\n".join(sections)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="check coverage and tables without writing")
    args = parser.parse_args()
    obsolete = set((BASE / "blocks").rglob("*.md"))
    failures = []
    for path, text in references():
        obsolete.discard(path)
        previous = path.read_text(encoding="utf-8") if path.is_file() else ""
        if path.parent != BASE:
            equations = previous.partition(EQUATIONS)[2].strip()
            if not equations:
                failures.append(f"Missing equations in {path}")
                continue
            text += "\n\n" + equations
        text += "\n"
        if text != previous:
            if args.check:
                failures.append(f"Out of date: {path}")
            else:
                path.write_text(text, encoding="utf-8")
    failures.extend(f"Unknown block: {path}" for path in sorted(obsolete))
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
