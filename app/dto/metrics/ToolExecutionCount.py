from pydantic import BaseModel, Field, computed_field

from app.enums.ToolExecutionStatus import ToolExecutionStatus

"""
Count observed tool outcomes by status for an agent run.
"""
class ToolExecutionCount(BaseModel):

    successful_tools: int = Field( default = 0, ge = 0)
    failed_tools: int = Field( default = 0, ge = 0)
    rejected_tools: int = Field( default = 0, ge = 0)
    cancelled_tools: int = Field( default = 0, ge = 0)

    """
    Derive the total from the outcome counters when serializing the response.
    """
    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_tools(self) -> int:

        return (
            self.successful_tools
            + self.failed_tools
            + self.rejected_tools
            + self.cancelled_tools
    )

    """
    Increment the counter for one observed tool outcome.
    """
    def register_outcome(self, status: ToolExecutionStatus) -> None:

            match status:

                case ToolExecutionStatus.COMPLETED:
                    self.successful_tools += 1

                case ToolExecutionStatus.FAILED:
                    self.failed_tools += 1

                case ToolExecutionStatus.REJECTED:
                    self.rejected_tools += 1

                case ToolExecutionStatus.CANCELLED:
                    self.cancelled_tools += 1
