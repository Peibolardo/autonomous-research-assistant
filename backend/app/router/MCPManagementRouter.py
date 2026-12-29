from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.dependencies import get_mcp_management_service
from app.dto.mcp.MCPConnectionDTO import MCPConnectionTestDTO, MCPRemoteToolDTO
from app.dto.mcp.MCPExternalServerDTO import MCPServerDTO
from app.dto.mcp.MCPServerUpdateDTO import MCPCredentialUpdate, MCPServerUpdate
from app.services.MCPManagementService import MCPManagementService

router = APIRouter(prefix="/mcp-servers", tags=["MCP management"])


"""
Return all predefined integrations and their current status.
"""
@router.get("", response_model=list[MCPServerDTO])
async def list_servers(
    service: Annotated[MCPManagementService, Depends(get_mcp_management_service)],
) -> list[MCPServerDTO]:
    return service.list_servers()


"""
Update the enabled state of the selected integration.
"""
@router.patch("/{name}", response_model=MCPServerDTO)
async def update_server(
    name: str,
    request: MCPServerUpdate,
    service: Annotated[MCPManagementService, Depends(get_mcp_management_service)],
) -> MCPServerDTO:
    return await service.update_enabled(name, request.enabled)


"""
Replace the credential without returning its stored value.
"""
@router.put("/{name}/credentials", response_model=MCPServerDTO)
async def replace_credentials(
    name: str,
    request: MCPCredentialUpdate,
    service: Annotated[MCPManagementService, Depends(get_mcp_management_service)],
) -> MCPServerDTO:
    return await service.replace_credentials(name, request.token)


"""
Test connectivity without executing a remote tool.
"""
@router.post("/{name}/test", response_model=MCPConnectionTestDTO)
async def test_connection(
    name: str,
    service: Annotated[MCPManagementService, Depends(get_mcp_management_service)],
) -> MCPConnectionTestDTO:
    return await service.test_connection(name)


"""
List remote tool metadata for the selected integration.
"""
@router.get("/{name}/tools", response_model=list[MCPRemoteToolDTO])
async def inspect_tools(
    name: str,
    service: Annotated[MCPManagementService, Depends(get_mcp_management_service)],
) -> list[MCPRemoteToolDTO]:
    return await service.inspect_tools(name)
