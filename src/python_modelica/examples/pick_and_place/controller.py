"""Python Modelica controller.py"""


class Controller:
    # 保存時に step の引数と自動生成行が更新されます。
    # 波形に残す数値は controller["log"]["変数名"] に代入してください。
    # controller["simulation"]["end_flag"] = True で現在時刻までの結果を保存して終了します。
    def step(self, time, _read_0, _read_1, _read_2, _read_3, _read_4, _read_5, _read_6, _read_7, _read_8, _read_9, _read_10, _read_11, _read_12, _read_13, _read_14, _read_15, _read_16, _read_17, _read_18, _read_19, _read_20, _read_21, _read_22, _read_23, _read_24, _read_25, _read_26, _read_27, _read_28, _read_29, _read_30, _read_31, _read_32, _read_33, _read_34, _read_35, _read_36, _read_37, _read_38, _read_39, _read_40, _read_41, _read_42, _read_43, _read_44, _read_45, _read_46, _read_47, _read_48, _read_49, _read_50, _read_51, _read_52, _read_53, _read_54, _read_55, _read_56, _read_57, _read_58, _read_59, _read_60, _read_61, _read_62, _read_63, _read_64, _read_65, _read_66, _read_67, _read_68, _read_69, _read_70, _read_71, _read_72, _read_73, _read_74, _read_75, _read_76, _read_77, _read_78, _read_79, _read_80, _read_81, _read_82, _read_83, _read_84, _read_85, _read_86, _read_87, _read_88, _read_89, _read_90, _read_91, _read_92, _read_93, _read_94, _read_95, _read_96, _read_97, _read_98, _read_99, _read_100, _read_101, Workpiece_x, Workpiece_y, Workpiece_q, Workpiece_r_CM_x, Workpiece_r_CM_y, Workpiece_r_CM_z, Support_fn):
        controller = {"log": {}}  # 自動生成 9343c461aed5
        controller["simulation"] = {"end_flag": False}  # 自動生成 475e0f0895b4
        from types import SimpleNamespace as _Group  # 自動生成 812e8a1bfa44
        components = _Group()  # 自動生成 1bef61d1727f
        components.Arm = _Group()  # 自動生成 fcc032b509ba
        components.Arm.Joint1 = _Group()  # 自動生成 f52f67adc664
        components.Arm.Joint1.Axis = _Group()  # 自動生成 3e75fd051114
        components.Arm.Joint1.Link = _Group()  # 自動生成 96374b19dd45
        components.Arm.Joint2 = _Group()  # 自動生成 3c757e214a3e
        components.Arm.Joint2.Axis = _Group()  # 自動生成 c5e49d84dacf
        components.Arm.Joint2.Link = _Group()  # 自動生成 ca1daf3bb3ff
        components.Arm.Joint3 = _Group()  # 自動生成 be322980bfb1
        components.Arm.Joint3.Axis = _Group()  # 自動生成 3341096a094a
        components.Arm.Joint3.Link = _Group()  # 自動生成 6b3f2bcd1002
        components.Arm.Joint4 = _Group()  # 自動生成 a36965d21795
        components.Arm.Joint4.Axis = _Group()  # 自動生成 655c8c679e7a
        components.Arm.Joint4.Link = _Group()  # 自動生成 ca6fcc7047f4
        components.Arm.Joint5 = _Group()  # 自動生成 431a63f0546f
        components.Arm.Joint5.Axis = _Group()  # 自動生成 257d28bf7abb
        components.Arm.Joint5.Link = _Group()  # 自動生成 3bedf6cb8e95
        components.Arm.Joint6 = _Group()  # 自動生成 dfe87c721892
        components.Arm.Joint6.Axis = _Group()  # 自動生成 605bcb8b66e1
        components.Arm.Joint6.Link = _Group()  # 自動生成 15fef8b01d51
        components.Arm.Joint7 = _Group()  # 自動生成 0d145e11d3e0
        components.Arm.Joint7.Axis = _Group()  # 自動生成 e9f3bf848f04
        components.Arm.Joint7.Link = _Group()  # 自動生成 5ebd46e72d4e
        components.Gripper = _Group()  # 自動生成 603ec36fce07
        components.Gripper.Flange = _Group()  # 自動生成 7d9d2d338ae2
        components.Gripper.Hand = _Group()  # 自動生成 877a55e1fef1
        components.Gripper.Left = _Group()  # 自動生成 47324e0b0a9d
        components.Gripper.Left.Axis = _Group()  # 自動生成 4537a7609e59
        components.Gripper.Left.Finger = _Group()  # 自動生成 355f18f61b06
        components.Gripper.Left.Pad = _Group()  # 自動生成 556e2d9ca20e
        components.Gripper.Left.Contact = _Group()  # 自動生成 110955dd0754
        components.Gripper.Right = _Group()  # 自動生成 c8b2b16fa483
        components.Gripper.Right.Axis = _Group()  # 自動生成 0ec6d1cec3d8
        components.Gripper.Right.Finger = _Group()  # 自動生成 a74906de4bad
        components.Gripper.Right.Pad = _Group()  # 自動生成 d223d96488bb
        components.Gripper.Right.Contact = _Group()  # 自動生成 8f117342f3f0
        components.Workpiece = _Group()  # 自動生成 b2fce926c555
        components.Support = _Group()  # 自動生成 ff90867ee1b4
        components.Arm.Joint1.Drive = _Group()  # 自動生成 041f4fe51ce1
        components.Arm.Joint2.Drive = _Group()  # 自動生成 4ddd68de369a
        components.Arm.Joint3.Drive = _Group()  # 自動生成 14959fabe21b
        components.Arm.Joint4.Drive = _Group()  # 自動生成 1be48fad7561
        components.Arm.Joint5.Drive = _Group()  # 自動生成 0e6b8397ba01
        components.Arm.Joint6.Drive = _Group()  # 自動生成 e9a6f51144fd
        components.Arm.Joint7.Drive = _Group()  # 自動生成 09f028be2f0d
        components.Gripper.Left.Drive = _Group()  # 自動生成 8da99218a24d
        components.Gripper.Right.Drive = _Group()  # 自動生成 9ad70669ec1b
        components.Arm.Joint1.Axis.phi = _read_0  # 自動生成 f77ea8970ea4
        components.Arm.Joint1.Axis.w = _read_1  # 自動生成 fc4a922d698e
        components.Arm.Joint1.Link.x = _read_2  # 自動生成 310be7ed3c9a
        components.Arm.Joint1.Link.y = _read_3  # 自動生成 b8f76a94f932
        components.Arm.Joint1.Link.q = _read_4  # 自動生成 8fbb9b551c06
        components.Arm.Joint1.Link.m = _read_5  # 自動生成 87c291ed0bb2
        components.Arm.Joint1.Link.r_CM_x = _read_6  # 自動生成 986c76e0228b
        components.Arm.Joint1.Link.r_CM_y = _read_7  # 自動生成 5e777f603910
        components.Arm.Joint1.Link.r_CM_z = _read_8  # 自動生成 38794c4409c2
        components.Arm.Joint2.Axis.phi = _read_9  # 自動生成 c1f0b7d123e2
        components.Arm.Joint2.Axis.w = _read_10  # 自動生成 6786d9b25645
        components.Arm.Joint2.Link.x = _read_11  # 自動生成 8f127c923471
        components.Arm.Joint2.Link.y = _read_12  # 自動生成 d6948ce753a1
        components.Arm.Joint2.Link.q = _read_13  # 自動生成 6ca31f750a32
        components.Arm.Joint2.Link.m = _read_14  # 自動生成 bff529c4135c
        components.Arm.Joint2.Link.r_CM_x = _read_15  # 自動生成 303b50deeb5a
        components.Arm.Joint2.Link.r_CM_y = _read_16  # 自動生成 82b3372dbbd2
        components.Arm.Joint2.Link.r_CM_z = _read_17  # 自動生成 6ac0a9175168
        components.Arm.Joint3.Axis.phi = _read_18  # 自動生成 463498dbc749
        components.Arm.Joint3.Axis.w = _read_19  # 自動生成 7f811df39f2e
        components.Arm.Joint3.Link.x = _read_20  # 自動生成 b57824203404
        components.Arm.Joint3.Link.y = _read_21  # 自動生成 fe2e7dba7fad
        components.Arm.Joint3.Link.q = _read_22  # 自動生成 587f6d1599a9
        components.Arm.Joint3.Link.m = _read_23  # 自動生成 9df6244a01a7
        components.Arm.Joint3.Link.r_CM_x = _read_24  # 自動生成 82589267c7df
        components.Arm.Joint3.Link.r_CM_y = _read_25  # 自動生成 d280ee643eec
        components.Arm.Joint3.Link.r_CM_z = _read_26  # 自動生成 dbdc01a50bcc
        components.Arm.Joint4.Axis.phi = _read_27  # 自動生成 927ca052ec2b
        components.Arm.Joint4.Axis.w = _read_28  # 自動生成 a86b4e1675f4
        components.Arm.Joint4.Link.x = _read_29  # 自動生成 057107e476f4
        components.Arm.Joint4.Link.y = _read_30  # 自動生成 723524dc8983
        components.Arm.Joint4.Link.q = _read_31  # 自動生成 99f4bd43770f
        components.Arm.Joint4.Link.m = _read_32  # 自動生成 da9cec711ee3
        components.Arm.Joint4.Link.r_CM_x = _read_33  # 自動生成 a3fda8b3fc9a
        components.Arm.Joint4.Link.r_CM_y = _read_34  # 自動生成 d64618820734
        components.Arm.Joint4.Link.r_CM_z = _read_35  # 自動生成 0c42fbf6cead
        components.Arm.Joint5.Axis.phi = _read_36  # 自動生成 75f7ad5c0013
        components.Arm.Joint5.Axis.w = _read_37  # 自動生成 19879d2cb6ab
        components.Arm.Joint5.Link.x = _read_38  # 自動生成 0b81452196db
        components.Arm.Joint5.Link.y = _read_39  # 自動生成 ecc972256f18
        components.Arm.Joint5.Link.q = _read_40  # 自動生成 aa46fe6ba995
        components.Arm.Joint5.Link.m = _read_41  # 自動生成 c82828f34fd2
        components.Arm.Joint5.Link.r_CM_x = _read_42  # 自動生成 696d47f295c4
        components.Arm.Joint5.Link.r_CM_y = _read_43  # 自動生成 dc41914e49ec
        components.Arm.Joint5.Link.r_CM_z = _read_44  # 自動生成 21d7b790e11b
        components.Arm.Joint6.Axis.phi = _read_45  # 自動生成 49cf1d689d99
        components.Arm.Joint6.Axis.w = _read_46  # 自動生成 b044b13b00bb
        components.Arm.Joint6.Link.x = _read_47  # 自動生成 7b5bb755ba3a
        components.Arm.Joint6.Link.y = _read_48  # 自動生成 bed33b2c8021
        components.Arm.Joint6.Link.q = _read_49  # 自動生成 d4e9caf8882e
        components.Arm.Joint6.Link.m = _read_50  # 自動生成 0952ea055df0
        components.Arm.Joint6.Link.r_CM_x = _read_51  # 自動生成 fa232238dc80
        components.Arm.Joint6.Link.r_CM_y = _read_52  # 自動生成 3c8e767555c4
        components.Arm.Joint6.Link.r_CM_z = _read_53  # 自動生成 ec04beb1ae8c
        components.Arm.Joint7.Axis.phi = _read_54  # 自動生成 9098de3c46d2
        components.Arm.Joint7.Axis.w = _read_55  # 自動生成 2ad463b063ab
        components.Arm.Joint7.Link.x = _read_56  # 自動生成 7df83ba6443e
        components.Arm.Joint7.Link.y = _read_57  # 自動生成 f22a9c954af8
        components.Arm.Joint7.Link.q = _read_58  # 自動生成 3b795452191e
        components.Arm.Joint7.Link.m = _read_59  # 自動生成 496841d2d7a4
        components.Arm.Joint7.Link.r_CM_x = _read_60  # 自動生成 cc43be5fe43d
        components.Arm.Joint7.Link.r_CM_y = _read_61  # 自動生成 83d4a9902b93
        components.Arm.Joint7.Link.r_CM_z = _read_62  # 自動生成 58159149cf2a
        components.Gripper.Flange.x = _read_63  # 自動生成 c36ac4a41b0d
        components.Gripper.Flange.y = _read_64  # 自動生成 92f8dbeef4e3
        components.Gripper.Flange.q = _read_65  # 自動生成 41afea502b16
        components.Gripper.Flange.m = _read_66  # 自動生成 51cc2d6e6ee4
        components.Gripper.Flange.r_CM_x = _read_67  # 自動生成 f51db6664143
        components.Gripper.Flange.r_CM_y = _read_68  # 自動生成 4b16c56a4118
        components.Gripper.Flange.r_CM_z = _read_69  # 自動生成 9e14e565512e
        components.Gripper.Hand.x = _read_70  # 自動生成 9972362e7f97
        components.Gripper.Hand.y = _read_71  # 自動生成 4b3b6356539e
        components.Gripper.Hand.z = _read_72  # 自動生成 9e7ca79f5e38
        components.Gripper.Hand.q = _read_73  # 自動生成 793521a9b1e4
        components.Gripper.Hand.m = _read_74  # 自動生成 c2a207043920
        components.Gripper.Hand.r_CM_x = _read_75  # 自動生成 1d7ac8c39398
        components.Gripper.Hand.r_CM_y = _read_76  # 自動生成 386ae5e14623
        components.Gripper.Hand.r_CM_z = _read_77  # 自動生成 540143b29443
        components.Gripper.Left.Axis.s = _read_78  # 自動生成 673ab8d55c0e
        components.Gripper.Left.Axis.v = _read_79  # 自動生成 9add0c36d330
        components.Gripper.Left.Finger.length = _read_80  # 自動生成 e75e73c7e26d
        components.Gripper.Left.Finger.massPerLength = _read_81  # 自動生成 d8995de76ee1
        components.Gripper.Left.Pad.x = _read_82  # 自動生成 f641f2566477
        components.Gripper.Left.Pad.y = _read_83  # 自動生成 630cb12d73b1
        components.Gripper.Left.Pad.q = _read_84  # 自動生成 64253bbfc6e6
        components.Gripper.Left.Pad.m = _read_85  # 自動生成 95fc5adaf7f4
        components.Gripper.Left.Pad.r_CM_x = _read_86  # 自動生成 b3693800fbb1
        components.Gripper.Left.Pad.r_CM_y = _read_87  # 自動生成 9435a79f55db
        components.Gripper.Left.Pad.r_CM_z = _read_88  # 自動生成 798804054748
        components.Gripper.Left.Contact.fn = _read_89  # 自動生成 af37b1d1a974
        components.Gripper.Right.Axis.s = _read_90  # 自動生成 87767676fdee
        components.Gripper.Right.Axis.v = _read_91  # 自動生成 f43c80e9b7a4
        components.Gripper.Right.Finger.length = _read_92  # 自動生成 133b3436b046
        components.Gripper.Right.Finger.massPerLength = _read_93  # 自動生成 11723990a413
        components.Gripper.Right.Pad.x = _read_94  # 自動生成 db2c1b4d107d
        components.Gripper.Right.Pad.y = _read_95  # 自動生成 c64c587ce7e5
        components.Gripper.Right.Pad.q = _read_96  # 自動生成 ede62d0a114a
        components.Gripper.Right.Pad.m = _read_97  # 自動生成 8d2ecc3639a2
        components.Gripper.Right.Pad.r_CM_x = _read_98  # 自動生成 94341ebbe9c3
        components.Gripper.Right.Pad.r_CM_y = _read_99  # 自動生成 ba25cdf03b5a
        components.Gripper.Right.Pad.r_CM_z = _read_100  # 自動生成 cb6450a00147
        components.Gripper.Right.Contact.fn = _read_101  # 自動生成 89cc015ad60a
        components.Workpiece.x = Workpiece_x  # 自動生成 6dbd50b8993e
        components.Workpiece.y = Workpiece_y  # 自動生成 e79cacb755e6
        components.Workpiece.q = Workpiece_q  # 自動生成 19615e108848
        components.Workpiece.r_CM_x = Workpiece_r_CM_x  # 自動生成 4b1d6be8a07b
        components.Workpiece.r_CM_y = Workpiece_r_CM_y  # 自動生成 f67942a64da6
        components.Workpiece.r_CM_z = Workpiece_r_CM_z  # 自動生成 8de6f449410f
        components.Support.fn = Support_fn  # 自動生成 bb92cfadba8d
        components.Arm.Joint1.Drive.tau0 = 0.0  # 自動生成 9e9158690e88
        components.Arm.Joint2.Drive.tau0 = 0.0  # 自動生成 cbc3fb23d614
        components.Arm.Joint3.Drive.tau0 = 0.0  # 自動生成 d888b1d40c94
        components.Arm.Joint4.Drive.tau0 = 0.0  # 自動生成 9a1469cf3fb4
        components.Arm.Joint5.Drive.tau0 = 0.0  # 自動生成 2135574ccd6e
        components.Arm.Joint6.Drive.tau0 = 0.0  # 自動生成 b5ebdc39b185
        components.Arm.Joint7.Drive.tau0 = 0.0  # 自動生成 623ca2738b10
        components.Gripper.Left.Drive.F = 0.0  # 自動生成 4f0daa2803a7
        components.Gripper.Right.Drive.F = 0.0  # 自動生成 8fdc815a6b15
        # >>> 制御処理  # 自動生成 cbb5f4e38287
        from math import atan2, hypot, sin, cos, acos, pi

        # Metres, seconds, radians and newtons. Target the midpoint of the finger pads.
        reach, pick_y, place_y = .470, -.215, .215
        hover_z, grasp_z, approach_z = .200, .031, .035
        tool_offset = .0584 + .04525
        grip_force = 5.

        def angles(x, y, z):
            # Closed-form inverse kinematics for a vertical tool and parallel jaws.
            azimuth = atan2(y, x)
            r, h = hypot(x, y) - .088, z + .107 + tool_offset - .333
            a, b = hypot(.316, .0825), hypot(.384, .0825)
            elbow = acos((r * r + h * h - a * a - b * b) / (2 * a * b))
            shoulder = atan2(r, h) - atan2(b * sin(elbow), a +
                                           b * cos(elbow)) - atan2(.0825, .316)
            joint4 = -elbow - atan2(.0825, .316) - atan2(.0825, .384)
            return azimuth, shoulder, 0., joint4, 0., shoulder - joint4, azimuth + pi / 4

        def ramp(t, start, duration):
            u = min(1., max(0., (t - start) / duration))
            return u**3 * (10. - 15. * u + 6. * u * u)

        def limit(x, max_abs):
            return min(max(x, -max_abs), max_abs)

        arm, grip = components.Arm, components.Gripper
        fingers = (grip.Left, grip.Right)
        if time == 0:
            self.lift = self.release = None
            self.last_time = 0.

        # Wait for both jaws before lifting and for bench contact before opening.
        if self.lift is None and time >= 1.18 and min(f.Contact.fn for f in fingers) > 3.:
            self.lift = time
        carry = time - self.lift if self.lift is not None else 0.
        if self.release is None and carry > 2.40 and components.Support.fn > .6:
            self.release = time
        release = time - self.release if self.release is not None else 0.

        # Approach, lift and translate with zero endpoint velocity and acceleration.
        y = pick_y + (place_y - pick_y) * ramp(carry, .75, 1.10)
        z = hover_z - (hover_z - grasp_z) * \
            (ramp(time, 0., .75) - ramp(carry, 0., .72))
        # Slow down over the last few millimetres and stop the approach on contact.
        descent = carry - release
        z -= (hover_z - approach_z) * ramp(descent, 1.9, .80) + \
            0.008 * ramp(descent, 2.70, .52)
        # Follow the box down as the flexible fingers straighten during release.
        z -= .0006 * ramp(release, .01, .09)
        z += (hover_z - z) * ramp(release, .30, .62)
        target = angles(reach, y, z)

        # Project each local centre of mass onto the horizontal plane.
        def projected_com(body):
            w, x, y, z = body.q
            a, b, c = body.r_CM_x, body.r_CM_y, body.r_CM_z
            cx = body.x + (1 - 2 * (y * y + z * z)) * a + 2 * \
                (x * y - w * z) * b + 2 * (x * z + w * y) * c
            cy = body.y + 2 * (x * y + w * z) * a + (1 - 2 *
                                                     (x * x + z * z)) * b + 2 * (y * z - w * x) * c
            return cx, cy

        joints = (arm.Joint1, arm.Joint2, arm.Joint3,
                  arm.Joint4, arm.Joint5, arm.Joint6, arm.Joint7)
        kp = (2500, 3200, 2400, 2000, 1200, 1100, 800)
        kd = (130, 150, 110, 90, 40, 40, 30)
        torque_limit = (87, 87, 87, 87, 12, 12, 12)
        dt = time - self.last_time
        # Sum downstream gravity moments about each measured joint axis.
        mass = mx = my = 0.
        for body in (grip.Flange, grip.Hand, grip.Left.Pad, grip.Right.Pad):
            dx, dy = projected_com(body)
            mx, my, mass = mx + body.m * dx, my + body.m * dy, mass + body.m
        # The two symmetric blades have their combined centre near the tool axis.
        blade_mass = sum(jaw.Finger.length *
                         jaw.Finger.massPerLength for jaw in fingers)
        mx += blade_mass * grip.Hand.x
        my += blade_mass * grip.Hand.y
        mass += blade_mass
        for i in reversed(range(7)):
            joint = joints[i]
            body, axis = joint.Link, joint.Axis
            dx, dy = projected_com(body)
            mx, my, mass = mx + body.m * dx, my + body.m * dy, mass + body.m
            w, qx, qy, qz = body.q
            ax, ay = 2 * (qx * qz + w * qy), 2 * (qy * qz - w * qx)
            gravity = 9.80665 * \
                (ax * (my - mass * body.y) - ay * (mx - mass * body.x))
            speed = (target[i] - self.last_q[i]) / dt if dt > 0. else 0.
            torque = gravity + \
                kp[i] * (target[i] - axis.phi) + kd[i] * (speed - axis.w)
            joint.Drive.tau0 = limit(torque, torque_limit[i])
        self.last_time, self.last_q = time, target

        # Close a little beyond first contact to take up the elastic deflection.
        opening = .037 - .017 * \
            (ramp(time, .82, .24) - ramp(release, .02, .21))
        grip_gain = ramp(time, 1.06, .07) * (1. - ramp(release, 0., .04))
        for finger in fingers:
            axis = finger.Axis
            effort = 2300 * (opening - axis.s) - 36 * axis.v
            if grip_gain > 0.:
                force_error = grip_force - finger.Contact.fn
                effort -= grip_gain * (grip_force + .25 * force_error)
            finger.Drive.F = limit(effort, 12.)

        q = grip.Hand.q
        controller["log"]["ToolZ"] = grip.Hand.z + \
            tool_offset * (1 - 2 * (q.x * q.x + q.y * q.y))
        controller["log"]["TargetY"] = y
        controller["log"]["CenterY"] = projected_com(components.Workpiece)[1]
        controller["log"]["TargetZ"] = z
        controller["log"]["TargetQ1"] = target[0]
        # <<< 制御処理
        return controller, components.Arm.Joint1.Drive.tau0, components.Arm.Joint2.Drive.tau0, components.Arm.Joint3.Drive.tau0, components.Arm.Joint4.Drive.tau0, components.Arm.Joint5.Drive.tau0, components.Arm.Joint6.Drive.tau0, components.Arm.Joint7.Drive.tau0, components.Gripper.Left.Drive.F, components.Gripper.Right.Drive.F  # 自動生成 1020f0d9e4e3
