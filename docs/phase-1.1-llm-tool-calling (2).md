# Phase 1.1 — LLM Tool Calling

**Project:** Autonomous Research Assistant  
**Level:** 1 — Single Agent  
**Status:** Completed  
**Next phase:** 1.2 — Agent Loop & Reliability

---

## 1. Theory & Concepts

### 1.1. From LLM Applications to AI Agents

A conventional LLM application receives a user request, constructs the corresponding context, invokes a language model and returns the generated response.

```text
User request
    ↓
Application
    ↓
LLM
    ↓
Generated response
```

This architecture is sufficient for conversational applications, text summarization, information extraction and many other tasks.

However, language models have important limitations:

- They do not inherently have access to current external information.
- They are not deterministic mathematical calculators.
- They cannot directly interact with an application's filesystem or database.
- They cannot independently execute arbitrary application functionality.

Function calling allows an application to expose external capabilities to a language model in a controlled manner.

Instead of exclusively generating a natural-language response, the model can request the execution of a function provided by the application.

```text
User request
    ↓
LLM
    ↓
Tool call
    ↓
Application executes the tool
    ↓
Tool result
    ↓
LLM
    ↓
Generated response
```

An AI agent extends this mechanism by allowing the model to repeatedly select actions, observe their results and decide what to do next.

The fundamental difference is that the application does not necessarily define the entire sequence of actions in advance. The model participates in determining the execution flow.

### 1.2. What is an AI Agent?

An AI agent is a system that uses an AI model to make decisions and interact with available capabilities in order to achieve an objective.

A basic LLM-powered agent consists of several elements:

| Component | Responsibility |
|---|---|
| Language model | Interpret requests, reason about information and select actions. |
| Instructions | Define the agent's role, objectives and behavioral constraints. |
| Tools | Provide external capabilities. |
| Execution context | Maintain information obtained during the execution. |
| Orchestration | Coordinate model invocations and tool execution. |
| Termination conditions | Determine when the execution should finish. |

The language model is only one component of the agent.

The surrounding application is responsible for controlling execution, validating requests, managing resources, handling failures and determining which actions are permitted.

#### Agent vs. Workflow

A traditional workflow defines its execution sequence in advance.

```text
Search → Retrieve → Summarize → Generate document
```

An agent can dynamically determine which actions are necessary.

```text
Search
    ↓
Evaluate results
    ↓
Retrieve selected sources
    ↓
Evaluate available information
    ↓
Search again if additional information is needed
    ↓
Generate document
```

The second sequence is not hardcoded into the application. The model determines whether additional actions are necessary based on the information available.

This flexibility makes agents useful for tasks whose execution requirements cannot be fully determined before the task begins.

However, it also introduces challenges related to predictability, execution cost, reliability and safety.

### 1.3. Function Calling

Function calling is a mechanism that allows an LLM to request the execution of functions defined by an external application.

The application provides a description of each available function, including:

- Its name.
- Its purpose.
- The arguments it accepts.
- The expected argument structure.

For example, a calculator can be exposed through the following definition:

```json
{
  "type": "function",
  "name": "calculator",
  "description": "Evaluate a mathematical expression.",
  "parameters": {
    "type": "object",
    "properties": {
      "expression": {
        "type": "string",
        "description": "Mathematical expression to evaluate."
      }
    },
    "required": ["expression"],
    "additionalProperties": false
  },
  "strict": true
}
```

The model uses this definition to understand when and how the function should be requested.

If the user asks:

```text
Calculate the square root of 144 multiplied by 25.
```

The model may generate the following output item:

```json
{
  "type": "function_call",
  "id": "fc_123",
  "call_id": "call_456",
  "name": "calculator",
  "arguments": "{\"expression\": \"sqrt(144) * 25\"}"
}
```

The application receives this item, identifies the requested function, validates its arguments and executes the corresponding implementation.

The result is then sent back to the model:

```json
{
  "type": "function_call_output",
  "call_id": "call_456",
  "output": "300.0"
}
```

The model can use this result to generate its final response.

#### Who actually executes the function?

The LLM does not execute the Python function.

It generates a structured request describing the action it wants the application to perform.

The responsibilities are therefore separated:

```text
LLM: Decide which function to request and generate its arguments.

Application: Validate, authorize and execute the requested function.

LLM: Interpret the execution result and decide what to do next.
```

This separation is fundamental to building controlled AI systems.

The model cannot execute a function simply because it knows its name. The application must explicitly expose and implement that capability.

### 1.4. JSON Schema and Structured Tool Arguments

JSON Schema is a standard for describing the expected structure of JSON data.

It allows an application to define properties, data types, required fields and validation constraints.

For example:

```json
{
  "type": "object",
  "properties": {
    "query": {
      "type": "string"
    },
    "max_results": {
      "type": "integer",
      "minimum": 1,
      "maximum": 10
    }
  },
  "required": [
    "query",
    "max_results"
  ],
  "additionalProperties": false
}
```

This schema describes an object containing a search query and a maximum number of results.

The same definition can be used to communicate the expected argument structure to the model.

#### Strict function calling

Strict function calling constrains generated function arguments to the supported JSON Schema supplied by the application.

Some important requirements for strict function schemas include:

- Object properties must be declared.
- Declared properties must be included in the required list.
- Additional properties must be disabled.
- The schema must use features supported by the model provider.

Strict function calling reduces the probability of receiving incorrectly structured arguments.

However, schema compliance does not guarantee that the arguments are meaningful, authorized or safe.

For example:

```json
{
  "expression": "10 / 0"
}
```

This is structurally valid but mathematically invalid.

Similarly, a syntactically valid URL may still refer to an inappropriate or inaccessible destination.

For this reason, tool validation must take place inside the application even when strict function calling is enabled.

### 1.5. Tool Definitions, Tool Calls and Tool Results

Three concepts must be clearly distinguished.

| Concept | Meaning |
|---|---|
| Tool definition | Describes an available capability to the model. |
| Tool call | Represents a particular request to execute that capability. |
| Tool result | Represents the outcome of that execution. |

A tool definition is relatively static during an agent execution.

Tool calls and tool results are dynamic and depend on the decisions made by the model.

A calculator may be registered only once but requested several times during the same agent run.

#### Tool types vs. response item types

The Responses API uses different `type` values depending on the object being represented.

| Type | Meaning |
|---|---|
| `function` | Definition of an application-provided function. |
| `function_call` | Model request to execute a function. |
| `function_call_output` | Result of a function execution. |
| `message` | A conversational message. |
| `reasoning` | A model-generated reasoning item. |

These types act as discriminators, allowing the API and SDK to interpret different objects within the same collection.

A function definition is not the same object as a function call, and a function call is not the same object as its execution result.

### 1.6. The Agent Loop

The fundamental execution mechanism of an individual agent can be represented as a loop:

```text
Receive user request
    ↓
Invoke model with instructions, context and tools
    ↓
Inspect model response
    ↓
Are tool calls required?
    ├── No → Return final response
    └── Yes
         ↓
       Execute requested tools
         ↓
       Add execution results to context
         ↓
       Invoke model again
```

Each iteration allows the model to observe additional information and make another decision.

A model may request:

- A single tool.
- Several independent tools in the same response.
- A tool whose arguments depend on a previous tool result.
- No tools, indicating that it is ready to respond directly.

#### Independent vs. dependent tool calling

Independent tool calls can be requested without waiting for one another's results.

For example:

```text
Calculate 25 × 14.
Calculate the square root of 625.
```

Both calculator requests could be generated in one model response.

Dependent tool calls require information from previous executions.

For example:

```text
Search for the official LangGraph documentation.
    ↓
Receive relevant URLs.
    ↓
Retrieve the content of a selected URL.
    ↓
Analyze the extracted information.
```

The URL used by the second tool is obtained from the first tool's result.

Dependent tool calling is one of the fundamental mechanisms that enables multi-step autonomous behavior.

### 1.7. Execution Context and Stateless Model Requests

Each LLM invocation needs sufficient information to understand what has happened during the current execution.

The model must know:

- The original user request.
- Previous model output.
- Previously requested tools.
- Results of those tool executions.

The model does not automatically maintain application-level execution state between independent API requests.

Continuity must be maintained either through provider-managed response chaining or by reconstructing the context in the application.

The Autonomous Research Assistant uses application-managed context with:

```python
store=False
```

