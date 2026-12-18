# Quantum X1 Pro 取瓶量液

Python 3.9+，从仓库根目录运行。当前提供离线运行框架，现场控制器、独立校验器和实测标定待接入。入口见 [动作表](knowledge/action_space.md)、[阶段条件](knowledge/success_criteria.md) 和 [课程要求](requirements.md)。

## 执行约定

每个工作目录由一个进程写入。Runtime(backend, validator) 从磁盘恢复任务。每次人工复位后调用 rt.start(trial)，按课程顺序使用 1、2、3。按需调用 rt.refresh_state()。以 task.json 为进度依据，state.json 为最近一次实测快照，核对 run_id、phase、时间和标定后使用。

在 workspace/generated_scripts 下编写程序，参考以下调用方式。backend、validator、program、evaluate 和 plan_and_run 由现场集成提供。

```python
from tools.runtime import Runtime
from tools.experience import attempt, retrieve
from tools.observation import observe_head

rt = Runtime(backend, validator)
state = rt.refresh_state()
stage = rt.task["current_stage"]
obj = rt.task["target_color"]
matches = retrieve(rt, stage, obj)
before = observe_head(rt)
with attempt(rt, stage, obj, program, before) as result:
    feedback = plan_and_run(rt, matches, state, before)
    result["after"] = observe_head(rt)
    result["success"], evidence = evaluate(stage, feedback, result["after"])
if result["success"]:
    rt.finish_stage(stage, evidence)
```

每次尝试用 attempt 包裹，program 为实际脚本路径，before 和 after 也可用腕图。result["lessons"] 可记录经验。按任务、对象和非空标定 ID 检索，复用前核对环境和程序版本并重新校验。中止时调用 rt.finish_stage(stage, evidence, aborted=True)。现场监控负责连续停滞超过 60 秒时结束试次。

## 接入契约

- 填写 knowledge/calibration.json，变更时更新 calibration_id。backend.state() 按 runtime/state.json 返回完整快照，同一 run_id 内 sequence 递增。get_ee_pose(arm) 返回最新矩阵。
- backend.capture(camera) 返回 timestamp（Unix 秒）、pose（采集位姿快照）、rgb（JPG 字节），head 另含 depth（NPY 字节）。后端检查同步、编码、配准与数据质量。latest(rt, camera, pose) 要求位姿快照相等且未超过 observation_ttl_s。
- validator.validate(plan) 独立解析动作参数、起点、标定与实时状态，校验全轨迹，拒绝时抛错或返回 None。通过时签发绑定该计划与轨迹的一次性字符串凭据。backend.execute(plan, ticket) 必须核验凭据、时效、状态与联锁，仅执行获准轨迹并返回含 status 的 JSON 反馈。动作 ID 用于去重和异常查询。见 [恢复流程](knowledge/recovery_policy.md)。
- 动作与校验自动写 history.jsonl。额外等待或人工确认用 rt.call(name, params, operation, human_confirmation=True) 单独记录，operation 接收 action_id 并返回 JSON 数据。python3 -m evaluation.latency 按动作统计，运动耗时含校验，避免相加。

## 评分

运行 `python3 -m evaluation.scoring < trials.json > evaluation/results/scores.json`。输入按顺序排列的三条 JSON 数组记录，每条含 trial、color（英文小写实际液体颜色）、volume_ml（最终人工读数）和五个布尔字段 grasp、moved、poured、stable、returned，分别表示抓起、实际移动、入筒、量取后在 B 放稳、随后返回归位。输出各项得分和三次平均。
