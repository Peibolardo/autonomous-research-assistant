import asyncio
import logging
from collections.abc import AsyncGenerator
from uuid import UUID

from anyio import CancelScope

from app.agents.Agent import Agent
from app.config.ModelConfig import ModelConfig
from app.dto.agents.AgentRequest import AgentRequest
from app.dto.agents.AgentResponse import AgentResponse
from app.dto.events.ExecutionEvent import (
    ArtifactCreatedEvent,
    DoneEvent,
    ErrorEvent,
    ExecutionEvent,
    FinishedOperationEvent,
)
from app.dto.persistence.ArtifactDTO import ArtifactDTO
from app.dto.persistence.ExecutionStepDTO import ExecutionStepDTO
from app.dto.persistence.SessionDTO import SessionDTO
from app.enums.AgentStatus import AgentStatus
from app.enums.AgentTerminationReason import AgentTerminationReason
from app.enums.ExecutionStatus import ExecutionStatus
from app.exceptions.custom_exceptions.AgentExceptions import (
    AgentError,
    AgentExecutionError,
    AgentIterationLimitError,
    AgentTimeoutError,
    AgentTokenLimitError,
    AgentToolCallLimitError,
)
from app.exceptions.custom_exceptions.LLMExceptions import LLMError
from app.exceptions.custom_exceptions.PersistenceExceptions import (
    ArtifactFileNotFoundError,
    ExecutionStateError,
)
from app.infraestructure.PublisherService import PublisherService
from app.infraestructure.SessionOperationManager import SessionOperationManager
from app.mappers.PersistenceMappers import PersistenceMappers
from app.services.AgentExecutionService import AgentExecutionService
from app.services.ArtifactService import ArtifactService
from app.services.SessionService import SessionService
from app.tools.ToolRegistry import ToolRegistry


