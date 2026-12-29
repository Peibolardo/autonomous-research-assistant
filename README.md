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
- Session renaming and cascading deletion, with per-session coordination between research and session changes.
- In-workspace MCP management with encrypted credentials, availability controls, connection testing, and tool inspection.
- Local Docker deployment with Nginx, automatic database migrations, and persistent storage.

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

### Productization I

This milestone prepares the Level 1 agent for local use and portfolio demos. It adds session management and concurrency protection, MCP settings and credential persistence, research workspace improvements, and a Docker deployment with automated migrations. Backend and frontend validation run in separate CI jobs.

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


## 🏗️ Architecture

The application follows a **Python modular monolith architecture**: one backend application with clearly separated internal responsibilities, a Vue-based frontend, and PostgreSQL persistence.

### System architecture

The application is organized around the following architectural boundaries:

- **API:** FastAPI endpoints, request and response models, SSE streaming, and Swagger documentation.
- **Application:** Research execution coordination, session management, and application services.
- **LLM Integration:** Model communication, configuration, and capability management.
- **Agents and Orchestration:** Autonomous agent execution, research state, and future LangGraph workflows.
- **Tools:** Tool definitions, registration, validation, execution, and result processing.
- **MCP Integration:** Standardized tool exposure, external discovery, and remote execution.
- **Infrastructure:** Database access, external providers, credential encryption, and artifact storage.
- **Presentation:** Vue-based research workspace and integration management.

These boundaries evolve progressively as new capabilities are introduced, without prematurely adopting a distributed microservices architecture.

### Agent execution and context management

The agent operates through an iterative cycle of LLM invocations, tool execution, observation processing, and completion decisions.

Its execution infrastructure supports:

- Concurrent tool execution and repetition protection.
- Token budgeting, dynamic context compression, and output truncation.
- Execution limits, timeouts, and termination policies.
- Structured artifact evaluation and feedback-driven self-correction.
- Real-time execution events through Server-Sent Events (SSE).
- Token consumption, execution metrics, and operation history.

Agent orchestration remains separated from tool execution, persistence, and provider communication.

### Native tools

The application provides a focused set of built-in tools:

| Tool | Responsibility |
| --- | --- |
| **Web Search** | Discover potentially relevant sources through Tavily. |
| **Web Fetch** | Retrieve content from selected web pages. |
| **Calculator** | Perform bounded arithmetic calculations locally. |
| **Document Generation** | Generate and store structured Markdown research reports. |
| **MCP Discovery** | Discover and register external tools during agent execution. |

Native and external tools share the same internal tool contract, validation, execution, error-handling, metrics, and token-management infrastructure.

### MCP interoperability and dynamic tool discovery

The application implements both an MCP server and an MCP client using the official MCP Python SDK and Streamable HTTP transport.

- **MCP Server:** Exposes selected internal tools by reusing the existing tool registry and execution infrastructure.
- **MCP Client:** Supports authenticated remote connections, tool discovery, and external tool execution.
- **Dynamic Tool Discovery:** Adapts remote tools to the internal tool contract and registers them within an execution-scoped registry.
- **Integration Management:** Supports server enablement, encrypted credential persistence, credential replacement, connectivity testing, and tool inspection.

External interoperability has been validated against GitHub's official MCP server and ARA's own MCP server.

This approach extends the agent's capabilities without introducing provider-specific execution logic into the agent itself.

### Centralized model and capability configuration

Model selection, supported capabilities, and model parameters are managed centrally.

Agent and application logic request the capabilities they need without embedding model-specific assumptions throughout the code. This keeps model configuration separate from agent behavior and allows capability mismatches to be validated explicitly.

### Persistence and session memory

PostgreSQL, SQLAlchemy, and Alembic provide persistent storage and database schema management for:

- Research sessions.
- Agent executions and execution steps.
- Artifact metadata.
- Session summaries.
- MCP server settings and encrypted credentials.

Generated Markdown artifacts are stored separately from their database metadata.

