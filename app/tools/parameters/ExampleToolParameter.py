from pydantic import Field

from app.tools.parameters.ToolParameters import ToolParameters


'''
Example schema for a search tool. It requires a query and a maximum number
of results between 1 and 10.
'''
class ExampleToolParameter(ToolParameters):
    query: str = Field(description="Search query")
    max_results: int = Field(description="Maximum number of search results", ge=1, le=10)
