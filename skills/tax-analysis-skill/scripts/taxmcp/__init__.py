"""MCP 服务端（3.63.0 起内嵌）。

`server.py` 是 FastMCP 服务端：20 枚工具、3 枚静态资源＋1 枚资源模板、11 枚成稿 prompt，
只换引导头部——三仓那层 `engine.py` 负责 runtime/ 快照入 sys.path ＋ configure(引擎根)，
母技能里前者由 `scripts/core/tax_srcpath.py` 承担、引擎根就是本仓库根。

调用形态：`python scripts/taxmcp/server.py`（默认 stdio；`TAX_MCP_TRANSPORT=http` 走
`http://127.0.0.1:8765/mcp`）。工具清单与判据见 `references/mcp_contract.md`，
用例见 `tests/test_mcp_embedded.py`。
"""