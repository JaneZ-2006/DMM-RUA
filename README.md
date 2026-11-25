# 移动双臂机器人：取瓶量液

使用**量子一号 Pro（Quantum X1 Pro）**自主完成：在 A 侧取瓶 → 底盘移动到 B 侧 → 向量筒倒入指定体积 → 确认量筒直立放稳 → 返回 A 侧并归还瓶子。量筒可以始终放在托盘中。

按以下顺序完成三次计分测试：

| 试次 | 瓶子颜色 | 目标体积 |
| --- | --- | --- |
| 1 | 蓝色 | 40 mL |
| 2 | 红色 | 30 mL |
| 3 | 绿色 | 20 mL |

局部操作策略计划采用 **WALL-OSS-1.0**。Agent 已可离线运行固定试次，按观测推进状态、选择技能并仲裁动作。当前演示使用脚本反馈，模型权重和真机 SDK 仍待联调。版本选型与整体架构见 [系统设计](docs/DESIGN.md)和[架构图](figures/design.svg)。

详细规则、评分标准与开发资料见 [requirements.md](requirements.md)。

## Agent 代码与离线运行

| 文件 | 职责与接入点 |
| --- | --- |
| [agent/runner.py](agent/runner.py) | 上层调度入口。`TrialRunner.run_sequence()` 负责三次试验的顺序和复位确认，`run_trial()` 负责单次任务。 |
| [agent/task.py](agent/task.py) | `TRIALS` 定义固定试次，`STAGE_PLAN` 列出每个阶段的动作来源和成功后的下一阶段。`TaskFSM.advance()` 接收完成证据，决定是否转移。 |
| [agent/skills.py](agent/skills.py) | wall-x 从 `WallXPolicy.predict()` 接入。导航、倒液和感知分别实现 `Navigation.step()`、`PouringController.step()` 和 `Perception.measure()`。`CompletionChecker.assess()` 根据观测和测量结果生成阶段证据。 |
| [agent/execution.py](agent/execution.py) | `ActionArbiter` 负责阶段间的控制权交接和动作审核。`QuantumSDKAdapter` 提供读取观测、发送动作和停止执行的接口。 |
| [agent/contracts.py](agent/contracts.py) | 定义试次、阶段、观测和测量值等共享类型。动作块 `ActionChunk` 与完成证据 `StageEvidence` 都携带试次、阶段和执行编号。 |

