# 移动双臂机器人：取瓶量液

使用**量子一号 Pro（Quantum X1 Pro）**自主完成：在 A 侧取瓶 → 底盘移动到 B 侧 → 向量筒倒入指定体积 → 确认量筒直立放稳 → 返回 A 侧并归还瓶子。量筒可以始终放在托盘中。

按以下顺序完成三次计分测试：

| 试次 | 瓶子颜色 | 目标体积 |
| --- | --- | --- |
| 1 | 蓝色 | 40 mL |
| 2 | 红色 | 30 mL |
| 3 | 绿色 | 20 mL |

局部操作策略支持选择 **Wall-X** 或 **OpenPI EX001（π0.5）** 推理服务。Agent 已可离线运行固定试次，按观测推进状态、选择技能并仲裁动作。默认演示使用脚本反馈。版本选型与整体架构见 [系统设计](docs/DESIGN.md)和[架构图](figures/design.svg)。

详细规则、评分标准与开发资料见 [requirements.md](requirements.md)。

## Agent 代码与离线运行

| 文件 | 职责与接入点 |
| --- | --- |
| [agent/runner.py](agent/runner.py) | 上层调度入口。`TrialRunner.run_sequence()` 负责三次试验的顺序和复位确认，`run_trial()` 负责单次任务。 |
| [agent/task.py](agent/task.py) | `TRIALS` 定义固定试次，`STAGE_PLAN` 列出每个阶段的动作来源和成功后的下一阶段。`TaskFSM.advance()` 接收完成证据，决定是否转移。 |
| [agent/skills.py](agent/skills.py) | `VLAPolicy.predict()` 是局部操作策略入口。`Navigation.step()`、`PouringController.step()` 和 `Perception.measure()` 分别负责导航、倒液和感知。`CompletionChecker.assess()` 根据观测和测量结果生成阶段证据。 |
| [agent/vla.py](agent/vla.py) | 选择 Wall-X 或 OpenPI EX001 服务，将两种服务的动作序列转为统一的双臂目标。 |
| [agent/execution.py](agent/execution.py) | `ActionArbiter` 负责阶段间的控制权交接和动作审核。`QuantumSDKAdapter` 提供读取观测、发送动作和停止执行的接口。 |
| [agent/contracts.py](agent/contracts.py) | 定义试次、阶段、观测和测量值等共享类型。动作块 `ActionChunk` 与完成证据 `StageEvidence` 都携带试次、阶段和执行编号。 |

