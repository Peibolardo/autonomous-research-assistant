from app.tools import BaseTool
from app.exceptions.ToolsExceptions import ToolAlreadyRegisteredError, ToolNotFoundError

# Store tool instances by the names used to look them up.
class ToolRegistry:

    # Start with an empty registry.
    def __init__(self):
        self.tools = {}

    # Register the tool under the supplied name, replacing any previous entry.
    def register_tool(self, name: str, tool: BaseTool):

        if tool.name in self.tools:
            raise ToolAlreadyRegisteredError(
                f"Tool '{tool.name}' is already registered"
            )

        self.tools[name] = tool

    # Look up a registered tool by name. A missing name returns None.
    def get_tool(self, name: str) -> BaseTool:

        if name not in self.tools:
            raise ToolNotFoundError(
                f"Tool '{name}' is not registered"
            )

        return self.tools.get(name)

    # Build a dictionary of tool definitions keyed by their registered names.
    def get_definitions(self):
        return {name: tool.get_definition() for name, tool in self.tools.items()}