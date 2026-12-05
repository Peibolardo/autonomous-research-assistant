from httpx import HTTPError
from tavily import AsyncTavilyClient
from tavily.errors import (
    BadRequestError,
    ForbiddenError,
    InvalidAPIKeyError,
    UsageLimitExceededError,
)
from tavily.errors import TimeoutError as TavilyTimeoutError

from app.exceptions.custom_exceptions.ToolsExceptions import (
    ToolExecutionError,
)
from app.tools.base.BaseTool import BaseTool
from app.tools.implementations.web_fetch.WebFetchParameters import WebFetchParameters
from app.tools.implementations.web_fetch.WebFetchResult import WebFetchResult

'''
Extract the Markdown content of one page through Tavily. Return the source URL,
content, and a flag indicating whether the content was truncated.
'''
class WebFetchTool(BaseTool[WebFetchParameters]):

    name = "web_fetch"

    description = (
        "Retrieve and extract the content of a specific web page "
        "from its URL. "
        "Use this tool to read articles, documentation, reports, "
        "and other sources in greater detail. "
        "Returns the extracted content in Markdown format, "
        "which may be truncated for long pages. "
        "Use web_search first when relevant source URLs are unknown."
    )

    parameters = WebFetchParameters

    MAX_CONTENT_LENGTH = 20_000

    '''
    Keep the shared Tavily client supplied by the application lifespan.
    '''
    def __init__(self, tavily_client: AsyncTavilyClient) -> None:
        super().__init__()
        self.tavily_client = tavily_client

    '''
    Extract one URL as Markdown with Tavily. Convert provider failures and
    unreadable results into ToolExecutionError for the executor to handle.
    Cap the returned text and serialize the result as JSON.
    '''
    async def execute(self, arguments: WebFetchParameters) -> str:

        try:
            response = await self.tavily_client.extract(
                urls=[arguments.url],
                extract_depth="basic",
                format="markdown",
                include_images=False,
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
            raise ToolExecutionError("Web fetch request failed.") from exc

        if not response["results"]:
            raise ToolExecutionError(
                "Unable to extract content from the requested URL."
            )

        result = response["results"][0]
        content = result["raw_content"]

        if not isinstance(content, str) or not content.strip():
            raise ToolExecutionError(
                "The extracted page contains no readable content."
            )

        mapped_result = WebFetchResult(
            url=result["url"],
            content=content[: self.MAX_CONTENT_LENGTH],
            truncated=len(content) > self.MAX_CONTENT_LENGTH,
        )

        return mapped_result.model_dump_json()