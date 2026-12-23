# 抓放动作

阶段程序通过 `ctx.act(action, **params)` 调用控制器。动作前核对 next_allowed_actions，独立校验器核实完整轨迹、起点、标定和当前状态后签发一次性凭据。设备执行后返回 status 和 action_id，随后按[完成判据](success_criteria.md)核实反馈。

`get_ee_pose(rt, arm)` 读取当前 T_arm_ee。arm 为 left 或 right。候选 ID 与桌面目标均由设备端绑定到有效观测。坐标和参数见[阶段契约](stage_contracts.md)，现场适用范围见[验证记录](validated_motions.md)。

每个动作都绑定最新 source_sequence、arm、candidate_id 和 color。首次请求中的 path 用于校验完整参考方案。每段允许多次小步运动，各步单独验证、单独反馈。

- move_ee_absolute 携带实测 start_pose、当前关键位姿 goal、单步平移上限 step_limit_m、单步目标 pose 和 final_step。只执行到 pose。ee_reached 对应该步。final_step 表示预计可在本步到达 goal，仍须对照最新观测确认。中间步继续允许同一动作。
- return_home 携带实测 start_joints_rad、单步目标 joints_rad、最终 home_joints_rad、final_step 和 maintain_grip。只执行到 joints_rad。每步都要返回 arm_joints_rad，带载时保持直立、夹持稳定。最终回零按标定容差和动作反馈确认。
- 开闭爪不分段。只有对应阶段末步到达且满足以下条件才可切换动作。每个小步都要求底盘停稳、定位有效和该步所需的持瓶或空爪反馈。

## A_PICK

| 动作 | 参数与坐标 | 控制器负责 | 结果 |
|---|---|---|---|
| open_gripper | path | 绑定初始观测和参考方案，空爪打开 | gripper_open |
| move_ee_absolute | waypoint 为 pregrasp 或 grasp，pose 为 T_arm_ee | 依次接近、对准 | ee_reached、gripper_open，grasp 到位后 grasp_aligned |
| close_gripper | 同一候选 | 按现场夹持标定闭合 | gripper_contact |
| move_ee_absolute | waypoint 为 lift，pose 为 T_arm_ee | 试提并检查瓶随爪运动 | ee_reached、bottle_held、grip_verified、slip_free、upright |
| return_home | joints_rad、maintain_grip=true | 保持夹持和瓶身直立，按带载轨迹回到标定零位 | arm_joints_rad、bottle_held、grip_verified、slip_free、upright、transport_ready |

## TABLE_PLACE

每步还携带 target_id。上方接近和下放期间更新同一目标与夹持关系。退离全程检查空爪和瓶子稳定。

| 动作 | 参数与目标 | 进入下一步所需反馈 |
|---|---|---|
| move_ee_absolute | waypoint=above、pose，首步包含 path | ee_reached、持瓶无滑移且直立、同一目标 slot_free |
| move_ee_absolute | waypoint=lower、pose | ee_reached、持瓶无滑移且直立、at_target、bottle_supported |
| open_gripper | 在支撑成立时释放 | gripper_open、bottle_held 为假、at_target、upright、bottle_stable |
| move_ee_absolute | waypoint=retreat、pose | 继续满足放稳和空爪条件，ee_reached、gripper_clear |
| return_home | joints_rad、maintain_grip=false | 实测关节在零位容差内，瓶子仍在目标位置直立放稳，夹爪打开且脱离 |
