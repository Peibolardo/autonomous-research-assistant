from abc import ABC, abstractmethod
from typing import Literal
from openai.types.responses import FunctionToolParam
from app.tools.parameters.ToolParameters import ToolParameters

'''
Base class for application tools. Each subclass supplies its name, description,
parameter model, and execution logic.
'''
class BaseTool(ABC):

    tool_type: Literal["function"] = "function"
    name: str
    description: str
    parameters: type[ToolParameters]
    strict: bool = True

    '''
    Run the tool with the supplied arguments. Each subclass implements the
    operation and defines the result it returns.
    '''
    @abstractmethod
    async def execute(self, *args, **kwargs):
        pass

    '''
    Build the function definition to send to the model. The parameters field
    contains the JSON Schema generated from the tool's Pydantic parameter model.
    '''
    def get_definition(self) -> FunctionToolParam:
        return {
            "type": self.type,
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters.model_json_schema(),
            "strict": self.strict,
        }