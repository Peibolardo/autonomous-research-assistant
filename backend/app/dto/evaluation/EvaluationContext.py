from pydantic import BaseModel

from app.dto.evaluation.ResearchEvidence import ResearchEvidence

"""
Context built to give to the evaluator
"""
class EvaluationContext(BaseModel):
    request_message: str
    session_summary: str | None = None
    research_summary: str | None = None
    artifact_content: str
    evidence: list[ResearchEvidence]