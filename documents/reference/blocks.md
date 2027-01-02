# ブロックリファレンス

[ドキュメント一覧](../README.md) · [回路図の JSON 形式](diagram-format.md) · [方程式の導出](physical-equations.md)

ライブラリの順に並べています。名前を選ぶと、端子の役割、変数の符号と単位、パラメータ、内部の式を確認できます。ファイル名は `diagram.json` の `type` と同じです。

アクロス変数は同じ接続点で共有する量、スルー変数は接続点で収支をとる量です。結果にはこれらの変数と、マルチボディの運動に関する物理量、ブロック内部の物理計算に使う中間物理量を記録します。センサの計測値も記録します。パラメータは Controller で Write に指定したものを記録します。各ブロックの表では、[記録する量](simulation.md#計算結果を読み込む)と Read だけで参照できる量を区別しています。

表の既定値は内部単位で示します。プロパティ欄の角度と角速度には deg と deg/s を使います。単位欄の「—」は無次元、初期値欄の「—」は初期値の指定がないことを表します。

## 電気

### アナログ → 基本素子

- [グラウンド（Ground）](blocks/Electrical/Analog/Basic/Ground.md)
- [抵抗（Resistor）](blocks/Electrical/Analog/Basic/Resistor.md)
- [キャパシタ（Capacitor）](blocks/Electrical/Analog/Basic/Capacitor.md)
- [インダクタ（Inductor）](blocks/Electrical/Analog/Basic/Inductor.md)
- [非線形インダクタ（Nonlinear Inductor）](blocks/Electrical/Analog/Basic/NonlinearInductor.md)
- [送電路（Transmission Line）](blocks/Electrical/Analog/Basic/TransmissionLine.md)
- [変圧器（Transformer）](blocks/Electrical/Analog/Basic/Transformer.md)
- [非線形変圧器（Nonlinear Transformer）](blocks/Electrical/Analog/Basic/NonlinearTransformer.md)
- [熱出力抵抗（ResistorwithHeat）](blocks/Electrical/Analog/Basic/ResistorWithHeatTransfer.md)
- [理想ダイオード（Ideal Diode）](blocks/Electrical/Analog/Basic/IdealDiode.md)
- [理想スイッチ（Ideal Switch）](blocks/Electrical/Analog/Basic/IdealClosingSwitch.md)
- [理想オペアンプ（Ideal Op Amp）](blocks/Electrical/Analog/Basic/IdealOpAmp.md)

### アナログ → 電源

- [直流電圧源（DC Voltage Source）](blocks/Electrical/Analog/Sources/ConstantVoltage.md)
- [交流電圧源（AC Voltage Source）](blocks/Electrical/Analog/Sources/SineVoltage.md)
- [パルス生成器（Pulse Generator）](blocks/Electrical/Analog/Sources/PulseGenerator.md)
- [三角波生成器（Triangle Generator）](blocks/Electrical/Analog/Sources/TriangleGenerator.md)
- [直流電流源（DC Current Source）](blocks/Electrical/Analog/Sources/ConstantCurrent.md)
- [交流電流源（AC Current Source）](blocks/Electrical/Analog/Sources/SineCurrent.md)
- [電池セル（Battery Cell）](blocks/Electrical/Analog/Sources/BatteryCell.md)

### アナログ → 回路

- [コンパレータ（Comparator）](blocks/Electrical/Analog/Circuits/Comparator.md)

### 半導体とコンバータ

- [DC-DCコンバータ（DC-DC Converter）](blocks/Electrical/SemiconductorsAndConverters/DCDCConverter.md)
- [ダイオード（Diode）](blocks/Electrical/SemiconductorsAndConverters/Diode.md)
- [熱出力ダイオード（DiodewithHeat）](blocks/Electrical/SemiconductorsAndConverters/DiodeWithHeat.md)
- [ツェナーダイオード（Zener Diode）](blocks/Electrical/SemiconductorsAndConverters/ZenerDiode.md)
- [熱出力ツェナーダイオード（Zener DiodewithHeat）](blocks/Electrical/SemiconductorsAndConverters/ZenerDiodeWithHeat.md)
- [MOSFET](blocks/Electrical/SemiconductorsAndConverters/MOSFET.md)
- [熱出力MOSFET（MOSFETwithHeat）](blocks/Electrical/SemiconductorsAndConverters/MOSFETWithHeat.md)
- [PチャネルMOSFET（P-Channel MOSFET）](blocks/Electrical/SemiconductorsAndConverters/PChannelMOSFET.md)
- [NチャネルJFET（N-Channel JFET）](blocks/Electrical/SemiconductorsAndConverters/NChannelJFET.md)
- [PチャネルJFET（P-Channel JFET）](blocks/Electrical/SemiconductorsAndConverters/PChannelJFET.md)
- [IGBT](blocks/Electrical/SemiconductorsAndConverters/IGBT.md)
- [熱出力IGBT（IGBTwithHeat）](blocks/Electrical/SemiconductorsAndConverters/IGBTWithHeat.md)
- [サイリスタ（Thyristor）](blocks/Electrical/SemiconductorsAndConverters/Thyristor.md)
- [熱出力サイリスタ（ThyristorwithHeat）](blocks/Electrical/SemiconductorsAndConverters/ThyristorWithHeat.md)

### サーボ機構

- [DCモータ（DC Motor）](blocks/Electrical/Servomechanisms/DCMotor.md)
- [ステッピング モーター（Stepper Motor）](blocks/Electrical/Servomechanisms/StepperMotor.md)

### センサ

- [電気センサ（Electrical Sensor）](blocks/Electrical/Sensors/ElectricalSensor.md)

## 三相交流

### 基本素子

- [三相接地（Grounded Neutral (Three-Phase)）](blocks/ThreePhase/Basic/GroundedNeutral.md)
- [相順変換（Phase Permute）](blocks/ThreePhase/Basic/PhasePermute.md)
- [相分離（Phase Splitter）](blocks/ThreePhase/Basic/PhaseSplitter.md)
- [Δ結線負荷（Delta-Connected Load）](blocks/ThreePhase/Basic/DeltaConnectedLoad.md)
- [Y結線負荷（Wye-Connected Load）](blocks/ThreePhase/Basic/WyeConnectedLoad.md)
- [RLC回路（RLC circuit）](blocks/ThreePhase/Basic/ThreePhaseRLC.md)
- [送電路（Transmission Line）](blocks/ThreePhase/Basic/ThreePhaseTransmissionLine.md)

### 電源

- [三相交流電圧源（Three-PhaseVoltageSource）](blocks/ThreePhase/Sources/ThreePhaseVoltageSource.md)

### 電気機械

- [PMSM](blocks/ThreePhase/Electromechanical/PMSM.md)
- [BLDC](blocks/ThreePhase/Electromechanical/BLDC.md)
- [誘導電動機（Induction Motor）](blocks/ThreePhase/Electromechanical/InductionMotor.md)

### センサ

- [三相交流センサ（Three-Phase AC Sensor）](blocks/ThreePhase/Sensors/ThreePhaseSensor.md)

## 熱

### 熱伝達 → 熱源

- [温度源（Temperature Source）](blocks/Thermal/HeatTransfer/Sources/TemperatureSource.md)
- [熱流量源（Heat Flow Rate Source）](blocks/Thermal/HeatTransfer/Sources/HeatFlowRateSource.md)

### 熱伝達 → 熱素子

- [熱伝導（Conductive Heat Transfer）](blocks/Thermal/HeatTransfer/Components/ConductiveHeatTransfer.md)
- [熱対流（Convective Heat Transfer）](blocks/Thermal/HeatTransfer/Components/ConvectiveHeatTransfer.md)
- [熱放射（Radiative Heat Transfer）](blocks/Thermal/HeatTransfer/Components/RadiativeHeatTransfer.md)
- [熱絶縁（Perfect Insulator）](blocks/Thermal/HeatTransfer/Components/PerfectInsulator.md)
- [熱質量（Thermal Mass）](blocks/Thermal/HeatTransfer/Components/ThermalMass.md)
- [熱抵抗（Thermal Resistance）](blocks/Thermal/HeatTransfer/Components/ThermalResistance.md)
- [熱基準点（Thermal Reference）](blocks/Thermal/HeatTransfer/Components/ThermalReference.md)

### センサ

- [熱センサ（Thermal Sensor）](blocks/Thermal/Sensors/ThermalSensor.md)

## 機械

### 並進運動 → 機械素子

- [並進質量（Mass）](blocks/Mechanics/Translational/Components/Mass.md)
- [並進バネ（Translational Spring）](blocks/Mechanics/Translational/Components/TranslationalSpring.md)
- [並進ダンパー（Translational Damper）](blocks/Mechanics/Translational/Components/TranslationalDamper.md)
- [非線形並進バネ（Nonlinear Translational Spring）](blocks/Mechanics/Translational/Components/NonlinearTranslationalSpring.md)
- [非線形並進ダンパー（Nonlinear Translational Damper）](blocks/Mechanics/Translational/Components/NonlinearTranslationalDamper.md)
- [並進慣性（Translational Inerter）](blocks/Mechanics/Translational/Components/TranslationalInerter.md)

### 並進運動 → 拘束と摩擦

- [並進の基準（Translational Reference）](blocks/Mechanics/Translational/Constraints/TranslationalReference.md)
- [並進端子終端（Translational Free End）](blocks/Mechanics/Translational/Constraints/TranslationalFreeEnd.md)
- [並進ハードストップ（Translational Hard Stop）](blocks/Mechanics/Translational/Constraints/TranslationalHardStop.md)
- [並進接触摩擦（Translational Friction）](blocks/Mechanics/Translational/Constraints/TranslationalFriction.md)

### 並進運動 → 駆動源

- [並進力源（Force Source）](blocks/Mechanics/Translational/Sources/ForceSource.md)
- [並進速度源（Translational Velocity Source）](blocks/Mechanics/Translational/Sources/TranslationalVelocitySource.md)

### 並進運動 → インターフェース

- [並進運動インターフェース（Translational Multibody Interface）](blocks/Mechanics/Translational/Interfaces/TranslationalMultibodyInterface.md)

### 並進運動 → センサ

- [並進運動センサ（Translational Sensor）](blocks/Mechanics/Translational/Sensors/TranslationalSensor.md)

### 回転運動 → 機械素子

- [回転慣性（Inertia）](blocks/Mechanics/Rotational/Components/Inertia.md)
- [回転バネ（Rotational Spring）](blocks/Mechanics/Rotational/Components/RotationalSpring.md)
- [回転ダンパー（Rotational Damper）](blocks/Mechanics/Rotational/Components/RotationalDamper.md)
- [非線形回転バネ（Nonlinear Rotational Spring）](blocks/Mechanics/Rotational/Components/NonlinearRotationalSpring.md)
- [非線形回転ダンパー（Nonlinear Rotational Damper）](blocks/Mechanics/Rotational/Components/NonlinearRotationalDamper.md)
- [回転慣性（Rotational Inerter）](blocks/Mechanics/Rotational/Components/RotationalInerter.md)

### 回転運動 → 動力伝達

- [摩擦クラッチ（Friction Clutch）](blocks/Mechanics/Rotational/Driveline/FrictionClutch.md)
- [トルクコンバーター（Torque Converter）](blocks/Mechanics/Rotational/Driveline/TorqueConverter.md)
- [可変速比変速機（Variable Ratio Transmission）](blocks/Mechanics/Rotational/Driveline/VariableRatioTransmission.md)
- [単純歯車（Simple Gear）](blocks/Mechanics/Rotational/Driveline/SimpleGear.md)
- [可変効率単純歯車（Simple Gear with Variable Efficiency）](blocks/Mechanics/Rotational/Driveline/SimpleGearWithVariableEfficiency.md)
- [ウォームギヤ（Worm Gear）](blocks/Mechanics/Rotational/Driveline/WormGear.md)
- [サイクロイド減速機（Cycloidal Drive）](blocks/Mechanics/Rotational/Driveline/CycloidalDrive.md)
- [波動歯車減速機（Harmonic Drive）](blocks/Mechanics/Rotational/Driveline/HarmonicDrive.md)
- [遊星歯車（Planetary Gear）](blocks/Mechanics/Rotational/Driveline/PlanetaryGear.md)
- [複合遊星歯車（Compound Planetary Gear）](blocks/Mechanics/Rotational/Driveline/CompoundPlanetaryGear.md)
- [ダブルピニオン遊星歯車（Double-Pinion Planetary Gear）](blocks/Mechanics/Rotational/Driveline/DoublePinionPlanetaryGear.md)
- [ラビニヨ式遊星歯車（Ravigneaux Gear）](blocks/Mechanics/Rotational/Driveline/RavigneauxGear.md)
- [差動装置（Differential）](blocks/Mechanics/Rotational/Driveline/Differential.md)
- [差動制限装置（LSD）（Limited-Slip Differential）](blocks/Mechanics/Rotational/Driveline/LimitedSlipDifferential.md)
- [送りねじ（Leadscrew）](blocks/Mechanics/Rotational/Driveline/Leadscrew.md)
- [ラック＆ピニオン（Rack & Pinion）](blocks/Mechanics/Rotational/Driveline/RackAndPinion.md)
- [シンクロナイザー（Synchronizer）](blocks/Mechanics/Rotational/Driveline/Synchronizer.md)
- [Magic Formulaタイヤ（Tire (Magic Formula)）](blocks/Mechanics/Rotational/Driveline/MagicFormulaTire.md)
- [Fialaタイヤ（Tire (Fiala)）](blocks/Mechanics/Rotational/Driveline/FialaTire.md)
- [Brushタイヤ（Tire (Brush)）](blocks/Mechanics/Rotational/Driveline/BrushTire.md)
- [はすば歯車（Helical Gear）](blocks/Mechanics/Rotational/Driveline/HelicalGear.md)
- [押付力式摩擦クラッチ（Force-Actuated Friction Clutch）](blocks/Mechanics/Rotational/Driveline/ForceActuatedFrictionClutch.md)
- [汎用エンジン（Generic Engine）](blocks/Mechanics/Rotational/Driveline/GenericEngine.md)

### 回転運動 → 拘束と摩擦

- [回転の基準（Rotational Reference）](blocks/Mechanics/Rotational/Constraints/RotationalReference.md)
- [回転端子終端（Rotational Free End）](blocks/Mechanics/Rotational/Constraints/RotationalFreeEnd.md)
- [回転ハードストップ（Rotational Hard Stop）](blocks/Mechanics/Rotational/Constraints/RotationalHardStop.md)
- [回転接触摩擦（Rotational Friction）](blocks/Mechanics/Rotational/Constraints/RotationalFriction.md)

### 回転運動 → 駆動源

- [回転トルク源（Torque Source）](blocks/Mechanics/Rotational/Sources/TorqueSource.md)
- [回転角速度源（Angular Velocity Source）](blocks/Mechanics/Rotational/Sources/AngularVelocitySource.md)

### 回転運動 → インターフェース

- [回転運動インターフェース（Rotational Multibody Interface）](blocks/Mechanics/Rotational/Interfaces/RotationalMultibodyInterface.md)

### 回転運動 → センサ

- [回転運動センサ（Rotational Sensor）](blocks/Mechanics/Rotational/Sensors/RotationalSensor.md)

## マルチボディ

### 駆動源

- [力源（World Force）](blocks/MultiBody/Sources/WorldForce.md)
- [トルク源（World Torque）](blocks/MultiBody/Sources/WorldTorque.md)
- [プロペラ力（Propeller Force）](blocks/MultiBody/Sources/PropellerForce.md)
- [ジェット推力（Jet Force）](blocks/MultiBody/Sources/JetForce.md)
- [吸気抵抗（Intake Drag）](blocks/MultiBody/Sources/IntakeDrag.md)
- [固定翼力（Fixed Wing Force）](blocks/MultiBody/Sources/FixedWingForce.md)

### ジョイント

- [並進ジョイント（Prismatic Joint）](blocks/MultiBody/Joints/Prismatic.md)
- [回転ジョイント（Revolute Joint）](blocks/MultiBody/Joints/Revolute.md)
- [円筒ジョイント（Cylindrical Joint）](blocks/MultiBody/Joints/Cylindrical.md)
- [ユニバーサルジョイント（Universal Joint）](blocks/MultiBody/Joints/Universal.md)
- [平面ジョイント（Planar Joint）](blocks/MultiBody/Joints/Planar.md)
- [球面ジョイント（Spherical Joint）](blocks/MultiBody/Joints/Spherical.md)

### 固定変換

- [固定並進（Fixed Translation）](blocks/MultiBody/Transforms/FixedTranslation.md)
- [固定回転（Fixed Rotation）](blocks/MultiBody/Transforms/FixedRotation.md)

### ボディ

- [ボディ（Body）](blocks/MultiBody/Body/Body.md)
- [柔軟梁（Flexible Beam）](blocks/MultiBody/Body/FlexibleBeam.md)
- [固定（Fixed）](blocks/MultiBody/Body/Fixed.md)

### 接触力

- [接触力（Contact Force）](blocks/MultiBody/ContactForces/ContactForce.md)
- [Magic Formulaタイヤ（3D Tire (Magic Formula)）](blocks/MultiBody/ContactForces/MagicFormulaTire3D.md)
- [Fialaタイヤ（3D Tire (Fiala)）](blocks/MultiBody/ContactForces/FialaTire3D.md)
- [Brushタイヤ（3D Tire (Brush)）](blocks/MultiBody/ContactForces/BrushTire3D.md)

### センサ

- [マルチボディセンサ（MultiBody Sensor）](blocks/MultiBody/Sensors/MultiBodySensor.md)

## 等温液体

### 圧力源・流量源

- [定圧源（Constant Pressure Source）](blocks/IsothermalLiquid/Sources/ConstPressureSource.md)
- [定流量源（Constant Volume Flow Source）](blocks/IsothermalLiquid/Sources/ConstVolumeSource.md)

### 基本素子

- [圧力損失（Generic Pressure Loss）](blocks/IsothermalLiquid/Basic/GenericPressureLoss.md)
- [層流絞り（Laminar Restriction）](blocks/IsothermalLiquid/Basic/LaminarRestriction.md)
- [薄刃オリフィス（Sharp-Edged Orifice）](blocks/IsothermalLiquid/Basic/SharpEdgedOrifice.md)
- [急拡大管（Sudden Expansion）](blocks/IsothermalLiquid/Basic/SuddenExpansion.md)
- [管壁摩擦（Wall Friction）](blocks/IsothermalLiquid/Basic/WallFriction.md)

### 配管

- [配管（Line）](blocks/IsothermalLiquid/Lines/Line.md)
- [配管（容積なし）（Line Without Volume）](blocks/IsothermalLiquid/Lines/LineNoVolume.md)
- [分岐・合流（N-Junction）](blocks/IsothermalLiquid/Lines/NJunction.md)

### 容積・タンク

- [開放タンク（Open Tank）](blocks/IsothermalLiquid/Volumes/OpenTank.md)
- [タンク（Tank）](blocks/IsothermalLiquid/Volumes/Tank.md)
- [密閉容積（Closed Volume）](blocks/IsothermalLiquid/Volumes/VolumeClosed.md)
- [開放容積（Open Volume）](blocks/IsothermalLiquid/Volumes/VolumeOpen.md)
- [回路タンク（Circuit Tank）](blocks/IsothermalLiquid/Volumes/CircuitTank.md)
- [アキュムレータ（Accumulator）](blocks/IsothermalLiquid/Volumes/Accumulator.md)

### モータ・ポンプ

- [定容量回転変換器（Fixed Displacement Rotary Converter）](blocks/IsothermalLiquid/MotorsPumps/FluidPower2MechRotConst.md)
- [定容量ポンプ（Constant Displacement Pump）](blocks/IsothermalLiquid/MotorsPumps/ConstantDisplacementPump.md)
- [負荷感応式圧力補償ポンプ（Pressure-Compensated Load-Sensing Pump）](blocks/IsothermalLiquid/MotorsPumps/PCLSPump.md)
- [負荷感応式ポンプ（信号制御）（Signal-Controlled Load-Sensing Pump）](blocks/IsothermalLiquid/MotorsPumps/PCLSPumpSignalControlled.md)
- [油圧モータ（Hydraulic Motor）](blocks/IsothermalLiquid/MotorsPumps/HydraulicMotor.md)
- [流体羽根車（Hydrodynamic Rotor）](blocks/IsothermalLiquid/MotorsPumps/HydrodynamicRotor.md)
- [ポンプの機械損失（Mechanical Pump Losses）](blocks/IsothermalLiquid/MotorsPumps/MechanicalPumpLosses.md)

### ブレーキ

- [油圧ディスクブレーキ（Hydraulic Disc Brake）](blocks/IsothermalLiquid/Brakes/HydraulicDiscBrake.md)

### シリンダ

- [油圧並進変換器（Translational Hydraulic Converter）](blocks/IsothermalLiquid/Cylinders/FluidPower2MechTrans.md)
- [空気室（Air Chamber）](blocks/IsothermalLiquid/Cylinders/AirChamber.md)
- [複動シリンダ（Double-Acting Cylinder）](blocks/IsothermalLiquid/Cylinders/DoubleActingCylinder.md)
- [シリンダクッション（Cylinder Cushion）](blocks/IsothermalLiquid/Cylinders/CylinderCushion.md)

### 弁

- [逆止弁（Check Valve）](blocks/IsothermalLiquid/Valves/CheckValve.md)
- [リリーフ弁（Relief Valve）](blocks/IsothermalLiquid/Valves/ReliefValve.md)
- [流路遮断（Open Circuit）](blocks/IsothermalLiquid/Valves/OpenCircuit.md)
- [シャトル弁（Shuttle Valve）](blocks/IsothermalLiquid/Valves/ShuttleValve.md)
- [キャビテーション防止リリーフ弁（Anti-Cavitation Relief Valve）](blocks/IsothermalLiquid/Valves/Anticavitation_ReliefValve.md)
- [後置形圧力補償弁（Post-Compensator Valve）](blocks/IsothermalLiquid/Valves/PostPCValve.md)
- [カウンタバランス弁（Counterbalance Valve）](blocks/IsothermalLiquid/Valves/CounterbalanceValve.md)

### 方向切換弁

- [4ポート3位置弁（クローズド）（4/3 Closed Center Valve）](blocks/IsothermalLiquid/DirectionalValves/V4_3CC.md)
- [4ポート3位置弁（回生）（4/3 Regenerative Valve）](blocks/IsothermalLiquid/DirectionalValves/V4_3CCRegenerative.md)
- [4ポート3位置弁（負荷感応・キャビテーション防止）（4/3 Load-Sensing Anti-Cavitation Valve）](blocks/IsothermalLiquid/DirectionalValves/V4_3CCLSHydAntiCavitation.md)
- [4ポート3位置弁（オープン）（4/3 Open Center Valve）](blocks/IsothermalLiquid/DirectionalValves/V4_3OC.md)
- [4ポート3位置弁（中立時 P–T、A–B 接続）（4/3 Valve (P–T, A–B at Center)）](blocks/IsothermalLiquid/DirectionalValves/V4_3OCFloat.md)
- [4ポート3位置弁（フロート）（4/3 Float Center Valve）](blocks/IsothermalLiquid/DirectionalValves/V4_3Float.md)
- [4ポート3位置弁（タンデム）（4/3 Tandem Center Valve）](blocks/IsothermalLiquid/DirectionalValves/V4_3OCTandem.md)
- [6ポート3位置弁（負荷感応）（6/3 Load-Sensing Closed Center Valve）](blocks/IsothermalLiquid/DirectionalValves/V6_3CCLS.md)
- [6ポート3位置弁（オープン）（6/3 Open Center Valve）](blocks/IsothermalLiquid/DirectionalValves/V6_3OC.md)
- [オープン式セクショナル弁（並列）（Parallel Open Center Sectional Valve）](blocks/IsothermalLiquid/DirectionalValves/SV6_3OCParallel.md)
- [オープン式セクショナル弁（直列）（Series Open Center Sectional Valve）](blocks/IsothermalLiquid/DirectionalValves/SV6_3OCSeries.md)
- [オープン式セクショナル弁（タンデム）（Tandem Open Center Sectional Valve）](blocks/IsothermalLiquid/DirectionalValves/SV6_3OCTandem.md)
- [クローズド式セクショナル弁（並列）（Parallel Closed Center Sectional Valve）](blocks/IsothermalLiquid/DirectionalValves/SV6_3CCParallel.md)

### センサ

- [等温液体センサ（Isothermal Liquid Sensor）](blocks/IsothermalLiquid/Sensors/IsothermalLiquidSensor.md)

## 熱液体

### 圧力源・流量源

- [リザーバー（Reservoir）](blocks/ThermalLiquid/Sources/TLReservoir.md)
- [体積流量源（Volumetric Flow Source）](blocks/ThermalLiquid/Sources/TLFlowSource.md)
- [ポンプ（Pump）](blocks/ThermalLiquid/Sources/TLPump.md)

### 基本素子

- [流路抵抗（Flow Resistance）](blocks/ThermalLiquid/Basic/TLResistance.md)
- [バルブ（Valve）](blocks/ThermalLiquid/Basic/TLValve.md)
- [機械式絞り弁（Mechanically Operated Valve）](blocks/ThermalLiquid/Basic/TLMechanicalValve.md)
- [液圧モーター（Hydraulic Motor）](blocks/ThermalLiquid/Basic/TLHydraulicMotor.md)

### 配管

- [配管（Pipe）](blocks/ThermalLiquid/Lines/TLPipe.md)

### 容積・タンク

- [混合タンク（Mixing Tank）](blocks/ThermalLiquid/Volumes/TLChamber.md)

### センサ

- [熱液体センサ（Thermal Liquid Sensor）](blocks/ThermalLiquid/Sensors/ThermalLiquidSensor.md)

## 二相流体

### 圧力源・流量源

- [リザーバー（Reservoir）](blocks/TwoPhaseFluid/Sources/TPReservoir.md)
- [質量流量源（Mass Flow Rate Source）](blocks/TwoPhaseFluid/Sources/TPMassFlowSource.md)

### 基本素子

- [流路抵抗（Flow Resistance）](blocks/TwoPhaseFluid/Basic/TPResistance.md)
- [バルブ（Valve）](blocks/TwoPhaseFluid/Basic/TPValve.md)
- [蒸気タービン（Steam Turbine）](blocks/TwoPhaseFluid/Basic/TPTurbine.md)

### 容積・タンク

- [定質量チャンバー（Constant-Mass Chamber）](blocks/TwoPhaseFluid/Volumes/TPChamber.md)
- [気液分離タンク（Receiver Accumulator）](blocks/TwoPhaseFluid/Volumes/TPReceiverAccumulator.md)

### センサ

- [二相流体センサ（Two-Phase Fluid Sensor）](blocks/TwoPhaseFluid/Sensors/TwoPhaseFluidSensor.md)

## 気体

### 圧力源・流量源

- [リザーバー（Gas Reservoir）](blocks/Gas/Sources/GasReservoir.md)
- [質量流量源（Mass Flow Rate Source）](blocks/Gas/Sources/GasMassFlowSource.md)

### 基本素子

- [絞り（Orifice）](blocks/Gas/Basic/GasOrifice.md)

### 容積・タンク

- [気体チャンバー（Gas Chamber）](blocks/Gas/Volumes/GasChamber.md)

### ターボ機械

- [圧縮機（Compressor）](blocks/Gas/Turbomachinery/GasCompressor.md)
- [タービン（Turbine）](blocks/Gas/Turbomachinery/GasTurbine.md)

### 燃焼

- [燃焼室（Combustor）](blocks/Gas/Combustion/GasCombustor.md)

### ノズル

- [排気ノズル（Exhaust Nozzle）](blocks/Gas/Nozzles/GasNozzle.md)

## ブロック

### ルーティング

- [ポート（Port）](blocks/Blocks/Routing/Port.md)

### サブシステム

- [サブシステム（Subsystem）](blocks/Blocks/Subsystems/Subsystem.md)
