# ARA — Productization & Portfolio Readiness

**Autonomous Research Assistant · Supplementary milestone between Level 1 and Phase 2.1**

**Branch:** `productization`  
**Scope:** Session lifecycle, persistent MCP configuration, research workspace improvements, deployment and validation.

## Quick index

| Topic | Section |
| --- | --- |
| Why a separate milestone? | [Context and objectives](#context-and-objectives) |
| Deleting sessions and reports safely | [P1 — Session and artifact lifecycle](#p1--session-and-artifact-lifecycle) |
| Async locks, context managers and cancellation | [SessionOperationManager](#sessionoperationmanager) |
| Managing external MCP servers | [P2 — MCP integration management](#p2--mcp-integration-management) |
| Fernet, SecretStr and safe logging | [Credential lifecycle](#credential-lifecycle) |
| Resource ownership and composition | [Lifespan refactoring](#lifespan-refactoring) |
| User-facing changes | [P3 — Frontend productization](#p3--frontend-productization) |
| Production containers and migrations | [P4 — Dockerization and deployment readiness](#p4--dockerization-and-deployment-readiness) |
| Regression tests and deployment checks | [P5 — Validation and portfolio readiness](#p5--validation-and-portfolio-readiness) |
| What remains before public deployment? | [Architectural decisions and limitations](#architectural-decisions-and-limitations) |

## Context and objectives

Level 1 established ARA's autonomous execution loop, validated tool calling, bounded concurrency, context compression, persistent sessions and artifacts, SSE observability, artifact evaluation and MCP interoperability. Those capabilities were sufficient to demonstrate agent engineering, but a usable product needs more than a successful model invocation: users must manage the data they create, configure integrations without editing source files, and start the entire application reproducibly.

This milestone deliberately sits outside the numbered learning phases. It preserves the modular Python monolith and the existing Vue workspace rather than rewriting the agent before learning LangGraph. P1–P5 are productization work packages, not new levels of the agent roadmap.

| Before | Productization direction |
| --- | --- |
| Sessions accumulate in history | Rename and delete sessions, including related executions and files |
| Session memory runs in the background | Coordinate mutation, research and summary work by session |
| MCP configuration relies on startup environment | Persistent catalog settings and encrypted credential replacement |
| Technical research interface | Manage sessions and integrations directly in the workspace |
| Development-oriented startup | Self-contained deployment images and ordered Compose startup |
| Existing tests | Regression coverage of new lifecycle and integration behavior |

**Evidence boundary.** The implementation described here was reviewed against the repository's `productization` branch at commit `384849c7761b9a758f7e4033c79d61211ff2712b` (comparison base `06494d3041f9ab413531fa557c5b277c28e690ae`). Source review verifies code and test definitions, not a fresh execution of the suite. The final MCP client and GitHub Actions workflow are included in this review; reported test results and observed CI status are distinguished from independently executed checks.

## P1 — Session and artifact lifecycle

### 1. Data ownership

A session is the logical boundary for research history. A run belongs to one session; steps and artifact metadata belong to a run. Files are stored outside PostgreSQL.

```mermaid
flowchart TD
    S[Session] -->|1 to many| E[AgentExecution]
    E -->|1 to many| T[ExecutionStep]
    E -->|1 to many| A[Artifact metadata]
    A -. file reference .-> F[Markdown file in storage]
```

The existing foreign keys use database-level cascading deletion, with ORM relationships configured to cooperate with database cascades (including passive deletes). The database can remove related rows when the session is deleted; it cannot remove an external Markdown file. This is the distinction between *relational ownership* and *physical storage ownership*.

The new session endpoints use the existing router, DTO, service and repository layers:

| Method | Backend route | Result |
| --- | --- | --- |
| GET | `/sessions` | Sessions in descending activity order |
| GET | `/sessions/{session_id}` | Single session metadata |
| GET | `/sessions/{session_id}/executions` | Run history |
| PATCH | `/sessions/{session_id}` | Updated session title |
| DELETE | `/sessions/{session_id}` | 204 No Content after deletion and cleanup |

The browser accesses these through its API base path; deployment Nginx removes the `/api/` prefix when forwarding.

### 2. Transactional deletion and file cleanup

`SessionService.delete_session()` performs an ordered operation:

1. Acquire the lock for the session UUID.
2. Open a database transaction and re-read the session; raise `SessionNotFoundError` if it no longer exists.
3. Collect the artifact file references belonging to the session. Collect references retained by other sessions when cleanup is needed.
4. Delete the parent session. PostgreSQL cascades the removal of its dependent rows.
5. Exit the database transaction successfully, committing the deletion.
6. Invoke `ArtifactService.remove_files()` with the collected and retained references.
7. Release the session lock after cleanup finishes.

```mermaid
flowchart TD
    A[Acquire session lock] --> B[Read session and artifact references]
    B --> C[Delete session in transaction]
    C --> D{Commit successful?}
    D -->|No| E[Rollback; leave files intact]
    D -->|Yes| F[Resolve and remove unreferenced files]
    F --> G[Release lock and return 204]
    E --> H[Propagate failure; release lock]
```

**Why collect references first?** Once the cascade commits, the artifact rows that contain the locations no longer exist. **Why delete files after commit?** A file unlink cannot be rolled back by PostgreSQL. Deleting the file first could make a still-valid artifact permanently unavailable if the database transaction fails.

The ordering intentionally favors relational integrity over perfect physical garbage collection: if physical cleanup fails after a successful commit, an orphan file may remain, but the application will not point the deleted session at missing files. Database and filesystem operations are not a single atomic transaction.

### 3. Filesystem cleanup protections

`ArtifactService` uses its configured storage directory, not arbitrary paths accepted from the caller. The cleanup implementation:

- Resolves the storage root; handles a missing root without failing the database deletion.
- Uses `PureWindowsPath` for persisted references so separators are interpreted consistently across Windows development and Linux deployment.
- Rejects absolute/rooted or drive-qualified references, empty paths, parent traversal, colons and NUL characters.
- Resolves existing candidate paths and verifies that the resolved path is inside the storage root and is a regular file.
- Requires the resolved candidate to equal the original joined path, refusing symlinks or paths reached through a symlink.
- Resolves retained references so different reference spellings which point to the same file protect it from deletion.
- Skips missing files and logs cleanup failures rather than undoing committed database work.
- Runs the blocking cleanup in `asyncio.to_thread()`.

The cancellation path combines AnyIO's shielded cancellation scope with an asyncio task and `asyncio.shield()`. This protects post-commit cleanup when the HTTP client disconnects; the code awaits the cleanup before releasing the lock even after a cancellation is received.

The checks reduce path traversal and unintended deletion risk; they do not make a local filesystem an adversarial security boundary. Concurrent external filesystem changes can race between validation and unlink, and references are collected in a database snapshot. There is no distributed file lock, outbox, retry sweeper or automatic reconciliation process. A process crash after commit can leave an orphan. Shared references across sessions are protected by the retained-reference check, not by a global storage transaction.

### SessionOperationManager

#### 4. The race that motivated the abstraction

Consider an execution in progress while another request deletes its session. Without coordination, a run could read memory before deletion, then attempt to persist its steps after the parent has disappeared. Summarization could also load a stale title or summary, or attempt to update a deleted session. The correct unit of coordination is the session, not every request in the application.

A single global lock would prevent these races but would make independent users' research wait behind unrelated sessions. The solution is a small, shared, per-session lock manager in `backend/app/infraestructure/SessionOperationManager.py`.

#### 5. Implementation

```python
@dataclass
class SessionLock:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    references: int = 0


class SessionOperationManager:
    def __init__(self) -> None:
        self._locks: dict[UUID, SessionLock] = {}

    @asynccontextmanager
    async def operation(self, session_id: UUID) -> AsyncGenerator[None, None]:
        session_lock = self._locks.setdefault(session_id, SessionLock())
        session_lock.references += 1
        try:
            async with session_lock.lock:
                yield
        finally:
            session_lock.references -= 1
            if session_lock.references == 0:
                self._locks.pop(session_id, None)
```

The excerpt preserves the actual logic with comments and incidental whitespace omitted.

| Python construct | Meaning in ARA |
| --- | --- |
| `@dataclass` | Small internal record bundling a lock and reference count |
| `field(default_factory=asyncio.Lock)` | A new lock per record, rather than one shared default |
| `dict[UUID, SessionLock]` | Maps each active session to its own coordination state |
| `setdefault(key, value)` | Returns existing record or inserts a new one; the default expression is evaluated even if the key exists |
| `asyncio.Lock` | Coordinates coroutines on the same event loop; awaits without blocking the thread |
| `@asynccontextmanager` | Converts an async generator into an object usable with `async with` |
| `AsyncGenerator[None, None]` | Yields no useful value; no value is sent back into the generator |
| `yield` | Hands execution to the caller's context body while the lock is held |
| `finally` | Releases the manager reference after normal exit, exception or cancellation |

Usage becomes declarative:

```python
async with operation_manager.operation(session_id):
    session = await session_service.get_session(session_id)
    # Perform the coordinated operation.
```

The code before `yield` is the entering phase: resolve the correct lock, count the reference and await acquisition. The caller executes inside the critical section. On context exit, the inner async lock is released, then the outer finally updates bookkeeping. Exceptions in the caller's body propagate through the context manager; they do not bypass the finally block.

#### 6. Why reference counting includes waiting coroutines

Suppose execution A holds the lock, deletion B is waiting, and a new request C arrives. If A removed the dictionary entry immediately on release, B would still hold a reference to the original lock, while C could acquire a newly created lock for the same UUID. B and C could then mutate the same session simultaneously.

| Moment | A | B | C | References |
| --- | --- | --- | --- | --- |
| A enters | Holds lock | — | — | 1 |
| B requests | Holds lock | Waiting | — | 2 |
| C requests | Holds lock | Waiting | Waiting | 3 |
| A exits | Done | Acquires next | Waiting | 2 |
| B exits | Done | Done | Acquires next | 1 |
| C exits | Done | Done | Done | 0 → remove entry |

Incrementing before the await protects both active and waiting users. If a waiter is cancelled before acquiring the lock, its finally still decrements the count. If the owner fails during its work, `async with` releases ownership. When the last participant exits, the entry can be removed, avoiding unbounded accumulation of session UUIDs.

These bookkeeping changes contain no await between dictionary access and the increment, or between decrement and deletion. This is appropriate for the single-event-loop assumption; it is not thread-safe shared memory.

#### 7. Research, deletion and a queued request

```mermaid
sequenceDiagram
    participant A as Research A
    participant L as SessionOperationManager
    participant B as Delete B
    participant C as Research C
    participant DB as PostgreSQL
    A->>L: Acquire session X
    A->>DB: Verify session; start run
    B->>L: Acquire X (wait)
    C->>L: Acquire X (wait)
    A->>DB: Commit execution and steps
    A->>L: Release X
    L-->>B: Acquire X
    B->>DB: Read references; delete and commit
    B->>B: Cleanup unreferenced files
    B->>L: Release X
    L-->>C: Acquire X
    C->>DB: Verify session again
    DB-->>C: Missing
    C->>L: Release X
    C-->>C: SessionNotFoundError
```

The diagram illustrates this ordering of arrivals; a queued memory update can also contend for the same lock. Crucially, a request must validate existence *after* acquisition, not rely on a previous read. A new research request which explicitly identifies a deleted session does not silently recreate it.

`AgentService.execute_session()` holds the lock during loading of session summary and artifacts, creating the execution, consuming agent events, finalizing persistence and scheduling the background summary. It cancels/awaits the producer and finalizes a failed execution on interrupted streams within shielded cleanup. The terminal SSE event is yielded after leaving the lock. A new session is created before acquiring its own lock; the session is still re-read inside the critical section.

`SessionService.trigger_summarization()` takes the same manager's lock, reads the latest summary, closes the read scope before generation, and writes the new summary in a short transaction. Missing/unreadable artifacts are skipped. A failed generation preserves existing memory. If deletion wins first, queued summarization catches the missing-session error and skips the update. Rename and deletion share this same lock.

The summary is a background task, not part of the terminal response latency. A subsequent run may still observe the prior summary if it acquires the lock before the scheduled update. Shutdown cancels and awaits pending summaries.

#### 8. Scope and limitations

- An asyncio lock is **not reentrant**. If the same task tries to acquire its own lock again without releasing it, it waits on itself. Acquire once at the orchestration boundary; helper/repository methods inside it must not acquire again.
- Different session UUIDs map to independent locks, allowing concurrent research.
- The lock spans a logical operation, including model calls and stream processing where relevant; it does not mean a SQL transaction is held open throughout the run.
- The manager belongs in infrastructure because coordinating asynchronous operations is a reusable technical mechanism, while services decide *which* operations require coordination.
- This is coordination inside one application process/event loop, not a database row lock, not a distributed mutex, and not a durability guarantee. Multiple Uvicorn workers or replicas would each own separate maps.
- Holding a session lock across long research creates intentional queueing for that session. There is no explicit operation priority or queue timeout here.

## P2 — MCP integration management

### 9. From startup credentials to persistent integrations

Phase 1.4 established dynamic MCP discovery, adapters and execution-scoped tool registries. Productization does not replace that flow. It changes how the external server catalog is configured and managed.

The obsolete environment-based `MCPServerConfig` is removed. `MCPServerSettings` persists per-server state in PostgreSQL (migration `c3e17ab4d920_add_mcp_server_settings.py`). Server definitions themselves remain code-owned in `MCPSERVERS`, so this is not an arbitrary user-defined endpoint registry.

| Layer | Responsibility |
| --- | --- |
| Predefined catalog | Server name, URL, description, authentication requirement |
| `MCPServerSettings` | Server name, enabled state, encrypted token |
| `MCPServerSettingsRepository` | Seed missing settings, read and update rows |
| `MCPServerRegistry` | Runtime server objects combining catalog and persisted settings |
| `MCPManagementService` | Credentials, status changes, connectivity and inspection |
| `MCPClient` | Resolve available server, authenticate, list/call remote tools |
| `MCPDiscoveryTool` | Advertise available servers and enable execution-scoped discovery |

The catalog contains GitHub (authenticated) and ARA's own local MCP endpoint (no authentication requirement). Startup creates missing rows with enabled defaults set to the inverse of `requires_auth`; it reads existing settings rather than overwriting them. PostgreSQL is the source of truth; the registry is the process-local representation.

### 10. Enabled, available and connected are not synonyms

```python
@property
def is_available(self) -> bool:
    return self.enabled and (
        not self.requires_auth or self.encrypted_token is not None
    )
```

| State | Enabled | Credential present | Available | Connectivity known? |
| --- | --- | --- | --- | --- |
| New GitHub integration | No | No | No | No |
| GitHub configured | Yes | Yes | Yes | Only after a successful test/request |
| GitHub disabled | No | Yes | No | Not tested by management while unavailable |
| Local ARA default | Yes | Not required | Yes | Only after connection |

Availability is a local policy predicate; an invalid, expired or insufficiently scoped token can still make a server unavailable in practice. Connectivity is checked by opening an MCP session and listing tools, not by executing a remote operation. A successful inspection does not certify permission for every tool.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/mcp-servers` | Catalog and credential-free status |
| PATCH | `/mcp-servers/{name}` | Set enabled state |
| PUT | `/mcp-servers/{name}/credentials` | Replace Bearer credential |
| POST | `/mcp-servers/{name}/test` | Test connection by listing tools |
| GET | `/mcp-servers/{name}/tools` | Inspect remote name, description and schema |

Management requests resolve both enabled and disabled known servers. Discovery and execution use the available-only lookup. Disabling a server prevents subsequent remote calls even if an agent already discovered its tool definitions: `MCPClient` resolves availability again at call time. An already opened connection is not revoked retroactively. Unknown server names and unavailable settings are handled as failures rather than arbitrary network requests.

### Credential lifecycle

#### 11. Why encryption, not hashing?

A password used only for application login can be verified against a one-way hash. An external provider's Bearer token must be recovered exactly to build the HTTP Authorization header; hashing would make it unusable. ARA uses symmetric authenticated encryption through `cryptography.fernet.Fernet`. It protects confidentiality and authenticates encrypted data against tampering. It does not protect against a compromised process that can access both ciphertext and key.

The encryption key (`MCP_ENCRYPTION_KEY`) is an application secret stored separately from PostgreSQL, validated at lifespan startup. Losing the key prevents decryption of existing tokens; replacing it is not a transparent rotation. Back up the key securely with a restoration strategy, separately from database backups. No real key belongs in repository files or documentation.

`SecretStr` masks its value in ordinary representation/serialization. It is not encryption or secure memory. Explicit `get_secret_value()` retrieves the underlying text. ARA wraps the submitted token, the registry ciphertext and the decrypted token at their appropriate boundaries.

#### 12. Credential submission and publication


```mermaid
sequenceDiagram
    participant UI as Integration settings
    participant S as MCPManagementService
    participant F as CredentialEncryptionService
    participant DB as PostgreSQL
    participant R as MCPServerRegistry
    UI->>S: PUT credentials (SecretStr)
    S->>F: Encrypt submitted token
    F-->>S: Ciphertext
    S->>S: Acquire shared update lock
    S->>DB: Update latest row in transaction
    DB-->>S: Commit
    S->>R: Publish committed settings
    S-->>UI: Status DTO (no credential)
```

Credential replacement is write-only. DTOs expose name, description, URL, enablement, authentication requirement, credential presence and availability; neither plaintext nor ciphertext is returned. Initial credential configuration for an authenticated server enables it automatically; replacing an existing token preserves its enabled state. Attempting to enable an authenticated server without credentials raises a management error. Disabling does not erase the token.

A shared asyncio update lock serializes changes. The service reads the latest database row after acquiring it, updates within a transaction, and publishes to the registry after commit. If the DB operation fails, the registry is unchanged. The update task is shielded so cancellation does not leave a committed change unpublished before the next update enters. This is a local consistency guarantee, not distributed cache invalidation; a process restart reloads the database.

#### 13. Outbound authentication and logging

```mermaid
flowchart LR
    A[Agent or management endpoint] --> C[MCPClient]
    C --> R[Available server lookup]
    R -->|Encrypted token, if configured| F[Fernet decrypt]
    R -->|No token required| S[HTTP client + MCP session]
    F --> H[Authorization Bearer header]
    H --> S
    S -->|Yield client only| T[Remote tools/list or tools/call]
    T -->|Successful remote payload| V[Return tools or result unchanged]
    T -->|Remote is_error| E[Return empty error result]
    V --> A
    E --> A
```

The client opens a dedicated `httpx2.AsyncClient` and Streamable HTTP MCP session per discovery/call; tools/list follows pagination using `tools.extend(result.tools)`. It decrypts a selected credential immediately before constructing the header. The original Phase 1.4 connection architecture is retained; there is no connection pool shared across MCP invocations, no OAuth flow, and no refresh-token mechanism.

The final `@asynccontextmanager` method is annotated `_connect(self, server: MCPExternalServer) -> AsyncGenerator[Client]` and yields only the SDK client. Both public methods use `async with self._connect(server) as client`. The temporary tuple-based design that exposed the client alongside credentials to its callers was intentionally reverted. Authentication and transport ownership stay inside the connection context, not in discovery/execution business logic.

```mermaid
sequenceDiagram
    participant A as Discovery or tool call
    participant C as MCPClient._connect
    participant F as CredentialEncryptionService
    participant S as External MCP server
    A->>C: Enter context for available server
    opt Encrypted credential configured
        C->>F: Decrypt encrypted token
        F-->>C: SecretStr
        C->>C: Build Authorization header
    end
    C->>C: Set credential logging scope
    C->>S: Open HTTP transport and MCP session
    C-->>A: Yield Client only
    A->>S: tools/list (paginated) or tools/call
    S-->>A: Remote result
    A->>A: Extend tools or return result; sanitize remote errors
    A->>C: Exit context
    C->>S: Close session and HTTP client
    C->>C: Reset logging scope
```

Connection failures follow the sanitized error path described below; successful responses are not scanned for credentials.

A `ContextVar[bool]`, `mcp_credentials_in_use`, marks authenticated outbound operation context. Unlike a global Boolean, context variables are scoped to execution context and are propagated into child asyncio tasks by context copying. `set()` returns a token restoring the previous value; `reset()` is called in finally so subsequent work does not inherit the flag accidentally. The installed logging filter suppresses selected SDK/transport records during authenticated sessions, preserving application messages and unauthenticated diagnostics. It is targeted filtering, not automatic redaction of all logs in all libraries.

Known MCP/HTTP/OS communication errors are translated to sanitized `ToolExecutionError` rather than forwarding arbitrary provider messages. Nested asynchronous exceptions are matched via `except*`; unmatched failures are not indiscriminately swallowed. Management adds a 10-second bound to remote listing and translates expected failures into user-facing errors.

**Security boundary — response scanning is deferred.** The temporary `MCPClient._check_payload()` helper and credential scanning of successful discovery and execution payloads were removed. The final client returns successful tool definitions and call results without checking them for plaintext credentials or ciphertext. Remote `is_error=True` results are replaced with `CallToolResult(content=[], is_error=True)`, preventing propagation of raw remote error content. Credential decryption errors remain distinct from transport failures. Neither error sanitization nor scoped logging validates successful provider content: a remote tool description, schema or successful result could echo sensitive data and reach model context, inspection responses or downstream consumers. Credential-response scanning for discovery and execution (including tests proving rejection or redaction before any downstream exposure) is a deferred security requirement **before public deployment**, alongside broader secret handling and prompt-injection protections. The current design does not guarantee credential-free successful remote payloads.

### 14. How the agent still discovers tools

The shared application registry holds native tools, including discovery; each execution copies that registry. Discovery consults the current available-server catalog, calls list tools, returns internal metadata for adapter registration, and exposes new tool definitions in later model turns. Remote adapters use the shared client, so an updated credential is resolved when a later call connects. Management tool inspection does not register tools in the agent.

This preserves the separation from Phase 1.4: OpenAI function definitions at the model boundary, ARA's internal execution contract, and MCP request/result types at the external boundary. Productization changes configuration and availability, not tool execution or context management.

## Lifespan refactoring

### 15. Composition root and shared dependencies

Lifespan creates objects with application-wide ownership, configures shared dependencies and publishes them through `app.state` for request-level dependency injection. Like a Spring application's composition root/container, its role is assembly and lifecycle management, not research business logic.

| Helper in `lifespan_helper.py` | Responsibility |
| --- | --- |
| `initialize_mcp_registry(database)` | Seed missing catalog settings in a transaction, load rows, construct runtime registry |
| `build_tool_registry(tavily_client, mcp_client)` | Register calculator, search, fetch, document generator and MCP discovery |
| `mount_mcp_server(app, tool_registry, tool_executor)` | Make a native registry copy without discovery, mount inbound `/mcp`, run session manager and remove route at exit |

```mermaid
flowchart TD
    A[Read settings and validate model/key] --> B[Create operation manager and database]
    B --> C[Check PostgreSQL connection]
    C --> D[Open OpenAI and Tavily clients]
    D --> E[Seed MCP settings and construct registry/client]
    E --> F[Build tools, executor, tokenizer and memory service]
    F --> G[Publish shared objects on app.state]
    G --> H[Mount MCP server and start session manager]
    H --> I[Yield: serve requests]
    I --> J[Stop MCP server and remove route]
    J --> K[Cancel and await background summaries]
    K --> L[Close SDK clients]
    L --> M[Close database]
```

The encryption service, session operation manager and MCP update lock are shared per process; agent state and discovered tools are run-scoped. The shared memory service tracks its own background tasks. Asynchronous context managers ensure the cleanup portions execute when startup or request serving fails after entering the appropriate scope. No database migration is executed by lifespan; the deploy stack handles schema setup first.

## P3 — Frontend productization

The Vue frontend already presented the execution timeline, metrics, artifact preview and SSE events before this milestone. Productization extends the existing workspace rather than revisiting the visual design or moving agent logic into the browser.

| Improvement | User-facing behavior |
| --- | --- |
| Session contextual actions | Rename a session or request deletion |
| Deletion confirmation | Explicit consent before destructive action |
| Pending deletion | Prevent duplicate deletion; retain the session on failure; clear selected workspace only when relevant deletion succeeds |
| Integrations popover | Available integrations next to the research input |
| Settings dialogs | Enable/disable, submit or replace credential, test connection, inspect remote tools |
| Tool inspection | Collapsible tool list and metadata, not execution |
| Human-readable names | Display friendly labels while retaining the original technical identifiers |
| Pinia catalog store | Share in-flight request, cache successful catalog retrieval (including empty results), refresh deliberately |

The session UX does not abort active SSE simply because deletion is requested: backend coordination handles the sequencing. Existing SSE delivery and execution observability are preserved. Credential fields are submission-only and not populated from a returned token. Connectivity and tool inspection remain different actions; enablement and credential presence do not imply remote success.

Relevant code lives in `frontend/src/components/SessionPanel.vue`, `IntegrationsControl.vue`, `IntegrationSettingsDialog.vue`, `IntegrationName.vue`, `ResearchWorkspace.vue`, `frontend/src/stores/mcpIntegrationStore.ts` and the session/integration composables.

The important learning here is interface-to-backend consistency: the UI reflects confirmed server state; it does not replace the authority of the service, database or session lock.

## P4 — Dockerization and deployment readiness

### 16. Deployment architecture

ARA remains one modular backend, not a collection of research microservices. Docker separates independently operated runtime processes: backend, database, static frontend/reverse proxy and a one-shot migration job.

```mermaid
flowchart LR
    B[Host browser localhost:8080] -->|127.0.0.1:8080 to 80| N[Frontend Nginx]
    N -->|Vue static files| B
    N -->|/api/ forwarded to backend:8000| F[FastAPI backend]
    F -->|postgres:5432| P[(PostgreSQL 17)]
    M[One-shot Alembic service] --> P
    P --- V[(postgres_data)]
    F --- A[(artifact_data)]
    F --> X[OpenAI, Tavily, external MCP]
```

| Service | Image/source | Runtime responsibility |
| --- | --- | --- |
| postgres | `postgres:17` | Database, pg_isready health check |
| migrations | `ara-backend:0.1.0` | Run `alembic upgrade head`, then exit |
| backend | `ara-backend:0.1.0` | FastAPI/Uvicorn on internal port 8000 |
| frontend | `ara-frontend:0.1.0` | Serve Vue build and proxy API on port 80 |

The Compose project name is `ara-prod`. Only frontend publishes a host port, bound to loopback. Backend and PostgreSQL are reachable through the default Compose network using service names. The database and artifact named volumes retain state across ordinary container recreation.

The backend production image installs locked runtime dependencies at build time with uv, copies source and Alembic files, uses `/opt/venv`, and starts Python directly as a non-root `ara` user. The artifact directory is created and owned by that user. The frontend image compiles Vue in a Node/pnpm builder stage, then copies only compiled files into Nginx. Source bind mounts are not required in the production stack.

The Nginx configuration serves the SPA through `try_files`; `proxy_pass http://backend:8000/` strips the matching /api/ prefix. HTTP/1.1, buffering disabled, and a 300-second proxy read timeout preserve incremental SSE delivery. This is an inactivity timeout between upstream reads, not a guaranteed five-minute overall execution budget.

### 17. Startup sequence and readiness

```mermaid
sequenceDiagram
    participant C as Compose
    participant P as PostgreSQL
    participant M as Alembic
    participant B as Backend
    participant N as Nginx
    C->>P: Start database
    loop Health check
        C->>P: pg_isready
    end
    P-->>C: Healthy
    C->>M: Run alembic upgrade head
    M->>P: Apply schema migrations
    M-->>C: Exit 0
    C->>B: Start Uvicorn
    B->>P: Check connection and initialize MCP settings
    B-->>C: GET /health succeeds
    C->>N: Start frontend
    N-->>C: Serve on host loopback
```

The YAML anchor `x-backend-image: &backend-image` shares one image/build definition between backend and migrations. The latter overrides the image CMD. This ensures that the schema and application code are packaged from the same source. `depends_on` conditions enforce startup order: database healthy, migration service completed successfully, backend healthy, frontend start. A failing migration should prevent the dependent backend from starting in this startup sequence. Health ordering is not continuous recovery orchestration; the backend health endpoint is not proof every external provider is reachable.

### 18. Standardized startup

Create the root `.env` from `.env.example` with actual local secrets and an internally resolvable database URL. Preserve the Fernet key when retaining the database. Backend host development separately uses `backend/.env` and the development Compose stack.

From the repository root:

```bash
docker compose -f docker-compose.prod.yml config --quiet
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps -a
```

Open `http://localhost:8080`. The migration service should be exited successfully; it is not intended to remain running. Inspect logs with:

```bash
docker compose -f docker-compose.prod.yml logs -f
```

Stop the application while retaining data:

```bash
docker compose -f docker-compose.prod.yml down
```

Do not add `-v` unless deliberately resetting both the database and reports. The root `application initializer` records these commands. The companion [Docker & Deployment Engineering Developer Reference](Docker-and-Deployment-Engineering-Developer-Reference.md) contains the Dockerfiles and Compose file, instruction-by-instruction explanation, Linux, networking, secrets and troubleshooting exercises.

## P5 — Validation and portfolio readiness

### 19. What was verified

The snapshot contains regression tests for the newly introduced behaviors. The following table records test *coverage visible in source*, not a claim that every test was independently run during documentation.

| Test file | Behaviors asserted |
| --- | --- |
| `backend/tests/test_session_operations.py` | Shared lock for waiting tasks, independent sessions, cancelled waiters/owners, failed operation cleanup |
| `backend/tests/test_session_deletion.py` | Cascade and commit before file cleanup, rollback preserving files, unsafe/shared path handling, queued run rechecks session, coordination with summary, cancellation |
| `backend/tests/test_session_memory.py` | Latest summary, preservation on failure, token limits, same-session serialization |
| `backend/tests/test_mcp_management.py` | Invalid key/token, startup validation, encrypted persistence/reload, enablement, discovery-only connectivity, disabling discovered tools, rollback, cancelled update |
| `backend/tests/test_mcp_client.py` | Registry filtering, pagination, owned connections, sanitized transport/nested errors, remote-error sanitization, invalid ciphertext; successful discovery/execution credential checks are strict expected failures |
| `backend/tests/test_mcp_tools.py` | Private discovery metadata, idempotent registration, tool normalization, argument validation, truncation and run isolation |
| `backend/tests/test_history_api.py` | History, invalid IDs, safe artifact download |
| `frontend/tests/productization.test.ts` | Eight tests covering delete behavior, SSE preservation, catalog caching, actions, labels and closed initial controls |

The developer reported that the production startup was manually tested and working. The repository confirms the root environment template and standardized startup guide. The focused MCP client run reported by the developer was **11 passed, 2 xfailed** (`uv run python -m pytest tests/test_mcp_client.py`). The two strict expected failures correspond to deferred credential-response scanning: successful discovery returning a credential-bearing definition and successful execution returning credential-bearing content. Remote-error sanitization and invalid-ciphertext rejection remain ordinary passing cases. A strict xfail is an acknowledged unmet security requirement, not evidence that the check is implemented; an unexpected pass would fail the suite until the marker is revisited. No independent full-suite run was performed for this documentation review.

### 20. Regression commands and CI evidence

From `backend/`:

```bash
uv sync --locked
uv run python -m pytest
uv run ruff check .
uv run python -m mypy
```

From `frontend/`:

```bash
pnpm install --frozen-lockfile
pnpm type-check
pnpm test
pnpm build
```

These are existing development commands. On Windows, invoking Python modules avoids the previously encountered standalone launcher restrictions. Ruff formatting is a separate check, not implied by lint acceptance.

The final commit adds [`.github/workflows/ci.yml`](https://github.com/Peibolardo/autonomous-research-assistant/blob/384849c7761b9a758f7e4033c79d61211ff2712b/.github/workflows/ci.yml). CI runs on pushes and pull requests with read-only repository contents permission. Backend and frontend validate independently on Ubuntu runners.

| Job | Required checks and setup |
| --- | --- |
| Backend | Python 3.13, uv 0.13.10 with lockfile caching, `uv sync --locked`; PostgreSQL 17 service with readiness check and test-only database/provider settings; `pytest -ra`; Ruff lint excluding E501; mypy; Alembic upgrade, current-head verification and schema drift check on a separate clean database |
| Backend (advisory) | Line-length E501 and Ruff formatting diagnostics are `continue-on-error: true`, reporting the existing style backlog without forcing a repository-wide reformat or removing the developer's indentation/comments |
| Frontend | pnpm 12.15.0, Node 24, pnpm lockfile cache; frozen dependency installation, TypeScript checking, tests and production build |

The separate migration database matters because persistence tests can create schema directly through SQLAlchemy; passing those tests alone does not demonstrate that the Alembic history can reproduce the schema. CI uses test-only values rather than live provider credentials. It validates source, tests and migrations; it does not deploy to AWS or run the entire production Compose stack.

The README now identifies Productization I as complete, links the workflow and documentation, and gives streamlined local deployment instructions. The updated root application initializer records the required environment, startup, migration exit status, shutdown and rebuild commands.

**CI evidence:** the first [push-triggered CI run](https://github.com/Peibolardo/autonomous-research-assistant/actions/runs/52419263410) was observed for the reviewed commit. Its final status is recorded below; this is separate from the developer-reported focused MCP test result.

| Check in CI run #1 | Observed outcome |
| --- | --- |
| Backend dependency setup and PostgreSQL | Passed |
| Backend pytest | **328 passed, 2 xfailed** |
| Required Ruff lint | Failed: one fixable I001 (import block layout), in `backend/app/mcp/client/MCPClient.py:1:1` |
| Advisory line length and format | Skipped after required lint failure |
| mypy and clean-database migration validation | Skipped after required lint failure |
| Frontend dependency installation, type-check, tests and build | Passed |
| Overall workflow | Failed (backend lint) |

The Ruff diagnostic points to a surplus blank line following the import block, not to the deferred credential-response tests or an agent logic failure. A narrowly scoped `uv run --locked ruff check app/mcp/client/MCPClient.py --select I001 --fix` from backend/ would address that reported import layout; rerun CI afterward. No application changes were made as part of this documentation review, and skipped checks are not reported as passing.

A portfolio release checklist should verify:
- Backend and frontend regression commands complete; record counts and exit status.
- CI runs against the final commit, with controlled test configuration and no live secrets in logs.
- Fresh Compose startup succeeds from a correctly configured root environment.
- Run a research question, save a report, reload history and restart containers to verify persistence.
- Rename and delete a session, including artifact cleanup; test an unavailable MCP integration and valid credential replacement.
- README links to the productization/deployment documentation and describes the actual requirements and startup route.

## Architectural decisions and limitations

| Decision | Why postponed or retained |
| --- | --- |
| Research profiles and advanced configuration | Keep the current research experience focused; revisit policies once advanced workflows are understood |
| LangGraph | Phase 2.1 teaches graph orchestration without replacing working infrastructure unnecessarily |
| Authentication and user-level isolation | Current settings and sessions are application-scoped; future identity and ownership must be enforced at backend boundaries |
| Public quotas and rate limiting | Necessary to constrain model/vendor expenditure and abuse before open demos |
| AWS deployment | Learn repeatable local deployment first; infrastructure and IAM design later |
| Distributed locking | One process is enough for the current design; multi-replica mutations require a new coordination strategy |
| S3 artifact storage | Local named volume solves current deployment needs; PKB-style object storage is future integration |
| Credential-response scanning, broader secret scanning and OAuth | Keep on-demand MCP client design; successful discovery and execution payload scanning is deferred and required before public deployment; broader protections and token lifecycle remain separate work |

**Security boundary:** the production Compose stack is intended for local deployment. Binding Nginx to loopback is useful but does not implement application authentication, HTTPS, ownership checks, safe public demo quotas, remote tool permission governance or multi-tenant isolation. A public reverse proxy or cloud firewall change must not be treated as sufficient to make it suitable for internet exposure. MCP tokens can grant consequential upstream capabilities; use narrowly scoped credentials and never rely on the model as the sole authorization boundary. Successful remote discovery and execution payloads must be protected against credential exposure before public deployment; the two strict xfails explicitly track that gap.

## Conclusion — bridge to Phase 2.1

The milestone strengthens ARA around its agent rather than replacing it: session lifecycle and concurrency, encrypted integration configuration, a usable research workspace, durable local deployment and regression coverage. The existing LLM boundary, tool adapters, execution policy, token management, evaluation, SSE publisher, persistence and artifact services remain reusable.

LangGraph can become a new orchestration representation over these foundations. It should not be necessary to rebuild the MCP client, database settings, session locks, Docker images or frontend from first principles. The central engineering lesson is to separate the lifecycle of the product from the execution mechanics of the agent.

### Source map

Repository: [Peibolardo/autonomous-research-assistant](https://github.com/Peibolardo/autonomous-research-assistant/tree/384849c7761b9a758f7e4033c79d61211ff2712b). Primary implementation files: `backend/app/infraestructure/SessionOperationManager.py`, `CredentialEncryptionService.py`, `backend/app/services/{AgentService,SessionService,ArtifactService,MCPManagementService}.py`, `backend/app/mcp/client/`, `backend/app/core/{lifespan,lifespan_helper,logging}.py`, management and session routers, P4 Docker files, and listed test files. All diagrams are explanatory representations of the reviewed implementation.
