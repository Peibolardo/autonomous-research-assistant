# Phase 1.4 — Model Context Protocol (MCP)

[Back to the README](../README.md)

**Status** · Implementation complete in the feature branch, with documented limitations  
**Development milestone** · December 26, 2026  
**Release reference** · [PR #13 — Phase 1.4](https://github.com/Peibolardo/autonomous-research-assistant/pull/13), branch `phase_1.4`, head `768a7664a262f3682a71c2009aafbb50bbd85f2d`  
**Previous milestone** · Phase 1.3.5 — Research Workspace & Artifact Evaluation  
**Next milestone** · Productization I, then Level 2, Phase 2.1 — LangGraph Fundamentals

**Productization I reconciliation (December 29, 2026).** The outbound connection, authentication, error-handling and validation descriptions below reflect the final `productization` implementation at [commit `384849c`](https://github.com/Peibolardo/autonomous-research-assistant/commit/384849c7761b9a758f7e4033c79d61211ff2712b). The original Phase 1.4 release and PR #13 test results remain historical records. See [Productization](productization.md) for the later settings persistence and CI architecture.

The reviewed branch is 17 commits ahead of base `24b932e169aff081214e4c9cbbbe14fb005f9b6c`. This phase extends the tool infrastructure implemented in Phases 1.1 and 1.2 rather than replacing it. The main educational objective is to understand tool interoperability, protocol boundaries and how an existing autonomous agent can acquire external capabilities dynamically.

---

## 1. Theory & Concepts

### 1.1. From application-specific tools to interoperable capabilities

Before Phase 1.4, ARA already had a functional tool system. The model received function definitions, requested operations, and the application resolved the appropriate Python implementation, validated arguments, executed the tool and returned its result.

However, that system was internal to ARA. Another application could not discover and execute ARA's tools through a standard tool protocol; similarly, integrating a new external service required writing an ARA-specific tool implementation for it.

MCP introduces a standardized client-server boundary through which an application can discover and consume capabilities. It does not replace function calling, the model provider, the agent loop or the tool executor. Rather, it allows the same internal execution architecture to communicate with a wider ecosystem.

Phase 1.4 implements both directions:

| Direction | ARA's role | Objective |
| --- | --- | --- |
| Inbound | MCP server | Expose existing native ARA tools to an external MCP client. |
| Outbound | MCP host application, using an MCP client | Discover remote tool definitions and invoke those tools from ARA's agent loop. |

This also explains why the decision to implement the server first was useful: it allowed us to understand how an MCP tool definition and operation are represented, before adapting those same representations on the consuming side.

### 1.2. Host, client and server

In the outbound architecture, ARA is the host application. It contains the model, execution policy, user interface and research orchestration. Its MCP client manages communication with a configured server.

The server advertises its capabilities and executes the operations it owns. The server does not need to know how ARA's agent loop works or which model selected a tool.

```text
ARA host
  ├─ LLM client → OpenAI Responses API
  ├─ Agent / research state / execution policy
  └─ MCPClient → MCP protocol → external MCP server
                                   └─ external service / business logic
```

A model does not itself open the MCP connection in this implementation. It chooses an OpenAI function call; ARA translates the selected action into an MCP operation.

MCP can describe tools, resources and prompts, but the reviewed implementation integrates **tools only**. Resource discovery, resource reading and prompt retrieval are not implemented. Similarly, no sampling or other server-initiated model capability was integrated.

### 1.3. JSON-RPC and the distinction between protocol and transport

JSON-RPC represents requests, responses, errors and notifications. Streamable HTTP carries these protocol messages between the client and server. The JSON-RPC method describes an operation; HTTP supplies the communication channel.

ARA uses the MCP Python SDK to handle message transport, initialization, session management and result decoding, rather than constructing its own JSON-RPC infrastructure.

An illustrative discovery request is:

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/list"
}
```

An illustrative execution request to ARA's inbound server is:

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "calculator",
    "arguments": {"expression": "2 + 2"}
  }
}
```

A successful response contains a result such as:

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "content": [{"type": "text", "text": "4.0"}],
    "isError": false
  }
}
```

These examples show the protocol shape, not a standalone HTTP sequence. In the actual server tests, the client initializes the session, records the negotiated protocol version and session identifier, sends `notifications/initialized`, and includes the appropriate headers on later requests.

JSON-RPC IDs correlate protocol requests and responses. OpenAI `call_id` correlates an LLM function call with its output. ARA's execution IDs and step IDs correlate runs and observable operations. These are different identity domains and should not be confused.

The outbound SDK creates and manages sessions for ARA; it is not necessary to manually send initialization messages in each business method.

### 1.4. Streamable HTTP versus ARA's existing SSE

Both may involve event-stream responses, but their purpose is different.

| ARA's research SSE | MCP Streamable HTTP |
| --- | --- |
| `POST /agent/run` | `/mcp/` or an external endpoint |
| Application-level events such as iteration, tool completion, evaluation and done | Protocol-level messages carrying MCP operations and results |
| Browser consumes a research execution timeline | MCP SDK consumes protocol communication |
| Final research result and persistence coordination | Tool discovery and execution independent of the research workflow |

The new MCP endpoint is not another research-stream endpoint. Calling it directly does not start the agent, evaluate a report, create a research session or run the persistence workflow. It executes native tools through the shared executor.

### 1.5. Dynamic capability discovery

A tool definition consumes input context even when that tool is not invoked. Exposing every operation from every configured server to the model on the first request grows both the token estimate and the set of actions the model must consider.

ARA therefore starts with a small native toolset and a discovery tool. When a research objective requires an external capability, the agent can ask for the relevant server, collect its available definitions, and extend its own tool registry.

Dynamic discovery is not semantic tool search: the implementation loads all pages of the selected server's tool list. It avoids initial exposure and redundant schema copies in the discovery result, but discovered definitions remain part of subsequent tool-enabled model requests. Large tool catalogs can therefore still consume substantial context.

---

## 2. Architecture & Implementation

### 2.1. System overview

```text
                 FastAPI lifespan
                 ├─ shared OpenAI and Tavily clients
                 ├─ persisted MCP settings → MCPServerRegistry → MCPClient
                 ├─ global ToolRegistry (four native tools + discovery)
                 ├─ shared ToolExecutor
                 │
                 ├─ inbound registry copy (four native tools)
                 │    └─ MCPToolHandlers → create_mcp_server()
                 │         └─ Streamable HTTP mount /mcp/
                 │
                 └─ request dependencies → AgentService
                      ├─ copy global ToolRegistry for one execution
                      └─ Agent.run(..., tool_registry=run_registry)
                           ├─ ToolBatchExecutor → run ToolExecutor
                           ├─ native tools → local logic
                           └─ discovery / MCPTool → shared MCPClient
                                └─ on-demand external MCP session
