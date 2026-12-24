from pydantic import BaseModel


class MCPExternalServer(BaseModel):

    name: str
    description: str
    url: str