以瓶口对准（`ALIGN`）为例，按设计，调度器调用 `VLAPolicy.predict()` 生成动作块，经 `ActionArbiter.submit()` 审核后交给 `QuantumSDKAdapter.send()` 输出。随后读取新观测并检查对准证据。证据满足条件后，状态机进入 `POUR`，仲裁器将机械臂控制权交给倒液控制器。各阶段的执行方和转移条件见[单次任务状态表](docs/DESIGN.md#单次任务状态表)。

在仓库根目录使用 Python 3.10 或更高版本运行三次离线演示。演示仅依赖标准库，脚本按试次模拟复位、模型输出和机器人反馈。每行 JSON 记录试次、阶段、执行编号、耗时和事件，阶段完成时含模拟体积读数。

```bash
python3 -B -m agent
```

接入实际模块时，用各模块实例装配 `TrialRunner`，调用 `run_sequence()`。默认逐次提示组员确认复位，离线装配示例见 [agent/demo.py](agent/demo.py)。

- **模型**可以通过 `connect_vla()` 接入远端服务，或继续通过 `WallXPolicy` 接入本地 `predict_batch`。每轮提交预测轨迹的首步，再读取新观测。
- **感知、导航与倒液**按当前阶段提供观测和动作。完成判据字段见 [agent/skills.py](agent/skills.py) 的 `REQUIRED`。布尔假表示尚未达成，缺失表示未知；`volume_ml` 表示量筒实测体积。SDK 反馈可用单调递增的 `progress_count` 报告阶段内的实际进展，连续停滞超过 60 秒结束本次试验。
- **SDK**绑定观测读取、动作检查、动作下发和停止四个回调。动作检查覆盖整个动作块的维度、单位和限幅，停止回调需在清空队列并确认停止后返回。回调和模型调用应有通信超时，观测时间戳使用本机单调时钟。离线默认观测有效期为 1 秒、轮询间隔为 0.05 秒（演示为 0）、可恢复抓取失败最多重试一次，可在装配时调整。

### 选择 VLA 后端

客户端依赖可用 `python3 -m pip install 'websockets>=15' msgpack msgpack-numpy numpy scipy` 安装。用同一份保存的观测和同一句指令，分别获取两种服务的动作序列。Wall-X 从环境变量 `WALLX_API_KEY` 取密钥。

```bash
python3 -m agent.vla --backend wallx --observation capture.json --instruction '抓起蓝色瓶子'
python3 -m agent.vla --backend openpi-ex001 --endpoint ws://localhost:44604 \
  --observation capture.json --instruction '抓起蓝色瓶子'
```

`capture.json` 的 `cameras` 字段包含 `front`、`left_wrist`、`right_wrist` 三个 JPEG 文件路径，路径相对于该 JSON 所在目录。`robot_state` 包含左右两臂的 `left_ee`、`right_ee`，每项提供 `frame_id`、`position`（米）、`orientation_xyzw`（四元数）和 `gripper_rad`（弧度）。EX001 权重还需要以下采样字段。字段与模型的训练输入对应。

| 字段 | 数值个数 |
| --- | ---: |
| `follow1_joints_cur`、`follow2_joints_cur` | 每侧 7 |
| `velocity_decomposed_odom` | 3 |
| `lift`、`odom_yaw_angle` | 各 1 |
| `head_pos`、`odom_pos_relative` | 各 2 |

装配 Agent 时，在 `with connect_vla("openpi-ex001", endpoint) as policy:` 内设置 `runner.policy = policy` 并运行试次。`policy.infer()` 可用于预览整条双臂轨迹。`openpi-ex001` 对应厂商的 `serve_ex001.py`，服务返回的底盘、头部和升降数据由此客户端忽略。[EX001 服务与权重说明](https://x2robot.com/en/docs/quantax1pro/v1/model-inference-examples/trash-picking-openpi)

厂商公开权重面向捡垃圾，服务默认使用固定指令。抓瓶对比需要能接收任务指令、并匹配量子一号 Pro 观测与动作空间的权重。现有两种服务使用正面加双腕的三路布局。两侧固定相机可以随采集数据单独保存，作为模型输入时需匹配所选检查点的相机布局与训练配置。[OpenPI 远程推理](https://github.com/Physical-Intelligence/openpi/blob/main/docs/remote_inference.md) · [量子一号 Pro π0.5 适配](https://x2robot.com/en/docs/quantax1pro/v1/model-development/third-party-model-adaptation-and-deployment/pi0-5-adaptation-and-deployment)

### Codex 单步操控实验

从仓库根目录运行下面的命令，采集一次正面、双腕、可选的 iPhone 侧视以及机械臂状态。Python 环境需安装量子一号 Pro SDK，读取 RTSP 还需 OpenCV。每次用新的目录保存观测。

```bash
python3 -m agent.codex_robot observe /tmp/quanta-observation \
  --side-video rtsp://100.104.31.114:554/stream
```

Codex 读完 `capture.json` 和对应图像后，写一个单动作 JSON 文件。以下是三种格式，各自单独保存。关节编号从 1 开始，末端增量使用该臂的 `*_arm_neutral` 坐标系。夹爪位置使用绝对开度。

```json
{"type": "joint", "side": "right", "joint": 6, "delta_rad": -0.05}
```

```json
{"type": "pose", "side": "right", "delta_xyz_m": [0, 0, 0.01], "delta_rpy_rad": [0, 0, 0]}
```

```json
{"type": "gripper", "side": "right", "position_rad": 0.2}
```

现场按课程要求安排专人负责急停。执行命令通过 `8088` 控制台接管、下发单步并返回 SDK 实测反馈。根据反馈和下一次观测决定后续动作。

```bash
python3 -m agent.codex_robot step /tmp/quanta-action.json
```

默认连接上次的真机地址。地址变化时，把 `--sdk IP:50051 --console http://IP:8088` 放在子命令之前。首轮实验的每步上限为单关节 5°，或末端平移 2 cm 和转动 5°。末端控制若再次报告缺少右臂关节状态，错误会直接返回。

### 底盘导航接入

在装有量子一号 Pro Python SDK 的工作机上，用控制台把底盘依次停到 A 和 B。确认地图定位正常、底盘停稳和车头朝向后，在终端按回车采点。脚本通过 SDK 读取地图位姿，每采一点便更新 [点位文件](docs/quanta-waypoints.json)。

```bash
python3 -m agent.record_waypoints --server 192.168.31.124:50051 --map test
```

只补采 B 时加 `--point B`。使用其他地图时，通过 `--map` 填写当前地图名并用 `--output` 指定对应的点位文件。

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
