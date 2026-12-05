from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.calculator.CalculatorParameters import CalculatorParameters
from app.tools.implementations.calculator.ExpressionEvaluator import ExpressionEvaluator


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


    def __init__(self):

        #tool_type and strict are class variables defined in BaseTool
        super().__init__()
        self.name = "Calculator"
        self.description = (
            "Evaluate mathematical expressions and return a numerical result. "
            "Use this tool for precise calculations, percentages, ratios, "
            "growth rates, and scientific computations. "
            "Supports arithmetic operators, exponentiation using **, "
            "modulo, floor division, parentheses, and the functions "
            "sqrt, abs, log, log10, exp, sin, cos, and tan. "
            "Supports the constants pi and e. "
            "Trigonometric functions use radians."
        )
        self.parameters = CalculatorParameters

        self.evaluator = ExpressionEvaluator()

    async def execute(self, arguments: CalculatorParameters) -> str:
        try:

            result = self.evaluator.evaluate(arguments.expression)
            return str(result)

        except (ValueError, ArithmeticError) as exc:
            raise ToolExecutionError(
                str(exc)
            ) from exc