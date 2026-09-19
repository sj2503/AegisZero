"""PAN-OS MCP client wrapper.

Wraps ``fastmcp.Client`` to invoke the real PAN-OS MCP tools (``panos-mcp``,
served over streamable-http, default http://127.0.0.1:8000/mcp). The deploy /
resolve phases call :meth:`call` to run a tool and get its output back.

Design notes:
  * The MCP is live, so ``call`` performs a real tool invocation when fastmcp
    and a reachable server are available.
  * If fastmcp isn't installed or the server is unreachable, ``call`` degrades
    gracefully: it logs, returns ``None``, and lets the phase fall back to demo
    behavior. This keeps the dashboard demo runnable without the MCP up.
  * Each call is logged with a human ``note`` so the pipeline's MCP traffic is
    visible in the server log (useful while wiring real op commands in).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

logger = logging.getLogger("aegiszero.server.mcp")

try:  # fastmcp is a dependency of panos-mcp; may not be installed for the server.
    from fastmcp import Client as _FastMCPClient  # type: ignore
    _HAS_FASTMCP = True
except Exception:  # noqa: BLE001
    _FastMCPClient = None  # type: ignore
    _HAS_FASTMCP = False


class MCPClient:
    def __init__(self, url: Optional[str] = None) -> None:
        # Default matches panos-mcp's streamable-http endpoint.
        self.url = url or os.environ.get("PANOS_MCP_URL", "http://127.0.0.1:8000/mcp")
        self._available = _HAS_FASTMCP
        if not _HAS_FASTMCP:
            logger.warning(
                "⚠️ fastmcp not installed; MCP calls will be emulated. "
                "Install fastmcp and start panos-mcp to enable real tool calls."
            )

    async def call(self, tool: str, args: dict[str, Any], *, note: str = "") -> Any:
        """Invoke an MCP tool and return its result (or None on failure).

        Best-effort: never raises into the pipeline. A failed/emulated call
        returns None so the caller can fall back to demo behavior.
        """
        label = f"{tool}({args})" + (f" :: {note}" if note else "")
        if not self._available or _FastMCPClient is None:
            logger.info(f"🧪 MCP (emulated) {label}")
            return None
        try:
            async with _FastMCPClient(self.url) as client:
                result = await client.call_tool(tool, args)
            logger.info(f"🛰️ MCP {label} -> ok")
            # fastmcp returns a CallToolResult; expose structured/data content.
            return getattr(result, "data", None) or getattr(result, "content", result)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"⚠️ MCP {label} failed ({e}); emulating/falling back")
            return None