Previous response items and tool outputs are retained locally and included in subsequent requests.

This allows the application to control the context, but introduces a new responsibility: managing its growth throughout the execution.

### 1.8. Tools with Side Effects

Not all tools have the same execution characteristics.

Some tools primarily retrieve information or calculate values. Others modify external systems or create persistent resources.

| Tool | Main behavior |
|---|---|
| Calculator | Performs a deterministic computation. |
| Web Search | Retrieves information from an external service. |
| Web Fetch | Retrieves the content of an external resource. |
| Document Generation | Creates a persistent file. |

Document generation introduces a side effect because its execution changes the filesystem.

This has important implications for reliability.

If a tool creates a document successfully but the next model invocation fails, the document may still exist even though the overall agent execution has failed.

Similarly, retrying a side-effecting operation may create duplicate resources.

Production agent systems must therefore consider authorization, idempotency, confirmation mechanisms and the consequences of repeating operations.

These advanced mechanisms are not implemented during Phase 1.1, but document generation provides a practical foundation for studying them later.

---

## 2. Architecture & Implementation

### 2.1. Phase Objective

The objective of Phase 1.1 is to implement the complete foundation of a tool-using autonomous agent without relying on an agent orchestration framework.

The phase was divided into five implementation blocks:

| Phase | Main contribution |
|---|---|
| 1.1.1 — Project Foundation | Establish the Python application and development environment. |
| 1.1.2 — LLM Integration | Implement model configuration and communication with the OpenAI API. |
| 1.1.3 — Tool Architecture | Establish reusable contracts for defining, registering and executing tools. |
| 1.1.4 — Tool Implementation | Implement the initial four research capabilities. |
| 1.1.5 — Tool Calling Integration & Reliability | Connect all components into a bounded autonomous execution loop. |

The final result is a functional research agent capable of searching the web, retrieving source content, performing calculations and generating research documents.

### 2.2. Phase 1.1.1 — Project Foundation

#### Application architecture

The project follows a Python modular monolith architecture.

Unlike the Personal Knowledge Base, which separates its backend, AI service and frontend, this project concentrates the functionality into a single Python application.

The objective is to focus on Agent Engineering rather than distributed application infrastructure.

The application is organized into modules with distinct responsibilities:

```text
app/
├── agents/
├── api/
├── client/
├── config/
├── core/
├── dto/
├── exceptions/
├── mappers/
├── models/
├── tools/
└── main.py

tests/
docs/
pyproject.toml
uv.lock
```

The organization combines traditional architectural layers with functional subpackages.

For example, concrete tools maintain their own parameter models, result models and implementations within separate tool-specific packages.

#### Python environment and dependency management

The application uses Python 3.13 and `uv` for environment and dependency management.

`pyproject.toml` defines the project's dependencies and development configuration.

`uv.lock` records resolved dependency versions, allowing the environment to be reproduced across different machines.

```bash
uv sync --locked
```

This command installs the dependencies described by the lock file and creates the local virtual environment when necessary.

#### FastAPI

FastAPI provides the HTTP interface of the application.

The initial foundation includes:

- Application initialization.
- A health endpoint.
- Environment-based settings.
- Centralized logging.
- Automated endpoint tests.
- Interactive Swagger documentation.

The initial interface is intentionally minimal.

Swagger allows the application to be tested without implementing a dedicated frontend.

#### FastAPI lifespan and dependency injection

External SDK clients should not be unnecessarily created for every individual request.

The application lifespan manages shared resources, including the OpenAI and Tavily clients.

Conceptually:

```text
Application startup
    ↓
Load settings and validate configuration
    ↓
Initialize external SDK clients
    ↓
Initialize ToolRegistry
    ↓
Register available tools
    ↓
Initialize ToolExecutor
    ↓
Application ready
```

During shutdown, the lifespan closes the managed clients.

FastAPI dependency providers retrieve initialized components and inject them into the agent.

The agent receives its dependencies rather than constructing them internally.

This improves separation of responsibilities and allows mocked implementations to be injected during testing.

#### Shared resources vs. execution-local data

Shared application resources include:

- OpenAI client.
- Tavily client.
- Tool registry.
- Tool executor.

Execution-local data includes:

- User input.
- Accumulated context.
- Iteration counter.
- Token usage.
- Tool execution counter.

Execution-local information must not be stored in shared mutable attributes that could accidentally mix different agent runs.

### 2.3. Phase 1.1.2 — LLM Integration

#### LLMClient abstraction

The application introduces an `LLMClient` contract to separate model communication from agent orchestration.

Conceptually:

```python
class LLMClient(Protocol):

    async def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:
        ...
```

A Python `Protocol` defines the expected behavior of an object without requiring explicit inheritance.

This is an example of structural typing.

Any compatible implementation providing the required `generate()` method can satisfy the contract.

`OpenAIClient` implements this behavior using the OpenAI Responses API.

The agent does not need to understand HTTP requests, API credentials or SDK-specific connection handling.

It delegates a model invocation to the client.

The abstraction is not completely provider-independent because some request and response models currently reuse OpenAI SDK types. Full provider portability was not considered necessary for the initial scope.

#### Model configuration

`ModelConfig` centralizes the parameters controlling model behavior.

The configuration includes:

- Model identifier.
- System instructions.
- Maximum output tokens.
- Reasoning effort.

Model configuration is separated from individual user requests.

This makes it possible to use the same execution mechanism with different models or instructions.

For example, two future agents could share the same implementation while using different system prompts and available tools.

#### Model capabilities

Different language models support different features and limits.

The application introduces `ModelCapabilities` and `ModelCapabilitiesRegistry` to describe supported model behavior and validate the selected configuration.

The registry prevents unsupported combinations of model settings from being used.

For example, an output-token limit should not exceed the configured capabilities of the selected model.

This separation distinguishes:

```text
ModelConfig:
    What the application wants the model to do.

ModelCapabilities:
    What the selected model is configured to support.

ModelCapabilitiesRegistry:
    Provides and validates the relevant model capabilities.
```

The registry represents application-maintained knowledge about models. It must be updated when model support or limits change.

#### LLMRequest

`LLMRequest` represents the information needed for an individual model invocation.

The essential structure is:

```python
class LLMRequest(BaseModel):

    config: ModelConfig
    input: ResponseInputParam
    tools: list[FunctionToolParam]
```

The tool definitions are provided separately from the input context.

This distinction is important.

The `tools` collection describes what the model is allowed to request.

The `input` collection describes what has happened during the interaction.

#### OpenAI Responses API

The client invokes the model asynchronously using the Responses API.

A simplified representation of the invocation is:

```python
response = await self.client.responses.create(
    model=request.config.model,
    instructions=request.config.system_prompt,
    input=request.input,
    tools=request.tools,
    max_output_tokens=request.config.max_output_tokens,
    reasoning={
        "effort": request.config.reasoning_effort
    },
    store=False,
    include=["reasoning.encrypted_content"],
)
```

The invocation provides:

| Parameter | Responsibility |
|---|---|
| `model` | Select the language model. |
| `instructions` | Provide the agent's general instructions. |
| `input` | Provide the accumulated execution context. |
| `tools` | Expose the available function definitions. |
| `max_output_tokens` | Bound generated output during this invocation. |
| `reasoning` | Configure supported reasoning behavior. |
| `store` | Disable provider-side response storage for this flow. |
| `include` | Request encrypted reasoning content for subsequent context replay. |

The client performs a single logical model invocation.

It does not execute tools or coordinate multiple agent iterations.

#### LLMResponse

The model response is normalized into an application-level `LLMResponse`.

It preserves information including:

- Provider response identifier.
- Model identifier.
- Generation status.
- Generated text.
- Original response output items.
- Token usage.
- Incomplete response reason.
- Mapped tool calls.

Preserving only `output_text` would be insufficient for an agent.

The original output items may contain function calls and reasoning items that must be included in subsequent requests.

The application also extracts tool calls into its internal DTO representation to simplify tool execution.

#### Provider error handling

The client translates relevant SDK exceptions into application-level exceptions.

| Exception | Meaning |
|---|---|
| `LLMRateLimitError` | Provider rate limit or quota failure. |
| `LLMConnectionError` | Communication or connection failure. |
| `LLMProviderError` | Other provider API failures. |

The existing exception handler translates these errors into controlled HTTP responses.

