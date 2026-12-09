from pydantic import BaseModel


class TimeDistribution(BaseModel):

    llm_execution_time: float = 0.0
    tools_execution_time: float = 0.0
    overhead_execution_time: float = 0.0