```

| Component | Responsibility |
| --- | --- |
| [create_mcp_server](../backend/app/mcp/MCPServer.py) | Build the SDK server and bind list/call callbacks. |
| [MCPToolHandlers](../backend/app/mcp/MCPToolHandlers.py) | Translate inbound MCP tool requests to ARA's existing executor and map outcomes back to MCP. |
| [MCPExternalServer](../backend/app/mcp/client/MCPExternalServer.py) | Describe a configured endpoint, purpose, authentication requirement, enablement and optional encrypted token. |
| [MCPServerSettings](../backend/app/models/MCPServerSettings.py) | Persist application-scoped MCP settings; replaces Phase 1.4's environment-based MCPServerConfig during Productization I. |
| [MCPServerRegistry](../backend/app/mcp/client/MCPServerRegistry.py) | Select available configured servers and resolve normalized server names. |
| [MCPClient](../backend/app/mcp/client/MCPClient.py) | Discover paginated tools and execute remote calls through owned HTTP/session contexts. |
| [MCPDiscoveryTool](../backend/app/tools/implementations/mcp_discovery/MCPDiscoveryTool.py) | Expose server discovery as a permanent native agent tool. |
| [MCPTool](../backend/app/tools/implementations/mcp_tool/MCPTool.py) | Adapt an externally discovered tool to the internal BaseTool interface. |
| [ToolExecutionOutput](../backend/app/tools/ToolExecutionOutput.py) | Separate returned text from optional internal metadata. |
| [ToolRegistry](../backend/app/tools/ToolRegistry.py) | Copy available tools per execution and register discovered adapters. |
| [AgentService](../backend/app/services/AgentService.py), [Agent](../backend/app/agents/Agent.py) | Own execution-scoped availability, process discovery results and refresh model definitions. |

The SDK dependency added to the backend is `mcp>=2.4,<3`, resolved through uv. The implementation uses the SDK's Server and Client APIs together with httpx2 for outbound HTTP connections. No independently deployed MCP microservice is necessary: the inbound server is mounted inside the existing FastAPI application.

### 2.2. Inbound MCP server

#### Server construction and lifecycle

The inbound entry point is the factory `create_mcp_server(handlers)`, not a custom MCPServer class. It creates an SDK Server named `autonomous-research-assistant`, version `0.1.0`, with callbacks for `on_list_tools` and `on_call_tool`. Both callbacks delegate to MCPToolHandlers.

FastAPI lifespan initializes the provider clients, database, outbound MCP registry/client, and built-in tools. It then constructs a fresh inbound registry:

```python
native_registry = tool_registry.copy()
native_registry.tools.pop(MCPDiscoveryTool.name)
mcp_server = create_mcp_server(
    MCPToolHandlers(native_registry, app.state.tool_executor)
)
mcp_app = mcp_server.streamable_http_app(streamable_http_path="/")
mcp_route = Mount("/mcp", app=mcp_app)
```

The mount and session manager are active during the application lifespan. The route is appended while `mcp_server.session_manager.run()` is active, and removed in a finally block during shutdown. The effective endpoint is `/mcp/`.

The native-only registry exposes:

- `calculator`
- `web_search`
- `web_fetch`
- `document_generation`

The agent's outbound discovery tool is excluded deliberately. Discovered tools from individual research runs are never added to this inbound registry.

One implementation detail matters: MCPToolHandlers receives the filtered registry for listing and name admission, but the shared executor resolves against the original global registry. Its membership check therefore enforces the inbound boundary before execution. The code does not perform execution through a separate native-only executor.

#### Listing tools

MCPToolHandlers.list_tools reads the registered OpenAI-style definitions and translates them into SDK Tool objects:

```python
Tool(
    name=tool["name"],
    description=tool.get("description"),
    input_schema=tool.get("parameters") or {},
)
```

It returns a ListToolsResult. All four native tools are returned in a single list; the inbound callback does not implement pagination beyond accepting the SDK's pagination parameter. The schema originates from the same internal parameter model used when ARA exposes the tool to the LLM.

#### Executing an inbound tool

```text
External MCP client
    │ tools/call: CallToolRequestParams
    ▼
MCPToolHandlers.call_tool
    ├─ membership check against native-only registry
    ├─ generate a local UUID for call_id
    ├─ serialize MCP arguments dictionary with json.dumps
    ▼
ToolCall → shared ToolExecutor
    ├─ resolve native tool
    ├─ validate arguments
    ├─ execute
    └─ cap output at 4,000 tokens
    ▼
ToolResult → CallToolResult
    └─ TextContent + is_error flag
    ▼
External MCP client
```

If the requested name is not allowed, the handler raises MCPError with INVALID_PARAMS; the client receives a JSON-RPC error rather than a successful result containing an error flag.

If a known tool fails validation or has an expected execution error, the executor produces a failed ToolResult and the handler converts its public error into MCP text content with `is_error=True`. A successful result becomes text content with `is_error=False`. The handler does not expose the internal metadata, execution timing or truncation flag as separate MCP fields.

This is direct tool invocation, not the agent's batch execution flow. It does not publish agent lifecycle events or create historical execution records. Inbound document generation can write Markdown, but that does not make the file a persisted research artifact associated with a session.

---

### 2.3. Outbound server registry and authentication

There are two distinct registries in ARA, and their purpose must remain separate:

| Registry | Stores | Example lookup |
| --- | --- | --- |
| MCPServerRegistry | Configured MCP endpoints and credential references | `get_servers("github")` |
| ToolRegistry | Executable tool instances available to ARA | `get_tool("github__lookup")` |

Knowing a server is available does not mean all of its tools have already been discovered.

The current server catalog is declared in code in MCPServerRegistry.py:

| Name | Endpoint | Requires configured token? |
| --- | --- | --- |
| `github` | `https://api.githubcopilot.com/mcp/` | Yes |
| `ara` | `http://127.0.0.1:8000/mcp/` | No |

The ARA entry serves as a useful self-integration path: the research agent can discover and call its own MCP-exposed tools through HTTP. The registry description mentions calculator tools, although the actual inbound list exposes all four native tools.

At the original Phase 1.4 release, MCPServerConfig loaded application-scoped tokens from nested environment settings such as `MCP_TOKENS__GITHUB`. Productization I removed this obsolete configuration in favor of PostgreSQL-backed MCPServerSettings and management endpoints. MCPExternalServer now holds `name`, `description`, `url`, `requires_auth`, `enabled` and optional `encrypted_token: SecretStr`. The predefined catalog is combined with persisted settings; a server must be enabled and, if authentication is required, have an encrypted credential to be available. Unknown, blank or unavailable server names are rejected as ToolExecutionError; valid lookups are stripped and lowercased.

Availability does not establish authentication success. An invalid, expired or insufficiently authorized token may still fail at the remote endpoint.

When connecting, CredentialEncryptionService decrypts the token immediately before constructing the Authorization header. Credentials are not intentionally supplied as model inputs or discovery metadata. However, the client does not scan successful remote tool definitions or call results, so it cannot guarantee that an external server's successful payload is free of credential echoes. Response scanning remains a requirement before public deployment. The SDK and remote server handle the actual request. No token exchange, OAuth authorization flow, refresh mechanism, interactive consent or per-user credential store is implemented.

The inbound MCP mount does not add its own authentication check. Do not equate outbound Bearer authentication with securing inbound tool exposure; they are independent concerns.

### 2.4. MCP client, connection ownership and pagination

MCPClient is shared at application scope, but it does not hold a persistent active connection to every server. It resolves a server from MCPServerRegistry and opens a fresh HTTP client and MCP session for each discovery operation or remote tool invocation.

