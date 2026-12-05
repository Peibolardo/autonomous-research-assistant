from pydantic import Field

from app.tools.base.ToolParameters import ToolParameters

'''
Validate a search query of 1 to 500 characters and a requested result count
of 1 to 10 before calling Tavily.
'''
class WebSearchParameters(ToolParameters):

    query: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "Search query used to discover relevant web sources."
        ),
    )

    max_results: int = Field(
        ge=1,
        le=10,
        description=(
            "Maximum number of search results to retrieve."
        ),
    )