The OpenAI SDK also provides configurable timeouts and retry behavior.

A logical model invocation may therefore involve more than one underlying HTTP request.

Advanced run-level retry and recovery strategies are left for future phases.

### 2.4. Phase 1.1.3 — Tool Architecture

#### Why introduce a reusable tool architecture?

The application must support tools with completely different implementations.

A calculator evaluates a mathematical expression, while a web search tool communicates with an external service.

Despite their differences, both tools require:

- A unique name.
- A description.
- A definition of accepted parameters.
- Argument validation.
- An execution method.
- A normalized execution result.

Without a common contract, the agent would need separate execution logic for every available tool.

For example:

```python
if tool_name == "calculator":
    ...

elif tool_name == "web_search":
    ...

elif tool_name == "web_fetch":
    ...
```

This approach tightly couples the agent to specific tool implementations.

Introducing another tool would require changing the agent itself.

Instead, the project introduces a reusable tool architecture based on abstraction, generics, registration and polymorphic execution.

#### BaseTool and abstract base classes

`BaseTool` defines the common contract that concrete tools must implement.

A simplified representation is:

```python
class BaseTool(ABC, Generic[ParametersT]):

    name: str
    description: str
    parameters: type[ParametersT]

    @abstractmethod
    async def execute(
        self,
        arguments: ParametersT,
    ) -> str:
        ...
```

An abstract base class establishes shared behavior and required methods for subclasses.

Concrete tools inherit from `BaseTool` and provide their own metadata, parameter model and execution logic.

For example:

```python
class CalculatorTool(BaseTool[CalculatorParameters]):

    name = "calculator"
    parameters = CalculatorParameters

    async def execute(
        self,
        arguments: CalculatorParameters,
    ) -> str:
        ...
```

The generic parameter associates the tool with its specific argument model.

This improves static typing and makes the expected input of each concrete implementation explicit.

#### Pydantic parameter models

Instead of manually constructing JSON Schemas for every tool, the application defines its parameters through Pydantic models.

The common `ToolParameters` base model establishes validation conventions.

```python
class ToolParameters(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )
```

A concrete parameter model inherits these conventions:

```python
class CalculatorParameters(ToolParameters):

    expression: str
```

Pydantic can generate a JSON Schema from the model:

```python
CalculatorParameters.model_json_schema()
```

This means the same model can be used for:

1. Communicating the expected arguments to the LLM.
2. Validating actual arguments received from the LLM.

Maintaining one source of truth reduces the possibility of inconsistencies between the advertised schema and the tool's actual implementation.

#### Schema generation and validation

The base tool exposes a method that constructs the function definition expected by the Responses API.

Conceptually:

```python
def get_definition(self) -> FunctionToolParam:

    return {
        "type": "function",
        "name": self.name,
        "description": self.description,
        "parameters": self.parameters.get_schema(),
        "strict": True,
    }
```

The parameter infrastructure performs additional checks on generated schemas.

These checks include required properties, disabled additional properties and relevant nested object structures.

Validating definitions before exposing them helps detect incorrectly configured tools during registration.

The validation is not intended to reproduce every possible provider-specific JSON Schema restriction.

#### ToolRegistry

`ToolRegistry` maintains the available tool instances.

Internally, it uses a dictionary associating unique tool names with their implementations.

Conceptually:

```python
{
    "calculator": CalculatorTool(...),
    "web_search": WebSearchTool(...),
    "web_fetch": WebFetchTool(...),
    "document_generation": DocumentGeneratorTool(...),
}
```

Its responsibilities include:

- Registering tool instances.
- Preventing duplicate names.
- Validating tool definitions.
- Retrieving a tool by name.
- Returning all registered function definitions.

The registry allows the agent to discover available capabilities without directly depending on individual tool implementations.

A new tool can be exposed by implementing the common contract and registering an instance.

#### Why register instances rather than classes?

Certain tools require initialized dependencies.

For example:

```python
WebSearchTool(tavily_client)
WebFetchTool(tavily_client)
```

Registering instances allows those dependencies to be supplied during application initialization.

The registry does not need to understand how each tool should be constructed.

It receives tools that are already configured and ready to execute.

#### ToolCall DTO

`ToolCall` represents an internal request to execute a tool.

Its essential fields are:

```python
class ToolCall(BaseModel):

    call_id: str
    name: str
    arguments: str
```

The arguments remain a JSON string until they are validated by the executor.

This DTO separates the application's execution contract from the original SDK response object.

#### ToolExecutor

The executor is responsible for dispatching tool requests.

Its conceptual flow is:

```text
Receive ToolCall
    ↓
Find tool in ToolRegistry
    ↓
Validate JSON arguments
    ↓
Execute concrete tool
    ↓
Construct ToolResult
```

Argument validation is performed through the parameter model associated with the selected tool:

```python
arguments = tool.parameters.model_validate_json(
    tool_call.arguments
)
```

The executor can then invoke the concrete implementation:

```python
output = await tool.execute(arguments)
```

The executor does not need a separate conditional branch for each concrete tool.

Polymorphism allows it to execute any registered implementation satisfying the common contract.

#### ToolResult DTO

`ToolResult` represents the outcome of a tool execution.

```python
class ToolResult(BaseModel):

    call_id: str
    name: str
    success: bool
    output: str | None
    error: str | None
```

A successful execution could produce:

```json
{
  "call_id": "call_456",
  "name": "calculator",
  "success": true,
  "output": "300.0",
  "error": null
}
```

A failed execution could produce:

```json
{
  "call_id": "call_456",
  "name": "calculator",
  "success": false,
  "output": null,
  "error": "Division by zero"
}
```

Both outcomes can be returned to the model as observations.

An unsuccessful tool execution does not necessarily require terminating the agent.

The model may correct its arguments, select an alternative tool or explain that the requested operation could not be completed.

#### Tool exception handling

Expected tool failures are represented through application-level exceptions.

| Exception | Responsibility |
|---|---|
| `ToolNotFoundError` | Requested tool is not registered. |
| `ToolValidationError` | Tool arguments are invalid. |
| `ToolExecutionError` | The tool could not complete its operation. |
| `ToolAlreadyRegisteredError` | A duplicate tool registration was attempted. |

Expected execution failures are converted into unsuccessful `ToolResult` objects by the executor.

Registration errors represent application configuration problems and should be detected during initialization.

Unexpected implementation errors are not silently converted into successful execution results.

### 2.5. Phase 1.1.4 — Tool Implementation

Four concrete tools were introduced to cover different types of agent capabilities.

| Tool | Capability |
|---|---|
| Calculator | Deterministic computation. |
| Web Search | External information discovery. |
| Web Fetch | External content retrieval. |
| Document Generation | Persistent artifact creation. |

Each tool follows the common architecture established in Phase 1.1.3.

#### CalculatorTool

The calculator allows the agent to evaluate complete mathematical expressions.

Rather than defining individual functions for addition, subtraction or multiplication, the tool accepts an expression such as:

```text
sqrt(144) * 25
```

The implementation uses Python's abstract syntax tree facilities to parse the expression.

An abstract syntax tree, or AST, represents the syntactic structure of an expression.

For example:

```text
2 + 3 * 4
```

Can conceptually be represented as:

```text
Addition
├── 2
└── Multiplication
    ├── 3
    └── 4
```

The evaluator recursively processes supported nodes and operators.

The implementation does not execute arbitrary Python expressions through `eval()` or `exec()`.

Instead, it defines an explicit allowlist of supported mathematical operators, functions and constants.

Supported capabilities include basic arithmetic, powers, selected mathematical functions and constants such as `pi` and `e`.

The evaluator also establishes limits on expression length, complexity, depth, exponent size and numeric magnitude.

These restrictions help prevent excessive computation and unsupported operations.

The main learning outcome is that tools should expose constrained capabilities rather than unrestricted access to the underlying execution environment.

#### WebSearchTool

The web search tool allows the model to discover external information through Tavily.

The model generates a search query based on the user's objective and the information already available.

The tool accepts:

| Parameter | Purpose |
|---|---|
| `query` | Search query generated by the model. |
| `max_results` | Maximum requested results, between 1 and 10. |

The tool uses an injected `AsyncTavilyClient`.

It performs basic search and maps provider results into normalized application DTOs.

A simplified output is:

