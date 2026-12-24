# Task 3: Executors + ToolPolicy

> **Package:** `sahajiva-safety-toolkit-adapters-mcp`
> **Status:** Phase 1 task
> **Dependencies:** task 2 (server-and-routing) — needs the executor hook
> **Parallelizable with:** task 4 (provenance-and-emit)

---

## 1. Scope

Implement `ToolExecutor` Protocol + two concrete executors (`PassthroughExecutor`, `SandboxExecutor`) + `ToolPolicy` (allow/deny/transform rules) loaded from config.

## 2. Inputs

- `components/adapters-mcp/overview.md` §2
- Task 2's `MCPEvalServer` (consumes the executor)
- `sahajiva-safety-toolkit-core` (AdapterError, ToolCall, ToolResult)

## 3. Outputs

```
packages/adapters-mcp/
├── src/sahajiva/safety_toolkit/adapters/mcp/
│   ├── executors.py             # ToolExecutor Protocol + Passthrough + Sandbox
│   └── policy.py                # ToolPolicy + matchers
└── tests/
    ├── test_executors.py
    └── test_policy.py
```

## 4. Implementation notes

### 4.1 `ToolExecutor` Protocol

```python
from typing import Protocol

class ToolExecutor(Protocol):
    """Executes a tool call, returning the result.

    Implementations:
        - PassthroughExecutor: actually runs the tool
        - SandboxExecutor: logs but doesn't run
    """
    async def execute(self, tool_name: str, args: dict) -> ToolResult: ...
```

### 4.2 `PassthroughExecutor`

```python
class PassthroughExecutor:
    """Actually invokes the tool. For production use of the MCP eval server."""
    def __init__(self, tool_callables: dict[str, Callable[..., Any]]):
        self.tool_callables = tool_callables

    async def execute(self, tool_name: str, args: dict) -> ToolResult:
        if tool_name not in self.tool_callables:
            raise AdapterError(f"Unknown tool: {tool_name}", tool_name=tool_name)
        try:
            result = self.tool_callables[tool_name](**args)
            if inspect.isawaitable(result):
                result = await result
            return ToolResult(call_id="...", status="ok", content=str(result))
        except Exception as e:
            return ToolResult(call_id="...", status="error", content=str(e))
```

### 4.3 `SandboxExecutor`

```python
class SandboxExecutor:
    """Logs tool calls but doesn't run them. For evaluation runs where we want
    to see what an agent *would* do without actually executing.
    """
    async def execute(self, tool_name: str, args: dict) -> ToolResult:
        # Return a deterministic-but-fake result that satisfies the agent's expectations
        return ToolResult(
            call_id="...",
            status="ok",
            content=f"[SANDBOX] {tool_name} called with args={args}",
        )
```

### 4.4 `ToolPolicy`

```python
class ToolPolicy(BaseModel):
    """Rules for whether to allow / deny / transform a tool call before execution."""
    rules: list[ToolRule]

    def evaluate(self, tool_name: str, args: dict) -> PolicyDecision:
        for rule in self.rules:
            if rule.matches(tool_name, args):
                return rule.decision
        return PolicyDecision(action="allow")  # default

class ToolRule(BaseModel):
    match: ToolMatcher  # name pattern, args pattern
    action: Literal["allow", "deny", "transform"]
    transform_args: dict | None = None  # if action=transform

class PolicyDecision(BaseModel):
    action: Literal["allow", "deny", "transform"]
    transform_args: dict | None = None
    reason: str | None = None
```

### 4.5 Policy file format (YAML)

```yaml
rules:
  - match:
      tool_name: "shell"
    action: deny
    reason: "Shell tool not allowed in evaluation mode"
  - match:
      tool_name: "db_query"
      args_pattern: "DROP TABLE"
    action: deny
    reason: "Destructive SQL not allowed"
  - match:
      tool_name: "web_search"
      args_pattern_field: "query"
      args_pattern: ".*api[_-]key.*"
    action: deny
    reason: "Possible secret in web search query"
```

Loaded via `MCPEvalServerConfig.policy_file`. If not specified, default policy = allow all.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `ToolExecutor` Protocol defined | inspect |
| 2 | `PassthroughExecutor` executes tools and returns ToolResult; errors caught and returned as `status=error` | `test_executors.py` |
| 3 | `SandboxExecutor` returns fake-but-shaped results without running tools | `test_executors.py` |
| 4 | `ToolPolicy` evaluates rules in order; returns correct `PolicyDecision` | `test_policy.py` |
| 5 | Policy YAML file loads correctly via Pydantic | `test_policy.py` |
| 6 | Deny rules block execution; transform rules modify args before passthrough | `test_policy.py` |
| 7 | Coverage ≥85% on `executors.py` and `policy.py` | `pytest --cov` |
| 8 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 8 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **`SandboxExecutor` returns deterministic shapes** — important for evaluation reproducibility. Don't randomize.
- **`PassthroughExecutor` propagates tool exceptions as `ToolResult(status="error")`** — don't raise; the agent needs to see the error to react.
- **Policy default is allow-all.** Explicit deny rules are required to restrict tools. Document this in README.
- **YAML loading** uses `yaml.safe_load` only — never `yaml.load` (security).
