from pydantic_settings import BaseSettings

"""
Configure evaluation budgets and acceptance criteria.

- max_evaluation_token_budget: Maximum output tokens for one evaluation call.
- source_evidence_token_budget: Maximum tokens contributed by source evidence.
- max_input_tokens: Preferred limit for the evaluation input.
- max_allowed_input_tokens: Hard limit for required evaluation input.
- acceptance_threshold: Minimum score required to accept the report.
- max_evaluations: Maximum evaluation attempts for a run.
"""
class EvaluationConfig(BaseSettings):

    max_evaluation_token_budget: int = 1500
    source_evidence_token_budget: int = 3000

    max_input_tokens: int = 12000

    max_allowed_input_tokens: int = 24000

    acceptance_threshold: float = 8.0
    max_evaluations: int = 2