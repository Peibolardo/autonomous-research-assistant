# Phase 1.2 — Advanced Agent Loop & Reliability

[Back to the README](../README.md)

**Status** · Complete (1.2.1–1.2.5), with documented limitations  
**Development milestone** · December 9, 2026

---

## 1. Theory & Concepts

### 1.1. From tool calling to controlled autonomous execution

Phase 1.1 established the ability to invoke an LLM, execute its requested tools and return their results to the model. Phase 1.2 focuses on what happens when this process becomes an autonomous, multi-step execution rather than a single tool interaction.

An agent does not need a predetermined sequence of operations to perform research. It can select search, fetch, calculation and document-generation tools according to its objective and observations. However, the application must retain control over the resources consumed and the actions admitted. Autonomy without stopping conditions can lead to repeated requests, excessive costs, unnecessarily long executions and incomplete results.

The central distinction is that the model proposes actions, while the application owns execution policy.

### 1.2. Configuration, state and policy

Configuration defines what an agent is allowed to do. State describes what has happened during a particular run. Policy evaluates the state against configuration to determine whether further execution is permitted.

These are different responsibilities. A configured maximum of 20 tool calls is not the same as a current count of 12. Neither value should independently decide how to respond when the limit is reached: the execution policy evaluates them, and the agent coordinates the resulting transition.

State is local to a run. Reusing the same LLM client, registry or executor across requests must not cause unrelated users or executions to share counters, input history or timing measurements.

### 1.3. Resource budgets and stopping conditions

An iteration is one logical LLM invocation, not one tool execution. A single invocation can request several tools, and SDK retries can perform more than one HTTP request within that invocation.

Four independent constraints are therefore useful:

| Constraint | What it bounds |
|---|---|
| Iteration limit | Number of logical model invocations. |
| Tool-call limit | Number of admitted tool attempts. |
| Token budget | Accumulated provider-reported input and output tokens across the run. |
| Timeout | Elapsed time allowed for the overall execution. |

A model context window is a per-invocation constraint, whereas an agent token budget is a cumulative application constraint. A request may fit in the model's context window but still exceed the remaining run budget. Replayed input consumes tokens again on later invocations, even when some of it benefits from caching.

Phase 1.2 measures actual token usage after each call. This is reactive budgeting: it can detect an overspend but cannot prevent an invocation from consuming more than the remaining allowance. Proactive estimation belongs to Phase 1.3.

### 1.4. Graceful synthesis and partial completion

Reaching an execution limit does not necessarily mean that the research has failed. The agent may already have useful evidence and be able to produce an answer without more tools.

Graceful synthesis reserves a final invocation for that purpose. During normal execution the model can request tools; during synthesis it receives the gathered information and instructions to produce an answer without requesting further actions.

A natural completion is an answer produced during normal execution with no additional tool calls. Forced synthesis is a controlled termination and is reported as partial by convention. Partial does not necessarily imply that the answer is poor: it means the application stopped autonomous research before the model naturally ended it.

The reserved iteration is a real invocation slot. The token reserve in this phase is only a threshold and cannot guarantee that synthesis will fit within the remaining budget.

### 1.5. Repetition protection and recovery

A tool-using model can request the same operation repeatedly, especially after failures or ambiguous results. An exact repetition is defined here by the tool name and normalized JSON arguments, not by the provider's unique call ID.

The same tool can legitimately be used with different arguments. For example, two searches for different topics are independent operations. Conversely, JSON objects with identical values and differently ordered keys should produce the same fingerprint.

Expected tool failures are observations. Returning a failed result to the model allows it to correct its arguments, choose a different source or answer using information already gathered. A terminal model failure is different: the application cannot assume that another valid agent turn is available.

### 1.6. Asynchronous concurrency versus parallelism

Sequential execution waits for each tool before starting the next. This is unnecessarily slow for independent network requests.

Concurrency allows multiple operations to remain in progress during overlapping periods. Python's asyncio event loop schedules coroutines cooperatively: when a coroutine awaits an I/O operation, other scheduled tasks can proceed. This is not equivalent to executing Python CPU instructions simultaneously on different cores.

A coroutine is the object returned by calling an async function. Awaiting a coroutine directly runs it as part of the current task. `asyncio.create_task()` schedules a coroutine as a separate task, allowing several tasks to progress while their I/O operations are pending.

Concurrency is useful for search and page extraction because much of their duration is spent waiting for external services. It does not automatically accelerate CPU-intensive code or make blocking synchronous I/O non-blocking.

### 1.7. Observability and measurement boundaries

Observability makes the execution understandable from its outputs and logs. A total duration alone does not explain whether a run was slow because of model inference, provider retries, web requests or local orchestration.

Phase 1.2 measures three non-overlapping categories at the run level: LLM invocation time, tool batch wall-clock time and remaining orchestration time. Individual tool durations provide an additional view into each batch, but they are not additive when tools overlap.

