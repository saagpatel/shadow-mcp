"""The final-release notice. shadow-mcp keeps working; discovery now lives in MCPAudit."""

NOTICE = (
    "shadow-mcp 0.3.0 is the last release. Server discovery moved into MCPAudit "
    "(PyPI: mcp-audits, 4.2.0 or newer).\n"
    "Install it separately: uv tool install mcp-audits\n"
    "The mcp-audit that comes with shadow-mcp is an old version without these commands.\n"
    "Replace:\n"
    "  shadow-mcp discover  ->  mcp-audit inspect --include-discovered "
    "--from-claude-cli --running\n"
    "  shadow-mcp scan      ->  mcp-audit check --include-discovered "
    "--from-claude-cli --running\n"
    "More: https://github.com/saagpatel/MCPAudit/blob/main/docs/SOURCES.md"
)
