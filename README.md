# 🔎 Autonomous Research Assistant

An AI-powered research assistant designed to autonomously investigate questions, interact with external tools, retrieve information from multiple sources and generate structured, evidence-based research reports.

The project progressively evolves from a single tool-using agent into an advanced multi-agent system, exploring the fundamentals of Agent Engineering, workflow orchestration and professional Python development.

## ⚙️ Current capabilities

The Autonomous Research Assistant currently implements a stateful,single-agent research architecture with the following capabilities:

- Autonomous research through iterative LLM and tool execution.
- Web search, page extraction, calculations, and Markdown report generation.
- Concurrent tool execution with argument validation and repetition protection.
- Context engineering through token budgeting and dynamic context compression.
- Execution limits, early termination, timeouts, and tool output protection.
- Persistent research sessions, execution history, artifacts, and long-term memory.
- Real-time execution observability through Server-Sent Events (SSE).
- Evidence-based artifact evaluation using structured LLM outputs.
- Feedback-driven self-correction and quality-based termination.
- An interactive research workspace with execution timelines, metrics, evaluation results, and artifact visualization.
- MCP server exposing selected internal tools through a standardized protocol.
- MCP client supporting authenticated external tool discovery and remote execution.
- Dynamic tool discovery and execution-scoped tool registries, enabling the agent to extend its capabilities at runtime.
  
## 🎯 Project objectives

As it evolves, the assistant is planned to:

- Accept research questions and produce structured, evidence-oriented reports.
- Search the web and retrieve relevant page content.
- Use tools through validated, controlled tool calls.
- Calculate values when a research task needs quantitative reasoning.
- Generate a final research document.
- Progress from a single agent loop to stateful workflows and specialized collaborating agents.
- Preserve execution and research data in PostgreSQL as persistence is introduced.
- Expose its capabilities through a FastAPI API with interactive Swagger documentation.
- Provide an interactive research interface through Vue.
- Expose internal tools and consume external capabilities through the Model Context Protocol (MCP).
- Automated artifact evaluation and feedback-driven refinement

## 🗺️ Learning and portfolio goals

By the end of the roadmap, the project should demonstrate practical understanding of:

- Python application design, typing, asynchronous programming, and testing.
- LLM integration and function calling.
- Tool architecture, validation and controlled execution.
- Autonomous agent loops, state and memory.
- Model Context Protocol (MCP), server and client development, and tool interoperability.
- Advanced workflow orchestration with LangGraph.
- Human-in-the-loop execution.
- Multi-agent architectures, delegation and coordination.
- Agent reliability, evaluation and observability.
- How to build a focused AI application that is understandable, maintainable, and explainable.

This is a complementary learning project. Its purpose is to deepen Python and agent-engineering skills while producing a functional, clearly documented portfolio example—not to recreate the scale of a full commercial research platform.

## 🧭 Learning roadmap

The project is organized into three levels and ten main phases, with supplementary milestones introduced as the architecture evolves.

### Level 1 — Single Agent

**Goal:** Understand and implement the fundamentals of an individual agent, including reliable execution, state management and standardized tool interoperability, before adopting an orchestration framework.

| Phase | Focus | Planned learning |
| --- | --- | --- |
| **1.1 — LLM Tool Calling** | Connect the model to Python tools | Tool definitions and function calling, parameter schemas, execution and result handling, error cases, and controlled tool access. |
| **1.2 — Agent Loop** | Build the agent execution cycle | Model/tool iteration, action and observation handling, completion decisions, iteration limits, and stopping safely. |
| **1.3 — Agent State & Memory** | Give a run useful context over time | Execution state, conversation context, persistence, and the distinction between short-lived context and longer-term memory. |
| **1.3.5 — Research Interface & Agent Evaluation** | Provide an interactive research experience and introduce automated quality evaluation. | Frontend development, real-time SSE integration, execution visualization, artifact rendering, LLM-as-a-judge, structured evaluation, feedback-driven self-correction, quality-based termination and tool output protection. |
| **1.4 —  Model Context Protocol (MCP)** | Expose and consume tools through a standardized protocol | MCP architecture, JSON-RPC, server and client development, tool discovery, remote tool execution, transport mechanisms, and integration of external tools into the agent. |

**Outcome:** An independent, stateful and observable research agent that can select tools, manage execution reliably, evaluate and refine its generated artifacts, and expose and consume tools through the Model Context Protocol (MCP).

