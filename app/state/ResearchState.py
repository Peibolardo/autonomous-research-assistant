from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field

"""
Keep the request and research context for one agent run.

- request_message: Original user request.
- summary: Research summary, initially empty.
- input_items: Active model context, including replayed output items and tool results.
- execution_history: Reserved for the complete research history.
- generated_document_ids: Reserved for references to generated documents.
"""
class ResearchState(BaseModel):

    request_message: str
    summary: str = ""
    input_items: ResponseInputParam = Field(
            default_factory=list
        )
    execution_history: ResponseInputParam = Field(
        default_factory=list
    )
    generated_document_ids: list[str] = Field(
        default_factory=list
    )
