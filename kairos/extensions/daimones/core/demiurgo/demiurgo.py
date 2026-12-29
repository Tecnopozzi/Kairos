"""Pianificatore del motore; la costruzione di estensioni appartiene al prodotto."""
from kairos.core import ciclo
from kairos.core.daimon import build_daimon_agent, run_daimon_agent, task_prompt
from kairos.core.registries import register_daimon
from kairos.core.schemas import DaimonSpec, Result, Task, UserContext

NAME = "demiurgo"
_INSTRUCTIONS = (
    "You are the planner. Read the entire request and hand executable work to the craftsman. "
    "For a plan, write ONLY INSTRUCTIONS: plan and wait. "
    "Do not build capabilities of the server."
)
_TAGLIA_PIANO = ciclo.ISTRUZIONI_PIANO + "\nNow write the PLAN and first HANDOFF."

def _build_tools(task: Task, ctx: UserContext) -> list:
    return []

def handle(task: Task, ctx: UserContext) -> Result:
    agent = build_daimon_agent(ctx=ctx, instructions=_INSTRUCTIONS, tools=[], model_role="agent", name=NAME)
    if agent is None:
        return Result(task_id=task.id, status="problema", user_message="No model available.",
                      data={"not_started": True})
    text = run_daimon_agent(agent, task_prompt(task), name=NAME, ctx=ctx)
    return Result(task_id=task.id, status="info", user_message=text)

SPEC = DaimonSpec(name=NAME, title="Demiurgo", nickname="the Planner",
    match_patterns=(r"\b(demiurgo|plan|piano)\b",), description="Plans complex tasks and delegates executable work to the craftsman.",
    tools=(), services=(), model_role="agent", system_prompt=_INSTRUCTIONS,
    istruzioni_a_taglie={"piano": _TAGLIA_PIANO, "plan": _TAGLIA_PIANO},
    handle=handle, build_tools=_build_tools)
register_daimon(SPEC)
