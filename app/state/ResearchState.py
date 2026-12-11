from openai.types.responses import ResponseInputParam
from pydantic import BaseModel, Field

"""
Keep the request and research context for one agent run.

- request_message: Original user request.
- summary: Research summary, initially empty.
- iteration_items: Complete items for the last iteration.
- unsummarized_items: Items that have not been summarized.
- execution_history: Reserved for the complete research history.
- generated_document_ids: Reserved for references to generated documents.
"""
class ResearchState(BaseModel):

    request_message: str
    summary: str = ""
    recent_iterations: list[ResponseInputParam] = Field(
        default_factory=list
    )

    unsummarized_items: ResponseInputParam = Field(
        default_factory=list
    )

    execution_history: ResponseInputParam = Field(
        default_factory=list
    )

    generated_document_ids: list[str] = Field(
        default_factory=list
    )

    """
    Register a completed research iteration while preserving
    the previous iteration for future summarization.
    """
    def register_iteration(self, items: ResponseInputParam, recent_iterations_to_preserve: int) -> None:

        self.unsummarized_items.extend(self.iteration_items)

        self.execution_history.extend(items)

        while len(self.recent_iterations) > recent_iterations_to_preserve:

            oldest_iteration = self.recent_iterations.pop(0)

            self.unsummarized_items.extend(oldest_iteration)

    """
    Build the context to send to the LLM
    """
    def build_context(self) -> ResponseInputParam:

        context: ResponseInputParam = [
            {
                "role": "user",
                "content": self.request_message,
            }
        ]

        if self.summary:

            context.append({
                "role": "assistant",
                "content": (
                    f"Previous research summary:\n{self.summary}"
                ),
            })

        context.extend(self.unsummarized_items)

        for iteration_items in self.recent_iterations:

            context.extend(iteration_items)

        return context
