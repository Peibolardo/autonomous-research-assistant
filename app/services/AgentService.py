import asyncio
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from app.agents.Agent import Agent
from app.config.ModelConfig import ModelConfig
from app.dto.agents.AgentRequest import AgentRequest
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.events.ExecutionEvent import DoneEvent, ExecutionEvent, MetadataEvent
from app.enums.AgentStatus import AgentStatus
from app.enums.ExecutionStatus import ExecutionStatus
from app.infraestructure.PublisherService import PublisherService
from app.services.AgentExecutionService import AgentExecutionService
from app.services.SessionService import SessionService


class AgentService:

    logger = logging.getLogger(__name__)

    """
    Keep the persistence services, model configuration, and agent.
    """
    def __init__(
            self,
            session_service: SessionService,
            execution_service: AgentExecutionService,
            config: ModelConfig,
            agent: Agent
        ) -> None:

            self.config = config

            self.session_service = session_service
            self.execution_service = execution_service

            self.agent = agent


    """
    Start a persisted execution and yield its metadata before the agent events.
    """
    async def execute_session(self, request: AgentRequest) -> AsyncIterator[ExecutionEvent]:

        # Resolve the session before creating an execution.
        session_id = await self._resolve_session(request)

        # Commit the execution before the agent starts.
        execution_id = await self.execution_service.start_execution(
            session_id, request.message, self.config.model,
        )

        # Send the execution identifiers first.
        yield self._create_metadata_event(session_id, execution_id)

        # Each execution owns its event queue and closes it when the agent stops.
        publisher = PublisherService()

        async def run_agent() -> AgentResponse:
            try:
                return await self.agent.run(message=request.message, execution_id=execution_id ,publish=publisher)
            finally:
                await publisher.close()

        agent_task = asyncio.create_task(run_agent())

        try:
            async for event in publisher.subscribe():
                yield event

            response = await agent_task
            if response.status in (AgentStatus.COMPLETED, AgentStatus.PARTIAL):
                yield DoneEvent(
                    execution_id=execution_id,
                    status=(
                        ExecutionStatus.COMPLETED
                        if response.status is AgentStatus.COMPLETED
                        else ExecutionStatus.PARTIAL
                    ),
                    response=response,
                )

        finally:
            if not agent_task.done():
                agent_task.cancel()

            await asyncio.gather(agent_task, return_exceptions=True)



    """
    Resolve the requested session or create one using the message as its title.
    """
    async def _resolve_session(self, request: AgentRequest) -> UUID:

        session = await self.session_service.resolve_session(
            request.session_id, title=request.message[:255],
        )

        return session.id

    """
    Identify the session and execution associated with the stream.
    """
    @staticmethod
    def _create_metadata_event(session_id: UUID, execution_id: UUID) -> MetadataEvent:

        return MetadataEvent(
            session_id=session_id,
            execution_id=execution_id,
        )
