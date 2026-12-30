import json
from typing import Any

from httpx2 import Response
from openai.types.responses import Response as OpenAIResponse
from openai.types.responses import ResponseOutputMessage

from app.dto.agents.AgentResponse import AgentResponse
from app.dto.llms.SynthesisResult import SynthesisResult
from app.dto.tools.ToolCall import ToolCall
from app.dto.tools.ToolResult import ToolResult
from app.enums.AgentStatus import AgentStatus
from app.infraestructure.PublisherService import PublisherService
from app.state.ExecutionState import ExecutionState
from app.tools.ToolBatchExecutor import ToolBatchExecutor


def stream_events(response: Response) -> list[dict[str, Any]]:
    """Check that the SSE name agrees with the serialized event discriminator."""
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for frame in response.text.strip().split("\n\n"):
        event, data = frame.split("\n", 1)
        payload = json.loads(data.removeprefix("data: "))
        assert event == f"event: {payload['type']}"
        events.append(payload)
    assert events[0]["type"] == "metadata"
    assert all(event["execution_id"] == events[0]["execution_id"] for event in events)
    return events


def synthesis_response(
    response: OpenAIResponse, result: SynthesisResult | None = None,
) -> OpenAIResponse:
    """Return a provider completion containing the structured synthesis payload."""
    result = result or SynthesisResult(
        deliverable_type="response", title=None, content="Test answer", summary=None,
    )
    message = ResponseOutputMessage.model_validate({
        "id": "msg_synthesis", "type": "message", "role": "assistant", "status": "completed",
        "content": [{"type": "output_text", "text": result.model_dump_json(), "annotations": []}],
    })
    return response.model_copy(update={"output": [message]})


def answer(status: AgentStatus = AgentStatus.COMPLETED) -> AgentResponse:
    return AgentResponse.model_validate({
        "id": "test", "model": "test", "status": status, "llm_status": "completed",
        "termination_reason": "natural_completion", "content": "Result", "usage": None,
        "iterations": 1, "tool_execution_count": {}, "execution_times": {},
        "total_execution_time": 0.1, "context_compressions": 2, "tool_calls_count": 1,
        "research_summary": "Saved summary",
    })


def done_payload(response: Response) -> dict[str, Any]:
    events = stream_events(response)
    assert events[-1]["type"] == "done"
    return events[-1]["response"]


def error_payload(response: Response) -> dict[str, Any]:
    events = stream_events(response)
    assert events[-1]["type"] == "error"
    return events[-1]


async def execute_batch(
    executor: ToolBatchExecutor,
    calls: list[ToolCall],
    limit: int,
    publisher: PublisherService | None = None,
) -> list[ToolResult]:
    """Assign operation contexts just as the agent does before admitting a batch."""
    state = ExecutionState(iteration=1)
    contexts = {call.call_id: state.create_operation_context() for call in calls}
    return await executor.execute_batch(
        calls, limit, contexts, publisher or PublisherService(), 4000,
    )
