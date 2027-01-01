

from backend.app.client.LLMClient import LLMClient
from backend.app.config import AgentConfig, ModelConfig
from backend.app.mcp.client.MCPClient import MCPClient


class BaseAgent:

    def __init__(
            self, 
            llm_client: LLMClient,
            mcp_client: MCPClient,
            config: ModelConfig,
            agent_config: AgentConfig
            ) -> None:

        self.llm_client = llm_client
        self.mcp_client = mcp_client
        self.config = config
        self.agent_config = agent_config

    def run(self):
        pass