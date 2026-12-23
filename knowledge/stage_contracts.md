# 抓放阶段接口

每个阶段在 programs/generated/ 中导出 run(ctx)，返回 StageResult。默认执行 pick，place 可从持瓶零位独立运行，pick-place 在同一会话按下表顺序执行。单位与变换见 [坐标约定](coordinate_system.md)。

| 阶段 | 模块 | 本轮定位、决策和交接 |
|---|---|---|
| A_PICK | grasp | 从零位接近、夹持、试提并持瓶归零。交接 arm、color、candidate_id、origin |
| TABLE_PLACE | table_place | 独立或接续 A_PICK。放到当前桌面指定目标，退离并空爪归零 |

## 滚动规划

初次送审包括参考位姿、接触顺序和回程条件。每轮只下发一个子目标，独立校验器根据最新观测、当前载荷和剩余操作重新验证完整候选轨迹及退路。一次凭据只对应这一步，参考位姿不能直接连续执行。每步返回后按动作 ID 和新的 sequence 获取反馈。

`calibration.json` 的 incremental 字段用于控制步长和反馈判据。真机取值需现场标定，模拟参数仅用于离线测试。

| 参数 | 用途 |
|---|---|
| max_step_m、max_rotation_rad | 每步平移距离和最短旋转角的上限，两者采用相同进度比例 |
| approach_fraction、fine_step_m | 仅用于抓瓶接近。比例在 0 与 1 之间，近距离步长须大于位置容差且不超过 max_step_m |
| position_tolerance_m、rotation_tolerance_rad | 核对每步实测末端位置、朝向和当前阶段目标 |
| max_target_shift_m、max_target_rotation_rad | 跟踪期间相对初始参考目标的最大偏移，超出后停止 |
| max_joint_step_rad | 回程每个关节相对本次实测值允许提出的最大变化，设备须另行保证带载直立和避碰 |
| stage_budget | 每阶段动作总数上限，含夹爪指令和各小步。程序预算与实时保护独立 |

## 抓取归零

在 A 点用 `grasp_candidates` 定位。候选包含 id、color、feasible、arm、origin 和 grasp。origin 是接触前的 T_tray_A_bottle，grasp 是闭爪目标 T_arm_ee，均为 4×4 矩阵。按颜色和可行性选择，多个方向对应同一原位时沿用后端顺序。原位冲突时请求重新定位。

1. 在 `calibration.json` 的 `arms.left` 或 `arms.right` 中配置工作臂。按 `frames.joint_order` 填写 home_joints_rad。起点和终点都用实测 `arm_joints_rad[arm]` 逐关节对比，允许误差为 home_tolerance_rad。
2. 从 `get_ee_pose` 读起点。每帧在原 candidate_id、arm 和 color 下取可行抓取位姿，更新旋转 R 与平移 p。预抓取位置为 `p - R · approach_ee_m`，接近位移在 ee 系表达。只有最新目标和末端实测收敛且对准确认后才闭爪。
3. 以闭爪实测位姿加一次 arm 系 lift_arm_m 得到固定试提目标。每次位移后检查瓶随爪运动、无滑移和直立。回程每步读取关节反馈，确认未失去夹持。
4. 反馈必须属于当次动作。开到位、到达目标、对准、接触、随动和无滑移等判据见 [动作表](action_space.md)。持瓶归零后独立会话结束，连续抓放进入 TABLE_PLACE。后续程序可读取 `ctx.previous["A_PICK"]["artifacts"]`。

在 pregrasp 和 grasp 期间，d 为当前实测末端到最新闭爪目标的三维直线距离，单位为米。单步平移上限为 `min(max_step_m, max(fine_step_m, d * approach_fraction))`。实际步长还受当前关键位姿的剩余距离和旋转上限约束。开爪前按相同规则估算接近所需步数。

## 桌面放瓶归零

- `workflow="place"` 从持瓶零位开始，`workflow="pick-place"` 先做 A_PICK。设备通过 `held_bottle` 提供当前持瓶的 arm、color 和 candidate_id。连续执行时与取瓶交接信息核对。
- 当前观测提供 `table_target`，包含 id 和瓶子放稳时的 `T_arm_bottle`，以及 `slot_free` 和实测 `T_ee_bottle`。目标位姿包含瓶底相对瓶子坐标系的高度补偿，不能直接用桌面高度替代末端高度。设备在目标或夹持关系失效时应拒绝已绑定的计划。
- 接近和下放每步按同一 id 的最新观测重新计算 `T_arm_bottle · inverse(T_ee_bottle)`。沿 arm 系 lift_arm_m 偏移得到上方点。提前接触时停止。确认到达并受支撑后才释放，以释放后实测位姿沿 ee 系 approach_ee_m 的反方向计算一次退离点。
- 放瓶手臂从开始到结束均使用同一标定零位。成功产物包含 arm、color、candidate_id 和 target。后续操作可读取 `ctx.previous["TABLE_PLACE"]["artifacts"]`。一旦执行中断，保留 pending，先核对原动作，尤其不能在释放结果未知时重发开爪或重新放置。

## 本地决策

- ctx.task、ctx.state、ctx.calibration、ctx.previous 和 ctx.experience 提供任务、最新实测、标定、已完成阶段证据及匹配目录。前序产物用 ctx.previous[阶段名]["artifacts"] 读取。
- 初次 ctx.locate(key) 缺失时允许一次补采。ctx.require 要求指定标志明确为真。ctx.act 经 motion_validator 校验，每次完成后刷新状态并核对动作 ID。模拟每阶段最多 96 次动作。可用 run_task(rt, budget=...) 指定程序预算。首次执行前估算最少步数，预算不足时请求重规划。已开始后预算用尽则阻塞并保留 pending。
- ctx.complete 返回 SUCCESS 和产物。执行器复核反馈后保存证据并推进。REPLAN_REQUIRED 结束本轮，Codex 可读取 failed 目录中的 feedback、程序与状态来修改该阶段。BLOCKED 或中断时保留 pending，先查询原动作及现场状态。已确认中止时调用 rt.finish_stage(stage, evidence, aborted=True) 归档。禁止清掉 pending 后盲目重放。
- 每个动作只执行一次，结果未知时终止推进。按 recovery_policy.md 处理设备异常。完成所选流程后 current_stage 为空。

## 程序复用

经验按执行模式、标定 ID、阶段和对象筛选。两个阶段均按颜色区分。只有程序内容与当前版本 SHA-256 一致才加载归档副本。归档仅复制阶段脚本，依赖代码由设备标定中的 code_revision 标识，部署变更须同步更新标定 ID。

现场程序从 programs/validated/ 加载，同名模块需在 index.json 中按阶段登记 sha256 和 calibrations（适用标定 ID 数组）。仅在 validated_motions.md 有对应真机依据后登记。摘要只标识版本，运行器在进程内执行可信程序，独立校验器和设备联锁负责实际下发。当前登记为空。
