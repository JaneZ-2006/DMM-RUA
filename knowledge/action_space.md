# 可用动作

由 tools 下同名模块导入。首参 rt 为 Runtime 实例，arm 取 left 或 right。全部接口待真机验证。当前可离线构造计划、接入测试后端和分析记录。SDK 符号见 sdk_reference.md，现场适用范围见 validated_motions.md。

| 模块与调用（省略 rt） | 输入与前提 | 返回及成功依据 | 常见失败 |
|---|---|---|---|
| observation.observe_head() | head 光学系，已同步配准 | 时间、位姿、RGB JPG 和深度 NPY 路径，尺度见标定 | 深度无效、不同步 |
| observation.observe_wrist(arm) | 对应 wrist 光学系 | 同上，仅 JPG，侧别匹配 | 遮挡、帧过期 |
| observation.observe_phone(network="tailscale") | iPhone OctoStream 外部 RGB，像素坐标，可选 lan | 单帧 JPG 路径、宽高、本机收帧时间 received_at | RTSP 超时或解码失败 |
| manipulation.get_ee_pose(arm) | 有效位姿流 | 最新 T_arm_ee，4×4，m | 流中断、参考系未知 |
| manipulation.move_ee_relative(arm, delta_m) | arm 系三维平移，姿态固定，起点已知 | 实测末端到达容差内 | 起点变化、不可达 |
| manipulation.move_ee_absolute(arm, pose) | 目标 T_arm_ee | 同上 | 限位、碰撞 |
| gripper.open_gripper(arm) | 有支撑或空爪，现场开爪配置 | 开到位反馈 | 卡滞 |
| gripper.close_gripper(arm) | 夹持区已对齐，现场夹持配置 | 闭合反馈，持瓶另判 | 空抓、滑动 |
| navigation.navigate_to(station) | A/B 标定地图位置 m,m,rad，运输姿态 | 实测 map 位姿、停稳和定位反馈 | 定位丢失、超差 |
| motion_validator.validate_motion(plan) | 独立校验器检查完整候选计划和当前状态 | 通过返回绑定计划的执行凭据 | 缺标定、拒绝或无凭据 |

运动返回控制器反馈字典，要求 status 为 COMPLETED，再按 success_criteria.md 判断现场效果。异常查 history.jsonl，未知结果按 recovery_policy.md 处理。几何计算 geometry.ee_position(spout, rotation, offset) 输入 arm 系目标、末端旋转与 ee 系偏移，输出 arm 系末端位置，单位 m。

## 阶段程序动作

run(ctx) 用 ctx.act(action, **params) 调用本地规划器。每次依据同一帧的 next_allowed_actions、最新状态和独立校验凭据执行。以下四项为新增后端契约，均待现场实现与验证。共同返回 status、action_id，并由随后采样复核。缺少候选、标定或反馈时停止推进。

| 动作 | 参数与坐标 | 控制器负责 | 结果 |
|---|---|---|---|
| grasp | 当前帧 candidate_id、color | 从 tray_A 候选解析接近、夹持、试提及运输姿态 | 稳定持瓶 |
| align | rim 为当前 arm 系筒口中心 xyz，m，arm 为持瓶侧 | 计算瓶口补偿与回正路径 | 对准且视野有效 |
| pour_increment | profile_id 对应实测增量范围 mL | 执行一次已标定闭环增量、停流、回正、等待稳定 | 新液面读数及误差 |
| place | tray 为当前 T_arm_tray_A，origin 为初始 T_tray_A_bottle，单位 m | 恢复原位、核实支撑、释放与退让 | 原位放稳且空爪 |

navigate_to 沿用上表。候选 ID 和读数必须由设备端绑定到当前有效观测。各动作的前后置条件见 stage_contracts.md。
