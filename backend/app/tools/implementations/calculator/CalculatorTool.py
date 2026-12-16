from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.calculator.CalculatorParameters import CalculatorParameters
from app.tools.implementations.calculator.ExpressionEvaluator import ExpressionEvaluator

"""
Evaluate bounded arithmetic and return the numeric result as text.
"""
class CalculatorTool(BaseTool[CalculatorParameters]):
    name = "calculator"

    description = (
        "Evaluate mathematical expressions and return a numerical result. "
        "Use this tool for precise calculations, percentages, ratios, "
        "growth rates, and scientific computations. "
        "Supports arithmetic operators, exponentiation using **, "
        "modulo, floor division, parentheses, and the functions "
        "sqrt, abs, log, log10, exp, sin, cos, and tan. "
        "Supports the constants pi and e. "
        "Trigonometric functions use radians."
    )

    parameters = CalculatorParameters

    supports_concurrency = True

    # BaseTool defines the shared tool_type and strict class variables.
    def __init__(self) -> None:
        self.evaluator = ExpressionEvaluator()

    async def execute(self, arguments: CalculatorParameters) -> str:
        try:
            result = self.evaluator.evaluate(arguments.expression)
            return str(result)

        except (ValueError, ArithmeticError) as exc:
            raise ToolExecutionError(str(exc)) from exc
