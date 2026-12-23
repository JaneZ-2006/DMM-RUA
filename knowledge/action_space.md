# 抓放动作

阶段程序通过 `ctx.act(action, **params)` 调用控制器。动作前核对 next_allowed_actions，独立校验器核实完整轨迹、起点、标定和当前状态后签发一次性凭据。设备执行后返回 status 和 action_id，随后按[完成判据](success_criteria.md)核实反馈。

`get_ee_pose(rt, arm)` 读取当前 T_arm_ee。arm 为 left 或 right。候选 ID 与桌面目标均由设备端绑定到有效观测。坐标和参数见[阶段契约](stage_contracts.md)，现场适用范围见[验证记录](validated_motions.md)。

A_PICK 的各步均携带 arm、candidate_id 和 color。动作名与参数对应如下。

| 动作 | 参数与坐标 | 控制器负责 | 结果 |
|---|---|---|---|
| open_gripper | source_sequence、path | 绑定当前帧与完整获准路径，空爪打开 | gripper_open |
| move_ee_absolute | waypoint 为 pregrasp 或 grasp，pose 为 T_arm_ee | 依次接近、对准 | ee_reached、gripper_open，grasp 到位后 grasp_aligned |
| close_gripper | 同一候选 | 按现场夹持标定闭合 | gripper_contact |
| move_ee_absolute | waypoint 为 lift，pose 为 T_arm_ee | 试提并检查瓶随爪运动 | ee_reached、bottle_held、grip_verified、slip_free、upright |
| return_home | joints_rad、maintain_grip=true | 保持夹持和瓶身直立，按带载轨迹回到标定零位 | arm_joints_rad、bottle_held、grip_verified、slip_free、upright、transport_ready |

TABLE_PLACE 使用以下五步。每步携带 arm、color、candidate_id 和 target_id，反馈与当前动作绑定。

| 动作 | 参数与目标 | 进入下一步所需反馈 |
|---|---|---|
| move_ee_absolute | waypoint=above、pose、完整 path、source_sequence | ee_reached、持瓶无滑移且直立、同一目标 slot_free |
| move_ee_absolute | waypoint=lower、pose | ee_reached、持瓶无滑移且直立、at_target、bottle_supported |
| open_gripper | 在支撑成立时释放 | gripper_open、bottle_held 为假、at_target、upright、bottle_stable |
| move_ee_absolute | waypoint=retreat、pose | 继续满足放稳和空爪条件，ee_reached、gripper_clear |
| return_home | joints_rad、maintain_grip=false | 实测关节在零位容差内，瓶子仍在目标位置直立放稳，夹爪打开且脱离 |
