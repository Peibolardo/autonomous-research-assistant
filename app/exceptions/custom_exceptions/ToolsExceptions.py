'''
Base exception for errors raised by the tool registry or during tool execution.
'''
class ToolError(Exception):
    pass


'''
Raised when a requested tool name is missing from the registry.
'''
class ToolNotFoundError(ToolError):
    public_message = "Tool is not registered"


'''
Raised when registering a tool under a name already in use.
'''
class ToolAlreadyRegisteredError(ToolError):
    pass


'''
Raised when the arguments fail validation against the tool's parameter model.
'''
class ToolValidationError(ToolError):
    public_message = "Invalid tool arguments"


'''
Raised for an expected failure while running a tool. The executor uses the
public message in the failed result.
'''
class ToolExecutionError(ToolError):
    public_message = "Tool execution failed"
