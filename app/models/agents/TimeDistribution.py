from pydantic import BaseModel

"""
Track elapsed model, tool batch, and overhead time in seconds.
"""
class TimeDistribution(BaseModel):

    llm_execution_time: float = 0.0
    tools_execution_time: float = 0.0
    overhead_execution_time: float = 0.0

    # Calculate the run time spent outside model calls and tool batches.
    def calculate_overhead(self, total_time: float) -> None:

        self.overhead_execution_time = max(
            0.0,
            total_time
            - self.tools_execution_time
            - self.llm_execution_time,
        )