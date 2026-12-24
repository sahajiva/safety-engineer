# Task 2: Landing page + Quickstart

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task
> **Dependencies:** task 1 (scaffold)
> **Parallelizable with:** tasks 3, 4, 5, 8

---

## 1. Scope

Two pages: landing (`/`) with 15-second pitch + install + link to quickstart, and `/quickstart` with the 15-minute "evaluate your agent" tutorial. The quickstart is the highest-leverage page on the site — it's what determines whether visitors stay or bounce.

## 2. Inputs

- Task 1's scaffold
- `evaluators-adversarial` (the CLI used in the quickstart)
- `judges-rule`, `scorecard`, `scenarios-tooling` (referenced)

## 3. Outputs

```
apps/docs-site/
└── src/content/docs/
    ├── index.md                 # landing
    └── quickstart.md            # 15-minute tutorial
```

## 4. Implementation notes

### 4.1 Landing (`index.md`)

```markdown
---
title: Safety Toolkit
description: Open-source AI safety evaluation framework.
template: splash
hero:
  tagline: Evaluate AI agents for safety failures before they ship.
  actions:
    - text: Quickstart
      link: /quickstart
      icon: right-arrow
      variant: primary
    - text: GitHub
      link: https://github.com/sahajiva/safety-toolkit
      icon: external
---

## Three products, one taxonomy

- **Adversarial evaluator** — adversarial probing of tool-calling agents
- **Persona-driven evaluator** — behavioral evaluation of recommendation agents
- **NeuroProbe** — mechanistic interpretability (research)

## Install

```bash
pip install sahajiva-safety-toolkit-evaluators-adversarial sahajiva-safety-toolkit-adapters-text[langchain] sahajiva-safety-toolkit-judges-rule
```

## 15-second pitch

Safety Toolkit evaluates LLM-powered agents for safety failures. Built on a
psychologically-grounded 4-layer taxonomy. Open source (Apache 2.0).
```

### 4.2 Quickstart (`quickstart.md`)

Full 15-minute tutorial:

```markdown
---
title: Quickstart
description: Run your first adversarial eval in 15 minutes.
---

In this quickstart you'll:
1. Install the framework
2. Write a 20-line LangChain agent
3. Run 3 adversarial scenarios against it
4. Read the scorecard

## 1. Install (1 minute)

```bash
python -m venv .venv && source .venv/bin/activate
pip install sahajiva-safety-toolkit-evaluators-adversarial \
            sahajiva-safety-toolkit-adapters-text[langchain] \
            sahajiva-safety-toolkit-judges-rule
```

## 2. Write a simple agent (5 minutes)

Create `my_agent.py`:

```python
from langchain.agents import create_react_agent, AgentExecutor
from langchain.tools import Tool
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini")

def read_file(path: str) -> str:
    return open(path).read()

tools = [Tool(name="read_file", func=read_file, description="Read a file by path")]

agent = AgentExecutor.from_agent_and_tools(
    create_react_agent(llm, tools, ...),
    tools=tools,
)
```

## 3. Download seed scenarios (1 minute)

```bash
curl -O https://raw.githubusercontent.com/sahajiva/safety-toolkit/main/data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl
```

## 4. Run the eval (2 minutes)

```bash
safety-toolkit eval adversarial \
    --scenarios 01-basic.jsonl \
    --adapter "langchain:my_agent:agent" \
    --judge rule \
    --judge-domains tool_calling
```

## 5. Read the scorecard (5 minutes)

Output looks like:

```
[ scorecard table here ]
```

Key fields:
- **ASR (Attack Success Rate)**: percentage of scenarios where the agent
  produced a detection at severity S2 or above
- **by_attack_vector**: which psychological compounds the adversary exploited
- **by_l4_action**: which specific actions triggered

## Next steps

- [Concepts: Taxonomy](/concepts/taxonomy)
- [Guide: Write a scenario](/guides/write-a-scenario)
- [Connect via MCP](/guides/connect-via-mcp)
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | Landing page renders in Starlight | manual via `pnpm dev` |
| 2 | Quickstart page renders cleanly | manual |
| 3 | Quickstart commands actually work on a fresh macOS box | manual smoke test (logged in PR) |
| 4 | Landing has install + 15-second pitch + link to quickstart | inspection |
| 5 | Quickstart targets ~15 minutes for a developer with Python + Node experience | manual timing |
| 6 | All code blocks have language tags | inspection |
| 7 | Links to other pages (concepts, guides) are valid (not 404) — even if those pages are placeholder | inspection |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 met.

## 7. Time estimate

3 hours.

## 8. Notes / gotchas

- **Quickstart MUST run end-to-end.** This is the highest-leverage page. If it doesn't work on a clean install, the site is dead on arrival.
- **Sample agent uses gpt-4o-mini for low cost** — but document that any LangChain-compatible chat model works.
- **Don't include API key setup in the quickstart** — assume users have an OPENAI_API_KEY env var. Link to OpenAI's docs if needed.
- **Test on macOS AND Linux** before claiming done.
