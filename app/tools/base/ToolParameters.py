from typing import Any

from pydantic import BaseModel, ConfigDict


'''
Define the validation shared by tool parameter models. Require the declared
types and reject fields outside the schema.
'''
class ToolParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    """
    Generate and validate the parameter JSON Schema.
    """
    @classmethod
    def get_schema(cls) -> dict[str, Any]:
    
        schema = cls.model_json_schema()

        if schema.get("type") != "object":
            raise ValueError(
                f"{cls.__name__}: Root schema must be an object"
            )

        cls._validate_schema(schema)

        return schema

    """
    Recursively validate strict-mode object constraints.
    """
    @classmethod
    def _validate_schema(cls, schema: dict[str, Any]) -> None:
        
        if schema.get("type") == "object":

            properties = schema.get("properties", {})
            required = schema.get("required", [])

            if schema.get("additionalProperties") is not False:
                raise ValueError(
                    f"{cls.__name__}: additionalProperties must be false"
                )

            if set(properties) != set(required):
                raise ValueError(
                    f"{cls.__name__}: All properties must be required"
                )

        # Validate nested properties and schema definitions.
        for key in ("properties", "$defs"):
            for child in schema.get(key, {}).values():
                cls._validate_schema(child)

        # Validate array item schemas.
        items = schema.get("items")

        if isinstance(items, dict):
            cls._validate_schema(items)

        # Validate alternative schemas.
        for key in ("anyOf", "oneOf", "allOf"):
            for child in schema.get(key, []):
                cls._validate_schema(child)