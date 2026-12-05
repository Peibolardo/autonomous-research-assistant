import json
from typing import Any

from httpx import HTTPError
from tavily import AsyncTavilyClient
from tavily.errors import (
    BadRequestError,
    ForbiddenError,
    InvalidAPIKeyError,
    UsageLimitExceededError,
)
from tavily.errors import (
    TimeoutError as TavilyTimeoutError,
)

from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolExecutionError,
)
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.web_search.WebSearchParameters import WebSearchParameters
from app.tools.implementations.web_search.WebSearchResult import WebSearchResult

'''
Search Tavily for web sources and return the title, URL, and snippet of each
result. The tool reuses the async client owned by the application lifespan.
'''
class WebSearchTool(BaseTool[WebSearchParameters]):

    name = "web_search"

    description = (
        "Search the web to discover relevant external sources "
        "based on a search query. "
        "Use this tool to find up-to-date information, articles, "
        "official documentation, reports, and other relevant sources. "
        "Returns source titles, URLs, and short descriptions. "
        "Does not retrieve the full content of web pages. "
        "Use the web_fetch tool to retrieve the content "
        "of a specific source."
    )

    parameters = WebSearchParameters

    '''
    Keep the Tavily client supplied by the caller.
    '''
    def __init__(self, client: AsyncTavilyClient) -> None:
        super().__init__()
        self.tavily_client = client

    '''
    Request basic search results for the validated query and result limit.
    Return the original query and mapped results as JSON text. Translate
    provider and transport errors into ToolExecutionError for the executor.
    '''
    async def execute(self, arguments: WebSearchParameters) -> str:

        try:
            response = await self.tavily_client.search(
                query=arguments.query,
                max_results=arguments.max_results,
                search_depth="basic",
                include_answer=False,
                include_raw_content=False,
                timeout=30,
            )

        except (
            BadRequestError,
            ForbiddenError,
            InvalidAPIKeyError,
            UsageLimitExceededError,
            TavilyTimeoutError,
            HTTPError,
        ) as exc:
            raise ToolExecutionError(
                "Web search request failed."
            ) from exc

        results = self.map_results(response)

        result = {
            "query": arguments.query,
            "results": [
                item.model_dump(mode="json")
                for item in results
            ],
        }

        return json.dumps(result, ensure_ascii=False)

    '''
    Convert Tavily result items to the tool's output schema. Use each item's
    content field as the snippet and preserve the provider's result order.
    '''
    def map_results(
        self,
        response: dict[str, Any],
    ) -> list[WebSearchResult]:

        return [
            WebSearchResult(
                title=result["title"],
                url=result["url"],
                snippet=result["content"],
            )
            for result in response["results"]
        ]