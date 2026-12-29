from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.Base import Base

if TYPE_CHECKING:
    from app.models.Artifact import Artifact
    from app.models.ExecutionStep import ExecutionStep
    from app.models.Session import Session


"""
Store one agent run and associate it with its research session.
Persist the original request, final response, research summary, and termination details.
Keep run-level usage, timing, and tool counts alongside the ordered steps and artifacts.
"""
class AgentExecution(Base):
    
    __tablename__ = "agent_executions"

    id: Mapped[UUID] = mapped_column(Uuid,primary_key=True,default=uuid4)

    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)

    request_message: Mapped[str] = mapped_column(Text, nullable=False)

    final_response: Mapped[str | None] = mapped_column(Text, nullable=True)

    model: Mapped[str] = mapped_column(String(100), nullable=False)

    status: Mapped[str] = mapped_column(String(50), nullable=False)

    termination_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)

    iterations: Mapped[int] = mapped_column(Integer, default=0)

    context_compressions: Mapped[int] = mapped_column(Integer, default=0)

    tool_calls_count: Mapped[int] = mapped_column(Integer, default=0)

    token_usage: Mapped[dict[str, Any]] = mapped_column(JSONB,default=dict)

    execution_times: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    tool_execution_count: Mapped[dict[str, int]] = mapped_column(JSONB,default=dict)

    research_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    total_execution_time: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped["Session"] = relationship(back_populates="executions", lazy="raise")

    steps: Mapped[list["ExecutionStep"]] = relationship(back_populates="execution", lazy="raise", order_by="ExecutionStep.sequence", cascade="save-update, merge, delete, delete-orphan", passive_deletes=True)

    artifacts: Mapped[list["Artifact"]] = relationship(back_populates="execution", lazy="raise", cascade="save-update, merge, delete, delete-orphan", passive_deletes=True)