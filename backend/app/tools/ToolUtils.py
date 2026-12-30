import json
from typing import Any
from uuid import uuid4

from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.exceptions.custom_exceptions.ToolsExceptions import ToolExecutionError
from app.infraestructure.TokenEstimator import TokenEstimator
from app.tools.implementations.document_generator.DocumentGeneratorParameters import (
    DocumentGeneratorParameters,
)
from app.tools.implementations.document_generator.DocumentGeneratorTool import DocumentGeneratorTool

"""
Build tool calls and rejection results, normalize call fingerprints, and truncate tool output.
"""
class ToolUtils:

    """
    Return a failed ToolResult for a blocked repeat, preserving the original call ID.
    """
    @staticmethod
    def build_repetition_result(tool_call: ToolCall) -> ToolResult:
        return ToolResult(
            call_id=tool_call.call_id,
            name=tool_call.name,
            success=False,
            output=None,
            error=(
                "Identical tool call repetition limit reached. "
                "Use previously gathered information or "
                "request a different operation."
            ),
        )

    """
    Fingerprint a call by tool name and normalized JSON arguments. Use the raw
    arguments if they cannot be parsed as JSON.
    """
    @staticmethod
    def get_tool_fingerprint(tool_call: ToolCall) -> str:

        try:
            arguments = json.loads(tool_call.arguments)
            normalized_arguments = json.dumps(
                arguments,
                sort_keys=True,
                separators=(",", ":"),
            )
        except json.JSONDecodeError:
            normalized_arguments = tool_call.arguments

        return f"{tool_call.name}:{normalized_arguments}"

    """
    Return a failed ToolResult when a call exceeds the iteration's tool allowance.
    """
    @staticmethod
    def build_rejected_result(tool_call: ToolCall) -> ToolResult:
        return ToolResult(
            call_id=tool_call.call_id,
            name=tool_call.name,
            success=False,
            output=None,
            error=(
                "Tool call rejected because the available tool-call limit "
                "for this iteration has been reached. Prioritize remaining "
                "research operations within the supplied execution constraints."
            ),
        )

    """
    Shorten tool text and preserve JSON metadata when the content field can be reduced.
    """
    @staticmethod
    def truncate_tool_output(result: str, max_tool_output_tokens: int, estimator: TokenEstimator) -> str:

        try:
            parsed_result = json.loads(result)

        except json.JSONDecodeError:
            # Plain-text output.
            return estimator.tokenize_and_truncate_result(max_tool_output_tokens, result)

        if isinstance(parsed_result, dict):

            sources = parsed_result.get("results")

            if (isinstance(sources, list) and all(isinstance(source, dict) and isinstance(source.get("snippet"), str) for source in sources)):

                return ToolUtils.truncate_search_results(parsed_result, max_tool_output_tokens,estimator,)

            content = parsed_result.get("content")

            if isinstance(content, str):

                # Reserve tokens for the JSON wrapper before shortening its content.
                parsed_result["content"] = ""

                metadata_tokens = estimator.count_tokens(json.dumps(parsed_result, ensure_ascii=False))

                available_content_tokens = max(0, max_tool_output_tokens - metadata_tokens)

                while True:

                    # Shorten only the content field so the JSON metadata is preserved.
                    parsed_result["content"] = estimator.tokenize_and_truncate_result(available_content_tokens, content)

                    serialized_result = json.dumps(parsed_result, ensure_ascii=False)

                    output_tokens = estimator.count_tokens(serialized_result)

                    if output_tokens <= max_tool_output_tokens:
                        return serialized_result

                    if available_content_tokens == 0:
                        break

                    # JSON escaping can increase the token count after serialization.
                    excess_tokens = output_tokens - max_tool_output_tokens

                    available_content_tokens = max(0, available_content_tokens - excess_tokens)

        raise ToolExecutionError("Tool output cannot be safely truncated within the token limit.")

    """
    Shorten search result snippets while preserving source titles,
    URLs and the original ranking whenever possible.
    """
    @staticmethod
    def truncate_search_results(parsed_result: dict[str, Any], max_tokens: int, estimator: TokenEstimator,) -> str:

        sources = parsed_result["results"]

        while True:

            serialized = json.dumps(parsed_result, ensure_ascii=False)
            output_tokens = estimator.count_tokens(serialized)

            if output_tokens <= max_tokens:
                return serialized

            if not sources:
                break

            # Reduce the lowest-ranked source first.
            source = sources[-1]
            snippet = source["snippet"]

            if snippet:

                excess_tokens = output_tokens - max_tokens

                available_tokens = max(
                    0,
                    estimator.count_tokens(snippet) - excess_tokens,
                )

                shortened = estimator.tokenize_and_truncate_result(
                    available_tokens,
                    snippet,
                )

                if shortened != snippet:
                    source["snippet"] = shortened
                    continue

            # Remove the source if reducing its snippet is insufficient.
            sources.pop()

        raise ToolExecutionError(
            "Search output cannot fit within the token limit."
        )

    """
    Validate the title and Markdown against the document tool schema and assign a new call ID.
    """
    @staticmethod
    def build_document_tool_call(title: str, content: str) -> ToolCall:

        arguments = DocumentGeneratorParameters(
            title=title,
            content=content,
        )

        return ToolCall(
            call_id=str(uuid4()),
            name=DocumentGeneratorTool.name,
            arguments=arguments.model_dump_json(),
        )