### Level 2 — Advanced Agent

**Goal:** Add explicit workflow control for longer, more complex research tasks. **LangGraph is introduced at this level**, after the fundamentals have been implemented and understood.

| Phase | Focus | Planned learning |
| --- | --- | --- |
| **2.1 — LangGraph Fundamentals** | Represent execution as a graph | Nodes and edges, shared state, StateGraph, and conditional routing. |
| **2.2 — Advanced Agent Workflows** | Plan and resume multi-step work | Cyclic execution, planning and task decomposition, checkpointing, interruption, and resumption. |
| **2.3 — Human-in-the-Loop** | Keep people in control of consequential steps | Approval workflows, human intervention, controlled tool execution, and recovery of paused runs. |

**Outcome:** An advanced research agent that can plan, execute, pause for human input, and resume a workflow.

### Level 3 — Multi-Agent Systems

**Goal:** Explore how specialized agents can divide and coordinate a larger research task.

| Phase | Focus | Planned learning |
| --- | --- | --- |
| **3.1 — Multi-Agent Architecture** | Define agent roles and boundaries | Supervisor patterns, specialized agents, delegation, shared state, and communication. |
| **3.2 — Agent Coordination** | Combine parallel or delegated work | Task distribution, handoffs, result aggregation, and failure handling. |
| **3.3 — Advanced Agent Reliability** | Make coordinated execution observable and bounded | Execution limits, tool permissions, evaluation, tracing, and observability. |

**Outcome:** A multi-agent research system that delegates focused work and consolidates the results into one report.

## 🧰 Initial tools

The first tool set is intentionally small and varied:

- **Web Search** — discover potentially relevant sources.
- **Web Fetch** — retrieve content from selected pages.
- **Calculator** — perform explicit mathematical calculations.
- **Document Generation** — turn research findings into a structured report.
- **MCP Discovery** — discover tools from configured external MCP servers and dynamically register them for the current agent execution.

### External MCP tools

The agent can discover and execute tools provided by configured external MCP servers at runtime.
Discovered tools are registered within the current execution and use the same validation, execution, error-handling, and token-management infrastructure as native tools.

External interoperability has been validated against GitHub's official
MCP server and ARA's own MCP server.

Web Search and Web Fetch share a Tavily client. Calculator evaluates bounded arithmetic locally. Document Generation saves UTF-8 Markdown under `backend/app/storage/` and returns file metadata. That directory is ignored by Git.

## 🏗️ Architecture

The application follows a **Python modular monolith architecture**: one backend application, one repository, and clearly separated internal responsibilities. The project will not start as a collection of microservices.

The planned conceptual boundaries are:

- **API:** FastAPI endpoints, request and response models, and Swagger documentation.
- **Application:** use cases and coordination of research runs.
- **LLM Integration:** model communication, centralized configuration and capability management.
- **Agents and orchestration:** agent loops, state, and later LangGraph workflows.
- **Tools:** tool definitions, registry, validation, execution, and results.
- **MCP Integration:** standardized tool exposure, external tool discovery, client-server communication, and integration with the existing tool execution infrastructure.
- **Infrastructure:** OpenAI API integration, PostgreSQL persistence, and external web access.
- **Presentation:** Vue-based research workspace and Swagger API documentation.
- **Evaluation:** Structured artifact assessment, evidence selection, corrective feedback, and quality-based termination.
- **Observability:** Real-time execution events, operation metrics, evaluation results, and persisted execution history.
- **Context Management:** Token estimation, execution budgets, context compression, session memory, and tool output protection.

These are design boundaries that will evolve progressively as the project introduces new capabilities, rather than a fixed folder structure or an implementation commitment for every component from the beginning.

### Centralized model and capability configuration

Model selection, supported capabilities, and model parameters will be configured centrally. Agent and application logic should request the capabilities they need without embedding model-specific assumptions throughout the code. This keeps model configuration separate from agent behavior and makes capability mismatches easier to handle deliberately.

### Tool interoperability through MCP

The application implements both an MCP server and an MCP client usingthe official MCP Python SDK and Streamable HTTP transport.

The MCP server exposes selected internal tools by reusing the existingtool registry, parameter validation, and execution infrastructure.

The MCP client supports dynamic tool discovery, authenticated remote connections, and external tool execution. Discovered tools are adapted to the application's internal tool contract and registered within an execution-scoped registry.

Native and remote tools share the same execution infrastructure, including error handling, execution metrics, output normalization,and token management.

