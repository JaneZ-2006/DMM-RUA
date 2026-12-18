# SDK v1 查找表

下面是文档符号，省略参数和初始化。优先检索已有 Python 封装中的同名调用，确认本机版本、返回类型、错误码、超时与退出方式后再使用。下表不构成可直接下发的命令。

| 需求 | 官方符号 | 结果如何解释 |
|---|---|---|
| 头图、深度 | robot.head_camera.get_rgb_image / get_depth_image | 检查时间差、编码、深度尺度、配准和有效像素 |
| 腕图 | robot.left_arm_camera.get_raw_image / robot.right_arm_camera.get_raw_image | 核对手臂侧、画面方向和时间戳 |
| 读手臂 | robot.left_arm 或 robot.right_arm 下 get_joint_states_stream、get_end_pose_stream | 取最近有效帧，退出时释放流 |
| 控制模式 | robot.system.set_work_mode、robot.robot_control.set_manipulator_control_mode | 切模式有副作用，按现有控制程序统一管理 |
| 轨迹 | arm.set_joint_positions、arm.set_end_pose | 由本地控制器插值和发包，Codex 不逐点调度 |
| 定位 | robot.navigation.get_map_list、start_localization、cancel_navigation | 取消导航与停止定位是两件事，取消不代表整机已停 |
| 底盘 | robot.chassis.get_odometry、get_global_position、move_to_global_position、move_to_relative_position | 核对坐标模式和到达误差。相对移动重放会累积位移 |
| 夹爪、整机停机 | 待核对本机封装 | 不猜测接口名、力度或开度 |

官方机械臂示例分别使用 500 Hz 关节插值和 200 Hz 末端插值。它们只说明示例实现，不能直接作为本机频率要求。SDK 返回成功、动作执行完成、物体达到目标是三个独立判据。

## 只读查找

在机器人项目根目录执行下列静态检索。只读源码，不启动 SDK。

```sh
git grep -nE 'get_end_pose_stream|get_joint_states_stream|set_end_pose|set_joint_positions|gripper|set_manipulator_control_mode' -- '*.py'
git grep -nE 'get_rgb_image|get_raw_image|get_depth_image|move_to_global_position|start_localization|cancel_navigation' -- '*.py'
```

找到后在 validated_motions.md 填写入口、参数和证据。遇到 SetManipulatorControlMode failed: status: 2，保留原始错误，按当前版本枚举查证，不能仅凭数字解释为某一种错误。

## 官方原文

- [机械臂](https://x2robot.com/en/docs/quantax1pro/v1/sdk/basic-examples/python-api-examples/robot-arm-control)
- [相机](https://x2robot.com/en/docs/quantax1pro/v1/sdk/api-overview/perception-module)
- [底盘](https://x2robot.com/en/docs/quantax1pro/v1/sdk/basic-examples/python-api-examples/chassis-motion-control)
- [导航](https://x2robot.com/en/docs/quantax1pro/v1/sdk/api-overview/navigation-module)
