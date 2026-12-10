from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field


class ResearchState(BaseModel):

    request_message: str 
    summary: str
    input_items: ResponseInputParam = Field(
            default_factory=list
        )
    execution_history: str
    generated_document: str