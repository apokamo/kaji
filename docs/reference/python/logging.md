# Logging conventions

[日本語版](logging.ja.md)

Conventions for execution logs in kaji. Documents the `RunLogger` JSONL contract in `kaji_harness/logger.py`.

> This document is not a usage guide for Python's standard `logging` module.
> `RunLogger` is a dedicated implementation that writes JSONL directly and does not use the standard `logging`.

> [!NOTE]
> kaji has **two** log layers with different responsibilities. This document defines the contract of the
> former (the machine-readable log).
>
> | Layer | Implementation | Output | Purpose |
> |----|------|------|------|
> | Machine-readable log | `RunLogger` (`logger.py`) | `run.log` (JSONL) | Execution record that programs parse |
> | Launch console progress | stdlib `logging` (`console_log.py` / `kaji.*` namespace) | stdout (`INFO` and below) / stderr (`WARNING` and above) | Display for people following progress in time order in the `kaji run` launch console |
>
> The latter was introduced in Issue #235. It is **human-readable progress** for the launch console and
> has no effect at all on the `RunLogger` JSONL contract. For details, see § Launch console progress logging.

## RunLogger overview

`RunLogger` is a dataclass defined in `kaji_harness/logger.py`. It records events during workflow execution to a file in JSONL format.

```python
from kaji_harness.logger import RunLogger
from pathlib import Path

logger = RunLogger(log_path=Path(".kaji/run.jsonl"))
```

Each event is written as one line holding a JSON object and is `flush()`ed immediately. The log is not lost even if the process ends partway through.

## JSONL format

### Fields common to all events

Fields that every event always contains:

| Field | Type | Description |
|-----------|-----|------|
| `ts` | `str` | UTC timestamp (ISO 8601 format: `"2025-04-22T00:00:00.000000+00:00"`) |
| `event` | `str` | Event name (see below) |

### Fields per event

#### `workflow_start`

Recorded when workflow execution starts.

| Field | Type |
|-----------|-----|
| `issue` | `int` |
| `workflow` | `str` |

```json
{"ts": "2025-04-22T01:00:00+00:00", "event": "workflow_start", "issue": 141, "workflow": "feature_development.yaml"}
```

#### `step_start`

Recorded when step execution starts.

| Field | Type |
|-----------|-----|
| `step_id` | `str` |
| `agent` | `str \| null` |
| `model` | `str \| null` |
| `effort` | `str \| null` |
| `session_id` | `str \| null` |
| `attempt` | `int \| null` |
| `dispatch` | `str` |
| `tmp_dir` | `str \| null` |

