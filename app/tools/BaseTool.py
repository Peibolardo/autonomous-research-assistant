from abc import ABC, abstractmethod
from typing import ClassVar, Literal

from openai.types.responses import FunctionToolParam

from app.tools.parameters.ToolParameters import ToolParameters

'''
Base class for application tools. Each subclass supplies its name, description,
parameter model, and execution logic.
'''
class BaseTool[ParametersT: ToolParameters](ABC):
    tool_type: ClassVar[Literal["function"]] = "function"
    name: ClassVar[str]
    description: ClassVar[str]
    parameters: type[ParametersT]
    strict: ClassVar[bool] = True

    '''
    Run the tool with the supplied, validated arguments and return text.
    '''
    @abstractmethod
    async def execute(self, arguments: ParametersT) -> str:
        pass

    '''
    Build the function definition to send to the model. The parameters field
    contains the JSON Schema generated from the tool's Pydantic parameter model.
    '''
    def get_definition(self) -> FunctionToolParam:
        return {
            "type": self.tool_type,
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters.model_json_schema(),
            "strict": self.strict,
        }
