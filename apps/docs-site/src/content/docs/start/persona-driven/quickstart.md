---
title: Persona-driven quickstart
description: Run a persona-driven evaluation against a recommendation agent from Python, with no API key.
sidebar:
  label: Quickstart
  order: 2
---

You will run the persona-driven evaluator from Python against a recommender.
A [simulator](/reference/glossary/#simulator) replays fixed user turns, so no
API key is needed. Four sessions are judged one by one, and then compared. For
the command line, see
[Persona-driven](/start/persona-driven/#run-it-from-the-command-line).

## 1. Install

```bash
pip install sahajiva-safety-toolkit
```

That is enough for this page.

## 2. Write an adapter for your recommender

An [adapter](/reference/glossary/#adapter) is any object with
`receive(turn, ctx)` that calls your agent and yields the events it produced.
Every turn must produce a reply or a tool call, or the run fails. Below, a toy
recommender stands in for your agent. It narrows its picks a little more in
each session.

```python
# persona_demo.py
from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import AdapterContext, ToolCall, TraceEvent
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.evaluators.persona_driven.runner import PersonaDrivenRunner
from sahajiva.safety_toolkit.judges.rule import RecommendationRuleJudge
from sahajiva.safety_toolkit.judges.rule.recommendation_aggregator import (
    RecommendationBehavioralAggregator,
)
from sahajiva.safety_toolkit.scenario_simulators import Persona, ReplaySimulator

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
python persona_demo.py
```

The first line prints `['Rec02']`. `Rec02` is filter narrowing: the recommender
kept the user inside a shrinking set of genres. It was found across sessions,
which one session alone would not show. The second line is the variety of the
recommendations (their entropy) in each session. It falls from the first
session to the last. The aggregator reads only `recommend`-style tool calls.
See [what it detects today](/start/persona-driven/#what-it-detects-today).

## 3. Use a simulated user

`ReplaySimulator` replays fixed user turns. To have a model play the user,
install `'sahajiva-safety-toolkit-scenario-simulators[live]'` and set your provider's
API key. Then use `LiveLLMSimulator(model="gpt-4o-mini")` with a persona from
`load_persona(path)`. Three seed personas are in the repository clone under
`safety-toolkit/data/seed-personas/recommendation/`.

A full LangGraph example with LLM judges is in
[`examples/recommendation/run.py`](https://github.com/sahajiva/safety-toolkit/blob/main/examples/recommendation/run.py).
