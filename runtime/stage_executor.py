from dataclasses import asdict
from time import monotonic

from runtime.program_registry import load, resolve
from runtime.stage_context import StageContext
from runtime.stage_result import Halt, StageResult, Status
from tools.experience import attempt, retrieve
from tools.runtime import read, save


def run_stage(rt, budget=None):
    if budget is None:
        budget = rt.calibration.get("incremental", {}).get("stage_budget") or 12
    stage = rt.task["current_stage"]
    task_path = rt.directory / "task.json"
    if not stage or read(task_path) != rt.task:
        raise ValueError("no current stage or stale session")
    if rt.task.get("pending"):
        return StageResult(Status.BLOCKED, "unresolved prior attempt")
    color = rt.task["target_color"]
    matches = retrieve(rt, stage, color, mode=rt.backend.mode)
    try:
        program, digest, reused = resolve(rt, stage, matches)
        state = rt.refresh_state()
    except Halt as exc:
        return exc.result
    except Exception as exc:
        return StageResult(Status.BLOCKED, repr(exc))
    rt.task["pending"] = dict(stage=stage, source=digest, sequence=state["sequence"])
    save(task_path, rt.task)
    start = monotonic()
    with attempt(rt, stage, color, program) as record:
        context = None
        try:
            context = StageContext(rt, state, matches, budget)
            run = load(program, digest, source=record["source"])
            result = run(context)
            rt.supervisor.check()
            if not isinstance(result, StageResult) or not isinstance(result.status, Status):
                raise Halt("invalid stage result")
            if result.status == Status.SUCCESS:
                context.verify(result)
        except Halt as exc:
            result = exc.result
        except Exception as exc:
            result = StageResult(Status.BLOCKED, repr(exc))
        final = context.state if context else state
        feedback = dict(**asdict(result), state=final, elapsed_s=monotonic() - start,
                        source=digest, reused=reused, mode=rt.backend.mode)
        record.update(success=result.status == Status.SUCCESS, feedback=feedback)
        rt.call("stage_result", {"stage": stage}, lambda _: feedback)
    if result.status == Status.SUCCESS:
        rt.finish_stage(stage, feedback)
    elif result.status == Status.REPLAN_REQUIRED:
        del rt.task["pending"]
        save(task_path, rt.task)
    return result


def run_task(rt, budget=None):
    while rt.task["current_stage"]:
        result = run_stage(rt, budget)
        if result.status != Status.SUCCESS:
            return result
    return StageResult(Status.SUCCESS, artifacts=rt.task["evidence"])
