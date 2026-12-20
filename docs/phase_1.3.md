# Phase 1.3 — Agent State & Memory

[Back to the README](../README.md)

**Status** · Implementation complete (1.3.1–1.3.6), with documented limitations  
**Development milestone** · December 15, 2026  
**Release reference** · [Phase 1.3 PR #9](https://github.com/Peibolardo/autonomous-research-assistant/pull/9), head `94c468d21f39888af1ed251246973fbb24753a3a`  
**Companion document** · Python & Agent Engineering — Developer Reference

---

## 1. Theory & Concepts

### 1.1. From bounded execution to context-aware research

Phase 1.2 established a configurable, concurrent and observable agent loop. It could select tools, preserve function-call relationships, stop when a budget was exhausted and use a reserved invocation to synthesize its findings. However, the application still replayed the accumulated input on every turn, and its token checks were predominantly reactive.

This was not just a theoretical concern. A live Phase 1.2 run consumed 836, 9,821, 31,700 and 41,166 tokens over four research calls. The final synthesis consumed another 44,601 tokens. The model completed its synthesis but the application returned HTTP 422 after accumulating 128,124 tokens. Reserving an iteration and a fixed token allowance did not guarantee that the growing input would fit into the remaining budget.

Phase 1.3 introduces three separate improvements: control the cost of each invocation before sending it, separate active research context from execution history, and make usable research results durable across requests. It also introduces a streaming API so clients can observe lengthy operations without waiting for a single final JSON response.

### 1.2. Working memory, session memory and durable history

| Concept | Lifetime | Responsibility in ARA |
|---|---|---|
| Execution state | One run | Resource counters, lifecycle, operation identity and metrics. |
| Research working memory | One run | Original request, previous session context, rolling research summary and active model/tool exchanges. |
| Execution history | One run in memory; selected operation metadata persisted | Record what happened independently from what the model needs on its next invocation. |
| Session memory | Across requests in one session | Rolling summary of prior research and selected recent reports. |
| Artifacts | Across requests, while storage is available | Generated Markdown files and durable metadata. |

Persistence alone is not memory. Saving a row does not make its contents available to the model. The application must select the useful data, place it into the request, and enforce the appropriate budget. Conversely, data can remain in persistent history without being replayed into the model.

Phase 1.3 supports continuing research through a new execution in an existing session. It does not resume an interrupted model invocation or restart an agent from an exact workflow checkpoint. Checkpointing and resumption are distinct future capabilities.

### 1.3. Per-invocation limits versus cumulative budgets

A context window limits one model request, including room for generated output. The configured output cap limits generation in that request, including reasoning tokens where applicable. ARA's global token budget limits accumulated usage across research, in-run compression and synthesis. These are independent constraints.

Let `B` be the run budget, `U` the reported accumulated usage, `R` the synthesis reserve, `I` the locally estimated input, `M` the safety margin, `C` the model context window and `O` the configured output cap. Then:

```text
remaining synthesis budget = B - U
remaining research budget  = B - U - R
available output = min(remaining budget - I - M,
                       C - I - M,
                       O)
```

A positive result does not necessarily mean a useful generation is possible. ARA also checks a configurable minimum output allowance. The minimum is a policy threshold, not a guarantee of answer quality.

The fixed safety margin addresses estimation uncertainty; it does not make local token counts exact. Reported usage remains authoritative for post-call accounting. Cached input tokens are a subset of input tokens and reasoning tokens a subset of output tokens; they must not be added again to total usage. The budget measures tokens, not monetary expenditure.

### 1.4. Structured input estimation

PKB used `tiktoken` primarily to count textual conversation content. In ARA a request can contain structured function definitions, arguments, function outputs and provider reasoning items. Python can serialize JSON-compatible objects to strings, and the tokenizer can encode these strings just as it encodes natural language.

However, the provider's internal representation need not equal the serialized JSON. Local estimation is therefore a practical approximation. In particular, encrypted reasoning is opaque provider data. Counting the ciphertext as ordinary text does not reveal the underlying reasoning token count. ARA excludes that field from estimation while retaining it in the actual replayed request. The safety margin and post-call checks remain necessary.

### 1.5. Context compression and replay integrity

An autonomous agent may discover ten URLs but need the content of only three pages to produce a report. A search snippet may become redundant after retrieval, and the complete generated report may not be needed when the model merely confirms its creation. Because the model chooses the next action dynamically, ARA does not hardcode a search → fetch → report pruning policy.

Instead, older complete research iterations become eligible for compression. Recent model/tool exchanges remain intact. A dedicated model call transforms older observations into a rolling research summary. This is a lossy operation: it reduces context size, but can omit detail or misrepresent a source. The application verifies that a candidate summary is valid and smaller before replacing the older active items. It does not formally prove that every relevant fact survived.

A complete iteration includes the provider output and the matching function results. Removing only one side of a tool exchange can break the Responses API protocol. Keeping batches intact also preserves the reasoning items associated with recent exchanges.

### 1.6. Streaming is a transport, not an orchestration policy

A synchronous JSON endpoint exposes the final result after the agent finishes. Server-Sent Events (SSE) let the server deliver named, structured events over one HTTP response. In ARA, these represent application-level progress: iteration starts, model invocations, tool activity, context compression, artifact creation and terminal results.

This is not provider token streaming. The OpenAI client continues to produce complete model responses. ARA streams lifecycle events around those operations; the final answer is carried in the terminal `done` event. Clients do not receive hidden reasoning or raw model/tool payloads as a live trace.

Because tools run concurrently, event arrival order is not necessarily logical operation order. ARA therefore assigns an execution-wide sequence and a step ID before starting operations. Live clients can update an operation by ID, and the history API can reconstruct the intended logical sequence independently of completion order.

### 1.7. Transaction boundaries and asynchronous memory

A research execution may take seconds or minutes. Holding a database transaction open throughout external model and tool calls would consume a connection unnecessarily and couple slow network operations to database resource lifetimes.

ARA uses short transactions: commit the running execution before starting research, collect live operations in memory, then commit a usable final result and its child records together. Failure cleanup records a terminal failed execution where possible, without committing intermediate steps or artifact metadata for unusable runs.

Session summaries are updated separately after the final transaction commits. This keeps memory generation off the response's critical path, as in PKB's asynchronous conversation summarization. The trade-off is eventual consistency: an immediate follow-up may read an older summary. The persisted execution and artifacts are already available, but the rolling summary may not yet be updated.

---

## 2. Architecture & Implementation

### 2.1. Architecture overview

```text
POST /agent/run (optional session_id)
  │
  ├─ AgentRouter / AgentStreamingResponse / SerializeService
  │     ↑ SSE frames
  └─ AgentService.execute_session()
        ├─ SessionService → resolve/create session, load summary
        ├─ ArtifactService → recent document content within budget
        ├─ AgentExecutionService → commit RUNNING
        ├─ PublisherService (one queue per execution)
        │     ↑ events from producer task
        ├─ Agent.run()
        │    ├─ AgentState
        │    │    ├─ ExecutionState → policy, IDs, usage, metrics
        │    │    └─ ResearchState → active context and history
        │    ├─ TokenEstimator + AgentExecutionPolicy
        │    ├─ SummaryService → tool-free compression
        │    ├─ LLMClient → OpenAI Responses API
        │    └─ ToolBatchExecutor → ToolExecutor → registered tools
        ├─ collect finished events and artifact metadata
        ├─ AgentExecutionService → commit final result and children
        ├─ SessionService → schedule rolling memory update
        └─ done / error

GET history endpoints → services → repositories → PostgreSQL
GET artifact download → metadata lookup → verified local file
```

| Component | Responsibility |
|---|---|
| [Agent](../app/agents/Agent.py) | Coordinate research, proactive admission, compression, synthesis and operation events. |
| [ExecutionState](../app/state/ExecutionState.py), [ResearchState](../app/state/ResearchState.py) | Separate operational state from the information sent to the model. |
| [TokenEstimator](../app/infraestructure/TokenEstimator.py) | Estimate input size locally using the configured model's tokenizer. |
| [AgentExecutionPolicy](../app/policies/AgentExecutionPolicy.py) | Calculate remaining capacity, enforce limits and determine compression eligibility. |
| [SummaryService](../app/infraestructure/SummaryService.py) | Build and invoke dedicated research and session summarization requests. |
| [Database](../app/database/Database.py) | Own the async engine, connection pool and session factory. |
| [Repositories](../app/repositories/) | Read and stage changes to mapped entities in caller-owned sessions. |
| [AgentService](../app/services/AgentService.py) | Coordinate the streaming use case, collect events, finalize persistence and schedule memory. |
| [AgentExecutionService](../app/services/AgentExecutionService.py) | Own execution lifecycle transactions and historical reads. |
| [SessionService](../app/services/SessionService.py) | Resolve sessions and serialize background memory updates per session. |
| [ArtifactService](../app/services/ArtifactService.py) | Read artifact metadata and resolve local document content safely. |
| [PublisherService](../app/infraestructure/PublisherService.py) | Buffer typed domain events for a single stream consumer. |
| [SerializeService](../app/infraestructure/SerializeService.py) and [AgentRouter](../app/router/AgentRouter.py) | Convert events to SSE and manage response/generator closure. |
| [PersistenceMappers](../app/mappers/PersistenceMappers.py) | Convert between persistence models, event-derived records and API DTOs. |

The directory name `infraestructure` follows the repository spelling. FastAPI's lifespan owns the engine, shared OpenAI and Tavily clients, configurations, registry, executor and shared session-memory service. Dependency functions construct the request-scoped agent, ordinary session/artifact/execution services and AgentService from these resources. The memory service must be shared across requests: otherwise each request would have a different lock map and task set. The model capability registry and execution policy remain ordinary locally constructed components rather than shared mutable resources. The phase keeps the modular monolith, shared provider clients and existing validated tool architecture rather than introducing a workflow framework or a separate service.

### 2.2. Phase 1.3.1 — Token estimation and state foundations

#### Local tokenization

`TokenEstimator` first calls `tiktoken.encoding_for_model(model)`. When the model identifier is unknown, it catches `KeyError`, logs a warning and uses `o200k_base`. This fallback is an implementation decision, not a claim that the configured model necessarily uses that encoding internally.

The central method accepts strings, dictionaries or lists. For non-string input it builds compact JSON with Unicode preserved:

```python
if not isinstance(input_item, str):
    input_item = json.dumps(
        input_item, ensure_ascii=False, separators=(",", ":")
    )
return len(self.encoding.encode_ordinary(input_item))
```

`encode_ordinary` treats strings resembling special tokenizer tokens as ordinary content. This is useful for arbitrary web observations. The estimator does not mutate the actual provider payload.

The input estimate combines three parts:

- System instructions, including any specific prompt override.
- The complete active input items, including temporary developer instructions.
- The available function tool schemas (zero when no tools are supplied).

For reasoning items, a dictionary comprehension removes `encrypted_content` from an estimation-only copy. Original items are still used in requests. The same filtering principle is used when turning historical observations into readable summary data.

#### State separation

`AgentState` now contains an `ExecutionState` and a `ResearchState`. The former is concerned with operational policy; the latter owns the context assembly and completed iteration batches.

| ExecutionState | ResearchState |
|---|---|
| `iteration`, `context_compressions` | `request_message` |
| `usage`, `tool_calls_count` | `session_summary`, `artifact_context` |
| `status`, `termination_reason` | `summary` (current run compression) |
| `execution_id`, `step_sequence` | `recent_iterations`, `unsummarized_items` |
| repetition history and tool outcomes | `execution_history` |
| execution timing | `generated_document_ids` (reserved field) |

A fresh state is constructed inside `Agent.run`. The persistent execution ID supplied by the service is no longer an unused local identifier: it correlates database records and SSE events. The generated-document field in research state should not be confused with the actual artifact metadata pipeline, which derives records from artifact events.

### 2.3. Phase 1.3.2 — Proactive token management

#### The policy calculation

`AgentExecutionPolicy.calculate_available_output_tokens` is a pure budget calculation. It subtracts the estimated input plus safety margin from both the remaining run allowance and the model context window, and chooses the smallest remaining value or configured output cap.

```python
reserved_input_tokens = estimated_input_tokens + self.config.input_safety_margin
return min(
    remaining_budget - reserved_input_tokens,
    context_window - reserved_input_tokens,
    max_output_tokens,
)
```

The agent chooses the policy mode: normal research uses the remaining budget after the synthesis reserve, whereas final synthesis can spend the full remaining run budget. The configuration is not mutated to change one invocation. `LLMRequest` carries the invocation-specific `max_output_tokens` and optional `specific_system_prompt`.

#### Worked example (illustrative)

Assume a 100,000-token global budget, 25,000 synthesis reserve, 2,000 input margin, a 128,000 context window, 20,000 configured output cap and 40,000 tokens already consumed. The next input is estimated at 25,000 tokens.

| Calculation | Research | Synthesis |
|---|---:|---:|
| Remaining budget | 35,000 | 60,000 |
| Reserved input | 27,000 | 27,000 |
| Budget-limited output | 8,000 | 33,000 |
| Context-limited output | 101,000 | 101,000 |
| Configured cap | 20,000 | 20,000 |
| **Permitted output** | **8,000** | **20,000** |

Both calls could be admitted because their permitted outputs exceed the default minimum of 1,024. The actual configured model window may differ; 128,000 is used here solely to illustrate the formula.

#### Research loop and termination

```text
Build actual research context and temporary instructions
    ↓
Validate positive remaining total budget
    ↓
Estimate input; reserve synthesis capacity; calculate output
    ├─ output below minimum → try synthesis (do not count research iteration)
    └─ admissible → count iteration, publish events, invoke model
           ↓
       Accumulate reported usage and validate hard budget
           ├─ incomplete / max_output_tokens → try synthesis from existing context
           ├─ other non-completed status → fail
           ├─ completed / no tool calls → natural completion
           ├─ synthesis threshold reached → synthesize
           └─ prepare tool batch, check tool budget, execute and register iteration
```

The post-call hard check is retained. Estimation can still be wrong and the reported budget can be exceeded. A completed response without tools is accepted naturally after that check; a model response that requests tools but cannot be admitted is not appended as an unresolved exchange.

The iteration limit reserves one research/synthesis slot for the final synthesis call. In-run compression calls are tracked separately in `context_compressions`, not counted in `iterations`; they still consume run tokens and measured LLM time. Logical provider operations can thus exceed the iteration count. SDK retries can further increase actual HTTP attempts.

#### Final synthesis

`_synthesize` rebuilds context, appends the synthesis instruction and termination reason, and budgets with no tool schemas. If the minimum output cannot fit, it may attempt recovery compression when older material and a compression attempt remain. It then rebuilds and recalculates using actual accumulated usage.

If the minimum still cannot fit, it raises `AgentTokenLimitError` before invoking synthesis. Otherwise it increments the iteration, records the synthesis stage and invokes the model without tools. Only a completed response without tool calls becomes `PARTIAL`. An incomplete synthesis or a post-call budget overrun is still a failure.

This makes the synthesis decision more informed than Phase 1.2, but the configured fixed reserve is not a guarantee: a protected recent iteration or very large input can still make synthesis unaffordable.

### 2.4. Phase 1.3.3 — Dynamic research context

#### Whole-iteration retention

After a completed tool batch, the agent serializes the original response output items and attaches results in provider request order. This includes failed/rejected results matched to their original call IDs. `ResearchState.register_iteration` stores the complete group in `recent_iterations` and extends `execution_history`. When the number of recent groups exceeds the configured window, the oldest group is moved into `unsummarized_items`.

```text
original request → permanent
session summary + artifact context → retained reference context
rolling run summary → compressed older knowledge
unsummarized items → older complete groups awaiting compression
recent iterations → complete protected model/tool groups
execution_history → separate in-memory record of registered groups
```

The active context starts with the original user request, then optional session summary and artifact reference text, then the current run summary, older unsummarized items, and protected recent groups. Temporary repetition/pre-synthesis instructions are appended only to the assembled invocation context. The source lists are not mutated by those instructions.

`build_context(after_compression=True, replacement_summary=...)` constructs a candidate that excludes older unsummarized items and includes the proposed summary or a placeholder. It does not change the stored research state. `update_summary` is the actual mutation: replace the summary and clear the older active items it replaces.

`execution_history` is not a persisted raw transcript of every provider invocation. It records registered iteration items in memory; final answers, abandoned output and compression operations are represented through other run data and events. The persisted steps are operation metadata rather than a full replay log.

#### Preventive compression

After recording a tool-enabled iteration, the agent estimates all currently unsummarized research, including the protected recent groups. A preventive compression can occur when another research iteration remains, older compressible material exists, the threshold is met and the maximum attempt count has not been reached.

The compression input contains the original request, previous run summary and older items (with encrypted reasoning content omitted). It does not ask the model to summarize the protected recent groups. `SummaryService.summarize` uses a dedicated prompt, no tools and a capped output allocation.

#### Why budget for two calls?

A compression invocation itself consumes resources. It is not safe to spend the remaining budget compressing a context if there will be no capacity to use the result. `_trigger_summarization` estimates the future context with a summary placeholder and reserves the full summary output cap, then reserves a minimum output and input safety margin for the subsequent research or synthesis invocation.

```text
projected next input = estimate(candidate context) + summary output cap
follow-up reserve    = projected next input + safety margin + minimum output
compression budget   = remaining budget - follow-up reserve
compression output   = min(policy result for summary request, summary cap)
```

Both the projected follow-up and compression must satisfy the minimum output threshold. If either is unaffordable, the application skips the attempt. During preventive compression the remaining budget excludes the normal synthesis reserve; during recovery it is the full remaining synthesis allowance.

#### Acceptance and failure handling

A started compression increments `context_compressions`. Provider errors are emitted as operation errors and leave the original context intact. Returned usage and duration are accumulated even when the candidate is not applied. The hard token limit is still checked. An accepted candidate must have completed status, nonblank text, no mapped tool calls and strictly fewer estimated active context tokens than the original. Otherwise the application preserves the previous summary and older observations.

When accepted, the agent emits `context_compressed` with the reduction and replaces the older context. When rejected for size it emits an LLM error with `compression_not_applied`. A failed compression is recoverable if the following invocation remains affordable. Token savings are measured in active context size, not guaranteed net cost savings: the summary call itself consumes tokens.

### 2.5. Phase 1.3.4 — PostgreSQL persistence and execution streaming

#### Database infrastructure

The project reuses PostgreSQL rather than introducing a second storage technology. Docker Compose provides a local database; SQLAlchemy's async engine uses a connection pool with `pool_pre_ping=True`. `async_sessionmaker` creates short-lived `AsyncSession` objects with `expire_on_commit=False`. The lifespan checks connectivity with `SELECT 1` and disposes the pool on shutdown.

Alembic owns the schema migration lifecycle. The initial migration is `321e8b0cdbe3_initial_persistence_schema.py`. The async migration environment bridges to Alembic's synchronous migration operations through `run_sync`, imports mapped models so `Base.metadata` knows the tables, and uses the configured database URL. `alembic upgrade head` must be run before using a new database; a successful connection check does not imply the schema is migrated.

In Spring Boot terms, the engine and session factory are closer to shared infrastructure around a datasource/entity manager factory than to a single application-wide JPA repository. An `AsyncSession` represents a unit of work. It should not be shared among concurrent tasks. Python repositories here are explicitly constructed with that session; the service determines transaction boundaries instead of relying on `@Transactional` proxy interception.

#### Data model

```text
Session (sessions)
  1 ───── * AgentExecution (agent_executions)
                 1 ───── * ExecutionStep (execution_steps)
                 1 ───── * Artifact (artifacts)
```

| Entity | Important stored data |
|---|---|
| `Session` | UUID, title, rolling summary, creation and activity timestamps. |
| `AgentExecution` | UUID, session FK, request, final response, model, status, termination reason, iterations, compression and tool counts, token usage, timings, research summary and creation/completion timestamps. |
| `ExecutionStep` | Step UUID, execution FK, iteration, sequence, operation type/status, optional input/output metadata, usage, start timestamp and elapsed duration. Unique `(execution_id, sequence)`. |
| `Artifact` | UUID, execution FK, filename, relative file path, artifact type and creation timestamp. Title and byte size returned by the tool are not stored in this entity. |

Metrics and flexible step data use PostgreSQL JSONB. Important relations remain explicit foreign keys. Child records cascade on parent deletion at the database level; relationship configuration also controls ORM behavior. Relationships use `lazy="raise"` to prevent accidental implicit loading. History endpoints explicitly retrieve the needed data. The presence of JSONB input/output columns does not mean full tool payloads or hidden model reasoning are saved: the final service builds steps from public operation outcomes.

`BaseRepository[T: Base]` provides `find_by_id`, `save`, `save_all` and `delete` using a caller-owned session. Specialized repositories provide ordered session/execution/step queries, artifact lookup and locked execution retrieval. DTOs separate the external API contract from database entities.

#### Transaction lifecycle

```text
1. Resolve session (or create and commit)
2. Start execution: transaction → RUNNING + flush → commit
3. Execute external work: no long-lived DB session; collect events in memory
4a. Usable result: transaction → lock RUNNING row → update aggregate
    → save steps/artifacts → touch session activity → commit → done
4b. Failure/cancellation: cleanup transaction → lock RUNNING row
    → FAILED + reason/completion time → commit where possible → error if connected
```

`async with session_factory.begin() as db` scopes commit/rollback to an entire lifecycle operation. `flush()` sends staged changes to the database within that transaction and makes generated IDs available; it is not a commit. A successful result becomes durable only when the transaction exits successfully.

Terminal writes retrieve the execution with a row lock and require `RUNNING`. This protects a committed completed/partial result from being overwritten by a competing cancellation/failure cleanup. It does not by itself make every external side effect atomic: Markdown files are written outside PostgreSQL and can survive a failed run or a rollback. A process crash can also leave a RUNNING record without a cleanup transaction.

Cancellation is stored as `FAILED` with termination reason `cancelled`, rather than a distinct persisted CANCELLED execution status. Intermediate steps and artifact metadata are not finalized for failed runs. A terminal database failure is logged if cleanup cannot succeed.

#### Why introduce a publisher?

The agent should not be responsible for HTTP serialization or database operations. `PublisherService` is a per-execution queue of typed events. The agent and tool executor publish progress; `AgentService` consumes events, maps finished operations to historical step DTOs and collects artifact metadata; the transport layer converts events to strings.

```python
self._queue: asyncio.Queue[ExecutionEvent | None] = asyncio.Queue()

async def publish(self, event):
    await self._queue.put(event)

async def subscribe(self):
    while True:
        event = await self._queue.get()
        if event is None:
            break
        yield event
```

The producer executes in an `asyncio.create_task`, while the service's async generator consumes the queue. Closing inserts a sentinel (`None`) after buffered events; it does not send a public terminal event. The service awaits the producer to obtain the final response, persists it, and creates the public terminal event itself.

The queue is in-process, unbounded and single-consumer. This is not a message broker, a replayable event log or a durable delivery mechanism.

#### Typed events and correlation

Event classes extend a base event carrying `execution_id` and a UTC timestamp. Operation events include `iteration`, `step_id` and execution-wide `sequence`. Finished operation events also carry start time and elapsed duration. The union `ExecutionEvent` is discriminated by the literal `type` field, so Pydantic can validate the specific event shape.

| SSE event | Meaning |
|---|---|
| `metadata` | Session and execution IDs, after the running record has committed. |
| `iteration_started` | A research/synthesis invocation has passed admission and started. |
| `llm_started` | Correlated model operation start; `step_type` identifies research, compression or synthesis. |
| `llm_completed` | Completed valid model operation and reported usage. |
| `llm_error` | Failed/invalid model operation, public error code and usage when available. |
| `tool_started` | Tool execution has started; includes provider call ID and tool name. |
| `tool_completed` / `tool_error` | Outcome and elapsed duration, with public error code on failure. |
| `context_compressed` | Accepted compression outcome with estimated token reduction. |
| `artifact_created` | Provisional filename, relative path and type linked to the generating operation. Persisted artifact ID is not yet available. |
| `done` | Committed completed/partial result and aggregate `AgentResponse`. |
| `error` | Terminal failed run with safe error text and optional termination reason. |

Synthesis and compression are model step types, not separate `synthesis_started` or `synthesis_completed` event names. An accepted compression uses `context_compressed` as its correlated outcome, not a second duplicate finished step. Operation IDs are allocated before execution; tools can finish out of sequence. The service creates one step per `FinishedOperationEvent` and persists the same ID and sequence; the history query sorts by sequence. Rejected repetitions are still accounted for in aggregate outcomes and model feedback, but are not dispatched as real tool operations. Tool start events occur after semaphore acquisition. For an admitted call with no measured tool invocation duration (e.g. local validation failure), the batch executor measures the elapsed wrapper duration for the finished event while the original per-tool metric can remain untimed. The two measurements have different boundaries. The event schema permits `invalid_parameters`, but the inspected executor currently emits `execution_failed` for unsuccessful results. Provider exceptions emit timed public model errors; their elapsed times are not necessarily accumulated into the final aggregate LLM timing. The persistence mapper stores tool name/call ID, public error codes and compression reduction as appropriate, not full raw inputs/outputs.

Example (illustrative identifiers and timing):

```text
event: tool_started
data: {"type":"tool_started","execution_id":"...","step_id":"...","sequence":2,"iteration":1,"tool_name":"web_search","tool_call_id":"call_01","timestamp":"..."}

event: tool_completed
data: {"type":"tool_completed","execution_id":"...","step_id":"...","sequence":2,"iteration":1,"tool_name":"web_search","tool_call_id":"call_01","execution_time":0.85,"status":"completed","step_type":"tool_execution","started_at":"...","timestamp":"..."}

```

The event DTO fields carry the correlation. Provider call IDs still serve their original separate role of matching model tool calls to tool results. The application step UUID identifies the operation in the event/history interface.

#### Producer, consumer and cancellation

`AgentService.execute_session` is an async generator. After loading session context and committing the running row, it creates the publisher and a producer task whose `finally` closes the queue. The service yields events as it consumes them. On normal closure it awaits the producer, validates its final status, commits the final result and schedules the memory update. Only then does it yield `done`.

`SerializeService.serialize_stream` uses `contextlib.aclosing` around the execution generator, ensuring explicit closure if its own consumer exits. `AgentStreamingResponse.stream_response` first obtains a frame via `anext` before sending HTTP headers. This lets startup failures such as unknown session IDs still use the ordinary HTTP error handler. Once headers have been sent, HTTP status cannot be changed; later failures are communicated through `error` events instead.

On disconnect, generator closure or task cancellation propagates through the stream. The service handles `CancelledError` and `GeneratorExit`, then uses an AnyIO shielded cancellation scope to cancel/await unfinished producer work and attempt the failure transaction. The router also shields generator closure. This is essential in a request scope that has already been cancelled. The shield is for cleanup, not for letting research continue after disconnect.

A disconnected client cannot be guaranteed to receive a terminal event. A durable final result can still exist if cancellation occurs after commit; the locked terminal-state check prevents failure cleanup from overwriting it.

#### Artifact generation and downloads

The existing document generation tool writes local UTF-8 Markdown. Before reporting a successful artifact operation, the streaming execution path validates the returned metadata and publishes `artifact_created`. This event is provisional until the final transaction commits. Durable artifact rows belong to an execution, and the session retrieves them through its executions.

`ArtifactService` resolves the stored file reference beneath the configured storage directory, normalizes Windows separators, resolves symlinks, requires the resolved path to remain beneath the root and checks that it is a regular file. Missing or escaping paths are rejected. The mapper also rejects unsafe Windows drive/root references, parent traversal and invalid filenames. Download path resolution and file content reading use `asyncio.to_thread`; the content-read path currently resolves its filename synchronously before offloading the read. This is basic containment, not authorization or isolation between users.

The model is not responsible for inventing a URL. The application exposes a download endpoint from the persisted artifact ID and sends provisional metadata in the event stream. `ArtifactDTO.id` is omitted when unset; the database generates the artifact UUID on persistence. After `done`, fetch `/executions/{execution_id}/artifacts` to obtain the IDs for downloads. The document tool UUID/filename is not the database artifact UUID. This addresses the invalid Markdown link observed in Phase 1.2. The release includes updated document guidance, but runtime instructions come from `SYSTEM_PROMPT`; editing the file alone does not activate that guidance.

### 2.6. Phase 1.3.5 — Persistent research sessions and memory

#### Starting a follow-up

`AgentRequest` accepts an optional session ID. If absent, the service creates a session with a title derived from the first 255 characters of the message. If present, it resolves the existing session or raises a not-found error. It loads the persisted summary and considers recent artifacts from the same session before starting the execution.

Default artifact selection considers at most two recent documents and a 6,000-token content allowance. Each readable document is wrapped with its filename and counted locally. Documents too large for the remaining allowance are skipped rather than partially injected. Unreadable files are logged and skipped. A later smaller document can still fit. The repository joins artifacts to completed/partial executions in the requested session and orders by execution completion time, then artifact ID. These are recency-based selections, not semantic search or vector retrieval.

`ResearchState.build_context` labels the session summary and documents as reference data, not instructions. This is necessary because stored documents can contain arbitrary external text. Prompt instructions reduce the risk of instruction confusion but do not guarantee immunity to prompt injection.

#### Rolling session summary

After a completed or partial run commits, the service schedules summarization and sends `done` without awaiting generation. The update combines:

- The latest persisted session summary, read after acquiring the session lock.
- The request and final answer from the newly committed run.
- The run's research compression summary, if one exists.
- Metadata and readable contents of newly generated artifacts.

The session summary differs from the in-run summary. The latter compresses working context within a run and counts against its resource budget. The former preserves knowledge across runs, uses a separate output/context budget, and is not included in the already finalized run metrics.

#### Bounded memory update

`SummaryService.summarize_session` computes its output cap as the minimum of the session summary cap, configured model cap and model capability. Its input capacity subtracts that output and the safety margin from the model context window. It estimates the entire request, including the dedicated prompt and JSON payload.

If the text fields exceed the allowance, a binary search finds a shared character cap for all supplied text fields. Each candidate is token-estimated as a whole; the algorithm does not assume that characters equal tokens. Artifacts are added one at a time: try content plus metadata, fall back to metadata without content if needed, or omit the artifact if neither fits. A failed, incomplete, tool-calling or empty summary response does not replace existing memory.

The separate allowance here is a per-invocation context/output bound, not a durable global cost cap for background work. The memory update can truncate information, and the shared character cap is a heuristic rather than semantic relevance selection.

#### Concurrency and lifecycle

`SessionService` tracks background tasks in a set. A done callback removes finished tasks, preventing the set from growing indefinitely. Per-session `asyncio.Lock` objects are held in a `WeakValueDictionary` so unrelated sessions can update independently and unused locks need not remain forever. An active update or waiter maintains a strong reference to its lock.

```text
Run A commits → schedule memory update A
Run B commits → schedule memory update B (same session)
    A acquires session lock → read latest summary → generate → write → release
    B acquires same lock → read latest summary → generate → write → release
Other session C can update concurrently.
```

The lock protects the read–generate–write sequence within one application process. It is not a distributed lock and does not guarantee execution-completion order across all possible scheduling conditions. Database read scopes are closed before the model call; the update opens a new short transaction to store the summary without changing the last execution activity timestamp. The repository explicitly preserves `updated_at` on summary-only updates; execution completion uses PostgreSQL `greatest` to avoid moving activity backwards.

At shutdown, the service cancels and awaits pending memory tasks before shared clients and the database pool close. Pending tasks may be lost on process stop. Immediate follow-ups may see the previous summary; no durable task queue or multi-worker coordination is implemented.

### 2.7. Phase 1.3.6 — Integration and release validation

The final phase combines budget admission, compression, persistent state, lifecycle streaming, artifacts and session continuation. The release adds an initial `RUNNING` log and prompt guidance for report creation. It includes the persistence/SSE changes from PR #7 and final validation changes from PR #8, plus the final release's session-memory functionality.

The final API is no longer compatible with Phase 1.2 clients expecting one JSON response from `POST /agent/run`. They must consume SSE and treat `done.response` as the usable `AgentResponse`. History endpoints expose persisted results after commit. `AgentResponse` also carries the run research summary, compression count and actual tool-call count used in persistence, alongside the prior token and timing metrics.

The next phase can reuse this service boundary, tool registry and memory model without rebuilding the single-agent loop.

---

## 3. Technical Decisions

### 3.1. Estimate locally instead of counting through another API request

The project already used local tokenization in PKB. Reusing `tiktoken` avoids an additional provider call per admission decision. The trade-off is approximation for structured data and opaque reasoning. Actual usage checks are retained, and a 2,000-token safety margin is applied to each estimation-based calculation. The fallback encoding is logged, not silently assumed to be exact.

### 3.2. Keep policy, state and orchestration distinct

`AgentExecutionPolicy` answers budget questions; `TokenEstimator` measures input; `ResearchState` builds and updates context; `Agent` decides whether to invoke, compress or synthesize. This keeps numerical policy testable separately from asynchronous workflow. `LLMRequest` overrides avoid mutating shared model configuration when the next call needs a smaller output cap or a different prompt.

### 3.3. Compress complete old iterations rather than arbitrary items

A fixed number of recent batches protects protocol integrity and recent evidence. Older groups can be summarized together, with the original request and previous summary included. Acceptance is conditional on validity and size reduction; the old data is not deleted before a candidate is accepted. This is safer than blind truncation but does not ensure semantic fidelity. No RAG, embedding ranking or full context-quality evaluation is introduced here.

### 3.4. Reserve a usable follow-up before spending on compression

Compression is itself an LLM operation. Reserving the next input, minimum output and margin reduces the risk of paying for a summary that cannot be used. The policy is conservative because it reserves the full summary output cap and uses estimated counts. It may skip compression that would have succeeded with a shorter actual summary. The goal is bounded execution rather than maximal resource utilization.

### 3.5. PostgreSQL transactions belong to service operations

The repository is a persistence abstraction, not the owner of the business transaction. This resembles PKB's service/repository separation, but SQLAlchemy makes the unit of work explicit. A database session is opened around each short operation, rather than one session for the entire streaming request. This prevents holding a database connection while waiting for OpenAI or Tavily.

### 3.6. Live events and history share identity, not transport

A per-execution publisher lets the agent expose progress without depending on SSE. Event DTOs provide one typed contract; the serialization layer handles the wire protocol. Persisting finished events with the same operation IDs makes live activity and historical steps consistent. Arrival order describes what the user saw; sequence describes the planned logical operation order. Tool-result replay order remains independent of both.

### 3.7. Final persistence is atomic; the entire research process is not

Completed and partial results, steps, artifact metadata and the session activity timestamp commit together. Failed results keep an execution record without intermediate children. Row locking prevents double terminal writes. File creation and external requests cannot be rolled back by PostgreSQL, and a process crash can leave an orphan file or RUNNING row. More complete recovery needs a durable workflow design.

### 3.8. Store files locally, expose downloads through the application

S3-compatible storage was deliberately deferred; local Markdown is sufficient for the current monolith. PostgreSQL holds references instead of duplicating document bodies in execution rows. The download API validates stored file paths and lets a future UI build real links from artifact IDs. An artifact event alone is not proof of final persistence or source quality.

### 3.9. Session memory should not delay final delivery

A background rolling summary follows the pattern used for PKB's asynchronous summary updates. It gives the next request useful context without replaying every old execution. The per-session lock protects read–modify–write within the process, while different sessions can proceed independently. This trades immediate consistency and durability for simplicity and lower response latency.

---

## 4. Configuration & Parameters

The following values are defaults in the inspected release `AgentConfig`, not necessarily the effective values in a local `.env` used during testing.

| Parameter | Default | Responsibility |
|---|---:|---|
| `max_iterations` (`MAX_AGENT_ITERATIONS`) | 10 | Research plus synthesis invocations; compression separately counted. |
| `max_tool_calls` (`MAX_TOOL_CALLS`) | 20 | Admitted tool-call budget. |
| `max_identical_tool_calls` | 3 | Equivalent call repetition allowance. |
| `max_concurrent_tool_calls` | 5 | Overlapping calls within an admitted batch. |
| `max_total_tokens` (`MAX_AGENT_TOKENS`) | 100,000 | Accumulated provider usage for the run. |
| `synthesis_token_budget` (`SYNTHEZISE_TOKENS`, repository spelling) | 25,000 | Reserve excluded from normal research. |
| `min_output_tokens` | 1,024 | Minimum admissible output allocation. |
| `input_safety_margin` | 2,000 | Added to estimated input. |
| `summary_max_output_tokens` | 2,000 | In-run compression output cap. |
| `context_compression_threshold` | 15,000 | Estimated unsummarized research threshold. |
| `recent_iterations_to_preserve` | 1 | Whole recent batches protected from compression. |
| `max_context_compressions` | 3 | Attempts per run, including recovery. |
| `session_summary_max_output_tokens` | 2,000 | Background rolling memory output cap. |
| `artifact_context_token_budget` | 6,000 | Selected recent document content allowance. |
| `max_recent_artifacts` | 2 | Number of recent artifacts considered. |
| `timeout_seconds` (`AGENT_TIMEOUT`) | 120 s | Agent-loop deadline, including in-run compression and synthesis. |

Model and provider configuration still includes `OPENAI_MODEL`, `SYSTEM_PROMPT`, `REASONING_EFFORT`, `MAX_OUTPUT_TOKENS`, OpenAI timeout/retries and provider keys. `DATABASE_URL` configures the async PostgreSQL connection. Docker Compose uses PostgreSQL 17 (`ara-postgres`), a named `postgres_data` volume and loopback mapping `127.0.0.1:5434:5432`. Set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and an async `DATABASE_URL` (e.g. `postgresql+asyncpg://<user>:<password>@127.0.0.1:5434/<db>`) matching the local Compose service; no secret values are included in this document. The optional `ARA_TEST_DATABASE_URL` enables the isolated PostgreSQL integration test. Do not point that test at important development or production data.

The release declares `tiktoken>=0.14.0`, `sqlalchemy[asyncio]>=2.1.10`, `asyncpg>=0.32.0` and `alembic>=1.20.1` in `pyproject.toml`; these are dependency lower bounds, not resolved lockfile versions. The model registry declares a 1,050,000-token context window and 128,000-token maximum output for `gpt-6-luna` and `gpt-6.1-terra`, and a 400,000-token window / 128,000-token output for `gpt-5.4-mini`. These are repository configuration values rather than independently verified provider specifications. Startup validates configured output and reasoning effort against the registry; the invocation budget then uses the configured output cap.

### 4.1. Run the application

From the repository root, with Python 3.13, uv, Docker and required provider/database settings:

```bash
uv sync --locked
docker compose up -d
uv run alembic upgrade head
uv run python -m uvicorn app.main:app --reload
```

Use `uv run python -m alembic upgrade head` as an alternative if the standalone launcher is blocked by Windows Application Control. The initial migration is required before execution persistence can work. To inspect schema evolution, use `alembic current`, `alembic history` and reviewed migration revisions rather than editing the live schema blindly.

### 4.2. Start and continue research

```bash
curl -N -X POST http://localhost:8000/agent/run \
  -H 'Content-Type: application/json' \
  -d '{"message":"Compare LangChain and LangGraph using official sources and save a Markdown report."}'
```

`-N` disables curl's output buffering. Read the session ID from `metadata`, observe operations and wait for `done` or `error`. To continue, send another request:

```json
{
  "session_id": "<session UUID from metadata>",
  "message": "Extend the previous comparison with a discussion of persistence."
}
```

This starts a new execution, loading available persisted memory and recent documents. It is not resuming the earlier execution's in-memory control flow.

### 4.3. History and artifact API

| Method | Path | Purpose |
|---|---|---|
| POST | `/agent/run` | Start an SSE research execution. |
| GET | `/sessions` | Browse sessions. |
| GET | `/sessions/{session_id}` | Retrieve session metadata and saved summary. |
| GET | `/sessions/{session_id}/executions` | List executions, newest first. |
| GET | `/executions/{execution_id}` | Retrieve persisted run details. |
| GET | `/executions/{execution_id}/steps` | Retrieve ordered finished steps. |
| GET | `/executions/{execution_id}/artifacts` | Retrieve artifact metadata for the run. |
| GET | `/artifacts/{artifact_id}` | Inspect one artifact. |
| GET | `/artifacts/{artifact_id}/download` | Download the verified local file. |

Use Swagger for history endpoints and a streaming-capable client for live research. The final download link should be constructed by the application using the artifact ID, not guessed by the model. No browser frontend is required to exercise these endpoints.

---

## 5. Problems, Solutions & Lessons

### 5.1. A fixed token reserve did not protect synthesis

**Problem.** The Phase 1.2 failure showed that the next input could exceed the remaining global allowance despite reserving a final iteration.

**Solution.** Estimate complete input before every research/synthesis request; cap output dynamically against remaining budget and context window. Preserve reactive checks using reported usage. Attempt recovery compression only when synthesis cannot fit and older context is eligible.

**Limit.** Estimates are approximate, opaque reasoning is excluded, and the minimum output policy cannot guarantee a complete answer. The reserve still may be insufficient.

### 5.2. Summarization can consume the resources it is intended to save

**Problem.** Compressing all accumulated context whenever it grows would introduce extra calls and could make the next invocation unaffordable.

**Solution.** Keep a recent protected window, use a threshold and attempt limit, estimate compression only after reserving the projected follow-up, and accept a candidate only if it reduces the active context. Count every attempted compression separately and accumulate returned usage.

**Lesson.** Context-size reduction and net token-cost reduction are different metrics. A summary is useful only if its subsequent savings or quality benefits justify its own cost.

### 5.3. Streaming events arrive out of logical order

**Problem.** Concurrent tool results can complete before earlier requested calls. Using arrival order as historical order would produce a misleading timeline and could break tool-call replay.

**Solution.** Allocate operation IDs and sequences before executing the batch. Publish actual starts/outcomes, reconstruct history by sequence, and preserve provider call order for function result replay.

### 5.4. HTTP 200 does not mean a streamed execution succeeded

**Problem.** Once SSE headers are sent, the server cannot return a different HTTP status for a later model or persistence error.

**Solution.** Prefetch the first frame so startup errors can still use HTTP status codes. After streaming begins, use terminal `done`/`error` events. `done` is emitted only after final persistence succeeds; clients must treat premature EOF as an interrupted/unknown outcome and may consult history using the metadata IDs.

### 5.5. Disconnects can interrupt both producers and cleanup

**Problem.** Closing a response does not automatically ensure a separate producer task is stopped, or that its database record is finalized. Starlette's cancelled request scope can interrupt awaits during cleanup.

**Solution.** Explicitly close the nested async generators, cancel the producer, await it with `gather(return_exceptions=True)`, and shield cleanup with AnyIO. Use a locked terminal write to avoid overwriting a successful commit.

**Limit.** Cleanup is best effort, not crash recovery. A process kill or database outage can prevent failure persistence.

### 5.6. Saving every step during research would hold or repeatedly open transactions

**Problem.** External providers dominate execution time and may be slow or unreliable. A database transaction spanning research is unnecessary for final-history consistency.

**Solution.** Commit `RUNNING` early, collect finished operation metadata in memory, and finalize a usable result and child rows together. This borrows PKB's persistence-on-completion design but adds an initial durable run identity. A failed run keeps status and termination reason without child history.

### 5.7. Session summary updates may overwrite one another

**Problem.** Two background jobs can read the same old summary, independently produce different updates, then overwrite each other's changes.

**Solution.** Acquire a per-session lock before reading the latest summary and keep it through generation and writing. Release database scopes during provider calls. Track tasks and cancel them during shutdown.

**Limit.** The lock is local to one process. It does not coordinate several workers, provide durable retries or eliminate stale reads by a newly starting research execution.

### 5.8. Generated report links were not reliable

**Problem.** The model previously returned an invalid `https://` link, and later manual validation discussions reported a sandbox-style link issue. The model does not own application storage or download routing.

**Solution.** Publish typed artifact metadata, persist it, serve a verified download path and guide the model to confirm creation and describe the document instead of fabricating links. Ensure the guidance is actually present in `SYSTEM_PROMPT`.

**Limit.** Prompt-following and report content quality are not formally guaranteed. Files generated before a failed run can remain on disk without an artifact row.

---

## 6. Validation

### 6.1. Automated checks

The final release PR #9 records **272 passing tests**, including the PostgreSQL integration test against an isolated database. OpenAI and Tavily were mocked. It records mypy passing across 112 source files. Ruff reported 51 line-length findings and one import-order finding; the release diff whitespace check also reported findings. These are the published release results, not a new test execution performed while writing this document.

| Check | Release result |
|---|---|
| pytest | 272 passed |
| PostgreSQL integration | Passed in final release validation |
| mypy | Passed (112 source files) |
| Ruff lint | 51 line-length findings, one import-order finding |
| `git diff --check` | Whitespace findings |
| Ruff format | No final release result verified here |

The earlier PR #7 reported 259 passed and one skipped, with the isolated database test not enabled. PR #8 reported 271 passed with the same test skipped. The final 272 result supersedes those intermediate counts. Earlier Windows Application Control issues included blocked standalone pytest/mypy launchers and SQLAlchemy's compiled `_cache_key_cy` module during a rerun; these are environment blockers, not evidence that the final suite failed.

Relevant test modules include `test_token_management.py`, `test_research_context.py`, `test_agent_streaming.py`, `test_publisher_events.py`, `test_execution_persistence.py`, `test_history_api.py`, `test_session_memory.py`, and the existing loop, tool executor, provider adapter and observability suites.

```bash
uv run python -m pytest
uv run ruff check .
uv run ruff format --check .
uv run python -m mypy
git diff --check
```

To reproduce the PostgreSQL integration test, configure `ARA_TEST_DATABASE_URL` for an isolated test database before running the suite. Verify the migration and database lifecycle separately from mocked provider interactions.

### 6.2. Manual checks and observed measurements

The prior Phase 1.3 validation handoff described 13 manual scenarios covering persistence, streaming, artifacts, session memory, token budgets, compression, limits, cancellation, provider failure, timeout and restart. The exact raw traces for all 13 scenarios were not recovered for this document; the following values are reported observations from that handoff, not independently reconstructed benchmarks.

| Reported observation | Interpretation and evidence boundary |
|---|---|
| 66.93% context reduction | Reported reduction of active context in a compression test; not a net cost saving across all calls. |
| Five concurrent tools | Observed bounded concurrency consistent with the default batch permit limit. |
| Less than 0.3% overhead | Reported agent-level overhead in observed runs, not a general service latency bound. |
| 1.8 s memory follow-up | Reported follow-up duration; no controlled no-memory comparison was recovered. |
| Timeout approximately 27 ms over limit | Reported deadline observation; cancellation/cleanup can add elapsed time. |
| Sandbox-style artifact link | Reported prompt/output issue motivating application-owned downloads and the final prompt guidance. |

The persisted trace should be verified against both IDs and sequence rather than expecting event completion order to match history order. Agent timing covers the agent loop, not every service-level database or streaming action. Background memory generation is outside the completed run's aggregate timing and usage. Consequently, these measurements must not be interpreted as total HTTP latency or all provider spend.

### 6.3. Recommended regression scenarios

| Scenario | Expected invariant |
|---|---|
| New session, direct answer | Metadata IDs resolve in history after `done`; zero tool counts are valid. |
| Calculator and concurrent searches | Tool operation IDs correlate; batch wall time is not summed individual time. |
| Full research/report | Valid artifact event, committed metadata and successful download after `done`. |
| Follow-up with session ID | New execution in same session; available summary and bounded document context loaded. |
| Context compression | Older groups replaced only by a valid, smaller summary; recent groups preserved. |
| Insufficient output capacity | Avoid unaffordable research call; synthesize if affordable, otherwise terminal failure. |
| Iteration/tool limit | Usable partial synthesis when budgets permit; no unresolved tool exchange replay. |
| Provider or DB failure | Safe terminal error after headers; failed record where cleanup succeeds; no partial child commit. |
| Client disconnect | Producer cancelled and awaited; failed/cancelled reason persisted if not already terminal. |
| Server restart | Persisted session, executions and artifacts remain accessible if database and files survive; in-memory jobs do not. |

These are reproducible checks, not a claim that each was independently rerun during documentation. No new code or repository edits were made.

---

## 7. Interview Preparation

### Q1. Why is agent token budgeting more complex than conversation token counting?

Agent calls replay structured tool schemas, model outputs and observations. Each invocation has a context limit and an output cap, while the run also has a cumulative budget. Replayed context consumes input tokens repeatedly. The application estimates the complete request before admission and reconciles against provider usage afterward.

### Q2. Can tiktoken count JSON?

Yes, after serialization to a string. That counts tokens in the chosen representation, not necessarily the provider's internal formatting. ARA uses compact JSON, ordinary encoding, excludes encrypted reasoning ciphertext from the estimate, and retains a safety margin.

### Q3. What determines the output budget?

The minimum of the remaining run allowance minus estimated input and margin, the context window minus the same reservation, and the configured maximum output. Normal research first subtracts the synthesis reserve. The result must also meet the minimum output threshold.

### Q4. Why keep both proactive and reactive checks?

Proactive admission reduces predictable overspending. Local estimates are not exact and actual model usage may differ. The post-call check enforces the application policy based on reported usage, even if an overspend has already occurred.

### Q5. Why not discard all old search results after fetching pages?

The next action is not predetermined and some search results may contain unexplored useful sources. ARA compresses older complete exchanges and protects recent ones, avoiding a rigid research workflow and preserving tool-call/result integrity.

### Q6. How do you know compression is useful?

The application validates that the output is completed, nonempty, free of tool calls and smaller in estimated active-context tokens. It also budgets the next invocation before spending on the summary. Size reduction alone does not prove semantic quality or net cost savings.

### Q7. What is the distinction between an agent iteration and a compression invocation?

`iterations` counts research and synthesis calls. `context_compressions` counts attempted in-run summary invocations. Both consume run resources, but compression is controlled through a separate limit. SDK retries can further increase network attempts without changing those logical counters.

### Q8. Why not hold one database session for the whole SSE response?

The agent may wait on external services for a long time. Keeping a transaction or connection open throughout that period is wasteful and creates unnecessary coupling. Short transactions establish the durable RUNNING identity and atomically finalize usable results.

### Q9. What is the difference between flush and commit?

Flush issues SQL for pending changes inside the current transaction and can populate generated IDs. Commit makes the transaction durable. A later rollback can undo flushed changes that have not committed.

### Q10. How does SQLAlchemy differ from the Spring Data approach used in PKB?

Both implement ORM/unit-of-work concepts. ARA explicitly creates async sessions and repositories, manages transaction scopes in services, and uses Alembic for migration versions. Spring Data can generate repository implementations and Spring can manage transactions through annotations and proxies. The underlying responsibility for coherent transaction boundaries remains the same.

### Q11. Why use SSE instead of returning a final JSON response?

Research is long-running and involves observable intermediate operations. SSE delivers server-to-client progress over one HTTP response without requiring bidirectional communication. The application streams typed lifecycle events, not individual model output tokens.

### Q12. How can a client match concurrent events correctly?

Every operation has a stable step ID and execution-wide sequence. Start and outcome share that identity. Live clients update by ID, and history uses sequence; provider tool call IDs separately maintain model protocol correspondence.

### Q13. What makes `done` different from `llm_completed`?

A completed model invocation does not guarantee successful research or storage. `done` represents a usable agent result after the final database transaction commits. Later failures after SSE headers use the terminal `error` event, not a new HTTP status.

### Q14. How do you handle client disconnects?

Close the streaming generators explicitly, cancel and await unfinished producer tasks, and use shielded cleanup for failure persistence. Lock the execution row and require RUNNING for terminal updates so a successful commit cannot be overwritten by cancellation.

### Q15. Are generated files part of the database transaction?

No. Metadata and related records commit together, but local file writes are outside PostgreSQL's transaction. A file can remain after a failed execution. Downloads use persisted references and verified paths.

### Q16. How does a session remember previous research?

A new execution loads the persisted rolling summary and recent readable artifacts within a local token allowance. The background summary combines the latest saved memory with the newly committed request, result, run summary and artifacts. This is explicit context construction, not automatic model memory or RAG.

### Q17. How do concurrent summary updates avoid lost changes?

A per-session asyncio lock encloses reading the latest summary, model generation and writing the result. Database scopes are short. Different sessions can update concurrently. This provides process-local serialization only; durable distributed coordination remains future work.

### Q18. Can ARA resume an interrupted execution?

Not yet. ARA can start new executions in the same research session and retrieve committed history. It does not checkpoint and restore the exact in-progress loop state. That requires more advanced workflow persistence and recovery.

---

## Phase 1.3 — Final Status

Phase 1.3 completes the transition from a bounded stateless research loop to a context-aware, persistent and observable single-agent application. It introduces local structured token estimation, proactive budget decisions, in-run compression, PostgreSQL execution history, an SSE lifecycle protocol, artifact downloads and rolling session memory. The final release reports 272 passing tests including isolated PostgreSQL integration.

**Known limitations**

- Local estimation remains approximate. A safety margin and a fixed synthesis reserve cannot guarantee successful generation or prevent every provider-reported overspend.
- Compression and session summarization are lossy; no factuality or retrieval-quality evaluation is implemented.
- Recent document selection is recency-based and can omit oversized files. There is no vector search or RAG in this phase.
- Failed/cancelled runs retain terminal metadata when cleanup succeeds, not a complete durable intermediate trace; interrupted runs can leave RUNNING records or orphan files.
- The publisher is in-memory and unbounded. Streaming does not replay missed events and does not stream model text deltas.
- Background memory updates are eventually consistent, non-durable, and coordinated only inside one process. Separate workers may overwrite each other's summaries.
- Local storage is not transactionally atomic with PostgreSQL; object storage, cleanup/reconciliation and user-level authorization remain future work.
- Runtime report guidance must be included in `SYSTEM_PROMPT`; prompt adherence and citations are not guaranteed.
- Published release lint and whitespace findings remain. The README at the reviewed commit still describes some implemented capabilities as planned/in progress; this document does not modify it.

**Next phase** · Phase 1.4 — Model Context Protocol (MCP): expose and consume standardized tool capabilities while reusing the existing validated tool execution infrastructure. LangGraph and durable workflow checkpointing remain Level 2 work.

### Documentation provenance

The main implementation reference is the Phase 1.3 release PR #9 at the head commit listed above. The final source of the agent, policy, estimator, research/execution state, summary service, publisher, event DTOs, service orchestration, execution/session/artifact services, database infrastructure, repository base and persistence entities was inspected. The PR's published description and included PRs #7/#8 supply release validation and additional endpoint/schema details. Prior project discussions establish design motivation and reported manual measurements; complete raw manual logs were not recovered. Code fragments and worked numerical examples are explanatory excerpts, not separately executed code. No repository files were changed, and the PR was open when inspected.
