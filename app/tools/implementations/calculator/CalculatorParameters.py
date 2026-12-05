from pydantic import Field

from app.tools.base.ToolParameters import ToolParameters


class CalculatorParameters(ToolParameters):
    expression: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "Mathematical expression using Python arithmetic "
            "syntax and supported mathematical functions."
        ),
    )
