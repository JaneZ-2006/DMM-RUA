# DMM-RUA · Quantum X1 Pro 取瓶量液

Codex 为每个阶段编写 run(ctx)，常驻 Python 会话根据传感反馈执行、归档和交接。已有程序可一路运行到放瓶，遇到 REPLAN_REQUIRED 时才需要修订策略。采用 Linux、Python 3.9+ 标准库。

[阶段契约](knowledge/stage_contracts.md) · [六个参考程序](programs/generated/) · [动作表](knowledge/action_space.md) · [完成判据](knowledge/success_criteria.md) · [课程要求](requirements.md)

## 离线运行

从仓库根目录执行。第一条命令在临时目录模拟同一试次两遍，输出首次运行和复用统计。第二条保存两次记录到新目录，第三条使用输出中的一个 run_id 回放。

```sh
python3 -m evaluation.replay_evaluation --trial 1
python3 -m evaluation.replay_evaluation --trial 2 --record /tmp/dmm-example
python3 -m evaluation.replay_evaluation --replay /tmp/dmm-example --run-id RUN_ID
python3 -m unittest discover -s tests -v
```

Simulation 使用合成定位、反馈和增量，测试阶段逻辑。Replay 读取同一标定的完整阶段日志，核对请求顺序与参数，分歧即停。回放覆盖结构化状态和动作，无法推断新动作的物理后果。python3 -m evaluation.program_reuse 统计当前 history.jsonl 的归档程序命中、阶段状态与耗时。复用率表示命中相同版本的归档副本。模型推理速度和真实任务成绩须另行测量。

## 现场集成

连接实验室 Wi-Fi `apexlab` 后，按[局域网与 SSH 登录说明](requirements.md#35-局域网与-ssh-登录)访问量子一号 Pro。网页控制台和 Portainer 入口见同页第 3.6 节。SDK 服务地址与端口需从现场控制器配置确认。

当前缺少现场 SDK 控制器、独立运动校验器、标定与经真机验证的程序。集成代码持有一个 session，现场 controller 和 validator 由设备侧提供。

```python
from backends.real import RealBackend
from runtime.session import session
from runtime.stage_executor import run_task
from tools.runtime import ROOT

backend = RealBackend(controller, heartbeat_s)
with session(ROOT, backend, validator, trial=1) as rt:
    result = run_task(rt)
    handle_result_in_session(rt, result)
```

传 trial 开新试次，省略时恢复同一模式和标定的活动任务。单个工作目录使用排他锁。handle_result_in_session 由现场宿主提供，负责在保持监护时处理重规划或阻塞，退出会话前落实持物处置。旧七检查点任务继续使用 tools.runtime.Runtime 的 start、refresh_state、finish_stage 和 tools.experience.attempt 接口。

controller 是上下文管理器，进入时获取设备会话，退出时落实停止、持物交接和释放。提供 bind(run_id, trial, calibration)、heartbeat()、stop()、state(phase)、execute(plan, ticket) 和下列观测方法。心跳周期采用现场实测配置。设备侧独立监督断联、故障、持物和超过 60 秒的连续停滞，执行期间负责实时反馈与保护。state 返回与当前阶段匹配的有效快照，包含 feedback_valid、next_allowed_actions、evidence 和阶段字段。execute 返回 action_id 与 status，后续反馈带同一 action_id。字段示例见 [模拟后端](backends/simulation.py)。

## 接入契约

- 填写 knowledge/calibration.json，变更时更新 calibration_id。backend.state() 按 runtime/state.json 返回完整快照，同一 run_id 内 sequence 递增。get_ee_pose(arm) 返回最新矩阵。
- backend.capture(camera) 返回 timestamp（Unix 秒）、pose（采集位姿快照）、rgb（JPG 字节），head 另含 depth（NPY 字节）。后端检查同步、编码、配准与数据质量。latest(rt, camera, pose) 要求位姿快照相等且未超过 observation_ttl_s。
- validator.validate(plan) 独立解析动作参数、起点、标定与实时状态，校验全轨迹，拒绝时抛错或返回 None。通过时签发绑定该计划与轨迹的一次性字符串凭据。backend.execute(plan, ticket) 必须核验凭据、时效、状态与联锁，仅执行获准轨迹并返回含 status 的 JSON 反馈。动作 ID 用于去重和异常查询。见 [恢复流程](knowledge/recovery_policy.md)。
- 动作与校验自动写 history.jsonl。额外等待或人工确认用 rt.call(name, params, operation, human_confirmation=True) 单独记录，operation 接收 action_id 并返回 JSON 数据。python3 -m evaluation.latency 按动作统计，运动耗时含校验，避免相加。

## iPhone 外部相机

开启 OctoStream 推流。在装有 OpenCV 和 FFmpeg 视频后端的 Python 环境中，从项目根目录采集一帧。本机可使用 `conda activate pcagent`。

```sh
python -m tools.observation
python -m tools.observation --network lan
```

默认走 Tailscale（`rtsp://100.104.31.114:554/stream`）。第二条命令通过局域网（`rtsp://10.180.240.61:554/stream`）采集。地址变更时更新 tools/observation.py 的 PHONE_STREAMS。

阶段程序调用 `observe_phone(ctx.runtime)`。返回的 `rgb` 指向独立 JPG，最新一帧索引在 `runtime/observations/phone/metadata.json`，调用摘要写入 history.jsonl。手机可辅助查看场景与量筒刻度。received_at 是本机收帧时间，手机画面缺少同步机器人位姿与深度。定量读数需单独标定视角与误差。

## 评分

运行 `python3 -m evaluation.scoring < trials.json > evaluation/results/scores.json`。输入按顺序排列的三条 JSON 数组记录，每条含 trial、color（英文小写实际液体颜色）、volume_ml（最终人工读数）和五个布尔字段 grasp、moved、poured、stable、returned，分别表示抓起、实际移动、入筒、量取后在 B 放稳、随后返回归位。输出各项得分和三次平均。
