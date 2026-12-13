import logging
from collections.abc import AsyncIterator
from uuid import UUID

from app.agents.Agent import Agent
from app.config.ModelConfig import ModelConfig
from app.dto.agents.AgentRequest import AgentRequest
from app.dto.events.ExecutionEvent import ExecutionEvent, MetadataEvent
from app.infraestructure.SerializeService import SerializeService
from app.services.AgentExecutionService import AgentExecutionService
from app.services.SessionService import SessionService


class AgentService:

    logger = logging.getLogger(__name__)

    def __init__(
            self,
            session_service: SessionService,
            execution_service: AgentExecutionService,
            serialize_service: SerializeService,
            config: ModelConfig,
            agent: Agent
        ) -> None:
            
            self.config = config

            self.session_service = session_service
            self.execution_service = execution_service
            self.serialize_service = serialize_service

            self.agent = agent


    async def executeSession(self, request: AgentRequest) -> AsyncIterator[ExecutionEvent]:

        # Check if session_id exists if not create one 
        session_id = await self._resolve_session(request)

        # Create an execution for this call
        execution_id = await self.execution_service.start_execution(session_id, request.message, self.config.model)

        # Yield the metadata event to the front
        yield self._create_metadata_event(session_id, execution_id)

        async for event in self.agent.run(request.message):

            yield self.serialize_service.serialize_event(event)



    async def _resolve_session(self, request: AgentRequest) -> UUID:

        if request.session_id is not None:
            session = await self.session_service.get_session(
                request.session_id
            )
        else:
            session = await self.session_service.create_session(
                title=request.message[:255]
            )

        return session.id

    @staticmethod
    def _create_metadata_event(session_id: UUID, execution_id: UUID) -> MetadataEvent:

        return MetadataEvent(
            session_id=session_id,
            execution_id=execution_id,
        )