A successful execution trace is not a quality evaluation. The agent can execute every tool successfully and still produce a misleading report, incomplete research or an invalid document link. Execution correctness and answer quality require separate validation.

---

## 2. Architecture & Implementation

### 2.1. Architecture overview

```text
POST /agent/run
    ↓
Agent.run(message)
    ├── AgentConfig / ModelConfig / ModelCapabilitiesRegistry
    ├── AgentState (new for each run)
    ├── AgentExecutionPolicy
    ├── LLMClient → OpenAIClient → Responses API
    ├── ToolRegistry
    ├── ToolBatchExecutor
    │   └── ToolExecutor → validated tool implementations
    ├── ToolUtils / ToolMappers
    └── AgentMappers → AgentResponse
```

| Component | Responsibility |
|---|---|
| `Agent` | Coordinate the run, invoke the model, admit batches, transition to synthesis and finalize the response. |
| `AgentConfig` | Hold run-level limits and concurrency settings. |
| `AgentState` | Hold replay context, iteration, accumulated usage, fingerprints, status and metrics for one run. |
| `AgentExecutionPolicy` | Evaluate execution limits and repetition admission against configuration and state. |
| `ToolBatch` | Represent admitted calls and rejected results before dispatch. |
| `ToolBatchExecutor` | Schedule concurrent-safe tools and execute exclusive groups sequentially. |
| `ToolExecutor` | Resolve and validate each tool, invoke it and capture individual timing. |
| `ToolUtils` | Produce normalized call fingerprints and repetition-rejection results. |
| `ToolMappers` | Translate tool observations and execution metrics into their appropriate representations. |
| `AgentMappers` | Combine the final LLM response with finalized run state. |
| `OpenAIClient` | Perform one logical provider invocation, preserving response items, usage and duration. |

The Phase 1.1 tool contracts remain intact: the registry provides definitions, the executor validates parameters and the agent does not need a dispatch branch for each concrete tool.

### 2.2. Phase 1.2.1 — Agent configuration and state

The iteration limit previously embedded in the agent becomes part of centralized execution configuration. The agent maintains mutable state separately from its injected dependencies.

`AgentState` holds the user input and replayed items, accumulated `TokenUsage`, current iteration, tool-attempt counter, repetition history, status and termination reason. Observability fields were added later in 1.2.5.

Pydantic mutable fields use factories so that each run owns its own objects and collections:

```python
execution_times: TimeDistribution = Field(default_factory=TimeDistribution)
tool_execution_count: ToolExecutionCount = Field(default_factory=ToolExecutionCount)
tool_executions: list[ToolExecutionMetrics] = Field(default_factory=list)
```

These excerpts illustrate the final design; surrounding imports and class definitions are omitted throughout this document.

The configuration is supplied through the application's dependency setup. The execution policy uses that configuration, while stateless mapping and fingerprint helpers do not need to be injected merely because the agent calls them. Dependency injection is useful for dependencies with ownership, lifecycle or substitutability requirements, not every pure helper function.

### 2.3. Phase 1.2.2 — Execution limits and resource control

The policy separates the checks from the orchestration loop. The agent remains responsible for deciding when to invoke the policy and whether to transition into synthesis.

The token validation has two distinct boundaries:

```python
# Before another invocation:
used_tokens >= max_total_tokens

# After receiving provider usage:
used_tokens > max_total_tokens
```

Equality is allowed for an already-completed response, but not for starting another model call. Accumulated usage includes both normal execution and synthesis. Reasoning tokens are a subset of output tokens; cached tokens are a subset of input tokens, not additional usage to add to the total.

The tool budget is checked against the number of admitted calls, after repetition filtering. If the admitted batch would exceed the available budget, the agent transitions to synthesis rather than executing an arbitrary subset of that batch.

The overall timeout is implemented using `asyncio.timeout()` around the execution loop. It is different from the timeout applied by OpenAI or Tavily to an individual request. The context manager cancels overdue work cooperatively and translates its own cancellation into `TimeoutError`. Checking `timeout.expired()` distinguishes expiry of the run deadline from a timeout raised by an underlying operation.

Timeouts cannot undo tool side effects that have already occurred. Blocking synchronous operations can also delay cooperative cancellation. No separate guaranteed wall-clock reserve for synthesis is implemented.

### 2.4. Phase 1.2.3 — Graceful synthesis and loop protection

#### Reserved invocation

```python
execution_limit = agent_config.max_iterations - 1
```

With a maximum of 10 invocations, normal tool-enabled execution can occupy iterations 1–9, leaving iteration 10 for synthesis if needed. If the model answers naturally earlier, no extra invocation is necessary.

The agent uses three external prompts under `app/prompts/`:

| Prompt | Purpose |
|---|---|
| `pre_synthesis_prompt.txt` | Warn the model on the last tool-enabled turn to prioritize essential work. |
| `synthesis_prompt.txt` | Request a final answer from the information already gathered. |
| `repetition_warning_prompt.txt` | Inform the model on a subsequent tool-enabled turn that repeated operations were blocked. |

