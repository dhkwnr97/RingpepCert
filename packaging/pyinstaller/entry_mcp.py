"""PyInstaller entry script of the RingpepCert stdio MCP server.

PyInstaller freezes a script, not an entry-point string, so this file exists only to call
``ringpepcert.mcp_server.main``. Nothing may be printed here: stdout carries the protocol.
"""

from __future__ import annotations

import sys

from ringpepcert.mcp_server import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
