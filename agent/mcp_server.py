"""MCP server exposing the PGx engine.

Run:  python -m agent.mcp_server
Add to Claude Desktop / any MCP client as a stdio server with that command.
"""
from mcp.server.mcpserver import MCPServer

from agent import tools

mcp = MCPServer(
    "pgx-copilot",
    instructions="Pharmacogenomic decision support using CPIC guidelines. "
                 "Recommendations come from deterministic tools; never invent doses or citations.",
)

for fn in (tools.analyse_patient, tools.get_phenotype, tools.get_recommendation,
           tools.search_guidelines, tools.check_missing_tests):
    mcp.add_tool(fn)


if __name__ == "__main__":
    mcp.run()