Temporary developer messages are appended to a copy of the input list, not permanently inserted into replay history. This avoids accumulating stale per-turn instructions. The shallow copy is sufficient for appending new items without modifying the original list; it would not protect nested objects from mutation.

During synthesis, `LLMRequest` is constructed with an empty tool list. The agent records the termination reason, increments the iteration, invokes the LLM and checks the resulting status and usage. A completed synthesis without tool calls becomes a partial response. A failed or incomplete synthesis remains an execution error.

#### State transitions

```text
EXECUTION ── natural answer ───────────────────→ COMPLETED
    │
    ├── iteration / tool / token threshold ────→ SYNTHESIS
    │                                              │
    │                                     valid answer → PARTIAL
    │                                              │
    └── terminal error / timeout ────────────────→ FAILED
```

`AgentStatus` represents the application-level lifecycle. `AgentTerminationReason` explains the stopping condition. The provider's `llm_status` is separate: a provider response can be completed while the application marks the run partial or rejects it for exceeding a budget.

#### Token reserve

The execution threshold is `max_total_tokens - synthesis_token_budget`. With 100,000 total tokens and a 25,000-token reserve, the threshold is 75,000. Once the accumulated usage reaches that threshold on a tool-requesting turn, the agent attempts synthesis instead of starting another batch.

This mechanism does not estimate the cost of the synthesis input. It cannot guarantee that a final invocation will fit. The actual failure observed during validation is documented in Section 6.

#### Fingerprints and admission

A normalized fingerprint can be built from the tool name and arguments:

```python
arguments = json.loads(tool_call.arguments)
normalized = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
fingerprint = f"{tool_call.name}:{normalized}"
```

The implementation falls back to the raw argument string for malformed JSON; argument validation remains the executor's responsibility. Normalization catches equivalent object-key ordering and whitespace, not semantic equivalence between differently phrased queries or reordered arrays.

`Counter` is a dictionary-like collection from `collections`. Reading an absent key returns zero, making it useful for temporary batch reservations:

```python
admitted_counts: Counter[str] = Counter()

for tool_call in tool_calls:
    fingerprint = ToolUtils.get_tool_fingerprint(tool_call)
    if policy.exceeds_repetition_limit(
        state, fingerprint, admitted_counts[fingerprint]
    ):
        batch.rejected_results[tool_call.call_id] = (
            ToolUtils.build_repetition_result(tool_call)
        )
    else:
        batch.allowed_calls.append(tool_call)
        admitted_counts[fingerprint] += 1
```

This temporary counter matters because multiple identical calls can occur within one response. If the persistent count is two and the maximum is three, only one additional identical call should be admitted, even if several arrive in the same batch. The preparation step does not mutate committed run counters. Rejected calls receive a failed result with their original ID, but do not consume the tool-execution budget.

#### Context replay integrity

The provider's original output items are serialized with `model_dump(mode="json", exclude_unset=True)` and replayed in order. `mode="json"` produces JSON-compatible Python values; it does not produce a JSON string. `exclude_unset=True` avoids adding fields not supplied on the original model. `cast(ResponseInputParam, ...)` informs the type checker and does not perform runtime conversion or validation.

Mapped `ToolCall` objects are internal execution DTOs, not additional provider input items. The original function calls already exist in `output_items`. Encrypted reasoning is preserved as an opaque item rather than interpreted as text.

When a whole batch cannot be admitted because of the global budget, its unresolved output items are not appended to the active history. Otherwise, each replayed function call must receive exactly one corresponding `function_call_output`, including rejected repetitions and expected failures.

### 2.5. Phase 1.2.4 — Bounded concurrent tool execution

#### Tool concurrency capability

Each tool declares whether it supports concurrent execution. The default is conservative: a new tool is exclusive unless explicitly marked safe for concurrency. Search, fetch and calculator opt in; document generation remains exclusive. UUID-based file creation could support independent writes, but exclusive execution was selected to keep the initial side-effect policy straightforward.

Concurrency capability is an application decision, not a model instruction. A model requesting several tools in one response does not itself execute them concurrently. The executor decides how the requested work is scheduled.

#### Grouping consecutive calls

The batch executor groups adjacent calls by their concurrency capability:

```python
for can_overlap, group in groupby(tool_calls, key=self._supports_concurrency):
    calls = list(group)
    if can_overlap:
        # Execute this group concurrently.
        ...
    else:
        # Execute this group sequentially.
        ...
```

`key` is a function passed to `groupby`, not the result of invoking that function. For each tool call, `groupby` invokes the function and uses its returned value as the grouping key. Here that value is a Boolean. `can_overlap` receives that Boolean for the current group, while `group` is an iterator over the consecutive calls with the same key.

Unlike SQL GROUP BY, `itertools.groupby` does not collect every item with the same key across the entire list. Consider this sequence:

```text
search(T), fetch(T), document(F), search(T), calculator(T)

Group 1: True  → search, fetch
Group 2: False → document
Group 3: True  → search, calculator
```

