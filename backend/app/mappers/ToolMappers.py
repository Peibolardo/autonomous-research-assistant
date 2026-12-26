import json

from openai.types.responses import ResponseOutputItem
from openai.types.responses.response_input_param import FunctionCallOutput

from app.dto.evaluation.ResearchEvidence import ResearchEvidence
from app.dto.metrics.ToolExecutionMetric import ToolExecutionMetrics
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.ToolExecutionStatus import ToolExecutionStatus
from app.tools.implementations.document_generator.DocumentGeneratorParameters import (
    DocumentGeneratorParameters,
)
from app.tools.implementations.document_generator.DocumentGeneratorResult import (
    DocumentGeneratorResult,
)
from app.tools.implementations.document_generator.DocumentGeneratorTool import (
    DocumentGeneratorTool,
)
from app.tools.implementations.web_fetch.WebFetchResult import WebFetchResult
from app.tools.implementations.web_fetch.WebFetchTool import WebFetchTool
from app.tools.implementations.web_search.WebSearchTool import WebSearchTool

"""
Translate between Responses API tool items and the application's tool DTOs.
"""
class ToolMappers:

    """
    Extract function calls and keep their call IDs and raw JSON arguments.
    """
    @staticmethod
    def map_tool_calls(output_items: list[ResponseOutputItem]) -> list[ToolCall]:

        return [
            ToolCall(
                call_id=item.call_id,
                name=item.name,
                arguments=item.arguments,
            )
            for item in output_items
            if item.type == "function_call"
        ]

    """
    Serialize a tool result into a function_call_output item. Reuse the call ID
    so the model can match the result to the original request. Include the
    truncation flag so it can tell when tool output was shortened. Discovery
    metadata stays in the agent so it can register the remote tools.
    """
    @staticmethod
    def map_tool_result(result: ToolResult) -> FunctionCallOutput:

        return {
            "type": "function_call_output",
            "call_id": result.call_id,
            "output": json.dumps({
                "success": result.success,
                "truncated": result.truncated,
                "output": result.output,
                "error": result.error,
            }),
        }

    """
    Record a tool result with its iteration, outcome, and measured duration.
    """
    @staticmethod
    def map_tool_metrics(result: ToolResult, iteration: int, status: ToolExecutionStatus) -> ToolExecutionMetrics:

        return ToolExecutionMetrics(
            call_id=result.call_id,
            name=result.name,
            iteration=iteration,
            success=result.success,
            status=status,
            execution_time=result.execution_time,
        )

    """
    Recover the saved document ID and original Markdown from a successful tool call.
    """
    @staticmethod
    def map_generated_document(
        tool_call: ToolCall,
        result: ToolResult,
    ) -> tuple[str, str] | None:

        if not result.success or result.output is None:
            return None

        if tool_call.name != DocumentGeneratorTool.name:
            return None

        document = DocumentGeneratorResult.model_validate_json(
            result.output
        )

        arguments = DocumentGeneratorParameters.model_validate_json(
            tool_call.arguments
        )

        return document.document_id, arguments.content


    """
    Convert successful web fetches and search snippets to evidence for evaluation.
    """
    @staticmethod
    def map_research_evidence(
        result: ToolResult,
    ) -> list[ResearchEvidence]:

        if not result.success or result.output is None:
            return []

        if result.name == WebFetchTool.name:

            fetched = WebFetchResult.model_validate_json(result.output)

            return [
                ResearchEvidence(
                    url=fetched.url,
                    content=fetched.content,
                )
            ]

        if result.name == WebSearchTool.name:

            payload = json.loads(result.output)

            return [
                ResearchEvidence(
                    url=item["url"],
                    title=item["title"],
                    content=item["snippet"],
                )
                for item in payload["results"]
            ]

        return []