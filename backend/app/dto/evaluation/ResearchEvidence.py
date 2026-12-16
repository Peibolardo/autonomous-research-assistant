from pydantic import BaseModel


class ResearchEvidence(BaseModel):
    url: str
    title: str | None = None
    content: str