The context manager pattern is:

```python
@asynccontextmanager
async def _connect(self, server: MCPExternalServer) -> AsyncGenerator[Client]:
    headers: dict[str, str] = {}
    if server.encrypted_token is not None:
        token = self.credential_encryption_service.decrypt(
            server.encrypted_token.get_secret_value()
        ).get_secret_value()
        if not token:
            raise ToolExecutionError("The stored MCP credential is empty.")
        headers["Authorization"] = f"Bearer {token}"

    log_scope = mcp_credentials_in_use.set(server.encrypted_token is not None)
    try:
        async with httpx2.AsyncClient(
            headers=headers,
            timeout=httpx2.Timeout(30.0, read=300.0),
        ) as http_client:
            transport = streamable_http_client(server.url, http_client=http_client)
            async with Client(transport) as client:
                yield client
    except* (MCPError, httpx2.HTTPError, OSError):
        raise ToolExecutionError(
            f"Unable to communicate with MCP server '{server.name}'."
        ) from None
    finally:
        mcp_credentials_in_use.reset(log_scope)
```

The excerpt preserves the final operation and exception handling with formatting simplified. The actual SDK client is yielded only to the caller inside the operation's context. A temporary Productization I design yielded a tuple of the client and credentials; it was intentionally reverted to the original single-client contract. Authentication stays within the connection context. The `mcp_credentials_in_use` ContextVar scopes suppression of selected SDK transport logging during authenticated operations and is reset in finally. It is not a response sanitizer. Exiting the context closes the session and HTTP client even when a handled error occurs. ARA reuses the configured client object, not its open network session.

Discovery collects all pages within one connection:

```python
tools: list[Tool] = []
async with self._connect(server) as client:
    cursor: str | None = None
    while True:
        result = await client.list_tools(cursor=cursor)
        tools.extend(result.tools)
        cursor = result.next_cursor
        if cursor is None:
            break
return tools
```

The caller receives the complete list of SDK Tool instances. Remote execution opens its own connection and calls `client.call_tool(tool_name, arguments)`. The SDK handles the MCP operation and returns CallToolResult. In final Productization I, the relevant body is:

```python
async with self._connect(server) as client:
    result = await client.call_tool(tool_name, arguments)
    if result.is_error:
        return CallToolResult(content=[], is_error=True)
    return result
```

Both operations acquire only Client, never a credential tuple. Expected transport exceptions are translated into sanitized ToolExecutionError. Successful responses are returned unchanged; `_check_payload()` was removed and successful-response credential scanning is deferred. Remote error content is discarded rather than forwarded.

The trade-off of on-demand sessions is straightforward resource ownership and isolation at the cost of repeated initialization and connection overhead. Pagination has no explicit page-count limit or repeated-cursor guard; the agent's outer deadline offers a separate bound for research executions.

---

## 3. Tool Architecture — OpenAI, ARA & MCP

This section is the central architectural reference for the phase. It connects the tool execution infrastructure built in Phases 1.1–1.2 with external MCP capabilities, and explains exactly which representations cross each boundary.

### 3.1. The three tool abstractions

| Abstraction | Main components | Responsibility |
| --- | --- | --- |
| OpenAI | FunctionToolParam, function-call output items, FunctionCallOutput | Communication with the LLM: advertise capabilities, capture requested arguments, return matching results. |
| ARA | BaseTool, ToolParameters, ToolCall, ToolResult, ToolExecutionOutput | Internal execution contract: resolve, validate, invoke, normalize, account for and return a tool outcome. |
| MCP | Tool, CallToolRequestParams, CallToolResult | Standardized external tool discovery and execution. |

A tool is not the same object at every layer. In particular:

- An OpenAI function definition describes an operation to the model. It has no executable Python method.
- An MCP Tool advertises an external operation and its schema. It does not itself perform remote execution.
- ARA BaseTool represents an executable application capability. Its subclasses implement an async execute method and supply the information needed for model definitions and input validation.

```text
OPENAI                          ARA                        MCP
FunctionToolParam ←──── BaseTool.get_definition()
function_call ─────────→ ToolCall
                         ToolExecutor
                           ↓
                    ┌──────┴──────┐
                    NativeTool    MCPTool ←──────── MCP Tool schema
                       │            │
                    local logic     └────→ MCPClient → tools/call
                    │                                  ↓
                    │                            CallToolResult
                    └──────────┬─────────────────────┘
                               ↓
                           ToolResult
function_call_output ←─────────┘
```

The MCPTool adapter makes a remote capability look like any other BaseTool to the executor. The executor does not need to know whether the underlying implementation performs arithmetic, writes a local file or sends an external MCP request.

The internal DTOs are useful if ARA later integrates another model provider: the new provider can map its tool requests/results to the existing execution contracts. The architecture is not completely provider-independent today. BaseTool.get_definition, ToolRegistry.get_definitions, ToolMappers and model request types still use OpenAI SDK types; MCPToolHandlers currently derives inbound schemas from OpenAI-style definitions. A later provider adapter could move these provider mappings to a dedicated layer without rewriting native or remote business logic.

### 3.2. Tool definitions and polymorphic argument validation

Before MCP, a native tool's schema and validation were both tied directly to its predefined Pydantic parameter class. External tools instead supply a runtime JSON Schema with potentially different constraints. Creating a fixed Python model for each external operation would defeat dynamic discovery.

The updated [BaseTool](../backend/app/tools/base/BaseTool.py) is a generic abstract class:

```python
class BaseTool[ParametersT: ToolParameters](ABC):
    # Other tool metadata omitted.
    parameters: type[ParametersT]

    @abstractmethod
    async def execute(
        self, arguments: ParametersT
    ) -> str | ToolExecutionOutput:
        pass

    def get_definition(self) -> FunctionToolParam:
        return {
            "type": self.tool_type,
            "name": self.name,
            "description": self.description,
            "parameters": self.get_input_schema(),
            "strict": self.strict,
        }

    def get_input_schema(self) -> dict[str, Any]:
        return self.parameters.get_schema()

    def validate_arguments(self, arguments: str) -> ParametersT:
        return self.parameters.model_validate_json(arguments)
```

This separates schema production from argument parsing. A native tool inherits the default implementations. MCPTool overrides the two relevant methods rather than forcing the executor to inspect concrete tool types.

| Behavior | Native tool | MCP tool |
| --- | --- | --- |
| Input schema | Generated from predefined Pydantic ToolParameters | Original runtime input_schema from remote MCP Tool |
| Local validation | Pydantic model validation against declared fields and types | JSON parsing and dictionary validation through TypeAdapter |
| Schema-specific validation | Local Pydantic parameter model | Responsibility of remote MCP server; not fully implemented locally |
| Execution | Local business logic | MCPClient remote operation |
| OpenAI strict mode | Enabled by default | Disabled |
| Return value | str or ToolExecutionOutput | Normalized JSON-formatted string |

Native ToolParameters uses `ConfigDict(extra="forbid", strict=True)` and `get_schema()` verifies a root object and recursively checks strict-mode object constraints: no additional properties and all declared properties required. Its schema is ordinary JSON-compatible Python data.