The two True groups remain separate. This preserves the exclusive tool as a barrier. Group iterators share the underlying input iterator, so converting a group to a list before advancing is a useful way to materialize its members for scheduling.

The outer loop processes groups in order. The inner sequential loop or task comprehension processes the members of each group. Unknown tools are treated conservatively by the scheduler and handled by the normal executor validation path.

#### Tasks, await and gather

The following illustrative pattern captures the scheduling and cleanup decisions:

```python
tasks = [
    asyncio.create_task(self._execute_with_semaphore(call, semaphore))
    for call in calls
]

try:
    results = await asyncio.gather(*tasks)
except BaseException:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    raise
```

The comprehension creates one task for each call. `*tasks` unpacks the list into positional arguments for `gather`. Calling `create_task` schedules work; it does not block until the coroutine finishes. The subsequent `await gather(...)` suspends the enclosing coroutine until the group completes or an exception is propagated.

`gather` returns results in the order of its input awaitables, regardless of completion order. If an unexpected exception is propagated, the other tasks are not automatically guaranteed to stop. The explicit cancellation and second gather drain the tasks before the exception is re-raised. Catching `BaseException` here includes `asyncio.CancelledError`; the exception is not swallowed. Expected tool failures are normal `ToolResult` values and do not trigger this cleanup path.

`TaskGroup` is an alternative structured-concurrency abstraction with automatic sibling cancellation and exception groups. We retained `gather` and explicit cleanup to understand the lifecycle directly and preserve the existing result/error contract.

#### Semaphore and backpressure

```python
async def _execute_with_semaphore(self, call, semaphore):
    async with semaphore:
        return await self.tool_executor.execute_tool(call)
```

A semaphore limits how many tasks can enter the protected section simultaneously. With five permits and eight tasks, all eight tasks may be scheduled, but at most five can invoke the executor at once. The remaining three await a permit. When one operation completes, another waiting task can proceed immediately; there is no need to wait for an entire group of five to finish.

The `async with` form acquires and releases the permit even when the protected operation raises or is cancelled. The semaphore bounds active executions, not the number of created tasks. Its scope is per batch, not a global rate limiter across every agent run.

Calls in the same concurrent group must be independently executable. If a fetch needs a URL returned by a search, that dependency is resolved through a later model invocation, not by hoping that scheduling order supplies the missing argument.

#### Reconstructing result order

The agent combines rejected results and actual execution results by their call IDs:

```python
results_by_call_id = batch.rejected_results | {
    result.call_id: result for result in executed_results
}

for tool_call in response.tool_calls:
    result = results_by_call_id[tool_call.call_id]
    state.input_items.append(ToolMappers.map_tool_result(result))
```

The dictionary comprehension creates an index rather than a list. The `|` operator merges dictionaries; on a duplicate key the right-hand value wins. Correctness relies on unique call IDs and disjoint admitted/rejected sets. The final loop restores the original request order independently of execution timing.

This ensures that concurrent execution remains an internal optimization: the provider receives correlated observations in the expected order, including rejections.

### 2.6. Phase 1.2.5 — Agent observability and validation

#### Timing boundaries

All elapsed-time measurements use `perf_counter()` and are expressed in seconds. A monotonic elapsed-time clock is appropriate for duration measurement rather than a calendar clock, which can change during an execution.

| Measurement | Boundary |
|---|---|
| Individual tool `execution_time` | Around the actual tool invocation inside `ToolExecutor`, after lookup, validation and semaphore admission. |
| `llm_execution_time` | Sum of reported logical LLM invocation durations, including normal execution and synthesis. Successful SDK retries are included in the enclosing invocation's elapsed time. |
| `tools_execution_time` | Sum of elapsed wall-clock durations of nonempty admitted tool batches. |
| `total_execution_time` | Overall elapsed duration measured by `Agent.run()`. |
| `overhead_execution_time` | Remaining duration outside measured LLM invocations and tool batches. |

Expected tool failures after invocation starts retain a duration. Rejected calls and calls that fail before invocation, such as invalid arguments, have no execution duration. An empty admitted batch must not add tool batch time.

Batch time includes orchestration within the batch, including scheduling, permit waits, lookup, validation and result handling. Consequently, even one calculator call can have a smaller individual duration than the batch duration. With overlapping network requests the opposite comparison is possible: the sum of individual durations can exceed the batch duration.

```text
T_overhead = T_total - T_LLM - T_tools
```

This is residual agent overhead, not every CPU operation performed by the application. Minor floating-point differences may occur. The categories should sum to the total within numerical tolerance.

#### DTOs and outcome counting

`ToolExecutionMetrics` exposes the call ID, tool name, iteration, success flag, execution status and duration. It does not expose raw tool output, which can be very large for fetched pages.

`ToolExecutionCount` contains successful, failed, rejected and cancelled outcome counts. Its computed total is the sum of these categories. A `register_outcome` operation updates the appropriate counter, and `AgentState.register_tool_execution` coordinates appending the metric with updating its counter.

