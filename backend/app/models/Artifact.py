
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.Base import Base

if TYPE_CHECKING:
    from app.models.AgentExecution import AgentExecution


"""
Record a file produced by an agent execution.
Store its filename, storage path, and artifact type so the file can be located later.
"""
class Artifact(Base):
    
    __tablename__ = "artifacts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)

    execution_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False, index=True)

    filename: Mapped[str] = mapped_column(String(255), nullable=False)

    file_path: Mapped[str] = mapped_column(Text, nullable=False)

    artifact_type: Mapped[str] = mapped_column(String(50), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),)

    execution: Mapped["AgentExecution"] = relationship(back_populates="artifacts", lazy="raise")