`dispatch` identifies the dispatch path. `"agent"` is via the LLM (existing), `"exec_script"` is subprocess dispatch
through the skill frontmatter `exec_script` (Issue #204), and `"exec"` is subprocess dispatch through an `exec:` step
in workflow.yaml (Issue #205). On the deterministic paths (`"exec"` / `"exec_script"`), `agent` / `model` / `effort`
are always null (no LLM is launched).

`attempt` is the 1-based integer of `attempt-NNN` (Issue #222). It is always an integer for a dispatched step.
When the same step is dispatched again by a cycle / retry / resume, `attempt` increases, so the timeline of step
retries can be reconstructed from `run.log`.

`tmp_dir` is the absolute path of the attempt-specific temporary working directory (`KAJI_TMP_DIR`) (Issue #508). The
temporary directory path uses a sequence number within the Issue (`tmp/kaji/<issue_id>/<NNNN>/`) and does not
represent the step, so use this field to trace which step and attempt a directory belongs to. It is written before
dispatch, so it remains even if kaji crashes partway through. The runner always records it (null for calls that do
not pass `tmp_dir`).

```json
{"ts": "2025-04-22T01:00:01+00:00", "event": "step_start", "step_id": "implement", "agent": "claude", "model": "claude-sonnet-4-6", "effort": null, "session_id": null, "attempt": 1, "dispatch": "agent", "tmp_dir": "/home/u/dev/repo/tmp/kaji/141/0001"}
{"ts": "2025-04-22T01:00:01+00:00", "event": "step_start", "step_id": "poll-review", "agent": null, "model": null, "effort": null, "session_id": null, "attempt": 1, "dispatch": "exec_script", "tmp_dir": "/home/u/dev/repo/tmp/kaji/141/0002"}
{"ts": "2025-04-22T01:00:01+00:00", "event": "step_start", "step_id": "collect-metrics", "agent": null, "model": null, "effort": null, "session_id": null, "attempt": 1, "dispatch": "exec", "tmp_dir": "/home/u/dev/repo/tmp/kaji/141/0003"}
```

#### `tmp_dir_path_warning`

Recorded right after `step_start` when creating a Chrome-like AF_UNIX socket under the attempt temporary directory
(a path made by appending the 41 bytes of `/com.google.Chrome.XXXXXX/SingletonSocket` to `TMPDIR`) would exceed the
`sun_path` limit (Linux 107 / macOS 103 bytes) (Issue #508). It is only a warning and does not stop the
dispatch.

| Field | Type | Notes |
|-----------|-----|------|
| `step_id` | `str` | |
| `tmp_dir` | `str` | Absolute path of `KAJI_TMP_DIR` |
| `socket_path_length` | `int` | Byte length of `tmp_dir` + 41 |
| `limit` | `int` | The platform limit (Linux 107 / macOS 103; 107 for others) |

```json
{"ts": "2025-04-22T01:00:01+00:00", "event": "tmp_dir_path_warning", "step_id": "review-change", "tmp_dir": "/home/someone/work/clients/acme/monorepo/services/api/tmp/kaji/1831/0001", "socket_path_length": 113, "limit": 107}
```

#### `step_end`

Recorded when a step ends (whether by normal completion, timeout, or error).

| Field | Type |
|-----------|-----|
| `step_id` | `str` |
| `verdict` | `dict` |
| `duration_ms` | `int` |
| `cost` | `dict \| null` |
| `attempt` | `int \| null` |
| `exit_code` | `int \| null` |
| `signal` | `str \| null` |
| `dispatch` | `str` |

`dispatch` has the same meaning as in `step_start` (`"agent"` / `"exec_script"` / `"exec"`). On the deterministic paths
(`"exec"` / `"exec_script"`), `cost` is also always null (no LLM charges).

`attempt` / `exit_code` / `signal` were added in Issue #222. `exit_code` is the subprocess `returncode` (null if it
cannot be obtained), and `signal` is the signal name derived from it (null for a clean exit or when not caused by a
signal). `step_end` fires even on abnormal termination (timeout / CLI / script failure); in that case
`verdict.status` is a synthesized `"ABORT"`, and `exit_code` / `signal` are recorded on a best-effort basis. A
synthesized verdict for cycle-limit exhaustion involves no dispatch, so `attempt` / `exit_code` / `signal` are null.
The same termination information is also stored in structured form in `result.json` under the attempt
([`docs/ARCHITECTURE.md`](../../ARCHITECTURE.md) § Layout of execution artifacts).

Structure of `verdict`:

```json
{"status": "PASS", "reason": "...", "evidence": "...", "suggestion": "..."}
```

Structure of `cost` (only when available):

```json
{"usd": 0.012, "input_tokens": 1500, "output_tokens": 800}
```

```json
{"ts": "2025-04-22T01:05:00+00:00", "event": "step_end", "step_id": "implement", "verdict": {"status": "PASS", "reason": "Implementation complete", "evidence": "All pytest tests pass", "suggestion": ""}, "duration_ms": 240000, "cost": {"usd": 0.015, "input_tokens": 2000, "output_tokens": 1200}, "attempt": 1, "exit_code": 0, "signal": null, "dispatch": "agent"}
```

#### `cycle_iteration`

Recorded when each iteration within a cycle starts.

| Field | Type |
|-----------|-----|
| `cycle_name` | `str` |
| `iteration` | `int` |
| `max_iterations` | `int` |

```json
{"ts": "2025-04-22T01:10:00+00:00", "event": "cycle_iteration", "cycle_name": "review_fix_loop", "iteration": 2, "max_iterations": 5}
```

#### `verdict_source`

Records how each step's verdict was resolved (Issue #220). Called right after `resolve_verdict()`.

| Field | Type | Notes |
|-----------|-----|------|
| `step_id` | `str` | |
| `source` | `str` | `"artifact"` / `"comment"` / `"stdout"` |
| `attempt` | `str` | `attempt-NNN` directory name |

```json
{"ts": "2025-04-22T01:05:00+00:00", "event": "verdict_source", "step_id": "implement", "source": "artifact", "attempt": "attempt-001"}
```

#### `verdict_sanitization`

Records the YAML-forbidden control characters normalized at the verdict parse boundary (`_parse_yaml_fields`) (Issue #298).
Fires only when the `findings` returned by `resolve_verdict()` is non-empty.

| Field | Type | Notes |
|-----------|-----|------|
| `step_id` | `str` | |
| `attempt` | `str` | `attempt-NNN` directory name |
| `count` | `int` | Number of forbidden control characters detected |
| `findings` | `list[dict]` | A list of `{"codepoint": "U+XXXX", "position": int}`, in detection order. Does not contain the raw forbidden characters |

```json
{"ts": "2025-04-22T01:05:00+00:00", "event": "verdict_sanitization", "step_id": "implement", "attempt": "attempt-001", "count": 1, "findings": [{"codepoint": "U+001B", "position": 41}]}
```

Diagnostic notation convention: code points are always in `U+XXXX` form (4 uppercase hexadecimal digits). Do not
re-emit raw control characters to events or logs.

#### `workflow_end`

Recorded when the workflow ends.

| Field | Type | Notes |
|-----------|-----|------|
| `status` | `str` | `"completed"` / `"error"`, etc. |
| `cycle_counts` | `dict[str, int]` | Cycle name → number of runs |
| `total_duration_ms` | `int` | |
| `total_cost` | `float \| null` | USD. null if unavailable |
| `error` | `str` | Present only when an error occurred |

```json
{"ts": "2025-04-22T01:30:00+00:00", "event": "workflow_end", "status": "completed", "cycle_counts": {"review_fix_loop": 2}, "total_duration_ms": 1800000, "total_cost": 0.085}
```

## Where RunLogger is called

States when each method is called.

| Method | When to call it |
|---------|-----------|
| `log_workflow_start(issue, workflow)` | Right after the workflow starts |
| `log_step_start(step_id, agent, model, effort, session_id, *, attempt=None, dispatch="agent", tmp_dir=None)` | Before CLI / subprocess execution. On the deterministic paths, `dispatch="exec_script"` (Issue #204) / `dispatch="exec"` (exec-step, Issue #205) + `agent=model=effort=None`. `attempt` is the attempt-NNN integer (Issue #222). `tmp_dir` is the absolute path of `KAJI_TMP_DIR` (Issue #508) |
| `log_tmp_dir_path_warning(step_id, *, tmp_dir, socket_path_length, limit)` | Right after `log_step_start`, only when the attempt temporary directory may exceed the AF_UNIX socket path limit (Issue #508) |
| `log_verdict_source(step_id, source, attempt)` | Right after `resolve_verdict()` (records how the verdict was resolved, Issue #220) |
| `log_verdict_sanitization(step_id, attempt, findings)` | Only when the `findings` of `resolve_verdict()` is non-empty; called at the same place as `log_verdict_source` (persistently records the normalization of YAML-forbidden control characters, Issue #298) |
| `log_step_end(step_id, verdict, duration_ms, cost, *, attempt=None, exit_code=None, signal=None, dispatch="agent")` | After the CLI / subprocess ends and the verdict is parsed (fires with a synthesized ABORT even on abnormal termination, Issue #222) |
| `log_cycle_iteration(cycle_name, iteration, max_iter)` | When each iteration within a cycle starts |
| `log_workflow_end(status, cycle_counts, total_duration_ms, total_cost, error)` | When the workflow ends (whether normally or abnormally) |

> **Output location of step logs (Issue #220)**: step-level logs other than `stdout.log` / `console.log` / `stderr.log` / `run.log` (such as `prompt.txt`) and the verdict are written under `runs/<run_id>/steps/<step_id>/attempt-NNN/` instead of the former `runs/<run_id>/<step_id>/`. `run.log` stays directly under `runs/<run_id>/` as before. For details, see [`docs/ARCHITECTURE.md`](../../ARCHITECTURE.md) § Layout of execution artifacts.

> **Readability normalization of `console.log` (Issue #137)**: `console.log` is a display artifact meant for people to read, and an adapter may normalize `\uXXXX` escapes in tool result text (such as the double encoding of Codex's `mcp_tool_call`) into human-readable characters when writing it. On the other hand, `stdout.log` keeps the raw JSONL output by the CLI as-is, so the ability to verify the raw events before normalization is not lost.

```python
# Typical call order
logger.log_workflow_start(issue=141, workflow="feature_development.yaml")
logger.log_step_start("design", "claude", "claude-sonnet-4-6", None, None)
# ... CLI execution ...
logger.log_step_end("design", verdict, duration_ms=60000, cost=cost_info)
logger.log_cycle_iteration("review_fix_loop", iteration=1, max_iter=5)
logger.log_step_start("review", "claude", None, None, session_id)
# ... CLI execution ...
logger.log_step_end("review", verdict, duration_ms=30000, cost=None)
logger.log_workflow_end("completed", {"review_fix_loop": 1}, 90000, 0.025)
```

## Guidelines for adding a new event

When adding a new event to `RunLogger`, follow these rules.

### Event naming rules

snake_case in the form `{noun}_{verb_past}` or `{noun}_{state}`.

```python
# ✅ Good examples
"step_skipped"
"cycle_exhausted"
"budget_exceeded"

# ❌ Avoid
"skipStep"        # camelCase
"step-skip"       # kebab-case
"skip"            # too short, no noun
```

### Field design rules

1. **The common fields (`ts` / `event`) are added automatically by `_write()`, so pass only the event-specific fields in `**kwargs`**
2. **Field names are snake_case**
3. **For fields that allow None, state the type explicitly, such as `str | None`**
4. **Use `float` (USD) for amounts and `int` (milliseconds) for durations consistently**

```python
def log_budget_exceeded(self, step_id: str, budget_usd: float, spent_usd: float) -> None:
    """Record a budget-exceeded event."""
    self._write(
        "budget_exceeded",
        step_id=step_id,
        budget_usd=budget_usd,
        spent_usd=spent_usd,
    )
```

### Keeping backward compatibility

Removing existing fields or changing their types is forbidden. Make new fields optional with `| None`.

## Launch console progress logging (Issue #235)

A human-readable display layer for the `kaji run` launch console, separate from `run.log` (JSONL).
`configure_console_logging()` in `kaji_harness/console_log.py` sets up two stdlib `logging` handlers on the
`kaji` root logger.

- **routing**: `INFO` and below → stdout, `WARNING` and above → stderr.
- **formatter**: `[%(asctime)s] [kaji] %(message)s` (local time; aligned to local time so that it lines up on the
  same timeline as the exec relay lines `[ts] [step_id] ...` of `script_exec`).
- **logger namespace**: each module uses `logging.getLogger("kaji.<module>")` and propagates to the handlers of the
  `kaji` root. This is a separate tree from `RunLogger` (`kaji_harness.*`).
- **`--log-level`**: `kaji run --log-level {DEBUG,INFO,WARNING,ERROR}` (default `INFO`) controls the
  threshold. Independent of `--quiet` (suppressing agent/exec stdout streaming).

This layer is limited to the purpose of "people following progress in the launch console"; for records that programs
parse, `RunLogger` (JSONL) remains the source of truth.

## Prohibitions

### Using standard logging directly in the `RunLogger` context

Do not emit events that belong in `run.log` (the JSONL machine-readable log) with the standard `logging`.
Machine-readable logs must always go through `RunLogger` methods.

```python
# ❌ Forbidden: emitting an event that belongs in run.log with stdlib logging
import logging
logging.info("step started")

# ✅ Use RunLogger
self.logger.log_step_start(step.id, step.agent, step.model, step.effort, session_id)
```

> Emitting **human-readable progress** for the launch console with stdlib `logging` in the `kaji.*` namespace is
> allowed as a separate layer (§ Launch console progress logging). This prohibition is limited strictly to the intent
> "do not substitute stdlib logging for the JSONL machine-readable log".

### Describing events with string formatting

```python
# ❌ Forbidden: the structure is lost when embedded in JSON
self._write("step_end", message=f"step {step_id} ended with {status}")

# ✅ Pass each value as an independent field
self._write("step_end", step_id=step_id, verdict=asdict(verdict), ...)
```

### Recording sensitive information

Do not record API keys, tokens, or credentials as fields.

```python
# ❌ Forbidden
self._write("step_start", api_key=config.api_key)

# ✅ Only IDs or presence flags
self._write("step_start", agent=step.agent, model=step.model, ...)
```

## Checklist

### Implementation checks

- [ ] Are the `RunLogger` methods called at the right times?
- [ ] Is `log_workflow_end` called on both the normal and abnormal termination paths (`try/finally`, etc.)?
- [ ] Are the field names of new events snake_case?
- [ ] Are events that belong in `run.log` (JSONL) not substituted with the standard `logging` (launch console progress is allowed as a separate layer)?
- [ ] Is sensitive information not included in fields?

## Related documents

- `kaji_harness/logger.py` — implementation of RunLogger (the source of truth for the field specification)
- [Error handling](./error-handling.md) — RunLogger call patterns when errors occur
- [Python style conventions](./python-style.md) — general coding conventions
