# Autonomous Research Assistant

An educational, portfolio-ready project that explores how AI agents can research a question, use tools, manage execution, and coordinate with other agents.

**Project status:** Phase 1.1.1 foundation implemented. Next up is Phase 1.1.2 — LLM Integration.

## Vision

Build one research assistant that grows through three deliberate stages: a single tool-using agent, an advanced workflow-driven agent, and finally a coordinated multi-agent system.

The project is designed to make agent engineering understandable through implementation. We will study the underlying ideas before introducing abstractions, and each phase will produce a coherent, testable capability. The scope is intentionally focused: small enough to complement the main project, yet complete enough to demonstrate sound engineering and explain the design in a portfolio or interview.

## What the project will do

As it evolves, the assistant is planned to:

- Accept research questions and produce structured, evidence-oriented reports.
- Search the web and retrieve relevant page content.
- Use tools through validated, controlled tool calls.
- Calculate values when a research task needs quantitative reasoning.
- Generate a final research document.
- Progress from a single agent loop to stateful workflows and specialized collaborating agents.
- Preserve execution and research data in PostgreSQL as persistence is introduced.
- Expose its capabilities through a FastAPI API with interactive Swagger documentation.

The foundation provides a FastAPI service, interactive Swagger documentation, and a health endpoint. The research capabilities above are planned.

## Learning roadmap

The project is organized into three levels and nine phases. Reliability, evaluation, and tool-safety controls will be introduced as soon as they are relevant, then strengthened as the system becomes more capable.

### Level 1 — Single Agent

**Goal:** Understand and implement the fundamentals of an individual agent before adopting an orchestration framework.

| Phase | Focus | Planned learning |
| --- | --- | --- |
| **1.1 — LLM Tool Calling** | Connect the model to Python tools | Tool definitions and function calling, parameter schemas, execution and result handling, error cases, and controlled tool access. |
| **1.2 — Agent Loop** | Build the agent execution cycle | Model/tool iteration, action and observation handling, completion decisions, iteration limits, and stopping safely. |
| **1.3 — Agent State & Memory** | Give a run useful context over time | Execution state, conversation context, persistence, and the distinction between short-lived context and longer-term memory. |

**Outcome:** An independent research agent that can choose tools, use their results, and decide when to finish.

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

## Initial tools

The first tool set is intentionally small and varied:

- **Web Search** — discover potentially relevant sources.
- **Web Fetch** — retrieve content from selected pages.
- **Calculator** — perform explicit mathematical calculations.
- **Document Generation** — turn research findings into a structured report.

Tool execution will be designed around validation, clear results, error handling, and appropriate limits. Specific providers and implementation details will be chosen during the relevant phases.

## Architecture

The application will use a **Python modular monolith**: one application, one repository, and one deployment, with clear internal boundaries. The project will not start as a collection of microservices.

The planned conceptual boundaries are:

- **API:** FastAPI endpoints, request and response models, and Swagger documentation.
- **Application:** use cases and coordination of research runs.
- **Agents and orchestration:** agent loops, state, and later LangGraph workflows.
- **Tools:** tool definitions, registry, validation, execution, and results.
- **Infrastructure:** OpenAI API integration, PostgreSQL persistence, and external web access.

These are design boundaries to grow into as the project needs them, not a folder structure or implementation commitment for the initial repository.

### Centralized model and capability configuration

Model selection, supported capabilities, and model parameters will be configured centrally. Agent and application logic should request the capabilities they need without embedding model-specific assumptions throughout the code. This keeps model configuration separate from agent behavior and makes capability mismatches easier to handle deliberately.

## Technology stack

| Technology | Role |
| --- | --- |
| **Python** | Application language and primary learning focus |
| **FastAPI** | HTTP API and interactive Swagger documentation |
| **OpenAI API** | Planned LLM interaction and tool calling |
| **Pydantic** | Data validation and schemas |
| **LangGraph** | Advanced workflow orchestration, introduced at Level 2 |
| **PostgreSQL** | Planned persistence for research and execution data |
| **pytest** | Automated testing |
| **Docker** | Planned reproducible runtime and deployment |
| **Streamlit** | Planned user interface |

The runtime dependencies in `pyproject.toml` are FastAPI, Uvicorn, Pydantic, and Pydantic Settings. The development group includes pytest, httpx2 for FastAPI's `TestClient`, Ruff, and mypy. Exact resolved versions are recorded in `uv.lock`.

## Development approach

Each phase will follow a consistent learning and engineering cycle:

1. Study the theory and the problem the capability solves.
2. Make and document the relevant design decisions.
3. Implement the capability in the application.
4. Test expected behavior, edge cases, and failure paths.
5. Record examples, limitations, trade-offs, and completion criteria.

The goal is to understand the agent-engineering fundamentals, not just to use a framework. We will introduce abstractions when they solve a problem we have already encountered. The product scope stays focused while each implemented capability is completed and documented to a portfolio standard.


## Local development

Install Python 3.13 and uv. From the repository root in PowerShell, run:

```powershell
uv sync --locked
uv run python -m uvicorn app.main:app --reload
```

`uv sync --locked` creates the local `.venv` if needed and installs the runtime and development dependencies from `uv.lock`. Pydantic Settings loads optional overrides from a local `.env`. The app starts with defaults, and you can set `APP_NAME`, `APP_VERSION`, or `LOG_LEVEL` as needed.

Open [Swagger UI](http://127.0.0.1:8000/docs) to explore the API. [GET /health](http://127.0.0.1:8000/health) returns HTTP 200 with `{"status":"ok"}`.

Run the development checks from the repository root:

```powershell
uv run python -m pytest
uv run ruff check .
uv run ruff format --check .
uv run python -m mypy
```

pytest discovers `tests/test_*.py`. Ruff checks errors, Pyflakes rules, and import ordering (`E`, `F`, `I`), and formats for Python 3.13 with a 100-character line length. mypy checks `app` and `tests` and requires typed function definitions.

On managed Windows systems, use the official Python Install Manager for Python 3.13 if required by application control. The commands above invoke Uvicorn, pytest, and mypy as Python modules, which can help when their standalone launchers are blocked.


## Learning and portfolio goals

By the end of the roadmap, the project should demonstrate practical understanding of:

- Python application design, typing, asynchronous programming, and testing.
- LLM integration, tool calling, agent loops, state, and memory.
- Workflow orchestration and human-in-the-loop controls.
- Multi-agent delegation, coordination, and result aggregation.
- Reliability practices such as bounded execution, evaluation, and observability.
- How to build a focused AI application that is understandable, maintainable, and explainable.

This is a complementary learning project. Its purpose is to deepen Python and agent-engineering skills while producing a functional, clearly documented portfolio example—not to recreate the scale of a full commercial research platform.

---

*This README describes the intended project direction. Implementation details and setup guidance will be updated as each phase is designed and completed.*