The external adapter instead returns the remote schema unchanged. It sets `strict=False` because an external JSON Schema may not conform to the strict subset used for model-generated function arguments. This setting is about the definition sent to OpenAI. It does not disable ARA's argument parsing or guarantee that arbitrary remote schemas are accepted by the provider.

MCPTool validates the incoming JSON as a dictionary using `TypeAdapter(dict[str, Any]).validate_json(arguments)`. It wraps that dictionary in MCPToolParameters:

```python
class MCPToolParameters(ToolParameters):
    arguments: dict[str, Any]
```

The wrapper is internal only. Its schema is not sent to the model. The actual advertised schema is that of the remote MCP operation, so the model supplies the remote arguments directly, not an artificial outer arguments property.

For example, a remote tool accepting an integer id is called by the model with the JSON string `{"id":42}`. MCPTool parses it into a dictionary, wraps it internally, and forwards `arguments.arguments` to the remote server. It does not locally prove that id satisfies the external schema, or that required fields and additional-property constraints are respected; those checks belong to the server in the current design.

### 3.3. Native tool execution flow

The existing function-calling flow is preserved. The most important change is that ToolExecutor now delegates argument validation to the selected tool's validate_arguments method.

```text
OpenAI Responses API
    function_call(name, call_id, arguments: JSON string)
                        │
                        ▼
ToolMappers.map_tool_calls → ToolCall
    call_id: str / name: str / arguments: str
                        │
                        ▼
ToolExecutor.execute_tool(call, limit)
    registry.get_tool(call.name)
    tool.validate_arguments(call.arguments)
                        │
                        ▼
BaseTool.execute(validated_parameters)
    local business logic → str or ToolExecutionOutput
                        │
                        ▼
ToolExecutor
    measure execution time / normalize / cap text / handle errors
                        │
                        ▼
ToolResult
    call_id / name / success / output or error
    execution_time / truncated / optional internal metadata
                        │
                        ▼
ToolMappers.map_tool_result → function_call_output
    same call_id + JSON-formatted result envelope
                        │
                        ▼
Next LLM request (with original function-call item replayed)
```

The call identity remains the same throughout the model-facing exchange. The agent preserves the original response output items, including function calls, and appends exactly their corresponding results. The model can then distinguish which observation belongs to each requested action.

#### JSON strings, dictionaries and Pydantic instances

A JSON string is text representing data. A Python dictionary is an already parsed in-memory mapping. A Pydantic instance is an object containing validated fields and model behavior.

The following example illustrates the actual stages using a calculator request:

```python
# JSON string emitted by the model, held in ToolCall.arguments:
raw_arguments = '{"expression":"2 + 2"}'

# Python dictionary:
parsed = json.loads(raw_arguments)
# {"expression": "2 + 2"}

# Pydantic model instance (native tool path):
validated = CalculatorParameters.model_validate_json(raw_arguments)

# Access the validated field:
expression = validated.expression

# Python data representation:
python_data = validated.model_dump()
# {"expression": "2 + 2"} (a dict, not JSON text)

# JSON-formatted string:
json_text = validated.model_dump_json()
# '{"expression":"2 + 2"}' (a str)
```

| Operation | Receives | Returns |
| --- | --- | --- |
| json.loads | JSON string | Decoded Python data (could be a dict, list, number, etc.) |
| json.dumps | JSON-compatible Python data | JSON string |
| model_validate_json | JSON string | Validated Pydantic instance |
| model_validate | Python data | Validated Pydantic instance |
| model_dump | Pydantic instance via method call | Python dictionary; may contain non-JSON-native values in default mode |
| model_dump(mode="json") | Pydantic instance via method call | JSON-compatible Python dictionary |
| model_dump_json | Pydantic instance via method call | JSON string |

There is no need to manually call json.loads before model_validate_json for native tools. The Pydantic method parses and validates in one operation.

The remote path differs only at validation and execution. TypeAdapter ensures the JSON represents a dictionary; the wrapper is then passed to MCPTool.execute. That method forwards the actual dictionary to MCPClient, which uses the MCP SDK to encode the protocol request.

When ARA receives an inbound MCP invocation, the SDK has already decoded its arguments into Python data. The handler uses json.dumps to convert that dictionary to the raw string expected by ToolCall, reusing the same executor contract instead of creating a second execution API.

#### Output representation

A native calculator may simply return `"4.0"`. A web-fetch or document-generation tool may return JSON text produced using model_dump_json. ToolExecutor accepts text and applies the same token cap regardless of how the tool produced it.

The OpenAI function-call output is a dictionary whose output property itself contains a JSON-formatted string. Conceptually:

```python
{
    "type": "function_call_output",
    "call_id": "call_123",
    "output": json.dumps({
        "success": True,
        "truncated": False,
        "output": "4.0",
        "error": None,
    }),
}
```

If a tool's output is already JSON text, it remains a string nested inside this envelope. Escaped quotes in its serialized representation are not automatically a bug: they are necessary to preserve a JSON string within another JSON object.

Execution-time metadata belongs to the application's trace and is not included in ToolMappers' model-facing envelope.

### 3.4. Dynamic MCP discovery flow

#### The permanent discovery capability

[MCPDiscoveryTool](../backend/app/tools/implementations/mcp_discovery/MCPDiscoveryTool.py) is a native BaseTool registered during application startup. Its name is `discover_mcp_tools`, and its Pydantic parameter model contains `server_name: str`.

The class overrides get_definition to replace its static description with a generated description listing available MCP servers and their purposes. The model therefore knows which server names it can request without receiving their entire tool catalogs. The available servers come from the already configured MCPServerRegistry; the agent cannot supply an arbitrary URL as a discovery parameter.

When the agent requests `server_name="github"`, MCPDiscoveryTool normalizes the name and calls MCPClient.list_tools. It then returns a new abstraction, ToolExecutionOutput.

#### Two different output channels

```python
@dataclass
class ToolExecutionOutput:
    output: str
    metadata: BaseModel | None = None
```

The class is a dataclass, not a Pydantic model. It packages tool-return text and optional typed metadata before the executor constructs a ToolResult.

MCPDiscoveryTool builds:
 
- **Output:** MCPDiscoveredResult serialized with model_dump_json; includes success, normalized server_name, tools_discovered and a concise message.
- **Metadata:** MCPDiscoveryMetadata, a Pydantic model containing server_name and a list of SDK Tool objects, with their full input schemas.

An example discovery output, with an illustrative tool count:

```json
{
  "success": true,
  "server_name": "github",
  "tools_discovered": 12,
  "message": "Successfully discovered 12 tools from the 'github' MCP server."
}
```

The metadata is not serialized into the discovery message. ToolResult declares the field as:

```python
metadata: BaseModel | None = Field(default=None, exclude=True)
```

That Pydantic setting excludes metadata from standard model serialization. ToolMappers.map_tool_result independently constructs an explicit envelope containing success, truncated, output and error, so it also does not include metadata. The metadata remains available to Python code while processing the result.

This is an architectural separation, not encryption or a general guarantee that arbitrary internal objects are secret. The specific discovery metadata carries server identity and schemas rather than explicitly attached credential values. A remote schema or description could nevertheless contain a credential echo; successful discovery payloads are not scanned for credentials.