```json
{
  "query": "LangGraph official documentation",
  "results": [
    {
      "title": "LangGraph Documentation",
      "url": "https://example.com/langgraph",
      "snippet": "An introduction to graph-based agent workflows."
    }
  ]
}
```

The model receives source titles, URLs and relevant snippets.

The tool does not automatically retrieve the complete contents of all returned pages.

This allows the agent to determine which sources deserve further investigation.

#### WebFetchTool

The web fetch tool retrieves the content of a particular web page.

It accepts a single HTTP or HTTPS URL.

The same Tavily client used by the web search tool is reused for page extraction.

The tool requests content in Markdown format and maps the provider response into a normalized result.

```json
{
  "url": "https://example.com/langgraph",
  "content": "# LangGraph\n\nExtracted documentation...",
  "truncated": false
}
```

A maximum extracted-content length of 20,000 characters is applied per execution.

If the returned content exceeds this limit, the tool truncates it and sets `truncated` to `true`.

The flag communicates to the model that the available content is partial.

This is a basic context-size protection mechanism rather than a complete context management strategy.

The tool also validates the syntax of the supplied URL and handles empty extraction results and expected provider errors.

URL syntax validation does not guarantee destination safety, and retrieved web content must be treated as untrusted external information.

#### Web Search vs. Web Fetch

The separation between these two tools is deliberate.

```text
web_search:
    Discover potentially relevant sources.

web_fetch:
    Retrieve the content of a selected source.
```

Automatically retrieving every search result would increase latency, context size and resource consumption.

Separating the operations allows the model to evaluate search results and retrieve only the sources it considers useful.

It also demonstrates dependent tool calling because the output of one tool becomes the input of another.

#### DocumentGeneratorTool

The document generation tool introduces persistent artifact creation.

Its responsibility is not to generate the research content through another LLM invocation.

The model has already generated the complete Markdown report when it requests the tool.

The tool receives:

```json
{
  "title": "LangChain and LangGraph Comparison",
  "content": "# Introduction\n\nResearch findings..."
}
```

The application then:

1. Generates a unique document identifier.
2. Resolves the configured storage directory.
3. Creates the directory if necessary.
4. Writes the supplied Markdown content as UTF-8.
5. Returns document metadata.

The generated result contains:

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "title": "LangChain and LangGraph Comparison",
  "filename": "550e8400-e29b-41d4-a716-446655440000.md",
  "size_bytes": 2048
}
```

The size is illustrative.

The document body is not returned again in the tool result because the model already supplied that content.

Returning only metadata reduces unnecessary context duplication.

#### Filesystem safety

The application controls the output directory and filename.

The LLM controls the document title and content, but not the destination path.

UUID-based filenames prevent the model-generated title from being interpreted as a filesystem path.

Files are created using exclusive creation mode:

```python
with file_path.open("x", encoding="utf-8") as file:
    file.write(arguments.content)
```

This prevents accidentally overwriting an existing file.

The storage path can also be injected through the constructor, allowing tests to use a temporary directory instead of writing files into the repository.

Local Markdown storage was selected to avoid introducing unnecessary infrastructure.

S3-compatible object storage may be explored later, following the object storage implementation planned for the Personal Knowledge Base.

### 2.6. Phase 1.1.5 — Tool Calling Integration

#### Generic Agent architecture

The final implementation block connects the previously developed components.

The project already contained an `Agent` class responsible for interacting with the LLM.

Rather than introducing a specialized `ResearchAgent`, the existing class was extended to coordinate the complete tool-calling execution cycle.

The agent receives:

- `LLMClient`.
- `ModelConfig`.
- `ToolRegistry`.
- `ToolExecutor`.

The model configuration defines the agent's behavior, while the registered tools define its available capabilities.

The same orchestration logic can potentially be reused with different instructions and tool configurations.

#### Why the Agent needs both ToolRegistry and ToolExecutor

The registry and executor serve different purposes.

The registry provides the function definitions that must be sent to the model.

```python
tools = self.tool_registry.get_definitions()
```

The executor processes individual tool requests generated by the model.

```python
result = await self.tool_executor.execute(tool_call)
```

Although the executor internally uses the registry, making it responsible for exposing definitions would unnecessarily mix their responsibilities.

The agent receives both dependencies and coordinates their usage.

#### ToolMappers

The application introduces `ToolMappers` to separate data transformations from execution logic.

Two transformations are required.

```text
OpenAI function_call
    ↓
Internal ToolCall
    ↓
ToolExecutor
    ↓
Internal ToolResult
    ↓
OpenAI function_call_output
```

The mapper responsible for incoming tool calls filters the original response output collection.

```python
@staticmethod
def map_tool_calls(
    output_items: list[ResponseOutputItem],
) -> list[ToolCall]:

    return [
        ToolCall(
            call_id=item.call_id,
            name=item.name,
            arguments=item.arguments,
        )
        for item in output_items
        if item.type == "function_call"
    ]
```

The model response may contain reasoning items, messages and function calls.

Only the function calls are mapped into the internal execution DTO.

The original output collection remains unchanged.

#### Mapping tool results

OpenAI expects tool execution results to be returned as `function_call_output` input items.

The SDK already provides the `FunctionCallOutput` typed structure, so creating another Pydantic model for it is unnecessary.

A simplified mapper is:

```python
@staticmethod
def map_tool_result(
    result: ToolResult,
) -> FunctionCallOutput:

    return {
        "type": "function_call_output",
        "call_id": result.call_id,
        "output": json.dumps({
            "success": result.success,
            "output": result.output,
            "error": result.error,
        }),
    }
```

The serialized output communicates both successful and unsuccessful execution results.

The mapper is stateless and therefore does not require its own dependency injection mechanism.

#### Why call_id must be preserved

The tool name identifies the available capability.

The `call_id` identifies a particular execution request.

For example, the model may request two calculator operations in the same response:

```text
calculator — call_001 — 25 * 14
calculator — call_002 — sqrt(625)
```

Both calls use the same tool name but represent different actions.

The returned results must preserve their respective identifiers:

```text
call_001 → 350.0
call_002 → 25.0
```

The model can then associate each result with the correct original request.

The `id` of a provider output item and the `call_id` of a function execution are different identifiers. Tool results must reference the `call_id`.

#### Why LLMResponse contains both output_items and tool_calls

The original response output contains all items generated by the model.

The mapped tool calls are a filtered representation of the items requiring application execution.

```python
llm_response = LLMResponse(
    ...,
    output_items=response.output,
    tool_calls=ToolMappers.map_tool_calls(
        response.output
    ),
)
```

Although both fields originate from the same provider response, their responsibilities differ.

| Field | Responsibility |
|---|---|
| `output_items` | Preserve the complete original response for context reconstruction. |
| `tool_calls` | Provide executable requests through the internal tool contract. |

This introduces intentional duplication in the internal representation, but it does not duplicate function calls in the input sent to the model.

The original function calls are replayed through `output_items`.

The mapped `tool_calls` are used only to execute tools.

Only the execution results are appended afterward.

#### Context reconstruction between iterations

Each iteration must preserve the information generated by previous model invocations.

Consider a research execution.

**Iteration 1 — Initial request**

```text
Input:
    User message

Available tools:
    calculator
    web_search
    web_fetch
    document_generation
```

The model requests a web search.

**Iteration 2 — After executing web_search**

```text
Input:
    User message
    Original reasoning item
    Original web_search function call
    Web search function output

Available tools:
    Same registered tool definitions
```

The model can now select a relevant URL and request its content.

**Iteration 3 — After executing web_fetch**

```text
Input:
    User message
    Original reasoning item
    Original web_search function call
    Web search function output
    New reasoning item
    Original web_fetch function call
    Web fetch function output

Available tools:
    Same registered tool definitions
```

The model now has access to the retrieved source content.

Notice that the tool definitions remain separate from the accumulated input.

The context grows because each iteration incorporates additional output items and tool results.

#### Replaying original output items

The application converts provider response objects into request-compatible dictionaries.

```python
output_items = [
    item.model_dump(
        mode="json",
        exclude_unset=True,
    )
    for item in response.output_items
]