Completed and partial executions schedule background updates of the session's research summary, allowing subsequent investigations to reuse previous research context.

A shared session operation manager coordinates research execution, summary updates, and session mutations to prevent conflicting operations within the same application process.

Session coordination is currently process-local; distributed locking and multi-worker coordination remain future considerations.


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
| **PostgreSQL** | 17 |	Research session, execution step and artifact metadata persistence |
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

### Docker deployment (recommended)

Requirements:
- Docker and Docker Compose.
- OpenAI and Tavily API keys.

1. Clone the repository.
2. Copy `.env.example` to `.env` and configure the required variables.
3. Generate and configure the MCP encryption key.
4. Execute:

```bash
docker compose -f docker-compose.prod.yml config --quiet
docker compose -f docker-compose.prod.yml up -d --build
```

Access the application at http://localhost:8080.

For additional startup commands, see the
[Application Initializer](application%20initializer).

For component-level development, configure the corresponding backend and frontend environment files and follow the development instructions.

## 🛠️ Development approach

Each phase will follow a consistent learning and engineering cycle:

1. Study the theory and the problem the capability solves.
2. Make and document the relevant design decisions.
3. Implement the capability in the application.
4. Test expected behavior, edge cases, and failure paths.
5. Record examples, limitations, trade-offs, and completion criteria.

The goal is to understand the agent-engineering fundamentals, not just to use a framework. We will introduce abstractions when they solve a problem we have already encountered. The product scope stays focused while each implemented capability is completed and documented to a portfolio standard.

## 🧪 Development & Code Quality

## Continuous Integration

The project uses GitHub Actions to automatically validate
backend and frontend changes on pushes and pull requests.

| Backend | Frontend |
| --- | --- |
| pytest with PostgreSQL | Frontend tests |
| Ruff linting | TypeScript validation |
| mypy | Production build |
| Alembic migration validation | Locked dependency installation |

Formatting and line-length checks are advisory to preserve the project's established code style.

The [CI workflow](.github/workflows/ci.yml) runs on pushes and pull requests. The backend job runs PostgreSQL-backed tests, Ruff, mypy, and Alembic validation on a separate database. Line-length and formatting checks report the existing style backlog as advisory. Other Ruff checks remain required. The frontend job uses the pnpm lockfile and runs TypeScript checks, tests, and the production build. CI uses test-only configuration values.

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
- [Productization](docs/productization.md)
- [Python & Agent Engineering Developer Reference](docs/Python-and-Agent-Engineering-Developer-Reference.md)
- [Docker & Deployment Engineering Developer Reference](docs/Docker-and-Deployment-Engineering-Developer-Reference.md)

## 🔄 Current Status

**Level 1 — Single Agent: Completed**

**Productization I: Completed**

**v2.1 — LangGraph Fundamentals** *(in progress)*
 
- ✅ v1.1 complete — Connect the model to Python tools | Tool definitions and function calling, parameter schemas, execution and result handling, error cases, and controlled tool access.
- ✅ v1.2 complete — Build the agent execution cycle | Model/tool iteration, action and observation handling, completion decisions, iteration limits, and stopping safely.
- ✅ v1.3 complete — Give a run useful context over time | Execution state, conversation context, persistence, and the distinction between short-lived context and longer-term memory.
- ✅ v1.3.5 complete — Frontend development, real-time SSE integration, execution visualization, artifact rendering, LLM-as-a-judge, structured evaluation, feedback-driven self-correction, quality-based termination and tool output protection.
- ✅ v1.4 complete — Expose and consume tools through a standardized protocol | MCP architecture, JSON-RPC, server and client development, tool discovery, remote tool execution, transport mechanisms, and integration of external tools into the agent.
- 🔄 v2.1 in progress — Represent execution as a graph | Nodes and edges, shared state, StateGraph, and conditional routing. |


---

*This project is under active development. Implementation details and setup guidance will be updated as each phase is completed.*
