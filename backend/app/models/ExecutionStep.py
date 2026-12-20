from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.Base import Base

if TYPE_CHECKING:
    from app.models.AgentExecution import AgentExecution


"""
Record one operation within an agent execution.
Use iteration to identify the agent turn and sequence to order steps across the execution.
Store the operation status, optional input, output and token usage, and elapsed time.
"""
class ExecutionStep(Base):
    __tablename__ = "execution_steps"

    __table_args__ = (UniqueConstraint("execution_id", "sequence", name="uq_execution_steps_execution_sequence",),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)

    execution_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False)

    iteration: Mapped[int] = mapped_column(Integer, nullable=False)

    sequence: Mapped[int] = mapped_column(Integer, nullable=False)

    step_type: Mapped[str] = mapped_column(String(50), nullable=False)

    status: Mapped[str] = mapped_column(String(50), nullable=False)

    input_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)

    output_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)

    token_usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)

    execution_time: Mapped[float] = mapped_column(Float, nullable=False)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    execution: Mapped["AgentExecution"] = relationship(back_populates="steps", lazy="raise")