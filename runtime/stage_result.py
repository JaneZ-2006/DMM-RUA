from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    SUCCESS = "SUCCESS"
    REPLAN_REQUIRED = "REPLAN_REQUIRED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class StageResult:
    status: Status
    reason: str = ""
    artifacts: dict = field(default_factory=dict)


class Halt(Exception):
    def __init__(self, reason, status=Status.BLOCKED):
        super().__init__(reason)
        self.result = StageResult(status, reason)