This approach preserves the modular monolith architecture while
enabling interoperability with external AI applications and services.

## 🛠️ Technology Stack

| Technology | Version | Role |
| --- | --- | --- |
| **Python** | 3.13 | Application language and runtime |
| **uv** | 0.13.10 | Project, environment and dependency management |
| **FastAPI** | 0.165.0 | REST API and application framework |
| **Uvicorn** | — | ASGI server |
| **Pydantic** | 2.x | Data validation, serialization and schemas |
| **Pydantic Settings** | 2.x | Centralized application configuration |
| **Swagger / OpenAPI** | — | Interactive API documentation |
| **OpenAI Responses API** | — | Model interaction and function calling |
| **Tavily** | — | Web search and page extraction |
| **MCP Python SDK** | 2.4.x | MCP server and client development, standardized tool discovery and execution, introduced in Phase 1.4 |
| **LangGraph** | Planned | Advanced workflow orchestration, introduced at Level 2 |
| **PostgreSQL** | 16 |	Research session, execution step and artifact metadata persistence |
| **SQLAlchemy** | 2.x | Asynchronous ORM and database access |
| **Alembic** | - | Database schema migrations |
| **pytest** | 9.2.0 | Automated testing |
| **HTTPX2** | — | API integration testing |
| **Ruff** | 0.17.6 | Linting and code formatting |
| **mypy** | 2.4.1 | Static type checking |
| **Python logging** | Standard library | Centralized application logging |
| **Docker & Docker Compose** | - | Containerized development environment and service management |
| **Vue.js** | 3 | 	Interactive research workspace |
| **Tiktoken** | - |	Token estimation and tool output truncation |

Project dependencies and development tool configurations are managed through `backend/pyproject.toml`. Exact resolved dependency versions are maintained in `backend/uv.lock`, ensuring reproducible development environments.

Technologies marked as planned will be introduced progressively throughout the development roadmap.

## 🚀 Getting Started

### Prerequisites

- Python 3.13
- uv
- Git
- PostgreSQL 17 (Docker Compose for the bundled setup)

### Installation

Clone the repository:

```bash
git clone https://github.com/Peibolardo/autonomous-research-assistant.git
cd autonomous-research-assistant
```

`backend/` is the Python project root. Install its dependencies there.

```bash
cd backend
uv sync --locked
```

uv automatically manages the project's isolated virtual environment (`.venv`) and installs the dependencies defined in `uv.lock`.

### Environment Configuration

Create `backend/.env` with both provider keys and the database connection settings.

```dotenv
OPENAI_API_KEY=your-openai-api-key
TAVILY_API_KEY=your-tavily-api-key
POSTGRES_DB=ara
POSTGRES_USER=ara
POSTGRES_PASSWORD=your-local-password
DATABASE_URL=postgresql+asyncpg://ara:your-local-password@127.0.0.1:5434/ara
MCP_ENCRYPTION_KEY=replace-with-your-generated-fernet-key
```

Pydantic Settings also accepts optional environment overrides such as `APP_NAME`, `APP_VERSION`, `LOG_LEVEL`, `OPENAI_MODEL`, `SYSTEM_PROMPT`, `MAX_OUTPUT_TOKENS`, and `REASONING_EFFORT`.

