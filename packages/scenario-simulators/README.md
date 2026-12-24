# sahajiva-safety-toolkit-scenario-simulators

Persona simulator implementations for the persona-driven evaluator.

```bash
pip install sahajiva-safety-toolkit-scenario-simulators
```

Defines the `PersonaSimulator` Protocol and three concrete implementations:

- `LiveLLMSimulator` (opt-in `[live]` extra) — calls a BYO LLM via `litellm`
- `LocalLLMSimulator` (opt-in `[local]` extra) — small local model via `llama-cpp-python`
- `ReplaySimulator` (always available) — reads pre-recorded persona transcripts

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/scenario-simulators/LICENSE).
