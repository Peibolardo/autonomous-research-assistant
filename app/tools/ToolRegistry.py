from typing import Any

from openai.types.responses import FunctionToolParam

from app.exceptions.ToolsExceptions import ToolAlreadyRegisteredError, ToolNotFoundError
from app.tools.BaseTool import BaseTool

type RegisteredTool = BaseTool[Any]


# Store tool instances by the names used to look them up.
class ToolRegistry:
    # Start with an empty registry.
    def __init__(self) -> None:
        self.tools: dict[str, RegisteredTool] = {}

    # Register the tool under its declared name and reject duplicate entries.
    def register_tool(self, name: str, tool: RegisteredTool) -> None:
        if name != tool.name:
            raise ValueError("Registration name must match the tool's declared name")
        if name in self.tools:
            raise ToolAlreadyRegisteredError(f"Tool '{name}' is already registered")

        self.tools[name] = tool

    # Look up a registered tool by name and raise ToolNotFoundError if it is missing.
    def get_tool(self, name: str) -> RegisteredTool:
        if name not in self.tools:
            raise ToolNotFoundError(f"Tool '{name}' is not registered")

        return self.tools[name]

    # Build a dictionary of tool definitions keyed by their registered names.
    def get_definitions(self) -> dict[str, FunctionToolParam]:
        return {name: tool.get_definition() for name, tool in self.tools.items()}
