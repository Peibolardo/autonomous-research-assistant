# Python & Agent Engineering — Developer Reference

**For Pablo · Autonomous Research Assistant (ARA)**

A living reference for reading and revisiting ARA’s agent loop, tool scheduling, and metrics. The ARA behavior described here comes from the Phase 1.2 conversation and its shared code. Code snippets and worked timings are illustrative and were not independently tested. ARA excerpts use names from the discussion and assume the surrounding project types and imports.

## Quick index

| If you’re looking for… | Go to |
| --- | --- |
| `value if condition else other`, empty collections, `None` | [Conditional expressions and truthiness](#conditional-expressions-and-truthiness) |
| The loop inside brackets, `append`, `extend` | [List comprehensions and list updates](#list-comprehensions-and-list-updates) |
| `model_dump`, `exclude_unset`, JSON text, `cast` | [Pydantic serialization and typed context replay](#pydantic-serialization-and-typed-context-replay) |
| `{result.call_id: result for ...}`, dictionary union, duplicate keys | [Dictionary comprehensions and result ordering](#dictionary-comprehensions-and-result-ordering) |
| `Counter`, repeated calls, same-batch reservations | [Fingerprints and temporary reservations](#fingerprints-and-temporary-reservations) |
| `groupby`, `key=`, `can_overlap`, exclusive tools | [Consecutive groups and the key callback](#consecutive-groups-and-the-key-callback) |
| `async def`, `await`, `create_task`, semaphore permits | [Coroutines, tasks, and semaphores](#coroutines-tasks-and-semaphores) |
| `gather(*tasks)`, result order, `BaseException`, cancellation, `TaskGroup` | [Gather, cancellation, and TaskGroup](#gather-cancellation-and-taskgroup) |
| `asyncio.timeout`, `expired()`, provider versus agent deadlines | [Agent deadlines](#agent-deadlines) |
| `perf_counter`, batch wall time, queue wait, synthesis | [Timing boundaries](#timing-boundaries) |
| `tool_calls_count`, outcome totals, `default_factory`, `computed_field` | [Budget, outcomes, and Pydantic state](#budget-outcomes-and-pydantic-state) |
| Follow one response through the whole loop | [Worked ARA batch](#worked-ara-batch) |

## Conditional expressions and truthiness

```python
batch_start = perf_counter() if batch.allowed_calls else None
```

Read it as “take a clock reading if the batch has admitted calls, otherwise store `None`.” Python evaluates the condition first and evaluates only the selected branch. The expanded form is:

```python
if batch.allowed_calls:
    batch_start = perf_counter()
else:
    batch_start = None
```

Python tests the **truthiness** of the list. Empty lists, dictionaries, and strings are false in a condition, as are `None` and numeric zero. A nonempty list is true even if its only element is false, as in `[False]`. For a list, `if batch.allowed_calls:` has the same effect as `if len(batch.allowed_calls) > 0:`.

Java’s conditional operator puts the condition first. With an explicit boxed type, the Java analogy is `Long batchStart = !allowedCalls.isEmpty() ? System.nanoTime() : null;`. Java’s clock returns nanoseconds. Python’s `perf_counter()` returns seconds.

A fully rejected ARA batch still has rejection results to send back to the model. Skipping the clock reading keeps the empty execution path out of tool time. When the reading serves as a sentinel, check `batch_start is not None` so a valid reading of `0.0` still counts. [Python conditional expressions](https://docs.python.org/3/reference/expressions.html#conditional-expressions) · [Truth-value testing](https://docs.python.org/3/library/stdtypes.html#truth-value-testing)

## List comprehensions and list updates

ARA turns each provider output item into a request dictionary for replay:

```python
output_items = [
    item.model_dump(mode="json", exclude_unset=True)
    for item in response.output_items
]
```

Read the `for` clause first to find the input, then the expression before it to find what each iteration produces. A list comprehension collects those values in iteration order. In Java, a similar transformation uses `items.stream().map(...).toList()`. The Python loop underneath is:

```python
output_items = []
for item in response.output_items:
    mapped_item = item.model_dump(mode="json", exclude_unset=True)
    output_items.append(mapped_item)
```

A trailing `if` filters inputs. With `numbers = [1, 2, 3, 4]`, `[n ** 2 for n in numbers]` gives `[1, 4, 9, 16]`, while `[n ** 2 for n in numbers if n % 2 == 0]` gives `[4, 16]`.

| Starting with `items = ["prompt"]` | Result |
| --- | --- |
| `items.append(["reasoning", "function call"])` | `["prompt", ["reasoning", "function call"]]` |
| `items.extend(["reasoning", "function call"])` | `["prompt", "reasoning", "function call"]` |
| `items.append("tool result")` | `["prompt", "tool result"]` |

Both methods mutate the list and return `None`. `append` adds one object. `extend` consumes an iterable and adds its elements, much like Java’s `addAll` for a collection. Extending with a string adds characters. Extending with a dictionary adds keys. ARA extends the context with the list of provider items and appends each mapped tool result individually. [Python list methods and comprehensions](https://docs.python.org/3/tutorial/datastructures.html)

## Pydantic serialization and typed context replay

For the ordinary Pydantic model objects used here, `model_dump()` produces a Python dictionary. `mode="json"` converts values such as dates and tuples to JSON-compatible forms while keeping the result as Python data. `model_dump_json()` returns encoded JSON text as a `str`.

```python
from datetime import date

from pydantic import BaseModel

class OutputItem(BaseModel):
    day: date
    note: str | None = None

item = OutputItem(day=date(2026, 12, 9))
item.model_dump()                               # {"day": date(2026, 12, 9), "note": None}
item.model_dump(mode="json", exclude_unset=True)  # {"day": "2026-12-09"}
item.model_dump_json(exclude_unset=True)          # '{"day":"2026-12-09"}'

explicit_none = OutputItem(day=date(2026, 12, 9), note=None)
explicit_none.model_dump(mode="json", exclude_unset=True)
# {"day": "2026-12-09", "note": None}
```

`exclude_unset=True` uses Pydantic’s field-set tracking. An explicitly supplied value stays even if it equals the default, as `note=None` does above. `exclude_none` and `exclude_defaults` apply different filters.

```python
from typing import cast

state.input_items.extend(cast(ResponseInputParam, output_items))
```

`cast` tells the static type checker how to treat the value. At runtime it returns the same object unchanged and performs no shape validation or conversion. A Java reference cast can fail a runtime type check. This Python cast places responsibility for the shape on the caller.

In ARA, `response.output_items` carries the original provider items, including function calls, reasoning items, and other output items. The loop replays those as structured request dictionaries. `response.tool_calls` carries ARA’s internal execution DTOs. That list drives execution and later result ordering. The replay already preserves the original function calls, so each mapped result can refer back to its call ID. [Pydantic serialization](https://docs.pydantic.dev/latest/concepts/serialization/) · [Python typing.cast](https://docs.python.org/3/library/typing.html#typing.cast)

## Dictionary comprehensions and result ordering

```python
results_by_call_id = batch.rejected_results | {
    result.call_id: result for result in executed_results
}
```

The comprehension builds a lookup from call ID to result object, like a Java `Map<String, ToolResult>`. A later element with the same key replaces the earlier value. Dictionary union (`|`, Python 3.9+) makes a new, shallow dictionary. For a key present on both sides, the right side wins. For example, `{"a": 1} | {"a": 2}` gives `{"a": 2}`. Both input dictionaries keep their original entries, and the result shares references to the original values. `|=` updates the left dictionary in place.

```python
executed_by_id = {}
for result in executed_results:
    executed_by_id[result.call_id] = result

results_by_call_id = batch.rejected_results.copy()
results_by_call_id.update(executed_by_id)
```

The same expansion in Java is a map copy followed by `putAll`. In ARA, rejected and admitted calls are expected to have disjoint IDs. A collision would silently overwrite a result, so unique call IDs and complete result coverage matter.

The merged dictionary supplies **lookup by ID**. The original `response.tool_calls` list supplies **request order**. Even if the merge inserts a rejection first, the loop can append its output in the middle:

```python
for tool_call in response.tool_calls:
    result = results_by_call_id[tool_call.call_id]
    state.input_items.append(ToolMappers.map_tool_result(result))
```

If the model requests `A, B, C`, `B` is rejected, and `C` finishes before `A`, the next request still contains tool outputs for `A, B, C` in that order. [Python dictionary operations](https://docs.python.org/3/library/stdtypes.html#mapping-types-dict)

## Fingerprints and temporary reservations

A **call ID** identifies one model request and links it to its result. A **fingerprint** identifies calls considered equivalent by repetition policy. For example, two `web_search` calls with the same normalized arguments can have different IDs and the same fingerprint. ARA gets the fingerprint through `ToolUtils.get_tool_fingerprint(tool_call)`. The tool name and arguments are the inputs to equivalence. The particular normalization belongs to the project’s helper.

`Counter` is a dictionary-like count of hashable keys. Looking up an absent key with square brackets gives zero. This makes `admitted_counts[fingerprint] += 1` work on first use without initialization. In Java, the corresponding operations could be `getOrDefault(key, 0)` and `merge(key, 1, Integer::sum)`.

ARA’s preparation loop uses two sources of counts. The run state knows about previously registered calls. The local `Counter` knows about calls already admitted in the batch being prepared:

```python
from collections import Counter

admitted_counts: Counter[str] = Counter()

for tool_call in tool_calls:
    fingerprint = ToolUtils.get_tool_fingerprint(tool_call)
    if self.execution_policy.exceeds_repetition_limit(
        state, fingerprint, admitted_counts[fingerprint]
    ):
        batch.rejected_results[tool_call.call_id] = (
            ToolUtils.build_repetition_result(tool_call)
        )
    else:
        batch.allowed_calls.append(tool_call)
        admitted_counts[fingerprint] += 1
```

Suppose policy allows at most two admitted attempts for one fingerprint, and the run already registered one. The first matching call sees `1 + 0` prior attempts, gets admitted, and reserves one slot. The next matching call sees `1 + 1` and is rejected. Without the reservation, both calls would see only the earlier run history and be admitted.

ARA checks the remaining run-wide tool-call budget after applying repetition rules. If the admitted batch would exceed that budget, it takes the synthesis path as a whole. The local reservations expire with preparation. In the reviewed flow, persistent run history and the budget count update after the executor returns the batch results. [Python collections.Counter](https://docs.python.org/3/library/collections.html#collections.Counter)

## Consecutive groups and the key callback

```python
from itertools import groupby

for can_overlap, calls in groupby(
    tool_calls,
    key=self._supports_concurrency,
):
    ...
```

`key=self._supports_concurrency` passes a bound method for `groupby` to call with each input. A Java method reference such as `this::supportsConcurrency` expresses the same idea. With parentheses, `self._supports_concurrency()` would attempt an immediate call without the tool argument.

The callback reads the tool’s registry metadata and returns a Boolean. In the discussed executor, an unknown tool gets a `False` key and is left to the individual executor to handle. `can_overlap` is the key for the current group, and `calls` is its iterator. Consume it before advancing the outer loop, or materialize it with `list(calls)` if it needs to live longer. The group iterator and outer iterator share the input.

| Admitted calls in order | Consecutive group |
| --- | --- |
| Search 1, Fetch 1 | `True`. Schedule together with the semaphore. |
| Document generation, Document export | `False`. Await each call sequentially. |
| Search 2 | `True`. Start after the two exclusive calls finish. |

`groupby` starts a new group when the key changes. Sorting by the Boolean would move calls across exclusive operations and change scheduling. A Java `Collectors.groupingBy` across the whole input would also combine the two `True` runs.

The expanded control flow uses a buffer for compatible calls. Here `run_concurrent_group` stands for the task scheduling and cleanup shown below.

```python
pending_calls = []
for call in tool_calls:
    if self._supports_concurrency(call):
        pending_calls.append(call)
    else:
        if pending_calls:
            results.extend(await run_concurrent_group(pending_calls))
            pending_calls.clear()
        results.append(await self.tool_executor.execute_tool(call))

if pending_calls:
    results.extend(await run_concurrent_group(pending_calls))
```

[Python itertools.groupby](https://docs.python.org/3/library/itertools.html#itertools.groupby)

## Coroutines, tasks, and semaphores

Calling an `async def` function gives you a **coroutine object**. `await coroutine` runs it as part of the current task. `asyncio.create_task(coroutine)` schedules it on the running event loop and gives you a **Task** that you can await, inspect, or cancel. Scheduling the whole group before awaiting its results gives multiple operations a chance to progress while others wait for I/O.

```python
# Sequential. Each call finishes before the next iteration starts.
for call in calls:
    results.append(await self.tool_executor.execute_tool(call))

# Concurrent within one compatible group. Schedule first, then wait.
tasks = []
for call in calls:
    coroutine = self._execute_with_semaphore(call, semaphore)
    tasks.append(asyncio.create_task(coroutine))
results.extend(await asyncio.gather(*tasks))
```

ARA uses one `asyncio.Semaphore(max_concurrent_calls)` per batch. With five scheduled tasks and two permits, up to two can hold permits at a time. When one releases its permit, a waiting task can enter. This lets a free slot be reused without waiting for a fixed group of two calls to finish. The semaphore limits entry to the protected section. `create_task` handles scheduling.

```python
async def _execute_with_semaphore(self, call, semaphore):
    async with semaphore:
        return await self.tool_executor.execute_tool(call)
```

The context manager is equivalent in intent to `await semaphore.acquire()` followed by `try: ... finally: semaphore.release()`. Release happens on exit after acquisition, including exceptions and cancellation. A task cancelled while it is still waiting has no permit to release. Java’s `Semaphore` also models permits, but `asyncio.Semaphore` suspends the waiting task on the event loop.

Both the limit and the exclusivity of a tool apply **within one batch**. Separate requests can run their own batches concurrently. Async scheduling overlaps cooperative I/O waits. Synchronous blocking calls can stall the event loop, and `create_task` offers no CPU parallelism. [Python coroutines and tasks](https://docs.python.org/3/library/asyncio-task.html) · [Asyncio semaphores](https://docs.python.org/3/library/asyncio-sync.html#asyncio.Semaphore)

## Gather, cancellation, and TaskGroup

In `await asyncio.gather(*tasks)`, `*` unpacks the task list into separate arguments. On normal completion, `gather` returns values in argument order. If tasks `A, B, C` finish `B, C, A`, the resulting list still reads `A, B, C`.

| Event | Behavior |
| --- | --- |
| Expected tool failure returns a failed `ToolResult` | The task returned normally. The group can finish and include that outcome. |
| A child raises an unexpected exception | Default `gather` propagates the first exception it observes. Remaining children can keep running unless the caller cleans them up. |
| A child is cancelled | Default `gather` raises `CancelledError` to the waiter. The cancellation of that child leaves siblings running unless caller cleanup intervenes. |
| The pending `gather` itself is cancelled, including when its parent is cancelled while awaiting it | It requests cancellation of its unfinished children. |
| `gather(..., return_exceptions=True)` | Child exceptions and cancellations are collected as values. Cancellation of the gather operation itself can still propagate. |

ARA’s explicit cleanup is represented by this expanded concurrent-group pattern:

```python
try:
    group_results = await asyncio.gather(*tasks)
except BaseException:
    for task in tasks:
        if not task.done():
            task.cancel()

    await asyncio.gather(*tasks, return_exceptions=True)
    raise

results.extend(group_results)
```

`asyncio.CancelledError` inherits from `BaseException`. Catching only `Exception` would miss it. This broad handler has a narrow purpose: request cancellation, await the children’s cleanup, then re-raise the original exception. On a normal cleanup path the second `gather` drains the children without replacing the original failure with a child exception. A further cancellation can interrupt that wait. Cancellation is cooperative. A task typically receives it at a suspension point, and external requests or side effects that already happened stay happened. Later execution groups are skipped when the batch exits with an exception.

`asyncio.TaskGroup` (Python 3.11+) is an alternative with structured concurrency. The context owns the child tasks, cancels remaining children on a non-cancellation failure, and waits for them during exit:

```python
async with asyncio.TaskGroup() as task_group:
    tasks = [
        task_group.create_task(self._execute_with_semaphore(call, semaphore))
        for call in calls
    ]

results.extend(task.result() for task in tasks)
```

Keeping the task list preserves input order on normal exit. An independently cancelled child can still raise `CancelledError` when its `result()` is read. Non-cancellation failures from the group are generally raised as an `ExceptionGroup` or `BaseExceptionGroup`, with special treatment for `KeyboardInterrupt` and `SystemExit`. Changing from ARA’s reviewed `gather` pattern to `TaskGroup` therefore changes the exception contract. The semaphore remains responsible for the concurrency limit. [Python gather and TaskGroup](https://docs.python.org/3/library/asyncio-task.html#running-tasks-concurrently) · [TaskGroup exception behavior](https://docs.python.org/3/library/asyncio-task.html#task-groups)

## Agent deadlines

`asyncio.timeout(seconds)` (Python 3.11+) places a time limit on a block of awaits. When the deadline is reached, it cancels the **current task**. As the context exits, it turns the cancellation it initiated into `TimeoutError` in the usual deadline path. Put that handler outside the `async with`. The block may take longer to unwind if cleanup is still running.

A dependency can also raise `TimeoutError` before ARA’s deadline. Keep the timeout object and use `expired()` to check whether the outer deadline was exceeded before assigning ARA’s global timeout status:

```python
timeout = asyncio.timeout(self.agent_config.timeout_seconds)

try:
    async with timeout:
        return await self._execute_loop(state)
except TimeoutError as exc:
    if not timeout.expired():
        raise

    state.status = AgentStatus.FAILED
    state.termination_reason = AgentTerminationReason.TIMEOUT
    raise AgentTimeoutError("Agent execution timed out.") from exc
```

For example, a provider timing out after 3 seconds of a 30-second agent run normally leaves `expired()` false and propagates the provider error. If the agent’s 30-second deadline expires while it awaits a concurrent batch, cancellation reaches the batch cleanup before the outer handler classifies the run. `expired()` reports the deadline state. It cannot identify the original source of every exception when deadlines race. [Python asyncio timeouts](https://docs.python.org/3/library/asyncio-task.html#timeouts)

## Timing boundaries

`time.perf_counter()` is a high-resolution monotonic clock for measuring elapsed time. Subtract two readings from the same clock to get seconds. Its reference point is arbitrary. Like Java’s `System.nanoTime()`, use differences for durations.

| ARA measurement | Boundary and interpretation |
| --- | --- |
| Run elapsed time | Run start to timing finalization. Includes awaited I/O and work between calls. |
| LLM time | Accumulated recorded LLM invocations, including final synthesis. Timing for failed LLM calls was deferred in the reported implementation. |
| Batch wall time | Elapsed time around execution of a batch with admitted calls. Includes scheduler and semaphore waits inside the batch and any sequential exclusive calls. Fully rejected batches contribute zero tool time. |
| Individual tool duration | Starts around the concrete tool invocation, after permit acquisition where applicable and after validation. Includes expected failures after invocation starts. Rejections and validation failures have no tool invocation duration. |
| Overhead | The residual after subtracting recorded LLM and batch intervals from elapsed run time. Includes orchestration outside those measured intervals, such as preparation and result mapping. |

For a normal-return timing path, the conditional timer looks like this:

```python
batch_start = perf_counter() if batch.allowed_calls else None
executed_results = await self.tool_batch_executor.execute_batch(
    batch.allowed_calls,
    self.agent_config.max_concurrent_tool_calls,
)
if batch_start is not None:
    batch_elapsed = perf_counter() - batch_start
    # Add batch_elapsed to the run's cumulative tool-batch time.
```

A worked schedule shows what each number measures. With two permits and three compatible calls, suppose A runs from 0 to 4 s, B from 0 to 2 s, and C waits until B finishes and runs from 2 to 5 s. A, B, and C have durations of 4, 2, and 3 s. Their durations sum to **9 s** and the batch consumes **5 s** of elapsed run time. C’s duration excludes its 2 s permit wait. Batch wall time includes the interval during which C was waiting because the batch was still active. If the group also has a trailing 1 s exclusive operation, batch wall time is about 6 s, before scheduling overhead.

Overlapping tool durations represent time spent across operations. Add **batch wall times** to measure the run’s tool stage. In a simple run with 2.5 s of recorded LLM work, 5 s in the tool stage, and 0.5 s of residual overhead, total elapsed time is about 8 s. [Python time.perf_counter](https://docs.python.org/3/library/time.html#time.perf_counter)

## Budget, outcomes, and Pydantic state

| State field | Question it answers |
| --- | --- |
| `tool_calls_count` | How much of the run’s execution budget has been consumed? In the reviewed path it increases by the number of executor results returned from the admitted batch. |
| `tool_execution_count` | How many recorded outcomes were successful, failed, rejected, or cancelled? |
| `tool_execution_count.total_tools` | How many outcomes are represented across those four categories? |

Suppose the model asks for six calls. Two are rejected. Of the four admitted, three succeed and one fails validation. The budget increases by four and the outcome total increases by six. The validation failure consumes budget in this path because the executor returns a failed outcome for an admitted call, even though its concrete tool never started. For ordinary completed batches, `successful_tools + failed_tools` can match the budget count. Under cancellation, scheduled calls, calls waiting for a permit, and calls that started can require different accounting.

`default_factory` supplies a callable for Pydantic to invoke when a field is omitted. For a list, dictionary, or nested state model, that gives each run its own default instance. With `Field(default_factory=perf_counter)`, the timestamp is created when the default is needed. Writing `perf_counter()` as a class-level default would evaluate it when the class is defined.

```python
from time import perf_counter

from pydantic import BaseModel, Field, computed_field

class ToolExecutionCount(BaseModel):
    successful_tools: int = Field(default=0, ge=0)
    failed_tools: int = Field(default=0, ge=0)
    rejected_tools: int = Field(default=0, ge=0)
    cancelled_tools: int = Field(default=0, ge=0)

    @computed_field
    @property
    def total_tools(self) -> int:
        return (
            self.successful_tools
            + self.failed_tools
            + self.rejected_tools
            + self.cancelled_tools
        )

class ExampleRunState(BaseModel):
    tool_calls_count: int = 0
    tool_execution_count: ToolExecutionCount = Field(
        default_factory=ToolExecutionCount
    )
    tool_call_history: dict[str, int] = Field(default_factory=dict)
    input_items: list[dict] = Field(default_factory=list)
    started_at: float = Field(default_factory=perf_counter)
```

The computed property is analogous to a Java `getTotalTools()` method that sums the fields on demand. Pydantic includes it in normal serialization. With a plain `@property`, attribute access still works, but Pydantic does not automatically serialize it as a field. Computing the total keeps it synchronized without another mutable counter. [Pydantic field defaults and computed fields](https://docs.pydantic.dev/latest/concepts/fields/)

**ARA caveat.** Interrupted-batch metrics and cancellation tracing were deferred. An interrupted batch can have tools that started, finished, or waited for permits before the batch failed to return. Post-batch registration misses outcomes from that batch, so a zero `cancelled_tools` count alone says little about what happened. Failed LLM timing and structured terminal failure records were also deferred. The reported API returns ordered per-tool metrics without the raw tool output payloads.

## Worked ARA batch

Assume one earlier search for `"Python asyncio"` has already been registered. The example allows two admitted attempts per fingerprint, has enough run budget for the admitted calls, and uses two semaphore permits.

| Request order | Model call | Admission and execution |
| --- | --- | --- |
| `call_001` | Search for `"Python asyncio"` | Admitted. Reserves the remaining repetition slot and runs for 4 s. |
| `call_002` | Search for `"Python asyncio"` again | Rejected. The earlier attempt plus the current reservation exhaust its repetition allowance. |
| `call_003` | Fetch an article | Admitted. Runs for 2 s alongside `call_001`. Finishes first. |
| `call_004` | Generate a document | Admitted. Exclusive within the batch. Runs for 1 s after both earlier tools finish. |
| `call_005` | Search for `"Pydantic serialization"` | Admitted. A different fingerprint. Runs for 1 s after the exclusive call. |

1. **Prepare the batch.** Four calls are admitted and checked against the remaining global budget. The rejection is already a result keyed by `call_002`.
2. **Replay the provider response.** Serialize the original output items and extend `state.input_items` so the model can later match every result to its own call.
3. **Execute the admitted calls.** The consecutive groups are `[001, 003]`, `[004]`, and `[005]`. The first group completes in about 4 s and `gather` returns `001, 003`. The two later groups take 1 s each. The batch takes about 6 s, while individual tool durations sum to 8 s.
4. **Record and replay results.** Register the admitted calls for the run budget and repetition history. Index the executor results by call ID and merge with the rejection dictionary. Walk the original calls to account for each outcome and append outputs in order `001, 002, 003, 004, 005`.
5. **Read the totals.** With all four admitted calls successful, the budget rises by 4 and the recorded outcome total rises by 5. There are four timed invocations. The rejected call still contributes an outcome and receives a matching model-context item.

When extending this reference, record the code expression, its expanded equivalent, and the ARA behavior it depends on. For a change to timing or cancellation, capture which boundary moved and what happens on both normal return and interruption.

[Original ARA discussion and shared examples](chatgpt-conversation://6b198c7e-60ac-83eb-a5f3-a6065b0bfa84)
