from http import HTTPStatus

from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError

"""
Report a credential operation failure using a safe message at the tool boundary.
"""
class MCPCredentialError(ToolExecutionError):
    pass


"""
Report an invalid MCP management operation using the standard API error shape.
"""
class MCPManagementError(Exception):
    status_code = HTTPStatus.UNPROCESSABLE_ENTITY


"""
Identify a server name outside the predefined catalog.
"""
class MCPServerNotFoundError(MCPManagementError):
    status_code = HTTPStatus.NOT_FOUND


"""
Report an expected remote failure without including provider details.
"""
class MCPConnectionError(MCPManagementError):
    status_code = HTTPStatus.BAD_GATEWAY


"""
Report an MCP management request that exceeded its connection deadline.
"""
class MCPConnectionTimeoutError(MCPManagementError):
    status_code = HTTPStatus.GATEWAY_TIMEOUT
