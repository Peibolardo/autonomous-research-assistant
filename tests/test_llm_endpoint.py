from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from openai.types.responses import Response


def test_agent_returns_generated_response(
    agent_client: TestClient, create_response: AsyncMock, completed_response: Response
) -> None:
    create_response.return_value = completed_response

    response = agent_client.post("/agent/run", json={"message": "Summarize this."})

    assert response.status_code == 200
    assert response.json() == {
        "id": "resp_test",
        "model": "gpt-6-luna",
        "status": "completed",
        "content": "Test answer",
        "usage": {
            "input_tokens": 20,
            "output_tokens": 12,
            "total_tokens": 32,
            "reasoning_tokens": 4,
            "cached_tokens": 8,
        },
        "incomplete_reason": None,
    }
    create_response.assert_awaited_once_with(
        model="gpt-6-luna",
        instructions="Summarize the findings.",
        input=[{"role": "user", "content": "Summarize this."}],
        max_output_tokens=256,
        reasoning={"effort": "low"},
        store=False,
        include=["reasoning.encrypted_content"],
    )