以瓶口对准（`ALIGN`）为例，按设计，调度器调用 `WallXPolicy.predict()` 生成动作块，经 `ActionArbiter.submit()` 审核后交给 `QuantumSDKAdapter.send()` 输出。随后读取新观测并检查对准证据。证据满足条件后，状态机进入 `POUR`，仲裁器将机械臂控制权交给倒液控制器。各阶段的执行方和转移条件见[单次任务状态表](docs/DESIGN.md#单次任务状态表)。

在仓库根目录使用 Python 3.10 或更高版本运行三次离线演示。演示仅依赖标准库，脚本按试次模拟复位、模型输出和机器人反馈。每行 JSON 记录试次、阶段、执行编号、耗时和事件，阶段完成时含模拟体积读数。

```bash
python3 -B -m agent
```

接入实际模块时，用各模块实例装配 `TrialRunner`，调用 `run_sequence()`。默认逐次提示组员确认复位，离线装配示例见 [agent/demo.py](agent/demo.py)。

- **模型**接入已加载适配器的 `predict_batch`，并提供与检查点匹配的观测编码函数。每轮提交预测轨迹的首步，再读取新观测。当前签名对应本地 wall-x 的批推理接口，1.0 权重和动作映射仍需验证。
- **感知、导航与倒液**按当前阶段提供观测和动作。完成判据字段见 [agent/skills.py](agent/skills.py) 的 `REQUIRED`。布尔假表示尚未达成，缺失表示未知；`volume_ml` 表示量筒实测体积。SDK 反馈可用单调递增的 `progress_count` 报告阶段内的实际进展，连续停滞超过 60 秒结束本次试验。
- **SDK**绑定观测读取、动作检查、动作下发和停止四个回调。动作检查覆盖整个动作块的维度、单位和限幅，停止回调需在清空队列并确认停止后返回。回调和模型调用应有通信超时，观测时间戳使用本机单调时钟。离线默认观测有效期为 1 秒、轮询间隔为 0.05 秒（演示为 0）、可恢复抓取失败最多重试一次，可在装配时调整。

### 底盘导航接入

量子一号 Pro 进入 SDK 模式并启动已有地图的定位后，调用 `attach_quantum_navigation(runner, robot, {"A": pose_a, "B": pose_b})` 装配导航。两个停车位都用该地图下的 `(x, y, yaw)` 表示，单位为米和弧度。该函数切换内置导航和 `GLOBAL` 控制模式，保留既有的机械臂回调，并返回 `BaseNavigation` 实例供现场标定。[导航代码](agent/navigation.py)

`GO_B` 和 `GO_A` 各下发一次当前阶段的地图目标。地图定位用于判断位置和朝向，里程计用于确认实际位移和持续停稳。默认到位容差为 5 cm、0.10 rad，停稳窗口为 0.25 秒。交接时取消底盘目标并确认停稳。`python3 -B -m agent` 使用模拟底盘反馈走同一套判定逻辑。[底盘控制文档](https://x2robot.com/en/docs/quantax1pro/v1/sdk/api-overview/control-module) · [导航管理文档](https://x2robot.com/en/docs/quantax1pro/v1/sdk/api-overview/navigation-module)

### 定量倒液接入

`QuantitativePouringController` 根据带时间戳的量筒体积估计流量，接近目标时降低倾角，并用 `当前体积 + 流量 × 有效延迟 + 残滴量` 判断回正时机。收到回正和停流反馈后，欠量超过默认的 0.5 mL 时以小倾角补倒一次，最终记录稳定读数。[倒液控制器](agent/pouring.py) · [倒液设计](docs/DESIGN.md#5-定量倒液闭环)

真机感知提供 `Measurements.volume_ml`、`bottle_upright` 和 `volume_stable`，由控制器决定何时给出 `pour_finished`。SDK 将 `PourTilt.angle_rad` 映射为相对于瓶身直立姿态的倾角，0 表示回正，并在运动中保持瓶口对准量筒。有效延迟、残滴量和倾角参数需要实测标定。离线演示使用模拟倾倒和残滴反馈。

## 作业要求

- **自主执行，底盘必须实际移动**；遥操作仅用于数据采集与调试。技术路线开放，课程建议采用智能体方案。
- **中期报告不超过 4 页**：说明任务目标、相关工作、初步方案与结果、后续计划和分工。
- **最终 Mini paper 至少 4 页**：说明方法、实验结果、逐次自评分和失败分析；同时提交代码与运行说明、配置及模型权重（如有）、实验记录和完整采集数据（如有）。
- **真机实验提前预约**：地点为学生中心 D313；前 3 次须由费文博或唐扬陪同，之后联系金恒柘预约。

### 自主测试与 Demo

提交一个包含三次连续计分测试及试次间复位的 Demo，至少一次完整测试以 1× 原速展示，标明试次、实际运行时间和播放倍率；保留失败与人工干预记录，视频与论文结果一一对应。详见 [测试与视频要求](requirements.md#5-自主测试与计分mini-paper-中的测试部分80-分)。

课程总评：中期报告 30%、Mini paper 30%、答辩展示 30%（Demo 20%、presentation 10%）、出勤 10%。Mini paper 按论文内容 20 分、三次测试平均分 80 分计。

### 分工

TBD

## DDL

| 时间 | 要完成的事项 |
| --- | --- |
| **W10 周四 23:59:59 前** | 提交中期报告 |
| **W16 周二 23:59:59 前** | 完成自主测试和 Demo 拍摄，在 Canvas 提交全部最终材料 |
| **W16** | 答辩展示 |