input_items.extend(
    cast(ResponseInputParam, output_items)
)
```

Several Python concepts are involved.

`model_dump()` converts a Pydantic model into a Python dictionary.

Using `mode="json"` makes the serialized values compatible with JSON-oriented request data.

`exclude_unset=True` prevents fields that were not supplied from being unnecessarily introduced into the serialized representation.

`cast()` communicates an expected type to the static type checker.

It does not convert or validate the object at runtime.

The application must therefore verify through testing that the serialized output items are valid input items for subsequent requests.

Finally, `extend()` adds each item individually to the accumulated input list.

Using `append()` with the entire list would introduce a nested list instead.

#### Reasoning items

Reasoning-capable models may return reasoning items alongside function calls.

Because the application uses `store=False`, the OpenAI invocation requests encrypted reasoning content:

```python
include=["reasoning.encrypted_content"]
```

When returned, this content is preserved in the original response items and passed back to the provider in subsequent requests.

The application does not decrypt or inspect the model's internal reasoning.

It carries the opaque representation forward to support continuity between model invocations.

#### Implementation of the Agent Loop

The following example illustrates the central orchestration logic.

It omits some logging and helper methods for clarity.

```python
async def run(
    self,
    message: str,
) -> AgentResponse:

    input_items: ResponseInputParam = [
        {
            "role": "user",
            "content": message,
        }
    ]

    tools = self.tool_registry.get_definitions()

    accumulated_usage: TokenUsage | None = None
    tool_calls_count = 0

    for iteration in range(
        1,
        self.max_iterations + 1,
    ):

        request = LLMRequest(
            config=self.config,
            input=input_items,
            tools=tools,
        )

        response = await self.llm_client.generate(
            request
        )

        if response.usage is not None:

            if accumulated_usage is None:
                accumulated_usage = TokenUsage()

            accumulated_usage.accumulate(
                response.usage
            )

        if response.status != "completed":
            raise AgentExecutionError(
                f"LLM response status: "
                f"{response.status}"
            )

        if not response.tool_calls:
            return self.build_agent_response(
                response=response,
                usage=accumulated_usage,
                iterations=iteration,
                tool_calls_count=tool_calls_count,
            )

        if iteration == self.max_iterations:
            break

        output_items = [
            item.model_dump(
                mode="json",
                exclude_unset=True,
            )
            for item in response.output_items
        ]

        input_items.extend(
            cast(ResponseInputParam, output_items)
        )

        for tool_call in response.tool_calls:

            result = await self.tool_executor.execute(
                tool_call
            )

            tool_calls_count += 1

            input_items.append(
                ToolMappers.map_tool_result(result)
            )

    raise AgentIterationLimitError(
        "Maximum agent iterations reached."
    )
```

There are two distinct loops.

The outer loop controls the number of logical model invocations.

The inner loop executes all tools requested by a particular model response.

Tools are executed sequentially in the current implementation.

After every requested tool has returned a result, the agent performs another model invocation with the updated context.

The model can then request additional tools or generate its final answer.

#### Change from the original implementation plan

The initial roadmap separated basic tool-calling integration from autonomous looping.

The original idea was to implement a restricted flow consisting of one tool execution round followed by a final model invocation.

During implementation, this restriction was reconsidered.

The same orchestration logic can naturally be repeated without introducing a specialized second implementation.

The final decision was therefore to introduce the basic bounded autonomous loop directly in Phase 1.1.5.

Phase 1.2 will focus on strengthening the existing loop rather than introducing autonomous execution for the first time.

### 2.7. Termination Conditions and Reliability

#### LLM completion vs. Agent completion

A model invocation can complete successfully while still requesting another tool.

Therefore:

```python
response.status == "completed"
```

Does not necessarily indicate that the entire agent execution has finished.

The natural successful termination condition is a completed model response with no additional tool calls.

| Response condition | Agent behavior |
|---|---|
| Completed with tool calls | Execute requested tools and continue. |
| Completed without tool calls | Return the final response. |
| Incomplete | Terminate with an execution error. |
| Failed | Terminate with an execution error. |
| Other unexpected non-completed status | Terminate with an execution error. |
| Maximum iterations reached with pending calls | Terminate with an iteration-limit error. |

#### Maximum iterations

The agent defines a maximum of 10 logical model invocations per execution.

```python
for iteration in range(
    1,
    self.max_iterations + 1,
):
```

Starting the iteration counter at 1 allows logs and response metrics to represent the actual number of invocations.

If the final permitted invocation returns additional tool calls, the agent terminates before executing them.

This prevents tools from producing results that cannot be sent back to the model.

It is particularly relevant to tools with side effects, such as document generation.

However, the iteration limit does not strictly bound the total number of tool executions.

One model invocation may request several tools, and SDK retries may produce additional HTTP requests.

More comprehensive execution budgets are left for Phase 1.2.

#### Tool errors vs. Agent errors

Expected tool failures are communicated to the model as unsuccessful execution results.

The agent may decide how to respond.

Agent-level failures, on the other hand, represent conditions that prevent the current execution from continuing.

```text
Tool error
    ↓
Unsuccessful ToolResult
    ↓
LLM observes the error
    ↓
Potential recovery
```

```text
Agent execution error
    ↓
Exception
    ↓
HTTP exception handler
    ↓
Execution terminated
```

The application introduces `AgentExecutionError` and `AgentIterationLimitError` within its existing exception architecture.

The existing `ExceptionHandler` was extended to translate agent failures into controlled HTTP responses.

The current mappings include HTTP 422 for the iteration limit and HTTP 502 for unsuccessful model response statuses.

An HTTP 200 response from the model provider does not necessarily indicate that generation completed successfully. The application must also inspect the response status.

### 2.8. Token Usage and Execution Metrics

#### Individual model usage vs. accumulated agent usage

Initially, the application returned the token usage associated with the final model invocation.

This was appropriate when the application performed only one invocation per request.

However, an autonomous agent may invoke the model several times.

Consider the following execution:

| Invocation | Token consumption |
|---|---:|
| Initial research request | 623 |
| Source retrieval decision | 2,755 |
| Final response | 4,057 |
| Total execution | 7,435 |

Returning only the final `LLMResponse.usage` would report 4,057 tokens instead of the 7,435 tokens consumed throughout the complete execution.

For this reason, the agent must maintain accumulated usage independently of individual model responses.

#### TokenUsage accumulation

The existing `TokenUsage` model was extended with an accumulation method.

```python
def accumulate(
    self,
    usage: "TokenUsage",
) -> None:

    self.input_tokens += usage.input_tokens
    self.output_tokens += usage.output_tokens
    self.total_tokens += usage.total_tokens
    self.reasoning_tokens += usage.reasoning_tokens
    self.cached_tokens += usage.cached_tokens
```

The quotation marks around `"TokenUsage"` represent a forward reference in the project's Python environment.

The method accepts another object of the same class and modifies the current accumulated usage object.

The individual model response remains unchanged.

#### Understanding token categories

| Measurement | Meaning |
|---|---|
| Input tokens | Tokens processed as input to the model. |
| Output tokens | Tokens generated by the model. |
| Total tokens | Combined input and output consumption reported by the provider. |
| Reasoning tokens | Portion of output tokens associated with model reasoning. |
| Cached tokens | Portion of input tokens served through prompt caching. |

Reasoning tokens must not be added again to the total because they are already part of output tokens.

Similarly, cached tokens are already part of input tokens.

Each category is accumulated independently.

The agent accumulates available usage immediately after receiving a response, before validating its status.

Incomplete responses can also consume tokens.

If usage information is unavailable for every invocation, the execution response preserves `None` instead of incorrectly reporting zero consumption.

When only some invocations provide usage, the accumulated values represent the reported portion of consumption.

#### AgentResponse

The project already contained an `AgentResponse` DTO, initially constructed inside the API router.

After introducing multiple model invocations, its responsibility changed.

`AgentResponse` now represents the outcome of a complete agent execution rather than a single model response.

The construction of this DTO was therefore moved into the agent.

Its fields include:

```python
class AgentResponse(BaseModel):

    id: str
    model: str
    status: str | None
    content: str
    usage: TokenUsage | None
    iterations: int
    tool_calls_count: int
    incomplete_reason: str | None = None
```

The model response identifier currently corresponds to the final provider response rather than a dedicated persistent agent execution identifier.

The iteration counter represents logical model invocations.

The tool call counter represents execution attempts dispatched through the executor, including expected failed tool executions.

A helper method inside the agent constructs the response using the final model response and accumulated execution metrics.

The API router becomes responsible only for handling the HTTP request and returning the agent's result.

```python
@router.post(
    "/run",
    response_model=AgentResponse,
)
async def generate(
    request: AgentRequest,
    agent: Annotated[
        Agent,
        Depends(get_agent),
    ],
) -> AgentResponse:

    return await agent.run(request.message)
