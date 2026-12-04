from pydantic import BaseModel, ConfigDict


'''
Define the validation shared by tool parameter models. Require the declared
types and reject fields outside the schema.
'''
class ToolParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
