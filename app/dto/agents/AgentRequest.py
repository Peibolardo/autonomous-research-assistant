from pydantic import BaseModel, Field

"""
DTO class to communicate from thje API to the LLMClient. It contains a single field:
- message: A string representing the message to be sent to the LLM (Language Model).
"""
class AgentRequest(BaseModel):
    message: str = Field(min_length=1)
