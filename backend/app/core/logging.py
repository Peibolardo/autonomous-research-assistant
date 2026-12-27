import logging
from contextvars import ContextVar

from app.core.config import settings

mcp_credentials_in_use: ContextVar[bool] = ContextVar("mcp_credentials_in_use", default=False)


"""
Keep SDK wire diagnostics out of logs during authenticated outbound MCP sessions.
"""
class MCPTransportLogFilter(logging.Filter):

    """
    Preserve application messages and omit SDK records that may contain raw provider data.
    """
    def filter(self, record: logging.LogRecord) -> bool:
        return not (
            mcp_credentials_in_use.get()
            and (
                record.name == "client" or record.name.startswith(
                    ("mcp.client.", "mcp.shared.", "httpcore2", "httpx2"),
                )
            )
        )


def configure_logging() -> None:
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    transport_filter = MCPTransportLogFilter()
    for handler in logging.getLogger().handlers:
        handler.addFilter(transport_filter)

    # These SDK loggers can include provider payloads or exceptions before translation.
    for name in ("client", "mcp.client.streamable_http", "mcp.shared.jsonrpc_dispatcher"):
        logging.getLogger(name).addFilter(transport_filter)
