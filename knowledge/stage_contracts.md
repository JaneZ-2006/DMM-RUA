# 阶段程序接口

Codex 在 programs/generated/ 生成或修订普通 Python 模块。每个模块导出 run(ctx)，返回 StageResult。当前六个模块是可离线运行的参考实现。定位结果由后端随反馈提供，单位与变换见 coordinate_system.md。现场运动的实现边界见 action_space.md。

| 阶段 | 模块 | 本轮定位、决策和交接 |
|---|---|---|
| A_PICK | grasp | grasp_candidates 中按颜色和可行性取首个候选。候选提供 id、color、feasible、arm、origin。origin_verified 后抓取，记录托盘局部原位和持瓶臂 |
| TO_B | transport | 运输姿态下导航到 B。复核实际位移、到位误差、停稳、定位和持瓶 |
| ALIGN | align | 停稳后读取 rim，检查空筒基线，结合 A_PICK 的 arm 对准，核实回正通道和视野 |
| POUR | pour | 根据 volume_mL、volume_error_mL、applicable_profiles 逐轮选择增量。将 VERIFY_B、停止原因和体积区间交给返回阶段 |
| RETURN_A | return_to_source | 核实 VERIFY_B 及当前停流、直立、放稳，复用 tools.transport 返回 A |
| PLACE | place | 结合新 tray_A 与 A_PICK 的 origin，在原位空闲时请求放置，验证释放和稳定 |

## 本地决策

- ctx.task、ctx.state、ctx.calibration、ctx.previous 和 ctx.experience 提供任务、最新实测、标定、已完成阶段证据及匹配目录。前序产物用 ctx.previous[阶段名]["artifacts"] 读取。
- ctx.locate(key) 缺失时允许一次补采。ctx.require 要求指定标志明确为真。ctx.act 经 motion_validator 校验，每次完成后刷新状态并核对动作 ID。默认每阶段最多 12 次动作，可用 run_task(rt, budget=...) 调整。该值为程序预算，现场限制由控制器独立管理。
- ctx.complete 返回 SUCCESS 和产物。执行器复核反馈后保存证据并推进。REPLAN_REQUIRED 结束本轮，Codex 可读取 failed 目录中的 feedback、程序与状态来修改该阶段。BLOCKED 或中断时保留 pending，先查询原动作及现场状态。已确认中止时调用 rt.finish_stage(stage, evidence, aborted=True) 归档。禁止清掉 pending 后盲目重放。
- 成功表示阶段终止条件成立。量取超差仍须记录。倒液按误差区间最差分档选择增量，低于得分区间时允许上界不超过目标的粗加液。进入得分区间后仅接受可改善分档的增量。标定 pour_profiles 每项含唯一 id 与包含余流的 range_mL 上下界，设备提供本帧适用 ID。控制器负责校验具体轨迹和余量。
- 每个动作只执行一次，结果未知时终止推进。按 recovery_policy.md 处理设备异常。完成六阶段后 current_stage 为空，最终人工读数和视频另行归档。

## 程序复用

经验按执行模式、标定 ID、阶段和对象筛选。运输、对准、返回可跨颜色检索，其他阶段按颜色区分。只有程序内容与当前版本 SHA-256 一致才加载归档副本。归档仅复制阶段脚本，依赖代码由设备标定中的 code_revision 标识，部署变更须同步更新标定 ID。

现场程序从 programs/validated/ 加载，同名模块需在 index.json 中按阶段登记 sha256 和 calibrations（适用标定 ID 数组）。仅在 validated_motions.md 有对应真机依据后登记。摘要只标识版本，运行器在进程内执行可信程序，独立校验器和设备联锁负责实际下发。当前登记为空。
