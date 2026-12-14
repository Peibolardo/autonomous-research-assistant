from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.dependencies import get_agent_execution_service
from app.dto.persistence.AgentExecutionDTO import AgentExecutionDTO
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.ExecutionStepDTO import ExecutionStepDTO
from app.services.AgentExecutionService import AgentExecutionService

router = APIRouter(prefix="/executions", tags=["Executions"])


"""
Return execution details and persisted metrics.
"""
@router.get("/{execution_id}", response_model=AgentExecutionDTO)
async def get_execution(
    execution_id: UUID,
    service: Annotated[AgentExecutionService, Depends(get_agent_execution_service)],
) -> AgentExecutionDTO:
    return await service.get_execution(execution_id)


"""
List the execution's operations in logical sequence order.
"""
@router.get("/{execution_id}/steps", response_model=list[ExecutionStepDTO])
async def list_execution_steps(
    execution_id: UUID,
    service: Annotated[AgentExecutionService, Depends(get_agent_execution_service)],
) -> list[ExecutionStepDTO]:
    return await service.get_execution_steps(execution_id)


"""
List artifact metadata linked to this execution.
"""
@router.get("/{execution_id}/artifacts", response_model=list[ArtifactDTO])
async def list_execution_artifacts(
    execution_id: UUID,
    service: Annotated[AgentExecutionService, Depends(get_agent_execution_service)],
) -> list[ArtifactDTO]:
    return await service.get_execution_artifacts(execution_id)
