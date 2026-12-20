# Phase 1.3.5 — Research Workspace & Artifact Evaluation

[Back to the README](../README.md)

**Status** · Implementation complete in the feature branch, with documented limitations  
**Development milestone** · December 18, 2026  
**Release reference** · [PR #11 — Add the ARA research workspace and artifact evaluation](https://github.com/Peibolardo/autonomous-research-assistant/pull/11) · `feature/frontend` at `f29f17667a4e5b8a72718e3d695494a0b47d57fb`  
**Previous milestone** · Phase 1.3 — Agent State & Memory  
**Next milestone** · Phase 1.4 — Model Context Protocol (MCP)

This is the supplementary release between Phase 1.3 and MCP, referred to here as Phase 1.3.5. It is distinct from the original internal Phase 1.3.5 (persistent research sessions and memory) already documented in Phase 1.3. The numbering is retained to match the new roadmap label requested for this work.

The branch was reviewed against base commit `40042e545a7f223c3afd46449cd83ae27453d017` (18 commits ahead). This document focuses on the agent-engineering changes. The visual implementation of the workspace was delegated and is intentionally not covered in depth; its separate [frontend implementation document](frontend-implementation.md) describes the interface.

---

## 1. Theory & Concepts

### 1.1. From completing a task to evaluating its result

At the end of Phase 1.3, the agent could research a question, retrieve sources, manage its working context, generate an artifact and persist its execution. The application could determine whether the execution finished without exceeding its operational limits.

Those controls answer an important engineering question: **did the agent run successfully?** They do not answer whether the resulting research report satisfies the user's request.

For example, a successful document-generation call may produce a report that omits an entire comparison criterion or contains claims without supporting sources. The filesystem operation succeeded, but the research outcome may still be inadequate.

Phase 1.3.5 introduces an additional quality-control step for generated reports. Instead of relying exclusively on the research model's decision to stop, the application asks a model to evaluate the artifact against the original objective and the available source evidence.

| Validation layer | What it establishes |
| --- | --- |
| Tool argument validation | Whether a requested action has the required parameters. |
| Tool execution result | Whether the requested operation completed successfully. |
| Execution policy | Whether another operation is permitted by the run's resource limits. |
| Structured response validation | Whether the evaluator returned a usable result in the expected format. |
| Artifact evaluation | Whether the report appears to satisfy the research objective and quality rubric. |

These layers are complementary. None of the preceding operational checks establishes factual accuracy.

### 1.2. LLM-as-a-judge and feedback-driven agents

An LLM-as-a-judge is a model invocation instructed to assess a candidate output according to a defined rubric. It differs from ordinary research generation: its responsibility is to identify deficiencies, not to produce new research.

ARA uses the same model client and configured model for both roles, with different instructions, inputs, output constraints and available tools. This is a separate invocation, not an independently trained evaluator, nor a pair of autonomous agents communicating with each other.

Conceptually, the resulting pattern is an **evaluator–optimizer feedback loop**:

```text
Research objective
       ↓
Research agent → search, fetch, calculate
       ↓
Generate candidate report
       ↓
Quality evaluator
       ├─ Accept → complete the execution
       └─ Reject → actionable feedback → further research / revised report
```

The evaluator does not call tools. The research agent decides how to respond to its feedback. The application controls the maximum number of evaluations, tool calls, iterations, tokens and overall execution time. This is an early form of agent harness engineering: the environment around the model constrains and observes actions and provides feedback about the result.

The acceptance decision remains probabilistic. A model may overlook a deficiency, judge plausible unsupported statements favorably, or disagree with another model or human. The evaluation is a useful quality gate, not a proof of correctness.

### 1.3. Structured output versus function calling

The evaluator must return information the application can consume programmatically. A free-text response such as "This report is fairly good, but could improve its citations" is useful to a human but does not offer a dependable branching condition.

In Phase 1.1 we used Pydantic-generated JSON schemas to tell the model how to request a tool. Here we use a JSON schema to constrain the format of the model's **answer**.

| Function calling | Structured output |
| --- | --- |
| Describes an external operation and its arguments. | Describes the expected shape of generated content. |
| Returned as a function-call item with a call ID. | Returned here as JSON text in the model response. |
| Application dispatches a tool and returns its result. | Application validates the JSON and makes a control-flow decision. |

Both approaches use schemas, but structured output does not invoke Python functions. Strict schema conformance reduces integration ambiguity; Pydantic still validates the received data, and the semantics of a judgment still depend on the model.

### 1.4. Evidence versus working memory

The research agent's active context is optimized for deciding what to do next. Older model/tool exchanges may be compressed or removed from that context. The evaluator's input has a different purpose: it needs the original task, the report and the observations against which claims can be assessed.

Keeping a separate evidence collection prevents the evaluator from depending entirely on a lossy research summary. It also avoids replaying the complete agent transcript, encrypted reasoning items and tool definitions to the judge.

However, retrieved text is not necessarily trustworthy. A search snippet is weaker evidence than an extracted primary source; a source URL by itself does not establish that the source supports a claim. The evaluator prompt acknowledges this distinction and asks the judge to treat research data as untrusted content, not instructions.

### 1.5. Resource control is part of quality control

Evaluation introduces additional model input and generation. A research assistant that blindly retries until a report receives a high score can be expensive, slow or unable to finish.

There are three related but distinct limits:

- **Context window:** whether the next individual request fits the model.
- **Run budget:** accumulated reported token consumption across the research operation.
- **Evaluation-specific limits:** evidence selection, preferred and maximum input sizes, output cap and attempt count.

An individual tool result may also be disproportionately large. Capping it at the moment it enters the system is cheaper than relying entirely on future context compression, particularly when the protected recent iteration contains several web fetches.

---

## 2. Architecture & Implementation

### 2.1. Architecture overview

The existing Python modular monolith and Phase 1.3 service boundaries remain in place. The main changes occur inside the research loop and its existing infrastructure, rather than introducing a separate model serving process or workflow framework.

```text
Vue research workspace
  ↕ FastAPI history / artifact endpoints
  ↑ POST /agent/run SSE
AgentService → Agent.run()
  └─ Agent._execute_loop()
       ├─ AgentExecutionPolicy / TokenEstimator
       ├─ LLMClient → research invocation
       ├─ ToolBatchExecutor → ToolExecutor → registered tools
       │     └─ token-bounded tool result
       ├─ ResearchState
       │     ├─ working context / summary
       │     ├─ collected evidence
       │     ├─ latest report content + generated IDs
       │     └─ evaluation feedback
       ├─ EvaluationService → LLMClient → structured evaluation
       ├─ ExecutionState → attempts, usage, time, operation IDs
       └─ SummaryService / synthesis when required
  ↑ PublisherService → evaluation and other lifecycle events
  └─ PersistenceMappers → execution steps → PostgreSQL
```

| Component | New responsibility |
| --- | --- |
| [Agent](../backend/app/agents/Agent.py) | Detect generated artifacts, collect evidence, invoke evaluation and choose completion or revision. |
| [EvaluationService](../backend/app/infraestructure/EvaluationService.py) | Build a bounded evaluation request, invoke the model and validate the structured result. |
| [EvaluationConfig](../backend/app/config/EvaluationConfig.py) | Configure evaluator-specific limits and acceptance threshold. |
| [ResearchState](../backend/app/state/ResearchState.py) | Retain report content, source evidence and the latest evaluation feedback. |
| [ExecutionState](../backend/app/state/ExecutionState.py) | Count attempted evaluations and keep valid evaluation results alongside execution metrics. |
| [ToolMappers](../backend/app/mappers/ToolMappers.py) | Convert successful tool outcomes to evidence and recover the generated report. |
| [ToolExecutor](../backend/app/tools/ToolExecutor.py) | Bound tool result size and preserve supported JSON structures during truncation. |
| [LLMRequest](../backend/app/dto/llms/LLMRequest.py) / [OpenAIClient](../backend/app/client/OpenAIClient.py) | Support per-invocation structured output without changing ordinary text calls. |
| [PublisherService](../backend/app/infraestructure/PublisherService.py) / [PersistenceMappers](../backend/app/mappers/PersistenceMappers.py) | Publish evaluation outcomes and map them into durable execution steps. |

The agent constructs the evaluation service using its existing LLM client, model configuration, tokenizer and agent configuration, together with a new EvaluationConfig. Evaluation is therefore not a new HTTP service. FastAPI's lifespan continues to own the shared provider clients and tool executor; the latter now receives a tokenizer initialized for the configured model.

### 2.2. Evaluation data contracts

The three Pydantic models live in [dto/evaluation](../backend/app/dto/evaluation/).

| DTO | Fields | Meaning |
| --- | --- | --- |
| `ResearchEvidence` | `url`, optional `title`, `content` | A source observation available to the evaluator. |
| `EvaluationContext` | `request_message`, optional `session_summary`, optional `research_summary`, `artifact_content`, `evidence` | The information used to judge a report. |
| `EvaluationResult` | `passed`, `score`, `feedback`, `missing_requirements`, `unsupported_claims` | Structured outcome and actionable revision guidance. |

The result model uses `ConfigDict(extra="forbid")`, and the numeric score is constrained to the inclusive interval 0–10. All result fields are required; lists are empty when there are no corresponding deficiencies.

Example (illustrative, not a captured production response):

```json
{
  "passed": false,
  "score": 6.5,
  "feedback": "Compare the persistence requirements of both frameworks and provide supporting sources.",
  "missing_requirements": ["Persistence comparison"],
  "unsupported_claims": ["Claim about automatic recovery without a configured checkpointer"]
}
```

The boolean verdict and score are deliberately separate. The score provides a quantitative threshold, whereas the verdict also reflects critical missing requirements or factual deficiencies identified by the judge. A score of 9 with `passed=false` does not permit early acceptance.

### 2.3. Collecting evidence and recovering the artifact

After executing a tool batch, the agent merges executed and rejected results by call ID, restores the model's original call order, records metrics and appends the corresponding function outputs to the iteration.

Two new mapper operations run during this processing:

- `map_research_evidence(result)` returns no evidence for failed calls. For `web_search`, it extracts each result's URL, title and snippet. For `web_fetch`, it validates the output against WebFetchResult and extracts its URL and content. Calculator and document-generation outputs are not treated as source evidence.
- `map_generated_document(tool_call, result)` accepts successful document-generation results. It parses the generated document metadata to recover the document ID, and validates the original call arguments to recover the Markdown content.

The second operation is important because the document-generation result contains metadata, not necessarily the full report. The Markdown was supplied by the research model in the tool arguments. There is no need to perform a database or filesystem read merely to recover that content during the same run.

The agent appends evidence to `state.research.evidence`, records generated IDs and sets `latest_artifact_content`. The entire model/tool iteration is registered before evaluation begins, preserving protocol integrity for future turns.

If several documents are generated in one batch, the current implementation evaluates the last report encountered in original call order. It does not evaluate every artifact separately. Evidence is accumulated in memory for the run, including across context compression; the evaluator applies its own selection budget later.

### 2.4. Building the evaluator request and selecting evidence

The evaluation service uses [evaluation_prompt.txt](../backend/app/prompts/evaluation_prompt.txt) as its invocation-specific system instructions. The rubric considers requirement coverage, factual grounding, completeness, source quality, clarity and uncertainty. The default prompt asks for a score of at least 8 and no critical errors or missing mandatory requirements before passing.

The evaluator first obtains the model capabilities and computes its output cap:

```text
output cap = min(evaluation output limit,
                 configured model output limit,
                 model maximum output tokens)

model input budget = context window - output cap - input safety margin
hard input limit = min(configured hard input limit, model input budget)
preferred input limit = min(configured preferred input limit, hard input limit)
```

If output or model input capacity is non-positive, the call is skipped. Otherwise the context is built in this order:

1. Iterate through collected evidence in insertion order, including complete evidence items that fit the dedicated aggregate evidence budget. Oversized entries are skipped; they are not split or reranked.
2. Build the compulsory payload from the original request, complete latest report and selected evidence.
3. Estimate the request using the evaluation prompt and serialized input. If it exceeds the preferred limit but fits the hard limit, use the larger allowance. If it exceeds the hard limit, skip evaluation instead of silently truncating the report.
4. Add the research summary if it fits the remaining allowance, then the session summary if it fits.

The payload is serialized to a user-role message with `model_dump_json(exclude_none=True)`. This separates the fixed evaluation instructions from the research data. The local estimate remains approximate: response-schema overhead and the exact serialized cost of optional fields are not fully re-estimated at the end.

**Worked example.** Assume the preferred limit is 12,000 and the compulsory payload including prompt is estimated at 10,500 tokens. An 800-token research summary fits; a 900-token session summary does not fit the remaining 700. If the compulsory input alone is estimated at 14,000 and the hard limit is 24,000, it is accepted under the expanded limit. A compulsory payload above the hard limit is rejected before the provider call.

The default evidence budget is 3,000 tokens, even though a single tool output may contain up to 4,000. Consequently a large fetched page can be omitted from evaluation entirely, even when the research agent used it. Current selection is simple and deterministic, not retrieval or semantic relevance ranking.

### 2.5. Invoking the model with a strict response format

The shared LLM request DTO gains a new optional field:

```python
specific_response_format: ResponseFormatTextJSONSchemaConfigParam | None = None
```

EvaluationService constructs a tool-free request with a specific prompt and schema:

```python
request = LLMRequest(
    config=self.model_config,
    input=evaluation_input,
    tools=[],
    max_output_tokens=output_tokens,
    specific_system_prompt=self.EVALUATION_PROMPT,
    specific_response_format={
        "type": "json_schema",
        "name": "evaluation_result",
        "schema": EvaluationResult.model_json_schema(),
        "strict": True,
    },
)
```

OpenAIClient passes the selected format to Responses through its `text` parameter:

```python
text: ResponseTextConfigParam = {
    "format": request.specific_response_format or {"type": "text"},
}
# Passed as text=text to responses.create(...)
```

Ordinary research, compression, synthesis and session summary invocations retain the text format unless a caller explicitly requests structured output. The same model selection and reasoning configuration are reused.

The service returns the parsed evaluation and original LLMResponse so the caller can account for metrics. It distinguishes three outcomes:

| Return value | Meaning |
| --- | --- |
| `(EvaluationResult, LLMResponse)` | Completed response, no tool calls, valid JSON result. |
| `(None, LLMResponse)` | Provider returned a response but its status, tool calls or JSON validation made the result unusable. |
| `None` | Evaluation input or output could not fit the pre-call limits. |

The validation method is `EvaluationResult.model_validate_json(response.output_text)`. A completed provider response does not imply the JSON is usable, and valid JSON does not imply the artifact passed.

### 2.6. Integrating the evaluator into the agent loop

The evaluation is triggered only if the current iteration generated at least one successful document. It is not invoked after every web search, after each fetch, or for ordinary direct text answers.

`_trigger_evaluation` checks the latest artifact and remaining evaluation attempts, creates an operation context, increments `evaluation_count`, publishes the start event and calls the service. When a provider response is available, its reported usage and elapsed invocation time are added to the existing totals, then the hard run-token check is applied.

The decision after a registered artifact-producing iteration is:

```text
Artifact generated
  ├─ attempt limit reached → no new evaluation, continue normal flow
  └─ evaluation attempted
       ├─ cannot fit / invalid response / handled provider failure
       │    → failed evaluation step; continue normal flow
       └─ valid judgment
            ├─ passed AND score >= configured threshold
            │    → COMPLETED / EVALUATION_PASSED
            └─ otherwise
                 → retain feedback, continue within normal budgets
```

A quality rejection is not an exception. It is an expected decision that supplies information for the next turn.

The research context builder appends a developer instruction asking the model to address deficiencies and generate a revised artifact, followed by an assistant message containing the serialized evaluation feedback. The ordinary research loop still controls tool admission and compression. The feedback is carried as a field in ResearchState rather than inserted into the stored provider transcript, so it remains accessible when older exchanges are compressed.

In the reviewed branch the feedback is not cleared after one use: it remains in subsequent assembled contexts until replaced by a newer rejected evaluation or the run ends. There is no requirement that a rejected report be revised before a later natural completion.

On acceptance the agent returns the research response that requested the artifact rather than making an additional tool-free confirmation call. Its output text can be empty, which the integration test explicitly expects. The artifact and evaluation events provide the useful result in that case.

#### Completion reasons and their meaning

| Reason | Behavior |
| --- | --- |
| `evaluation_passed` | A valid evaluation had a true verdict and met the configured score threshold. |
| `artifact_completion` | There is a generated document and the next research invocation cannot meet the minimum output allowance. The previous response is returned as completed. This is not a quality pass. |
| `natural_completion` | The research model returned a completed response requesting no tools. |
| Token, iteration or tool-call limit | The existing synthesis flow may return a partial result if sufficient capacity remains. |

The evaluator attempt limit is independent of the research iteration count. An evaluation happens within the current iteration, just like context compression. It is a logical LLM operation with its own step, not a new research iteration.

### 2.7. Token accounting and operational limits

Evaluation's reported input and output tokens contribute to the global run total, including when a returned response is invalid. The same LLM time accumulator includes completed evaluation calls.

The evaluation service applies model-context and evaluator-specific admission limits, but does **not** receive the agent's remaining global token budget for proactive reservation. The hard run-token check occurs after the response. A large evaluation invocation can therefore spend part of the synthesis reserve or cross the total run budget and cause a terminal failure. Increasing the configured global budget helps accommodate this workload but is not a hard pre-call guarantee.

The complete run still operates under the outer asyncio timeout. Evaluation, research, compression and synthesis share this deadline. Provider retries may add actual HTTP attempts that are not represented by the logical evaluation count.

### 2.8. Bounding tool outputs without corrupting JSON

During real research, a few web-fetch calls could add thousands of tokens each. Even with Phase 1.3 compression, the most recent complete iteration may be protected from compression. Evaluation also depends on parseable source observations.

The output cap is applied at ToolExecutor, after tool invocation and argument validation. The agent passes `max_tool_output_tokens` through ToolBatchExecutor into every individual execution, both concurrent and sequential.

```text
Execute validated tool
    ↓
Estimate returned text tokens
    ├─ within limit → unchanged result
    └─ oversized
         ├─ plain text → encode, slice, decode
         ├─ JSON object with string content → preserve metadata,
         │     shorten content, serialize and recheck whole result
         └─ JSON cannot safely fit → ToolExecutionError
```

The truncation helper in TokenEstimator keeps the leading token IDs and decodes them. For JSON documents it is insufficient to slice the serialized text:

```json
{"url":"https://example.org/article","content":"A lengthy article...","truncated":false}
```

A cut at an arbitrary token boundary may remove a closing quote or brace and cause a Pydantic JSON validation failure. Instead, ToolExecutor parses the JSON, temporarily empties its string `content` field, estimates the metadata cost, allocates the remaining allowance to content, and serializes and checks the entire result. If necessary, it reduces the content allowance further until the serialized object fits.

This preserves URL and metadata when possible. For a valid JSON response without a reducible string content field (for example an oversized search-result list), it deliberately fails the tool rather than returning malformed JSON. The expected ToolExecutionError becomes a failed ToolResult and the model receives the error instead of invalid data.

A new outer `ToolResult.truncated` boolean indicates executor-level truncation. The function_call_output envelope includes it alongside success, output and error. The inner WebFetchResult may already contain its own character-level truncation marker; these represent different layers and the executor does not rewrite the inner marker.

The cap covers the tool's returned string, not the entire function-call history or the JSON wrapper later sent to the model. The wall time of actual tool execution continues to be measured before truncation, while batch elapsed time includes processing around it.

---

## 3. Technical Decisions

### 3.1. Evaluation is observable, not hidden inside the loop

The new `ExecutionStepType.EVALUATION` uses the existing operation identity (`execution_id`, `step_id`, `sequence`, `iteration`) rather than a second tracing mechanism.

| Stream event | Interpretation |
| --- | --- |
| `llm_started` with `step_type=evaluation` | An evaluation attempt began. |
| `evaluation` | A valid structured judgment is available, regardless of pass or reject. |
| `llm_error` with `step_type=evaluation` | Evaluation failed, was incomplete or was skipped after its start because the context could not fit. |

EvaluationEvent extends FinishedOperationEvent and contains the structured evaluation result, elapsed time and optional token usage. A rejected judgment is marked as a **completed operation** with `evaluation_result.passed=false`. A malformed or unavailable judgment is a failed operation. This distinction allows the UI to show why the agent continued.

PersistenceMappers stores the result in the existing execution step's `output_data["evaluation_result"]` using JSON-compatible model serialization. Failed evaluations use the existing error-code mapping. No separate evaluation table or migration was added by this branch. AgentService consumes finished operation events and commits them with the usable final execution and artifact metadata, as in Phase 1.3.

Artifacts are created and their events published by ToolBatchExecutor before evaluation; a passing judgment does not create the file. The current persistence pathway collects all emitted artifact records, including candidates that receive a rejection. It does not associate an explicit approved/version status with an artifact or delete earlier candidates. Evaluation results are persisted with their operation steps, not as a foreign-key relationship to a particular report.

### 3.2. Research workspace and API integration

The first frontend replaces the need to manually operate the research workflow through Swagger. Vue 3, Vite, Pinia, TypeScript and pnpm were selected following the PKB frontend conventions instead of introducing Streamlit.

The architectural boundary is straightforward: the browser sends typed HTTP requests; FastAPI and the agent own orchestration, evaluation, persistence and secrets.

| API operation | Use |
| --- | --- |
| `POST /agent/run` | Start research or submit a follow-up; stream lifecycle events. |
| `GET /sessions` | Restore the saved research sessions. |
| `GET /sessions/{session_id}/executions` | List a session's runs. |
| `GET /executions/{execution_id}` | Retrieve final outcome and metrics. |
| `GET /executions/{execution_id}/steps` | Rebuild the execution timeline. |
| `GET /executions/{execution_id}/artifacts` | Retrieve persisted artifact metadata. |
| `GET /artifacts/{artifact_id}/download` | Read or download stored Markdown. |
| `PATCH /sessions/{session_id}` | Rename a research session (new in this branch). |

The frontend uses four Pinia stores for API access (agent, session, execution and artifact). Its workspace composable coordinates requests, history and live state. The stream parser uses fetch and ReadableStream because the run endpoint is POST-based; it is not an EventSource GET request.

The parser keeps a buffer across network reads, decodes UTF-8 incrementally, recognizes complete SSE frames and accumulates data lines. It terminates on `done` or `error` and treats EOF without a terminal event as an interrupted execution. The reader is cancelled and its lock released during cleanup.

Live and historical steps share a timeline representation. The same step ID identifies the start and outcome, regardless of concurrency or network chunk boundaries. For saved evaluations the frontend reconstructs the result from `output_data.evaluation_result` with basic runtime shape checks. It is therefore possible to see the same judgment when reopening a completed execution.

Markdown is rendered with raw HTML disabled. This is a useful rendering safeguard, not a complete security or authentication layer. The layout, styles, resizing and theme components are intentionally left to the existing [frontend documentation](frontend-implementation.md).

### 3.3. Session renaming and terminal errors

The new SessionUpdate DTO validates a title length of 1–255 characters. The router delegates to SessionService, which opens a short transaction and calls SessionRepository.update_title. The SQLAlchemy update returns the updated Session entity; missing IDs result in SessionNotFoundError. The corresponding DTO is returned after the transaction commits. The backend does not trim whitespace in this DTO.

SSE responses may already have HTTP 200 headers by the time an operation times out. Consequently the status code alone cannot communicate a late execution failure. The terminal ErrorEvent is essential to inform the browser and the persisted execution lifecycle.

The Phase 1.3 AgentService error-and-cleanup flow is retained. The branch adds logging of the terminal event's type and execution ID. Synthesis explicitly catches asyncio.CancelledError, publishes an LLM error with code `cancelled` and re-raises so cancellation and the outer timeout are not swallowed. A disconnected browser cannot be guaranteed to receive a final event; failed runs are still finalized where possible, and partial operation records are not generally committed in the failure path.

---

## 4. Configuration & Parameters

The following are defaults in the reviewed branch, not necessarily the active values of a developer's local environment.

### 4.1. Evaluation configuration

| Parameter | Default | Purpose |
| --- | ---: | --- |
| `max_evaluation_token_budget` | 1,500 | Maximum evaluation output allocation per invocation, subject to model limits. |
| `source_evidence_token_budget` | 3,000 | Aggregate allowance for selected evidence items. |
| `max_input_tokens` | 12,000 | Preferred estimated evaluator input. |
| `max_allowed_input_tokens` | 24,000 | Upper estimated evaluator input bound, also limited by model context. |
| `acceptance_threshold` | 8.0 | Minimum score in addition to the model's true verdict. |
| `max_evaluations` | 2 | Maximum number of evaluation attempts per run. |

EvaluationConfig inherits BaseSettings. Its values can be overridden using environment variables such as `MAX_EVALUATIONS`; unlike AgentConfig, it does not explicitly configure .env loading or validation bounds. The prompt itself contains the default passing threshold of 8, so a change to the numeric threshold alone does not change all the judge's instructions.

### 4.2. Changes to run and provider configuration

| Parameter | Before | After |
| --- | ---: | ---: |
| `max_total_tokens` (`MAX_AGENT_TOKENS`) | 100,000 | 130,000 |
| `max_tool_output_tokens` | — | 4,000 |
| `summary_max_output_tokens` | 2,000 | renamed to `execution_summary_max_output_tokens` (2,000) |
| `openai_timeout` | 30 s | 90 s |
| `openai_max_retries` | 2 | 1 |

The existing defaults remain 10 total research/synthesis iterations, 20 tool calls, 3 identical tool executions, 5 concurrent tool calls, 25,000 synthesis reserve, 1,024 minimum output, 2,000 input safety margin and 120 seconds for the entire agent run. Context compression defaults remain at 15,000 unsummarized tokens, one protected recent iteration and up to three attempts.

Increasing the SDK timeout and decreasing retries reduces the likelihood that a slow valid research or synthesis call is prematurely retried. The 120-second outer deadline still limits the overall agent operation; a 90-second SDK setting plus a retry does not extend it.

---

## 5. Problems, Solutions & Lessons

| Problem encountered | Implemented response | Remaining trade-off |
| --- | --- | --- |
| Successfully generated reports could be incomplete or ungrounded. | Add a structured artifact judge and feed rejected judgments back to research. | Model judgments may be inaccurate and acceptance is not mandatory for all completion paths. |
| Tool output caused rapid context growth in long research runs. | Apply a local token cap before storing/replaying results. | Important text may be lost from the end of a page; the entire call and wrapper still consume tokens. |
| Truncating serialized web-fetch output broke JSON parsing during evidence extraction. | Truncate the content field, preserve metadata, verify serialized length; fail unsupported oversized JSON safely. | No generic structured truncation strategy for search-result lists; direct mapper parsing assumes valid successful output. |
| Research evaluation adds input, reasoning and generation costs. | Bound evaluator input/output and attempts; account for actual usage; adjust global default. | No proactive evaluation admission against the remaining global run budget. |
| A rejected judgment could be confused with failed model execution. | Separate the operation status from the evaluator verdict. | The frontend must interpret both fields rather than treating every completed step as acceptance. |
| Late stream errors were hard to identify from HTTP status alone. | Terminal event logging, typed stream outcomes and explicit synthesis cancellation reporting. | Failed or interrupted runs may not preserve every intermediate step. |
| Live execution and saved history could produce inconsistent timeline state. | Reuse operation IDs and map persisted and streamed steps to the same representation. | Only stored metadata is reconstructed, not the raw model transcript or evidence. |

### Follow-up engineering considerations

These are limitations identified from the reviewed source, not additional implemented features:

- **Quality-gated artifacts:** associate each evaluation with an artifact ID, distinguish draft/rejected/approved reports and decide when revisions supersede earlier artifacts. Today, created candidates remain visible and eligible for persistence even when not accepted.
- **Evidence selection:** deduplicate by URL, prioritize fetched primary-source passages over snippets and choose relevant excerpts rather than skipping a whole oversized source. Retrieval/reranking may become useful here; full RAG infrastructure is not part of this phase.
- **Resource guarantees:** estimate and admit evaluator requests against actual remaining run budget (including synthesis reserve), re-estimate the final serialized payload and schema overhead, and establish separate research profiles for quick versus exhaustive tasks.
- **Tokenizer consistency:** counting uses `encode_ordinary`, whereas the new truncation helper uses `encode`. Arbitrary source text resembling special tokens could trigger an encoding error during truncation. Use compatible ordinary-text tokenization for both and verify a decoded plain-text result still fits.
- **Evaluation rigor:** calibrate the judge with a curated set of known cases and human/reference judgments; measure false acceptance and false rejection instead of assuming a score of 8 is objectively calibrated. Add adversarial-source and evidence coverage tests.
- **Trust boundaries:** evaluator instructions treat research content as untrusted, but prompt guidance alone cannot prove resistance to indirect prompt injection. Application-enforced output validation, source provenance and tool permissions remain important for MCP and future external integrations.
- **Public access:** before offering the application broadly, add authentication/authorization, per-user resource limits and isolation appropriate to the deployment. The local workspace is a demonstration environment.

---

## 6. Validation

### 6.1. Automated validation

The following results are reported in [PR #11](https://github.com/Peibolardo/autonomous-research-assistant/pull/11). This documentation review inspected the branch and its tests; it did not rerun the suites or make live provider calls.

| Check | Reported result |
| --- | --- |
| Backend pytest | 278 passed, 1 skipped |
| Skipped test | Persistence integration test; requires a dedicated PostgreSQL test database |
| Backend mypy | Passed |
| Ruff import and undefined-name checks | Passed (not a claim that every lint/format rule passed) |
| Frontend tests | 5 passed |
| Frontend type checking | Passed |
| Frontend production build | Passed |

Automated provider calls were mocked. The tests in [test_artifact_evaluation.py](../backend/tests/test_artifact_evaluation.py) use parametrized cases:

| Case | Expected behavior |
| --- | --- |
| Accept | Emit completed evaluation, persist result, terminate with evaluation_passed. |
| Reject | Persist completed judgment with false verdict and inject revision guidance into later model input. |
| Invalid JSON | Emit failed step with invalid_response, allow research to continue. |
| Incomplete response | Emit failed step with incomplete code. |
| Provider connection failure | Emit failed step with connection code, continue normal research. |
| Input budget prevents evaluation | Close the started step with incomplete code, make no evaluator provider call. |
| Attempt limit already reached | Skip evaluation without creating an evaluation step. |

The tests verify start/outcome correlation, output-data mapping, reported token usage and LLM time accounting, and the empty research response content on early acceptance. Other updated tests cover tool truncation/validation and observability. Frontend [stream tests](../frontend/tests/executionStream.test.ts) cover fragmented UTF-8 and frames, interrupted streams, operation correlation, quality rejection and failed evaluator invocations.

These are functional integration checks, not a statistical validation of the judge's factual accuracy.

### 6.2. Manual verification

Development discussions report successful real-provider evaluator tests, including a deliberately deficient report used to exercise the rejection path, and earlier timeout and truncation/JSON failures that motivated the fixes. Exact evaluator scores and token totals for those final live tests are not recorded in the PR and are not reconstructed here.

A useful repeatable smoke checklist:

1. Ask a direct question without requesting a report. Verify no evaluation step is emitted.
2. Request a focused evidence-backed report. Verify artifact creation, evaluation result, usage and timeline; inspect the document rather than relying solely on its score.
3. In a controlled mocked test, return a valid failed evaluation and confirm the next research input contains the specific deficiencies. A natural-language request for a poor report is not a deterministic regression test.
4. Trigger an oversized web-fetch result. Confirm the outer truncation flag, valid JSON/URL metadata and successful evidence extraction.
5. Interrupt a run or simulate a provider failure; confirm the browser reports an interrupted/failed run rather than waiting indefinitely. Reopen a usable past execution and inspect the persisted evaluation.

### 6.3. Run locally

Using the existing backend environment, database configuration and provider keys documented in the README:

```bash
cd backend
docker compose --env-file .env -f ../docker-compose.yml up -d
uv sync --locked
uv run alembic upgrade head
uv run python -m uvicorn app.main:app --reload --reload-dir app
```

In a second terminal from the repository root:

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

The workspace is available at http://localhost:5173. Vite forwards /api to the backend at http://127.0.0.1:8000 by default. Configuration examples are in frontend/.env.example. For repeatable backend checks, run pytest and mypy through Python modules as previously required on the managed Windows development environment. The frontend scripts include `pnpm test`, `pnpm type-check` and `pnpm build`.

---

## 7. Interview Preparation

**Why did you introduce an evaluator?**  
Execution success is not equivalent to task quality. A report may exist while failing the user's objective. The evaluator uses a separate invocation with a rubric and available evidence to produce actionable feedback and a machine-readable verdict.

**How does the evaluator influence the agent?**  
A valid passing verdict at or above the configured threshold completes the run. A rejected result is added to the research context, so the model can investigate deficiencies and create a revision. The application retains control of attempts, iterations, tool calls, budget and time.

**What is the difference between structured output and tool calling?**  
Tool calling returns a request to execute an external action. Structured output constrains the response itself. Here a Pydantic-generated strict schema and local validation allow the agent to read an evaluator score and verdict reliably.

**Why maintain evidence independently of the research summary?**  
Summaries compress working context and may omit source details. The evaluator benefits from source observations distinct from that summary, although only bounded evidence is provided. It must distinguish insufficient evidence from verified factual support.

**How did you avoid growing context uncontrollably?**  
Existing proactive budgets and compression are complemented by a per-tool output limit. We preserve structured JSON metadata when truncating content, cap evaluator input and output, limit attempts and count actual provider usage in the run totals.

**Is the new quality gate a guarantee?**  
No. It applies to generated artifacts, shares the research model, sees limited evidence and can be skipped or fail. Further calibration, stronger evidence selection and explicit artifact approval status would be required for a more rigorous quality gate.

**How are evaluation results exposed to clients?**  
They are first-class execution steps with correlated SSE start/outcome events, token usage and duration. A rejection is a completed evaluation operation; invocation failure is a failed operation. The structured result is stored in the existing step metadata and reconstructed in the historical timeline.

---

## Phase 1.3.5 — Final Status

- [x] Frontend research workspace connected to existing backend APIs and SSE.
- [x] Session rename operation with validation and persistence.
- [x] Structured artifact evaluator with a dedicated rubric, evidence and attempt limits.
- [x] Feedback-driven report revision integrated into the bounded research loop.
- [x] Per-tool output cap with JSON-aware truncation and model-visible truncation flag.
- [x] Evaluation observability through live events, usage, duration and persisted execution steps.
- [x] Backend and frontend validation reported in PR #11.
- [ ] Stronger evaluator admission, explicit approved-artifact lifecycle, judge calibration and production-grade access controls (future improvements; not phase completion requirements).

The project now demonstrates a stateful, observable research agent that can evaluate its own generated reports and use the judgment to improve subsequent research. Phase 1.4 will build on this foundation by exposing and consuming tools through a standardized external protocol rather than changing the project's research objective.
