# 可用动作

由 tools 下同名模块导入。首参 rt 为 Runtime 实例，arm 取 left 或 right。全部接口待真机验证。当前可离线构造计划、接入测试后端和分析记录。SDK 符号见 sdk_reference.md，现场适用范围见 validated_motions.md。

| 模块与调用（省略 rt） | 输入与前提 | 返回及成功依据 | 常见失败 |
|---|---|---|---|
| observation.observe_head() | head 光学系，已同步配准 | 时间、位姿、RGB JPG 和深度 NPY 路径，尺度见标定 | 深度无效、不同步 |
| observation.observe_wrist(arm) | 对应 wrist 光学系 | 同上，仅 JPG，侧别匹配 | 遮挡、帧过期 |
| manipulation.get_ee_pose(arm) | 有效位姿流 | 最新 T_arm_ee，4×4，m | 流中断、参考系未知 |
| manipulation.move_ee_relative(arm, delta_m) | arm 系三维平移，姿态固定，起点已知 | 实测末端到达容差内 | 起点变化、不可达 |
| manipulation.move_ee_absolute(arm, pose) | 目标 T_arm_ee | 同上 | 限位、碰撞 |
| gripper.open_gripper(arm) | 有支撑或空爪，现场开爪配置 | 开到位反馈 | 卡滞 |
| gripper.close_gripper(arm) | 夹持区已对齐，现场夹持配置 | 闭合反馈，持瓶另判 | 空抓、滑动 |
| navigation.navigate_to(station) | A/B 标定地图位置 m,m,rad，运输姿态 | 实测 map 位姿、停稳和定位反馈 | 定位丢失、超差 |
| motion_validator.validate_motion(plan) | 独立校验器检查完整候选计划和当前状态 | 通过返回绑定计划的执行凭据 | 缺标定、拒绝或无凭据 |

运动返回控制器反馈字典，要求 status 为 COMPLETED，再按 success_criteria.md 判断现场效果。异常查 history.jsonl，未知结果按 recovery_policy.md 处理。几何计算 geometry.ee_position(spout, rotation, offset) 输入 arm 系目标、末端旋转与 ee 系偏移，输出 arm 系末端位置，单位 m。
