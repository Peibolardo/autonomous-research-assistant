# Base exception for tool architecture errors.
class ToolError(Exception):
    pass


class ToolNotFoundError(ToolError):
    public_message = "Tool is not registered"


class ToolAlreadyRegisteredError(ToolError):
    pass


class ToolValidationError(ToolError):
    public_message = "Invalid tool arguments"


class ToolExecutionError(ToolError):
    public_message = "Tool execution failed"