Generate the MCP encryption key once from `backend/` and put it in your local `.env`. Keep that key across restarts so ARA can read existing credentials. Keep the key and tokens out of Git. [Fernet key documentation](https://cryptography.io/en/latest/fernet/#cryptography.fernet.Fernet.generate_key)

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### Running the Application

From `backend/`, start PostgreSQL with the bundled Compose file, apply the migrations, and launch the FastAPI server.

```bash
docker compose --env-file .env -f ../docker-compose.yml up -d postgres
uv run alembic upgrade head
uv run python -m uvicorn app.main:app --reload --reload-dir app
```

The application is available at `http://localhost:8000`.

| Resource | URL |
| --- | --- |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| Run the agent | `POST http://localhost:8000/agent/run` |

The `--reload` option enables automatic application reloading during development.

### Research workspace

Run the Vue frontend in a second terminal from the repository root. You need Node.js 20.19+ or 22.12+ and pnpm.

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open `http://localhost:5173`. Type a request to start a session, or select a saved session to view its previous executions and reports. The first request creates the session. The execution timeline shows tool status, timing, and errors from the API. Completed runs expose their Markdown reports and downloads in the right panel.

Vite forwards `/api` requests to FastAPI at `http://127.0.0.1:8000`. Copy `frontend/.env.example` to `frontend/.env` to change `ARA_BACKEND_TARGET` for local development and preview. `VITE_BACKEND_URL` controls the browser-facing API base path and defaults to `/api`.

```bash
pnpm type-check
pnpm test
pnpm build
pnpm preview
```

Serve the production files from `frontend/dist/` behind a reverse proxy that forwards `/api/*` to FastAPI, strips the prefix, and streams the event response without buffering. Frontend configuration is public. Keep provider keys in `backend/.env`.

## 🛠️ Development approach

Each phase will follow a consistent learning and engineering cycle:

1. Study the theory and the problem the capability solves.
2. Make and document the relevant design decisions.
3. Implement the capability in the application.
4. Test expected behavior, edge cases, and failure paths.
5. Record examples, limitations, trade-offs, and completion criteria.

The goal is to understand the agent-engineering fundamentals, not just to use a framework. We will introduce abstractions when they solve a problem we have already encountered. The product scope stays focused while each implemented capability is completed and documented to a portfolio standard.

## 🧪 Development & Code Quality

The project incorporates automated testing, linting, formatting and static type checking to maintain code quality, consistency and reliability throughout development.

Run the following backend commands from `backend/`.

### Automated Testing — pytest

Execute the complete test suite:

```bash
uv run python -m pytest
```

Execute a specific test file:

```bash
uv run python -m pytest tests/test_llm_endpoint.py
```

### Linting — Ruff

Analyse the codebase and identify potential issues:

```bash
uv run ruff check .
```

Automatically fix supported linting violations:

```bash
uv run ruff check . --fix
```

### Code Formatting — Ruff

Apply the project's formatting conventions:

```bash
uv run ruff format .
```

Verify formatting without modifying files:

```bash
uv run ruff format --check .
```

### Static Type Checking — mypy

Validate type annotations and detect type inconsistencies:

```bash
uv run python -m mypy
```

All development tools are configured centrally in `pyproject.toml` and managed as development dependencies through uv.

### Session memory

Completed and partial runs schedule a background update of the session's research summary.
The next run can use the previous summary if an update is still pending. Updates for the same
session are serialized within one application process. Pending updates can be lost when the
process stops, and separate application workers do not coordinate their updates.

## 📚 Technical documentation

Each completed milestone includes detailed documentation covering
theoretical foundations, architecture, implementation decisions,
validation, limitations, and lessons learned.

### Development milestones

- [Phase 1.1 — LLM Tool Calling](docs/phase-1.1-llm-tool-calling.md)
- [Phase 1.2 — Agent Loop](docs/phase-1.2.md)
- [Phase 1.3 — Agent State & Memory](docs/phase_1.3.md)
- [Phase 1.3.5 — Research Interface & Agent Evaluation](docs/phase_1.3.5.md)
- [Phase 1.4 — Model Context Protocol (MCP)](docs/phase_1.4.md)

### Additional documentation

- [Frontend Implementation](docs/frontend-implementation.md)
- [Python & Agent Engineering Developer Reference](docs/Python-and-Agent-Engineering-Developer-Reference.md)

## 🔄 Current Status

**Level 1 — Single Agent: Completed**

**v2.1 — LangGraph Fundamentals** *(in progress)*
 
- ✅ v1.1 complete — Connect the model to Python tools | Tool definitions and function calling, parameter schemas, execution and result handling, error cases, and controlled tool access.
- ✅ v1.2 complete — Build the agent execution cycle | Model/tool iteration, action and observation handling, completion decisions, iteration limits, and stopping safely.
- ✅ v1.3 complete — Give a run useful context over time | Execution state, conversation context, persistence, and the distinction between short-lived context and longer-term memory.
- ✅ v1.3.5 complete — Frontend development, real-time SSE integration, execution visualization, artifact rendering, LLM-as-a-judge, structured evaluation, feedback-driven self-correction, quality-based termination and tool output protection.
- ✅ v1.4 complete — Expose and consume tools through a standardized protocol | MCP architecture, JSON-RPC, server and client development, tool discovery, remote tool execution, transport mechanisms, and integration of external tools into the agent.
- 🔄 v2.1 in progress — Represent execution as a graph | Nodes and edges, shared state, StateGraph, and conditional routing. |


---

*This project is under active development. Implementation details and setup guidance will be updated as each phase is completed.*
