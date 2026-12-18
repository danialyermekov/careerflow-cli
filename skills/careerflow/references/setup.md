# CareerFlow CLI & MCP setup

## Install the CLI

Zero-install via `uvx`:

```bash
uvx --from careerflow-cli careerflow market
```

Global install via `uv` (recommended):

```bash
uv tool install careerflow-cli
# With MCP server support:
uv tool install "careerflow-cli[mcp]"
```

Verify installation and API reachability:

```bash
careerflow doctor
```

## Connect the read-only MCP server

Add to Claude Desktop (`claude_desktop_config.json`), Cursor (`.cursor/mcp.json` or `~/.cursor/mcp.json`), or any stdio MCP client:

```json
{
  "mcpServers": {
    "careerflow": {
      "command": "uvx",
      "args": ["--from", "careerflow-cli[mcp]", "careerflow", "mcp"]
    }
  }
}
```

If installed globally with `uv tool install "careerflow-cli[mcp]"`:

```json
{
  "mcpServers": {
    "careerflow": {
      "command": "careerflow",
      "args": ["mcp"]
    }
  }
}
```

## Install this skill into agents

```bash
npx skills add danialyermekov/careerflow-cli
```

Or copy `skills/careerflow/` directly into your agent's skills directory (`~/.claude/skills/careerflow`, `~/.codex/skills/careerflow`, `~/.gemini/config/skills/careerflow`, or `.cursor/skills/careerflow`).