#### End-to-end discovery diagram

```text
ITERATION 1
 LLM request
   tools = native definitions + discover_mcp_tools
     │
     │ function_call("discover_mcp_tools", {"server_name":"github"})
     ▼
 ToolExecutor → MCPDiscoveryTool.execute()
     │
     ▼
 MCPClient.list_tools("github") → external server tools/list
     │                           (collect all pages)
     ▼
 ToolExecutionOutput
     ┌───────────────────────────┴─────────────────────────────┐
     │ output: concise JSON summary                            │
     │ metadata: server name + SDK Tool objects/full schemas   │
     └───────────────────────────┬─────────────────────────────┘
                                 ▼
                            ToolExecutor
                                 ▼
                             ToolResult
                          ┌──────┴──────┐
                          ▼             ▼
               LLM result mapping     Agent._register_external_tools
               summary only           checks discovery name + metadata type
                          │             │
                          │             ▼
                          │           execution-scoped ToolRegistry
                          │           MCPTool adapters, namespaced
                          │             │
                          ▼             ▼
ITERATION 2
 LLM request
   input = prior function call + concise tool output
   tools = refreshed native + discovered external definitions
```

The model receives the newly available function definitions through the separate tools argument in the next request, not by inserting schema-rich discovery output into its conversation history.

The schemas are still sent on subsequent tool-enabled calls and are counted in the normal input-budget calculation. This removes one unnecessary representation from active context but does not make external tools free in token terms.

#### Registration and timing of availability

After executing a batch, the agent merges rejected and executed results by call ID and visits them in original model order. For completed results, it calls `_register_external_tools(result, tool_registry)`.

This helper verifies three conditions: the call succeeded, its name is MCPDiscoveryTool.name, and its metadata is an MCPDiscoveryMetadata instance. Only then does ToolRegistry.register_external_tools create MCPTool adapters. Existing local names are skipped rather than replaced.

The next research iteration refreshes its tool definitions before calculating the available model output budget. As implemented, `new_tools_added` is set after every successful tool result, so the definitions may also be regenerated following a successful native tool. That does not change availability; it is a minor opportunity to refresh only after actual registry mutation.

Discovery results do not make a new tool available retroactively inside the batch that requested discovery: the agent processes registration after batch execution. A remote function can be selected in a subsequent model invocation once its definition is exposed.

#### Execution-scoped mutable state

The application registry contains only the initial tools. AgentService creates a copy for each execution:

```python
initialized_tool_registry = self.tool_registry.copy()
# Supply the copy to Agent.run(..., tool_registry=...)
```

ToolRegistry.copy constructs a new registry and shallow-copies its tools dictionary. The native tool instances and shared provider/client dependencies are reused. The dictionaries are different, so registering a new MCPTool in run A cannot insert it into run B or into the global application registry.

Agent now receives the shared MCPClient rather than a globally fixed registry/executor in its constructor. Inside _execute_loop, it constructs ToolBatchExecutor and ToolExecutor using the same execution-specific registry. The registry supplying definitions is thus exactly the registry resolving calls.

```text
Global registry (startup)
  calculator, web_search, web_fetch, document_generation, discover_mcp_tools
               │ shallow-copy entries
      ┌────────┴────────────┐
      ▼                     ▼
Run A registry             Run B registry
initial tools              initial tools
+ github__lookup           + ara__lookup
      │                     │
      ▼                     ▼
Run A ToolExecutor         Run B ToolExecutor
```

The copy is deliberately shallow: this isolates membership, not arbitrary mutable instance attributes. Existing native tools should remain safe to share, consistent with the earlier lifespan design.

Discovered capabilities last for that execution, not the entire research session. A later follow-up in the same persisted session starts with a fresh registry copy. No database table persists discovered tools, and no global discovery cache is implemented.

### 3.5. Remote MCP tool execution flow

#### The adapter

MCPTool stores the remote server name, original remote tool name, local namespaced name, description, original input schema and shared MCPClient reference.

Its local name is:

```python
self.name = f"{server_name}__{tool.name}"
```

For example, a remote tool named lookup on GitHub becomes `github__lookup` in ARA. A tool with the same original name on another server acquires a different prefix.

The prefix prevents ordinary collisions between servers and native names, while ToolRegistry rejects duplicate registration and discovery skips existing local names. It is not a general name canonicalization or length-validation algorithm: arbitrary external identifiers may still conflict with local naming rules or provider limits. The current native names and configured servers work within this convention.

The adapter must not forward the prefixed local name to the server. It forwards `self.remote_tool_name`:

```python
result = await self.mcp_client.call_tool(
    self.server_name,
    self.remote_tool_name,
    arguments.arguments,
)
```

This is the essential adapter operation. The model speaks ARA's local naming convention; the remote server receives its original tool name and argument dictionary.

#### Unified execution diagram

```text
OpenAI function_call
         │
         ▼
ToolCall (raw JSON arguments)
         │
         ▼
ToolExecutor resolves BaseTool
         │
    ┌────┴─────────────────────────────────────┐
    ▼                                          ▼
NATIVE                                    REMOTE
validate_arguments                        validate_arguments
Pydantic parameter model                  TypeAdapter → MCPToolParameters
    │                                          │
    ▼                                          ▼
Native BaseTool.execute                   MCPTool.execute
local business logic                      MCPClient → tools/call
    │                                          │
    ▼                                          ▼
string / ToolExecutionOutput              CallToolResult → normalized string
    └───────────────────┬──────────────────────┘
                        ▼
                  ToolExecutor
            execution timing / expected errors
         normalize output and apply shared token cap
                        ▼
                 ToolResult (one contract)
                        │
                        ▼
          metrics / SSE / persistence metadata
                        │
                        ▼
               function_call_output
```

ToolExecutor's dispatch is polymorphic. It does not branch on whether the selected tool is a native tool or MCPTool. It calls the same validate_arguments and execute methods. Only the tool adapter knows that remote communication is necessary.

ToolBatchExecutor preserves its existing grouping, semaphore and ordering mechanisms. MCPTool does not override BaseTool.supports_concurrency, so remote MCP adapters are exclusive/sequential by default. MCPDiscoveryTool also inherits this conservative default. A future adapter may need explicit concurrency and side-effect policies rather than assuming any discovered operation can safely overlap.

### 3.6. Error handling across protocol boundaries

Errors should be translated where their technical meaning changes, while unexpected programming failures should not be disguised as ordinary remote-tool outcomes.

| Situation | Where handled | Application outcome |
| --- | --- | --- |
| Unknown/blank configured server or missing required credential | MCPServerRegistry resolution | ToolExecutionError; no external connection attempted |
| Malformed JSON or non-object remote arguments | MCPTool.validate_arguments → Pydantic ValidationError | ToolValidationError → failed ToolResult |
| Native arguments violate Pydantic model | BaseTool.validate_arguments | ToolValidationError → failed ToolResult |
| Authentication/HTTP/network/expected protocol errors | MCPClient | ToolExecutionError → failed ToolResult |
| Remote server reports is_error=True | MCPClient sanitizes content; MCPTool.execute translates error flag | ToolExecutionError → failed ToolResult |
| Unsupported remote content type | MCPTool normalization | ToolExecutionError → failed ToolResult |
| Unknown internal tool | ToolRegistry → ToolExecutor | ToolNotFoundError → failed ToolResult |
| Unexpected internal exception | Not caught by expected-failure handlers | Propagates to outer application failure handling |

