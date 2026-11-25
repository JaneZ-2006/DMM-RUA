"""固定试次和单次任务的确定性状态表。完成条件见 docs/DESIGN.md 第 3 节。"""

from itertools import count

from .contracts import Source, Stage, StageContext, StageEvidence, Trial


TRIALS = (Trial(1, "蓝", 40), Trial(2, "红", 30), Trial(3, "绿", 20))

# 当前阶段 -> (动作来源, 完成后的阶段)。DONE 和 ABORTED 均为终态。
STAGE_PLAN: dict[Stage, tuple[Source, Stage]] = {
    Stage.PICK: ("vla", Stage.GO_B),
    Stage.GO_B: ("navigation", Stage.ALIGN),
    Stage.ALIGN: ("vla", Stage.POUR),
    Stage.POUR: ("pouring", Stage.VERIFY_B),
    Stage.VERIFY_B: ("vla", Stage.GO_A),
    Stage.GO_A: ("navigation", Stage.PLACE),
    Stage.PLACE: ("vla", Stage.DONE),
}


class TaskFSM:
    def __init__(self) -> None:
        self._ids = count(1)

    def enter(self, trial: Trial, stage: Stage) -> StageContext:
        return StageContext(trial, stage, next(self._ids))

    def start(self, trial: Trial) -> StageContext:
        return self.enter(trial, Stage.PICK)

    def advance(self, current: StageContext, evidence: StageEvidence) -> StageContext:
        if current.stage not in STAGE_PLAN or evidence.context != current:
            return current
        if evidence.status == "failed":
            return self.enter(current.trial, Stage.ABORTED)
        if evidence.status == "complete":
            return self.enter(current.trial, STAGE_PLAN[current.stage][1])
        return current