The tool budget counter and the observability total serve different purposes. Rejections appear in the latter but not the former. Expected failures are still admitted attempts. Cancelled is a supported metric category, but complete cancellation-aware recording is deferred.

The final response includes these main fields:

```text
id, model, status, termination_reason, llm_status, content,
usage, iterations, tool_execution_count, incomplete_reason,
total_execution_time, execution_times, tool_executions
```

The `id` is the final provider response ID. An application-generated execution ID was considered and removed because no persistent record or lifecycle consumer currently needs it.

#### Finalization and logging

Normal completion and forced synthesis return their final LLM response to `Agent.run()`. Timing is finalized before `AgentMappers.build_agent_response` constructs the API DTO. This fixes the earlier possibility of mapping a response before total time and overhead had been assigned.

A final execution summary log records the application status, termination reason, iteration count, tool outcome count and time distribution. Metrics are for the API consumer and local observability; they are not injected into the model's working context.

---

## 3. Technical Decisions

### 3.1. Keep the orchestration loop explicit

LangGraph could represent the execution and synthesis paths with nodes and conditional edges. We deliberately retain a Python loop at Level 1 to learn how these decisions work before introducing a framework. The agent owns orchestration while the policy, executor and mappers isolate narrower responsibilities.

### 3.2. Reserve an invocation rather than merely raising at the limit

A hard iteration stop wastes potentially useful evidence. Reserving one invocation allows a controlled partial answer without permitting additional tool actions. This does not guarantee synthesis under every resource constraint, but it improves behavior when the invocation limit is the stopping condition.

### 3.3. Reject individual repetitions but preserve the batch contract

Rejecting an entire response whenever one call repeats would also discard useful independent calls. We instead return a failed observation for that individual call and admit the others, subject to the global tool budget. For global budget exhaustion we do not execute an arbitrary partial batch.

### 3.4. Use capability-based concurrency with exclusive barriers

A single global gather would be simple but could overlap operations that should remain exclusive. Grouping by consecutive concurrency capability preserves barriers while allowing heterogeneous independent tools to run together. The semaphore prevents unbounded simultaneous provider requests within a batch.

### 3.5. Separate execution metrics from tool observations

Raw results remain useful to the LLM but are not an appropriate public execution trace. A dedicated metrics DTO exposes timing and outcome metadata without returning every extracted webpage or duplicating report content. Complete execution history and durable tracing are future concerns.

### 3.6. Keep persistence and proactive context engineering out of Phase 1.2

The current state is in-memory and request-local. We did not add PostgreSQL, execution sessions, SSE or context summarization simply to complete the observability work. These are separate capabilities with their own design trade-offs. Phase 1.3 will address the demonstrated context growth problem.

---

## 4. Configuration & Parameters

The following values reflect the Phase 1.2 development configuration discussed during implementation. They are not a fresh inspection of the final repository environment.

| Parameter | Development value | Meaning |
|---|---:|---|
| `max_iterations` | 10 | Maximum logical LLM invocations including synthesis. |
| `max_tool_calls` | 20 | Admitted tool-attempt budget. |
| `max_total_tokens` | 100,000 | Accumulated run token budget. |
| `synthesis_token_budget` | 25,000 | Reactive synthesis reserve threshold. |
| `max_identical_tool_calls` | 3 | Maximum admitted identical fingerprints. |
| `max_concurrent_tool_calls` | 5 | Concurrent permits per batch. |
| `timeout_seconds` | 120 | Overall execution deadline in seconds. |
| `OPENAI_TIMEOUT` | 30 s | Provider request timeout from Phase 1.1 configuration. |
| `OPENAI_MAX_RETRIES` | 2 | SDK retry allowance from Phase 1.1 configuration. |
| `OPENAI_MODEL` | `gpt-6-luna` | Model observed in Phase 1.2 test logs. |
| `REASONING_EFFORT` | `medium` | Effort observed in the test logs. |

The iteration-limited manual test used three total invocation slots (two normal turns and one synthesis turn), as evidenced by the execution log. Restore the intended development configuration after restricted-budget tests. The exact final environment settings have not been independently verified here.

### 4.1. Run the application

```powershell
uv sync --locked
uv run python -m uvicorn app.main:app --reload
```