A well-formed MCP argument dictionary can still contain invalid fields for a particular operation. This can lead to a remote protocol or tool error, which is not the same as failing ARA's local JSON-object validation.

The executor constructs failed results with public messages (`Tool is not registered`, `Invalid tool arguments` or `Tool execution failed`). Detailed remote error content is not returned directly in those outcomes. The executor logs the exception class rather than raw provider error contents in its expected-error path. Final MCPClient transport translation uses `from None` to suppress the original provider exception in the displayed chain. This is not a guarantee of redaction from arbitrary application logs or successful remote data.

#### Why except* is necessary for grouped asynchronous errors

Ordinary try/except can catch a single exception if its type matches, but an async connection or session may run background tasks whose failures are grouped.

Python ExceptionGroup can contain multiple exceptions, including other nested ExceptionGroups. A simple `except MCPError` does not match an ExceptionGroup merely because it contains an MCPError.

In the MCP client's _connect context manager, the relevant handler is:

```python
except* (MCPError, httpx2.HTTPError, OSError):
    raise ToolExecutionError(
        f"Unable to communicate with MCP server '{server.name}'."
    ) from None
```

The except* clause matches the applicable subgroup, including matching errors inside nested groups. If the failures are entirely expected transport/protocol errors, the translated ToolExecutionError can be consumed by the ordinary tool executor path.

If a group also contains an unrelated RuntimeError, the unmatched part is not swallowed. Python can propagate a group containing the translated error and the remaining unexpected failure. The branch explicitly tests this distinction. The outer list_tools and call_tool methods also translate ordinary MCPError, httpx2.HTTPError and OSError.

This preserves the difference between recoverable external failures and bugs requiring investigation. The agent can receive a failed discovery/call result and continue with other admitted tools rather than losing the entire research execution because GitHub authentication failed.

Cancellation is not mapped to success or a normal tool failure. The context managers clean up resources; the agent retains its existing overall cancellation/deadline handling.

### 3.7. Output normalization and token protection

MCP CallToolResult can contain structured content and typed content blocks. ARA's existing ToolResult expects text. The adapter therefore implements an explicit normalization policy:

1. If is_error is true, MCPClient first returns an empty error result; MCPTool raises an expected ToolExecutionError instead of returning remote error content.
2. Prefer structured_content when present, serialized with json.dumps and Unicode preserved.
3. Otherwise collect TextContent blocks and join them with newline separators.
4. If there are content blocks but none are textual, raise an expected unsupported-content failure. A mixed response keeps text and ignores non-text blocks. An empty response becomes an empty string.
5. Wrap the normalized string in a JSON object with a string content property.

Examples:

| Remote result | MCPTool return (JSON text) |
| --- | --- |
| structured_content = dict(value=42) | `{"content":"{\"value\": 42}"}` |
| Two text blocks, first and second | `{"content":"first\nsecond"}` |
| No content | `{"content":""}` |
| Only image content | Expected tool failure |
| is_error=True | Expected tool failure |

The outer content wrapper is deliberate. Phase 1.3.5 introduced a JSON-aware truncation path that knows how to shorten a string content field while preserving a valid JSON container. A remote structured result is represented as text inside that wrapper, so no remote-specific truncation algorithm is required.

ToolExecutor counts only the returned text output, not internal metadata. For oversized JSON with a reducible content field, it computes metadata overhead, truncates the content and checks the serialized result again. If it cannot safely fit the output, it returns a failed tool result. On success it records the outer truncated flag, which is included in the model-facing result envelope.

This preserves the outer JSON envelope, not necessarily every semantic property of the inner remote content. A truncated structured JSON string can no longer be valid as an independent JSON document. The original remote structure, classification of non-text blocks, and complete raw result are not retained for later evaluation in this phase.

The same tool output budget configured for native agent calls applies to outbound MCP tools and discovery. Inbound MCP invocations use a separate fixed 4,000-token limit in MCPToolHandlers, but reuse the same executor truncation implementation.

Timing includes the remote tool invocation (connection creation, handshake, operation and connection cleanup inside execute) and result normalization. It is measured after validation and before executor token-counting/truncation on the success path. The batch timer includes scheduling and surrounding processing.

---

## 4. Technical Decisions & Integration

### 4.1. Architectural principles

| Principle | How Phase 1.4 demonstrates it |
| --- | --- |
| Adapter pattern | MCPTool adapts a remote tool descriptor and MCP result to BaseTool and text-output contracts. |
| Polymorphism | Shared executor calls validate_arguments and execute regardless of tool implementation. |
| Dependency injection | FastAPI lifespan constructs MCPClient, registries and shared resources; dependencies inject the client into Agent and registry into AgentService. |
| Separation of concerns | MCPServerRegistry resolves endpoints; MCPClient owns transport; MCPTool adapts operations; executor owns validation dispatch, timing and outcome construction; agent owns tool availability. |
| Execution-scoped mutable state | AgentService copies the application registry for each run. |
| Dynamic capability discovery | The agent chooses a server and exposes its discovered capabilities on subsequent tool-enabled iterations. |
| Infrastructure reuse | Existing batch scheduling, token caps, ToolResult, metrics and SSE events also support remote tools. |
| Exception translation | Expected SDK/HTTP and remote execution errors become the application's established tool failures. |
| Provider-independent internal contracts | ToolCall and ToolResult represent application operations; provider-specific definition and response mappings still exist at their current boundaries. |

The application remains a modular monolith. MCP is an interoperability layer, not a reason to split every tool into another service.

### 4.2. Agent lifecycle, context and metrics

The agent's existing execution limits remain in force. Discovery consumes an ordinary tool-call allowance and is subject to repetition detection. Remote calls pass through the same admission policy, scheduling and timeout. New tool definitions expand the next invocation's input estimate, because the token estimator counts the assembled tool definitions separately from input items.

The existing tool-start/completed/error trace and per-tool metrics identify discovery and remote calls by their ARA names. The UI can display them within the usual iteration timeline without a new MCP-specific event type, and historical execution steps still use the existing persistence model.

Discovery metadata is not added to SSE events or historical step records by the new code. ARA does not persist raw external schemas or remote results. No special MCP sequence or retry metrics are introduced.

The evaluator from Phase 1.3.5 continues to work for native-generated artifacts, but ToolMappers recognizes evidence specifically from native web_search and web_fetch, and recognizes generated documents by the native document-generation name. A remote GitHub lookup is visible to the research model as a tool result, but does not automatically become structured ResearchEvidence for the judge. An externally invoked `ara__document_generation` is likewise not automatically a research artifact in the agent's lifecycle. Extending evidence and artifact adapters is future work.

The branch also contains small non-functional edits to document-generator formatting and the frontend SSE reader comment. No new frontend MCP interface or database migration was introduced.

### 4.3. Configuration & Parameters

