from pydantic import Field

from app.tools.base.ToolParameters import ToolParameters

"""
Define the title and complete Markdown report supplied to the document tool.
The report body can include findings, conclusions, and source references.
"""
class DocumentGeneratorParameters(ToolParameters):
    title: str = Field(
        min_length=1,
        max_length=150,
        description="Descriptive title of the research document.",
    )

    content: str = Field(
        min_length=1,
        max_length=100_000,
        description=(
            "Complete research report in Markdown format, "
            "including findings, conclusions and source references."
        ),
    )