Open [Swagger UI](http://127.0.0.1:8000/docs) and use `POST /agent/run`:

```json
{
  "message": "Research LangChain and LangGraph using official documentation. Search for sources, retrieve relevant pages, and generate a Markdown report with citations. Include the generated filename rather than inventing a download URL."
}
```

The report is stored locally under `app/storage/`. There is no report download endpoint in this phase.

---

## 5. Problems, Solutions & Lessons

### 5.1. Budget exhaustion after model invocation

**Problem.** The previous loop could continue consuming resources without aggregate controls. Even after adding reactive checks, a request can consume more than the remaining budget before the application sees its usage.

**Solution.** Centralize run-level checks, reserve a synthesis turn and enforce the reported budget. Do not claim that the reactive token reserve prevents overspending. Introduce proactive input estimation and context management in Phase 1.3.

**Lesson.** A resource limit enforced after an operation is not equivalent to admission control before it.

### 5.2. Identical calls inside the same batch

**Problem.** Checking only the existing history allows several duplicate calls in one response to individually pass the same repetition threshold.

**Solution.** Use a temporary `Counter` during batch preparation. Include pending admissions in the repetition decision before committing run state.

**Lesson.** Validation of a collection needs to consider interactions between its members, not just independently validate each member against an unchanged baseline.

### 5.3. Concurrent execution and provider context ordering

**Problem.** Concurrent requests can complete in a different order from their original calls. Dropping rejected observations can also leave an incomplete tool-call history.

**Solution.** Preserve original output items, index tool results by call ID and replay exactly one result per original call in request order.

**Lesson.** Execution order and protocol representation order need not be the same.

### 5.4. Cancellation and unexpected task failures

**Problem.** If gather propagates an unexpected exception, sibling tasks may still be running. A run deadline can also interrupt an active batch.

**Solution.** Cancel and drain scheduled tasks before propagating the exception. Use context-managed semaphore acquisition. Expected tool failures remain ordinary values rather than triggering sibling cancellation.

**Lesson.** Starting tasks concurrently creates a responsibility to manage their lifecycle. Cancellation is cooperative and cannot undo completed external side effects. Individual interrupted-batch metrics are still incomplete.

### 5.5. Incorrectly summing tool durations

**Problem.** Summing concurrent tool durations exaggerates the elapsed tool portion of a run. Conversely, measuring only individual tool bodies excludes scheduling and validation.

**Solution.** Keep individual invocation durations and batch wall-clock duration as distinct metrics. Calculate residual agent overhead from the run-level categories.

**Lesson.** Metrics are meaningful only when their measurement boundaries are explicit.

### 5.6. Empty batches and stale tests

**Problem.** Dedicated observability tests discovered that a fully rejected batch still added elapsed time to the tool execution category, despite invoking no tools. Two existing assertions also reflected the old response contract and failure timing behavior.

**Solution.** Skip tool batch timing for empty admitted batches while preserving rejected observations and model feedback. Update stale assertions only after confirming the new intended behavior.

**Lesson.** Testing a metric requires checking what it excludes as well as what it counts.

### 5.7. Response finalization order

**Problem.** Building `AgentResponse` before the run's timing finalization could produce incomplete total-time or overhead fields.

**Solution.** Return the final LLM response internally, finalize run timing, and then invoke the response mapper.

**Lesson.** A response DTO is a snapshot of state; all required state must be finalized before that snapshot is constructed.

---

## 6. Validation

### 6.1. Automated checks

The final dedicated testing report recorded 159 passing tests and zero failures, without live OpenAI or Tavily requests. Two existing assertions were updated and six dedicated test cases were added. An existing fully rejected batch test was extended and exposed the empty-batch timing bug, which was corrected.

Controlled clocks and mocked providers verified timing accumulation, inclusion of synthesis, batch wall-clock measurements, exclusion of semaphore waiting from individual duration, outcome counters, run isolation and response serialization. The API returns ordered metrics without raw tool results.

| Check | Reported result |
|---|---|
| pytest | 159 passed, 0 failed |
| Ruff lint | Passed |
| mypy | Passed |
| `git diff --check` | Passed |
| Ruff format | 50 files flagged; existing indentation preserved |

```powershell
uv run python -m pytest
uv run ruff check .
uv run ruff format --check .
uv run python -m mypy
git diff --check
```

Python module invocation was used for pytest and mypy because Windows Application Control blocked their standalone launchers. These results are from the development handoff; tests were not rerun for this document.

### 6.2. Manual checks — December 9, 2026

| Scenario | Iterations | Tools | Total tokens | Elapsed | Result |
|---|---:|---:|---:|---:|---|
| Direct answer | — | — | — | — | Earlier progress assumed successful; final response not supplied here. |
| Calculator | 2 | 1 | 1,293 | 4.373 s | Completed |
| Three web searches | 2 | 3 | 7,341 | 7.038 s | Completed |
| Complete research | 4 | 10 | 52,995 | 24.950 s | Completed; invalid report link |
| Token-limited research | 5 | 20 | 128,124 | ~80.14 s | HTTP 422 after synthesis |
| Iteration-limited research | 3 | 12 | 42,808 | 37.675 s | HTTP 200, partial |

The failed token-limited run and its successful iteration-limited follow-up are retained as separate cases. The results are from supplied Swagger responses and logs, not independently repeated benchmarks.

### 6.3. Calculator: individual versus batch timing

The request evaluated `(1250 * 1.21) / 7.5`, returning approximately 201.67.

| Metric | Measured duration |
|---|---:|
| Individual calculator | 0.0852 ms |
| Tool batch | 0.5420 ms |
| Difference | 0.4568 ms |
| LLM invocations | 4.369129 s |
| Agent overhead | 3.0339 ms |
| Total | 4.372705 s |

The difference is batch infrastructure, not an inconsistency in the metrics. The individual contributions of scheduling, validation and result mapping were not measured separately. The timing distribution sums to the reported total.

### 6.4. Concurrent search: measured overlap

Three independent `web_search` calls were requested in iteration 1.

| Call | Individual duration |
|---|---:|
| Search 1 | 0.859608 s |
| Search 2 | 2.267897 s |
| Search 3 | 1.252754 s |
| Sum | 4.380259 s |
| Measured batch | 2.268930 s |

The batch took only 1.033 ms more than the slowest individual call. This demonstrates overlap and is consistent with the concurrency implementation.

Using the sum as an estimated sequential baseline gives a 1.93× tool-stage speedup and approximately 48.2% less tool-stage latency. This is not an independently measured sequential benchmark. Network response times could differ under sequential scheduling, and the speedup does not apply to the entire agent run.

### 6.5. Complete autonomous research workflow

The model selected three searches in iteration 1, six page fetches in iteration 2, one document-generation call in iteration 3 and a final answer in iteration 4. The sequence was not hardcoded.

| Metric | Observed value |
|---|---:|
| Total time | 24.949841 s |
| LLM time | 21.311349 s |
| Tool batch time | 3.632862 s |
| Residual agent overhead | 5.6302 ms |
| Sum of individual tool durations | 7.277599 s |
| Estimated tool-stage speedup | 2.00× |
| Input tokens | 50,377 |
| Cached input tokens | 26,318 |
| Output tokens | 2,618 |
| Reasoning tokens (subset of output) | 126 |
| Total tokens | 52,995 |

Approximately 95.1% of reported token volume was input. Cached tokens accounted for 52.2% of reported input. Caching can reduce billing or latency, depending on provider behavior, but cached tokens remain part of the usage total. This run does not establish exact monetary cost or isolate the causes of model latency.

The tool reported successful document creation, but the final model answer produced an invalid `https://` report link. The actual Markdown body and file existence were not independently inspected for this test. The report should be identified by its returned filename or metadata until an HTTP download mechanism exists. Successful execution alone does not validate report quality or citations.

### 6.6. Bounded concurrency: semaphore permit reuse

During the larger research test, five search executions started between `19:06:59.178` and `19:06:59.180`. At `19:06:59.969`, a search finished and a sixth started immediately.

```text
Five active searches → one completes → sixth search starts
```

The page-fetch batch showed the same behavior: five initial executions, followed by new starts as previous operations completed. This is direct runtime evidence of bounded concurrency and permit reuse. Exact individual start-to-finish pairings cannot be recovered because those log messages omit call IDs.

### 6.7. Token-limited synthesis: a known architectural limitation

| Invocation | Reported tokens | Accumulated tokens |
|---|---:|---:|
| Iteration 1 | 836 | 836 |
| Iteration 2 | 9,821 | 10,657 |
| Iteration 3 | 31,700 | 42,357 |
| Iteration 4 | 41,166 | 83,523 |
| Synthesis | 44,601 | 128,124 |

The logs show transition to synthesis with reason `token_limit`. Assuming the established 100,000-token maximum and 25,000-token reserve, the execution threshold was 75,000 tokens. By the time the threshold was detected, only 16,477 tokens remained. Synthesis then consumed 44,601 tokens.

The provider completed the synthesis, but the application returned HTTP 422. The behavior is consistent with the post-invocation token-budget check; the exact exception body was not provided. The observed synthesis duration was 60.29 seconds, including an SDK retry. The retry reason was not explicitly logged, so a provider timeout is plausible but not confirmed.

This case is not a passing graceful partial-response test. It demonstrates that a reserved iteration and a reactive token threshold do not guarantee an affordable synthesis request. Increasing the reserve alone would not resolve unbounded context growth.

### 6.8. Iteration-limited synthesis: successful controlled termination

A follow-up test used two tool-enabled iterations and one reserved synthesis invocation.

| Stage | Work | Tokens | LLM duration |
|---|---|---:|---:|
| Iteration 1 | Four web searches | 784 | 3.32 s |
| Iteration 2 | Eight web fetches | 8,673 | 3.41 s |
| Iteration 3 | Synthesis without further tools | 33,351 | 29.22 s |
| Total | 12 successful tools | 42,808 | 35.945 s (unrounded accumulated log) |

The final summary recorded:

```text
status=partial | reason=iteration_limit | iterations=3 | tools=12
 total_time=37.675s | llm_time=35.945s | tools_time=1.724s
 overhead_time=0.005s
HTTP 200 OK
```

The time categories differ from the displayed total by one millisecond due to independent rounding. Synthesis accounted for approximately 77.6% of elapsed time. This test confirms the controlled transition and summary logging, although the final answer body was not supplied for a quality review.

---

## 7. Interview Preparation

### Q1. Why separate AgentConfig, AgentState and AgentExecutionPolicy?

Configuration declares constraints, state records a particular execution, and policy evaluates whether that execution satisfies the constraints. The agent coordinates the result. Separating them makes policy testing easier and avoids mixing mutable run data with reusable dependencies.

### Q2. Why do we need both iteration and tool-call limits?

A single LLM invocation can request many tools. An iteration cap alone therefore cannot bound the number of external actions. Likewise, a tool cap cannot bound repeated model invocations with no tool execution.

### Q3. What is the difference between natural completion and graceful synthesis?

Natural completion occurs when the model returns an answer without requesting more tools. Graceful synthesis is initiated by the application when execution reaches a stopping threshold. It disables tools and uses a reserved invocation to answer from existing observations.

### Q4. Why is the current token budget reactive?

The agent checks actual usage returned by the provider after generation. It cannot know from the remaining budget alone how expensive the next input and output will be. Proactive budgeting requires an input estimate, output allocation and potentially context compression before the request.

### Q5. What does asyncio.create_task do that await alone does not?

It schedules a coroutine as an independent task so multiple operations can progress cooperatively. Awaiting each coroutine directly in a sequential loop waits for that operation before starting the next. Gather awaits the scheduled group and returns results in input order.

### Q6. What does a semaphore actually limit?

The number of tasks simultaneously inside its protected section. It does not limit the total number of tasks created. Waiting tasks can acquire a released permit immediately, which improves utilization without permitting unlimited simultaneous tool requests.

### Q7. Why use groupby instead of separating every concurrent tool into one list?

Grouping consecutive calls preserves exclusive operations as barriers. Globally collecting all concurrent-safe calls would move operations across exclusive calls and change the execution order. The key function classifies each call by concurrency capability.

### Q8. What happens when one concurrent tool fails?

Expected tool failures are returned as structured observations and do not stop siblings. Unexpected exceptions trigger explicit task cancellation and cleanup, then propagate. Completed external side effects are not rolled back automatically.

### Q9. How do you identify repeated tool calls?

Combine the tool name with normalized JSON arguments and track the fingerprint within the run. Temporary batch reservations prevent several identical calls in a single model response from bypassing the threshold. This detects exact normalized repetition, not semantic duplication.

### Q10. Why can summed individual tool durations exceed total tool time?

Individual durations measure each invocation separately. Concurrent operations overlap, so their sum double-counts periods where multiple tools were active. The run-level tool time measures the elapsed batch wall time instead.

### Q11. Why preserve provider output items instead of only text and internal DTOs?

Function calls and their corresponding results must be correlated by call ID. The original output also contains provider-specific items such as encrypted reasoning. Flattening everything into text or replaying only internal DTOs loses protocol information required for continuity.

### Q12. Does a successful execution trace prove the research is correct?

No. It proves that the recorded operations completed according to the execution contract. Citation accuracy, factual grounding, coverage and document usability require separate quality checks.

---

## Phase 1.2 — Final Status

| Subphase | Status |
|---|---|
| 1.2.1 — Agent Configuration & State | Complete |
| 1.2.2 — Execution Limits & Resource Control | Complete |
| 1.2.3 — Graceful Synthesis & Loop Protection | Complete, reactive token limitation documented |
| 1.2.4 — Parallel Tool Execution | Complete (bounded asynchronous concurrency) |
| 1.2.5 — Agent Observability & Validation | Complete, incomplete failure tracing documented |

Phase 1.2 advances the Phase 1.1 tool-using agent into a configurable, bounded, concurrent and observable execution loop. It retains direct Python orchestration without adopting LangGraph prematurely.

**Known limitations**

- Input history grows across invocations; no local token estimator, pruning or research summarization is implemented yet.
- Reactive token enforcement cannot prevent an invocation from exceeding the remaining cumulative budget, including during synthesis.
- There is no separately guaranteed time reserve for synthesis.
- Interrupted batches may lose individual timing measurements and attempt records; failed LLM calls may not contribute duration to accumulated metrics.
- The cancellation counter exists, but complete cancellation-aware tracing and terminal failed-run metrics are deferred.
- Semaphore limits apply per batch, not globally across requests. Tool side effects cannot automatically be rolled back.
- Local document generation has no download route, and the model can invent invalid links. Artifact contents and citations are not independently validated by the execution layer.
- No persistent execution identity, history, research sessions, SSE events or external observability integrations exist in this phase.
- Ruff formatting flags 50 files, while lint and typing checks pass.

**Next phase** · Phase 1.3 — Agent State & Memory. Introduce local token estimation, proactive budgeting, dynamic working context and research summaries, then persistent execution history and research continuity. MCP follows in Phase 1.4; LangGraph remains a Level 2 concern.

**Documentation basis.** This document follows Phase 1.1's educational structure and uses the Phase 1.2 development discussion, intermediate code snapshots, final test handoff and supplied manual responses/logs. Code fragments are explanatory, not a verbatim listing of the final checkout. The latest repository, exact environment settings, generated report contents and final synthesis answer were not independently inspected. Repository changes, README updates and merge operations are outside this documentation task.