```

This maintains the distinction between individual LLM responses and application-level agent execution results.

### 2.9. Final Architecture

The resulting architecture can be represented as follows:

```text
FastAPI Application
│
├── Lifespan
│   ├── AsyncOpenAI
│   ├── AsyncTavilyClient
│   ├── ToolRegistry
│   └── ToolExecutor
│
└── AgentRouter
    ↓
    Agent
    │
    ├── ModelConfig
    ├── ModelCapabilitiesRegistry
    ├── LLMClient
    │   └── OpenAIClient
    │       └── OpenAI Responses API
    │
    ├── ToolRegistry
    │   └── Function definitions
    │
    ├── ToolExecutor
    │   ├── CalculatorTool
    │   ├── WebSearchTool
    │   ├── WebFetchTool
    │   └── DocumentGeneratorTool
    │
    └── Execution-local information
        ├── Accumulated input context
        ├── Token usage
        ├── Iteration counter
        └── Tool execution counter
```

The agent acts as an orchestration layer rather than implementing each external capability itself.

This separation allows individual components to evolve without requiring the complete execution mechanism to be rewritten.

---

## 3. Technical Decisions

### 3.1. Implement the Agent Loop without a Framework

Agent frameworks such as LangGraph provide abstractions for execution state, orchestration, conditional routing and workflows.

However, using these abstractions before understanding the underlying mechanism would make it more difficult to reason about how agents work internally.

The project deliberately implements its initial execution loop directly in Python.

This provides practical experience with:

- Tool definitions and function calling.
- Context reconstruction.
- Tool dispatch and argument validation.
- Iterative execution.
- Error handling and termination.
- Resource consumption.

LangGraph will be introduced during Level 2, once the problems it solves have been encountered and understood through implementation.

### 3.2. Use a Generic Agent Rather than a Specialized ResearchAgent

The fundamental execution cycle does not depend on research-specific functionality.

A research agent, coding agent or another tool-using agent can conceptually follow the same loop.

The differences primarily come from instructions, available tools and execution policies.

Introducing a specialized research class was therefore unnecessary for the current scope.

The generic `Agent` implementation provides a simpler foundation for future specialization.

### 3.3. Generate Tool Schemas from Pydantic Models

Manually defining JSON Schemas separately from application argument models would introduce duplicated validation definitions.

Pydantic allows the same parameter class to generate the schema exposed to the model and validate incoming arguments.

This reduces maintenance requirements and encourages consistency.

Application-level validation remains necessary because schema compliance alone cannot guarantee valid or safe execution.

### 3.4. Separate Tool Registration from Tool Execution

The registry defines which capabilities are available.

The executor defines how execution requests are processed.

Separating them prevents concrete tool selection logic from being hardcoded into the agent.

New capabilities can be introduced through registration rather than changes to the execution loop.

### 3.5. Use Tavily for Web Research

Implementing a complete search and web extraction infrastructure would considerably expand the scope of the project.

The main objective of this phase is to understand agent behavior, not to develop a web crawler or search engine.

Tavily provides both search and extraction through an external service.

Using a shared asynchronous client reduces implementation complexity and allows development to concentrate on tool integration and orchestration.

The trade-off is dependency on an external provider, including its availability, limits and extraction behavior.

### 3.6. Maintain Context Within the Application

The application could use provider-managed response chaining where supported.

Instead, it maintains and replays its own execution context using `store=False`.

This provides practical experience with the exact information an agent needs between model invocations.

It also gives the application a foundation for implementing context budgets, pruning, summarization and state management later.

The main trade-off is that context grows as additional output items and tool results accumulate.

### 3.7. Store Generated Documents Locally

The first document generation implementation writes Markdown files to the local filesystem.

This avoids introducing a database, object storage infrastructure or document rendering dependencies.

Markdown is lightweight, readable and suitable for structured research reports.

Future implementations may introduce S3-compatible storage, document metadata persistence and alternative output formats.

### 3.8. Execute Tools Sequentially Initially

Several tool requests can be returned in a single model response.

The current implementation executes them sequentially.

Independent tools could potentially execute concurrently to improve latency.

However, concurrency introduces additional considerations:

- Shared resource limits.
- Error aggregation.
- Execution ordering.
- Cancellation.
- Side-effecting operations.

Sequential execution was selected to simplify the first implementation and make its behavior easier to understand.

### 3.9. Separate Individual LLM Metrics from Agent Metrics

`LLMResponse` represents an individual model invocation.

`AgentResponse` represents the complete execution.

Maintaining this distinction prevents the final model response from being incorrectly interpreted as the total cost or duration of the entire agent operation.

It also provides a natural place for additional execution metrics in future phases.

---

## 4. Configuration & Parameters

The following values represent the configuration recorded at the end of Phase 1.1.

| Parameter | Value or behavior |
|---|---|
| Python | 3.13 |
| Dependency management | uv |
| Model provider | OpenAI Responses API |
| Configured default model | `gpt-6-luna` |
| Reasoning effort | `medium` |
| Maximum output tokens | 20,000 per model invocation |
| Maximum agent iterations | 10 |
| OpenAI SDK timeout | 30 seconds |
| OpenAI SDK retries | 2 |
| Search provider | Tavily |
| Maximum search results | 10 per search |
| Web fetch timeout | 30 seconds |
| Maximum extracted content | 20,000 characters per fetch |
| Document format | Markdown |
| Default document storage | `app/storage/` |
| Document identification | UUID |
| Tool execution | Sequential |
| Context management | Application-managed output replay |

Model settings are validated against the capabilities registry.

The provider's actual supported limits remain authoritative and may change independently of the application's configuration.

External API credentials are supplied through environment variables or a local `.env` file.

```env
OPENAI_API_KEY=...
TAVILY_API_KEY=...
```

Optional environment-based configuration includes model selection, reasoning effort and maximum output tokens.

API credentials and generated research documents must not be committed to the repository.

---

## 5. Problems, Solutions & Lessons

### 5.1. Understanding How Tools Are Actually Executed

**Problem**

Initially, function calling was understood as an abstract capability in which the model somehow executed application functionality.

It was not immediately clear how the model's request, tool implementation and execution result were connected.

**Solution**

The mechanism was separated into explicit stages:

```text
Function definition
    ↓
Model-generated function call
    ↓
Argument validation
    ↓
Application execution
    ↓
Function output
    ↓
