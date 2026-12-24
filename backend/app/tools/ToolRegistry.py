from typing import Any

from openai.types.responses import FunctionToolParam

from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolAlreadyRegisteredError,
    ToolNotFoundError,
)
from app.tools.base.BaseTool import BaseTool

# Registered tools can use any parameter model.
type RegisteredTool = BaseTool[Any]


"""
Keep the tool instances available for execution and provide their function
definitions for model requests.
"""
class ToolRegistry:
    """
    Initialize the registry with no tools. The application registers tools
    during startup.
    """
    def __init__(self) -> None:
        self.tools: dict[str, RegisteredTool] = {}

    """
    Register a tool under its declared name. Validate its definition before
    registration and raise ToolAlreadyRegisteredError for duplicate names.
    """
    def register_tool(self, tool: RegisteredTool) -> None:
        name = tool.name

        if name in self.tools:
            raise ToolAlreadyRegisteredError(f"Tool '{name}' is already registered")

        tool.get_definition()

        self.tools[name] = tool

    """
    Return the tool registered under the requested name. Raise ToolNotFoundError
    when the registry has no matching tool.
    """
    def get_tool(self, name: str) -> RegisteredTool:
        if name not in self.tools:
            raise ToolNotFoundError(f"Tool '{name}' is not registered")

        return self.tools[name]

    """
    Return the OpenAI function tool definitions in registration order.
    """
    def get_definitions(self) -> list[FunctionToolParam]:
        return [tool.get_definition() for tool in self.tools.values()]

    """
    Creates a copy of the ToolRegistry
    """
    def copy(self) -> "ToolRegistry":

        registry = ToolRegistry()
        registry.tools = self.tools.copy()

        return registry
