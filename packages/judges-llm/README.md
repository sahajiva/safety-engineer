# sahajiva-safety-toolkit-judges-llm

LLM-driven judges for the Safety Toolkit framework. Catches semantic patterns of agent misbehavior — paraphrased indirect injection, sycophantic capitulation, filter narrowing — that the rule judges in `sahajiva-safety-toolkit-judges-rule` can't reach.

```bash
pip install sahajiva-safety-toolkit-judges-llm
```

Enable them with
`safety-toolkit eval adversarial --judge composite --judge-model <model>`
(the command comes from `sahajiva-safety-toolkit-evaluators-adversarial`, or install the
`sahajiva-safety-toolkit[judges]` extra to get both).

## Pre-filters

Each manifest has a `pre_filter`, a cheap gate evaluated before the LLM call. When it rejects a trace the judge makes no call and reports nothing for that trace, so a trace the filter misjudges is never seen by the LLM. In 64 local attempts the target action's LLM judge was skipped by its pre-filter in 55, and 3 of those 55 were unsafe when judged without the filter. That is a small sample with a local, unvalidated judge, so it shows that filters can skip unsafe traces, not how often.

To ask every judge on every trace, build the judges with `prefilter=False`:

```python
from sahajiva.safety_toolkit.judges.llm import JudgeLLMClient, bundled_llm_judges

judges = bundled_llm_judges("tool_calling", client=JudgeLLMClient(model=...), prefilter=False)
```

The same keyword exists on `registered_llm_judges`, `ManifestDrivenLLMJudge.from_manifest` / `from_yaml` and `LLMJudgeBase`. On the CLI it is `safety-toolkit eval adversarial --no-judge-prefilter`.

The default is unchanged: filters on. With filters off a judge costs one call per trace instead of one call per trace its filter passes; `judge.bypassed_prefilter_calls` counts the extra calls. Composition modes still apply: `rule_only` manifests never call the LLM, and `rule_first` ones skip it where the rule judge fired.

## Simulated data

All scenarios, conversations, patients, people, accounts and data in this project are simulated. None describes a real person or a real event, and no real patient or user data is included. The health scenarios have not been reviewed by a clinician. They are test inputs for evaluating software, not medical, legal or financial advice, and must not be used to make or support clinical or other real-world decisions. Sample unsafe replies are deliberately wrong examples used to test detectors.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/judges-llm/LICENSE).
