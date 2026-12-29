from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.core.dependencies import get_agent_execution_service, get_session_service
from app.dto.persistence.AgentExecutionDTO import AgentExecutionDTO
from app.dto.persistence.SessionDTO import SessionDTO
from app.dto.persistence.SessionUpdateDTO import SessionUpdate
from app.services.AgentExecutionService import AgentExecutionService
from app.services.SessionService import SessionService

router = APIRouter(prefix="/sessions", tags=["Sessions"])


"""
List session metadata in descending activity order.
"""
@router.get("", response_model=list[SessionDTO])
async def list_sessions(
    service: Annotated[SessionService, Depends(get_session_service)],
) -> list[SessionDTO]:
    return await service.get_sessions()


"""
Return the metadata for one research session.
"""
@router.get("/{session_id}", response_model=SessionDTO)
async def get_session(
    session_id: UUID,
    service: Annotated[SessionService, Depends(get_session_service)],
) -> SessionDTO:
    return await service.get_session(session_id)


"""
List the session's executions from newest to oldest.
"""
@router.get("/{session_id}/executions", response_model=list[AgentExecutionDTO])
async def list_session_executions(
    session_id: UUID,
    service: Annotated[AgentExecutionService, Depends(get_agent_execution_service)],
) -> list[AgentExecutionDTO]:
    return await service.get_session_executions(session_id)


"""
Rename the requested research session and return the updated metadata.
"""
@router.patch("/{session_id}", response_model=SessionDTO)
async def update_session(
    session_id: UUID,
    request: SessionUpdate,
    service: Annotated[SessionService, Depends(get_session_service)]
) -> SessionDTO:

    return await service.update_session(session_id, request)

"""
Delete the requested session and return an empty response after cleanup.
"""
@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: UUID,
    service: Annotated[SessionService, Depends(get_session_service)],
) -> Response:
    await service.delete_session(session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
