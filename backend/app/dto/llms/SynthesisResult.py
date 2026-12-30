from typing import Literal

from pydantic import BaseModel, ConfigDict

"""
Represent the final synthesis as a direct response or a standalone document.
A direct response has a null title. Content is Markdown in either case.
"""
class SynthesisResult(BaseModel):

    # Disallow additional properties for strict structured output.
    model_config = ConfigDict(extra="forbid")

    deliverable_type: Literal["response", "document"]

    title: str | None

    content: str

    summary: str | None