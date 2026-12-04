from app.tools.parameters.ToolParameters import ToolParameters
from pydantic import Field

# Example search parameters with a required query and a result limit from 1 to 10.
class ExampleToolParameter(ToolParameters):

    query: str = Field(
        description="Search query"
    )

    max_results: int = Field(
        description="Maximum number of search results",
        ge=1,
        le=10,
    )