class AgentService:

    logger = logging.getLogger(__name__)

    """
    Keep the persistence services, model configuration, agent, session memory,
    and shared tool registry.
    """
    def __init__(
            self,
            session_service: SessionService,
            execution_service: AgentExecutionService,
            operation_manager: SessionOperationManager,
            config: ModelConfig,
            agent: Agent,
            tool_registry: ToolRegistry,
            *,
            artifact_service: ArtifactService,
            session_memory_service: SessionService,
        ) -> None:

            self.config = config

            self.session_service = session_service
            self.execution_service = execution_service
            self.operation_manager = operation_manager

            self.agent = agent
            self.artifact_service = artifact_service
            self.session_memory_service = session_memory_service

            self.tool_registry = tool_registry


    """
    Stream events, commit the outcome, and queue its memory update before sending Done.
    """
    async def execute_session(self, request: AgentRequest) -> AsyncGenerator[ExecutionEvent, None]:
        
        session_id = request.session_id

        if session_id is None:
            session = await self._resolve_session(request)
            session_id = session.id

        async with self.operation_manager.operation(session_id):

            session = await self.session_service.get_session(session_id)

            session_summary = session.summary
            artifact_context = await self.build_artifact_context(session_id)

            # Commit the execution before the agent starts.
            execution_id = await self.execution_service.start_execution(
                session_id, request.message, self.config.model,
            )

            # Copy the shared registry so discovered tools stay local to this run.
            initialized_tool_registry= self.tool_registry.copy()

            steps: list[ExecutionStepDTO] = []
            artifacts: list[ArtifactDTO] = []

            # Each execution owns its event queue and closes it when the agent stops.
            publisher = PublisherService()

            # Send the execution identifiers first.
            await publisher.publish_metadata_event(session_id, execution_id)

            async def run_agent() -> AgentResponse:
                try:
                    return await self.agent.run(
                        message=request.message,
                        execution_id=execution_id,
                        publisher=publisher,
                        session_summary=session_summary,
                        artifact_context=artifact_context,
                        tool_registry=initialized_tool_registry
                    )
                finally:
                    await publisher.close()

            agent_task = asyncio.create_task(run_agent())

            finalized = False
            termination_reason: AgentTerminationReason | None = None
            terminal_event: DoneEvent | ErrorEvent

            try:
                async for event in publisher.subscribe():

                    if isinstance(event, FinishedOperationEvent):
                        steps.append(PersistenceMappers.from_step_event(event))

                    elif isinstance(event, ArtifactCreatedEvent):
                        artifacts.append(event.artifact)

                    yield event

                response = await agent_task

                if response.status not in (AgentStatus.COMPLETED, AgentStatus.PARTIAL):
                    termination_reason = response.termination_reason
                    raise ExecutionStateError("Agent returned an unexpected terminal status.")

                await self.execution_service.finalize_execution(
                    execution_id=execution_id,
                    response=response,
                    steps=steps,
                    artifacts=artifacts,
                    context_compressions=response.context_compressions,
                    tool_calls_count=response.tool_calls_count,
                    research_summary=response.research_summary,
                )

                finalized = True

                self.session_memory_service.schedule_summarization(session_id, request.message, response, artifacts)

                terminal_event = DoneEvent(
                    execution_id=execution_id,
                    status=(
                        ExecutionStatus.COMPLETED
                        if response.status is AgentStatus.COMPLETED
                        else ExecutionStatus.PARTIAL
                    ),
                    response=response,
                )

            except (asyncio.CancelledError, GeneratorExit):
                termination_reason = AgentTerminationReason.CANCELLED
                raise

            except Exception as exc:
                termination_reason = termination_reason or self._failure_reason(exc)
                self.logger.exception("Agent stream failed | execution_id=%s", execution_id)
                terminal_event = ErrorEvent(
                    execution_id=execution_id,
                    termination_reason=termination_reason,
                    error=(
                        str(exc) if isinstance(exc, (AgentError, LLMError))
                        else "Agent execution failed."
                    ),
                )

            finally:
                # Starlette cancels the request scope on disconnect. Let producer and DB cleanup finish.
                with CancelScope(shield=True):
                    if not agent_task.done():
                        agent_task.cancel()

                    await asyncio.gather(agent_task, return_exceptions=True)

                    if not finalized:
                        try:
                            await self.execution_service.fail_execution(
                                execution_id=execution_id, termination_reason=termination_reason,
                            )
                        except ExecutionStateError:
                            # The terminal transaction may already have committed during cancellation.
                            pass
                        except Exception:
                            self.logger.exception(
                                "Unable to persist failed execution | execution_id=%s",
                                execution_id,
                            )

            self.logger.info(
                "Emitting terminal event | execution_id=%s | event=%s",
                execution_id,
                type(terminal_event).__name__,
            )
            
        yield terminal_event


    """
    Classify known execution failures for persistence and the terminal stream event.
    """
    @staticmethod
    def _failure_reason(exc: Exception) -> AgentTerminationReason | None:
        if isinstance(exc, AgentTimeoutError):
            return AgentTerminationReason.TIMEOUT
        if isinstance(exc, AgentTokenLimitError):
            return AgentTerminationReason.TOKEN_LIMIT
        if isinstance(exc, AgentToolCallLimitError):
            return AgentTerminationReason.TOOL_CALL_LIMIT
        if isinstance(exc, AgentIterationLimitError):
            return AgentTerminationReason.ITERATION_LIMIT
        if isinstance(exc, (AgentExecutionError, LLMError)):
            return AgentTerminationReason.LLM_FAILURE

        return None


    """
    Resolve the requested session or create one using the message as its title.
    """
    async def _resolve_session(self, request: AgentRequest) -> SessionDTO:

        return await self.session_service.resolve_session(
            request.session_id, title=request.message[:255],
        )

    """
    Read recent session documents that fit within the agent's artifact context budget.
    """
    async def build_artifact_context(self, session_id: UUID) -> str | None:
        
        artifacts = await self.artifact_service.get_recent_artifacts_by_session_id(
            session_id, self.agent.agent_config.max_recent_artifacts,
        )

        remaining_tokens = self.agent.agent_config.artifact_context_token_budget

        context: list[str] = []

        for artifact in artifacts:

            if remaining_tokens <= 0:
                break

            try:
                content = await self.artifact_service.read_artifact_content(artifact)
            except (ArtifactFileNotFoundError, OSError, UnicodeError):
                self.logger.warning(
                    "Skipping unreadable agent artifact | session_id=%s", session_id,
                )
                continue

            document_context = (
                f"Document: {artifact.filename}\n"
                f"{content}"
            )

            token_count = self.agent.token_estimator.count_tokens(
                document_context
            )

            if token_count > remaining_tokens:
                continue

            context.append(document_context)

            remaining_tokens -= token_count

        return "\n\n".join(context) if context else None