Next model invocation
```

The tool architecture was then designed around these stages.

**Lesson**

An LLM is responsible for proposing an action. The application is responsible for controlling and performing that action.

Understanding this distinction makes agent frameworks considerably easier to understand.

### 5.2. Avoiding Duplicate Tool Schemas

**Problem**

Tool parameters could initially have been represented through manually written JSON definitions and separate validation models.

This would have required keeping multiple definitions synchronized.

**Solution**

Pydantic parameter models became the source of truth for both JSON Schema generation and runtime argument validation.

A common parameter base class and schema checks were introduced to support strict function calling.

**Lesson**

Declarative schemas and application validation should be closely connected, but structural validation must not be confused with semantic or security validation.

### 5.3. Preserving Tool Calls Without Duplicating Them

**Problem**

`LLMResponse` preserves the original response output and also contains mapped `ToolCall` objects.

Both representations originate from the same model response.

This initially raised the question of whether tool requests would be duplicated when constructing the next model input.

**Solution**

The two representations were assigned different responsibilities.

Original output items are replayed into the context.

Mapped tool calls are passed to the executor.

Only mapped function outputs are appended after execution.

**Lesson**

Different representations of the same underlying information can be useful when they serve distinct architectural responsibilities.

Internal data duplication does not necessarily mean duplicated model context.

### 5.4. Incomplete Model Generation During Research

**Problem**

The first complete research test successfully performed a web search and retrieved five web pages.

However, the following model invocation returned:

```text
status=incomplete
```

Even though the provider HTTP request returned `200 OK`.

The agent correctly raised an execution exception, but the complete research task could not finish.

**Solution**

The model output budget was reviewed and the incomplete response reason was made more visible in diagnostics.

The output limit was subsequently configured to 20,000 tokens, and a later execution completed successfully.

Agent-level exception handling was also integrated into the existing API exception infrastructure.

The original logs did not contain enough information to conclusively identify the provider's incomplete-generation reason.

**Lesson**

HTTP success and successful model generation are different concepts.

An application must inspect both provider response status and generation metadata.

Furthermore, the output token budget includes generated function arguments and, for reasoning-capable models, reasoning tokens.

A tool call containing a complete research report may consume a substantial amount of output capacity.

### 5.5. Losing Token Usage Between Iterations

**Problem**

The initial agent implementation returned the final `LLMResponse`.

Consequently, only the token consumption of the last model invocation was exposed to the user.

Earlier invocations were omitted from the reported execution usage.

**Solution**

A token accumulation method was introduced in `TokenUsage`.

The agent maintains an execution-local accumulator and constructs the final `AgentResponse` using aggregated usage.

Individual model responses retain their original usage information.

**Lesson**

Metrics must correspond to the level of abstraction being measured.

An individual model invocation and a complete autonomous execution represent different resource consumption boundaries.

### 5.6. Incorrect Iteration Numbering

**Problem**

The initial loop used:

```python
range(self.max_iterations)
```

This caused execution logs to start at zero.

An execution involving four model invocations was consequently reported as completing after three iterations.

**Solution**

The loop was changed to:

```python
range(1, self.max_iterations + 1)
```

The iteration value can now be used directly in logs and response metrics.

**Lesson**

Execution counters must have explicitly defined semantics.

An iteration index and the number of completed operations are not necessarily the same value.

### 5.7. Locating Generated Documents

**Problem**

A complete autonomous research execution reported that `document_generation` had executed successfully.

However, the generated file was not found in the initially expected location.

**Solution**

The filesystem path calculation was reviewed.

`Path(__file__).resolve().parents[...]` resolves an ancestor directory relative to the implementation file.

The selected parent index was adjusted to place generated documents in `app/storage/`.

The tool also supports injection of an alternative storage directory.

**Lesson**

Relative filesystem paths should be resolved predictably, independently of the application's working directory.

Successful persistent operations should provide enough metadata or logging to locate the resulting artifact.

### 5.8. Understanding the Limitations of Iteration-Based Control

**Problem**

A successful research execution required only four model invocations but performed ten individual tool executions.

The iteration limit alone therefore did not provide a complete bound on external operations or total token consumption.

**Solution**

The current iteration limit was retained as the initial termination safeguard.

Additional run-level metrics were introduced to make resource consumption more visible.

Advanced resource controls were deliberately postponed to Phase 1.2.

**Lesson**

Different execution budgets protect different resources.

Model invocations, tool executions, token consumption and elapsed time must be considered independently.

### 5.9. Context Growth During Autonomous Execution

**Problem**

Each tool result introduces additional information into the model context.

Web extraction results can be considerably larger than the original user request.

Replaying all previous information causes later invocations to consume increasingly large input contexts.

**Solution**

An initial per-tool content limit of 20,000 characters was introduced for web extraction.

Token consumption is accumulated and monitored across the execution.

Global context budgeting and context compression remain future work.

**Lesson**

Context Engineering is as important in agents as it is in conversational applications.

Agent systems can accumulate context particularly quickly because several external operations may occur before the user receives a response.

---

## 6. Validation

### 6.1. Manual Testing

The agent was tested through the FastAPI Swagger interface using real OpenAI and Tavily requests where applicable.

Five progressively more complex scenarios were validated.

| Test | Objective |
|---|---|
| Test 1 | Verify direct responses without tool execution. |
| Test 2 | Verify single-tool execution and result feedback. |
| Test 3 | Verify multiple tool executions. |
| Test 4 | Verify dependent web search and web extraction. |
| Test 5 | Verify complete autonomous research and document generation. |

All five scenarios were eventually completed successfully.

#### Test 1 — Direct response

```text
Explain what an AI agent is in three sentences
without using any tools.
```

The model generated a final response without requesting external capabilities.

This validated the agent's ability to terminate immediately when no tools are necessary.

#### Test 2 — Single-tool execution

```text
Use the calculator tool to evaluate sqrt(144) * 25.
```

The execution followed the expected pattern:

```text
LLM
    ↓
Calculator
    ↓
LLM
    ↓
Final response
```

The calculator result was successfully passed back to the model.

#### Test 3 — Multiple tool executions

```text
Calculate 25 * 14 and sqrt(625)
using two separate calculator tool calls.
```

The model decided to execute the calculations in separate iterations.

This demonstrated that tool execution sequences are dynamically determined rather than explicitly programmed into the application.

Multiple requests within the same model response were subsequently demonstrated during the complete research test.

#### Test 4 — Dependent tool calling

```text
Search for the official LangGraph documentation
and retrieve the content of a relevant page.
Summarize its main features.
```

The execution demonstrated dependent tool calling:

```text
LLM
    ↓
web_search
    ↓
LLM
    ↓
web_fetch
    ↓
LLM
    ↓
Final response
```

The agent successfully used search results to determine the arguments of a subsequent extraction request.

The recorded token consumption was:

| Invocation | Tokens |
|---|---:|
| 1 | 623 |
| 2 | 2,755 |
| 3 | 4,057 |
| Total | 7,435 |

This test provided an early example of growing execution context.

#### Test 5 — Complete autonomous research

```text
Research the differences between LangChain and
LangGraph using reliable online sources.

Read the relevant sources and generate a Markdown
research document containing your findings and references.
```

The successful execution performed:

- Four web searches.
- Five web extraction requests.
- One document generation operation.
- Four logical model invocations.

The resulting execution was:

```text
Invocation 1
    ├── web_search
    ├── web_search
    ├── web_search
    └── web_search

Invocation 2
    ├── web_fetch
    ├── web_fetch
    ├── web_fetch
    ├── web_fetch
    └── web_fetch

Invocation 3
    └── document_generation

Invocation 4
    └── Final response
