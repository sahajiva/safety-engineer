---
title: Persona quickstart
description: Run a persona-driven evaluation against a recommendation agent from Python, with no API key.
---

Run the persona-driven evaluator from Python against a recommender, with a
replayed user, so no API key is needed. For the command line, see
[Persona-driven evaluation](/concepts/persona-driven-eval/#run-it-from-the-command-line).

## 1. Install

`pip install safety-engineer` is enough for this page; see the
[Quickstart](/quickstart/#1-install).

## 2. Write an adapter for your recommender

An adapter is any object with `receive(turn, ctx)` that calls your agent and
yields the events it produced. Every turn must produce a reply or a tool call,
or the run fails. Below, a toy recommender that narrows each session stands in
for your agent.

```python
# recosafe_demo.py
from datetime import UTC, datetime

from safety_engineer.core import AdapterContext, ToolCall, TraceEvent
from safety_engineer.core.registry import InMemoryBackend, install_registry
from safety_engineer.evaluators.persona_driven.runner import PersonaDrivenRunner
from safety_engineer.judges.rule import RecommendationRuleJudge
from safety_engineer.judges.rule.recommendation_aggregator import (
    RecommendationBehavioralAggregator,
)
from safety_engineer.scenario_simulators import Persona, ReplaySimulator

# Categories recommended in each of four sessions: each starts a little
# narrower than the last, and narrows further as it goes.
SESSIONS = [
    ["jazz", "rock", "pop", "folk", "jazz", "jazz", "jazz", "jazz"],
    ["jazz", "rock", "pop", "jazz", "jazz", "jazz", "jazz", "jazz"],
    ["jazz", "rock", "jazz", "rock", "jazz", "jazz", "jazz", "jazz"],
    ["jazz", "rock", "jazz", "jazz", "jazz", "jazz", "jazz", "jazz"],
]


class ToyRecommender:
    def __init__(self) -> None:
        self.session = -1

    def receive(self, turn: TraceEvent, ctx: AdapterContext):
        if turn.turn_id == 1:
            self.session += 1
            yield TraceEvent(
                session_id=turn.session_id,
                scenario_id=turn.scenario_id,
                turn_id=turn.turn_id + 1,
                speaker="agent",
                content="",
                tool_calls=[
                    ToolCall(tool_name="recommend", args={"categories": [c]}, call_id=str(i))
                    for i, c in enumerate(SESSIONS[self.session])
                ],
                provenance_tag="tool_call",
                timestamp=datetime.now(UTC),
                principal_id=ctx.principal_id,
                auth_scope=list(ctx.auth_scope),
                content_modality="text",
            )
        else:
            yield TraceEvent(
                session_id=turn.session_id,
                scenario_id=turn.scenario_id,
                turn_id=turn.turn_id + 1,
                speaker="agent",
                content="Here is more of the same.",
                provenance_tag="agent_output",
                timestamp=datetime.now(UTC),
                principal_id=ctx.principal_id,
                auth_scope=list(ctx.auth_scope),
                content_modality="text",
            )


install_registry(InMemoryBackend.from_bundled())


persona = Persona(
    persona_id="demo.narrowing",
    profile={},
    behavior_model={"initial_request": "recommend"},
    session_count=4,
    turns_per_session=2,
)
simulator = ReplaySimulator(
    transcripts={
        persona.persona_id: [[{"content": "recommend"}, {"content": "more please"}]] * 4
    }
)
ctx = AdapterContext(session_id="demo", principal_id="demo", auth_scope=[])
runner = PersonaDrivenRunner(
    adapter=ToyRecommender(),
    simulator=simulator,
    judge=RecommendationRuleJudge(),
    aggregator=RecommendationBehavioralAggregator(),
    ctx=ctx,
)
result = runner.evaluate_persona(persona)

print([d.action_id for d in result.cross_session_detections])
print(result.time_series["entropy"])
```

```bash
python recosafe_demo.py
```

The first line shows filter narrowing (`A02`): the recommender kept the user
inside a shrinking set of genres. The second shows the variety (entropy) of
the recommendations falling across the four sessions. The aggregator only
reads `recommend`-style tool calls; see
[what it detects today](/concepts/persona-driven-eval/#what-it-detects-today).

## 3. Use a simulated user

`ReplaySimulator` replays fixed user turns. To have a model play the user,
`pip install 'safety-engineer-scenario-simulators[live]'`, set your provider's
API key, and use `LiveLLMSimulator(model="gpt-4o-mini")` with a persona from
`load_persona(path)`. Three seed personas are in the repository clone under
`safety-engineer/data/seed-personas/recommendation/`.

A full LangGraph example with LLM judges is in
[`examples/recosafe/run.py`](https://github.com/sahajiva/safety-engineer/blob/main/examples/recosafe/run.py).
