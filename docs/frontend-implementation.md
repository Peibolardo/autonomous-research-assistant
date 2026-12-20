# ARA frontend implementation

The first ARA frontend is a three-panel research workspace. It connects to the existing FastAPI backend so users can follow an agent run as it happens, return to saved research, and read or download generated reports.

## What shipped

| Panel | What users can do |
| --- | --- |
| Sessions | Start a new research session or select a saved one. A new session is saved when its first request is submitted. |
| Research | Submit a request or follow-up, see model and tool operations grouped by iteration, review status and timing, inspect token and tool totals, and read the final answer. Saved executions can be reopened from the same panel. |
| Research reports | Select a generated report, read its Markdown headings, sections, and sources, and download the stored file. |

The desktop layout follows the original three-column wireframe. Execution metrics appear below the timeline, the request composer stays at the bottom of the research panel, and the download action sits below the report. The panels stack on narrow screens.

## Architecture

The frontend uses Vue 3, Vite, Pinia, TypeScript, and pnpm. Its stores and composables follow PKB conventions for setup stores, named functions, explicit returns, and brief documentation comments above function declarations.

- The agent, session, execution, and artifact stores call FastAPI with `fetch` and share HTTP error handling. Store methods return typed DTOs, report text, or the execution stream. [Stores](../frontend/src/stores) · [API interfaces](../frontend/src/interfaces)
- The workspace composable coordinates session selection, live runs, and saved history. The SSE reader handles frames split across network reads and matches an operation's start and outcome by step ID. Saved steps use the same timeline component. [Workspace composable](../frontend/src/composables/useResearchWorkspace.ts) · [SSE reader](../frontend/src/composables/useExecutionStream.ts)
- Vue components render the workspace and handle user interactions. Markdown is parsed with markdown-it with raw HTML disabled. [Workspace component](../frontend/src/components/ResearchWorkspace.vue) · [Markdown component](../frontend/src/components/MarkdownContent.vue)

## Backend integration

| Endpoint | How the frontend uses it |
| --- | --- |
| `POST /agent/run` | Starts a new run or follows up in an existing session. The response is a server-sent event stream carrying session and execution IDs, iteration and operation updates, artifact creation, and the terminal outcome. |
| `GET /sessions` | Lists saved research sessions. |
| `GET /sessions/{session_id}/executions` | Lists saved runs and requests for the selected session. |
| `GET /executions/{execution_id}` | Retrieves the selected run's status, metrics, and final answer. |
| `GET /executions/{execution_id}/steps` | Reconstructs the saved execution timeline. |
| `GET /executions/{execution_id}/artifacts` | Loads report metadata and the persisted IDs needed for preview and download. |
| `GET /artifacts/{artifact_id}/download` | Supplies Markdown for the preview and serves the downloadable file. |

After a run reports its terminal outcome, the frontend refreshes history and report metadata. Tool rows show the details available from the API, such as the tool name, status, duration, and error code. Raw tool results are unavailable through the current endpoints. A report becomes downloadable once the backend returns its persisted artifact ID.

## Running and validating

Start FastAPI using the backend setup instructions. In a separate terminal, run the following from the repository root. [README](../README.md#research-workspace)

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open `http://localhost:5173`. Vite forwards `/api` to FastAPI at `http://127.0.0.1:8000` by default. Set `ARA_BACKEND_TARGET` to change the Vite proxy target or `VITE_BACKEND_URL` to change the browser-facing API base path. For production, the reverse proxy must forward the SSE response without buffering. [Frontend environment example](../frontend/.env.example)

- Run `pnpm type-check` to check the Vue scripts and TypeScript configuration. `pnpm build` runs the same check before building.
- Three stream tests passed, covering split UTF-8 data and event frames, interrupted streams, and matching live operations with persisted steps. [Stream tests](../frontend/tests/executionStream.test.ts)
- Chrome checks covered live execution, a follow-up in the same session, saved history after reload, report selection, Markdown rendering, downloads, and mobile layout. The checks used FastAPI and PostgreSQL with a mocked OpenAI provider.