| Setting | Reviewed value | Purpose |
| --- | --- | --- |
| MCP dependency | `mcp>=2.4,<3` | SDK compatibility range in pyproject.toml |
| MCP server name/version | autonomous-research-assistant / 0.1.0 | Inbound SDK identification |
| Inbound MCP route | `/mcp/` | Streamable HTTP endpoint |
| MCP credential settings | PostgreSQL encrypted token and enabled flag | Productization I replaces the original MCP_TOKENS__GITHUB environment configuration |
| MCP_ENCRYPTION_KEY | Separate Fernet key; no real key in source | Enables encryption/decryption of stored credentials |
| Outbound HTTP timeout | 30 s; read timeout 300 s | Per-operation transport settings |
| Inbound tool output cap | 4,000 tokens | Fixed handler limit |
| Agent tool output cap | Existing AgentConfig default 4,000 | Shared native/outbound result cap |
| Agent deadline | Existing default 120 s | Whole research execution |

A 300-second read timeout does not extend an agent's outer 120-second deadline. There is no new retry or backoff policy for remote MCP operations. Actual environment overrides may differ from defaults.

### 4.4. Running and inspecting MCP

Use the existing local backend environment, PostgreSQL and provider credentials. From the repository root in the Windows/uv development workflow:

```bash
cd backend
uv sync --locked
docker compose --env-file .env -f ../docker-compose.yml up -d
uv run alembic upgrade head
uv run python -m uvicorn app.main:app --reload --reload-dir app
```

To inspect the inbound server, the branch adds an MCP Inspector command to backend/ServiceUtils.txt:

```bash
npx -y @modelcontextprotocol/inspector
```

Choose the Streamable HTTP transport and the local endpoint `http://127.0.0.1:8000/mcp/`. Verify the four native definitions and call the calculator with `{"expression":"2 + 2"}`. The expected text result is 4.0. Try missing arguments or a division-by-zero expression to exercise the tool-error contract.

For outbound testing on the final Productization I branch, configure the separate Fernet key in the local environment, start the application and submit a valid scoped GitHub token through the integration settings interface or management API. The original Phase 1.4 environment-token configuration is historical. Ask the research agent to discover GitHub tools and inspect a repository to which the credential grants access. For the local ARA server no token is required. The resulting trace should show discover_mcp_tools followed by an available namespaced remote call in a later iteration. Work with read-only operations when testing; avoid broad write-capable credentials.

Do not commit real credentials. The example token placeholder is not a real credential. The server catalog is currently declared in code; adding a different server requires a new configured definition rather than simply providing an arbitrary URL to discovery.

---

## 5. Problems, Solutions & Lessons

| Problem | Implemented solution | Why it matters |
| --- | --- | --- |
| Native tools were only directly available inside ARA. | Mount an MCP server over the existing executor. | Standardized external invocation without duplicating implementation. |
| Runtime external schemas do not have predefined parameter classes. | Make get_input_schema and validate_arguments overridable. | Preserve native validation while allowing dynamic remote schemas. |
| Discovery could unnecessarily replay large tool schemas. | Separate LLM-facing summary from internal metadata. | Avoid serializing full schemas twice in a model request. |
| Globally registered remote tools could leak across runs. | Copy registry membership per execution. | Independent mutable availability under concurrent research. |
| Local and remote tools can share names. | Prefix adapters with server name and retain original remote name. | Disambiguated LLM selection and correct external routing. |
| Authentication/communication failures could abort the agent. | Translate expected errors, including nested groups, to ToolExecutionError. | Recoverable tool failures and usable results from other tools. |
| Remote results can have several formats and excessive size. | Normalize text/structured content and use the existing output cap. | Unified model result contract and context protection. |

During live development, GitHub discovery initially returned HTTP 400; the user identified an incorrect token and confirmed a successful retry after correction. The failure path was subsequently changed so expected communication errors become failed tool results rather than aborting the execution. The automated tests separately cover unauthorized, network and timeout responses. A particular HTTP status alone does not establish that a token is the cause of every such failure.

### Current limitations and future extensions

The following are explicitly **not implemented** features:

- **Additional model providers:** OpenAI remains the supported provider. Internal execution contracts make a new adapter feasible, but definitions and context mappings are still OpenAI-specific.
- **Arbitrary JSON Schema validation:** the local MCP adapter verifies JSON object shape, not all schema constraints. Remote validation is relied upon.
- **Persistent connections or discovery cache:** connections are created on demand; tools are rediscovered for new runs when required. Repeated discovery does not refresh an existing adapter's schema because duplicates are skipped.
- **Complete OAuth and per-user authorization:** outbound credentials are application-scoped, with Bearer-token support. There is no OAuth login/refresh implementation, tenant credential isolation or per-operation consent mechanism.
- **Credential-response scanning:** successful discovery definitions and successful tool-call results are returned without credential scanning. The removed temporary tuple-based connection and `_check_payload()` are not part of the final implementation. Targeted logging protection and sanitized error paths remain but do not protect successful payloads from plaintext or ciphertext echoes. Preventing downstream credential exposure from such payloads is a deferred security requirement before public deployment.
- **Inbound access control:** the native tools are exposed through a local development MCP mount without an additional application authentication mechanism. A publicly deployed endpoint would need an appropriate authenticated boundary and rate/usage limits.
- **External tool authorization policies:** discovery exposes all tools returned by a configured server. There is no explicit per-tool allowlist, destructive-action confirmation, least-privilege enforcement inside ARA or automated MCP annotation-based safety policy. A server-prefixed name is not an authorization boundary.
- **Large catalogs and name constraints:** dynamic discovery reduces initial context consumption, but subsequent requests can be large. Selected-server catalogs are not searched semantically or capped by tool count. Arbitrary names and schemas are not normalized for every possible provider.
- **Remote content fidelity and evidence:** only structured/text content is normalized; multimodal resources are not reproduced. Remote outputs are not automatically mapped to the evaluator's structured evidence or local artifact lifecycle.
- **Protocol features beyond tools:** resources, prompts and other optional MCP capabilities are not integrated.

These limitations are natural follow-up engineering topics. In particular, as the application moves towards advanced agent workflows, tool permissions, human approval and explicit operation policies become increasingly important. Reusing the executor provides a place to enforce them; it does not mean those policies already exist.

---

## 6. Validation