```

This sequence was not predefined in Python.

The model independently selected the requested actions, generated their arguments and determined when the available information was sufficient to create a report.

#### Recorded execution metrics

| Invocation | Total tokens | Model duration |
|---|---:|---:|
| 1 | 775 | 3.20 s |
| 2 | 7,152 | 1.25 s |
| 3 | 18,622 | 12.68 s |
| 4 | 18,837 | 1.10 s |
| Total | 45,386 | 18.23 s |

Total observed execution duration, including tool calls, was approximately 33.2 seconds.

The token consumption increased significantly as external information was introduced into the context.

The final invocation also included previous report-generation arguments and the document metadata returned by the tool.

The generated Markdown document was subsequently located in the local filesystem, confirming successful persistent artifact creation.

The test demonstrates the complete autonomous execution mechanism. It does not constitute a formal evaluation of research quality or citation accuracy.

### 6.2. Automated Testing

The automated test suite validates individual components and the integrated execution flow.

External API requests are mocked.

Document generation tests use temporary storage directories to avoid creating persistent files inside the repository.

The main validation areas include:

| Component | Validation |
|---|---|
| Model configuration | Supported models and valid configuration parameters. |
| LLM integration | Request construction, response mapping and provider errors. |
| Tool schema generation | Required fields and strict schema conventions. |
| Tool registry | Registration, retrieval and duplicate detection. |
| Tool executor | Argument validation, successful execution and expected failures. |
| Calculator | Supported expressions, mathematical errors and evaluation restrictions. |
| Web Search | Provider calls, response mapping and errors. |
| Web Fetch | URL validation, extraction, truncation and errors. |
| Document Generation | File creation, metadata and filesystem failures. |
| Agent Loop | Direct responses, multiple iterations and dependent tool calls. |
| Context replay | Original output items and function call identifier preservation. |
| Agent termination | Failed responses, incomplete responses and iteration limits. |
| Execution metrics | Token accumulation, iteration counts and tool call counts. |
| API integration | Dependency injection and controlled HTTP error responses. |

The repository review performed at the end of this phase reported 134 passing pytest cases, successful Ruff lint checks and successful mypy checks.

The same review reported that Ruff's formatting check identified 36 files requiring reformatting. A completely clean formatting result should therefore be confirmed separately.

### 6.3. Development Commands

Initialize the development environment:

```bash
uv sync --locked
```

Run the application:

```bash
uv run python -m uvicorn app.main:app --reload
```

Interactive API documentation:

```text
http://localhost:8000/docs
```

Agent endpoint:

```http
POST /agent/run
```

Example request:

```json
{
  "message": "Research LangGraph and generate a Markdown report."
}
```

Run automated tests:

```bash
uv run python -m pytest
```

Run linting:

```bash
uv run ruff check .
```

Check formatting:

```bash
uv run ruff format --check .
```

Run static type checking:

```bash
uv run python -m mypy
```

---

## 7. Interview Preparation

### Q1. What is the difference between an LLM application and an AI agent?

A conventional LLM application may perform a single model invocation and return the generated response. An agent can repeatedly select actions, execute external capabilities through the application, observe their results and decide how to continue toward an objective.

### Q2. What is function calling?

Function calling allows a model to generate structured requests to execute application-provided functions. The application validates and executes those requests, then returns their results to the model.

### Q3. Does the LLM execute Python functions directly?

No. The LLM generates a function name and arguments. The application resolves the function, validates the arguments and executes the corresponding implementation.

### Q4. What is the purpose of JSON Schema in tool calling?

JSON Schema describes the expected structure of tool arguments. It communicates accepted properties, types and constraints to the model and supports structured argument generation.

### Q5. Why validate tool arguments if strict function calling is enabled?

Strict function calling primarily constrains argument structure. Structurally valid arguments may still represent invalid calculations, inappropriate destinations or unauthorized actions. Application-level validation remains necessary.

### Q6. Why use Pydantic for tool parameters?

Pydantic allows the application to define typed argument models, generate JSON Schemas and validate incoming arguments. Using the same parameter model for these purposes reduces duplicated definitions.

### Q7. What is the purpose of BaseTool?

BaseTool establishes a reusable contract shared by all concrete tools. It defines common metadata, schema generation and execution expectations while allowing different implementations to provide their own functionality.

### Q8. Why use generics in the tool architecture?

Generics associate each tool with its specific parameter model. This improves static typing and makes the expected argument structure explicit in concrete tool implementations.

### Q9. What is the difference between ToolRegistry and ToolExecutor?

The registry stores available tool instances and exposes their definitions. The executor resolves and validates individual execution requests and invokes the corresponding implementation.

### Q10. How does an agent know which tool to execute?

The model receives the registered tool definitions, including their descriptions and parameter schemas. Based on its instructions and accumulated context, it can generate a function call specifying the desired tool and arguments.

### Q11. Why is call_id important?

The call ID identifies a particular function execution request. It allows each result to be associated with the correct call, including situations where the same tool is requested multiple times.

### Q12. What is dependent tool calling?

Dependent tool calling occurs when one tool's arguments are constructed using information returned by a previous tool. For example, a search result provides the URL required by a web extraction tool.

### Q13. How do you maintain continuity between independent model invocations?

The application preserves the accumulated input, original model output items and function execution results. These items are replayed in the following request, including encrypted reasoning content when supplied by the provider.

### Q14. Why preserve both original output items and mapped ToolCall objects?

Original output items preserve the context required for subsequent model invocations. Mapped ToolCall objects provide a simpler application-level contract for execution. Only original output items and mapped execution results are sent back as context.

### Q15. What is the purpose of ToolMappers?

ToolMappers separates provider-specific data transformations from orchestration and tool execution logic. It maps model function calls into internal DTOs and internal results into the provider's expected input format.

### Q16. How does an agent determine when to finish?

The basic successful termination condition is a completed model response without additional tool requests. The application also defines failure conditions and execution limits to prevent uncontrolled looping.

### Q17. Why is an iteration limit not sufficient to control an agent's total cost?

One iteration can contain several tool calls, different amounts of generated content and additional SDK retries. Token consumption, tool executions and elapsed time need their own resource limits.

### Q18. What is a tool with side effects?

A tool with side effects changes external state, such as creating a file, modifying a database or sending a message. Repeating these operations can have persistent consequences.

### Q19. Why not execute tools during the final permitted iteration?

If no further model invocation is available, the model cannot receive the resulting observations. Avoiding execution at that boundary also prevents unnecessary persistent side effects.

### Q20. What is the difference between a tool failure and an agent failure?

A tool failure may be recoverable and can be communicated to the model for another decision. An agent failure represents a condition that prevents the complete execution from continuing.

### Q21. Why accumulate token usage across iterations?

Each model invocation consumes tokens independently. Reporting only the final invocation would omit earlier consumption and underestimate the resources used by the complete execution.

### Q22. Are reasoning and cached tokens added to total tokens?

No. Reasoning tokens are already included in output tokens, while cached tokens are included in input tokens. Adding them again would double-count consumption.

### Q23. Why does context grow during an agent execution?

Each iteration can introduce new model output, function calls and tool results. Replaying all accumulated information increases the amount of data sent to subsequent model invocations.

### Q24. Why use asynchronous clients and tool execution methods?

External model and web service requests are primarily I/O-bound operations. Asynchronous execution allows the application to avoid unnecessarily blocking its event loop while waiting for external responses.

### Q25. Why use FastAPI lifespan for external clients?

Lifespan provides a centralized mechanism for initializing and closing application resources. Shared clients can reuse their connection infrastructure instead of being created independently for every request.

### Q26. Why implement an agent without LangGraph first?

Implementing the execution mechanism directly provides an understanding of tool calling, context management, state, termination and reliability. Framework abstractions can then be introduced to solve concrete orchestration problems that have already been encountered.

---

## Phase 1.1 — Final Status

### Implemented

- Python modular monolith foundation.
- FastAPI application and interactive API documentation.
- Environment-based configuration.
- Centralized model configuration and capability validation.
- Asynchronous OpenAI Responses API integration.
- Shared SDK client lifecycle management.
- LLMClient abstraction.
- LLMRequest and LLMResponse models.
- Pydantic-based tool parameter validation.
- JSON Schema generation and strict function definitions.
- Generic BaseTool architecture.
- ToolRegistry and ToolExecutor.
- ToolCall and ToolResult DTOs.
- ToolMappers.
- Calculator tool.
- Tavily web search tool.
- Tavily web extraction tool.
- Local Markdown document generation.
- Generic autonomous Agent Loop.
- Multiple and dependent tool calling.
- Application-managed execution context.
- Original response item and encrypted reasoning replay.
- Maximum iteration termination.
- Tool and agent exception handling.
- Accumulated token usage.
- Iteration and tool execution metrics.
- AgentResponse DTO.
- Manual and automated validation.

### Studied / Reference

- AI agents vs. predefined workflows.
- Function calling and strict JSON Schemas.
- Abstract base classes and structural typing.
- Independent and dependent tool execution.
- Stateless model communication.
- Provider-managed response chaining.
- Tools with side effects.
- Context growth and resource consumption.
- Agent orchestration and termination.
- Recoverable tool failures.
- Execution budgets and observability.

### Current Limitations

The application is a functional autonomous research assistant, but its reliability mechanisms are intentionally limited.

The current implementation does not include:

- A global token budget.
- A maximum total tool execution budget.
- An overall execution deadline.
- Repeated tool call detection.
- Advanced retry or recovery policies.
- Parallel tool execution.
- Context pruning or summarization.
- Persistent agent state.
- Conversation memory across runs.
- Detailed execution traces.
- Tool permission or approval workflows.
- Formal research quality evaluation.
- Automated citation verification.
- Persistent document metadata or download endpoints.
- LangGraph-based orchestration.
- Multi-agent coordination.

These limitations define the problems that subsequent phases will address.

### Main Learning Outcome

Phase 1.1 moves the project beyond conventional LLM integration into autonomous tool-based execution.

The application can expose external capabilities to a model, validate its requested actions, execute them through a controlled infrastructure and return the results for further decision-making.

The most important outcome is not the individual tools themselves, but understanding the execution mechanism connecting the model, tools, context and application.

By implementing this architecture directly in Python, the project establishes the conceptual and technical foundations necessary to understand more advanced agent frameworks.

### Next Phase — 1.2: Agent Loop & Reliability

The basic autonomous execution mechanism is already functional.

Phase 1.2 will concentrate on making that execution more predictable, observable and resource-efficient.

Its scope will be informed by the actual problems encountered during Phase 1.1, particularly growing context, multiple tool executions per invocation, incomplete model generation and total execution consumption.

Rather than replacing the existing agent, the next phase will progressively strengthen its orchestration and reliability mechanisms.
