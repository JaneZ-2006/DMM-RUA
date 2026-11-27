"""取瓶量液的同步控制循环。所有时钟使用 monotonic 秒。"""

import logging
from dataclasses import dataclass, field, replace
from time import monotonic, sleep
from typing import Callable

from .contracts import ActionChunk, Measurements, Observation, Stage, StageContext, StageEvidence, Trial
from .execution import ActionArbiter
from .skills import CompletionChecker, Navigation, Perception, PouringController, VLAPolicy
from .task import STAGE_PLAN, TRIALS, TaskFSM


INSTRUCTIONS = {
    Stage.PICK: "抓起{color}色瓶，保持直立并收至运输姿态。",
    Stage.ALIGN: "将{color}色瓶的瓶口对准量筒口。",
    Stage.VERIFY_B: "将回正的{color}色瓶移离量筒并收至运输姿态。",
    Stage.PLACE: "将{color}色瓶放回原位，松开夹爪并退开。",
}


def confirm_reset(trial: Trial) -> bool:
    return input(f"试次 {trial.number}，瓶、空量筒与机器人已复位？输入 y 确认：").strip() == "y"


@dataclass
class TrialRunner:
    fsm: TaskFSM
    policy: VLAPolicy
    navigation: Navigation | None
    pouring: PouringController | None
    perception: Perception
    checker: CompletionChecker
    arbiter: ActionArbiter
    reset_ready: Callable[[Trial], bool] = confirm_reset
    max_age_s: float = 1.0
    poll_s: float = 0.05
    max_retries: int = 1
    events: list[dict] = field(default_factory=list, init=False)

    def _action(
        self, ctx: StageContext, obs: Observation
    ) -> ActionChunk | None:
        source = STAGE_PLAN[ctx.stage][0]
        if source == "navigation":
            if self.navigation is None:
                raise RuntimeError("未装配底盘导航")
            destination = "B" if ctx.stage == Stage.GO_B else "A"
            return self.navigation.step(ctx, destination, obs)
        instruction = INSTRUCTIONS[ctx.stage].format(color=ctx.trial.color)
        return self.policy.predict(ctx, instruction, obs)

    def _record(self, ctx: StageContext, start: float, event: str, **data) -> None:
        entry = dict(trial=ctx.trial.number, stage=ctx.stage.value, execution=ctx.execution_id,
                     elapsed_s=round(monotonic() - start, 4), event=event, **data)
        self.events.append(entry)
        logging.getLogger(__name__).info("%s", entry)

    def run_trial(self, trial: Trial, *, pick_only: bool = False) -> StageContext:
        ctx = self.fsm.start(trial)
        start = last_progress = monotonic()
        progress_count = 0
        retries = 0
        try:
            while ctx.stage in STAGE_PLAN:
                self.arbiter.handover(ctx)
                entered = monotonic()
                paused = False
                last_action_at = float("-inf")
                self._record(ctx, start, "enter")
                while True:
                    obs = self.arbiter.adapter.observe()
                    if obs.robot_state.get("emergency_stop"):
                        raise RuntimeError("急停触发")
                    measures = self.perception.measure(ctx, obs)
                    now = monotonic()
                    stamps = (obs.captured_at, measures.captured_at)
                    fresh = all(entered <= t <= now and now - t <= self.max_age_s for t in stamps)
                    if now - last_progress > 60:
                        raise RuntimeError("连续停滞超过 60 秒")
                    if fresh:
                        evidence = self.checker.assess(ctx, obs, measures)
                        if (evidence.context != ctx or not entered <= evidence.observed_at <= now
                                or now - evidence.observed_at > self.max_age_s):
                            fresh = False
                    if not fresh:
                        evidence = StageEvidence(ctx, now, "unknown", "观测过期或阶段不匹配")
                    if evidence.status == "unknown":
                        if ctx.stage == Stage.POUR:
                            raise RuntimeError(evidence.reason)
                        if not paused:
                            self.arbiter.stop(evidence.reason)
                            self._record(ctx, start, "wait", reason=evidence.reason)
                            ctx = self.fsm.enter(trial, ctx.stage)
                            entered = monotonic()
                            paused = True
                        sleep(self.poll_s)
                        continue
                    count = obs.robot_state.get("progress_count", 0)
                    if count > progress_count or measures.features.get("base_progress") is True:
                        progress_count = max(progress_count, count)
                        last_progress = now
                    if evidence.status != "failed" and min(stamps) <= last_action_at:
                        sleep(self.poll_s)
                        continue
                    action = None
                    if ctx.stage == Stage.POUR and evidence.status == "in_progress":
                        if self.pouring is None:
                            raise RuntimeError("未装配倒液控制器")
                        decision = self.pouring.step(ctx, obs, measures)
                        if decision == "complete":
                            finished = replace(measures, features={**measures.features, "pour_finished": True})
                            evidence = self.checker.assess(ctx, obs, finished)
                        else:
                            action = decision
                    if evidence.status != "in_progress":
                        self._record(ctx, start, evidence.status, reason=evidence.reason,
                                     volume_ml=measures.volume_ml)
                        if evidence.status == "failed" and evidence.retryable and retries < self.max_retries:
                            retries += 1
                            ctx = self.fsm.enter(trial, ctx.stage)
                        elif pick_only and ctx.stage == Stage.PICK and evidence.status == "complete":
                            ctx = self.fsm.enter(trial, Stage.DONE)
                        else:
                            ctx = self.fsm.advance(ctx, evidence)
                            retries = 0
                            last_progress = now
                        break
                    if paused:
                        self.arbiter.handover(ctx)
                        paused = False
                    if ctx.stage != Stage.POUR:
                        action = self._action(ctx, obs)
                    if action is not None:
                        if monotonic() - min(stamps) > self.max_age_s:
                            raise TimeoutError("动作生成时观测已过期")
                        self.arbiter.submit(action)
                        last_action_at = monotonic()
                        self._record(ctx, start, "action", source=action.source, actuator=action.actuator)
                    sleep(self.poll_s)
        except Exception as exc:
            self._record(ctx, start, "failed", reason=f"{type(exc).__name__}: {exc}")
            ctx = self.fsm.enter(trial, Stage.ABORTED)
        finally:
            self.arbiter.stop("试次结束")
        self._record(ctx, start, "end")
        return ctx

    def run_sequence(self) -> list[StageContext]:
        results = []
        for trial in TRIALS:
            if not self.reset_ready(trial):
                break
            results.append(self.run_trial(trial))
        return results