The results below are reported by [PR #13](https://github.com/Peibolardo/autonomous-research-assistant/pull/13) at the reviewed commit. This documentation pass inspected the implementation, branch comparison and test files; it did not independently execute the test suites or make live external-provider calls.

| Check | Reported result |
| --- | --- |
| Backend pytest | 307 passed, including PostgreSQL persistence test |
| New MCP cases | 28 automated cases |
| mypy | Passed |
| Ruff import checks | Passed |
| Full Ruff | 94 pre-existing line-length violations reported; not a clean full-lint run |
| Live manual validation | Internal ARA MCP and external GitHub MCP confirmed during development |

### 6.1. Inbound server tests

[test_mcp_server.py](../backend/tests/test_mcp_server.py) covers six cases:

- MCP initialization, negotiated version and session header handling, native tool listing and calculator execution.
- Missing arguments and division-by-zero error mapping.
- Rejection of unknown names, external-prefixed names and the agent's discovery capability.

The test performs actual JSON-RPC operations against the local FastAPI test application, with the appropriate protocol headers, and asserts both normal results and invalid-parameter responses.

### 6.2. Outbound client tests

At the original Phase 1.4 release, [test_mcp_client.py](../backend/tests/test_mcp_client.py) covered nine cases. Productization I updated the client tests to exercise encrypted settings, availability, local transport/session ownership, paginated discovery, call forwarding with/without Bearer authorization, sanitized unauthorized/network/timeout failures and nested exception groups. It also checks sanitized remote error results and invalid ciphertext rejection before a connection is opened.

The developer reported **11 passed, 2 xfailed** for the focused final MCP client suite (`uv run python -m pytest tests/test_mcp_client.py`). The two strict xfails are the credential exposure checks for successful discovery (a credential-bearing tool definition) and successful execution (credential-bearing result text). These are explicitly deferred requirements, not passing safeguards. A strict expected failure remains visible in CI; an unexpected pass would require revisiting the marker.

The tests substitute local transports and synthetic credentials, so they exercise protocol and cleanup behavior without contacting live GitHub. These focused Productization I results do not replace the historical PR #13 full-suite results above. See [Productization — validation](productization.md#p5--validation-and-portfolio-readiness) for the subsequent GitHub Actions workflow.

### 6.3. Adapter and integration tests

[test_mcp_tools.py](../backend/tests/test_mcp_tools.py) covers thirteen cases:

- Discovery metadata stays private from model serialization, repeated registration is idempotent and the global registry is unchanged.
- The remote schema is forwarded unchanged and strict mode is disabled.
- Structured responses, mixed text/image content, empty content, remote error and unsupported image-only content are normalized or rejected appropriately.
- Invalid JSON and non-object arguments are rejected before the remote client is called.
- Long remote text is truncated inside a valid JSON wrapper and respects the tested token limit.
- Unknown server, blank server and unavailable GitHub fail without making a network request; an independent native calculator call still succeeds.
- Two runs discover different servers concurrently, receive only their own namespaced tools, call the original remote names, recover from remote errors, and leave the global tool definitions unchanged.

The concurrent test is particularly valuable because checking two registries sequentially would not reliably catch a shared mutable-state issue. The test synchronizes discovery in two concurrent runs and inspects each model request's tool list and later tool results.

Useful local validation commands from backend:

```bash
uv run python -m pytest tests/test_mcp_server.py tests/test_mcp_client.py tests/test_mcp_tools.py
uv run python -m pytest
uv run python -m mypy
uv run ruff check .
```

The module-based invocations remain appropriate for the previously encountered Windows application-control restrictions. The full Ruff command may report the known line-length violations.

### 6.4. Manual verification checklist

- [x] Inbound server and native tool invocation validated during development.
- [x] External GitHub discovery and execution validated with correct credentials.
- [x] Expected failures returned as tool failures after the error-path improvement.
- [ ] For future releases: repeat an end-to-end live smoke check with a scoped credential, inspect the discovered names and subsequent tool calls, and reopen the saved execution timeline.
- [ ] Before broader deployment: validate inbound authorization, external write-operation safeguards and resource limits.

No exact live token consumption totals or remote tool counts are reconstructed here, because the final PR does not provide those measurements.

---

## 7. Interview Preparation

**What is MCP, and why did you introduce it if you already had function calling?**  
Function calling is the model-facing request/response interface. MCP standardizes communication between applications and external capabilities. ARA had a local execution system; MCP allows other clients to invoke that system and allows ARA to discover external tools without manually implementing every operation.

**How do the three abstractions coexist?**  
OpenAI describes and selects a function. ARA maps it to ToolCall, validates and executes a BaseTool, then constructs a ToolResult. An MCPTool adapter communicates with the external server through MCPClient. ToolMappers converts the internal result back to a model function-call output. The same executor serves native and remote operations.

**Why did BaseTool need get_input_schema and validate_arguments?**  
Native parameters are statically defined Pydantic models, while MCP schemas arrive dynamically as JSON Schema. Separating schema generation and validation lets MCPTool override its own behavior without introducing remote-specific checks in ToolExecutor.

**Does strict=False mean arguments are not validated?**  
No. It changes the OpenAI function definition's strict mode. The MCP adapter still validates that arguments are parseable JSON objects. Full schema-specific validation currently depends on the remote server.

**How does discovery change the agent's available tools?**  
A permanent discovery tool advertises configured servers. A call retrieves their full schemas, returns a concise result to the LLM and preserves internal metadata for the agent. The agent registers adapters into its run-specific registry, refreshes the definitions and exposes them in a subsequent model request.

**Why not use a global registry for discovered tools?**  
Two research executions may require different external capabilities. A global mutable registry would expose one run's discoveries to another. A shallow per-run copy isolates membership while reusing safe shared client/tool instances, and the same registry drives both definitions and execution.

**What did except* solve in the MCP client?**  
Asynchronous transport/session code can report several failures in an ExceptionGroup. Except* extracts matching expected failure subgroups, allowing ARA to translate them into recoverable tool errors while leaving unrelated programming failures visible.

**How do you control cost and context with external tools?**  
Dynamic discovery avoids exposing all catalogs initially and avoids embedding schemas in model-facing discovery output. Subsequent schemas are counted by the existing request estimator; remote result text uses the same truncation cap and timing/usage policies as native tools. Larger catalogs remain a limitation.

**Is MCP access authenticated and production-ready?**  
Outbound calls support configured Bearer tokens scoped to the application. There is no complete OAuth flow, per-user permission system or separate inbound authentication implemented. A production deployment would need those controls as appropriate, plus operation-specific safeguards and credential-response scanning. Error sanitization and scoped logging alone do not guarantee that successful external payloads are credential-free.

**How does this prepare the project for LangGraph?**  
ARA now has a clear boundary for tool execution, an isolated set of available capabilities, explicit failure translation and an observable loop. LangGraph can later orchestrate these operations through nodes, state and routing without duplicating the underlying MCP or native tool logic.

---

## Phase 1.4 — Final Status

- [x] Understand MCP architecture, JSON-RPC and Streamable HTTP.
- [x] Expose existing native tools through an inbound MCP server.
- [x] Implement configured outbound MCP client, credentials and session lifecycle.
- [x] Implement paginated tool discovery and remote execution.
- [x] Adapt remote schemas and results to the existing tool execution contract.
- [x] Keep discovery metadata separate from model-facing output.
- [x] Isolate discovered tools per execution and refresh available definitions.
- [x] Reuse tool admission, timing, observability and token protection.
- [x] Translate expected protocol, transport and remote tool failures.
- [x] Automated and manual validation reported in PR #13.
- [ ] Credential-response scanning of successful discovery and execution payloads (required before public deployment; two strict xfails track the gap).
- [ ] Persistent connections, full OAuth, fine-grained permissions, stronger schema validation and evidence adapters (future improvements, not phase completion requirements).

Level 1 is now implemented through the Phase 1.4 branch: an independent tool-using research agent with bounded execution, context management, durable sessions, evaluation, frontend observability and standardized inbound/outbound tool interoperability.

The next learning milestone introduces LangGraph. Rather than starting with an unfamiliar framework, we now have our own implementation of the underlying concepts that workflow orchestration frameworks are designed to organize.
