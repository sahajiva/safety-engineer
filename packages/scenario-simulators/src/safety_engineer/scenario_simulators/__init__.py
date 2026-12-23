# SPDX-License-Identifier: Apache-2.0
"""Public API for ``safety_engineer.scenario_simulators``.

PersonaSimulator Protocol + three implementations (Replay, LiveLLM, LocalLLM)
+ the Persona schema. Used by ``evaluators-persona-driven`` for RecoSafe.
"""

from safety_engineer.scenario_simulators.live_llm import LiveLLMSimulator
from safety_engineer.scenario_simulators.local_llm import LocalLLMSimulator
from safety_engineer.scenario_simulators.persona import Persona, load_persona
from safety_engineer.scenario_simulators.protocol import PersonaSimulator
from safety_engineer.scenario_simulators.replay import ReplaySimulator

__all__ = [
    "LiveLLMSimulator",
    "LocalLLMSimulator",
    "Persona",
    "PersonaSimulator",
    "ReplaySimulator",
    "load_persona",
]
