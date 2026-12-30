# ARA — Research Reliability & Execution Hardening

[Back to the README](../README.md)

**Milestone** · Research reliability fixes after Level 1 and Productization I  
**Branch** · `fix/research-reliability`  
**Date** · December 30, 2026  
**Reviewed revision** · [8fc76428f0015a83712b925fe9e96e37e85b53f0](https://github.com/Peibolardo/autonomous-research-assistant/commit/8fc76428f0015a83712b925fe9e96e37e85b53f0)  
**Previous milestone** · [Productization I](productization.md)  
**Next milestone** · Phase 2.1 — LangGraph Fundamentals

This is a supplementary maintenance milestone, not a numbered learning phase. It strengthens the custom autonomous agent before introducing an orchestration framework. The branch comparison against `main` at `5777abde43fd28aa49f7d46d16cab26b4fa1c1e7` contains nine commits and 23 changed files. The documentation reconciles the supplied development brief with the final code and regression tests; examples are educational excerpts, not proposed application changes.

## Quick index

| Topic | Section |
| --- | --- |
| Why the agent needed stronger controls | [1. Motivation](#1-motivation-and-original-problems) |
| Temporary developer instructions | [2. Dynamic execution constraints](#2-dynamic-execution-constraints) |
| Admission, repetition, concurrency and call IDs | [3. Research tool-call limits](#3-research-tool-call-limits) |
| Adaptive tool output budgets | [4. Adaptive tool output token allocation](#4-adaptive-tool-output-token-allocation) |
| Preserving structured JSON | [5. Shared and structured truncation](#5-shared-and-structured-truncation) |
| Sliding window, release and rollback | [6. Proactive context compression](#6-proactive-context-compression) |
| Reasoning effort and evidence | [7. Compression reasoning and evidence preservation](#7-compression-reasoning-and-evidence-preservation) |
| Synthesis reserve and evaluator | [8. Execution and evaluation budget protection](#8-execution-and-evaluation-budget-protection) |
| Structured synthesis, documents and failures | [9. Structured synthesis and deterministic artifact generation](#9-structured-synthesis-and-deterministic-artifact-generation) |
| SSE, metrics and storage | [10. SSE, metrics and persistence](#10-sse-metrics-and-persistence) |
| Tests, CI and manual research | [11. Testing and manual validation](#11-testing-and-manual-validation) |
| Defaults and future work | [12. Configuration reference and future work](#12-configuration-reference-and-future-work) |

---

## 1. Motivation and original problems

Level 1 taught us to implement model/tool iteration, state, context budgeting, concurrency, persistence, SSE, automated report evaluation and MCP integration from first principles. Productization made ARA deployable and manageable locally. The next step was going to be LangGraph, but real research exposed interactions that unit tests of individual components had not made obvious.

A researcher does not consume resources in a linear way. A single model invocation might discover several sources, request multiple web pages and return a large batch of results. Those results become input to subsequent calls. The same text can be charged repeatedly as it remains in the context. If the context has grown too large by the time the agent considers compression, compression itself needs to consume additional tokens and may no longer be affordable.

| Observed problem | Underlying mechanism | Reliability change |
| --- | --- | --- |
| Too many early tool requests | The model chooses operations without knowing the remaining execution allowance | Temporary constraint instructions and deterministic per-iteration admission |
| Rapid context growth | Each tool may independently return thousands of tokens | Per-tool output cap plus adaptive aggregate batch cap |
| Compression starts too late | Recent context was protected by iteration count even when enormous | Proactive budget check and conditional release of whole recent batches |
| Incomplete compression | Limited generated-token allocation also pays for reasoning | Dedicated summary configuration with reasoning none and a higher summary cap |
| Synthesis produces text but no report file | Final model turn deliberately has no tools | Structured deliverable classification plus application-controlled document generation |
| Evaluator spends final-answer resources | Evaluation has separate limits but shares the execution's model usage | Pass the remaining research budget into EvaluationService |
| Duplicate report text in conversation | Document content and presentation response are not separate | Prompt guidance and structured synthesis summary, used after successful new finalization |

These concerns belong to **agent harness engineering**: the model proposes actions and interprets evidence; the surrounding software controls execution, validates results, manages context and resources, observes operations and persists outcomes. A better prompt can guide planning, but cannot replace deterministic application constraints.

### High-level research flow after the fixes

```mermaid
flowchart TD
    A[Fresh AgentState] --> B[Build research context and dynamic tool definitions]
    B --> C[Calculate research invocation budget]
    C --> D{Compression eligible?}
    D -->|Yes| E[Reserve follow-up capacity and attempt summary]
    D -->|No| F[Rebuild context and estimate budget]
    E --> F
    F --> G{Affordable research call?}
    G -->|No| S[Reserved synthesis or existing-artifact completion]
    G -->|Yes| H[LLM research invocation]
    H --> I{Completed response requests tools?}
    I -->|No tools| N[Natural completion]
    I -->|Tools, within remaining budget| J[Admit by repetition and call budget]
    J --> K[Execute admitted batch and cap individual outputs]
    K --> L[Allocate aggregate output budget; map results]
    L --> M[Record complete iteration and evidence]
    M --> V{New research artifact?}
    V -->|Yes| W[Budgeted evaluation]
    W -->|Accepted| N
    W -->|Not accepted or skipped| X{Tool budget exhausted?}
    V -->|No| X
    X -->|Yes| S
    X -->|No| B
    S --> T[Structured response or document]
    T --> U[Save new synthesized artifact if needed]
    U --> Z[Partial result with termination reason]
```

This diagram condenses the normal flow. Provider failures, unsupported response states, hard budget violations, deadlines and iteration-limit exits have their own paths. An incomplete research response caused by max_output_tokens goes to synthesis without replaying the incomplete output. If a valid report already exists when another research invocation cannot fit, the agent can return artifact completion rather than spend more tokens.

---

## 2. Dynamic execution constraints

### 2.1. Instructions versus enforcement

The LLM is not the owner of the run budget. It does not inherently know that the application will stop after ten research/synthesis invocations or that fewer tool calls remain. Previously it could request a large batch with no awareness of the remaining allowance, resulting in unnecessary rejections or waste.

ARA now supplies a dynamically generated developer message for every tool-enabled turn. The relevant methods in [Agent.py](../backend/app/agents/Agent.py) are `_build_execution_state_context()` and `_build_research_context()`.

The former derives values from ExecutionState and AgentExecutionPolicy:

```python
# Reserve the final iteration for synthesis.
execution_limit = self.agent_config.max_iterations - 1

# The state still tracks the previously completed/admitted iteration.
current_iteration = execution.iteration + 1
remaining_iterations = max(0, execution_limit - current_iteration)

remaining_tool_calls = self.execution_policy.get_remaining_tool_calls(execution)
available_tool_calls = self.execution_policy.get_available_iteration_tool_calls(
    execution
)
```

The generated instructions include:

- Current research iteration and research-iteration limit.
- Remaining research iterations **after this turn**.
- Remaining global research tool calls.
- Maximum calls allowable in the current turn.
- Notice that final synthesis is reserved separately.
- Prioritize relevant, high-value calls; avoid redundant searches.
- Determine whether a direct response or a standalone document is appropriate.
- Use document_generation before finishing when the user requests a report or the objective warrants an artifact.
- Avoid duplicate documents unless revision is necessary; summarize saved reports in chat rather than reproducing them.
- Provide findings directly if document generation fails.

For example, with defaults, after three research turns and 14 admitted tool calls:

```text
Current execution constraints:

- Research iteration: 4 of 9.
- Remaining research iterations after this turn: 5.
- Remaining tool calls: 6.
- Maximum tool calls permitted in this iteration: 5.
- Final synthesis is reserved separately.
```

This is information available to the model for planning, not the boundary itself. Even if the LLM ignores the message and requests seven calls, the backend admits at most five, subject to repetition constraints.

### 2.2. Temporary context, not persistent history

```python
context = state.research.build_context(after_compression=after_compression)

# Optional repetition warning and penultimate research-turn instructions.
# These also belong only to the current request.

context.append({
    "role": "developer",
    "content": self._build_execution_state_context(state.execution),
})
return context
```

The temporary messages are appended to a newly built request context, not to the underlying ResearchState collections. The agent stores the completed response output items and matching tool results via register_iteration; it does not append the request-side constraints to that batch.

This distinction prevents the next invocation from receiving several contradictory historical budget messages. The next request obtains new constraints computed from actual counters. After potential context compression, the research context is rebuilt and estimated again.

```text
Persistent run context                          Temporary request additions
----------------------                          ---------------------------
User objective                                  Repetition warning (if needed)
Session memory                                  Pre-synthesis warning (last research turn)
Previous artifact reference context             Current execution constraints
Accumulated research summary                    |
Older unsummarized batches                      |
Protected recent batches                        |
Evaluator feedback                              |
            |                                   |
            +-------------> LLM request <-------+
                               |
                Only response items + matching tool outputs
                become new recorded iteration items.
```

ExecutionState tracks counters and lifecycle; ResearchState tracks information relevant to the task. This separation is already valuable in the custom loop and will carry naturally into graph orchestration.

---

## 3. Research tool-call limits

### 3.1. Four independent controls

| Policy | Default | Meaning |
| --- | ---: | --- |
| Global research tool calls | 20 | Admitted execution attempts across the run; failures still count |
| Tool calls per research iteration | 5 | Maximum admitted from one model response |
| Identical calls | 3 | Maximum attempts for one normalized tool fingerprint |
| Concurrent calls | 5 | Maximum overlapping executions within a compatible batch group |

A maximum of five concurrent calls does not mean only five calls can ever be requested or executed. Admission limits control how many calls are allowed; concurrency controls how many admitted calls overlap in time. Likewise, a repeated call can be blocked even if global capacity remains.

AgentExecutionPolicy computes the remaining global allowance as:

```python
return max(0, self.config.max_tool_calls - state.tool_calls_count)
```

The effective per-turn allowance is:

```python
return min(
    self.config.max_tool_calls_per_iteration,
    self.get_remaining_tool_calls(state),
)
```

The older `exceeds_tool_budget()` helper still exists on the policy in this snapshot, but the normal modified admission flow uses the remaining/available methods instead of treating an oversized requested batch as an all-or-nothing rejection.

### 3.2. Admission and repetition

The original idea of rejecting an entire batch when it exceeded its global limit is inefficient: there may still be useful admissible work. The new flow accepts calls in request order up to the allowance.

```python
batch = ToolBatch()
admitted_counts: Counter[str] = Counter()
available_calls = self.execution_policy.get_available_iteration_tool_calls(state)

for tool_call in tool_calls:
    fingerprint = ToolUtils.get_tool_fingerprint(tool_call)

    if self.execution_policy.exceeds_repetition_limit(
        state, fingerprint, admitted_counts[fingerprint]
    ):
        batch.repetition_detected = True
        batch.rejected_results[tool_call.call_id] = (
            ToolUtils.build_repetition_result(tool_call)
        )
    elif len(batch.allowed_calls) >= available_calls:
        batch.rejected_results[tool_call.call_id] = (
            ToolUtils.build_rejected_result(tool_call)
        )
    else:
        batch.allowed_calls.append(tool_call)
        admitted_counts[fingerprint] += 1
```

This excerpt from Agent._prepare_tool_batch uses normalized fingerprints from ToolUtils: tool name plus JSON arguments parsed and serialized with sorted keys and compact separators. Raw argument text is used if JSON parsing fails. Thus equivalent key orders/whitespace can be recognized; this is syntactic normalization, not semantic duplicate detection.

The repetition check counts previously admitted attempts **and** occurrences admitted in the current batch. Without the latter, three identical calls in the same response could all pass a check against the unchanged persistent counter.

The order matters: a repetition violation receives repetition feedback even if the remaining budget is exhausted. A call rejected by repetition does not occupy an admitted slot; the next distinct call may still be admitted.

### 3.3. Rejected calls and protocol correctness

ToolBatch now holds `allowed_calls`, `rejected_results: dict[str, ToolResult]` and `repetition_detected`. The rejection dictionary is keyed by original call ID, not by fingerprint. Distinct tool calls can have equal fingerprints but must preserve separate protocol identities.

| Rejection | Result | Counted as executed? |
| --- | --- | --- |
| Repetition | Failed result explaining identical-call limit | No |
| Global/per-turn allowance | Failed result explaining available tool limit | No |
| Admitted call with tool error | Failed result from executor | Yes |
| Admitted call completes | Success with output | Yes |

Example: a model requests five distinct operations in a turn but three research calls remain. The agent executes the first three, returns two rejection results and retains all five original call IDs. For a replayed model response containing function calls, each call must have a matching function_call_output. Simply removing blocked calls' outputs would leave dangling references and create inconsistent or rejected model input.

```mermaid
sequenceDiagram
    participant L as Model
    participant A as Agent / policy
    participant B as ToolBatchExecutor
    L->>A: Calls c1,c2,c3,c4,c5
    A->>A: Admit c1,c2,c3; reject c4,c5
    A->>B: Execute admitted calls only
    B-->>A: Results keyed by c1,c2,c3
    A->>A: Merge with rejected results by call ID
    A->>A: Record full response + outputs in original order
    A->>L: Reserved synthesis, tools=[]
```

The final code merges the dictionaries and iterates over the original response.tool_calls. Metrics distinguish completed, failed and rejected outcomes. Rejected calls contribute to the observed outcome count, but not state.tool_calls_count or tool start events.

The concurrency executor remains unchanged in architecture: consecutive compatible calls are grouped, an asyncio.Semaphore bounds overlap, gather returns results in submitted order, and exclusive tools run sequentially. Expected tool failures do not cancel siblings; unexpected failures or cancellation clean up outstanding tasks.

### 3.4. Transition immediately after exhaustion

Once the admitted batch completes, all results are recorded before checking remaining global tool calls. If the remaining allowance is zero, the next operation is reserved synthesis with reason TOOL_CALL_LIMIT; there is no need to make an additional research model call just to discover that it cannot execute more tools. If a newly created artifact passes evaluation before that check, the existing evaluation-passed return path takes precedence.

There are also earlier exits: a response that has no tools is a natural completion, and one that has reached the token reserve can go straight to synthesis before replaying or executing its requested calls. The one-output-per-call rule applies to calls whose response items are actually replayed. A discarded incomplete or over-budget response is not added as an unmatched function-call batch.

---

## 4. Adaptive tool output token allocation

### 4.1. Why both caps are needed

A per-tool limit of 4,000 tokens prevents one unbounded page extraction from flooding the model. But five individually legal outputs could still contribute 20,000 tokens in one iteration. A second cap limits the aggregate successful tool output text passed back to the model (12,000 by default).

The alternative of splitting 12,000 equally into five predetermined shares wastes capacity on small outputs. A calculator may need only a few tokens; a web page may have substantially more useful material. Response sizes are available only after tools run, so allocate adaptively afterward rather than estimating them from tool names.

### 4.2. Three token quantities

ToolResult adds two measured fields, not a third serialized allocation field:

```python
# Count the raw tool output and the text carried by this result, respectively.
original_output_tokens: int = Field(default=0, ge=0)
output_tokens: int = Field(default=0, ge=0)
```

| Quantity | Where it exists | Meaning |
| --- | --- | --- |
| Original output tokens | ToolResult.original_output_tokens | Token count before executor truncation |
| Individual-capped output tokens | Original successful ToolResult.output_tokens | Actual count of serialized text returned from executor |
| Allocated token allowance | Policy's call-ID-to-int mapping | Maximum permitted text for each result in the current batch |
| Actual batch-bounded output | Context copy's ToolResult.output_tokens | Recounted after further truncation; may be smaller than allocated |

The original here means the execution result **after** individual truncation, not an unrestricted raw tool response stored forever. Internal metadata is excluded from serialization by default and is not included in the text output count.

### 4.3. Algorithm

```mermaid
flowchart TD
    A[Admitted calls] --> B[ToolBatchExecutor]
    B --> C[ToolExecutor: count raw output]
    C --> D[Apply individual cap and recount]
    D --> E[Original execution results]
    E --> F[Successful result sizes by call ID]
    F --> G[Sort smallest to largest]
    G --> H[Allocate from remaining budget / tools]
    H --> I[Clone only results that need shrinking]
    I --> J[LLM context copies]
    E --> K[Evidence, metrics, artifact and discovery metadata]
    J --> L[Replay in original call order]
```

The actual policy from AgentExecutionPolicy.allocate_tool_output_budget():

```python
remaining_budget = self.config.max_tool_batch_output_tokens
remaining_tools = len(output_sizes)
allocations: dict[str, int] = {}

# Allocate smaller outputs first to redistribute unused capacity.
ordered_outputs = sorted(output_sizes.items(), key=lambda item: item[1])

for call_id, output_tokens in ordered_outputs:
    available_tokens = remaining_budget // remaining_tools

    allocated_tokens = min(
        output_tokens,
        available_tokens,
        self.config.max_tool_output_tokens,
    )
    allocations[call_id] = allocated_tokens
    remaining_budget -= allocated_tokens
    remaining_tools -= 1

return allocations
```

The algorithm is a size-aware fair-share allocation. It uses integer division and redistributes unused capacity from a smaller result to the next remaining outputs. It never gives a tool more than its measured size or the per-tool cap. The sum of allocated budgets cannot exceed the batch maximum. Allocation is O(n log n) for sorting; the loop is linear. Empty successful-output sets produce an empty mapping without division.

### 4.4. Worked example

Use a small illustrative batch with global allowance 12,000 tokens and individual cap 4,000. The five successful outputs are:

| Call (submitted order) | Individual-capped size | Fixed equal share (2,400) | Adaptive allowance |
| --- | ---: | ---: | ---: |
| A (web fetch) | 4,000 | 2,400 | 3,800 |
| B (calculator) | 100 | 100 | 100 |
| C (web fetch) | 4,000 | 2,400 | 3,800 |
| D (search) | 700 | 700 | 700 |
| E (web fetch) | 3,600 | 2,400 | 3,600 |
| **Total** | **12,400** | **8,000** | **12,000** |

Walkthrough:

1. Sort by size: B 100, D 700, E 3,600, A 4,000, C 4,000. Stable sorting retains original relative order for equal sizes.
2. B: 12,000 / 5 = 2,400; consumes 100. Remaining 11,900.
3. D: 11,900 / 4 = 2,975; consumes 700. Remaining 11,200.
4. E: floor(11,200 / 3) = 3,733; consumes 3,600. Remaining 7,600.
5. A: 7,600 / 2 = 3,800; consumes 3,800. Remaining 3,800.
6. C: consumes 3,800. Remaining zero.

Equal fixed shares throw away 4,000 tokens of potentially useful capacity. Adaptive allocation uses that space; the actual text after truncation can be smaller due to JSON structure/token boundaries.

Sorting controls only allocation. The model still receives A, B, C, D, E in original call order. This matters for human-readable execution traces and call/result correlation.

### 4.5. Working copies and evidence

Agent._apply_tool_batch_budget() collects output_sizes from successful results only. It passes through failed results and successful results already fitting their allowance. Oversized results are shortened using ToolUtils and copied:

```python
allocated_results[result.call_id] = result.model_copy(
    update={
        "output": truncated_output,
        "output_tokens": self.token_estimator.count_tokens(truncated_output),
        "truncated": True,
    }
)
```

If safe structured truncation is impossible at the smaller allocation, the agent uses empty text in the context copy, retaining the underlying successful outcome. That is different from failure during the executor's individual truncation stage, which returns an unsuccessful ToolResult.

The agent uses the original execution result for ToolMappers.map_research_evidence(), map_generated_document(), map_tool_metrics() and registering discovered MCP metadata. It uses the bounded copy when mapping function_call_output into the new iteration.

Thus the evaluator can receive evidence richer than the model's replayed batch text, within its own evidence budget. It is not guaranteed to have the original full web page: the individual cap has already been applied. Nor is the complete recorded ResearchState.execution_history necessarily raw tool content. It records the bounded iteration items that the agent actually registered; that list is independent of later context compression, not an archival dump of every remote response.

The 12,000-token cap limits successful **output strings**. It excludes failed/rejected-result error strings, function-call arguments (which can include a report), reasoning items, wrapper JSON, model messages, schema and tool definitions. Whole-request estimation is still essential. Actual token consumption and monetary cost must not be inferred simply from the sum of tool output tokens.

---

## 5. Shared and structured truncation

The truncation mechanism previously lived in ToolExecutor. The new shared [ToolUtils.py](../backend/app/tools/ToolUtils.py) permits the executor and the agent's batch-budget path to apply the same rules without duplication.

### 5.1. Plain text and JSON content

ToolUtils first tries json.loads. If parsing fails, the value is treated as plain text and truncated with TokenEstimator. For a JSON dictionary containing a string content property (web retrieval and normalized remote MCP content), the method preserves other fields.

For example:

```json
{
  "url": "https://example.com/article",
  "content": "Long article content ..."
}
```

Rather than cut arbitrary characters from the serialized object, it sets content to an empty string, measures the JSON wrapper, and reserves the remaining allowance for content. It serializes the whole result again and measures the token count. If too large, it reduces the content allowance further and retries.

```python
parsed_result["content"] = ""
metadata_tokens = estimator.count_tokens(
    json.dumps(parsed_result, ensure_ascii=False)
)
available_content_tokens = max(0, max_tool_output_tokens - metadata_tokens)

# After truncating content, serialize and recount; reduce again if needed.
```

The recount is necessary because quotes, newlines and backslashes may be escaped in JSON, and token boundaries depend on the serialized representation. Truncating the field to a nominal number of tokens does not prove that the entire JSON text meets the cap.

If no content can be retained and the wrapper still exceeds the limit, the utility raises ToolExecutionError rather than return malformed JSON. Arbitrary JSON structures that do not match a supported truncation pattern also fail safe rather than being sliced blindly.

### 5.2. Ranked web-search results

Web search returns a query and a ranked array of items, each with a title, URL and snippet.

```json
{
  "query": "example research question",
  "results": [
    {"title": "First source", "url": "https://example.com/first", "snippet": "Primary evidence"},
    {"title": "Second source", "url": "https://example.com/second", "snippet": "Long secondary excerpt"}
  ]
}
```

The new logic detects a results list whose entries are dictionaries with string snippets. It counts the complete serialized object. If oversized, it tries to shorten the last (lowest-ranked) snippet by the observed excess. If shortening no longer progresses, or the snippet is empty, the last result is removed. It repeats and recounts until the object fits or no sources remain. The query wrapper itself could still be too large, in which case truncation fails.

The ordering and source links of retained results remain intact. Those metadata are often more useful than long low-ranking snippets because later web_fetch calls require URLs. Nevertheless, source ranking by the search provider is not guaranteed relevance to the detailed user request. A rare but important result may be lost.

```text
Large search result
  source 1: preserve title, URL, snippet
  source 2: preserve title, URL, snippet
  source 3: reduce snippet first
              ↓ if still too large
            remove source 3
              ↓
            reduce source 2 if necessary
```

The approach is deliberately deterministic, cheap, and understandable. It is not semantic reranking, query-aware sentence extraction, or a full RAG pipeline. These are future techniques for retaining high-information-density evidence rather than merely the highest-ranked or shortest text.

---

## 6. Proactive context compression

### 6.1. Sliding window and the protected-iteration problem

Phase 1.3 established separate research collections:

| Collection | Meaning |
| --- | --- |
| summary | Accumulated semantic summary of replaced older context |
| unsummarized_items | Ordered older items eligible for summarization |
| recent_iterations | Complete recent batches protected by iteration count |
| execution_history | Recorded iteration items unaffected by subsequent summary replacement |
| evidence / generated documents | Additional run-local material used for evaluation and artifact tracking |

ResearchState.register_iteration() appends a copy of the complete batch to recent_iterations and records the iteration in execution_history. When the number of recent batches exceeds the configured count, it moves the oldest into unsummarized_items.

```python
def release_oldest_iteration(self) -> None:
    if self.recent_iterations:
        oldest_iteration = self.recent_iterations.pop(0)
        self.unsummarized_items.extend(oldest_iteration)
```

This preserves order and moves the full iteration response plus its tool outputs. Individual message removal could break function-call/output or reasoning context relationships. Earlier phases used a protected recent window to avoid losing the freshest detail; the bug was treating recent iteration count as a proxy for context size.

A single protected iteration might contain several long web results, function arguments and reasoning items. Waiting until a subsequent iteration naturally moves it into the older pool can make the next research request unaffordable.

### 6.2. Before versus after

```text
Before:   [older eligible] [recent oversized batch protected]
             small                 huge
          compression may not trigger, next call may not fit

After:    [older eligible + released oldest batch] [recent batches if small enough]
                             |
                     summarize into replacement
                             |
          [accumulated summary] [remaining protected recent batches]
```

The agent now checks before the next research invocation. After a successful previous tool result, the agent refreshes current tool definitions (including newly registered MCP adapters) before estimating the next request. The flag is set for successful tool results generally; refreshing does not mean every success discovered MCP tools.

The order in Agent._execute_loop is:

1. Validate remaining global budget.
2. Refresh tools when the flag requests it.
3. Build the actual upcoming research context with temporary developer instructions.
4. Estimate available output from the remaining research budget.
5. Invoke _maybe_compress_context().
6. Rebuild context and recompute remaining budget after actual summary usage.
7. Invoke model only when the minimum output can be afforded; otherwise use the appropriate completion/synthesis route.

Compression counts do not directly advance research iteration. They are auxiliary model invocations with their own SSE operation and recorded tokens. The final max_iterations slot counts a research/synthesis invocation, not every provider request.

### 6.3. Provisional release

Agent._maybe_compress_context computes recent context size by flattening complete recent iteration batches and estimating input-item tokens. It calculates budget_pressure from whether available_output_tokens falls below min_output_tokens.

Release is considered when recent context reaches the compression threshold or when budget pressure exists and there is no older context to summarize. It moves the oldest protected iteration and continues releasing while the remaining recent collection remains oversized. If older context already exists under pressure and the recent collection is small, it attempts compression of the older material rather than automatically dropping recent protection.

```mermaid
flowchart TD
    A[Estimate upcoming call] --> B{Attempts remain?}
    B -->|No| Z[Keep context]
    B -->|Yes| C{Recent oversized or pressure and no older context?}
    C -->|Yes| D[Snapshot recent + record older length]
    D --> E[Release oldest complete batch; repeat as necessary]
    C -->|No| F{Older context eligible?}
    E --> F
    F -->|No| R[Restore provisional release if any]
    F -->|Yes| G[Reserve follow-up and budget summary]
    G --> H{Summary successful and context smaller?}
    H -->|Yes| I[Replace summary and clear summarized older items]
    H -->|No| R
    R --> J[Rebuild and recalculate budget]
    I --> J
```

The actual policy requires unsummarized_tokens > 0, remaining compression attempts and either the configured threshold or budget_pressure.

A compact excerpt of rollback bookkeeping:

```python
saved_recent = research.recent_iterations.copy() if released_context else []
saved_older_count = len(research.unsummarized_items)
compressed = False

try:
    # Release selected complete batches and check eligibility.
    # Build proposed follow-up context.
    compressed = await self._trigger_summarization(
        state, next_context, tools, remaining_budget, publisher
    )
finally:
    if released_context and not compressed:
        research.recent_iterations[:] = saved_recent
        del research.unsummarized_items[saved_older_count:]
```

A shallow copy of the outer recent list is sufficient for this operation because release pops a complete list and extends the older item collection; it does not mutate the contents of the individual batch lists. Slice assignment restores the same collection object, and deleting the appended slice removes only the provisionally moved items.

This provides a small transactional pattern for in-memory context: either the released items are replaced by an accepted summary, or their original placement returns. It does **not** roll back actual model consumption or attempted-compression counters. A provider call already happened and cost tokens/time regardless of whether its output proved useful. A pre-admission skip consumes no compression attempt; once the call is admitted, the counter is incremented.

### 6.4. Summary acceptance

SummaryService builds one JSON input containing original request, previous summary and older research items. Encrypted reasoning content is stripped from the serialized summarization payload, not removed from unrelated stored state.

Agent._trigger_summarization() returns a Boolean. It returns False if budget is insufficient, an expected provider failure occurs, response is not completed, summary is empty, unexpected calls are present, or estimated proposed active context is not smaller. It returns True only after applying summary replacement and publishing the context-compressed outcome.

The reduction comparison estimates the **active research input items**, including summary prefix, without treating a shorter text alone as success. The method records reported usage before deciding whether the summary is acceptable and validates the hard global token limit. Unexpected exceptions still propagate; the code is not an unlimited recovery mechanism.

Synthesis also has a recovery compression path when its minimum output cannot fit. In that path the existing code tries eligible older unsummarized items only; it does not reuse the full provisional recent-release algorithm. This is a remaining constraint if protected recent context is the only blocker at forced synthesis.

---

## 7. Compression reasoning and evidence preservation

### 7.1. What happened during real runs

During manual research, two compression attempts returned incomplete responses with medium reasoning effort and a 2,000-token output allocation. The developer's diagnosis was that generation effort consumed part of the output allowance before producing enough visible summary text. That is consistent with the distinction between reasoning and visible generated tokens in reported usage. The exact breakdown of every failed call was not independently recovered; this was a leading diagnosis, not a controlled experiment proving the sole cause.

The issue was not just that compression triggered too late. In this example it did trigger, but the summary completion was rejected, so the active context stayed large while the run still consumed tokens.

### 7.2. Dedicated model configuration

The reviewed SummaryService.summarize() uses a request-specific copy:

```python
# Compression does not require the reasoning effort used for research.
request = LLMRequest(
    config=self.model_config.model_copy(
        update={"reasoning_effort": "none"}
    ),
    input=context_to_summarize,
    tools=[],
    specific_system_prompt=self.SUMMARY_PROMPT,
    max_output_tokens=min(
        available_output_tokens,
        self.agent_config.execution_summary_max_output_tokens,
    ),
)
return await self.llm_client.generate(request)
```

The shared ModelConfig retains the configured research reasoning effort (medium by default). Changing the shared object in place would accidentally affect other research/evaluation requests and potentially other executions. A copy isolates the override. The fixed execution summary cap is now 3,000, subject to actual available budget, model limit and input. This change applies to execution compression; background session summarization is a different method with its own limit and original model configuration.

The default model supports the intended reasoning setting; a model change still requires checking capability compatibility. Reducing reasoning effort is intended to free generation capacity, not a guarantee of higher summary quality or no reasoning overhead for every future provider/model.

### 7.3. Research-specific evidence retention

The compression prompt now explicitly asks the model to preserve individually identifiable evidence when counting, comparing, or performing quantitative research:

- Unique entities, relevant attributes and relationships.
- Source references tied to claims.
- Numerical values and verified counts.
- Outstanding minimum-count requirements and unresolved questions.
- Compact structured lists or tables rather than generic conclusions.

Example of a lossy abstraction:

```text
"Several companies require Python, RAG and cloud experience."
```

This might be adequate for a qualitative summary but is inadequate for a study asking for fifteen distinct vacancies and frequencies. A more useful compact representation is:

```text
Employer A | Junior role | Python, RAG | URL A | date confirmed
Employer B | Engineer role | Python, Docker | URL B | date uncertain
Verified distinct leads: 2; 13 remain to reach target.
```

The second representation lets the next iteration deduplicate, update counts and cite evidence. Nothing guarantees that the model will preserve every relevant field: semantic compression remains lossy. The current acceptance criterion checks a valid, shorter context, not entailment, factual recall, entity-level retention or numerical correctness. A successful compression event therefore measures context reduction, not information retention.

---

## 8. Execution and evaluation budget protection

### 8.1. Distinguish the three token constraints

The total agent budget is a cumulative allowance across provider usage, not the context-window size. The model context window is a per-invocation input/output limit. The configured max_output_tokens is a per-invocation generated-token ceiling. The policy must satisfy all three.

Let U be reported accumulated usage, T the total allowance, S the synthesis reserve, I the estimated serialized request input, M the input safety margin, W the selected model context window, and O the configured max output.

```text
Remaining synthesis budget = T - U
Remaining research budget  = T - U - S
Reserved input             = I + M

Available output = min(
    remaining applicable budget - reserved input,
    model context window - reserved input,
    configured maximum output
)
```

Research requests use the research budget. Synthesis uses all remaining global capacity. The policy requires a minimum output allocation (1,024 by default) before issuing the next research or synthesis invocation. A nonpositive allocation is not sent blindly to the provider.

With T = 150,000, S = 25,000, and U = 100,000, the remaining research budget is 25,000 and synthesis can use up to 50,000 total tokens if research stops now. If the next estimated input is 21,000 and margin is 2,000, research has at most 2,000 output tokens left, assuming model limits permit that. A 24,000 input estimate would make the research turn unaffordable. The reserve is not 25,000 free output tokens; it must cover final input, margin and generated output.

The capability registry validates model config at initialization; _calculate_invocation_budget uses the model context window, configured output cap, system prompt, input items, tool definitions and any extra structured-schema estimate. Evaluation additionally clamps to the model capability's maximum output. Local estimates are not exact provider billing. After each reported research, compression, synthesis and evaluation response, usage is accumulated and validate_token_budget rejects totals above the hard maximum. Equality is allowed after a call; no additional call may start if it exhausts the total. If usage is missing, the recorded total cannot account for unreported consumption.

### 8.2. Reserve follow-up capacity before compression

Compression uses tokens now to hopefully save tokens later. A naive summary could consume the remaining research budget and still leave insufficient capacity for the next invocation. Agent._trigger_summarization() therefore first estimates the proposed follow-up context with a summary placeholder, reserves space for the maximum summary text, adds any response-schema tokens, and checks whether the follow-up could meet the output minimum.

```text
Follow-up input estimate =
    estimate(proposed context + tool definitions)
    + execution_summary_max_output_tokens
    + extra_follow_up_tokens

Follow-up reservation =
    follow-up input estimate + input safety margin + min_output_tokens

Compression budget =
    remaining applicable budget - follow-up reservation
```

Then it estimates the actual separate summarization request using the summary system prompt and no tools, applies the same per-invocation constraints and the summary output cap. If the minimum output is not available, it skips the summary altogether.

Example (illustrative, model limits nonbinding):

| Resource | Tokens |
| --- | ---: |
| Remaining research budget | 50,000 |
| Proposed follow-up input estimate including reserved summary | 17,000 |
| Follow-up safety margin | 2,000 |
| Follow-up minimum output | 1,024 |
| Reserved for next invocation | 20,024 |
| Remaining for compression | 29,976 |
| Estimated compression input + margin | 24,000 |
| Compression output cap | 3,000 |
| Approved compression output | 3,000 |

If the compression input cost instead exceeded 28,952 (29,976 less the minimum 1,024), there would not be enough capacity to admit compression. A successful call does not eliminate the need to rebuild and estimate afterward: actual summary size and provider usage alter the available budget.

During synthesis recovery, the follow-up reservation includes the SynthesisResult schema tokens and uses the synthesis-available budget. This is one recovery attempt if eligible, not a promise that final synthesis will always fit.

### 8.3. Evaluation must share the same research budget

EvaluationService previously had standalone output and evidence limits. That does not protect the agent's reserve unless it also receives remaining execution budget. Agent._trigger_evaluation() now calculates remaining execution budget and either skips when it is nonpositive, or passes it into:

```python
await self.evaluation_service.evaluate_research_result(
    evaluation_context, remaining_budget
)
```

EvaluationService derives:

```python
output_tokens = min(
    self.evaluation_config.max_evaluation_token_budget,
    self.model_config.max_output_tokens,
    capabilities.max_output_tokens,
)

input_budget = (
    min(capabilities.context_window, remaining_budget)
    - output_tokens
    - self.agent_config.input_safety_margin
)
```

If positive, it selects evidence within its own allowance, preserves the original request/report and adds optional research/session summaries when possible. Preferred input cap is 12,000 and hard cap 24,000, additionally bounded by affordable input. Crucially it re-estimates the serialized evaluation payload **plus the structured EvaluationResult schema** before sending a request. If unaffordable, it returns None without invoking the provider; it does not dynamically shrink the configured evaluation output allocation to rescue the call.

The default evaluation output cap is 1,500, evidence cap 3,000, acceptance threshold 8.0 and maximum attempts 2. These are separate from synthesis's minimum generation allocation; evaluation does not apply the research min_output_tokens rule independently.

```mermaid
flowchart TD
    A[Artifact generated in research turn] --> B{Attempt and remaining research budget?}
    B -->|No| Z[Skip evaluation; no pass]
    B -->|Yes| C[Build evidence and report context]
    C --> D[Check input, output, schema and safety margin]
    D -->|Does not fit| E[No model call; close started step as incomplete]
    D -->|Fits| F[Invoke evaluator without tools]
    F --> G[Accumulate recorded token usage; validate global budget]
    G --> H{Parsed result?}
    H -->|No| I[Evaluation error / no score]
    H -->|Yes| J{passed and score >= threshold?}
    J -->|Yes| K[Completed: evaluation_passed]
    J -->|No| L[Feedback for subsequent research]
```

If the service cannot fit the input after the agent has published the evaluation start, the attempt counter still increments and the event closes as incomplete. A skip before start (no content, max attempts, no budget) has no new evaluation operation. Invalid/incomplete responses also consume any reported tokens, and their usage is recorded even without a valid result.

A skipped or rejected evaluation is **not** successful evaluation. The agent may continue researching, end naturally, finish because a document exists and budget is too low, or move to synthesis depending on the remaining state. The reserve is a planning protection, not an absolute guarantee when estimates diverge from provider-reported usage.

## 9. Structured synthesis and deterministic artifact generation

### 9.1. A semantic decision, followed by deterministic application logic

Before this milestone, final synthesis could produce a perfectly readable research report as text without creating a downloadable document. The normal research loop could call `document_generation`, but synthesis intentionally ran without tools. Expecting the model to save a file during this last turn was therefore inconsistent with the available capabilities.

The fix preserves the no-tools synthesis boundary. Instead of asking the model to perform an operation it cannot perform, the application asks it to classify and produce its deliverable, then handles the appropriate operation itself.

The new DTO, `SynthesisResult`, defines the contract:

```python
class SynthesisResult(BaseModel):
    # Disallow additional properties for strict structured output.
    model_config = ConfigDict(extra="forbid")

    deliverable_type: Literal["response", "document"]
    title: str | None
    content: str
    summary: str | None
```

| Field | Responsibility |
| --- | --- |
| `deliverable_type` | Semantic classification: conversational response or persistent document. |
| `title` | Document title; nullable for a direct answer. |
| `content` | Full Markdown answer or report. |
| `summary` | Short presentation text for a successfully saved synthesized report; nullable. |

Nullable fields are still required keys in this schema. The model may return null; the DTO does not contain a cross-field validator enforcing a title for every document. A fallback title is applied in the artifact creation helper. The synthesis prompt guides the response-versus-document decision; it does not explicitly prescribe the contents of the summary field beyond the structured response contract.

The agent configures the Responses API request through its existing LLMRequest abstraction:

```python
request = LLMRequest(
    config=self.model_config,
    input=context,
    tools=[],
    specific_response_format={
        "type": "json_schema",
        "name": "synthesis_result",
        "schema": SynthesisResult.model_json_schema(),
        "strict": True,
    },
    max_output_tokens=available_output_tokens,
)
```

The schema itself is included in input-token estimation (Section 8). Structured output is a response contract, not evidence that the research is correct. The application still validates the provider status, absence of unexpected tool calls and Pydantic parsing.

### 9.2. Finalization sequence

```mermaid
sequenceDiagram
    participant A as Agent
    participant L as LLMClient
    participant P as PublisherService
    participant B as ToolBatchExecutor
    participant D as DocumentGeneratorTool
    A->>P: Synthesis iteration and LLM started
    A->>L: Structured request (no tools)
    L-->>A: LLMResponse (JSON text, usage, status)
    A->>A: Accumulate usage and parse SynthesisResult
    A->>P: LLM outcome (valid or invalid)
    A->>A: Validate total tokens and structured result
    alt Document requested and no existing artifact
        A->>A: Construct validated ToolCall
        A->>B: Execute one finalization call
        B->>P: Tool started
        B->>D: Save Markdown
        D-->>B: Result metadata
        B->>P: Tool outcome, then artifact event on success
        B-->>A: ToolResult
        A->>A: Register metrics and generated document
    else Direct answer or existing artifact
        A->>A: No extra tool invocation
    end
    A-->>A: Return presentation text and partial status
```

The synthesis LLM operation is explicitly closed before any document operation begins. Its response is parsed only if status is completed and no tools are requested. Invalid JSON, invalid schema, incomplete status or unexpected tool calls cause an invalid outcome and an AgentExecutionError rather than being presented as valid synthesis. Reported usage is accumulated even when the response cannot be parsed.

The finalization helper depends on the existing infrastructure:

- `ToolUtils.build_document_tool_call()` validates the title and full Markdown against DocumentGeneratorParameters, generates a fresh call ID and serializes the arguments.
- `Agent._generate_synthesis_artifact()` creates an operation context and calls the existing ToolBatchExecutor with the individual tool-output cap.
- DocumentGeneratorTool writes the actual Markdown; it does not ask an LLM to write or rewrite the text again.
- ToolBatchExecutor validates the document result and emits the existing artifact event.
- ToolMappers maps tool metrics and associates the generated document ID with content recovered from the original validated arguments.
- AgentMappers exposes the final conversational text and accumulated execution metrics through the established API response.

This is not a new independent document service and does not create an alternate persistence flow.

### 9.3. Research budget versus finalization operation

The global and per-iteration tool budgets constrain **model-requested research calls**. The artifact finalization call is initiated by the application after the research loop and its synthesis model call. It intentionally does not pass through research admission again.

For example, after all 20 research tool calls have been used:

```text
Research tool calls:                          20
Final synthesis (LLM, tools disabled):          0 tool calls
Deterministic document finalization:           1 tool call
Total recorded tool attempts:                  21
```

The same tool executor, batch executor, timeout, output cap and metrics still apply. The extra call is not a general license for the agent to invoke more tools; it is a single controlled operation to save an already-produced result. It does not involve another LLM request or consume an additional research iteration.

### 9.4. Duplicate prevention, saving failures and presentation

The final implementation uses the following order (formatting simplified, behaviour preserved):

```python
final_content = synthesis_result.content

if (
    synthesis_result.deliverable_type == "document"
    and not state.research.generated_document_ids
):
    artifact_generated = await self._generate_synthesis_artifact(
        state, synthesis_result, tool_batch_executor, publisher
    )

    if artifact_generated:
        final_content = (
            synthesis_result.summary
            or "The research report has been generated successfully."
        )
    else:
        final_content += (
            "\n\nThe report could not be saved as a document. "
            "Its content is provided above."
        )

state.execution.status = AgentStatus.PARTIAL

return response.model_copy(update={"output_text": final_content})
```

During development, introducing presentation summaries exposed an UnboundLocalError: the artifact-generation outcome was inspected on a path where the local variable had not yet been assigned. The final ordering above fixes it by awaiting the operation first and inspecting its boolean result only inside the branch that assigned it.

| Scenario | Final behaviour |
| --- | --- |
| Conversational synthesis | Return the Markdown answer with no file operation. |
| Document, successfully saved | Store complete Markdown, return provided summary or generic success text. |
| Document, validation or expected save failure | Preserve the complete generated Markdown in chat and append a notice that it could not be saved. |
| Existing generated document ID | Do not create a duplicate artifact during synthesis; return the synthesized content. |
| Invalid synthesis response | Close the LLM step as invalid and raise an execution error. |

The success condition is not just the existence of a tool result. ToolBatchExecutor validates the metadata as DocumentGeneratorResult and constructs the artifact DTO before publishing the artifact event. ToolMappers also checks that a successful document-generation result can be mapped to an ID and original content. Malformed metadata does not become a successful artifact; this is validation of the handoff, not a transactional guarantee between the filesystem and database. A file written before a metadata failure could require separate cleanup.

There are two important limits to the duplicate-prevention behaviour. First, it checks whether the current research state already has a generated document ID; it does not compare the contents of existing reports or detect whether the new synthesis would improve one. Second, although it avoids writing a second file, the existing-artifact branch can still return full synthesized Markdown in chat. The presentation-summary improvement therefore eliminates duplication on the newly generated artifact success path, not on every possible path. The regression test for duplicate artifacts explicitly exercises that distinction.

A naturally completed research turn can also still return text without a document if the model does not use document_generation. The newly added prompt guidance helps, but only forced synthesis has the deterministic finalization mechanism described here. Stronger guarantees for explicitly requested deliverables are future work.

Finally, synthesis reports a partial outcome because it was reached through an execution limit. Successful creation of a file is not proof of completed research, and no evaluator is automatically invoked for this newly synthesized artifact. We should not overwrite the original termination reason or claim that evaluation passed just because the file was saved.

---

## 10. SSE, metrics and persistence

One of the important engineering decisions in this branch was to retain the observable execution architecture built during Phase 1.3 and the frontend/evaluator milestone. Reliability changes affect which operations occur, but not the contract by which operations are reported.

### 10.1. Operation contexts and execution order

Each observable operation obtains an operation context from ExecutionState, associating a unique step identifier with an execution sequence. This lets start and outcome events refer to the same operation even when several tools execute concurrently and finish in a different order.

```mermaid
flowchart TD
    A[ExecutionState] --> B[Create operation context]
    B --> C[LLM research / compression / evaluation / synthesis]
    B --> D[Tool execution]
    C --> E[Start and matching outcome]
    D --> F[Tool start and matching outcome]
    F --> G[ArtifactCreatedEvent if valid document]
    E --> H[PublisherService]
    F --> H
    G --> H
    H --> I[Existing SSE stream and frontend]
    H --> J[Existing execution-step and artifact persistence handoff]
```

The diagram is a logical data flow; it does not imply a new message broker or a separate persistence consumer. Compression and evaluation still use their distinct step types, with the same LLM start/outcome machinery. A rejected call that never enters the executor remains visible in call results and run metrics; it is not represented as a successful tool execution.

For synthesis, the order matters: the synthesis outcome must be available before the follow-on document tool starts, then the document tool outcome and artifact event are emitted using the document operation context. This makes the finalization visible as a real operation instead of an invisible side effect of producing an answer.

### 10.2. Measurement semantics

| Measurement | What is measured |
| --- | --- |
| Provider usage | Reported tokens for research, compression, evaluation and synthesis calls that return usage. |
| Individual tool timing | Time spent in the tool invocation, using prior executor semantics. |
| Tool batch timing | Elapsed wall time of a batch; concurrent invocations overlap. |
| Tool results | Successful, failed and rejected outcomes, with identity and token metadata available internally. |
| Finalization metrics | The programmatically executed document call is included in the observed tool count and timing. |
| Termination | Existing status and reason values; artifact success does not turn partial into completed. |

Tool-output token counts are local measurements of text for budgeting; they are not provider usage and must not be added directly to the billed token totals. The serialized request can include messages, tool schema, JSON framing and model reasoning output, all accounted for differently.

There are no new database migrations or storage types in this milestone. The existing session, execution, execution-step and artifact handoff remains in place. The front end can render compression, evaluation, ordinary tools and the final document operation through the same SSE contract. Research history used internally—including the capped original evidence and active replay context—is still not a full durable raw provider transcript. All of these distinctions will matter when deciding which fields LangGraph should checkpoint and which events the application should continue to emit.

---

## 11. Testing and manual validation

### 11.1. Collaborative development and scope of verification

The architecture and the critical decisions were worked out through pair programming: tool admission, adaptive allocation, provisional release of recent context, and deterministic finalization. Repetitive regression-test implementation was delegated to Codex, with production-code changes reviewed before acceptance. Existing expectations were updated where behaviour intentionally changed, notably full-batch rejection versus selective admission, bounded tool output, and structured synthesis.

This document was reconciled with the final branch commit, not earlier proposals. Verification covered the branch comparison, implementation, regression tests and GitHub Actions results. No application code was changed while documenting.

### 11.2. Automated regression coverage

The dedicated research-reliability tests exercise the following behaviours:

| Area | Regression checks |
| --- | --- |
| Admission | A six-call request can admit three and reject the other three without losing correlation IDs. |
| Allocation | Tool results of 20, 2 and 10 tokens under a total budget of 26 receive 14, 2 and 10 respectively; original results remain unchanged by batch-context allocation. |
| Structured truncation | JSON and escaped content remain valid; lower-ranked search information is shortened or removed to fit. |
| Structured synthesis | Direct response, saved document, write failure, existing artifact and exhausted research tool budget paths. |
| Synthesis validation | Invalid structured data closes the LLM operation with an error and accounts for reported usage. |
| Finalization | No tools exposed to the synthesis model; valid artifact metadata, event handoff, expected Markdown file content and summary/fallback text. |

The existing agent-loop and streaming tests also cover preventive compression with release of oversized recent context, preservation of small recent iterations, the reserved follow-up invocation, skipped/failed summaries, schema-aware budgeting and unaffordable evaluation. Tool tests verify token metadata. These controlled fixtures validate mechanisms; they cannot measure the semantic fidelity of a real model-generated summary.

### 11.3. Verified test results

| Check | Intermediate local result (reported during development) | Final branch CI |
| --- | --- | --- |
| Backend pytest | 337 passed, 8 skipped, 2 xfailed, 0 failures | **345 passed, 2 xfailed, 0 failures** (PostgreSQL enabled) |
| Ruff lint | — | Passed |
| mypy | — | Passed; 150 source files checked |
| Migration validation | — | Passed on a clean PostgreSQL database |
| TypeScript check | — | Passed |
| Frontend tests | — | 13 tests, job passed |
| Frontend build | — | Passed |

The intermediate 337-test result was recorded before the final presentation-summary changes and is not the final revision's result. The subsequent CI run was verified against branch head `8fc76428f0015a83712b925fe9e96e37e85b53f0` on 30 December 2026.

- [CI run #17 (pull request)](https://github.com/Peibolardo/autonomous-research-assistant/actions/runs/52837559945) — completed successfully, both backend and frontend jobs.
- [Backend job](https://github.com/Peibolardo/autonomous-research-assistant/actions/runs/52837559945/job/163562637198) — pytest, lint, type checks and migrations.
- [Frontend job](https://github.com/Peibolardo/autonomous-research-assistant/actions/runs/52837559945/job/163562637518) — TypeScript, tests and build.

Line-length and formatting differences are reporting steps in CI; a green workflow should not be read as proof that no formatting differences exist. The two expected failures correspond to deferred credential-response exposure checks from the MCP security work. They remain expected failures, not implemented protections. PostgreSQL-enabled CI also explains why the final count is not directly comparable to a local run with skipped database tests.

### 11.4. Manual research study: Junior AI Engineering in Spain

The manual end-to-end exercise asked ARA to study the Spanish job market for Junior AI Engineers and Generative AI Engineers using at least fifteen distinct recent postings. It also asked the agent to inspect the ARA and PKB repositories with GitHub MCP and compare their implemented capabilities against the skills identified in the market.

This is a particularly useful test for an agent because it combines multi-source search, evidence collection, quantitative requirements, cross-repository inspection, capability classification and document generation rather than isolated question answering.

The resulting Markdown report was generated successfully. It included ten distinct employer/role leads: Grupo Digital, Tecdata Engineering, Barcelona Supercomputing Center, Twtspain/The Whiteam, Experis España, knowmad mood, Métrica, Leyton, HBX Group and Proven Management.

The report explicitly acknowledged the gap:

| Requested | Reported in generated artifact |
| --- | --- |
| At least 15 distinct recent postings | 10 distinct employer/role leads |
| Junior AI/GenAI jobs | A mixture of target and adjacent seniority roles, with limitations disclosed |
| Repo capability analysis | Classification of implemented, partial/foundation and planned capabilities |
| Persistent deliverable | Markdown artifact created |

In its repository analysis, the agent distinguished ARA's web research and tool/MCP infrastructure from a full RAG system, and recognized PKB's embeddings, chunking and pgvector as foundations rather than claiming completion of all future retrieval work. LangGraph was treated as planned. The report referenced GitHub repository inspection using MCP: ARA at main commit `5777abde43fd28aa49f7d46d16cab26b4fa1c1e7` and PKB at `3410e0e8666ebf59d310054ceac3afb68b09fd21`.

The artifact demonstrates that a complex research run can reach a useful deliverable. It does not establish that the listings were independently verified as currently open, that all were junior positions, that the requested sample was achieved, or that compression preserved every important fact. The final report alone also cannot establish that the evaluator passed or that the execution reached natural completion.

The honest gap disclosure is valuable: an incomplete research sample should not be transformed into a fictitious complete sample by synthesis. To evaluate compression specifically, the next experiment would compare identifiable entities and attributes in tool evidence before compression, after compression and in the final report.

---

## 12. Configuration reference and future work

### 12.1. Execution configuration

These are the defaults verified in AgentConfig at the final branch revision, rather than temporary local test settings.

| Field | Default | Where it is consumed |
| --- | ---: | --- |
| `max_total_tokens` | 150,000 | Global reported usage and remaining-budget calculations. |
| `synthesis_token_budget` | 25,000 | Deducted when computing research/evaluation capacity; final synthesis can use the full remaining global budget. |
| `max_iterations` | 10 | Main research and synthesis turns combined; one reserved for synthesis, so up to nine research turns. Compression/evaluation are auxiliary model calls, not additional numbered research iterations. |
| `max_tool_calls` | 20 | Global research admission and termination checks. The single deterministic artifact-finalization call can exceed this research cap. |
| `max_tool_calls_per_iteration` | 5 | Limits admitted calls from one research response. |
| `max_identical_tool_calls` | 3 | Checks fingerprints across prior attempts and the currently admitted batch. |
| `max_concurrent_tool_calls` | 5 | Semaphore limit in compatible concurrent tool groups. |
| `max_tool_output_tokens` | 4,000 | Individual successful result text cap in ToolExecutor, including finalization. |
| `max_tool_batch_output_tokens` | 12,000 | Adaptive cap for successful text sent back to the research model per batch. |
| `context_compression_threshold` | 10,000 | Preventive summary trigger and recent-context pressure check. |
| `execution_summary_max_output_tokens` | 3,000 | Summary output cap and reserved estimated summary space for follow-up. |
| `recent_iterations_to_preserve` | 1 | Normal sliding-window protection of the most recent iteration; can be released under pressure. |
| `max_context_compressions` | 3 | Attempt limit, covering recovery as well as preventive compression. |
| `min_output_tokens` | 1,024 | Minimum affordable research, compression and synthesis output allocation. |
| `input_safety_margin` | 2,000 | Additional input estimation cushion, also used in evaluation budgeting. |
| `timeout_seconds` | 120 | Overall agent-run deadline. |

The environment aliases retained by the implementation include MAX_AGENT_TOKENS, SYNTHEZISE_TOKENS (spelled this way in the code), MAX_AGENT_ITERATIONS, MAX_TOOL_CALLS and AGENT_TIMEOUT. The other fields use their settings names. The model configuration separately defaults to a 20,000 maximum output allocation and medium reasoning effort; the compression call overrides the effort with none using a copy.

These are active controls, not merely settings declared for future development. The older boolean helper for full-batch budget checking is not the admission gate used in the revised research loop: capacity is now computed and applied call by call. Equally, a threshold does not guarantee compression success, and a synthesis reserve does not guarantee enough capacity for arbitrarily large replay context.

### 12.2. Portfolio demonstration settings

A more generous local demonstration budget of 200,000–300,000 total tokens was proposed after the Spain research test. This is a local demonstration choice, not a new committed default or a production recommendation.

Increasing the budget can allow more research and leave enough capacity for evaluation, but it does not independently increase the default 20-tool limit, ten iterations, model context limit, compression attempts or 120-second deadline. It also increases possible cost and does not guarantee natural completion. For the portfolio recording, tune the run deliberately, inspect actual token use and latency, and distinguish an evaluation that passed from one that was skipped or never reached.

### 12.3. Remaining work

| Improvement | Why it remains important |
| --- | --- |
| Evidence retention after compression | Check that individual entities, references and quantitative attributes survive rather than assessing summary length alone. |
| Quantitative research accuracy | Normalize and deduplicate evidence; calculate against an explicit collection; distinguish verified counts from estimates. |
| Relevance-based information selection | Select useful evidence by semantic relevance and coverage, not just output length/provider rank. Explore this with future retrieval and RAG work. |
| Evaluation of forced-synthesis artifacts | Evaluate the final file itself when an additional, affordable quality check is appropriate; no automatic post-synthesis evaluator is implemented here. |
| Explicitly requested deliverables | Make a requested artifact a stronger application-level contract, including natural completion and existing-artifact paths. |
| Systematic agent evaluation | Compare model and configuration alternatives using a task suite, costs, latencies, tool success, source coverage and answer quality. |
| Security readiness | Continue the previously deferred MCP credential-response scanning requirement before public deployment. |

### 12.4. Foundation for Phase 2.1 — LangGraph

We are now approaching LangGraph with a working custom implementation of the agent harness. That is a stronger learning position than introducing the framework before encountering the problems it helps address.

```text
State                  ExecutionState + ResearchState
Decision policies      AgentExecutionPolicy
Research model call    LLMClient / request budgeting
Tool admission         Prepare batch / repetition tracking
Tool operations        ToolBatchExecutor + ToolExecutor
Context preparation    Replay context / adaptive caps / SummaryService
Quality control        EvaluationService
End of run             Structured synthesis + controlled artifact generation
Observability          PublisherService + operation contexts + existing persistence
```

These responsibilities are not necessarily future graph nodes on a one-to-one basis; deciding graph boundaries belongs to Phase 2.1. But separating the state, deterministic decisions and side effects now makes it possible to reason about routing and transitions without losing the underlying mechanisms. LangGraph can provide an orchestration abstraction. It does not make token budgets, evidence quality, provider failures, document persistence or evaluation correct by itself.

**Milestone outcome:** a more reliable and observable research execution harness, with deterministic restrictions around model autonomy, context-aware tool result management, recoverable compression and structured finalization. No new numbered learning phase and no LangGraph migration were introduced.

---

## Implementation references

Final source revision: [fix/research-reliability at 8fc7642](https://github.com/Peibolardo/autonomous-research-assistant/tree/8fc76428f0015a83712b925fe9e96e37e85b53f0). Representative files:

- [Agent](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/agents/Agent.py)
- [AgentExecutionPolicy](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/policies/AgentExecutionPolicy.py)
- [ResearchState](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/state/ResearchState.py) and [ExecutionState](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/state/ExecutionState.py)
- [ToolExecutor](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/tools/ToolExecutor.py), [ToolBatchExecutor](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/tools/ToolBatchExecutor.py) and [ToolUtils](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/tools/ToolUtils.py)
- [SummaryService](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/infraestructure/SummaryService.py) and [EvaluationService](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/infraestructure/EvaluationService.py)
- [SynthesisResult](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/dto/llms/SynthesisResult.py)
- [AgentConfig](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/app/config/AgentConfig.py)
- [Research reliability tests](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/tests/test_research_reliability.py) and [agent-loop tests](https://github.com/Peibolardo/autonomous-research-assistant/blob/8fc76428f0015a83712b925fe9e96e37e85b53f0/backend/tests/test_agent_loop.py)

Code fragments are selected or simplified for teaching; complete implementations are in the linked revision.
