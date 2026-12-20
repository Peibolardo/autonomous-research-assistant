from pydantic import BaseModel, ConfigDict, Field

"""
Describe whether a report passed, its score and feedback, and any missing or unsupported claims.
"""
class EvaluationResult(BaseModel):

    # Reject extra properties so the generated schema can use strict structured output.
    model_config = ConfigDict(extra="forbid")

    passed: bool
    score: float = Field(ge=0, le=10)
    feedback: str

    missing_requirements: list[str]

    unsupported_claims: list[str]