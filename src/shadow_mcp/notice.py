"""The final-release notice. shadow-mcp keeps working; discovery now lives in MCPAudit."""

NOTICE = (
    "shadow-mcp 0.3.0 is the last release. Server discovery moved into MCPAudit "
    "(PyPI: mcp-audits, the release after 3.1.0). Replace:\n"
    "  shadow-mcp discover  ->  mcp-audit inspect --include-discovered "
    "--from-claude-cli --running\n"
    "  shadow-mcp scan      ->  mcp-audit check --include-discovered "
    "--from-claude-cli --running\n"
    "More: https://github.com/saagpatel/MCPAudit/blob/main/docs/SOURCES.md"
)
