from pydantic import BaseModel, ConfigDict

# Base model for tool arguments. Require the declared types and reject extra fields.
class ToolParameters(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )