import json
import logging
from typing import Any

import tiktoken
from openai.types.responses import FunctionToolParam, ResponseInputParam

"""
Estimate input tokens for the configured model using its tokenizer.
"""
class TokenEstimator:

    FALLBACK_ENCODING = "o200k_base"

    """
    Load the tokenizer for the model, with a fallback for unknown model names.
    """
    def __init__(self, model: str) -> None:

        self.logger = logging.getLogger(__name__)

        try:
            self.encoding = tiktoken.encoding_for_model(model)

        except KeyError:
            self.logger.warning(
                "Tokenizer unavailable for model %s. Using fallback encoding %s.",
                model,
                self.FALLBACK_ENCODING,
            )
            self.encoding = tiktoken.get_encoding(self.FALLBACK_ENCODING)

    """
    Estimate the token count of plain text or JSON-compatible data.
    """
    def count_tokens(self, input_item: str | dict[str, Any] | list[Any]) -> int:

        if not isinstance(input_item, str):

            input_item = json.dumps(
                input_item,
                ensure_ascii=False,
                separators=(",", ":")
            )

        return len(
            self.encoding.encode_ordinary(input_item)
        )

    """
    Estimate the tokens used by the registered tool definitions.
    """
    def estimate_tool_tokens(self, tools: list[FunctionToolParam]) -> int:
        if not tools:
            return 0

        return self.count_tokens(tools)

    """
    Estimate the tokens consumed by the accumulated input items.
    Skip encrypted reasoning content because ciphertext is a poor estimate of reasoning tokens.
    Preserve the original input items for the provider request.
    """
    def estimate_input_items_tokens(
        self,
        input_items: ResponseInputParam,
    ) -> int:

        if not input_items:
            return 0

        filtered_items = [
            {
                key: value
                for key, value in item.items()
                if key != "encrypted_content"
            }
            if item.get("type") == "reasoning"
            else item
            for item in input_items
        ]

        return self.count_tokens(filtered_items)

    """
    Estimate the total input tokens of a complete LLM request.
    """
    def estimate_request_tokens(
        self,
        system_prompt: str,
        input_items: ResponseInputParam,
        tools: list[FunctionToolParam],
    ) -> int:

        instructions_tokens = self.count_tokens(system_prompt)
        input_tokens = self.estimate_input_items_tokens(input_items)
        tool_tokens = self.estimate_tool_tokens(tools)

        return (
            instructions_tokens
            + input_tokens
            + tool_tokens
        )

    """
    Keep the leading tokens of tool output within the supplied limit.
    """
    def tokenize_and_truncate_result(self, max_tool_output_tokens: int, result: str) -> str:

        if max_tool_output_tokens < 0:
            raise ValueError("Token limit cannot be negative.")

        tokenized_result = self.encoding.encode(result)

        if len(tokenized_result) <= max_tool_output_tokens:
            return result

        truncated_tokens = tokenized_result[:max_tool_output_tokens]

        return self.encoding.decode(truncated_tokens)
